import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

PHYSICAL = Path(__file__).resolve().parents[1] / "physical"
sys.path.insert(0, str(PHYSICAL))
from borg_proof import create_once, pins_match, record_receipt, verify_member
from ledger import Attempt, guarded, sha256, shared_lock
from verify import verify_outer, wal_argv


NAME = "pg16-physical-20261206T191727Z"
REPO = "1" * 64
ARCHIVE = "2" * 64
HISTORY = {"protected": "3" * 64}


class PhysicalReviewTests(unittest.TestCase):
    def setUp(self):
        staging = tempfile.TemporaryDirectory()
        self.addCleanup(staging.cleanup)
        self.root = Path(staging.name)
        self.script = self.root / "probe.py"
        self.script.write_text("print('synthetic attempt')\n")
        self.expected = sha256(self.script)
        self.events = self.root / "events"
        self.events.mkdir(mode=0o700)

    def attempt(self, name="first", **retry):
        return Attempt(self.events, name, "a" * 40,
                       {"probe.py": (self.script, self.expected)}, **retry)

    def record(self, name, event):
        return json.loads((self.events / name / (event + ".json")).read_bytes())

    def candidate(self):
        return {"name": NAME, "archive_id": ARCHIVE, "repo_id": REPO,
                "encryption": "repokey-blake2", "file_count": "2", "original_bytes": "10"}

    def created(self, attempt, code, payload):
        self.metadata = self.root / "candidate.json"
        self.intent = self.root / "namespace-intent"
        listing = iter((HISTORY, {**HISTORY, NAME: ARCHIVE}))

        def borg_create():
            self.metadata.write_text(payload)
            return code, self.metadata

        return create_once(attempt, self.intent, NAME, REPO, HISTORY,
                           lambda: next(listing), borg_create)

    def test_warning_error_interrupt_and_missing_status_precede_json(self):
        for index, code in enumerate((1, 2, -15, None, False)):
            name = f"attempt-{index}"
            with self.subTest(code=code):
                with self.assertRaises(RuntimeError):
                    self.created(self.attempt(name), code, "invalid JSON")
                self.assertEqual(self.record(name, "borg-create-status")["exit_status"], code)
                self.intent.unlink()

    def test_metadata_type_failure_preserves_durable_intent_and_pin(self):
        candidate = {**self.candidate(), "original_bytes": []}
        with self.assertRaises(ValueError):
            self.created(self.attempt(), 0, json.dumps(candidate))
        self.assertEqual(self.record("first", "borg-create-status")["exit_status"], 0)
        self.assertEqual(self.record("first", "borg-created-pin")["archive_id"], ARCHIVE)
        self.assertTrue(self.intent.is_file())
        retry = self.attempt("retry", retry_of="first", reason="approved-read-only-resume")
        with self.assertRaises(FileExistsError):
            self.created(retry, 0, json.dumps(self.candidate()))
        pins_match({**HISTORY, NAME: ARCHIVE}, HISTORY, NAME, ARCHIVE)
        with self.assertRaises(RuntimeError):
            pins_match({**HISTORY, NAME: ARCHIVE}, HISTORY, NAME)
        with self.assertRaises(RuntimeError):
            pins_match({**HISTORY, NAME: ARCHIVE}, HISTORY, NAME, "f" * 64)

    def test_receipt_failure_and_idempotency(self):
        candidate = self.created(self.attempt(), 0, json.dumps(self.candidate()))
        self.assertEqual(candidate["original_bytes"], 10)
        dest = self.root / "receipt.json"
        proof = {"archive_id": ARCHIVE, "repo_id": REPO, "outer_sha256": "a" * 64,
                 "wal_parsed": True, "full_hashes": True, "extract_exit_status": 0,
                 "pg_verifybackup_exit_status": 0, "create_exit_status": None,
                 "approved_resume": "synthetic-owner-authorization"}
        with self.assertRaises(RuntimeError):
            record_receipt(dest, candidate, {**proof, "approved_resume": ""})
        with patch("borg_proof.write_once", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                record_receipt(dest, candidate, proof)
        self.assertFalse(dest.exists())
        self.assertTrue(self.intent.exists())
        for _ in range(2):
            record_receipt(dest, candidate, proof)
        with self.assertRaises(RuntimeError):
            record_receipt(dest, candidate, {**proof, "extract_exit_status": 1})
        with self.assertRaises(RuntimeError):
            record_receipt(dest, candidate, {**proof, "outer_sha256": "b" * 64})

    def test_ledger_failure_prevents_launch_and_cleanup_still_runs(self):
        attempt = self.attempt()
        with patch.object(attempt, "event", side_effect=OSError("disk full")), \
                patch("ledger.subprocess.run") as child:
            with self.assertRaises(OSError):
                attempt.command("probe", ["unused"], script="probe.py", safe_args={},
                                cwd=self.root, env={}, timeout=1)
            child.assert_not_called()
            cleaned = []
            with self.assertRaises(OSError):
                guarded(attempt, lambda: True, lambda: self.fail("launched"), lambda: (cleaned.append(True), 0)[1])
            self.assertEqual(cleaned, [True])

    def test_startup_error_is_logged_before_retry_and_scratch_stays_private(self):
        first = self.attempt()
        with self.assertRaises(FileNotFoundError):
            first.command("probe", ["/missing/synthetic"], script="probe.py", safe_args={},
                          cwd=self.root, env={}, timeout=1)
        self.assertEqual(self.record("first", "probe-finish")["failure"], "FileNotFoundError")
        second = self.attempt("retry", retry_of="first", reason="reviewed-script-fix")
        code, stdout = second.command("probe", [sys.executable, str(second.frozen / "probe.py")],
                                      script="probe.py", safe_args={}, cwd=self.root, env={}, timeout=5)
        self.assertEqual(code, 0)
        self.assertEqual(stdout.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.record("retry", "probe-finish")["artifacts"]["probe.stdout"], sha256(stdout))
        self.assertEqual(self.record("retry", "run")["retry_of"], "first")

    def test_script_hash_changed_before_freeze_or_run(self):
        first = self.attempt()
        self.script.write_text("changed")
        with self.assertRaises(ValueError):
            self.attempt("changed")
        (first.frozen / "probe.py").write_text("changed")
        with patch("ledger.subprocess.run") as child:
            with self.assertRaises(ValueError):
                first.command("probe", ["unused"], script="probe.py", safe_args={},
                              cwd=self.root, env={}, timeout=1)
            child.assert_not_called()

    def test_guard_hold_and_resume_keep_existing_shared_lock(self):
        path = self.root / "lock"
        path.touch()
        inode = path.stat()
        first = self.attempt()
        cleaned = []
        with self.assertRaises(RuntimeError):
            with shared_lock(first, path, (inode.st_dev, inode.st_ino)):
                guarded(first, lambda: False, lambda: self.fail("launched"), lambda: (cleaned.append(1), 0)[1])
        self.assertEqual(self.record("first", "guard-admission")["state"], "hold")
        second = self.attempt("retry", retry_of="first", reason="guard-recovered")
        with shared_lock(second, path, (inode.st_dev, inode.st_ino)):
            self.assertEqual(guarded(second, lambda: True, lambda: 5, lambda: (cleaned.append(2), 0)[1]), 5)
        self.assertEqual(path.stat().st_ino, inode.st_ino)
        self.assertEqual(cleaned, [1, 2])
        self.assertEqual(self.record("retry", "cleanup-finish")["exit_status"], 0)

    def test_wal_command_is_strict_and_payload_symlink_rejected(self):
        payload = self.root / "payload"
        payload.mkdir()
        data = payload / "data"
        data.mkdir()
        (payload / "metadata").mkdir()
        image = payload / "production-image.tar"
        image.write_bytes(b"synthetic")
        manifest = payload / "SHA256SUMS"
        manifest.write_text(f"{sha256(image)}  production-image.tar\n")
        expected = sha256(manifest)
        self.assertEqual(verify_outer(payload, expected)["files"], 1)
        image.unlink()
        image.symlink_to(self.script)
        with self.assertRaisesRegex(ValueError, "unsafe payload file"):
            verify_outer(payload, expected)
        command = wal_argv(data, "sha256:" + REPO, "pb-verify-synthetic", "999:999")
        self.assertEqual(command[-2:], ["-e", "/verify"])
        self.assertIn("--network=none", command)
        self.assertTrue(command[command.index("--mount") + 1].endswith(",readonly"))


if __name__ == "__main__":
    unittest.main()
