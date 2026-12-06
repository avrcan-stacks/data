#!/usr/bin/env python3
"""Archive and read back a completed capture; not a complete backup service."""
import argparse
import datetime as dt
import fcntl
import json
import os
import re
import signal
from pathlib import Path
import subprocess
import sys
import tempfile
import capture
import capacity

REPOSITORY = 'ssh://storagebox/./backups/postgres/repository'
REPOSITORY_ID = '0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b'

class OffsiteError(Exception):
    pass

def borg(args, env, cwd=None):
    result = subprocess.run(['borg', *args], env=env, cwd=cwd, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, check=False)
    if result.returncode:
        raise OffsiteError(f'Borg failed or warned (exit {result.returncode})')
    return result.stdout

def repository_id(repo, env):
    if repo == REPOSITORY and borg(['--version'], env).strip() != b'borg 1.2.0':
        raise OffsiteError('production Borg client version must be 1.2.0')
    try:
        info = json.loads(borg(['info', '--json', repo], env))
        if repo == REPOSITORY and info['encryption']['mode'] != 'repokey-blake2':
            raise OffsiteError('unexpected production Borg encryption mode')
        return info['repository']['id']
    except (ValueError, KeyError) as exc:
        raise OffsiteError('invalid Borg repository information') from exc

def production_env():
    env = {key: value for key, value in os.environ.items() if not key.startswith('BORG_')}
    env['BORG_PASSCOMMAND'] = 'cat /root/.config/borg-postgres/passphrase'
    env['BORG_RSH'] = 'ssh -o BatchMode=yes -o StrictHostKeyChecking=yes'
    env['TZ'] = 'UTC'
    return env


def remote_space():
    try:
        outcome = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                                  '-o', 'ConnectTimeout=15', 'storagebox', 'df', '-m'],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, timeout=30, check=False)
    except subprocess.TimeoutExpired as exc:
        raise OffsiteError('remote capacity check timed out') from exc
    rows = outcome.stdout.decode('ascii', errors='replace').splitlines()
    if outcome.returncode or len(rows) != 2 or '1M-blocks' not in rows[0]:
        raise OffsiteError('invalid remote capacity response')
    match = re.fullmatch(r'\S+\s+\d+\s+\d+\s+(\d+)\s+\d+%\s+\S+', rows[1].strip())
    if not match:
        raise OffsiteError('invalid remote capacity fields')
    return int(match[1]) * 1024**2


def bound(action, target, repository_id, env, cwd, reserve, archive_id=None):
    command = [sys.executable, str(Path(__file__).with_name('borg_bound.py').resolve()),
               action, target, repository_id, '--reserve', str(reserve)]
    if target.startswith(REPOSITORY + '::'):
        command.extend(('--encryption', 'repokey-blake2'))
    if archive_id is not None:
        command.extend(('--archive-id', archive_id))
    result = capacity.run(command, [cwd], reserve=reserve, cwd=cwd, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
    if result.returncode:
        # Only the worker's fixed diagnostic strings are allowed into journal or email.
        diagnostic = result.stderr.decode(errors='replace').strip().splitlines()
        reason = diagnostic[-1] if diagnostic else ''
        if reason not in ('repository identity mismatch', 'verified archive ID changed',
                          'unexpected repository encryption mode', 'unsupported Borg client version',
                          'insufficient storage capacity above configured reserve'):
            reason = f'locked Borg {action} failed (exit {result.returncode})'
        raise OffsiteError(reason)
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise OffsiteError('invalid locked Borg operation receipt') from exc



def archive(stage, scratch, repository, expected_id, env, now=None, reserve=None):
    if reserve is None:
        reserve = capacity.configured_reserve() if repository == REPOSITORY else 0
    if stage.is_symlink():
        raise OffsiteError('stage must not be a symlink')
    stage = stage.resolve(strict=True)
    if not (stage / 'CAPTURE_COMPLETE').is_file():
        raise OffsiteError('capture incomplete')
    inventory, evidence_version = capture.read_inventory(stage, capture.verify(stage))
    if repository_id(repository, env) != expected_id:
        raise OffsiteError('repository identity mismatch')
    stage_bytes = sum(p.stat().st_size for p in stage.rglob('*') if p.is_file())
    capacity.require(reserve, (stage, 0), (scratch, stage_bytes))
    remote_free = None
    if repository == REPOSITORY:
        remote_free = remote_space()
        remote_reserve = int(os.environ.get('DATA_BACKUP_REMOTE_RESERVE_BYTES', 20 * 1024**3))
        if remote_reserve < 0 or remote_free < stage_bytes + remote_reserve:
            raise OffsiteError('insufficient remote capacity')
    if now is None:
        now = dt.datetime.now(dt.timezone.utc)
    name = 'data-daily-' + now.strftime('%Y%m%dT%H%M%SZ')
    target = repository + '::' + name
    created = bound('create', target, expected_id, env, stage, reserve)
    # Read back every archive member; list/check alone is insufficient to validate content.
    with tempfile.TemporaryDirectory(prefix='data-daily-readback-', dir=scratch) as temporary:
        restored = Path(temporary)
        readback = bound('extract', target, expected_id, env, restored, reserve, created['id'])
        if not (restored / 'CAPTURE_COMPLETE').is_file():
            raise OffsiteError('readback missing capture marker')
        _, readback_version = capture.read_inventory(restored, capture.verify(restored))
        if readback_version != evidence_version:
            raise OffsiteError('readback evidence format differs')
        for marker in ('SHA256SUMS.json', 'CAPTURE_COMPLETE'):
            if (stage / marker).read_bytes() != (restored / marker).read_bytes():
                raise OffsiteError('readback metadata differs from source')
    if readback['id'] != created['id']:
        raise OffsiteError('locked readback receipt differs from created archive')
    peak = max(2 * sum(db['size'] for db in cluster['databases'] if db['allow_connections'])
               + capacity.GIB for cluster in inventory.values())
    return {'restore_peak_bytes': peak, 'event': 'offsite_readback_verified', 'archive': name, 'repository_id': expected_id,
            'archive_id': readback['id'], 'manifest_sha256': capture.sha256(stage / 'SHA256SUMS.json'),
            'uncompressed_archive_bytes': readback['original_size'],
            'remote_free_bytes_before_upload': remote_free, 'evidence_version': evidence_version}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stage', type=Path, required=True)
    p.add_argument('--scratch', type=Path, required=True)
    p.add_argument('--lock-file', type=Path, required=True)
    args = p.parse_args()
    os.umask(0o077)
    env = production_env()
    try:
        with args.lock_file.open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise OffsiteError('another backup operation holds the lock') from exc
            result = archive(args.stage, args.scratch, REPOSITORY, REPOSITORY_ID, env)
        print(json.dumps(result, sort_keys=True))
    except (OffsiteError, capture.CaptureError, OSError, ValueError) as exc:
        print(json.dumps({'event': 'offsite_failed', 'error': str(exc)}), file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    def terminate(_signal, _frame):
        raise OffsiteError('offsite readback interrupted')
    signal.signal(signal.SIGTERM, terminate)
    sys.exit(main())
