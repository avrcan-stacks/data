#!/usr/bin/env python3
"""Synthetic recovery rehearsal. Not the production recovery verifier."""
import datetime as dt
import json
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
from synthetic_postgres import IMAGES

def docker(*args, **kwargs):
    return subprocess.run(['docker', *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs).stdout

def main():
    names = []
    runid = uuid.uuid4().hex[:12]
    try:
        sources, targets = [], []
        for image, major in IMAGES:
            for kind, user, collection in [('source', 'postgres', sources), ('target', 'recovery_test_root', targets)]:
                name = f'data-backup-synth-{runid}-{kind}-{major}'
                docker('run', '-d', '--pull=never', '--name', name, '--network=none',
                       '--security-opt=no-new-privileges', '--tmpfs', '/tmp:rw,mode=1777,size=256m',
                       '-e', 'PGDATA=/tmp/pgdata', '-e', f'POSTGRES_USER={user}',
                       '-e', 'POSTGRES_PASSWORD=synthetic-only', image)
                names.append(name)
                collection.append((name, major))
        for name in names:
            for _ in range(60):
                ready = subprocess.run(['docker', 'exec', name, 'pg_isready'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if ready.returncode == 0:
                    break
                time.sleep(1)
            else:
                raise RuntimeError('synthetic container was not ready')
        for name, _ in sources:
            docker('exec', name, 'psql', '-X', '-v', 'ON_ERROR_STOP=1', '-U', 'postgres', '-c',
                   'CREATE ROLE synthetic_owner; CREATE ROLE synthetic_reader;')
            docker('exec', name, 'createdb', '-U', 'postgres', '-O', 'synthetic_owner', 'synthetic_db')
            docker('exec', name, 'psql', '-X', '-v', 'ON_ERROR_STOP=1', '-U', 'postgres', '-d', 'synthetic_db', '-c',
                   "CREATE EXTENSION pgcrypto; CREATE SCHEMA synthetic AUTHORIZATION synthetic_owner; "
                   "SET ROLE synthetic_owner; CREATE TABLE synthetic.items(id integer PRIMARY KEY, label text); "
                   "INSERT INTO synthetic.items VALUES (1,'alpha'),(2,'beta'),(3,'gamma'); "
                   "GRANT USAGE ON SCHEMA synthetic TO synthetic_reader; GRANT SELECT ON synthetic.items TO synthetic_reader; "
                   "RESET ROLE; GRANT CONNECT ON DATABASE synthetic_db TO synthetic_reader;")
        capture.CLUSTERS = tuple(sources)
        with tempfile.TemporaryDirectory(prefix='data-backup-recovery-synthetic-') as tmp:
            root = Path(tmp)
            stage = capture.capture(root / 'captures', 0)
            env = dict(os.environ, BORG_CACHE_DIR=str(root / 'cache'), BORG_CONFIG_DIR=str(root / 'config'),
                       BORG_SECURITY_DIR=str(root / 'security'), BORG_UNKNOWN_UNENCRYPTED_REPO_ACCESS_IS_OK='yes')
            repo = str(root / 'repository')
            subprocess.run(['borg', 'init', '--encryption=none', repo], env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            repo_id = offsite.repository_id(repo, env)
            result = offsite.archive(stage, root, repo, repo_id, env, dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc))
            restored = root / 'extracted'
            restored.mkdir()
            offsite.borg(['extract', repo + '::' + result['archive']], env, cwd=restored)
            capture.verify(restored)
            inventory = json.loads((restored / 'inventory.json').read_text())
            for (source, major), (target, _) in zip(sources, targets):
                with (restored / source / 'globals.sql').open('rb') as f:
                    subprocess.run(['docker', 'exec', '-i', target, 'psql', '-X', '-v', 'ON_ERROR_STOP=1',
                                    '-U', 'recovery_test_root', '-d', 'postgres'], stdin=f, check=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                db = next(item for item in inventory[source]['databases'] if item['name'] == 'synthetic_db')
                with (restored / source / db['file']).open('rb') as f:
                    subprocess.run(['docker', 'exec', '-i', target, 'pg_restore', '-U', 'recovery_test_root',
                                    '--exit-on-error', '--create', '-d', 'postgres'], stdin=f, check=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                checks = """SELECT (SELECT count(*)=3 AND string_agg(label,',' ORDER BY id)='alpha,beta,gamma' FROM synthetic.items)
                    AND (SELECT pg_get_userbyid(datdba)='synthetic_owner' FROM pg_database WHERE datname=current_database())
                    AND (SELECT pg_get_userbyid(relowner)='synthetic_owner' FROM pg_class WHERE oid='synthetic.items'::regclass)
                    AND has_database_privilege('synthetic_reader',current_database(),'CONNECT')
                    AND has_schema_privilege('synthetic_reader','synthetic','USAGE')
                    AND has_table_privilege('synthetic_reader','synthetic.items','SELECT')
                    AND EXISTS (SELECT 1 FROM pg_extension WHERE extname='pgcrypto')"""
                outcome = docker('exec', target, 'psql', '-X', '-qAt', '-v', 'ON_ERROR_STOP=1', '-U',
                                 'recovery_test_root', '-d', 'synthetic_db', '-c', checks).decode().strip()
                if outcome != 't':
                    raise RuntimeError(f'PostgreSQL {major}: synthetic verification failed')
                print(f'PASS PostgreSQL {major}: archive readback, globals, owner, ACL, extension, three rows')
    finally:
        for name in names:
            subprocess.run(['docker', 'rm', '-f', '-v', name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

if __name__ == '__main__':
    main()
