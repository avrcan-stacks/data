"""Catalog evidence and bounded representative samples for logical recovery."""
import json

ROLES = """
SELECT json_build_object(
 'bootstrap',(SELECT rolname FROM pg_roles WHERE oid=10),
 'roles', (SELECT jsonb_object_agg(rolname, to_jsonb(r) - ARRAY['oid','rolpassword','rolconfig'])
           FROM pg_roles r WHERE rolname !~ '^pg_'),
 'membership', (SELECT coalesce(jsonb_agg(jsonb_build_array(
       pg_get_userbyid(roleid),pg_get_userbyid(member),pg_get_userbyid(grantor),
       admin_option,inherit_option,set_option)), '[]'::jsonb)
     FROM (SELECT * FROM pg_auth_members ORDER BY pg_get_userbyid(roleid) COLLATE "C",
              pg_get_userbyid(member) COLLATE "C",pg_get_userbyid(grantor) COLLATE "C") m
     WHERE pg_get_userbyid(roleid) !~ '^pg_' OR pg_get_userbyid(member) !~ '^pg_')
)::text
"""

# This digest is compared in memory. It includes password and role-setting
# changes without storing the catalog's password hashes in recovery evidence.
RECONCILE = """
SELECT to_json(encode(sha256(convert_to(jsonb_build_array(
 (SELECT jsonb_agg(to_jsonb(d) - ARRAY['datfrozenxid','datminmxid'] ORDER BY oid) FROM pg_database d),
 (SELECT jsonb_agg(to_jsonb(r) ORDER BY oid) FROM pg_authid r),
 (SELECT jsonb_agg(to_jsonb(m) ORDER BY roleid,member,grantor) FROM pg_auth_members m),
 (SELECT jsonb_agg(to_jsonb(s) ORDER BY setdatabase,setrole) FROM pg_db_role_setting s),
 (SELECT jsonb_agg(to_jsonb(p) ORDER BY parname) FROM pg_parameter_acl p),
 (SELECT jsonb_agg(jsonb_build_array(to_jsonb(t),pg_tablespace_location(oid)) ORDER BY oid)
  FROM pg_tablespace t)
)::text,'UTF8')),'hex'))::text
"""

DATABASES = """
SELECT coalesce(jsonb_object_agg(datname, jsonb_build_array(
 pg_get_userbyid(datdba), datistemplate, datallowconn, datconnlimit,
 pg_encoding_to_char(encoding), datcollate, datctype, datlocprovider,
 coalesce(to_jsonb(d)->>'datlocale', to_jsonb(d)->>'daticulocale'),
 (SELECT spcname FROM pg_tablespace WHERE oid=dattablespace),
 (SELECT jsonb_agg(a::text ORDER BY a::text COLLATE "C") FROM unnest(datacl) a)
)), '{}')::text FROM pg_database d WHERE datname <> 'template0'
"""

DATABASES_V2 = DATABASES.replace(
    '(SELECT jsonb_agg(a::text ORDER BY a::text COLLATE "C") FROM unnest(datacl) a)',
    '''CASE WHEN datacl IS NULL THEN NULL ELSE
       (SELECT coalesce(jsonb_agg(a::text ORDER BY a::text COLLATE "C"),'[]') FROM unnest(datacl) a) END''')

TABLESPACES = """
SELECT coalesce(jsonb_object_agg(spcname, jsonb_build_object(
 'owner',pg_get_userbyid(spcowner),'path',pg_tablespace_location(oid),
 'options',spcoptions,'acl',(SELECT jsonb_agg(a::text ORDER BY a::text COLLATE "C")
                                  FROM unnest(spcacl) a))), '{}')::text
FROM pg_tablespace WHERE spcname NOT IN ('pg_default','pg_global')
"""

OBJECTS = """
WITH namespaces AS (
 SELECT * FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname <> 'information_schema'
), objects(kind, name, owner, acl, extra) AS (
 SELECT 'schema', quote_ident(nspname), nspowner, nspacl, NULL::text FROM namespaces
 UNION ALL SELECT 'relation', format('%I.%I', nspname, relname), relowner, relacl,
   concat_ws(':', relkind, relpersistence, relrowsecurity::text, relforcerowsecurity::text, (SELECT spcname FROM pg_tablespace WHERE oid=reltablespace))
   FROM pg_class JOIN namespaces n ON n.oid=relnamespace
   WHERE relkind IN ('r','p','v','m','S','f','i','I')
 UNION ALL SELECT 'column', format('%I.%I.%I', nspname, relname, attname), relowner, attacl,
   format_type(atttypid,atttypmod) || ':' || attnotnull::text
   FROM pg_attribute JOIN pg_class c ON c.oid=attrelid JOIN namespaces n ON n.oid=relnamespace
   WHERE attnum > 0 AND NOT attisdropped AND relkind IN ('r','p','v','m','f')
 UNION ALL SELECT 'routine', format('%I.%I(%s)', nspname, proname,pg_get_function_identity_arguments(p.oid)),
   proowner, proacl, prokind::text FROM pg_proc p JOIN namespaces n ON n.oid=pronamespace
 UNION ALL SELECT 'type', format('%I.%I', nspname, typname), typowner, typacl,
   typtype::text FROM pg_type JOIN namespaces n ON n.oid=typnamespace
 UNION ALL SELECT 'large_object', oid::text, lomowner, lomacl, NULL FROM pg_largeobject_metadata
 UNION ALL SELECT 'constraint', format('%I.%I:%I',nspname,relname,conname),
   relowner,NULL,pg_get_constraintdef(k.oid)
   FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN namespaces n ON n.oid=c.relnamespace
 UNION ALL SELECT 'index', format('%I.%I',nspname,relname),relowner,NULL,pg_get_indexdef(c.oid)
   FROM pg_class c JOIN namespaces n ON n.oid=c.relnamespace WHERE relkind IN ('i','I')
 UNION ALL SELECT 'view', format('%I.%I',nspname,relname),relowner,NULL,pg_get_viewdef(c.oid)
   FROM pg_class c JOIN namespaces n ON n.oid=c.relnamespace WHERE relkind IN ('m','v')
 UNION ALL SELECT 'column_default', format('%I.%I.%I',nspname,relname,attname),
   relowner,NULL,pg_get_expr(adbin,adrelid)
   FROM pg_attrdef d JOIN pg_class c ON c.oid=d.adrelid JOIN namespaces n ON n.oid=c.relnamespace
   JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum=d.adnum
 UNION ALL SELECT 'trigger', format('%I.%I:%I',nspname,relname,tgname),relowner,NULL,pg_get_triggerdef(t.oid)
   FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN namespaces n ON n.oid=c.relnamespace
   WHERE NOT tgisinternal
 UNION ALL SELECT 'policy', format('%I.%I:%I',nspname,relname,polname),relowner,NULL,
   jsonb_build_array(polcmd,polpermissive,
      (SELECT jsonb_agg(CASE WHEN role=0 THEN 'PUBLIC' ELSE pg_get_userbyid(role) END
                        ORDER BY CASE WHEN role=0 THEN 'PUBLIC' ELSE pg_get_userbyid(role) END COLLATE "C")
         FROM unnest(polroles) role),
      pg_get_expr(polqual,polrelid),pg_get_expr(polwithcheck,polrelid))::text
   FROM pg_policy JOIN pg_class c ON c.oid=polrelid JOIN namespaces n ON n.oid=c.relnamespace
 UNION ALL SELECT 'default_acl', format('%I:%s:%s',pg_get_userbyid(defaclrole),
    coalesce((SELECT nspname FROM namespaces WHERE oid=defaclnamespace), ''),defaclobjtype),
    defaclrole, defaclacl, NULL FROM pg_default_acl
 UNION ALL SELECT 'foreign_server', srvname, srvowner, srvacl, NULL FROM pg_foreign_server
 UNION ALL SELECT 'foreign_wrapper', fdwname, fdwowner, fdwacl, NULL FROM pg_foreign_data_wrapper
)
SELECT coalesce(jsonb_agg(jsonb_build_array(kind,name,pg_get_userbyid(owner),
 (SELECT jsonb_agg(a::text ORDER BY a::text COLLATE "C") FROM unnest(acl) a),extra)
 ORDER BY kind COLLATE "C",name COLLATE "C"), '[]')::text FROM objects
"""

OBJECTS_V2 = OBJECTS.replace(
    '(SELECT jsonb_agg(a::text ORDER BY a::text COLLATE "C") FROM unnest(acl) a)',
    '''CASE WHEN acl IS NULL THEN NULL ELSE
       (SELECT coalesce(jsonb_agg(a::text ORDER BY a::text COLLATE "C"),'[]') FROM unnest(acl) a) END''')

# Only local ordinary heaps are sampled. A primary-key prefix uses index order.
# Without a primary key deterministic JSON ordering may scan the chosen heap.
SAMPLE_SQL = """
WITH chosen AS (
 SELECT c.oid, n.nspname, c.relname,
 (SELECT string_agg(format('%I',a.attname),',' ORDER BY k.ordinality)
  FROM pg_index i CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY k(num,ordinality)
  JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum=k.num
  WHERE i.indrelid=c.oid AND i.indisprimary AND k.ordinality<=i.indnkeyatts) AS keys
 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 WHERE c.relkind='r' AND n.nspname !~ '^pg_'
 AND n.nspname NOT IN ('information_schema','cron')
 AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid='pg_class'::regclass
                 AND d.objid=c.oid AND d.deptype='e')
 ORDER BY n.nspname COLLATE "C", c.relname COLLATE "C" LIMIT 12
)
SELECT coalesce(jsonb_agg(format(
 'SELECT jsonb_build_array(%L, count(*), encode(sha256(convert_to(coalesce(string_agg(rowtext, E''\\n'' ORDER BY rowtext COLLATE "C"), ''''), ''UTF8'')),''hex''))::text FROM (SELECT to_jsonb(t)::text AS rowtext FROM ONLY %I.%I t ORDER BY %s LIMIT 16) sampled',
 format('%I.%I',nspname,relname),nspname,relname,coalesce(keys,'to_jsonb(t)::text COLLATE "C"'))
 ORDER BY nspname COLLATE "C",relname COLLATE "C"),'[]')::text FROM chosen
"""
CRON = """SELECT jsonb_build_array(count(*),
 encode(sha256(convert_to(coalesce(string_agg(to_jsonb(j)::text,E'\\n' ORDER BY jobid),''),'UTF8')),'hex'))::text
 FROM cron.job j"""

def database(query, extensions, *, semantic=False):
    samples = [query(statement) for statement in query(SAMPLE_SQL)]
    result = {'objects': query(OBJECTS_V2 if semantic else OBJECTS), 'samples': samples}
    if any(ext['name'] == 'pg_cron' for ext in extensions):
        result['cron'] = query(CRON)
    return result

def sorted_roles(value):
    value['membership'].sort()
    return value

def parse_lines(raw):
    return [json.loads(line) for line in raw.splitlines()]
