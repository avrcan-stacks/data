#!/usr/bin/env python3
"""Optional Docker integration: tmpfs, no network, synthetic data only."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capture

IMAGES = [
    ('postgres-standard-local:19.0-bookworm-vector0.8.7-cron1.6.8', 19),
    ('postgis-local:16-bookworm-postgis3-cron-vchord1.1.1', 16),
    ('immich-db-local:18.7-bookworm-vector0.8.2-vchord1.1.1', 18),
]

def run(*args, **kw):
    return subprocess.run(['docker', *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw).stdout

def main():
    names = []
    try:
        tag = uuid.uuid4().hex[:12]
        for image, major in IMAGES:
            name = f'data-backup-synthetic-{tag}-{major}'
            run('run', '-d', '--pull=never', '--name', name, '--network=none',
                '--tmpfs', '/tmp:rw,mode=1777,size=256m', '-e', 'PGDATA=/tmp/pgdata',
                '-e', 'POSTGRES_USER=postgres', '-e', 'POSTGRES_PASSWORD=synthetic-only', image)
            names.append((name, major))
        for name, major in names:
            for _ in range(60):
                ready = subprocess.run(['docker', 'exec', name, 'pg_isready', '-U', 'postgres'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if ready.returncode == 0:
                    break
                time.sleep(1)
            else:
                raise RuntimeError(f'{name} did not become ready')
            run('exec', name, 'createdb', '-U', 'postgres', 'synthetic_db')
            run('exec', name, 'psql', '-X', '-v', 'ON_ERROR_STOP=1', '-U', 'postgres', '-d', 'synthetic_db', '-c',
                "CREATE TABLE synthetic_rows(id integer PRIMARY KEY, value text); INSERT INTO synthetic_rows VALUES (1,'sample'); CREATE EXTENSION pgcrypto;")
        capture.CLUSTERS = tuple(names)
        with tempfile.TemporaryDirectory(prefix='data-backup-synthetic-') as tmp:
            stage = capture.capture(Path(tmp) / 'capture', 0)
            inventory = json.loads((stage / 'inventory.json').read_text())
            for name, major in names:
                db = next(item for item in inventory[name]['databases'] if item['name'] == 'synthetic_db')
                run('exec', name, 'createdb', '-U', 'postgres', '-T', 'template0', 'synthetic_restored')
                with (stage / name / db['file']).open('rb') as f:
                    subprocess.run(['docker', 'exec', '-i', name, 'pg_restore', '-U', 'postgres',
                                    '--exit-on-error', '-d', 'synthetic_restored'], stdin=f,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
                result = run('exec', name, 'psql', '-X', '-qAt', '-U', 'postgres', '-d', 'synthetic_restored',
                             '-c', 'SELECT count(*) FROM synthetic_rows').decode().strip()
                if result != '1':
                    raise RuntimeError(f'{name}: synthetic row count mismatch')
                print(f'PASS PostgreSQL {major}: synthetic dump and restore, 1 row')
    finally:
        for name, _ in names:
            subprocess.run(['docker', 'rm', '-f', '-v', name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

if __name__ == '__main__':
    main()
