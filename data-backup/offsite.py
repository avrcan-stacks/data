#!/usr/bin/env python3
"""Archive and read back a completed capture; not a complete backup service."""
import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import capture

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
    try:
        return json.loads(borg(['info', '--json', repo], env))['repository']['id']
    except (ValueError, KeyError) as exc:
        raise OffsiteError('invalid Borg repository information') from exc

def archive_info(target, env):
    try:
        return json.loads(borg(['info', '--json', target], env))['archives'][0]
    except (ValueError, KeyError, IndexError) as exc:
        raise OffsiteError('invalid archive information') from exc


def production_env():
    env = {key: value for key, value in os.environ.items() if not key.startswith('BORG_')}
    env['BORG_PASSCOMMAND'] = 'cat /root/.config/borg-postgres/passphrase'
    env['BORG_RSH'] = 'ssh -o BatchMode=yes -o StrictHostKeyChecking=yes'
    env['TZ'] = 'UTC'
    return env


def archive(stage, scratch, repository, expected_id, env, now=None):
    if stage.is_symlink():
        raise OffsiteError('stage must not be a symlink')
    stage = stage.resolve(strict=True)
    if not (stage / 'CAPTURE_COMPLETE').is_file():
        raise OffsiteError('capture incomplete')
    capture.verify(stage)
    if repository_id(repository, env) != expected_id:
        raise OffsiteError('repository identity mismatch')
    if shutil.disk_usage(scratch).free < sum(p.stat().st_size for p in stage.rglob('*') if p.is_file()):
        raise OffsiteError('insufficient readback capacity')
    if now is None:
        now = dt.datetime.now(dt.timezone.utc)
    name = 'data-daily-' + now.strftime('%Y%m%dT%H%M%SZ')
    target = repository + '::' + name
    # Identity was checked immediately before this first write. Nonzero includes warnings.
    borg(['create', '--compression', 'zstd,3', target, '.'], env, cwd=stage)
    # Read back every archive member; list/check alone is insufficient to validate content.
    with tempfile.TemporaryDirectory(prefix='data-daily-readback-', dir=scratch) as temporary:
        borg(['extract', target], env, cwd=temporary)
        restored = Path(temporary)
        if not (restored / 'CAPTURE_COMPLETE').is_file():
            raise OffsiteError('readback missing capture marker')
        capture.verify(restored)
        for marker in ('SHA256SUMS.json', 'CAPTURE_COMPLETE'):
            if (stage / marker).read_bytes() != (restored / marker).read_bytes():
                raise OffsiteError('readback metadata differs from source')
    info = archive_info(target, env)
    return {'event': 'offsite_readback_verified', 'archive': name, 'repository_id': expected_id,
            'archive_id': info['id'], 'manifest_sha256': capture.sha256(stage / 'SHA256SUMS.json'),
            'uncompressed_archive_bytes': info['stats']['original_size']}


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
    sys.exit(main())
