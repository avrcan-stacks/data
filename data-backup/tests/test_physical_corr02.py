import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "physical"))
from ledger import Attempt, guarded, sha256
from borg_proof import record_receipt


class CorrectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        script = self.root / "probe.py"
        script.write_text("pass")
        self.attempt = Attempt(self.root, "run", "a" * 40,
                               {"probe.py": (script, sha256(script))})

    def test_denied_preflight(self):
        for value in (2, 9, 0, False, None, {}, "yes"):
            with self.subTest(value=value), patch.object(self.attempt, "event"):
                called = []
                with self.assertRaises(RuntimeError):
                    guarded(self.attempt, lambda: value, lambda: called.append("operation"),
                            lambda: (called.append("cleanup"), 0)[1])
                self.assertEqual(called, ["cleanup"])

    def test_final_sample_and_cleanup_contract(self):
        for value in (2, 0, False, None, {}, True, 9):
            with self.subTest(value=value), patch.object(self.attempt, "event"):
                samples = iter((True, value))
                if value is True:
                    self.assertEqual(guarded(self.attempt, lambda: next(samples), lambda: 5, lambda: 0), 5)
                else:
                    with self.assertRaises(RuntimeError):
                        guarded(self.attempt, lambda: next(samples), lambda: 5, lambda: 0)
                if type(value) is int and value == 0:
                    self.assertEqual(guarded(self.attempt, lambda: True, lambda: 5, lambda: value), 5)
                else:
                    with self.assertRaises(RuntimeError):
                        guarded(self.attempt, lambda: True, lambda: 5, lambda: value)

    def test_exceptions_and_cleanup_context(self):
        def fail():
            raise ValueError("synthetic")
        for stage in ("pre", "post", "operation"):
            with self.subTest(stage=stage), patch.object(self.attempt, "event"):
                samples = iter((True, None))
                def probe():
                    if stage == "pre" or (stage == "post" and next(samples) is None):
                        fail()
                    return True
                cleaned = []
                with self.assertRaises(ValueError):
                    guarded(self.attempt, probe, fail if stage == "operation" else lambda: 1,
                            lambda: (cleaned.append(1), 0)[1])
                self.assertEqual(cleaned, [1])
        with patch.object(self.attempt, "event"):
            with self.assertRaises(ValueError) as caught:
                guarded(self.attempt, lambda: True, lambda: 1 / 0, fail)
            self.assertIsInstance(caught.exception.__context__, ZeroDivisionError)

    def receipt(self, path):
        candidate = dict(archive_id="a" * 64, repo_id="b" * 64)
        proof = dict(archive_id="a" * 64, repo_id="b" * 64,
                     outer_sha256="c" * 64, wal_parsed=True, full_hashes=True,
                     extract_exit_status=0, pg_verifybackup_exit_status=0,
                     create_exit_status=0)
        record_receipt(path, candidate, proof)

    def test_receipt_sync_failure_and_retry(self):
        path = self.root / "receipt"
        with patch("ledger.sync_dir", side_effect=OSError("synthetic")):
            with self.assertRaises(OSError):
                self.receipt(path)
        self.assertTrue(path.is_file())
        with patch("borg_proof.sync_dir", side_effect=OSError("synthetic")) as sync:
            with self.assertRaises(OSError):
                self.receipt(path)
            sync.assert_called_once_with(path.parent)
        with patch("borg_proof.sync_dir", wraps=__import__("ledger").sync_dir) as sync:
            self.receipt(path)
            sync.assert_called_once_with(path.parent)

    def test_unsafe_receipts(self):
        target = self.root / "target"
        self.receipt(target)
        path = self.root / "receipt"
        path.symlink_to(target)
        with self.assertRaises(OSError):
            self.receipt(path)
        path.unlink()
        os.link(target, path)
        with self.assertRaisesRegex(RuntimeError, "unsafe"):
            self.receipt(path)
        path.unlink()
        target.chmod(0o644)
        with self.assertRaisesRegex(RuntimeError, "unsafe"):
            self.receipt(target)
        target.chmod(0o600)
        target.write_text("conflict")
        with self.assertRaisesRegex(RuntimeError, "conflicts"):
            self.receipt(target)
