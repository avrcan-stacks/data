#!/usr/bin/env python3
"""Exercise the actual monthly verifier on all three supported versions."""
import datetime as dt
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capture
import offsite
import integrity
import recovery
from synthetic_postgres import IMAGES


def docker(*args):
    return subprocess.run(['docker', *args], check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout


def main():
    names = []
    runid = uuid.uuid4().hex[:12]
    try:
        for image, major in IMAGES:
            name = f'data-backup-synth-{runid}-source-{major}'
            args = ['-c', "listen_addresses="]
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
                ready = subprocess.run(['docker', 'exec', name, 'pg_isready'], stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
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
                 GRANT CONNECT ON DATABASE synthetic_db TO synthetic_reader;""")
            if major in (16,19):
                sql('synthetic_db', """CREATE EXTENSION pg_cron; SELECT cron.schedule('test-never-run', '1 second',
                    $$INSERT INTO synthetic.items VALUES (4,'job ran')$$)""")
        capture.CLUSTERS = tuple(names)
        with tempfile.TemporaryDirectory(prefix='data-recovery-synthetic-') as tmp:
            root = Path(tmp)
            stage = capture.capture(root / 'captures', 0)
            env = dict(os.environ, BORG_PASSPHRASE='synthetic-repository-only', BORG_CACHE_DIR=str(root / 'cache'), BORG_CONFIG_DIR=str(root / 'config'),
                       BORG_SECURITY_DIR=str(root / 'security'), BORG_UNKNOWN_UNENCRYPTED_REPO_ACCESS_IS_OK='yes')
            repo = str(root / 'repository')
            subprocess.run(['borg', 'init', '--encryption=repokey-blake2', repo], env=env, check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            repo_id = offsite.repository_id(repo, env)
            state = offsite.archive(stage, root, repo, repo_id, env, dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc))
            integrity.verify(repo, repo_id, env)
            images = {name: docker('image','inspect','--format','{{.Id}}',image).decode().strip()
                      for (name, _), (image, _) in zip(names, IMAGES)}
            result = recovery.recover(state, root, repo, repo_id, env, names, images)
            assert result['database_count'] == 9
            try:
                recovery.recover({**state, 'manifest_sha256': '0' * 64}, root, repo, repo_id, env, names, images)
            except recovery.RecoveryError as exc:
                assert 'manifest differs' in str(exc)
            else:
                raise RuntimeError('invalid manifest fingerprint accepted')
            assert not list(root.glob('data-recovery-*'))
            print('PASS PostgreSQL 16, 18, 19: 9 databases, roles/membership, ACLs, owners, extension/schema/data, remapped tablespaces, inactive cron')
    finally:
        for name, _ in names:
            subprocess.run(['docker', 'rm', '-f', '-v', name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=True)


if __name__ == '__main__':
    main()
