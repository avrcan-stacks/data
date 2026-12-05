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
        stage.mkdir()
        (stage / 'data').write_text('synthetic')
        capture.write_json(stage / 'SHA256SUMS.json', capture.manifest(stage))
        capture.write_json(stage / 'CAPTURE_COMPLETE', {})
        capture.write_json(stage / 'OFFSITE_COMPLETE', {'archive': f'data-daily-202501{day:02d}T000000Z', 'local_stage': str(stage)})
        return stage

    def test_removes_only_old_successes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stages = [self.make_success(root, n) for n in range(1, 6)]
            (root / 'historical').mkdir()
            (root / 'capture-failed').mkdir()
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
