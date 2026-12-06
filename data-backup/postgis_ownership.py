"""Transactional ownership repair for the reviewed PostgreSQL 16 PostGIS members."""
from collections import Counter
import json

import evidence
from evidence_v2_catalog import SESSION

PARENTS = (
    ('public.spatial_ref_sys', 'TABLE'),
    ('public.geometry_columns', 'VIEW'),
    ('public.geography_columns', 'VIEW'),
)
EXPECTED = Counter({'column': 19, 'constraint': 2, 'index': 1, 'relation': 4, 'type': 6, 'view': 2})
SUPPORTED = {'3.4.3', '3.6.2'}

# Only these exact member addresses and their documented implicit children can
# be affected. External dependency edges are fingerprinted before and after.
SCOPE = """
WITH members AS (
 SELECT c.oid,c.reltype,format('%I.%I',n.nspname,c.relname) AS identity,e.extversion
 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 JOIN pg_depend d ON d.classid='pg_class'::regclass AND d.objid=c.oid AND d.objsubid=0
       AND d.refclassid='pg_extension'::regclass AND d.deptype='e'
 JOIN pg_extension e ON e.oid=d.refobjid AND e.extname='postgis'
 WHERE n.nspname='public' AND ((c.relname='spatial_ref_sys' AND c.relkind='r')
  OR (c.relname IN ('geometry_columns','geography_columns') AND c.relkind='v'))
), addresses AS (
 SELECT 'relation' AS kind, identity FROM members
 UNION ALL SELECT 'view',identity FROM members WHERE identity<>'public.spatial_ref_sys'
 UNION ALL SELECT 'column',identity||'.'||quote_ident(a.attname) FROM members m
 JOIN pg_attribute a ON a.attrelid=m.oid AND a.attnum>0 AND NOT a.attisdropped
 UNION ALL SELECT 'constraint',identity||':'||quote_ident(k.conname) FROM members m
 JOIN pg_constraint k ON k.conrelid=m.oid
 UNION ALL SELECT q.kind,format('%I.%I',n.nspname,c.relname) FROM members m
 JOIN pg_index i ON i.indrelid=m.oid JOIN pg_class c ON c.oid=i.indexrelid
 JOIN pg_namespace n ON n.oid=c.relnamespace CROSS JOIN (VALUES ('index'),('relation')) q(kind)
 UNION ALL SELECT 'type',format('%I.%I',n.nspname,t.typname) FROM members m
 JOIN pg_type t ON t.oid=m.reltype OR t.typelem=m.reltype JOIN pg_namespace n ON n.oid=t.typnamespace
)
SELECT jsonb_build_array(
 coalesce((SELECT jsonb_agg(jsonb_build_array(identity,extversion) ORDER BY identity) FROM members),'[]'),
 coalesce((SELECT jsonb_agg(jsonb_build_array(kind,identity) ORDER BY kind,identity) FROM addresses),'[]'),
 (SELECT encode(sha256(convert_to(coalesce(jsonb_agg(to_jsonb(d)
   ORDER BY d.classid,d.objid,d.objsubid,d.refclassid,d.refobjid,d.refobjsubid,d.deptype),'[]')::text,
   'UTF8')),'hex') FROM pg_depend d WHERE
  (d.classid='pg_class'::regclass AND d.objid IN (SELECT oid FROM members)) OR
  (d.refclassid='pg_class'::regclass AND d.refobjid IN (SELECT oid FROM members))))::text
"""

EFFECTIVE = """
WITH members AS (
 SELECT c.oid,c.reltype FROM pg_class c
 WHERE c.oid IN ('public.spatial_ref_sys'::regclass,'public.geometry_columns'::regclass,
                  'public.geography_columns'::regclass)
), roles AS (SELECT oid,rolname FROM pg_roles)
SELECT r.oid AS role,c.oid AS object,0 AS subobject,'relation' AS kind,p privilege,
       has_table_privilege(r.oid,c.oid,p) permitted
FROM roles r CROSS JOIN members c CROSS JOIN unnest(ARRAY[
 'SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER','SELECT WITH GRANT OPTION',
 'INSERT WITH GRANT OPTION','UPDATE WITH GRANT OPTION','DELETE WITH GRANT OPTION',
 'TRUNCATE WITH GRANT OPTION','REFERENCES WITH GRANT OPTION','TRIGGER WITH GRANT OPTION']) p
UNION ALL
SELECT r.oid,c.oid,a.attnum,'column',p,has_column_privilege(r.oid,c.oid,a.attnum,p)
FROM roles r CROSS JOIN members c JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
CROSS JOIN unnest(ARRAY['SELECT','INSERT','UPDATE','REFERENCES','SELECT WITH GRANT OPTION',
 'INSERT WITH GRANT OPTION','UPDATE WITH GRANT OPTION','REFERENCES WITH GRANT OPTION']) p
UNION ALL
SELECT r.oid,t.oid,0,'type',p,has_type_privilege(r.oid,t.oid,p)
FROM roles r CROSS JOIN members c JOIN pg_type t ON t.oid=c.reltype OR t.typelem=c.reltype
CROSS JOIN unnest(ARRAY['USAGE','USAGE WITH GRANT OPTION']) p
"""

STABLE_EFFECTIVE = f"""
SELECT coalesce(jsonb_agg(v ORDER BY v::text COLLATE "C"),'[]')::text FROM (
 SELECT jsonb_build_array(pg_get_userbyid(x.role),n.nspname,coalesce(c.relname,t.typname),
         a.attname,x.kind,x.privilege,x.permitted) v
 FROM ({EFFECTIVE}) x
 LEFT JOIN pg_class c ON x.kind<>'type' AND c.oid=x.object
 LEFT JOIN pg_type t ON x.kind='type' AND t.oid=x.object
 JOIN pg_namespace n ON n.oid=coalesce(c.relnamespace,t.typnamespace)
 LEFT JOIN pg_attribute a ON a.attrelid=c.oid AND x.subobject>0 AND a.attnum=x.subobject
) facts
"""

STABLE_DEPENDENCIES = """
WITH member AS (
 SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 WHERE n.nspname='public' AND c.relname IN ('spatial_ref_sys','geometry_columns','geography_columns')
)
SELECT coalesce(jsonb_agg(v ORDER BY v::text COLLATE "C"),'[]')::text FROM (
 SELECT jsonb_build_array(d.deptype,a.type,
   CASE WHEN a.type='toast table' AND d.deptype='i' AND d.classid='pg_class'::regclass
        AND d.refclassid='pg_class'::regclass AND EXISTS (
          SELECT FROM pg_class c WHERE c.oid=d.refobjid AND c.reltoastrelid=d.objid)
        THEN b.object_names ELSE a.object_names END,
   a.object_args,b.type,b.object_names,b.object_args) v
 FROM pg_depend d
 CROSS JOIN LATERAL pg_identify_object_as_address(d.classid,d.objid,d.objsubid) a
 CROSS JOIN LATERAL pg_identify_object_as_address(d.refclassid,d.refobjid,d.refobjsubid) b
 WHERE (d.classid='pg_class'::regclass AND d.objid IN (SELECT oid FROM member))
    OR (d.refclassid='pg_class'::regclass AND d.refobjid IN (SELECT oid FROM member))
) facts
"""


class RepairError(ValueError):
    """Fixed diagnostic. Repair details stay in the disposable target."""


def semantic_profile(query):
    members, addresses, _ = query(SCOPE)
    if not members:
        return None
    expected_names = {name for name, _ in PARENTS}
    if {r[0] for r in members} != expected_names:
        # A partial membership is evidence rather than a repair candidate.
        return {'members': members, 'addresses': addresses, 'dependencies': [], 'effective': []}
    return {'members': members, 'addresses': addresses, 'dependencies': query(STABLE_DEPENDENCIES),
            'effective': query(STABLE_EFFECTIVE)}


def literal(value):
    return "'" + value.replace("'", "''") + "'"


def exact(statement, value):
    return f'(({statement})::jsonb = {literal(json.dumps(value, ensure_ascii=True))}::jsonb)'


def acl(query, entries):
    if entries is None:
        return None
    if not isinstance(entries, list) or not all(isinstance(s, str) for s in entries):
        raise RepairError('invalid member ACL')
    return query("""
        SELECT coalesce(jsonb_agg(jsonb_build_array(pg_get_userbyid(grantor),
          CASE WHEN grantee=0 THEN '' ELSE pg_get_userbyid(grantee) END,privilege_type,is_grantable)
          ORDER BY grantor,grantee,privilege_type),'[]')::text
        FROM aclexplode(ARRAY[""" + ','.join(map(literal, entries)) + ']::aclitem[])')


def repair(target, database, archived, metadata, extensions, query, *,
           objects_sql=evidence.OBJECTS, archived_members=None):
    """Commit a narrowly verified repair in a managed recovery transaction.

    The caller has verified the image, restored roles and global inventory.
    Returns false for databases whose three parent owners already match.
    """
    expected = {tuple(row[:2]): row for row in archived}
    parent_keys = [('relation', name) for name, _ in PARENTS]
    if not all(key in expected for key in parent_keys):
        return False
    version = next((ext['version'] for ext in extensions
                    if ext['name'] == 'postgis' and ext['schema'] == 'public'), None)
    if version not in SUPPORTED:
        return False
    actual_rows = query(objects_sql)
    actual = {tuple(row[:2]): row for row in actual_rows}
    if not all(key in actual for key in parent_keys):
        return False
    if all(expected[key][2] == actual[key][2] for key in parent_keys):
        return False

    # A caller cannot use this helper on the normal production containers.
    target.require_managed_isolation()
    if query("SELECT current_setting('server_version_num')::int") != 160013:
        raise RepairError('unsupported member ownership repair server')
    scope = query(SCOPE)
    owners = {expected[key][2] for key in parent_keys}
    expected_members = sorted([[name, version] for name, _ in PARENTS])
    keys = {tuple(key) for key in scope[1]}
    if (sorted(scope[0]) != expected_members or Counter(k[0] for k in keys) != EXPECTED
            or len(keys) != len(scope[1]) or not keys <= expected.keys() or not keys <= actual.keys()
            or ('relation', 'public.spatial_ref_sys_pkey') not in keys or len(owners) != 1):
        raise RepairError('unexpected PostGIS membership or ownership repair scope')
    new_owner, = owners
    old_owner = target.bootstrap
    if (not isinstance(new_owner, str) or not new_owner or any(c in new_owner for c in '\x00\r\n')
            or new_owner == old_owner
            or not {new_owner, old_owner} <= metadata['roles']['roles'].keys()
            or any(expected[k][2] != new_owner or actual[k][2] != old_owner or
                   expected[k][4] != actual[k][4] for k in keys)):
        raise RepairError('unexpected archived or restored owner')
    for key in keys:
        left, right = expected[key], actual[key]
        if left[3] == right[3]:
            continue
        if key not in parent_keys:
            raise RepairError('unexpected dependent ACL difference')
        archived_acl, restored_acl = acl(query, left[3]), acl(query, right[3])
        if archived_acl is None or restored_acl is None:
            raise RepairError('insufficient archived member ACL evidence')
        projected = [[new_owner if name == old_owner else name, grantee, privilege, option]
                     for name, grantee, privilege, option in restored_acl]
        if sorted(projected) != sorted(archived_acl):
            raise RepairError('unexpected archived member ACL discrepancy')

    post_rows = [expected[tuple(row[:2])] if tuple(row[:2]) in keys else row for row in actual_rows]
    samples = [(statement, query(statement)) for statement in query(evidence.SAMPLE_SQL)]
    roles = query(evidence.ROLES)
    changes = [f'ALTER {kind} {name} OWNER TO "' + new_owner.replace('"', '""') + '"'
               for name, kind in PARENTS]
    effects = f"""NOT EXISTS (
      SELECT 1 FROM v2_owner_effective_before b FULL JOIN ({EFFECTIVE}) a
        USING (role,object,subobject,kind,privilege)
      WHERE a.permitted IS DISTINCT FROM b.permitted
      AND (a.role IS NULL OR b.role IS NULL OR NOT
          (pg_has_role(a.role,{literal(new_owner)}::name,'USAGE') OR
           pg_has_role(a.role,{literal(old_owner)}::name,'USAGE'))))"""
    preconditions = [exact(objects_sql, actual_rows), exact(SCOPE, scope), exact(evidence.ROLES, roles)]
    postconditions = [exact(objects_sql, post_rows), exact(SCOPE, scope), exact(evidence.ROLES, roles),
                      effects, *(exact(statement, value) for statement, value in samples)]
    if objects_sql == evidence.OBJECTS_V2:
        if (not archived_members or scope[:2] != [archived_members['members'], archived_members['addresses']]
                or not archived_members['effective']):
            raise RepairError('missing or incompatible captured member privilege evidence')
        postconditions.extend((exact(STABLE_EFFECTIVE, archived_members['effective']),
                               exact(STABLE_DEPENDENCIES, archived_members['dependencies'])))

    def require_all(conditions):
        return 'SELECT 1 / ((' + ' AND '.join(conditions) + ') IS TRUE)::int;'

    target.query_script(database, '\n'.join([
        'BEGIN;', SESSION, "SET LOCAL lock_timeout='2s'; SET LOCAL statement_timeout='5min';",
        require_all(preconditions),
        f'CREATE TEMP TABLE v2_owner_effective_before ON COMMIT DROP AS {EFFECTIVE};',
        ';\n'.join(changes) + ';', require_all(postconditions), 'COMMIT;',
    ]).encode())
    return True
