import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capture
import retention

class LocalRetentionTests(unittest.TestCase):
    def make_success(self, root, day):
        stage = root / f'capture-{day}'
        stage.mkdir(mode=0o700)
        (stage / 'data').write_text('synthetic')
        capture.write_json(stage / 'SHA256SUMS.json', capture.manifest(stage))
        capture.write_json(stage / 'CAPTURE_COMPLETE', {})
        capture.write_json(stage / 'OFFSITE_COMPLETE', {'archive': f'data-daily-202501{day:02d}T000000Z', 'local_stage': str(stage)})
        for marker in ('SHA256SUMS.json', 'CAPTURE_COMPLETE', 'OFFSITE_COMPLETE'):
            (stage / marker).chmod(0o600)
        return stage

    def test_removes_only_old_successes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stages = [self.make_success(root, n) for n in range(1, 6)]
            (root / 'historical').mkdir()
            (root / 'capture-failed').mkdir(mode=0o700)
            removed = retention.local(root, stages[-1])
            self.assertEqual(set(removed), {'capture-1', 'capture-2'})
            self.assertTrue((root / 'historical').exists())
            self.assertTrue((root / 'capture-failed').exists())
            self.assertTrue(all(x.exists() for x in stages[2:]))

    def test_failed_or_nonlatest_run_deletes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stages = [self.make_success(root, n) for n in range(1, 5)]
            with self.assertRaises(retention.RetentionError):
                retention.local(root, stages[2])
            self.assertTrue(all(x.exists() for x in stages))
            (stages[0] / 'data').write_text('corrupted')
            with self.assertRaises(retention.RetentionError):
                retention.local(root, stages[-1])
            self.assertTrue(all(x.exists() for x in stages))

if __name__ == '__main__':
    unittest.main()


class LocalWorkflowTests(unittest.TestCase):
    make_success = LocalRetentionTests.make_success
    # This one enters via the daily job and runs actual filesystem retention.
    def test_completed_backup_triggers_retention_and_updates_receipt(self):
        import contextlib
        import io
        import os
        import backup
        import offsite
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage_root = root / 'staging'
            stage_root.mkdir(mode=0o700)
            old = [self.make_success(stage_root, day) for day in range(1, 5)]
            new = self.make_success(stage_root, 5)
            (new / 'OFFSITE_COMPLETE').unlink()
            (new / 'inventory.json').write_text('{"postgres":{"databases":[{"allow_connections":true}]}}')
            (new / 'SHA256SUMS.json').unlink()
            capture.write_json(new / 'SHA256SUMS.json', capture.manifest(new))
            def mark(stage, day):
                return {'archive': f'data-daily-202501{day:02d}T000000Z', 'archive_id': f'{day:064x}',
                        'repository_id': offsite.REPOSITORY_ID, 'local_stage': str(stage),
                        'manifest_sha256': capture.sha256(stage / 'SHA256SUMS.json')}
            for day, path in enumerate(old, 1):
                (path / 'OFFSITE_COMPLETE').unlink()
                capture.write_json(path / 'OFFSITE_COMPLETE', mark(path, day))
                (path / 'OFFSITE_COMPLETE').chmod(0o600)
            failed = stage_root / 'capture-failed'
            failed.mkdir(mode=0o700)
            failed.joinpath('partial').write_text('synthetic')
            argv = ['backup.py', '--staging-root', str(stage_root), '--scratch', str(root / 'scratch'),
                    '--state-dir', str(root / 'state'), '--lock-file', str(root / 'lock')]
            with mock.patch.object(sys, 'argv', argv), \
                 mock.patch.dict(os.environ, {'DATA_BACKUP_LOCAL_RETENTION': 'enabled'}), \
                 mock.patch.object(backup.capture, 'capture', return_value=new), \
                 mock.patch.object(backup.offsite, 'archive', return_value=mark(new, 5)), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, backup.main())
            self.assertEqual([False, False, True, True], [entry.exists() for entry in old])
            self.assertTrue(new.is_dir() and failed.is_dir())
            self.assertTrue((root / 'state/verified-archives/data-daily-20250105T000000Z.json').is_file())


class RetentionBoundaryTests(unittest.TestCase):
    make_success = LocalRetentionTests.make_success

    def test_nested_mount_fifo_and_symlink_are_rejected(self):
        import os
        for kind in ('mount', 'fifo', 'symlink'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                stages = [self.make_success(root, n) for n in range(1, 5)]
                old = stages[0]
                mounted = old / 'nested'
                actual_mount_id = retention.mount_id
                def mount(fd):
                    if os.readlink(f'/proc/self/fd/{fd}') == str(mounted):
                        return actual_mount_id(fd) + 1
                    return actual_mount_id(fd)
                if kind == 'mount':
                    mounted.mkdir()
                elif kind == 'fifo':
                    (old / 'OFFSITE_COMPLETE').unlink()
                    os.mkfifo(old / 'OFFSITE_COMPLETE', 0o600)
                else:
                    mounted.symlink_to(root)
                with mock.patch.object(retention, 'mount_id', side_effect=mount):
                    with self.assertRaises((retention.RetentionError, OSError)):
                        retention.local(root, stages[-1])
                self.assertTrue(all(stage.is_dir() for stage in stages))

    def test_interrupted_cleanup_resumes_only_in_quarantine(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stages = [self.make_success(root, n) for n in range(1, 5)]
            actual_entries = retention.entries
            def interrupted(fd, mount, *, delete=False):
                if delete:
                    os.unlink('data', dir_fd=fd)
                    raise InterruptedError('disposable loss during removal')
                return actual_entries(fd, mount, delete=delete)
            with mock.patch.object(retention, 'entries', side_effect=interrupted):
                with self.assertRaises(InterruptedError):
                    retention.local(root, stages[-1])
            self.assertFalse(stages[0].exists())
            self.assertEqual(2, len(list((root / retention.TRASH).iterdir())))
            self.assertEqual([], retention.local(root, stages[-1]))
            self.assertTrue(all(stage.is_dir() for stage in stages[1:]))
            self.assertEqual([], list((root / retention.TRASH).iterdir()))
