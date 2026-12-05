import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backup

class NotificationTests(unittest.TestCase):
    def test_no_recipient_is_reported(self):
        self.assertFalse(backup.notify('', 'synthetic failure'))

    def test_header_injection_rejected(self):
        with self.assertRaises(ValueError):
            backup.notify('user@example.test\nBcc: other@example.test', 'synthetic')

    def test_sendmail_failure_propagates(self):
        with mock.patch.object(backup.subprocess, 'run') as command:
            command.return_value.returncode = 1
            with self.assertRaises(RuntimeError):
                backup.notify('user@example.test', 'synthetic')

if __name__ == '__main__':
    unittest.main()


class TransportIntegrationTests(unittest.TestCase):
    def test_synthetic_executable_receives_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            transport = root / 'sendmail'
            transport.write_text('#!/bin/sh\ncat > "$DATA_TEST_LETTER"\n')
            transport.chmod(0o700)
            with mock.patch.dict(os.environ, {'DATA_BACKUP_SENDMAIL': str(transport),
                                             'DATA_TEST_LETTER': str(root / 'letter')}):
                self.assertTrue(backup.notify('owner@example.test', 'fixture only'))
            self.assertIn('fixture only', (root / 'letter').read_text())


class NotificationPolicyTests(unittest.TestCase):
    def test_persistent_suppression_reminder_change_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.dict(os.environ, {'DATA_BACKUP_NOTIFICATION_DEDUPLICATION': 'enabled'}), \
             mock.patch.object(backup, 'notify', return_value=True) as deliver, \
             mock.patch.object(backup.time, 'time', return_value=1000) as now, \
             contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            state = Path(tmp) / 'state'
            lock = Path(tmp) / 'lock'

            def fail(reason):
                result = backup.run_job('backup', lock, state, mock.Mock(side_effect=RuntimeError(reason)),
                                        'recovery@example.test')
                self.assertEqual(1, result)
                return json.loads((state / 'last-failure.json').read_text())

            self.assertTrue(fail('disk reserve')['notification_sent'])
            receipt = state / 'notification-backup.json'
            self.assertEqual(0o600, receipt.stat().st_mode & 0o777)
            self.assertNotIn('disk reserve', receipt.read_text())
            now.return_value += backup.NOTIFICATION_INTERVAL - 1
            self.assertTrue(fail('disk reserve')['notification_suppressed'])
            self.assertEqual(1, deliver.call_count)
            now.return_value += 1
            self.assertTrue(fail('disk reserve')['notification_sent'])
            self.assertTrue(fail('integrity check')['notification_sent'])
            self.assertEqual(3, deliver.call_count)
            self.assertEqual(0, backup.run_job('backup', lock, state, dict))
            self.assertFalse(receipt.exists())
            self.assertTrue(fail('integrity check')['notification_sent'])
            self.assertEqual(4, deliver.call_count)

    def test_transport_and_state_failures_reported_without_suppression(self):
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.dict(os.environ, {'DATA_BACKUP_NOTIFICATION_DEDUPLICATION': 'enabled'}), \
             mock.patch.object(backup, 'notify', side_effect=[RuntimeError('transport failed'), True]) as deliver:
            state = Path(tmp) / 'state'
            backup.private_directory(state)
            unrelated = Path(tmp) / 'unrelated'
            unrelated.write_text('leave intact')
            (state / 'notification-monitor.json').symlink_to(unrelated)
            event = {}
            backup.notify_event(state, 'monitor', event, 'recovery@example.test', 'stale', 'stale')
            self.assertEqual('transport failed', event['notification_error'])
            self.assertIn('notification_state_error', event)
            self.assertFalse(event['notification_sent'])
            event = {}
            backup.notify_event(state, 'monitor', event, 'recovery@example.test', 'stale', 'stale')
            self.assertTrue(event['notification_sent'])
            self.assertEqual('leave intact', unrelated.read_text())
            self.assertEqual(2, deliver.call_count)
