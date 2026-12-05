import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]

class ExecutionTests(unittest.TestCase):
    def test_backup_lock_contention_fails_before_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lock_path = root / 'lock'
            with lock_path.open('w') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                result = subprocess.run([sys.executable, str(ROOT / 'backup.py'), '--lock-file', str(lock_path),
                                         '--staging-root', str(root / 'staging'), '--scratch', str(root),
                                         '--state-dir', str(root / 'state')], capture_output=True, text=True)
            self.assertEqual(result.returncode, 75)
            event = json.loads(result.stderr)
            self.assertEqual(event['event'], 'backup_failed')
            self.assertIn('lock', event['error'])
            self.assertTrue(event['retryable_lock_contention'])
            self.assertFalse((root / 'staging').exists())

    def test_systemd_schedules_and_lock(self):
        daily = (ROOT / 'systemd/data-backup.timer').read_text()
        weekly = (ROOT / 'systemd/data-backup-integrity.timer').read_text()
        self.assertIn('OnCalendar=*-*-* 03:00:00 UTC', daily)
        self.assertIn('Persistent=true', daily)
        self.assertIn('OnCalendar=Sun *-*-* 05:00:00 UTC', weekly)
        self.assertIn('Persistent=true', weekly)
        monthly = (ROOT / 'systemd/data-backup-restore.timer').read_text()
        self.assertIn('OnCalendar=*-*-01 07:00:00 UTC', monthly)
        self.assertIn('Persistent=true', monthly)
        for unit in ('data-backup.service', 'data-backup-integrity.service', 'data-backup-restore.service'):
            definition = (ROOT / 'systemd' / unit).read_text()
            self.assertIn('Restart=on-failure', definition)
            self.assertIn('RestartPreventExitStatus=1', definition)
            self.assertIn('--lock-file /run/lock/data-backup.lock', (ROOT / 'systemd' / unit).read_text())

if __name__ == '__main__':
    unittest.main()


class BackupRetentionIntegrationTests(unittest.TestCase):
    def test_failed_execution_cannot_trigger_cleanup(self):
        sys.path.insert(0, str(ROOT))
        import backup
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            after = mock.Mock()
            with contextlib.redirect_stderr(io.StringIO()):
                code = backup.run_job('backup', root / 'lock', root / 'state',
                                      mock.Mock(side_effect=RuntimeError('offsite failed')),
                                      recipient='', after_success=after)
            self.assertEqual(code, 1)
            after.assert_not_called()
            self.assertFalse((root / 'state/last-success.json').exists())
            self.assertTrue((root / 'state/last-failure.json').exists())

    def test_inventory_retry_is_opt_in_and_preserves_success(self):
        sys.path.insert(0, str(ROOT))
        import backup
        import capture
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / 'state'
            backup.private_directory(state)
            previous = {'at': '2025-01-01T00:00:00+00:00', 'archive_id': 'a' * 64}
            backup.atomic_json(state / 'last-success.json', previous)
            argv = ['backup.py', '--lock-file', str(root / 'lock'), '--staging-root', str(root / 'stage'),
                    '--scratch', str(root / 'scratch'), '--state-dir', str(state),
                    '--recipient', 'recovery@example.test']
            for enabled, error, attempts in (
                    ('disabled', capture.InventoryDrift('inventory changed'), 1),
                    ('enabled', capture.InventoryDrift('inventory changed'), 4),
                    ('enabled', capture.CaptureError('dump integrity error'), 1)):
                with self.subTest(enabled=enabled, error=error), \
                     mock.patch.dict(os.environ, {'DATA_BACKUP_INVENTORY_DRIFT_RETRY': enabled,
                                                  'DATA_BACKUP_NOTIFICATION_DEDUPLICATION': 'disabled'}), \
                     mock.patch.object(sys, 'argv', argv), \
                     mock.patch.object(backup.capture, 'capture', side_effect=error) as capture_attempt, \
                     mock.patch.object(backup.offsite, 'archive') as archive, \
                     mock.patch.object(backup.retention, 'local') as retain, \
                     mock.patch.object(backup, 'notify', return_value=True) as notify, \
                     mock.patch.object(backup.time, 'sleep') as sleep, \
                     contextlib.redirect_stderr(io.StringIO()) as events:
                    self.assertEqual(1, backup.main())
                archive.assert_not_called()
                retain.assert_not_called()
                self.assertEqual(attempts, capture_attempt.call_count)
                self.assertEqual(attempts, notify.call_count)
                self.assertEqual([mock.call(900)] * (attempts - 1), sleep.call_args_list)
                observed = [json.loads(line)['retryable_inventory_drift'] for line in events.getvalue().splitlines()]
                self.assertEqual([True] * (attempts - 1) + [False], observed)
                failure = json.loads((state / 'last-failure.json').read_text())
                self.assertEqual(isinstance(error, capture.InventoryDrift), failure['inventory_drift'])
                self.assertFalse(failure['retryable_inventory_drift'])
                self.assertTrue(failure['notification_sent'])
                self.assertEqual(previous, json.loads((state / 'last-success.json').read_text()))
                self.assertFalse((state / 'last-local-success.json').exists())
