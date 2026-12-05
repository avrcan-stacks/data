#!/usr/bin/env python3
"""Run daily logical capture and offsite verification."""
import argparse
import datetime as dt
import fcntl
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import time
import tempfile
from contextlib import contextmanager
import stat
import signal
import shutil
import capture
import capacity
import offsite
import retention

def notify(recipient, detail):
    if not recipient:
        return False
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+%-]*@[A-Za-z0-9.-]+', recipient):
        raise ValueError('invalid notification recipient')
    message = f'To: {recipient}\nSubject: DATA-BACKUP-01 failure\n\n{detail}\n'
    transport = Path(os.environ.get('DATA_BACKUP_SENDMAIL', '/usr/sbin/sendmail'))
    if not transport.is_absolute():
        raise ValueError('notification transport must be an absolute executable path')
    try:
        result = subprocess.run([str(transport), '-t'], input=message.encode(),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=45, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError('notification transport timed out') from exc
    if result.returncode:
        raise RuntimeError(f'notification failed (exit {result.returncode})')
    return True

def private_directory(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    metadata = path.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.geteuid() or metadata.st_mode & 0o077:
        raise RuntimeError('state or scratch directory must be private and owner controlled')


class LockContention(RuntimeError):
    pass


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
            raise LockContention('another backup operation holds the lock') from exc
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


def run_job(kind, lock, state, operation, recipient=None, after_success=None):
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
            if after_success is not None:
                try:
                    result.update(after_success(result))
                except (OSError, RuntimeError) as exc:
                    update = {'at': utcnow(), 'event': 'local_retention_failed', 'error': type(exc).__name__}
                    result['local_retention'] = update
                    try:
                        atomic_json(state / 'last-local-retention-failure.json', update)
                    except OSError:
                        result['local_retention']['state_write_failed'] = True
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception as exc:
        # External command stderr and dump contents are never included in these exceptions.
        detail = str(exc) if isinstance(exc, (RuntimeError, capture.CaptureError, offsite.OffsiteError)) else type(exc).__name__
        retry = isinstance(exc, LockContention)
        event = {'event': f'{kind}_failed', 'retryable_lock_contention': retry, 'at': utcnow(), 'error': detail,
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
        return 75 if retry else 1


def configured_bytes(key, default):
    value = int(os.environ.get(key, default))
    if value < 0:
        raise ValueError('capacity thresholds must be nonnegative')
    return value


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--staging-root', type=Path, required=True)
    p.add_argument('--scratch', type=Path, required=True)
    p.add_argument('--state-dir', type=Path, required=True)
    p.add_argument('--lock-file', type=Path, required=True)
    p.add_argument('--recipient', default=os.environ.get('DATA_BACKUP_EMAIL', ''))
    args = p.parse_args()
    def execute():
        reserve = capacity.configured_reserve()
        private_directory(args.scratch)
        stage = capture.capture(args.staging_root, reserve, args.scratch)
        atomic_json(args.state_dir / 'last-local-success.json', {'at': utcnow(), 'local_stage': str(stage)})
        result = offsite.archive(stage, args.scratch, offsite.REPOSITORY,
                                 offsite.REPOSITORY_ID, offsite.production_env(), reserve=reserve)
        inventory = json.loads((stage / 'inventory.json').read_text())
        result.update(
            database_count=sum(db['allow_connections'] for value in inventory.values() for db in value['databases']),
            local_stage=str(stage), staging_free_bytes=shutil.disk_usage(args.staging_root).free)
        receipts = args.state_dir / 'verified-archives'
        private_directory(receipts)
        atomic_json(receipts / (result['archive'] + '.json'), result)
        return result

    def complete(result):
        stage = Path(result['local_stage'])
        atomic_json(stage / 'OFFSITE_COMPLETE', result)
        if os.environ.get('DATA_BACKUP_LOCAL_RETENTION') != 'enabled':
            return {'local_retention': 'disabled'}
        removed = retention.local(args.staging_root, stage, offsite.REPOSITORY_ID)
        atomic_json(args.state_dir / 'last-local-retention-success.json', {'at': utcnow(), 'removed': len(removed)})
        return {'local_retention_removed': len(removed)}

    return run_job('backup', args.lock_file, args.state_dir, execute, args.recipient, complete)


if __name__ == '__main__':
    def terminate(_signal, _frame):
        raise RuntimeError('backup interrupted')
    signal.signal(signal.SIGTERM, terminate)
    sys.exit(main())
