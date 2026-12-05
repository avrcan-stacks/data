import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import sys
from unittest import mock

spec = importlib.util.spec_from_file_location('retention_plan', Path(__file__).resolve().parents[1] / 'retention_plan.py')
retention = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retention)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import guarded_prune


class RetentionUnitTests(unittest.TestCase):
    def test_invalid_calendar_date_rejected(self):
        self.assertFalse(retention.valid_daily('data-daily-20251340T120000Z'))
        self.assertTrue(retention.valid_daily('data-daily-20250101T120000Z'))

    def test_remote_and_relative_rejected(self):
        for path in ('ssh://storagebox/./backups/postgres/repository', 'relative'):
            with self.assertRaises(ValueError):
                retention.plan(path, 'x')

    def test_wrong_id_rejected(self):
        with mock.patch.object(retention, 'run', return_value=(json.dumps({'repository': {'id': 'actual'}}), '')):
            with self.assertRaises(ValueError):
                retention.plan('/tmp/example', 'wrong')

    def test_unsafe_name_rejected(self):
        values = [(json.dumps({'repository': {'id': 'id'}}), ''),
                  (json.dumps({'archives': [{'name': 'data-daily-unsafe'}]}), '')]
        with mock.patch.object(retention, 'run', side_effect=values):
            with self.assertRaises(ValueError):
                retention.plan('/tmp/example', 'id')

    def test_borg_warning_rejected(self):
        with mock.patch.object(retention.subprocess, 'run') as command:
            command.return_value.returncode = 1
            with self.assertRaises(ValueError):
                retention.run(['borg'])


class RetentionIntegrationTests(unittest.TestCase):
    def test_mixed_disposable_repository_is_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / 'repo'
            data = root / 'data'
            data.write_text('synthetic')
            env = dict(os.environ, BORG_CACHE_DIR=str(root / 'cache'), BORG_CONFIG_DIR=str(root / 'config'),
                       BORG_SECURITY_DIR=str(root / 'security'), BORG_UNKNOWN_UNENCRYPTED_REPO_ACCESS_IS_OK='yes')
            def borg(*args):
                return subprocess.run(['borg', *args], env=env, cwd=tmp, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True).stdout
            borg('init', '--encryption=none', str(repo))
            for i in range(13):
                borg('create', f'{repo}::historic-{i:02d}', 'data')
            for i in range(1, 10):
                borg('create', '--timestamp', f'2025-01-{i:02d}T12:00:00', f'{repo}::data-daily-202501{i:02d}T120000Z', 'data')
            info = json.loads(borg('info', '--json', str(repo)))
            before = json.loads(borg('list', '--json', str(repo)))['archives']
            with mock.patch.dict(os.environ, env, clear=True):
                result = retention.plan(str(repo), info['repository']['id'])
            after = json.loads(borg('list', '--json', str(repo)))['archives']
            self.assertEqual([(a['name'], a['id']) for a in before], [(a['name'], a['id']) for a in after])
            self.assertEqual(result['protected_other_archive_count'], 13)
            self.assertEqual(result['daily_archive_count'], 9)
            self.assertFalse(result['applied'])
            self.assertIn('Would prune', result['borg_plan'])
            historical = {a['name']: a['id'] for a in before if a['name'].startswith('historic-')}
            receipts = {a['name']: a['id'] for a in before if a['name'].startswith('data-daily-')}
            from borg.archive import Archive
            original_delete = Archive.delete
            def interrupted(archive, stats):
                original_delete(archive, stats)
                raise InterruptedError('injected interruption before commit')
            with mock.patch.dict(os.environ, env, clear=True):
                with self.assertRaisesRegex(guarded_prune.PruneError, 'protected archive'):
                    guarded_prune.transaction(str(repo), info['repository']['id'], {**historical, 'missing': 'd' * 64}, receipts, True)
                with self.assertRaisesRegex(guarded_prune.PruneError, 'repository identity'):
                    guarded_prune.transaction(str(repo), '0' * 64, historical, receipts, True)
                with mock.patch.object(Archive, 'delete', interrupted):
                    with self.assertRaises(InterruptedError):
                        guarded_prune.transaction(str(repo), info['repository']['id'], historical, receipts, True)
            rolled_back = json.loads(borg('list', '--json', str(repo)))['archives']
            self.assertEqual(before, rolled_back)
            with mock.patch.dict(os.environ, env, clear=True):
                result = guarded_prune.transaction(str(repo), info['repository']['id'], historical, receipts, True)
            self.assertGreater(result['removed'], 0)
            final = json.loads(borg('list', '--json', str(repo)))['archives']
            historical_before = {a['name']: a['id'] for a in before if a['name'].startswith('historic-')}
            historical_after = {a['name']: a['id'] for a in final if a['name'].startswith('historic-')}
            self.assertEqual(historical_before, historical_after)
            self.assertTrue(all(a['name'].startswith(('historic-', 'data-daily-')) for a in final))

if __name__ == '__main__':
    unittest.main()
