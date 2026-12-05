#!/usr/bin/env python3
"""Run a Borg data integrity check under the shared backup lock."""
import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import sys
import time
import offsite
import backup

def verify(repository, expected_id, env):
    if offsite.repository_id(repository, env) != expected_id:
        raise offsite.OffsiteError('repository identity mismatch')
    offsite.borg(['check', '--verify-data', repository], env)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lock-file', type=Path, required=True)
    p.add_argument('--state-dir', type=Path, default=Path('/var/lib/data-backup'))
    p.add_argument('--recipient', default=os.environ.get('DATA_BACKUP_EMAIL', ''))
    args = p.parse_args()
    os.umask(0o077)
    env = dict(os.environ)
    env.pop('BORG_PASSPHRASE', None)
    env['BORG_PASSCOMMAND'] = 'cat /root/.config/borg-postgres/passphrase'
    env['BORG_RSH'] = 'ssh -o BatchMode=yes'
    started = time.monotonic()
    try:
        with args.lock_file.open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise offsite.OffsiteError('another backup operation holds the lock') from exc
            verify(offsite.REPOSITORY, offsite.REPOSITORY_ID, env)
            result = {'event': 'integrity_verified', 'at': dt.datetime.now(dt.timezone.utc).isoformat(),
                      'duration_seconds': round(time.monotonic() - started, 3)}
            args.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            backup.atomic_json(args.state_dir / 'last-integrity-success.json', result)
        print(json.dumps(result))
    except (OSError, RuntimeError, offsite.OffsiteError) as exc:
        result = {'event': 'integrity_failed', 'error': str(exc), 'at': dt.datetime.now(dt.timezone.utc).isoformat()}
        try:
            result['notification_sent'] = backup.notify(args.recipient, str(exc))
        except (OSError, ValueError, RuntimeError) as notify_exc:
            result['notification_sent'] = False
            result['notification_error'] = str(notify_exc)
        try:
            args.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            backup.atomic_json(args.state_dir / 'last-integrity-failure.json', result)
        except (OSError, RuntimeError) as state_exc:
            result['state_error'] = str(state_exc)
        print(json.dumps(result), file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
