#!/usr/bin/env python3
"""Exercise the final diagnostic instrumentation on disposable PG16 fixtures."""
import argparse
import json
from pathlib import Path
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import capacity
from postgis_final_probe import (array_operands, compare_definitions, expression_evidence,
                                parse_shape, read_catalog, SESSION)
import recovery

FIXTURE = """
CREATE TABLE public.probe (v varchar COLLATE "C", n int);
ALTER TABLE public.probe ADD CONSTRAINT accepted CHECK (v::text = ANY
    (ARRAY['sample-positive'::varchar, NULL::varchar]::text[]));
CREATE INDEX selected ON public.probe (v text_pattern_ops DESC NULLS LAST)
    INCLUDE (n) WHERE v::text = ANY (ARRAY['sample-positive'::varchar, NULL::varchar]::text[]);
CREATE FUNCTION public.remember() RETURNS trigger LANGUAGE plpgsql
    AS $$ BEGIN NEW.n := TG_ARGV[0]::int; RETURN NEW; END $$;
CREATE TRIGGER remember BEFORE INSERT OR UPDATE OF v ON public.probe
    FOR EACH ROW WHEN (NEW.v IS NOT NULL) EXECUTE FUNCTION public.remember('7');
CREATE DOMAIN public.limited AS text CHECK (VALUE <> '');
CREATE TYPE public.label AS ENUM ('first','second');
"""
PREDICATE = "v::text = ANY (ARRAY['sample-positive'::varchar, NULL::varchar]::text[])"
INDEX = 'CREATE INDEX selected ON public.probe (v text_pattern_ops DESC NULLS LAST) INCLUDE (n) WHERE '
TRIGGER = ("CREATE TRIGGER remember BEFORE INSERT OR UPDATE OF v ON public.probe "
           "FOR EACH ROW WHEN (NEW.v IS NOT NULL) EXECUTE {} public.remember('7')")


def expect(condition, label):
    if not condition:
        print(label + ' FAIL', flush=True)
        raise RuntimeError(label)
    print(label + ' PASS', flush=True)


def probe(target):
    database = target.maintenance

    def query(statement):
        return json.loads(target.query(database, 'BEGIN READ ONLY; ' + SESSION + statement))

    def compare(kind, name, statement):
        return compare_definitions(target, database, kind, 'public.probe', name, statement)

    target.load(FIXTURE.encode())
    expect(query("SELECT current_setting('server_version_num')::int") == 160013, 'PG16 patch version')
    check = f'CHECK ({PREDICATE})'
    same = compare('constraint', 'accepted', check.replace('ARRAY[', 'ARRAY ['))
    info = same['expressions'][0]
    expect(same['metadata_same'] and info['same'] and all(info['resolved'][key]
           for key in ('types', 'casts', 'operators', 'functions', 'collations')),
           'CHECK catalog resolution and coordinate-only positive')
    rendered = check.replace(
        "ARRAY['sample-positive'::varchar, NULL::varchar]::text[]",
        "ARRAY[('sample-positive'::varchar)::text, (NULL::varchar)::text]")
    a, b = [array_operands(parse_shape('ALTER TABLE public.probe ADD ' + sql, 'AlterTableStmt'))[0]
            for sql in (check, rendered)]
    rendered_proof = compare('constraint', 'accepted', rendered)
    expect(a['casts'] != b['casts'] and a['constants'] == b['constants']
           and rendered_proof['expressions'][0]['same'],
           'Array-level versus element-level cast resolves to identical nodes')
    wrong = array_operands(parse_shape('ALTER TABLE public.probe ADD ' +
                          rendered.replace('sample-positive', 'changed'), 'AlterTableStmt'))[0]
    expect(a['constants'] != wrong['constants'], 'Array operand helper retains constant differences')
    cast = compare('constraint', 'accepted', check.replace('::varchar', '::text'))
    expect(cast['metadata_same'] and cast['expressions'][0]['resolved']['casts']
           and not cast['expressions'][0]['same'],
           'CHECK alternate array coercion captured')
    different = compare('constraint', 'accepted', check.replace('sample-positive', 'changed'))
    expect(not different['expressions'][0]['same'], 'CHECK changed constant rejected')
    different = compare('constraint', 'accepted', check + ' NOT VALID')
    expect(not different['metadata_same'], 'CHECK validation difference retained')
    index = compare('index', 'public.selected', INDEX + PREDICATE.replace('ARRAY[', 'ARRAY ['))
    expect(index['metadata_same'] and all(e['same'] for e in index['expressions']),
           'Index resolved partial predicate and metadata positive')
    index = compare('index', 'public.selected', INDEX.replace('NULLS LAST', 'NULLS FIRST') + PREDICATE)
    expect(not index['metadata_same'], 'Index null ordering difference retained')
    trigger = compare('trigger', 'remember', TRIGGER.format('PROCEDURE'))
    expect(trigger['metadata_same'] and all(e['same'] for e in trigger['expressions']),
           'Trigger FUNCTION and PROCEDURE resolved positive')
    trigger = compare('trigger', 'remember', TRIGGER.format('FUNCTION').replace("'7'", "'8'"))
    expect(not trigger['metadata_same'], 'Trigger changed arguments retained')
    trigger = compare('trigger', 'remember', TRIGGER.format('FUNCTION').replace('BEFORE', 'AFTER'))
    expect(not trigger['metadata_same'], 'Trigger changed timing retained')
    trigger = compare('trigger', 'remember', TRIGGER.format('FUNCTION').replace('IS NOT NULL', 'IS NULL'))
    expect(not trigger['expressions'][0]['same'], 'Trigger changed WHEN predicate retained')
    effect_a = target.query(database, """BEGIN; INSERT INTO public.probe(v) VALUES ('sample-positive')
        RETURNING n; UPDATE public.probe SET v='sample-positive',n=0 RETURNING n; ROLLBACK;""")
    effect_b = target.query(database, f"""BEGIN; DROP TRIGGER remember ON public.probe;
        {TRIGGER.format('PROCEDURE')}; INSERT INTO public.probe(v) VALUES ('sample-positive')
        RETURNING n; UPDATE public.probe SET v='sample-positive',n=0 RETURNING n; ROLLBACK;""")
    expect(effect_a == effect_b == b'7\n7\n', 'Trigger INSERT and UPDATE effects')
    result = query(f"""SELECT jsonb_build_array(
       (SELECT jsonb_agg(jsonb_build_array(p,p IS NOT FALSE,p IS TRUE) ORDER BY i)
        FROM (SELECT i, {PREDICATE} AS p FROM
        (VALUES (1,'sample-positive'::varchar COLLATE "C"), (2,'sample-negative'), (3,NULL)) s(i,v)) t),
       NULL::text = ANY (ARRAY[]::text[]), NULL::text = ALL (ARRAY[]::text[]),
       'a' = ANY (NULL::text[]), 'a' = ALL (ARRAY['a',NULL]::text[]),
       'b'=ANY (ARRAY[['a','b'],['c','d']]::text[]),
       'first'::public.label = ANY(ARRAY['first'::public.label]),
       ''::text = ANY(ARRAY['a'::public.limited]),
       'abcd'::text = ANY(ARRAY['abcd'::varchar(3)]::text[]),
       'a'::text COLLATE "C" = ANY(ARRAY['A']::text[]))::text""")
    expect(result == [[[True, True, True], [None, True, False], [None, True, False]],
                      False, True, None, None, True, True, False, False, False],
           'Array NULL empty dimensions domain enum typmod and predicate truth table')
    target.load(b'CREATE COLLATION public.folded (provider=icu,locale=\'und-u-ks-level2\',deterministic=false);')
    expect(query("""SELECT jsonb_build_array(
      'a'::text COLLATE "C" = ANY(ARRAY['A']::text[]),
      'a'::text COLLATE public.folded = ANY(ARRAY['A']::text[]),
      'a'::text OPERATOR(pg_catalog.<>) ALL(ARRAY['a','b']::text[]))::text""") == [False, True, False],
           'Array changed collation operator and quantifier')
    def require_rollback(statement, throws):
        before = query(read_catalog('constraint', 'public.probe', 'accepted'))
        try:
            compare('constraint', 'accepted', statement)
        except throws:
            return before == query(read_catalog('constraint', 'public.probe', 'accepted'))
        return False

    expect(require_rollback('CHECK (missing_column > 1)', recovery.RecoveryError),
           'Database error rollback and sanitized failure')
    expect(require_rollback(check + '; SELECT 1', ValueError), 'Unexpected statement rejected')
    expect(expression_evidence(query, None, None)['same'], 'Absent expression catalog path')
    try:
        compare_definitions(recovery.Cluster('synthetic-unmanaged', 'fixture_admin'), database,
                            'constraint', 'public.probe', 'accepted', check)
    except ValueError:
        expect(True, 'Unmanaged target rejected before DDL')
    else:
        expect(False, 'Unmanaged target rejected before DDL')


def ownership(target):
    database = target.maintenance
    target.load(b"""
      CREATE EXTENSION postgis;
      CREATE ROLE archive_owner;
      CREATE ROLE archive_reader;
      CREATE ROLE archive_delegate;
      CREATE ROLE archive_leaf;
      CREATE TABLE public.app_guard(id int PRIMARY KEY);
      INSERT INTO public.app_guard VALUES (1);
      GRANT SELECT ON public.spatial_ref_sys TO archive_reader;
      GRANT SELECT ON public.spatial_ref_sys TO archive_delegate WITH GRANT OPTION;
      SET ROLE archive_delegate;
      GRANT SELECT ON public.spatial_ref_sys TO archive_leaf;
      RESET ROLE;
    """)
    statement = """
      SELECT jsonb_build_array(
        (SELECT array_agg(pg_get_userbyid(c.relowner) ORDER BY c.relname) FROM pg_class c
         WHERE c.oid IN ('public.spatial_ref_sys'::regclass,'public.spatial_ref_sys_pkey'::regclass,
                          'public.geometry_columns'::regclass,'public.geography_columns'::regclass)),
        (SELECT array_agg(pg_get_userbyid(t.typowner) ORDER BY t.oid) FROM pg_type t
         WHERE t.typrelid IN ('public.spatial_ref_sys'::regclass,'public.geometry_columns'::regclass,
                              'public.geography_columns'::regclass)
           OR t.typelem IN (SELECT t2.oid FROM pg_type t2 WHERE t2.typrelid IN
              ('public.spatial_ref_sys'::regclass,'public.geometry_columns'::regclass,
               'public.geography_columns'::regclass))),
        (SELECT jsonb_agg(jsonb_build_array(pg_get_userbyid(a.grantor),pg_get_userbyid(a.grantee),
                   a.privilege_type,a.is_grantable) ORDER BY a.grantee,a.privilege_type,a.grantor)
         FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) a
         WHERE c.oid='public.spatial_ref_sys'::regclass),
        (SELECT jsonb_agg(to_jsonb(d) ORDER BY d.classid,d.objid,d.objsubid,d.refobjid)
         FROM pg_depend d WHERE d.refclassid='pg_extension'::regclass AND d.deptype='e'),
        pg_get_viewdef('public.geometry_columns'::regclass),
        pg_get_viewdef('public.geography_columns'::regclass),
        pg_get_indexdef('public.spatial_ref_sys_pkey'::regclass),
        (SELECT jsonb_agg(id) FROM public.app_guard),
        (SELECT array_agg(has_table_privilege(r,'public.spatial_ref_sys',p) ORDER BY r,p)
         FROM unnest(ARRAY['archive_reader','archive_delegate','archive_leaf']) r
         CROSS JOIN unnest(ARRAY['SELECT','SELECT WITH GRANT OPTION','INSERT','UPDATE','DELETE',
                                 'TRUNCATE','REFERENCES','TRIGGER']) p
         ))::text
    """
    before = json.loads(target.query(database, 'BEGIN READ ONLY; ' + SESSION + statement))
    target.load(b"""
      BEGIN;
      ALTER TABLE public.spatial_ref_sys OWNER TO archive_owner;
      ALTER VIEW public.geometry_columns OWNER TO archive_owner;
      ALTER VIEW public.geography_columns OWNER TO archive_owner;
      COMMIT;
    """)
    after = json.loads(target.query(database, 'BEGIN READ ONLY; ' + SESSION + statement))
    expected_acl = sorted([['archive_owner' if value == target.bootstrap else value
                            for value in acl[:2]] + acl[2:] for acl in before[2]])
    expect(before[0] == [target.bootstrap] * 4 and after[0] == ['archive_owner'] * 4
           and before[1] == [target.bootstrap] * 6 and after[1] == ['archive_owner'] * 6,
           'PostGIS parent owner changes table index views row types and array types')
    expect(sorted(after[2]) == expected_acl and before[3:] == after[3:],
           'PostGIS owner ACL rewrite keeps delegate chain privileges membership and application data')
    outcome = target.query(database, """BEGIN; SET ROLE archive_owner;
      REVOKE SELECT ON public.spatial_ref_sys FROM archive_leaf;
      RESET ROLE; """ + statement + '; ROLLBACK;')
    expect(json.loads(outcome)[2] == after[2], 'Wrong grantor cannot revoke delegate ACL')

    outcome = target.query(database, """BEGIN; SET ROLE archive_delegate;
      REVOKE SELECT ON public.spatial_ref_sys FROM archive_leaf;
      RESET ROLE; SET ROLE archive_owner;
      GRANT SELECT ON public.spatial_ref_sys TO archive_leaf;
      RESET ROLE; """ + statement + '; ROLLBACK;')
    alternative = json.loads(outcome)
    expect(alternative[-1] == after[-1] and alternative[2] != after[2],
           'Effective privilege equality still rejects changed grantor')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('images', nargs=2)
    parser.add_argument('--reserve-bytes', type=int, default=capacity.DEFAULT_RESERVE)
    args = parser.parse_args()
    if args.reserve_bytes < 0:
        parser.error('reserve must be nonnegative')
    for position, image in enumerate(args.images):
        with tempfile.TemporaryDirectory(prefix='data-backup-final-synthetic-') as scratch:
            with recovery.managed_storage(Path(scratch), strict_cleanup=True) as storage:
                with recovery.isolated(image, 'fixture_admin', storage, args.reserve_bytes,
                                       strict_cleanup=True) as target:
                    target.start('postgres', [])
                    if position == 0:
                        probe(target)
                    ownership(target)
        print(f'Synthetic profile {position + 1} cleanup PASS', flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Fixed test labels above are the only SQL-level output.
        print(f'Synthetic diagnostic failed ({type(exc).__name__})', file=sys.stderr)
        raise SystemExit(1) from None
