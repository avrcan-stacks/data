import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import diagnose_restore as diag
import evidence
import recovery


class DiagnosticRunTests(unittest.TestCase):
    def test_observer_failure_retains_original_strict_failure(self):
        db = {'name': 'synthetic_db', 'evidence': {'objects': [], 'samples': []}}
        def observer(*_args):
            raise ValueError('PRIVATE_SQL_OR_ROW')
        with self.assertRaises(recovery.RecoveryError) as caught:
            recovery.compare_database_evidence(None, 'postgis', 16, db,
                {'objects': [], 'samples': [['synthetic.t', 1, 'PRIVATE_DIGEST']]}, 'fixture', observer)
        self.assertIn('restored fixture differs', str(caught.exception))
        self.assertNotIn('PRIVATE', str(caught.exception))
        self.assertIsNone(caught.exception.__context__)

    def test_observer_cannot_run_on_equal_evidence(self):
        observer = mock.Mock()
        db = {'name': 'synthetic_db', 'evidence': {'objects': [], 'samples': []}}
        recovery.compare_database_evidence(None, 'postgis', 16, db, db['evidence'], 'fixture', observer)
        observer.assert_not_called()

    def test_timezone_probe_is_separate_and_value_free(self):
        expected = {'objects': [], 'samples': [['synthetic.t', 1, 'PRIVATE_EXPECTED_DIGEST']]}
        actual = {'objects': [], 'samples': [['synthetic.t', 1, 'PRIVATE_ACTUAL_DIGEST']]}
        db = {'name': 'synthetic_db', 'evidence': expected, 'extensions': []}
        target = mock.Mock()
        target.name = 'synthetic-target'
        with tempfile.TemporaryDirectory() as temporary, \
             mock.patch.object(diag, 'sessions', return_value={'TimeZone': 'UTC'}), \
             mock.patch.object(evidence, 'database', return_value=expected) as collect, \
             contextlib.redirect_stdout(io.StringIO()) as output:
            diag.observe(target, 'postgis', 16, db, actual, Path(temporary), wait_seconds=0)
            report = json.loads((Path(temporary) / 'first-mismatch.json').read_text())
        self.assertTrue(report['strict_comparison_failed'])
        self.assertTrue(report['utc_only']['matches_captured_evidence'])
        self.assertTrue(report['capture_normalized']['matches_captured_evidence'])
        self.assertEqual(2, collect.call_count)
        self.assertNotIn('PRIVATE', output.getvalue())

    def test_pin_mismatch_never_calls_recovery(self):
        with tempfile.TemporaryDirectory() as temporary, \
             mock.patch.object(sys, 'argv', ['diagnose_restore.py', '--run-dir', temporary]), \
             mock.patch.object(diag.backup, 'shared_lock', return_value=contextlib.nullcontext()), \
             mock.patch.object(diag, 'config', return_value={}), \
             mock.patch.object(diag, 'preflight', return_value={}), \
             mock.patch.object(recovery, 'docker', return_value=b''), \
             mock.patch.object(json, 'loads', return_value={'archive': 'wrong'}), \
             mock.patch.object(Path, 'read_text', return_value='{}'), \
             mock.patch.object(recovery, 'recover') as recover, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(1, diag.main())
            recover.assert_not_called()

    def test_consumed_run_directory_is_not_reusable(self):
        with tempfile.TemporaryDirectory() as temporary, \
             mock.patch.object(sys, 'argv', ['diagnose_restore.py', '--run-dir', temporary]), \
             mock.patch.object(diag.backup, 'shared_lock', side_effect=RuntimeError('PRIVATE_ERROR')), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(1, diag.main())
            with self.assertRaises(FileExistsError):
                diag.main()
        self.assertNotIn('PRIVATE_ERROR', output.getvalue())
