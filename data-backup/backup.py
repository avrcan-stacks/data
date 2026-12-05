#!/usr/bin/env python3
"""Run daily logical capture and offsite verification."""
import argparse
import datetime as dt
import fcntl
import hashlib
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

NOTIFICATION_INTERVAL = 24 * 60 * 60
INVENTORY_DRIFT_ATTEMPTS = 4
INVENTORY_DRIFT_WAIT = 15 * 60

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
def shared_lock(path, *, blocking=False):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'r+') as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1 or info.st_mode & 0o022:
            raise RuntimeError('unsafe shared lock file')
        try:
            mode = fcntl.LOCK_EX if blocking else fcntl.LOCK_EX | fcntl.LOCK_NB
            fcntl.flock(lock, mode)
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


def notification_state(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, 'r') as handle:
        info = os.fstat(handle.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_nlink != 1 or info.st_mode & 0o077):
            raise RuntimeError('unsafe notification state')
        record = json.load(handle)
    if (not isinstance(record, dict) or not re.fullmatch(r'[a-f0-9]{64}', str(record.get('fingerprint')))
            or 'sent_at' not in record or (record['sent_at'] is not None
                                            and type(record['sent_at']) not in (int, float))):
        raise ValueError('invalid notification state')
    return record


def notify_event(state, kind, event, recipient, detail, condition):
    def deliver():
        try:
            event['notification_sent'] = notify(recipient, detail)
        except (OSError, ValueError, RuntimeError) as exc:
            event.update(notification_sent=False, notification_error=str(exc))

    if not recipient or os.environ.get('DATA_BACKUP_NOTIFICATION_DEDUPLICATION') != 'enabled':
        deliver()
        return

    path = state / f'notification-{kind}.json'
    fingerprint = hashlib.sha256(json.dumps([recipient, condition], sort_keys=True).encode()).hexdigest()
    try:
        private_directory(state)
        with shared_lock(state / f'notification-{kind}.lock', blocking=True):
            try:
                prior = notification_state(path)
            except (OSError, ValueError, RuntimeError) as exc:
                event['notification_state_error'] = str(exc)
                prior = {}
            sent_at = prior.get('sent_at')
            if (prior.get('fingerprint') == fingerprint and sent_at is not None
                    and 0 <= time.time() - sent_at < NOTIFICATION_INTERVAL):
                event.update(notification_sent=False, notification_suppressed=True)
                return
            deliver()
            atomic_json(path, {'fingerprint': fingerprint, 'sent_at': time.time() if event['notification_sent'] else None})
    except (OSError, RuntimeError) as exc:
        event['notification_state_error'] = str(exc)
        if 'notification_sent' not in event:
            deliver()


def reset_notification(state, kind, result):
    if os.environ.get('DATA_BACKUP_NOTIFICATION_DEDUPLICATION') == 'enabled':
        try:
            private_directory(state)
            with shared_lock(state / f'notification-{kind}.lock', blocking=True):
                (state / f'notification-{kind}.json').unlink(missing_ok=True)
        except (OSError, RuntimeError) as exc:
            result['notification_state_error'] = str(exc)


def run_job(kind, lock, state, operation, recipient=None, after_success=None, *, inventory_retry=False):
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
            reset_notification(state, kind, result)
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
        contention = isinstance(exc, LockContention)
        drift = kind == 'backup' and isinstance(exc, capture.InventoryDrift)
        drift_retry = drift and inventory_retry
        event = {'event': f'{kind}_failed', 'retryable_lock_contention': contention, 'at': utcnow(), 'error': detail,
                 'inventory_drift': drift, 'retryable_inventory_drift': drift_retry,
                 'duration_seconds': round(time.monotonic() - started, 3)}
        # A fresh staging path is evidence, not a change to the failure itself.
        cause = exc.__cause__ if isinstance(exc, capture.CaptureError) else None
        condition = (type(exc).__name__, str(cause) if cause is not None else detail)
        notify_event(state, kind, event, recipient if recipient is not None
                     else os.environ.get('DATA_BACKUP_EMAIL', ''), detail, condition)
        try:
            private_directory(state)
            atomic_json(state / (prefix + 'failure.json'), event)
        except (OSError, RuntimeError) as state_exc:
            event['state_error'] = type(state_exc).__name__
        print(json.dumps(event, sort_keys=True), file=sys.stderr)
        if contention:
            return 75
        return 76 if drift_retry else 1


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

    attempts = INVENTORY_DRIFT_ATTEMPTS if os.environ.get('DATA_BACKUP_INVENTORY_DRIFT_RETRY') == 'enabled' else 1
    for attempt in range(1, attempts + 1):
        status = run_job('backup', args.lock_file, args.state_dir, execute, args.recipient, complete,
                         inventory_retry=attempt < attempts)
        if status != 76:
            # A contention during a drift retry must not start a fresh batch.
            return 1 if attempt > 1 and status == 75 else status
        time.sleep(INVENTORY_DRIFT_WAIT)


if __name__ == '__main__':
    def terminate(_signal, _frame):
        raise RuntimeError('backup interrupted')
    signal.signal(signal.SIGTERM, terminate)
    sys.exit(main())
