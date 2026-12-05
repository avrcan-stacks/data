import fcntl
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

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
        import contextlib
        import io
        from unittest import mock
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
