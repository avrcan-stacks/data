#!/usr/bin/env python3
"""Experimental backup orchestration; do not activate until release gates pass."""
import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import capture
import offsite

def notify(recipient, detail):
    if not recipient:
        return False
    if '\n' in recipient or '\r' in recipient or recipient.startswith('-'):
        raise ValueError('invalid notification recipient')
    message = f'To: {recipient}\nSubject: DATA-BACKUP-01 failure\n\n{detail}\n'
    result = subprocess.run(['/usr/sbin/sendmail', '-t'], input=message.encode(),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    if result.returncode:
        raise RuntimeError(f'notification failed (exit {result.returncode})')
    return True

def atomic_json(path, data):
    temp = path.with_name(path.name + '.tmp')
    if temp.exists():
        raise RuntimeError('status temporary file already exists')
    capture.write_json(temp, data)
    os.replace(temp, path)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--staging-root', type=Path, required=True)
    p.add_argument('--scratch', type=Path, required=True)
    p.add_argument('--state-dir', type=Path, required=True)
    p.add_argument('--lock-file', type=Path, required=True)
    p.add_argument('--recipient', default=os.environ.get('DATA_BACKUP_EMAIL', ''))
    args = p.parse_args()
    os.umask(0o077)
    start = time.monotonic()
    env = dict(os.environ)
    env.pop('BORG_PASSPHRASE', None)
    env['BORG_PASSCOMMAND'] = 'cat /root/.config/borg-postgres/passphrase'
    env['BORG_RSH'] = 'ssh -o BatchMode=yes'
    try:
        with args.lock_file.open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError('another backup operation holds the lock') from exc
            stage = capture.capture(args.staging_root, 80 * 1024**3)
            args.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            atomic_json(args.state_dir / 'last-local-success.json', {
                'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'local_stage': str(stage)})
            result = offsite.archive(stage, args.scratch, offsite.REPOSITORY, offsite.REPOSITORY_ID, env)
            inventory = json.loads((stage / 'inventory.json').read_text())
            result.update({'at': dt.datetime.now(dt.timezone.utc).isoformat(),
                           'duration_seconds': round(time.monotonic() - start, 3),
                           'database_count': sum(sum(1 for db in cluster['databases'] if db['allow_connections']) for cluster in inventory.values()),
                           'local_stage': str(stage)})
            atomic_json(stage / 'OFFSITE_COMPLETE', result)
            atomic_json(args.state_dir / 'last-success.json', result)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, RuntimeError, ValueError, KeyError, capture.CaptureError, offsite.OffsiteError) as exc:
        event = {'event': 'backup_failed', 'error': str(exc), 'duration_seconds': round(time.monotonic() - start, 3)}
        event['at'] = dt.datetime.now(dt.timezone.utc).isoformat()
        try:
            event['notification_sent'] = notify(args.recipient, str(exc))
        except (OSError, ValueError, RuntimeError) as notify_exc:
            event['notification_sent'] = False
            event['notification_error'] = str(notify_exc)
        try:
            args.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            atomic_json(args.state_dir / 'last-failure.json', event)
        except (OSError, RuntimeError) as state_exc:
            event['state_error'] = str(state_exc)
        print(json.dumps(event, sort_keys=True), file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
