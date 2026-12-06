"""Read-only PostgreSQL catalogs used by the Evidence V2 adapter."""

# The same settings apply to independently initialized source and target sessions.
SESSION = ("SET LOCAL search_path=pg_catalog; SET LOCAL standard_conforming_strings=on; "
           "SET LOCAL timezone='UTC'; SET LOCAL datestyle='ISO, YMD'; SET LOCAL intervalstyle='postgres'; "
           "SET LOCAL bytea_output='hex'; SET LOCAL extra_float_digits=3; ")

# Collect local OIDs and resolve them in Python before serializing archive evidence.
# Non-user relations are included in identity maps, not in the subject inventory.
CATALOG = """
WITH rels AS (
 SELECT c.*, format('%I.%I',n.nspname,c.relname) AS identity
 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
 WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
), subjects AS (
 SELECT 'constraint' AS kind, c.oid, c.conrelid AS parent,
        CASE WHEN c.conrelid<>0 THEN r.identity ELSE format('%I.%I',n.nspname,t.typname) END
          || ':' || quote_ident(c.conname) AS identity, to_jsonb(c) AS fields
 FROM pg_constraint c
 LEFT JOIN rels r ON r.oid=c.conrelid LEFT JOIN pg_type t ON t.oid=c.contypid
 LEFT JOIN pg_namespace n ON n.oid=t.typnamespace
 WHERE r.oid IS NOT NULL OR (n.nspname !~ '^pg_' AND n.nspname <> 'information_schema')
 UNION ALL
 SELECT 'index',i.indexrelid,i.indrelid,r.identity,
        to_jsonb(i) || jsonb_build_object('relation_kind',r.relkind,'persistence',r.relpersistence,
         'options',r.reloptions,'tablespace',(SELECT spcname FROM pg_tablespace WHERE oid=r.reltablespace),
         'method',(SELECT jsonb_build_array(amname,amtype,amhandler::oid) FROM pg_am WHERE oid=r.relam),
         'attributes',(SELECT jsonb_agg(jsonb_build_array(a.attnum,a.attname,a.atttypid,a.atttypmod,
                         a.attcollation,a.attoptions) ORDER BY a.attnum)
                        FROM pg_attribute a WHERE a.attrelid=i.indexrelid AND a.attnum>0),
         'parents',(SELECT jsonb_agg(jsonb_build_array(inhparent,inhseqno,inhdetachpending) ORDER BY inhseqno)
                    FROM pg_inherits WHERE inhrelid=i.indexrelid))
 FROM pg_index i JOIN rels r ON r.oid=i.indexrelid
 UNION ALL
 SELECT 'trigger',t.oid,t.tgrelid,r.identity || ':' || quote_ident(t.tgname),to_jsonb(t)
 FROM pg_trigger t JOIN rels r ON r.oid=t.tgrelid
), dependencies AS (
 SELECT s.kind,s.oid,d.deptype,d.refclassid,d.refobjid,d.refobjsubid
 FROM subjects s JOIN pg_depend d ON d.objid=s.oid AND d.objsubid=0
 AND d.classid=CASE s.kind WHEN 'constraint' THEN 'pg_constraint'::regclass
                          WHEN 'index' THEN 'pg_class'::regclass ELSE 'pg_trigger'::regclass END
)
SELECT jsonb_build_object(
 'version',current_setting('server_version_num')::int,
 'machine',version(),
 'database',(SELECT jsonb_build_array(pg_encoding_to_char(encoding),datlocprovider,datcollate,datctype,
             coalesce(to_jsonb(d)->>'datlocale',to_jsonb(d)->>'daticulocale'),to_jsonb(d)->>'daticurules',
             datcollversion,pg_database_collation_actual_version(oid))
             FROM pg_database d WHERE datname=current_database()),
 'types', (SELECT jsonb_agg(jsonb_build_array(t.oid,n.nspname,t.typname,t.typtype,t.typelem,
             t.typbasetype,t.typtypmod,t.typcollation,t.typlen,t.typbyval,t.typnotnull,
             t.typinput::oid,t.typoutput::oid))
           FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace),
 'enums', (SELECT coalesce(jsonb_agg(jsonb_build_array(oid,enumtypid,enumlabel)
                                   ORDER BY enumtypid,enumsortorder),'[]') FROM pg_enum),
 'casts', (SELECT jsonb_agg(jsonb_build_array(castsource,casttarget,castcontext,castmethod,castfunc))
           FROM pg_cast),
 'columns', (SELECT jsonb_agg(jsonb_build_array(attrelid,attnum,attname))
             FROM pg_attribute WHERE NOT attisdropped),
 'relations', (SELECT jsonb_agg(jsonb_build_array(c.oid,n.nspname,c.relname))
               FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace),
 'namespaces', (SELECT jsonb_agg(jsonb_build_array(oid,nspname)) FROM pg_namespace),
 'operators', (SELECT jsonb_agg(jsonb_build_array(o.oid,n.nspname,o.oprname,o.oprleft,o.oprright,
                 o.oprresult,o.oprcode::oid,o.oprkind,
                 (SELECT coalesce(jsonb_agg(jsonb_build_array(am.amname,fn.nspname,f.opfname,
                           ao.amopstrategy,ao.amoppurpose,ao.amoplefttype,ao.amoprighttype)),'[]')
                  FROM pg_amop ao JOIN pg_opfamily f ON f.oid=ao.amopfamily
                  JOIN pg_namespace fn ON fn.oid=f.opfnamespace JOIN pg_am am ON am.oid=f.opfmethod
                  WHERE ao.amopopr=o.oid)))
               FROM pg_operator o JOIN pg_namespace n ON n.oid=o.oprnamespace),
 'functions', (SELECT jsonb_agg(jsonb_build_array(p.oid,n.nspname,p.proname,p.proargtypes::oid[],
                p.prorettype,l.lanname,p.prokind,p.provolatile,p.proisstrict,p.proleakproof,p.proparallel,
                p.prosecdef,p.proretset,p.proconfig))
               FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
               JOIN pg_language l ON l.oid=p.prolang),
 'opclasses', (SELECT jsonb_agg(jsonb_build_array(o.oid,n.nspname,o.opcname,am.amname,
                 ns.nspname,f.opfname,o.opcintype,o.opckeytype,o.opcdefault,o.opcfamily))
               FROM pg_opclass o JOIN pg_namespace n ON n.oid=o.opcnamespace
               JOIN pg_am am ON am.oid=o.opcmethod JOIN pg_opfamily f ON f.oid=o.opcfamily
               JOIN pg_namespace ns ON ns.oid=f.opfnamespace),
 'opfamilies', (SELECT jsonb_agg(jsonb_build_array(f.oid,n.nspname,f.opfname,am.amname,
                  (SELECT coalesce(jsonb_agg(jsonb_build_array(o.amopstrategy,o.amoppurpose,
                              o.amoplefttype,o.amoprighttype,o.amopopr,o.amopsortfamily)),'[]')
                   FROM pg_amop o WHERE o.amopfamily=f.oid),
                  (SELECT coalesce(jsonb_agg(jsonb_build_array(p.amprocnum,p.amproclefttype,
                              p.amprocrighttype,p.amproc::oid)),'[]')
                   FROM pg_amproc p WHERE p.amprocfamily=f.oid)))
                FROM pg_opfamily f JOIN pg_namespace n ON n.oid=f.opfnamespace
                JOIN pg_am am ON am.oid=f.opfmethod),
 'collations', (SELECT jsonb_agg(jsonb_build_array(c.oid,n.nspname,c.collname,c.collprovider,
                 c.collisdeterministic,c.collencoding,c.collcollate,c.collctype,
                 coalesce(to_jsonb(c)->>'colllocale',to_jsonb(c)->>'colliculocale'),
                 to_jsonb(c)->>'collicurules',c.collversion))
                FROM pg_collation c JOIN pg_namespace n ON n.oid=c.collnamespace),
 'subjects',(SELECT coalesce(jsonb_agg(jsonb_build_array(kind,oid,parent,identity,fields)),'[]') FROM subjects),
 'partitions',(SELECT coalesce(jsonb_agg(jsonb_build_array(
    r.oid,r.relispartition,r.relpartbound::text,p.partstrat,p.partnatts,p.partdefid,
    p.partattrs,p.partclass,p.partcollation,p.partexprs::text)),'[]')
    FROM rels r LEFT JOIN pg_partitioned_table p ON p.partrelid=r.oid
    WHERE r.relkind IN ('p','r','f') AND (r.relispartition OR r.relkind='p')),
 'inheritance',(SELECT coalesce(jsonb_agg(jsonb_build_array(inhrelid,inhparent,inhseqno,inhdetachpending)),'[]')
                FROM pg_inherits WHERE inhrelid IN (SELECT oid FROM rels)),
 'dependencies',(SELECT coalesce(jsonb_agg(jsonb_build_array(kind,d.oid,deptype,refclassid::regclass::text,
                          refobjid,refobjsubid,a.type,a.object_names,a.object_args)),'[]')
                 FROM dependencies d CROSS JOIN LATERAL
                   pg_identify_object_as_address(refclassid,refobjid,refobjsubid) a)
)::text
"""


# Separate from the MVCC capture, a before/after witness compares semantic catalogs
# and physical subject identities. pg_class statistics and MVCC counters are excluded.
DRIFT = """
SELECT to_json(encode(sha256(convert_to(jsonb_build_array(
 (SELECT jsonb_agg(jsonb_build_array(e.oid,e.xmin::text,to_jsonb(e)) ORDER BY e.oid) FROM pg_extension e),
 (SELECT jsonb_agg(jsonb_build_array(c.oid,c.relname,c.relnamespace,c.relkind,c.relowner,
           c.relam,c.reltablespace,c.relacl,c.reloptions,c.relrowsecurity,c.relforcerowsecurity,
           c.relpartbound::text) ORDER BY c.oid) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname !~ '^pg_' AND n.nspname<>'information_schema'),
 (SELECT jsonb_agg(jsonb_build_array(a.attrelid,a.attnum,a.attname,a.atttypid,a.atttypmod,
           a.attcollation,a.attnotnull,a.attisdropped,a.attgenerated,a.attidentity,a.attinhcount,
           a.attacl,a.attoptions) ORDER BY a.attrelid,a.attnum) FROM pg_attribute a
           JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname !~ '^pg_' AND n.nspname<>'information_schema'),
 (SELECT jsonb_agg(jsonb_build_array(k.oid,k.xmin::text) ORDER BY k.oid) FROM pg_constraint k),
 (SELECT jsonb_agg(jsonb_build_array(i.indexrelid,i.xmin::text) ORDER BY i.indexrelid) FROM pg_index i),
 (SELECT jsonb_agg(jsonb_build_array(t.oid,t.xmin::text) ORDER BY t.oid) FROM pg_trigger t),
 (SELECT jsonb_agg(jsonb_build_array(p.oid,p.xmin::text) ORDER BY p.oid) FROM pg_proc p),
 (SELECT jsonb_agg(jsonb_build_array(t.oid,t.xmin::text) ORDER BY t.oid) FROM pg_type t),
 (SELECT jsonb_agg(jsonb_build_array(c.oid,c.xmin::text) ORDER BY c.oid) FROM pg_collation c),
 (SELECT jsonb_agg(jsonb_build_array(c.oid,c.xmin::text) ORDER BY c.oid) FROM pg_operator c),
 (SELECT jsonb_agg(jsonb_build_array(c.oid,c.xmin::text) ORDER BY c.oid) FROM pg_cast c),
 (SELECT jsonb_agg(jsonb_build_array(c.oid,c.xmin::text) ORDER BY c.oid) FROM pg_enum c),
 (SELECT jsonb_agg(jsonb_build_array(c.oid,c.xmin::text) ORDER BY c.oid) FROM pg_opclass c),
 (SELECT jsonb_agg(jsonb_build_array(c.oid,c.xmin::text) ORDER BY c.oid) FROM pg_opfamily c),
 (SELECT jsonb_agg(jsonb_build_array(c.oid,c.xmin::text) ORDER BY c.oid) FROM pg_amop c),
 (SELECT jsonb_agg(jsonb_build_array(c.oid,c.xmin::text) ORDER BY c.oid) FROM pg_amproc c),
 (SELECT jsonb_agg(jsonb_build_array(c.partrelid,c.xmin::text) ORDER BY c.partrelid) FROM pg_partitioned_table c),
 (SELECT jsonb_agg(jsonb_build_array(c.oid,c.xmin::text) ORDER BY c.oid) FROM pg_attrdef c),
 (SELECT jsonb_agg(jsonb_build_array(c.oid,c.xmin::text) ORDER BY c.oid) FROM pg_rewrite c),
 (SELECT jsonb_agg(jsonb_build_array(c.oid,c.xmin::text) ORDER BY c.oid) FROM pg_policy c),
 (SELECT jsonb_agg(jsonb_build_array(c.oid,c.xmin::text) ORDER BY c.oid) FROM pg_namespace c),
 (SELECT jsonb_agg(to_jsonb(i) ORDER BY inhrelid,inhseqno) FROM pg_inherits i),
 (SELECT jsonb_agg(to_jsonb(d) ORDER BY classid,objid,objsubid,refclassid,refobjid,refobjsubid,deptype)
  FROM pg_depend d)
)::text,'UTF8')),'hex'))::text
"""
