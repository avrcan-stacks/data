#!/usr/bin/env python3
"""Check backup status and report staleness without accessing databases or Borg."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import sys
import backup

CHECKS = {
    'last-local-success.json': dt.timedelta(hours=26),
    'last-success.json': dt.timedelta(hours=26),
    'last-integrity-success.json': dt.timedelta(days=8),
    'last-restore-success.json': dt.timedelta(days=32),
}

def timestamp(path):
    data = json.loads(path.read_text(encoding='utf-8'))
    value = dt.datetime.fromisoformat(data['at'])
    if value.tzinfo is None:
        raise ValueError('timestamp has no timezone')
    return value.astimezone(dt.timezone.utc)

def assess(state, storage, warning_bytes, now=None):
    if now is None:
        now = dt.datetime.now(dt.timezone.utc)
    issues = []
    timestamps = {}
    remote_bytes = None
    for filename, maximum_age in CHECKS.items():
        try:
            value = timestamp(state / filename)
            if value > now or now - value > maximum_age:
                issues.append({'type': 'stale', 'check': filename})
            timestamps[filename] = value
            if filename == 'last-success.json':
                remote_bytes = json.loads((state / filename).read_text()).get('remote_free_bytes_before_upload')
        except (OSError, ValueError, KeyError, TypeError):
            issues.append({'type': 'missing_or_invalid', 'check': filename})
    for failure_file, success_file, label in (
            ('last-failure.json', 'last-success.json', 'backup'),
            ('last-integrity-failure.json', 'last-integrity-success.json', 'integrity'),
            ('last-restore-failure.json', 'last-restore-success.json', 'restore'),
            ('last-local-retention-failure.json', 'last-local-retention-success.json', 'local_retention'),
            ('last-retention-failure.json', 'last-retention-success.json', 'remote_retention')):
        try:
            failed = timestamp(state / failure_file)
            last_ok = timestamps.get(success_file)
            if last_ok is None and (state / success_file).is_file():
                last_ok = timestamp(state / success_file)
            if last_ok is None or failed >= last_ok:
                issues.append({'type': 'failed_execution', 'check': label})
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError):
            issues.append({'type': 'missing_or_invalid', 'check': failure_file})
    free = shutil.disk_usage(storage).free
    if free < warning_bytes:
        issues.append({'type': 'capacity_warning', 'free_bytes': free})
    remote_warning = backup.configured_bytes('DATA_BACKUP_REMOTE_WARNING_BYTES', 100 * 1024**3)
    if isinstance(remote_bytes, int) and remote_bytes < remote_warning:
        issues.append({'type': 'remote_capacity_warning', 'free_bytes_at_last_upload': remote_bytes})
    return issues

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--state-dir', type=Path, required=True)
    p.add_argument('--storage', type=Path, required=True)
    p.add_argument('--warning-bytes', type=int, default=backup.configured_bytes('DATA_BACKUP_LOCAL_WARNING_BYTES', 150 * 1024**3))
    p.add_argument('--recipient', default=os.environ.get('DATA_BACKUP_EMAIL', ''))
    args = p.parse_args()
    if args.warning_bytes < 0:
        p.error('warning threshold must be nonnegative')
    try:
        issues = assess(args.state_dir, args.storage, args.warning_bytes)
        result = {'event': 'monitor_alert' if issues else 'monitor_ok', 'issues': issues}
        if issues:
            try:
                result['notification_sent'] = backup.notify(args.recipient, json.dumps(issues))
            except (OSError, ValueError, RuntimeError) as exc:
                result['notification_sent'] = False
                result['notification_error'] = str(exc)
        print(json.dumps(result, sort_keys=True))
        return 1 if issues else 0
    except (OSError, ValueError) as exc:
        print(json.dumps({'event': 'monitor_failed', 'error': str(exc)}), file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
