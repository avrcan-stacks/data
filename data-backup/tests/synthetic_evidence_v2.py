#!/usr/bin/env python3
"""Exercise independently collected V2 evidence and mutation rejection on real PG16."""
import argparse
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from unittest import mock
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import capture
import evidence
import evidence_v2 as v2
import offsite
import postgis_ownership
import recovery
from evidence_v2_fixtures import ARRAY_RESTORED, ARRAY_SOURCE, DDL, PARTITIONS
from synthetic_recovery_postgis import IMAGE_ID, seed, source, sql


@contextmanager
def isolated(image, root):
    with recovery.managed_storage(root, strict_cleanup=True) as storage:
        with recovery.isolated(image, 'postgres', storage, 0, strict_cleanup=True) as target:
            target.start('postgres', [])
            yield target


def evidence_on(target, dbname='postgres'):
    return v2.collect(lambda statement: recovery.read_catalog(target, dbname, statement, semantic=True))


def definition_checks(image, root):
    with ExitStack() as stack:
        first, second = [stack.enter_context(isolated(image, root)) for _ in range(2)]
        first.load((DDL + PARTITIONS).encode())
        second.load(("""
          CREATE SCHEMA shift_oid; CREATE TYPE shift_oid.burn AS ENUM ('burn');
          CREATE TABLE shift_oid.offset_table(id integer PRIMARY KEY); DROP SCHEMA shift_oid CASCADE;
        """ + DDL.replace(ARRAY_SOURCE, ARRAY_RESTORED).replace('EXECUTE FUNCTION', 'EXECUTE PROCEDURE')
             + PARTITIONS).encode())
        id_sql = "SELECT to_json('v2_fixture.state'::regtype::oid)::text"
        assert recovery.read_catalog(first, 'postgres', id_sql) != recovery.read_catalog(second, 'postgres', id_sql)
        captured = evidence_on(first)
        assert captured == evidence_on(second)
        print('PASS different OIDs, resolved array coercion, enum/domain, inheritance, FK and trigger spellings')

        def reject(label, change, undo, category):
            second.load(change.encode())
            assert captured['catalog'][category] != evidence_on(second)['catalog'][category], label
            second.load(undo.encode())
            assert captured == evidence_on(second), label
            print('PASS rejected ' + label)

        def set_check(predicate):
            return ('ALTER TABLE v2_fixture.items DROP CONSTRAINT array_check, '
                    f'ADD CONSTRAINT array_check CHECK ({predicate});')

        reject('array typmod/coercion', set_check(ARRAY_SOURCE.replace("'fixture'::varchar", "'fixture'::varchar(4)")),
               set_check(ARRAY_RESTORED), 'constraints')
        reject('array NULL element', set_check(ARRAY_SOURCE.replace('NULL::varchar', "'extra'::varchar")),
               set_check(ARRAY_RESTORED), 'constraints')
        reject('CHECK validation', set_check(ARRAY_SOURCE).rstrip(';') + ' NOT VALID;',
               set_check(ARRAY_RESTORED), 'constraints')
        partial = ('DROP INDEX v2_fixture.partial; CREATE INDEX partial ON v2_fixture.items '
                   '(label text_pattern_ops DESC NULLS LAST) INCLUDE (state) WITH (fillfactor=75) WHERE ')
        reject('partial index predicate', partial + ARRAY_SOURCE.replace("'fixture'", "'extra'") + ';',
               partial + ARRAY_SOURCE + ';', 'indexes')
        reject('index operator class', partial.replace('text_pattern_ops', 'text_ops') + ARRAY_SOURCE + ';',
               partial + ARRAY_SOURCE + ';', 'indexes')
        expression_idx = ('DROP INDEX v2_fixture.expressions; CREATE INDEX expressions ON v2_fixture.items '
                          '(lower(label) COLLATE "{}");')
        reject('index collation identity', expression_idx.format('POSIX'), expression_idx.format('C'), 'indexes')
        reject('trigger mode', 'ALTER TABLE v2_fixture.items ENABLE REPLICA TRIGGER change_note;',
               'ALTER TABLE v2_fixture.items ENABLE TRIGGER change_note;', 'triggers')
        operator_function = ('CREATE OR REPLACE FUNCTION v2_fixture.same_value(text,text) RETURNS boolean '
                             'LANGUAGE sql IMMUTABLE STRICT AS $$ SELECT $1 {} $2 $$;')
        reject('function behind the same operator and CHECK SQL',
               operator_function.format('<>'), operator_function.format('='), 'functions')

        second.load(b"""
          ALTER TABLE v2_fixture.parts DETACH PARTITION v2_fixture.parts_low;
          ALTER TABLE v2_fixture.parts ATTACH PARTITION v2_fixture.parts_low FOR VALUES FROM (0) TO (90);
        """)
        assert captured['catalog']['partitions'] != evidence_on(second)['catalog']['partitions']
        print('PASS rejected a different partition bound')

        second.load(b"""
          CREATE COLLATION v2_fixture.stale (provider=icu, locale='und', version='0');
          CREATE INDEX stale_index ON v2_fixture.items (label COLLATE v2_fixture.stale);
        """)
        current = evidence_on(second)['catalog']
        assert v2.collation_failure(current, current) == 'source_collation_version_mismatch'
        print('PASS rejected stale source collation with otherwise identical source and target evidence')


def snapshot_checks(image, root):
    name = 'data-backup-v2-snapshot-' + uuid.uuid4().hex[:12]
    with source(name, image):
        sql(name, 'postgres', 'CREATE DATABASE snapshot_case')
        sql(name, 'snapshot_case', 'CREATE TABLE public.rows(id int PRIMARY KEY); INSERT INTO public.rows VALUES (1)')
        statement = 'SELECT to_json(count(*))::text FROM public.rows'
        payload = root / 'snapshot-fixture.dump'
        with capture.snapshot(name, 'snapshot_case') as (token, query):
            assert query(statement) == 1
            sql(name, 'snapshot_case', 'INSERT INTO public.rows VALUES (2)')
            assert query(statement) == 1 and capture.sql(name, 'snapshot_case', statement) == 2
            with payload.open('xb') as stream:
                capture.docker(name, 'exec pg_dump -w -U "$POSTGRES_USER" --snapshot="$2" --create -Fc -d "$1"',
                               capture.database_arg('snapshot_case'), token, stdout=stream)
        with isolated(image, root) as target:
            target.restore(payload)
            assert recovery.read_catalog(target, 'snapshot_case', statement) == 1
        print('PASS dump and evidence share one exported snapshot during concurrent INSERT')

        run_docker = capture.docker
        fired = False

        def concurrent_ddl(container, script, *args, **kwargs):
            nonlocal fired
            if '--snapshot=' in script and args[0] == capture.database_arg('snapshot_case') and not fired:
                fired = True
                sql(name, 'snapshot_case', 'ALTER TABLE public.rows ADD COLUMN changed integer')
            return run_docker(container, script, *args, **kwargs)

        with (mock.patch.object(capture, 'CLUSTERS', ((name, 16),)),
              mock.patch.object(capture, 'docker', side_effect=concurrent_ddl)):
            try:
                capture.capture(root / 'drift-capture', 0)
            except capture.InventoryDrift:
                assert fired
            else:
                raise RuntimeError('concurrent DDL produced a complete capture')
        assert not list((root / 'drift-capture').rglob('CAPTURE_COMPLETE'))
        print('PASS concurrent DDL invalidates the V2 stage')


def owner_checks(image, root):
    name = 'data-backup-v2-owner-' + uuid.uuid4().hex[:12]
    with (source(name, image), mock.patch.object(capture, 'CLUSTERS', ((name, 16),))):
        seed(name, ('modern',), '3.6.2', extra_member_grant=True)
        stage = capture.capture(root / 'member-capture', 0)
    inventory, version = capture.read_inventory(stage, capture.verify(stage))
    assert version == 2
    metadata = inventory[name]
    db = next(row for row in metadata['databases'] if row['name'] == 'modern')
    with recovery.managed_storage(root, strict_cleanup=True) as storage:
        with recovery.isolated(image, metadata['roles']['bootstrap'], storage, 0, strict_cleanup=True) as target:
            recovery.prepare_target(target, stage / name, metadata, 16, None, [])
            target.restore(stage / name / db['file'])

            def query(statement):
                return recovery.read_catalog(target, 'modern', statement, semantic=True)

            expected = db['evidence']['objects']
            actual = query(evidence.OBJECTS_V2)
            differences = [(a, b) for a, b in zip(expected, actual, strict=True) if a[2] != b[2]]
            assert len(differences) == 34 and sum(a[3] != b[3] for a, b in differences) == 3
            original = target.query_script
            injected_runs = []

            def injected(database, script):
                guard = script.rfind(b'SELECT 1 /')
                injected_runs.append(guard)
                return original(database, script[:guard] +
                                b'GRANT UPDATE ON public.spatial_ref_sys TO fixture_reader;\n' + script[guard:])

            def run_repair(archived=expected, globals_=metadata):
                return postgis_ownership.repair(
                    target, 'modern', archived, globals_, db['extensions'], query,
                    objects_sql=evidence.OBJECTS_V2,
                    archived_members=db['evidence_v2']['catalog']['postgis_members'])

            def rejected(label, call):
                try:
                    call()
                except (postgis_ownership.RepairError, recovery.RecoveryError):
                    pass
                else:
                    raise RuntimeError(label)
                print('PASS rejected ' + label)

            with mock.patch.object(target, 'query_script', side_effect=injected):
                rejected('unexpected post-transfer grant and rolled back owners and ACLs', run_repair)
            assert len(injected_runs) == 1 and injected_runs[0] > 0 and query(evidence.OBJECTS_V2) == actual

            for statement, label in (
                ('ALTER EXTENSION postgis DROP VIEW public.geography_columns', 'wrong extension membership'),
                ('ALTER VIEW public.geography_columns OWNER TO fixture_reader', 'unexpected restored owner'),
                ('GRANT UPDATE ON public.spatial_ref_sys TO fixture_reader', 'extra grant'),
                ('GRANT SELECT ON public.spatial_ref_sys TO fixture_reader WITH GRANT OPTION', 'changed grant option'),
                ('REVOKE SELECT ON public.spatial_ref_sys FROM fixture_reader', 'missing privilege'),
            ):
                target.query('modern', statement)
                rejected(label, run_repair)
                target.restore(stage / name / db['file'])
                assert query(evidence.OBJECTS_V2) == actual
            roles = metadata['roles']
            absent = {**roles, 'roles': {k: v for k, v in roles['roles'].items() if k != 'fixture_owner'}}
            rejected('missing archived role', lambda: run_repair(globals_={**metadata, 'roles': absent}))
            unrelated = [list(row) for row in expected]
            extra = next(row for row in unrelated if row[:2] == ['relation','public.spatial_ref_sys'])
            extra[1] = 'public.unrelated'
            assert run_repair(archived=unrelated) is False
            assert query(evidence.OBJECTS_V2) == actual
            print('PASS unrelated member identity does not authorize ownership DDL')

            assert run_repair()
            assert run_repair() is False
            # The existing archived evidence includes proven explicit/default ACL
            # representations outside the repair scope. The verifier checks them separately.
            assert evidence_on(target, 'modern')['catalog'] == db['evidence_v2']['catalog']
            print('PASS V2 transactional owner repair and exact archived effective ACL evidence')

    repo = str(root / 'member-borg')
    env = dict(os.environ, BORG_PASSPHRASE='synthetic-repository-only', BORG_CACHE_DIR=str(root/'member-cache'),
               BORG_CONFIG_DIR=str(root/'member-config'), BORG_SECURITY_DIR=str(root/'member-security'))
    offsite.borg(['init','--encryption=repokey-blake2',repo], env)
    ident = offsite.repository_id(repo, env)
    state = offsite.archive(stage, root, repo, ident, env, datetime(2026,1,1,tzinfo=timezone.utc))
    result = {}
    def record(report):
        result.clear()
        result.update(json.loads(json.dumps(report)))

    restored = recovery.recover(state, root, repo, ident, env, ((name,16),), {name:image}, record=record)
    assert restored['database_count'] == 3 and result['evidence_version'] == 2
    assert sum(row.get('ownership_repair') == 'PASS' for row in result['databases']) == 1
    assert result['extraction_cleanup'] == 'PASS'
    print('PASS encrypted V2 PostGIS archive, ownership repair and complete three-database recovery')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image')
    args = parser.parse_args()
    if not IMAGE_ID.fullmatch(args.image):
        parser.error('fixtures require an immutable image ID')
    with tempfile.TemporaryDirectory(prefix='v2-fixture-') as name:
        root = Path(name)
        definition_checks(args.image, root)
        snapshot_checks(args.image, root)
        owner_checks(args.image, root)


if __name__ == '__main__':
    main()
