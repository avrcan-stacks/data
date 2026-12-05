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
    archive = 'data-daily-20250101T000000Z'
    environ = {'BORG_PASSPHRASE': 'disposable-fixture-only', 'BORG_PASSCOMMAND': 'cat /secret/file',
               'DATA_BACKUP_API_TOKEN': 'tok3n-value', 'HOME': '/tmp', 'BORG_CACHE_DIR': '/tmp/cache'}

    def assert_unknown(self, stderr):
        self.assertEqual('UNKNOWN_WORKER_DIAGNOSTIC', synthetic_borg.worker_diagnostic(stderr))
        result = subprocess.CompletedProcess(['worker'], 1, 'synthetic stdout credential', stderr)
        self.assertEqual(f'borg_bound create {self.archive} failed (exit 1): UNKNOWN_WORKER_DIAGNOSTIC',
                         synthetic_borg.worker_failure('create', self.archive, result))

    def test_failure_reports_category_and_exit_code(self):
        for code in (1, 2, 75, -15):
            with self.subTest(code=code):
                result = subprocess.CompletedProcess(['worker'], code, '', 'KeyError\n')
                self.assertEqual(f'borg_bound create {self.archive} failed (exit {code}): WORKER_KEY_ERROR',
                                 synthetic_borg.worker_failure('create', self.archive, result))

    def test_secret_environment_values_are_not_forwarded(self):
        stderr = 'passphrase disposable-fixture-only via cat /secret/file token tok3n-value in /tmp/cache\n'
        with mock.patch.dict(os.environ, self.environ):
            self.assert_unknown(stderr)
        for secret in self.environ.values():
            self.assertNotIn(secret, synthetic_borg.worker_diagnostic(stderr))

    def test_empty_and_oversized_diagnostics_are_bounded(self):
        for stderr in ('', None):
            with self.subTest(stderr=stderr):
                self.assertEqual('NO_WORKER_DIAGNOSTIC', synthetic_borg.worker_diagnostic(stderr))
        for stderr in ('x' * 1000, 'x' * 1_000_000, 'x' * 1000 + '\nKeyError\n'):
            self.assert_unknown(stderr)

    def test_one_two_and_three_character_secrets(self):
        for secret in ('7', '89', '456'):
            with self.subTest(length=len(secret)), mock.patch.dict(os.environ, {'BORG_PASSPHRASE': secret}):
                for stderr in (secret, 'synthetic credential: ' + secret, secret + '\nKeyError\n'):
                    self.assert_unknown(stderr)
                    self.assertNotIn(secret, synthetic_borg.worker_diagnostic(stderr))

    def test_multiline_secrets(self):
        secret = 'synthetic-first-line\nsynthetic-last-line'
        with mock.patch.dict(os.environ, {'BORG_PASSPHRASE': secret}):
            for stderr in (secret, 'RuntimeError: ' + secret, secret.splitlines()[-1]):
                self.assert_unknown(stderr)
                for fragment in secret.splitlines():
                    self.assertNotIn(fragment, synthetic_borg.worker_diagnostic(stderr))

    def test_credentials_under_arbitrary_environment_names(self):
        for name in ('UNREMARKABLE', 'HOME', 'BORG_CACHE_DIR', 'some_other_setting'):
            with self.subTest(name=name), mock.patch.dict(os.environ, {name: 'synthetic-credential'}):
                self.assert_unknown('synthetic-credential')
                self.assert_unknown('RuntimeError: synthetic-credential')

    def test_unknown_exception_messages_and_tracebacks(self):
        for stderr in ('RuntimeError: synthetic-private-message', 'UnknownSyntheticError',
                       'KeyError: synthetic-private-message',
                       'Traceback (most recent call last):\n  synthetic-private-path\nKeyError\n'):
            with self.subTest(stderr=stderr):
                self.assert_unknown(stderr)

    def test_unexpected_stderr_never_selects_last_line(self):
        for stderr in ('synthetic-private-output', 'Creating archive at "/tmp/synthetic"\nKeyError\n',
                       'synthetic-private-output\nrepository identity mismatch\n',
                       'KeyError\nsynthetic-private-output', 'KeyError\nKeyError\n'):
            with self.subTest(stderr=stderr):
                self.assert_unknown(stderr)

    def test_embedded_control_characters(self):
        for control in ('\x00', '\x1b[31m', '\r', '\t', '\b', '\x7f', '\u2028', '\u202e'):
            for stderr in (control + 'KeyError', 'Key' + control + 'Error', 'KeyError' + control):
                with self.subTest(stderr=stderr):
                    self.assert_unknown(stderr)

    def test_only_exact_known_messages_are_recognized(self):
        expected = {
            'repository identity mismatch': 'REPOSITORY_IDENTITY_MISMATCH',
            'unexpected repository encryption mode': 'UNEXPECTED_ENCRYPTION_MODE',
            'unsupported Borg client version': 'UNSUPPORTED_BORG_VERSION',
            'invalid expected repository ID': 'INVALID_REPOSITORY_ID',
            'invalid expected archive ID': 'INVALID_ARCHIVE_ID',
            'verified archive ID changed': 'ARCHIVE_ID_CHANGED',
            'archive has no valid uncompressed size': 'INVALID_ARCHIVE_SIZE',
            'unsafe archive member': 'UNSAFE_ARCHIVE_MEMBER',
            'archive outside managed namespace': 'ARCHIVE_OUTSIDE_NAMESPACE',
            'Borg create failed or warned (exit 1)': 'BORG_CREATE_WARNING',
            'Borg create failed or warned (exit 2)': 'BORG_CREATE_ERROR',
            'Borg extract failed or warned (exit 1)': 'BORG_EXTRACT_WARNING',
            'Borg extract failed or warned (exit 2)': 'BORG_EXTRACT_ERROR',
            'KeyError': 'WORKER_KEY_ERROR',
        }
        self.assertEqual(expected, synthetic_borg.WORKER_DIAGNOSTICS)
        for message, category in expected.items():
            with self.subTest(message=message):
                self.assertEqual(category, synthetic_borg.worker_diagnostic(message))
                self.assertEqual(category, synthetic_borg.worker_diagnostic(message + '\n'))
                for stderr in (' ' + message, message + ' ', message + '\n\n',
                               'synthetic-prefix' + message, message + 'synthetic-suffix'):
                    self.assert_unknown(stderr)

    def test_unknown_diagnostic_fallback(self):
        for stderr in (' ', '\n', '\r\n', 'PermissionError: synthetic-detail',
                       'Borg create failed or warned (exit 999)', b'KeyError'):
            with self.subTest(stderr=stderr):
                self.assert_unknown(stderr)

    def test_diagnostics_do_not_consult_environment(self):
        with mock.patch.object(synthetic_borg.os, 'environ', None):
            self.assert_unknown('synthetic-credential')
            self.assertEqual('WORKER_KEY_ERROR', synthetic_borg.worker_diagnostic('KeyError\n'))

    def test_only_fixture_actions_and_archives_are_included(self):
        result = subprocess.CompletedProcess(['worker'], 2, 'synthetic-secret', 'KeyError\n')
        for action in ('create', 'extract'):
            for index in range(7):
                archive = f'data-daily-20250101T0000{index:02d}Z'
                self.assertEqual(f'borg_bound {action} {archive} failed (exit 2): WORKER_KEY_ERROR',
                                 synthetic_borg.worker_failure(action, archive, result))
        for label in ('synthetic-private-label', self.archive + '\nsynthetic-secret',
                      'data-daily-20250101T000007Z', 'KeyError\x1b[31m'):
            self.assertEqual('borg_bound unknown-action unknown-archive failed (exit 2): WORKER_KEY_ERROR',
                             synthetic_borg.worker_failure(label, label, result))

    def test_unexpected_exit_code_type_is_not_interpolated(self):
        result = subprocess.CompletedProcess(['worker'], 'synthetic-secret', '', '')
        self.assertEqual(f'borg_bound create {self.archive} failed (exit unknown): NO_WORKER_DIAGNOSTIC',
                         synthetic_borg.worker_failure('create', self.archive, result))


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
