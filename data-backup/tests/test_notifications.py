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
