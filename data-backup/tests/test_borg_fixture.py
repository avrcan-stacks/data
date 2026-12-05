"""R1/R2: Borg integration fixture identity and failure diagnostics."""
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic_borg


class WorkerDiagnosticTests(unittest.TestCase):
    environ = {'BORG_PASSPHRASE': 'disposable-fixture-only', 'BORG_PASSCOMMAND': 'cat /secret/file',
               'DATA_BACKUP_API_TOKEN': 'tok3n-value', 'HOME': '/tmp', 'BORG_CACHE_DIR': '/tmp/cache'}

    def test_failure_reports_last_line_and_exit_code(self):
        result = subprocess.CompletedProcess(['worker'], 1, '', 'Creating archive at "/tmp/r"\nKeyError\n')
        message = synthetic_borg.worker_failure('create', 'data-daily-20250101T000000Z', result, self.environ)
        self.assertEqual('borg_bound create data-daily-20250101T000000Z failed (exit 1): KeyError', message)

    def test_secret_environment_values_are_redacted(self):
        stderr = 'passphrase disposable-fixture-only via cat /secret/file token tok3n-value in /tmp/cache\n'
        line = synthetic_borg.worker_diagnostic(stderr, self.environ)
        for secret in ('disposable-fixture-only', 'cat /secret/file', 'tok3n-value'):
            self.assertNotIn(secret, line)
        self.assertEqual(3, line.count('[redacted]'))
        self.assertIn('/tmp/cache', line)

    def test_empty_and_oversized_diagnostics_are_bounded(self):
        self.assertEqual('(no worker diagnostic)', synthetic_borg.worker_diagnostic('', {}))
        line = synthetic_borg.worker_diagnostic('x' * 1000, {})
        self.assertEqual(synthetic_borg.DIAGNOSTIC_LIMIT + 3, len(line))


class FixtureIdentityTests(unittest.TestCase):
    def test_root_is_refused(self):
        with mock.patch.object(synthetic_borg.os, 'geteuid', return_value=0):
            with self.assertRaisesRegex(SystemExit, 'non-root'):
                synthetic_borg.require_identity()

    def test_unresolvable_numeric_uid_names_the_cause(self):
        with mock.patch.object(synthetic_borg.os, 'geteuid', return_value=1001), \
             mock.patch.object(synthetic_borg.getpass, 'getuser',
                               side_effect=KeyError('getpwuid(): uid not found: 1001')):
            with self.assertRaisesRegex(SystemExit, 'uid 1001 has no resolvable user name; set USER and LOGNAME'):
                synthetic_borg.require_identity()

    def test_explicit_user_name_is_accepted(self):
        with mock.patch.object(synthetic_borg.os, 'geteuid', return_value=1001), \
             mock.patch.dict(os.environ, {'LOGNAME': 'data-backup-ci'}):
            self.assertEqual('data-backup-ci', synthetic_borg.require_identity())


if __name__ == '__main__':
    unittest.main()
