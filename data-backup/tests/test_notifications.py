from pathlib import Path
import sys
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
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            transport = root / 'sendmail'
            transport.write_text('#!/bin/sh\ncat > "$DATA_TEST_LETTER"\n')
            transport.chmod(0o700)
            with mock.patch.dict(os.environ, {'DATA_BACKUP_SENDMAIL': str(transport),
                                             'DATA_TEST_LETTER': str(root / 'letter')}):
                self.assertTrue(backup.notify('owner@example.test', 'fixture only'))
            self.assertIn('fixture only', (root / 'letter').read_text())
