#!/usr/bin/env python3
"""Exercise mixed PostGIS recovery and failure isolation with synthetic data only."""
import argparse
from contextlib import contextmanager
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from unittest import mock
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capture
import evidence
import offsite
import postgis_ownership
import recovery
from recovery_images import IMAGE_ID, PROFILE_SQL, legacy_postgis_contract, verify_identity


OLD_ACL = 'public._st_concavehull(geometry)'
STANDALONE = 'public.st_asgeojson(record,text,integer,boolean,text)'
LEGACY_DATABASES = ('legacy_conflict', 'legacy_acl')
SIGNALS = """
SELECT jsonb_build_array(
 (SELECT jsonb_agg(jsonb_build_array(p.oid::regprocedure::text, pg_get_userbyid(p.proowner),
        (SELECT jsonb_agg(a::text ORDER BY a::text COLLATE "C") FROM unnest(p.proacl) a),
        (SELECT e.extname FROM pg_depend d JOIN pg_extension e ON e.oid=d.refobjid
         WHERE d.classid='pg_proc'::regclass AND d.objid=p.oid
         AND d.refclassid='pg_extension'::regclass AND d.deptype='e')
        ) ORDER BY p.oid::regprocedure::text COLLATE "C")
  FROM pg_proc p WHERE p.oid IN ('public._st_concavehull(public.geometry)'::regprocedure,
                                'public.st_asgeojson(record,text,integer,boolean,text)'::regprocedure)),
 (SELECT encode(public.ST_AsEWKB(geom),'hex') FROM public.spatial_sample),
 (SELECT encode(public.ST_AsEWKB(geog::public.geometry),'hex') FROM public.spatial_sample),
 (SELECT topo.srid FROM topology.topology topo WHERE topo.name='fixture_topology'),
 (SELECT jsonb_build_array(last_value,is_called) FROM topology.topology_id_seq),
 (SELECT jsonb_build_array(last_value,is_called) FROM public.spatial_sample_id_seq),
 (SELECT count(*) FROM public.spatial_ref_sys WHERE srid=899999),
 (SELECT count(*) FROM tiger.geocode_settings WHERE name='fixture_geocode_setting')
)::text
"""
SETTINGS = """
SELECT coalesce(jsonb_agg(s.setconfig ORDER BY s.setrole), '[]')::text
FROM pg_db_role_setting s JOIN pg_database d ON d.oid=s.setdatabase
WHERE d.datname='modern' AND s.setrole=0
"""


def docker(*args):
    return recovery.docker(*args)


@contextmanager
def source(name, image, *settings):
    docker('run', '-d', '--pull=never', '--network=none', '--name', name,
           '--security-opt=no-new-privileges', '--tmpfs', '/tmp:rw,mode=1777,size=256m',
           '-e', 'PGDATA=/tmp/pgdata', '-e', 'POSTGRES_USER=postgres',
           '-e', 'POSTGRES_PASSWORD=synthetic-only', image, '-c', 'listen_addresses=', *settings)
    try:
        # The entrypoint starts a temporary server. Wait for the final postmaster.
        for _ in range(60):
            result = subprocess.run(['docker', 'exec', name, 'sh', '-ec',
                                     'test "$(cat /proc/1/comm)" = postgres && pg_isready -q'],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            if result.returncode == 0:
                break
            time.sleep(1)
        else:
            raise RuntimeError('synthetic source did not become ready')
        yield
    finally:
        docker('rm', '-f', '-v', name)


def sql(name, database, statement):
    outcome = subprocess.run(
        ['docker', 'exec', name, 'psql', '-X', '-qAt', '-v', 'ON_ERROR_STOP=1', '-v', 'VERBOSITY=verbose',
         '-U', 'postgres', '-d', capture.database_arg(database), '-c', statement],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if outcome.returncode:
        match = re.search(rb'^ERROR:\s+([A-Z0-9]{5}): ', outcome.stderr, re.MULTILINE)
        state = match[1].decode('ascii') if match else 'unknown'
        raise RuntimeError(f'synthetic SQL failed (SQLSTATE {state})')
    return outcome.stdout


def verify_image(image, version):
    verify_identity(docker, image, ('linux', 'amd64'))
    legacy = version == '3.4.3'
    codename = 'bullseye' if legacy else 'bookworm'
    gdal = 'libgdal28' if legacy else 'libgdal32'
    name = f'data-backup-synth-image-{uuid.uuid4().hex[:12]}'
    database = 'extension_probe'
    preload = 'pg_cron' if legacy else 'pg_cron,vchord'
    expected = {
        'postgis': (version, []),
        'postgis_raster': (version, ['postgis']),
        'postgis_sfcgal': (version, ['postgis']),
        'postgis_topology': (version, ['postgis']),
        'fuzzystrmatch': ('1.2', []),
        'postgis_tiger_geocoder': (version, ['fuzzystrmatch', 'postgis']),
        'pg_cron': ('1.6', []),
        'vector': ('0.8.2', []),
    }
    if not legacy:
        expected['vchord'] = ('1.1.1', ['vector'])
    libraries = ['postgis-3', 'postgis_raster-3', 'postgis_sfcgal-3', 'postgis_topology-3',
                 'fuzzystrmatch', 'pg_cron', 'vector']
    if not legacy:
        libraries.append('vchord')
    with source(name, image, '-c', f'shared_preload_libraries={preload}',
                '-c', 'cron.launch_active_jobs=off', '-c', f'cron.database_name={database}'):
        provenance = docker('exec', name, 'sh', '-ec', '''
            . /etc/os-release
            test "$VERSION_CODENAME" = "$1"
            postgres --version
            dpkg-query -W postgresql-16 postgresql-client-16 libpq5 \
                postgresql-16-postgis-3 postgresql-16-postgis-3-scripts \
                postgresql-16-cron postgresql-16-pgvector libc6 "$2" libsfcgal1 libgeos-c1v5
            shift 2
            for library do
                links=$(ldd "$(pg_config --pkglibdir)/$library.so")
                if printf '%s\\n' "$links" | grep -q 'not found'; then
                    printf '%s\\n' "$links" >&2
                    exit 1
                fi
            done
        ''', 'verify-image', codename, gdal, *libraries)
        sql(name, 'postgres', f'CREATE DATABASE {database} TEMPLATE template0')
        assert sql(name, database, 'SHOW server_version_num').strip() == b'160013'
        profile = json.loads(sql(name, database, PROFILE_SQL))
        assert profile['major'] == 16
        if legacy:
            assert 'vchord' not in profile['extensions']
        for extension, (extension_version, dependencies) in expected.items():
            default, _, required = profile['extensions'][extension]
            assert (default, sorted(required)) == (extension_version, dependencies), extension
            sql(name, database, f'CREATE EXTENSION {extension}')
        installed = {ext['name']: ext['version'] for ext in
                     json.loads(sql(name, database, capture.EXTENSIONS))}
        assert all(installed[extension] == spec[0] for extension, spec in expected.items())
        if legacy:
            assert sql(name, database, legacy_postgis_contract()).strip() == b'true'
        print(f'PASS {image} linux/amd64 {codename}: {installed}', flush=True)
        print(provenance.decode().strip(), flush=True)


def seed(name, databases, version, *, extra_member_grant=False):
    sql(name, 'postgres', 'CREATE ROLE fixture_owner; CREATE ROLE fixture_reader; '
        'CREATE ROLE fixture_member; GRANT fixture_reader TO fixture_member;')
    for database in databases:
        sql(name, 'postgres', f'CREATE DATABASE {database} OWNER fixture_owner')
        sql(name, database, 'CREATE EXTENSION postgis')
        found = capture.sql(name, database, capture.EXTENSIONS)
        assert [ext['version'] for ext in found if ext['name'] == 'postgis'] == [version]
    changed = 'modern' if version == '3.6.2' else 'legacy_acl'
    assert changed in databases
    sql(name, changed, """
        ALTER TABLE public.spatial_ref_sys OWNER TO fixture_owner;
        ALTER VIEW public.geometry_columns OWNER TO fixture_owner;
        ALTER VIEW public.geography_columns OWNER TO fixture_owner;
    """)
    if extra_member_grant:
        sql(name, changed, """
            SET ROLE fixture_owner;
            GRANT SELECT ON public.spatial_ref_sys, public.geometry_columns, public.geography_columns
              TO fixture_reader;
        """)
    if version == '3.6.2':
        sql(name, 'postgres', 'GRANT CONNECT, TEMPORARY ON DATABASE modern TO PUBLIC; '
            'ALTER DATABASE modern SET statement_timeout TO 5000')
        return
    for database in databases:
        sql(name, database, f'GRANT EXECUTE ON FUNCTION {OLD_ACL} TO fixture_reader WITH GRANT OPTION')
    sql(name, 'legacy_conflict', f'''
        CREATE FUNCTION {STANDALONE} RETURNS text LANGUAGE plpgsql IMMUTABLE AS $fixture$ BEGIN RETURN $5; END $fixture$;
        ALTER FUNCTION {STANDALONE} OWNER TO fixture_owner;
        REVOKE EXECUTE ON FUNCTION {STANDALONE} FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION {STANDALONE} TO fixture_reader WITH GRANT OPTION;
        CREATE EXTENSION postgis_topology;
        CREATE EXTENSION postgis_tiger_geocoder CASCADE;
        SELECT topology.CreateTopology('fixture_topology',4326);
        CREATE TABLE public.spatial_sample (
            id int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            geom public.geometry(Point,4326), geog public.geography(Point,4326));
        ALTER TABLE public.spatial_sample OWNER TO fixture_owner;
        INSERT INTO public.spatial_sample (geom, geog) VALUES (
            public.ST_SetSRID(public.ST_MakePoint(1,2),4326),
            public.ST_SetSRID(public.ST_MakePoint(3,4),4326)::public.geography);
        INSERT INTO public.spatial_ref_sys(srid, auth_name, auth_srid, srtext, proj4text)
          VALUES (899999,'fixture',899999,'fixture','+proj=longlat');
        INSERT INTO tiger.geocode_settings(name, setting, unit, category, short_desc)
          VALUES ('fixture_geocode_setting','true','boolean','fixture','fixture');
    ''')


def mixed_stage(stage, legacy, modern):
    inventory = json.loads((stage / 'inventory.json').read_text())
    old, new = inventory[legacy], inventory[modern]
    assert old['roles'] == new['roles']
    assert old['tablespace_metadata'] == new['tablespace_metadata']
    imported = []
    next_dump = sum(db['allow_connections'] for db in new['databases'])
    for db in old['databases']:
        if db['name'] not in LEGACY_DATABASES:
            continue
        file = f'db-{next_dump:04d}.dump'
        shutil.copyfile(stage / legacy / db['file'], stage / modern / file)
        next_dump += 1
        imported.append(dict(db, file=file))
        new['database_metadata'][db['name']] = old['database_metadata'][db['name']]
    new['databases'] = imported + new['databases']
    inventory.pop(legacy)
    shutil.rmtree(stage / legacy)
    write_fixture_manifest(stage, inventory)
    return inventory


def write_fixture_manifest(stage, inventory):
    (stage / 'inventory.json').write_text(json.dumps(inventory, sort_keys=True))
    (stage / 'SHA256SUMS.json').write_text(json.dumps(capture.manifest(stage), sort_keys=True))
    capture.verify(stage)


def fixture_archive(stage, scratch, repository, repo_id, env, day):
    return {
        **offsite.archive(stage, scratch, str(repository), repo_id, env, dt.datetime(2025, 1, day, tzinfo=dt.timezone.utc)),
        'database_count': 5,
    }


def exercise(legacy_id, modern_id):
    nonce = uuid.uuid4().hex[:12]
    legacy, modern = (f'data-backup-synth-mixed-{nonce}-{suffix}' for suffix in ('old', 'new'))
    with (tempfile.TemporaryDirectory(prefix='postgis-recovery-fixture-') as name,
          source(legacy, legacy_id), source(modern, modern_id)):
        root = Path(name)
        seed(legacy, LEGACY_DATABASES, '3.4.3')
        seed(modern, ('modern',), '3.6.2')
        expected_spatial = capture.sql(legacy, 'legacy_conflict', 'SET search_path=pg_catalog; ' + SIGNALS)
        expected_settings = capture.sql(modern, 'postgres', SETTINGS)
        assert len(expected_settings) == 1
        with mock.patch.object(capture, 'CLUSTERS', ((legacy, 16), (modern, 16))):
            stage = capture.capture(root / 'captures', 0, evidence_version=1)
        inventory = mixed_stage(stage, legacy, modern)
        db_meta = inventory[modern]['database_metadata']['modern']
        assert db_meta[-1]
        repo = root / 'repository'
        env = dict(os.environ, BORG_PASSPHRASE='synthetic-repository-only', BORG_CACHE_DIR=str(root/'cache'),
                   BORG_CONFIG_DIR=str(root/'config'), BORG_SECURITY_DIR=str(root/'security'))
        offsite.borg(['init', '--encryption=repokey-blake2', str(repo)], env)
        repo_id = offsite.repository_id(str(repo), env)
        state = fixture_archive(stage, root, repo, repo_id, env, 1)
        result = {}
        def record(report):
            result.clear()
            result.update(json.loads(json.dumps(report)))

        verify = recovery.verify_one_database
        seen = set()
        def verify_fixture(target, path, metadata, major, db, on_mismatch):
            if db['name'] in ('modern', 'legacy_acl'):
                def query(statement):
                    return recovery.read_catalog(target, db['name'], statement)

                actual = {tuple(row[:2]): row for row in query(evidence.OBJECTS)}
                changed = [(row, actual[tuple(row[:2])]) for row in db['evidence']['objects']
                           if row[2] != actual[tuple(row[:2])][2]]
                assert len(changed) == 34
                grants = [(a, b) for a, b in changed if a[3] != b[3]]
                assert len(grants) == 3
                for a, b in grants:
                    before, after = postgis_ownership.acl(query, b[3]), postgis_ownership.acl(query, a[3])
                    assert len(before) == len(after) == 8
                    assert sorted([a[2], *t[1:]] for t in before) == sorted(after)
                    assert all(t[0] == b[2] for t in before)
            repaired = verify(target, path, metadata, major, db, on_mismatch)
            if db['name'] == 'legacy_conflict':
                assert recovery.read_catalog(target, db['name'], SIGNALS) == expected_spatial
                seen.add('spatial_and_privilege_signals')
            elif db['name'] == 'modern':
                assert recovery.read_catalog(target, target.maintenance, """
                    SELECT to_json(datacl IS NULL)::text FROM pg_database WHERE datname='modern'
                """) is True
                assert recovery.read_catalog(target, target.maintenance, SETTINGS) == expected_settings
                seen.add('explicit_default_to_catalog_null')
            return repaired

        def recover(archive, candidates):
            return recovery.recover(archive, root, str(repo), repo_id, env, ((modern, 16),),
                                    {modern: candidates}, record=record)
        with mock.patch.object(recovery, 'verify_one_database', side_effect=verify_fixture):
            legacy_receipt = {k: v for k, v in state.items() if k != 'evidence_version'}
            assert recover(legacy_receipt, [modern_id, legacy_id])['database_count'] == 5
        assert result['result'] == result['extraction_cleanup'] == 'PASS' and result['evidence_version'] == 1
        assert seen == {'spatial_and_privilege_signals', 'explicit_default_to_catalog_null'}
        by_dump = {db['name']: db['file'] for db in inventory[modern]['databases'] if db['allow_connections']}
        rows = {row['database_token']: row for row in result['databases']}
        assert all(rows[by_dump[db]]['image_id'] == legacy_id for db in LEGACY_DATABASES)
        assert rows[by_dump['modern']]['image_id'] == modern_id
        assert {k for k, row in rows.items() if row.get('ownership_repair') == 'PASS'} == {
            by_dump['modern'], by_dump['legacy_acl']}
        print('PASS five mixed-version databases, exact PostGIS defaults, routine memberships, grants and grant options, '
              'geometry, geography, spatial-reference, topology and tiger data, sequence state, '
              'database settings and catalog-proven database ACL', flush=True)
        print('PASS V1 archived PostGIS repair of 68 owner entries and six ACL rows with 48 grantor tuples', flush=True)

        try:
            recover(state, [modern_id])
        except recovery.RecoveryError as exc:
            assert '3 of 5 databases passed' in str(exc)
        else:
            raise RuntimeError('missing legacy candidate was accepted')
        assert result['result'] == 'FAIL'
        assert all(row['pg_restore'] == 'NOT TESTED' for row in result['databases'][:2])
        assert all(row['result'] == 'PASS' for row in result['databases'][2:])
        print('PASS missing compatible image rejected and later databases independently verified', flush=True)

        # A separate synthetic archive with deliberately incorrect evidence
        # forces both historical pg_restore errors and a substantive ACL failure.
        negative = root / 'negative-synthetic-capture'
        shutil.copytree(stage, negative)
        for db in inventory[modern]['databases']:
            if db['name'] in LEGACY_DATABASES:
                for extension in db['extensions']:
                    if extension['name'] in ('postgis', 'postgis_topology', 'postgis_tiger_geocoder'):
                        extension['version'] = '3.6.2'
        db_meta[-1] = ['fixture_member=c/fixture_owner']
        write_fixture_manifest(negative, inventory)
        state_negative = fixture_archive(negative, root, repo, repo_id, env, 2)
        try:
            recover(state_negative, [modern_id, legacy_id])
        except recovery.RecoveryError as exc:
            assert '2 of 5 databases passed' in str(exc)
        else:
            raise RuntimeError('strict or substantive evidence failures were accepted')
        rows = {row['database_token']: row for row in result['databases']}
        failed = [rows[by_dump[db]] for db in LEGACY_DATABASES]
        assert [row['failure'] for row in failed] == ['duplicate_function', 'undefined_function']
        assert all(row['pg_restore'] == 'FAIL' and row['evidence'] == 'NOT TESTED' for row in failed)
        assert rows[by_dump['modern']]['pg_restore'] == 'PASS'
        assert rows[by_dump['modern']]['failure'] == 'database_metadata'
        assert rows[by_dump['postgres']]['result'] == rows[by_dump['template1']]['result'] == 'PASS'
        assert all(row['cleanup'] == 'PASS' for row in rows.values())
        assert result['result'] == 'FAIL' and result['extraction_cleanup'] == 'PASS'
        assert not list(root.glob('data-recovery-*'))
        print('PASS both real strict failures and a substantive ACL discrepancy stayed failed, '
              'other databases passed in clean targets, aggregate failed, and scratch was removed', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--legacy-image', required=True)
    parser.add_argument('--modern-image', required=True)
    args = parser.parse_args()
    if not all(IMAGE_ID.fullmatch(image) for image in (args.legacy_image, args.modern_image)):
        parser.error('fixtures require immutable image IDs')
    verify_image(args.legacy_image, '3.4.3')
    verify_image(args.modern_image, '3.6.2')
    exercise(args.legacy_image, args.modern_image)
