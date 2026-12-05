import datetime as dt
import json
import io
import contextlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import monitor

class MonitorTests(unittest.TestCase):
    def test_synthetic_notification_transport_and_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = ['monitor.py', '--state-dir', tmp, '--storage', tmp, '--recipient', 'synthetic@example.test']
            with mock.patch.object(sys, 'argv', args), mock.patch.object(monitor.backup, 'notify', return_value=True) as send:
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(monitor.main(), 1)
                self.assertTrue(json.loads(output.getvalue())['notification_sent'])
                send.assert_called_once()
            with mock.patch.object(sys, 'argv', args), mock.patch.object(monitor.backup, 'notify', side_effect=RuntimeError('synthetic failure')):
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(monitor.main(), 1)
                self.assertIn('notification_error', json.loads(output.getvalue()))

    def test_missing_and_capacity_are_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            issues = monitor.assess(Path(tmp), tmp, 10**30)
            self.assertEqual(len([x for x in issues if x['type'] == 'missing_or_invalid']), 4)
            self.assertTrue(any(x['type'] == 'capacity_warning' for x in issues))

    def test_fresh_stale_and_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc)
            for name in monitor.CHECKS:
                (root / name).write_text(json.dumps({'at': now.isoformat()}))
            self.assertEqual(monitor.assess(root, root, 0, now), [])
            (root / 'last-failure.json').write_text(json.dumps({'at': (now + dt.timedelta(minutes=1)).isoformat()}))
            issues = monitor.assess(root, root, 0, now + dt.timedelta(hours=30))
            self.assertTrue(any(i['type'] == 'failed_execution' for i in issues))
            self.assertEqual(len([i for i in issues if i['type'] == 'stale']), 2)

if __name__ == '__main__':
    unittest.main()


class MonitorExecutionFailureTests(unittest.TestCase):
    def test_bad_configuration_and_missing_storage_send_once(self):
        import os
        for reason in ('configuration', 'missing-storage'):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                args = ['monitor.py', '--state-dir', str(root), '--storage', str(root / 'missing'),
                        '--recipient', 'synthetic@example.test']
                env = {'DATA_BACKUP_LOCAL_WARNING_BYTES': 'invalid' if reason == 'configuration' else '0'}
                with mock.patch.object(sys, 'argv', args), mock.patch.dict(os.environ, env), \
                     mock.patch.object(monitor.backup, 'notify', side_effect=RuntimeError('synthetic offline')) as send, \
                     contextlib.redirect_stderr(io.StringIO()) as output:
                    self.assertEqual(1, monitor.main())
                send.assert_called_once()
                event = json.loads(output.getvalue())
                self.assertEqual('monitor_failed', event['event'])
                self.assertFalse(event['notification_sent'])
                self.assertIn('notification_error', event)
                self.assertEqual(event, json.loads((root / 'last-monitor-failure.json').read_text()))
