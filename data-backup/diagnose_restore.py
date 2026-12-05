#!/usr/bin/env python3
"""One pinned DATA-BACKUP-02 diagnostic run. No production service installation.

Only fixed safe fields reach the private report; raw exceptions and subprocess
output are never printed. This observer never changes recovery acceptance.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import time

import backup
import capacity
import evidence
import evidence_diff
import offsite
import recovery

PIN = {
    'archive': 'data-daily-20261205T180605Z',
    'archive_id': '304c8834db892803588bfe276a33fb079f46594e170ba2b8aec4b7a0b435ff4c',
    'repository_id': '0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b',
    'manifest_sha256': 'a0b904ba568025e443ddfc9fd22a353dbf90b714888bad529d27a2d7e1c859a7',
    'database_count': 39,
}
TIMERS = tuple('data-backup' + suffix + '.timer' for suffix in ('', '-integrity', '-restore', '-monitor'))
SERVICES = tuple(name.replace('.timer', '.service') for name in TIMERS)
SETTINGS = ('TimeZone', 'DateStyle', 'IntervalStyle', 'extra_float_digits', 'bytea_output', 'search_path')


def config():
    allowed = {'DATA_BACKUP_LOCAL_RETENTION', 'DATA_BACKUP_REMOTE_RETENTION',
               'DATA_BACKUP_LOCAL_RESERVE_BYTES', 'DATA_BACKUP_RECOVERY_IMAGES'}
    result = {}
    for line in Path('/etc/data-backup.env').read_text().splitlines():
        key, sep, value = line.partition('=')
        if sep and key.strip() in allowed:
            parts = shlex.split(value)
            if len(parts) != 1:
                raise RuntimeError('invalid selected configuration')
            result[key.strip()] = parts[0]
    for key in ('DATA_BACKUP_LOCAL_RETENTION', 'DATA_BACKUP_REMOTE_RETENTION'):
        if result.get(key, 'disabled') != 'disabled':
            raise RuntimeError('retention must be disabled')
    return result


def unit_state(name):
    raw = subprocess.run(['systemctl', 'show', name, '-p', 'Id', '-p', 'ActiveState',
                          '-p', 'SubState', '-p', 'UnitFileState', '-p', 'MainPID'],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True).stdout
    return dict(line.split('=', 1) for line in raw.decode().splitlines() if '=' in line)


def preflight():
    states = {name: unit_state(name) for name in TIMERS + SERVICES}
    for name in TIMERS:
        if states[name].get('UnitFileState') != 'disabled' or states[name].get('ActiveState') != 'inactive':
            raise RuntimeError('automatic timer is not disabled and inactive')
    for name in SERVICES:
        if states[name].get('MainPID') != '0' or states[name].get('ActiveState') not in ('inactive', 'failed'):
            raise RuntimeError('backup job may be active')
    return states


def fingerprint():
    paths = [Path('/opt/stacks/data/docker-compose.yml'), Path('/opt/stacks/data/docker-compose.local.yml')]
    paths += sorted(Path('/opt/stacks/data/data-backup').glob('*.py'))
    paths += sorted(Path('/var/lib/data-backup').glob('*.json'))
    paths += sorted(Path('/var/lib/data-backup/verified-archives').glob('*.json'))
    paths += [Path('/etc/systemd/system') / name for name in TIMERS + SERVICES]
    # File fingerprints only; no file bodies are returned or archived.
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if p.is_file()}


def production_services():
    result = {}
    for name, _ in recovery.capture.CLUSTERS:
        template = ('{"id":{{json .Id}},"image":{{json .Image}},'
                    '"status":{{json .State.Status}},"started_at":{{json .State.StartedAt}},'
                    '"restarts":{{json .RestartCount}}}')
        result[name] = json.loads(recovery.docker('inspect', '--format', template, name))
    return result


def sessions(target, database, normalized):
    prefix = 'BEGIN READ ONLY; SET LOCAL search_path=pg_catalog; '
    if normalized:
        prefix += "SET LOCAL timezone='UTC'; SET LOCAL datestyle='ISO, YMD'; "
    statement = 'SELECT json_build_object(' + ','.join(
        recovery.literal(name) + ',current_setting(' + recovery.literal(name) + ')' for name in SETTINGS) + ')::text'
    values = json.loads(target.query(database, prefix + statement))
    # Whitelist setting names and bound strings; never query arbitrary settings.
    return {name: evidence_diff.context_name(values[name]) for name in SETTINGS}


def observe(target, instance, major, db, actual, state_dir, wait_seconds=600):
    report = {'instance': instance, 'major': major, 'target_container_id': target.name, 'database': evidence_diff.context_name(db['name']),
              'strict_comparison_failed': True,
              'differences': evidence_diff.database(db['evidence'], actual)}
    backup.atomic_json(state_dir / 'first-mismatch.json', report)
    report['restore_session'] = sessions(target, db['name'], False)
    report['capture_normalized_session'] = sessions(target, db['name'], True)
    backup.atomic_json(state_dir / 'first-mismatch.json', report)
    prefix = 'BEGIN READ ONLY; SET LOCAL search_path=pg_catalog; '
    for label, settings in (
        ('utc_only', "SET LOCAL timezone='UTC'; "),
        ('capture_normalized', "SET LOCAL timezone='UTC'; SET LOCAL datestyle='ISO, YMD'; "),
    ):
        def query(statement):
            return json.loads(target.query(db['name'], prefix + settings + statement))
        candidate = evidence.database(query, db['extensions'])
        report[label] = {'matches_captured_evidence': candidate == db['evidence'],
                         'differences': evidence_diff.database(db['evidence'], candidate)}
        backup.atomic_json(state_dir / 'first-mismatch.json', report)
    # Allow a bounded inspection window within this SAME restore/target. No new
    # restore is permitted. Operator may end early by creating finish-observation.
    print(json.dumps({'event': 'first_mismatch_observed', **report}), flush=True)
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline and not (state_dir / 'finish-observation').exists():
        time.sleep(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    backup.private_directory(args.run_dir)
    state_dir, scratch = args.run_dir / 'state', args.run_dir / 'scratch'
    backup.private_directory(state_dir)
    backup.private_directory(scratch)
    # An atomic marker consumes this authorization even if recovery later fails.
    with (state_dir / 'RUN_STARTED').open('x') as marker:
        marker.write('DATA-BACKUP-02 DIAG approve\n')
    status = {'authorization': 'DATA-BACKUP-02 DIAG approve', 'archive': PIN['archive']}
    before = services_before = None
    try:
        with backup.shared_lock(Path('/run/lock/data-backup.lock')):
            settings = config()
            status['units_before'] = preflight()
            if recovery.docker('container', 'ls', '-q', '--filter', 'name=data-backup-recovery-').strip():
                raise RuntimeError('another disposable recovery target exists')
            receipt = json.loads(Path('/var/lib/data-backup/last-success.json').read_text())
            if any(receipt.get(k) != v for k, v in PIN.items()):
                raise RuntimeError('pinned receipt mismatch')
            if offsite.REPOSITORY != 'ssh://storagebox/./backups/postgres/repository' or offsite.REPOSITORY_ID != PIN['repository_id']:
                raise RuntimeError('repository configuration mismatch')
            status['receipt_verified'] = PIN
            images = recovery.IMAGES
            if settings.get('DATA_BACKUP_RECOVERY_IMAGES'):
                images = json.loads(Path(settings['DATA_BACKUP_RECOVERY_IMAGES']).read_text())
            if images != recovery.IMAGES:
                raise RuntimeError('image mapping differs from approved baseline')
            for image in images.values():
                if recovery.docker('image', 'inspect', '--format', '{{.Id}}', image).decode().strip() != image:
                    raise RuntimeError('approved local image unavailable')
            status['images'] = images
            reserve = int(settings.get('DATA_BACKUP_LOCAL_RESERVE_BYTES', capacity.DEFAULT_RESERVE))
            if reserve < capacity.DEFAULT_RESERVE:
                raise RuntimeError('diagnostic reserve below approved default')
            status['reserve_bytes'] = reserve
            capacity.require(reserve, (scratch, receipt['uncompressed_archive_bytes']),
                             (scratch, receipt['restore_peak_bytes']))
            before, services_before = fingerprint(), production_services()
            backup.atomic_json(state_dir / 'preservation-before.json', {'files': before, 'services': services_before})
            backup.atomic_json(state_dir / 'status.json', status)
            def mismatch(target, instance, major, db, actual):
                try:
                    observe(target, instance, major, db, actual, state_dir)
                except Exception as exc:
                    backup.atomic_json(state_dir / 'observer-error.json', {'error_class': type(exc).__name__})
                    raise
            try:
                result = recovery.recover(receipt, scratch, offsite.REPOSITORY, offsite.REPOSITORY_ID,
                                          offsite.production_env(), images=images, reserve=reserve,
                                          on_mismatch=mismatch, expected_database_count=39)
                status['strict_result'] = 'passed'
                status['database_count'] = result['database_count']
            except recovery.RecoveryError as exc:
                # Only compare() emits this structured suffix, already value-free.
                if str(exc).startswith('restored ') and '; ' in str(exc):
                    status['strict_failure'] = json.loads(str(exc).split('; ', 1)[1])
                status['strict_result'] = 'failed'
                status['error_class'] = 'RecoveryError'
            except Exception as exc:
                status['strict_result'] = 'aborted'
                status['error_class'] = type(exc).__name__
            finally:
                status['files_unchanged'] = fingerprint() == before
                status['production_services_unchanged'] = production_services() == services_before
                status['units_after'] = preflight()
                status['scratch_empty'] = not any(scratch.iterdir())
    except Exception as exc:
        status['preflight_or_preservation_error_class'] = type(exc).__name__
    backup.atomic_json(state_dir / 'status.json', status)
    print(json.dumps(status, sort_keys=True), flush=True)
    return 0 if status.get('strict_result') == 'passed' else 1


if __name__ == '__main__':
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGALRM):
        signal.signal(sig, recovery.terminate)
    signal.alarm(6 * 60 * 60)
    try:
        raise SystemExit(main())
    except Exception:
        # Never expose a Python traceback containing archive/SQL values.
        print('{"event":"diagnostic_runner_aborted"}', file=sys.stderr)
        raise SystemExit(1)
