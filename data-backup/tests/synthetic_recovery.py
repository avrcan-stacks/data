#!/usr/bin/env python3
"""Exercise the actual monthly verifier on all three supported versions."""
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from unittest import mock
import uuid
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capacity
import capture
import offsite
import integrity
import recovery
from synthetic_postgres import IMAGES
from evidence_v2_fixtures import DDL, PARTITIONS


def docker(*args):
    return subprocess.run(['docker', *args], check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout


def cleanup_regressions(root, image):
    unrelated = root / 'unrelated'
    unrelated.mkdir()
    sentinel = unrelated / 'keep'
    sentinel.write_text('leave intact')
    for mode in ('success', 'failure', 'stopped', 'signal'):
        expected = {'failure': 'injected restore failure', 'signal': 'recovery interrupted'}.get(mode)
        try:
            with recovery.managed_storage(root) as storage:
                with recovery.isolated(image, 'postgres', storage) as target:
                    target.execute('mkdir', '-m', '700', '/tmp/recovery-space-0000')
                    tablespace = storage / 'recovery-space-0000'
                    metadata = tablespace.stat()
                    assert metadata.st_uid == 999 and stat.S_IMODE(metadata.st_mode) == 0o700
                    assert os.geteuid() != metadata.st_uid
                    try:
                        shutil.rmtree(tablespace)
                    except PermissionError:
                        pass
                    else:
                        raise AssertionError('host user can traverse the PostgreSQL-owned directory')
                    target.execute('ln', '-s', str(sentinel), '/tmp/unsafe-absolute-link')
                    target.execute('ln', '-s', '../unrelated', '/tmp/unsafe-relative-link')
                    assert set(p.name for p in storage.iterdir()) >= {'recovery-pgdata', tablespace.name}
                    if mode == 'failure':
                        raise recovery.RecoveryError(expected)
                    if mode == 'stopped':
                        docker('kill', target.name)
                        assert docker('inspect', '--format', '{{.State.Running}}', target.name).strip() == b'false'
                    if mode == 'signal':
                        os.kill(os.getpid(), signal.SIGTERM)
        except recovery.RecoveryError as exc:
            assert expected is not None and str(exc) == expected, str(exc)
        else:
            assert expected is None
        assert not storage.exists()
        assert sentinel.read_text() == 'leave intact'
        assert not docker('container', 'ls', '-aq', '--filter', f'id={target.name}').strip()
    print(f'PASS uid {os.geteuid()} cleanup of uid 999 mode-0700 PGDATA and tablespaces on success, failure, container stop and SIGTERM')


def main():
    if os.geteuid() in (0, 999):
        raise RuntimeError('run the recovery fixture as a non-root host user distinct from PostgreSQL uid 999')
    signal.signal(signal.SIGTERM, recovery.terminate)
    names = []
    runid = uuid.uuid4().hex[:12]
    try:
        for image, major in IMAGES:
            name = f'data-backup-synth-{runid}-source-{major}'
            args = ['-c', "listen_addresses="]
            if major == 18:
                args += ['-c', 'shared_preload_libraries=vchord']
            if major in (16, 19):
                args += ['-c', 'shared_preload_libraries=pg_cron', '-c', 'cron.launch_active_jobs=off',
                         '-c', 'cron.database_name=synthetic_db']
            docker('run', '-d', '--pull=never', '--name', name, '--network=none',
                   '--security-opt=no-new-privileges', '--tmpfs', '/tmp:rw,mode=1777,size=256m',
                   '-e', 'PGDATA=/tmp/pgdata', '-e', 'POSTGRES_USER=postgres',
                   '-e', 'POSTGRES_PASSWORD=synthetic-only', image, *args)
            names.append((name, major))
        for name, major in names:
            def sql(database, statement):
                return docker('exec', name, 'psql', '-X', '-qAt', '-v', 'ON_ERROR_STOP=1', '-U',
                              'postgres', '-d', database, '-c', statement)
            for _ in range(60):
                # The image entrypoint also starts a transient postmaster
                # during initialization. Wait for the final postgres PID 1.
                ready = subprocess.run(['docker', 'exec', name, 'sh', '-ec',
                                        'test "$(cat /proc/1/comm)" = postgres && pg_isready -q'],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if ready.returncode == 0:
                    break
                time.sleep(1)
            else:
                raise RuntimeError('synthetic container was not ready')
            docker('exec', '--user=postgres', name, 'mkdir', '/tmp/source-tablespace')
            sql('postgres', 'CREATE ROLE synthetic_owner; CREATE ROLE synthetic_reader; '
                            'CREATE ROLE synthetic_member; GRANT synthetic_reader TO synthetic_member;')
            sql('postgres', "CREATE TABLESPACE synthetic_space OWNER synthetic_owner LOCATION '/tmp/source-tablespace'")
            sql('postgres', 'GRANT CREATE ON TABLESPACE synthetic_space TO synthetic_reader')
            sql('postgres', 'CREATE DATABASE synthetic_db OWNER synthetic_owner TABLESPACE synthetic_space')
            sql('synthetic_db', """CREATE EXTENSION pgcrypto;
                 CREATE SCHEMA synthetic AUTHORIZATION synthetic_owner;
                 SET ROLE synthetic_owner; CREATE TABLE synthetic.items(id integer PRIMARY KEY, label text);
                 INSERT INTO synthetic.items VALUES (1,'alpha'),(2,'beta'),(3,'gamma');
                 GRANT USAGE ON SCHEMA synthetic TO synthetic_reader;
                 GRANT SELECT (label) ON synthetic.items TO synthetic_reader;
                 RESET ROLE; REVOKE CONNECT ON DATABASE synthetic_db FROM PUBLIC;
                 GRANT CONNECT ON DATABASE synthetic_db TO synthetic_reader;
                 ALTER TABLE synthetic.items ENABLE ROW LEVEL SECURITY;
                 ALTER TABLE synthetic.items FORCE ROW LEVEL SECURITY;
                 CREATE POLICY reader_policy ON synthetic.items FOR SELECT TO synthetic_reader USING (id > 1);""")
            sql('synthetic_db', DDL + PARTITIONS)
            if major == 16:
                sql('synthetic_db', '''CREATE SCHEMA spatial; CREATE EXTENSION postgis WITH SCHEMA spatial;
                    CREATE TABLE synthetic.locations(id int primary key, geom spatial.geometry(Point,4326));
                    CREATE INDEX location_gist ON synthetic.locations USING gist(geom);
                    INSERT INTO synthetic.locations VALUES (1,spatial.ST_SetSRID(spatial.ST_MakePoint(1,2),4326));''')
            if major == 18:
                sql('synthetic_db', '''CREATE EXTENSION vector; CREATE EXTENSION vchord;
                    CREATE TABLE synthetic.embeddings(id int primary key, v public.vector(3));
                    INSERT INTO synthetic.embeddings VALUES (1,'[1,2,3]');''')
            if major in (16,19):
                sql('synthetic_db', """CREATE EXTENSION pg_cron; SELECT cron.schedule('test-never-run', '1 second',
                    $$INSERT INTO synthetic.items VALUES (4,'job ran')$$)""")
        capture.CLUSTERS = tuple(names)
        with tempfile.TemporaryDirectory(prefix='data-recovery-synthetic-') as tmp:
            root = Path(tmp)
            stage = capture.capture(root / 'captures', 0)
            inventory = json.loads((stage / 'inventory.json').read_text())
            for name, major in names:
                db = next(db for db in inventory[name]['databases'] if db['name'] == 'synthetic_db')
                extensions = {ext['name']: ext for ext in db['extensions']}
                assert any(row[0] == 'policy' and 'reader_policy' in row[1] for row in db['evidence']['objects'])
                assert any(row[0] == 'relation' and row[1] == 'synthetic.items'
                           and ':true:true' in row[4] for row in db['evidence']['objects'])
                if major == 16:
                    assert extensions['postgis']['schema'] == 'spatial' and extensions['postgis']['version']
                if major == 18:
                    assert extensions['vector']['version'] and extensions['vchord']['version']
            env = dict(os.environ, BORG_PASSPHRASE='synthetic-repository-only', BORG_CACHE_DIR=str(root / 'cache'), BORG_CONFIG_DIR=str(root / 'config'),
                       BORG_SECURITY_DIR=str(root / 'security'), BORG_UNKNOWN_UNENCRYPTED_REPO_ACCESS_IS_OK='yes')
            repo = str(root / 'repository')
            subprocess.run(['borg', 'init', '--encryption=repokey-blake2', repo], env=env, check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            repo_id = offsite.repository_id(repo, env)
            state = offsite.archive(stage, root, repo, repo_id, env, dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc))
            assert state['evidence_version'] == 2
            integrity.verify(repo, repo_id, env)
            images = {name: docker('image','inspect','--format','{{.Id}}',image).decode().strip()
                      for (name, _), (image, _) in zip(names, IMAGES)}
            cleanup_regressions(root, images[names[0][0]])
            reserve = 32 * 1024**2
            archive, peak = state['uncompressed_archive_bytes'], state['restore_peak_bytes']
            disk = shutil.disk_usage(root)
            free = reserve + capacity.DEFAULT_MARGIN + max(archive, peak)
            # Both allocations fit in isolation but share the same disk.
            with mock.patch.object(capacity.shutil, 'disk_usage', return_value=disk._replace(free=free)):
                capacity.require(reserve, (root, archive))
                capacity.require(reserve, (root, peak))
                try:
                    recovery.recover(state, root, repo, repo_id, env, names, images, reserve=reserve)
                except capacity.CapacityError as exc:
                    assert 'above configured reserve' in str(exc)
                else:
                    raise RuntimeError('recovery accepted insufficient reserve')
            assert not list(root.glob('data-recovery-*'))
            print('PASS combined extraction and restore reserve rejected on one filesystem before extraction')

            run = capacity.run

            def disk_pressure(command, *args, **kwargs):
                if command[:3] == ['docker', 'exec', '-i'] and command[4] == 'pg_restore':
                    with mock.patch.object(capacity.shutil, 'disk_usage',
                                           side_effect=[disk, disk._replace(free=reserve)]):
                        return run(command, *args, **kwargs)
                return run(command, *args, **kwargs)

            try:
                with mock.patch.object(capacity, 'run', side_effect=disk_pressure):
                    recovery.recover(state, root, repo, repo_id, env, names, images, reserve=reserve)
            except capacity.CapacityError as exc:
                assert 'above configured reserve' in str(exc)
            else:
                raise RuntimeError('restoring database accepted a reserve violation')
            assert not list(root.glob('data-recovery-*'))
            print('PASS reserve violation during pg_restore cleaned staging and database scratch')

            result = recovery.recover(state, root, repo, repo_id, env, names, images, reserve=reserve)
            assert result['database_count'] == 9
            try:
                recovery.recover({**state, 'manifest_sha256': '0' * 64}, root, repo, repo_id, env, names, images)
            except recovery.RecoveryError as exc:
                assert 'manifest differs' in str(exc)
            else:
                raise RuntimeError('invalid manifest fingerprint accepted')
            try:
                recovery.recover({**state, 'evidence_version': 1}, root, repo, repo_id, env, names, images)
            except recovery.RecoveryError as exc:
                assert 'evidence version differs' in str(exc)
            else:
                raise RuntimeError('evidence downgrade accepted')
            assert not list(root.glob('data-recovery-*'))
            print(f'PASS Evidence V2 encrypted Borg recovery, uid {os.geteuid()}, PostgreSQL 16, 18, 19: '
                  '9 databases, resolved catalog evidence, roles/membership, ACLs, owners, '
                  'extension/schema/data, remapped tablespaces, inactive cron, downgrade rejected')
    finally:
        for name, _ in names:
            subprocess.run(['docker', 'rm', '-f', '-v', name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=True)


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as exc:
        # Commands in this fixture handle only synthetic data.
        if exc.stderr:
            sys.stderr.write(exc.stderr.decode(errors='replace'))
        raise
