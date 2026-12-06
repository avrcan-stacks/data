from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capacity
import recovery


class CapacityTests(unittest.TestCase):
    def test_aggregate_shared_and_separate_storage(self):
        a, b = Path('/fixture/a'), Path('/fixture/b')
        with mock.patch.object(capacity.shutil, 'disk_usage', return_value=mock.Mock(free=100)):
            with mock.patch.object(capacity, 'filesystem', return_value=(1, 1)):
                with self.assertRaises(capacity.CapacityError):
                    capacity.require(20, (a, 45), (b, 45), margin=0)
            with mock.patch.object(capacity, 'filesystem', side_effect=[(1, 1), (2, 2)]):
                capacity.require(20, (a, 45), (b, 45), margin=0)

    def test_concurrent_consumption_terminates_running_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            available = [mock.Mock(free=2 * capacity.GIB), mock.Mock(free=0)]
            with mock.patch.object(capacity.shutil, 'disk_usage', side_effect=available), \
                 mock.patch.object(capacity, 'terminate_group', wraps=capacity.terminate_group) as stop:
                with self.assertRaises(capacity.CapacityError):
                    capacity.run([sys.executable, '-c', 'import time; time.sleep(30)'], [Path(tmp)],
                                 reserve=0, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                stop.assert_called_once()
                self.assertIsNotNone(stop.call_args.args[0].poll())

    def test_large_private_input_survives_polling_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            payload = b'synthetic input' * 100000
            outcome = capacity.run(
                [sys.executable, '-c', 'import signal,sys,time; signal.alarm(4); time.sleep(.3); '
                 'print(len(sys.stdin.buffer.read()))'],
                [path], reserve=0, input_bytes=payload, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(outcome.returncode, 0)
            self.assertEqual(int(outcome.stdout), len(payload))
            self.assertEqual(list(path.iterdir()), [])

    def test_extraction_failure_removes_partial_output_without_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            state = {'archive': 'data-daily-20250101T000000Z', 'archive_id': 'fixture',
                     'repository_id': 'repo', 'restore_peak_bytes': 0, 'uncompressed_archive_bytes': 1}
            def interrupted(_mode, _target, _repo_id, _env, path, *_args):
                (path / 'partial').write_text('synthetic')
                raise capacity.CapacityError('concurrent consumption')
            with mock.patch.object(recovery.offsite, 'repository_id', return_value='repo'), \
                 mock.patch.object(recovery.offsite, 'bound', side_effect=interrupted), \
                 mock.patch.object(recovery, 'restore_cluster') as restore:
                with self.assertRaises(capacity.CapacityError):
                    recovery.recover(state, scratch, '/fixture', 'repo', {})
            restore.assert_not_called()
            self.assertEqual([], list(scratch.iterdir()))
