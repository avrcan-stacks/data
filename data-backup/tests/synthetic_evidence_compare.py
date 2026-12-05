#!/usr/bin/env python3
"""Disposable PostgreSQL 16/18/19 CHECK/ACL representation regression tests."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import time
import uuid
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evidence
import evidence_compare
import recovery
from synthetic_postgres import IMAGES
from test_evidence_compare import CHECK_PAIRS, CHECK_DIFFERENCES


def docker(*args, stdin=None):
    return subprocess.run(['docker', *args], input=stdin, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout


def main():
    for image, major in IMAGES:
        name = f'data-backup-corr-synthetic-{major}-{uuid.uuid4().hex[:12]}'
        try:
            docker('run','-d','--pull=never','--name',name,'--network=none',
                   '--security-opt=no-new-privileges','--tmpfs','/tmp:rw,mode=1777,size=256m',
                   '-e','PGDATA=/tmp/pgdata','-e','POSTGRES_USER=postgres',
                   '-e','POSTGRES_PASSWORD=synthetic-only',image)
            target = recovery.Cluster(name, 'postgres')
            for _ in range(60):
                if subprocess.run(['docker','exec',name,'pg_isready'], stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL).returncode == 0:
                    break
                time.sleep(1)
            else:
                raise RuntimeError('synthetic target not ready')
            target.query('postgres', 'CREATE ROLE synthetic_owner; CREATE ROLE synthetic_reader; CREATE ROLE synthetic_other;')
            docker('exec',name,'createdb','-U','postgres','synthetic_source')
            docker('exec',name,'createdb','-U','postgres','synthetic_restored')
            statements = ['CREATE SCHEMA synthetic AUTHORIZATION synthetic_owner',
                          'CREATE SCHEMA custom',
                          "CREATE FUNCTION custom.first(integer) RETURNS integer LANGUAGE sql AS 'SELECT $1'",
                          "CREATE FUNCTION custom.second(integer) RETURNS integer LANGUAGE sql AS 'SELECT -$1'",
                          'SET ROLE synthetic_owner',
                          'CREATE TABLE synthetic.items(x integer, label text, "Mixed Name" integer, "mixed name" integer)']
            for index, (definition, _) in enumerate(CHECK_PAIRS):
                statements.append(f'ALTER TABLE synthetic.items ADD CONSTRAINT check_{index} {definition}')
            statements += ['GRANT ALL ON SCHEMA synthetic TO synthetic_owner',
                           'GRANT ALL ON synthetic.items TO synthetic_owner']
            target.query('synthetic_source', ';'.join(statements))

            def query(db):
                return lambda sql: json.loads(target.query(db,
                    'BEGIN READ ONLY; SET LOCAL search_path=pg_catalog; '
                    'SET LOCAL standard_conforming_strings=on; ' + sql))

            source_query, restored_query = query('synthetic_source'), query('synthetic_restored')
            captured = evidence.database(source_query, [])
            dump = docker('exec',name,'pg_dump','-U','postgres','-Fc','-d','synthetic_source')
            docker('exec','-i',name,'pg_restore','-U','postgres','--exit-on-error',
                   '-d','synthetic_restored',stdin=dump)
            restored = evidence.database(restored_query, [])
            assert evidence_compare.database_equal(captured,restored,major,restored_query)
            explicit_rows = [r for r in captured['objects'] if r[:2] in
                             (['schema','synthetic'],['relation','synthetic.items'])]
            assert len(explicit_rows) == 2 and all(r[3] for r in explicit_rows)
            actual_rows = [r for r in restored['objects'] if r[:2] in
                           (['schema','synthetic'],['relation','synthetic.items'])]
            assert all(r[3] is None for r in actual_rows)

            # Historical-style CHECK texts exist only in memory. The archived
            # synthetic source evidence and all manifests remain untouched.
            historical = copy.deepcopy(captured)
            for row in historical['objects']:
                if row[0] == 'constraint' and row[1].startswith('synthetic.items:check_'):
                    definition = row[4]
                    suffix = ' NO INHERIT' if definition.endswith(' NO INHERIT') else ''
                    body = definition.removesuffix(suffix) if suffix else definition
                    assert body.startswith('CHECK (') and body.endswith(')')
                    row[4] = 'CHECK (((' + body[len('CHECK ('):-1] + ')))' + suffix
            before = copy.deepcopy((historical,restored))
            assert historical != restored
            recovery.compare_database_evidence(target,'synthetic',major,
                {'name':'synthetic_restored','evidence':historical},restored,'synthetic fixture')
            assert before == (historical,restored)
            print(f'PASS PostgreSQL {major}: dump/restore explicit schema/table defaults to catalog NULL; '
                  '8 CHECK structural positives including quotes, literals, casts, NULL, functions, collation')

            # Real PostgreSQL parses and deparses each supported negative pair.
            negatives = 0
            for index, (left,right) in enumerate(CHECK_DIFFERENCES):
                if index == 12 and major == 16:  # NOT ENFORCED is newer syntax.
                    continue
                rows = []
                for definition in (left,right):
                    target.query('synthetic_restored', 'ALTER TABLE synthetic.items DROP CONSTRAINT IF EXISTS negative; '
                                 'ALTER TABLE synthetic.items ADD CONSTRAINT negative ' + definition)
                    rows.append(restored_query("SELECT to_json(pg_get_constraintdef(oid)) FROM pg_constraint "
                                               "WHERE conrelid='synthetic.items'::regclass AND conname='negative'"))
                assert not evidence_compare.checks_equal(*rows,major)
                negatives += 1
            target.query('synthetic_restored','ALTER TABLE synthetic.items DROP CONSTRAINT negative')
            print(f'PASS PostgreSQL {major}: {negatives} real parsed/deparsed meaningful CHECK differences rejected')

            # Privilege changes on the restored target must remain failures.
            baseline = copy.deepcopy(historical)
            acl_cases = [
                ('GRANT USAGE ON SCHEMA synthetic TO PUBLIC', 'REVOKE USAGE ON SCHEMA synthetic FROM PUBLIC'),
                ('GRANT USAGE ON SCHEMA synthetic TO synthetic_reader', 'REVOKE USAGE ON SCHEMA synthetic FROM synthetic_reader'),
                ('GRANT USAGE ON SCHEMA synthetic TO synthetic_reader WITH GRANT OPTION', 'REVOKE USAGE ON SCHEMA synthetic FROM synthetic_reader CASCADE'),
                ('GRANT SELECT(x) ON synthetic.items TO synthetic_reader', 'REVOKE SELECT(x) ON synthetic.items FROM synthetic_reader'),
                ('GRANT SELECT ON synthetic.items TO synthetic_reader', 'REVOKE SELECT ON synthetic.items FROM synthetic_reader'),
                ('REVOKE ALL ON SCHEMA synthetic FROM synthetic_owner', 'GRANT ALL ON SCHEMA synthetic TO synthetic_owner'),
                ('REVOKE ALL ON synthetic.items FROM synthetic_owner', 'GRANT ALL ON synthetic.items TO synthetic_owner'),
                ('ALTER SCHEMA synthetic OWNER TO synthetic_other', 'ALTER SCHEMA synthetic OWNER TO synthetic_owner'),
            ]
            for apply, undo in acl_cases:
                target.query('synthetic_restored',apply)
                actual = evidence.database(restored_query,[])
                assert not evidence_compare.database_equal(baseline,actual,major,restored_query)
                target.query('synthetic_restored',undo)
            # Revocation creates an explicitly empty ACL, collapsed to null in
            # legacy JSON. The catalog guard must still reject the transition.
            target.query('synthetic_restored','REVOKE ALL ON SCHEMA synthetic FROM synthetic_owner')
            actual = evidence.database(restored_query,[])
            assert next(r for r in actual['objects'] if r[:2] == ['schema','synthetic'])[3] is None
            assert not evidence_compare.database_equal(baseline,actual,major,restored_query)
            print(f'PASS PostgreSQL {major}: 9 ACL/owner/column/PUBLIC/grant-option/revocation negatives rejected, '
                  'including legacy empty-ACL ambiguity')
        finally:
            docker('rm','-f','-v',name)
    print('PASS all representation targets removed; synthetic data only')


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError:
        # Never print arbitrary PostgreSQL/Docker diagnostics.
        raise SystemExit('FAIL synthetic representation fixture subprocess') from None
