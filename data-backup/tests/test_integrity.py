import sys
from pathlib import Path
import unittest
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import integrity
import offsite

class IntegrityTests(unittest.TestCase):
    def test_identity_required_before_check(self):
        with mock.patch.object(offsite, 'repository_id', return_value='wrong'), mock.patch.object(offsite, 'borg') as borg:
            with self.assertRaises(offsite.OffsiteError):
                integrity.verify('/synthetic', 'expected', {})
            borg.assert_not_called()

    def test_check_runs_after_identity(self):
        with mock.patch.object(offsite, 'repository_id', return_value='expected'), mock.patch.object(offsite, 'borg') as borg:
            integrity.verify('/synthetic', 'expected', {})
            borg.assert_called_once_with(['check', '--verify-data', '/synthetic'], {})

if __name__ == '__main__':
    unittest.main()
