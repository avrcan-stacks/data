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

def verify(repository, expected_id, env):
    if offsite.repository_id(repository, env) != expected_id:
        raise offsite.OffsiteError('repository identity mismatch')
    offsite.borg(['check', '--verify-data', repository], env)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lock-file', type=Path, required=True)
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
        print(json.dumps({'event': 'integrity_verified', 'at': dt.datetime.now(dt.timezone.utc).isoformat(),
                          'duration_seconds': round(time.monotonic() - started, 3)}))
    except (OSError, offsite.OffsiteError) as exc:
        print(json.dumps({'event': 'integrity_failed', 'error': str(exc)}), file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
