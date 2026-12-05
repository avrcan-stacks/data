#!/usr/bin/env python3
"""Pin and stage the one DATA-BACKUP-03 archive and check production preservation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess

import backup
import capacity
import capture
import offsite

ARCHIVE = 'data-daily-20261205T180605Z'
ARCHIVE_ID = '304c8834db892803588bfe276a33fb079f46594e170ba2b8aec4b7a0b435ff4c'
REPOSITORY = 'ssh://storagebox/./backups/postgres/repository'
REPOSITORY_ID = '0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b'
MANIFEST = 'a0b904ba568025e443ddfc9fd22a353dbf90b714888bad529d27a2d7e1c859a7'
DATABASE_COUNT = 39
PRODUCTION = Path('/opt/stacks/data')
RECEIPT = Path('/var/lib/data-backup/last-success.json')
HISTORICAL = Path('/var/lib/data-backup/protected/historical.json')
LOCK = Path('/run/lock/data-backup.lock')
CONFIG = Path('/etc/data-backup.env')
CLUSTERS = dict(capture.CLUSTERS)
TIMERS = tuple(f'data-backup{suffix}.timer' for suffix in ('', '-restore', '-integrity', '-monitor'))


class DiagnosticError(RuntimeError):
    pass


def check(condition, message):
    if not condition:
        raise DiagnosticError(message)


def private_file(path):
    info = path.lstat()
    check(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o077,
          'production diagnostic input is not a private regular file')
    return path.read_bytes()


def settings():
    allowed = {'DATA_BACKUP_LOCAL_RETENTION', 'DATA_BACKUP_REMOTE_RETENTION',
               'DATA_BACKUP_LOCAL_RESERVE_BYTES', 'DATA_BACKUP_RECOVERY_IMAGES'}
    values = {}
    for line in private_file(CONFIG).decode().splitlines():
        key, sep, value = line.partition('=')
        if sep and key in allowed:
            check(key not in values, 'duplicate production diagnostic setting')
            values[key] = value
    retention = [values.get(key) for key in ('DATA_BACKUP_LOCAL_RETENTION', 'DATA_BACKUP_REMOTE_RETENTION')]
    check(retention == ['disabled', 'disabled'], 'both retention flags must be disabled')
    return values, int(values.get('DATA_BACKUP_LOCAL_RESERVE_BYTES', capacity.DEFAULT_RESERVE))


def probe(*args):
    outcome = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False)
    check(outcome.returncode == 0, 'production preservation probe failed')
    return outcome.stdout.decode().strip()


def storage_stamp(path):
    return {'size': path.stat().st_size, 'sha256': capture.sha256(path)}


def repository_snapshot(env, receipt):
    for field, pin in {'archive': ARCHIVE, 'archive_id': ARCHIVE_ID, 'repository_id': REPOSITORY_ID,
                       'manifest_sha256': MANIFEST, 'database_count': DATABASE_COUNT}.items():
        check(receipt.get(field) == pin, 'production backup receipt differs from the approved pins')
    check((offsite.REPOSITORY, offsite.REPOSITORY_ID) == (REPOSITORY, REPOSITORY_ID),
          'baseline Borg configuration differs from the approved pins')
    check(offsite.repository_id(REPOSITORY, env) == REPOSITORY_ID, 'Borg repository ID differs')
    info = json.loads(offsite.borg(['info', '--json', f'{REPOSITORY}::{ARCHIVE}'], env))
    archives = info['archives']
    check(len(archives) == 1 and (archives[0]['name'], archives[0]['id']) == (ARCHIVE, ARCHIVE_ID),
          'Borg archive name or ID differs')
    check(archives[0]['stats']['original_size'] == receipt['uncompressed_archive_bytes'],
          'Borg archive size differs from receipt')
    listing = json.loads(offsite.borg(['list', '--json', REPOSITORY], env))
    check(listing['repository']['id'] == REPOSITORY_ID, 'Borg listing repository ID differs')
    records = {record['name']: record['id'] for record in listing['archives']}
    protected = json.loads(private_file(HISTORICAL))
    check(len(protected) == 13 and all(records.get(name) == ident for name, ident in protected.items()),
          'historical archive ID reconciliation failed')
    check(records.get(ARCHIVE) == ARCHIVE_ID, 'pinned archive absent from Borg listing')
    fingerprint = hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()
    return {'repository_archive_count': len(records), 'historical_matches': len(protected),
            'archive_name_id_fingerprint': fingerprint}


def snapshot(env):
    local_settings, reserve = settings()
    receipt_raw = private_file(RECEIPT)
    receipt = json.loads(receipt_raw)
    timers = {}
    for name in TIMERS:
        state = dict(line.split('=', 1) for line in
                     probe('systemctl', 'show', '-p', 'UnitFileState', '-p', 'ActiveState', name).splitlines())
        check(state == {'ActiveState': 'inactive', 'UnitFileState': 'disabled'},
              'backup timer is not both disabled and inactive')
        timers[name] = state
    containers = {}
    compose = {PRODUCTION / name for name in ('docker-compose.yml', 'docker-compose.local.yml',
                                                'docker-compose.postgres-new.yml')}
    for name in CLUSTERS:
        status = probe('docker', 'inspect', '--format',
                       '{{.Id}} {{.State.Running}} {{.State.StartedAt}} {{.RestartCount}}', name)
        check(status.split()[1] == 'true', 'production database container is not running')
        containers[name] = status
        files = probe('docker', 'inspect', '--format',
                      '{{ index .Config.Labels "com.docker.compose.project.config_files" }}', name)
        compose.update(Path(item) for item in files.split(',') if item.startswith('/'))
    existing_compose = {str(path): storage_stamp(path) for path in sorted(compose) if path.is_file()}
    check(PRODUCTION.joinpath('docker-compose.yml').is_file(), 'production Compose file missing')
    installed = sorted((PRODUCTION / 'data-backup').glob('*.py'))
    check(any(path.name == 'recovery.py' for path in installed), 'installed recovery code missing')
    return {
        'containers': containers, 'compose': existing_compose,
        'installed_code': {path.name: storage_stamp(path) for path in installed},
        'receipt_sha256': hashlib.sha256(receipt_raw).hexdigest(),
        'protected_file': storage_stamp(HISTORICAL), 'timers': timers, 'retention': 'both disabled',
        'borg': repository_snapshot(env, receipt),
    }, receipt, reserve, local_settings


def verified_inventory(root):
    check(not root.is_symlink() and (root / 'CAPTURE_COMPLETE').is_file(),
          'capture completion marker missing')
    check(capture.sha256(root / 'SHA256SUMS.json') == MANIFEST, 'extracted manifest SHA256 differs')
    capture.verify(root)
    inventory = json.loads((root / 'inventory.json').read_text())
    check(set(inventory) == set(CLUSTERS), 'archive cluster inventory differs')
    count = sum(db['allow_connections'] for cluster in inventory.values() for db in cluster['databases'])
    check(count == DATABASE_COUNT, 'archive does not contain 39 connectable databases')
    return inventory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'verify-after'))
    parser.add_argument('--scratch', required=True, type=Path)
    parser.add_argument('--state', required=True, type=Path)
    args = parser.parse_args()
    check(os.geteuid() == 0, 'production diagnostic must be root-owned')
    os.umask(0o077)
    for path in (args.scratch, args.state):
        backup.private_directory(path)
    env = offsite.production_env()
    # Borg's local cache and security state belong only to this diagnostic run.
    # Retain Borg's established repository trust state by using its normal configuration
    # and keep the disposable cache separate.
    env['BORG_CACHE_DIR'] = str(args.state / 'borg-cache')
    try:
        check(LOCK.is_file(), 'production shared lock is missing')
        with backup.shared_lock(LOCK):
            current, receipt, reserve, _ = snapshot(env)
            if args.action == 'verify-after':
                before = json.loads((args.state / 'before.json').read_text())
                backup.atomic_json(args.state / 'after.json', current)
                check(current == before, 'production preservation snapshot changed')
                print(f'production preservation matches; {current["borg"]["historical_matches"]}/13 historical IDs',
                      flush=True)
                return 0
            backup.atomic_json(args.state / 'before.json', current)
            root = args.scratch / 'archive'
            root.mkdir(mode=0o700)
            capacity.require(reserve, (root, receipt['uncompressed_archive_bytes']),
                             (root, receipt['restore_peak_bytes']))
            print('production preflight passed; receipt, repository, archive and 13 historical IDs matched',
                  flush=True)
            result = offsite.bound('extract', f'{REPOSITORY}::{ARCHIVE}', REPOSITORY_ID,
                                   env, root, reserve, ARCHIVE_ID)
            check(result['id'] == ARCHIVE_ID, 'locked extraction returned a different archive ID')
            verified_inventory(root)
            backup.atomic_json(args.state / 'prepared.json', {'archive_id': ARCHIVE_ID, 'manifest': MANIFEST})
            print('one archive extraction verified; manifest, members, and 39 connectable databases matched',
                  flush=True)
    except (DiagnosticError, offsite.OffsiteError, capacity.CapacityError) as exc:
        print(str(exc), flush=True)
        return 1
    except Exception as exc:
        print(f'preparation stopped ({type(exc).__name__})', flush=True)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
