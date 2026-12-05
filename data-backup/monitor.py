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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-dir', type=Path, required=True)
    parser.add_argument('--storage', type=Path, required=True)
    parser.add_argument('--warning-bytes', type=int)
    parser.add_argument('--recipient', default=os.environ.get('DATA_BACKUP_EMAIL', ''))
    args = parser.parse_args()
    try:
        warning = args.warning_bytes
        if warning is None:
            warning = backup.configured_bytes('DATA_BACKUP_LOCAL_WARNING_BYTES', 150 * 1024**3)
        if warning < 0:
            raise ValueError('warning threshold must be nonnegative')
        issues = assess(args.state_dir, args.storage, warning)
    except (OSError, ValueError) as exc:
        result = {'event': 'monitor_failed', 'at': backup.utcnow(), 'error': str(exc)}
        backup.notify_event(args.state_dir, 'monitor', result, args.recipient, str(exc),
                            ('monitor_failed', type(exc).__name__, str(exc)))
        try:
            backup.private_directory(args.state_dir)
            backup.atomic_json(args.state_dir / 'last-monitor-failure.json', result)
        except (OSError, RuntimeError) as state_error:
            result['state_error'] = type(state_error).__name__
        print(json.dumps(result, sort_keys=True), file=sys.stderr)
        return 1
    result = {'event': 'monitor_alert' if issues else 'monitor_ok', 'issues': issues}
    if issues:
        # Capacity values fluctuate while the same warning remains active.
        condition = ('monitor_alert', sorted((issue['type'], issue.get('check', '')) for issue in issues))
        backup.notify_event(args.state_dir, 'monitor', result, args.recipient, json.dumps(issues), condition)
    else:
        backup.reset_notification(args.state_dir, 'monitor', result)
    print(json.dumps(result, sort_keys=True))
    return 1 if issues else 0


if __name__ == '__main__':
    sys.exit(main())
