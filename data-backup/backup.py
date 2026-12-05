#!/usr/bin/env python3
"""Run daily logical capture and offsite verification."""
import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import tempfile
from contextlib import contextmanager
import stat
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

def private_directory(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    metadata = path.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.geteuid() or metadata.st_mode & 0o077:
        raise RuntimeError('state or scratch directory must be private and owner controlled')


@contextmanager
def shared_lock(path):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'r+') as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1 or info.st_mode & 0o022:
            raise RuntimeError('unsafe shared lock file')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError('another backup operation holds the lock') from exc
        yield


def atomic_json(path, data):
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(data, handle, sort_keys=True)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temp, path)
            descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        finally:
            temp.unlink(missing_ok=True)


def utcnow():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def run_job(kind, lock, state, operation, recipient=None):
    os.umask(0o077)
    started = time.monotonic()
    prefix = 'last-' if kind == 'backup' else f'last-{kind}-'
    try:
        private_directory(state)
        with shared_lock(lock):
            result = operation()
            result.update(at=utcnow(), duration_seconds=round(time.monotonic() - started, 3))
            result.setdefault('event', f'{kind}_verified')
            atomic_json(state / (prefix + 'success.json'), result)
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception as exc:
        # External command stderr and dump contents are never included in these exceptions.
        detail = str(exc) if isinstance(exc, (RuntimeError, capture.CaptureError, offsite.OffsiteError)) else type(exc).__name__
        event = {'event': f'{kind}_failed', 'at': utcnow(), 'error': detail,
                 'duration_seconds': round(time.monotonic() - started, 3)}
        try:
            event['notification_sent'] = notify(recipient if recipient is not None
                                                else os.environ.get('DATA_BACKUP_EMAIL', ''), detail)
        except (OSError, ValueError, RuntimeError) as notify_exc:
            event.update(notification_sent=False, notification_error=type(notify_exc).__name__)
        try:
            private_directory(state)
            atomic_json(state / (prefix + 'failure.json'), event)
        except (OSError, RuntimeError) as state_exc:
            event['state_error'] = type(state_exc).__name__
        print(json.dumps(event, sort_keys=True), file=sys.stderr)
        return 1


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
