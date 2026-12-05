import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capture
import offsite
from test_capture import discovery, docker, snapshot

class OffsiteTests(unittest.TestCase):
    def test_real_borg_synthetic_create_readback_and_wrong_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = dict(os.environ, BORG_CACHE_DIR=str(root / 'cache'), BORG_CONFIG_DIR=str(root / 'config'),
                       BORG_SECURITY_DIR=str(root / 'security'), BORG_UNKNOWN_UNENCRYPTED_REPO_ACCESS_IS_OK='yes')
            repo = str(root / 'repository')
            subprocess.run(['borg', 'init', '--encryption=none', repo], env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            info = json.loads(subprocess.run(['borg', 'info', '--json', repo], env=env, check=True, stdout=subprocess.PIPE).stdout)
            with mock.patch.object(capture, 'sql', side_effect=discovery), mock.patch.object(capture, 'docker', side_effect=docker), mock.patch.object(capture, 'snapshot', snapshot):
                stage = capture.capture(root / 'stage', 0)
            with self.assertRaises(offsite.OffsiteError):
                offsite.archive(stage, root, repo, 'incorrect', env)
            result = offsite.archive(stage, root, repo, info['repository']['id'], env, datetime.datetime(2025, 1, 2, tzinfo=datetime.timezone.utc))
            self.assertEqual(result['archive'], 'data-daily-20250102T000000Z')
            self.assertEqual(result['event'], 'offsite_readback_verified')
            self.assertGreater(result['uncompressed_archive_bytes'], 0)

    def test_warning_is_failure(self):
        with mock.patch.object(offsite.subprocess, 'run') as command:
            command.return_value.returncode = 1
            with self.assertRaises(offsite.OffsiteError):
                offsite.borg(['info'], {})

if __name__ == '__main__':
    unittest.main()


class RemoteCapacityTests(unittest.TestCase):
    def test_capacity_parser_fails_closed(self):
        with mock.patch.object(offsite.subprocess, 'run') as command:
            command.return_value.returncode = 0
            command.return_value.stdout = b'Filesystem 1M-blocks Used Avail Capacity Mounted on\nfixture 100 1 99 1% /home\n'
            self.assertEqual(offsite.remote_space(), 99 * 1024**2)
            command.return_value.stdout = b'bad output\n'
            with self.assertRaises(offsite.OffsiteError):
                offsite.remote_space()

    def test_production_repository_requires_approved_mode_and_version(self):
        with mock.patch.object(offsite, 'borg', return_value=b'borg 1.2.1') as borg:
            with self.assertRaisesRegex(offsite.OffsiteError, 'version'):
                offsite.repository_id(offsite.REPOSITORY, {})
            borg.assert_called_once_with(['--version'], {})
        with mock.patch.object(offsite, 'borg', side_effect=[
                b'borg 1.2.0', b'{"encryption":{"mode":"none"},"repository":{"id":"fixture"}}']):
            with self.assertRaisesRegex(offsite.OffsiteError, 'encryption'):
                offsite.repository_id(offsite.REPOSITORY, {})


class LockedIdentityTests(unittest.TestCase):
    def test_locked_create_and_extract_reject_changed_identities(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / 'stage'
            stage.mkdir()
            (stage / 'synthetic').write_text('fixture')
            extracted = root / 'extracted'
            extracted.mkdir()
            env = dict(os.environ, BORG_CACHE_DIR=str(root / 'cache'), BORG_CONFIG_DIR=str(root / 'config'),
                       BORG_SECURITY_DIR=str(root / 'security'), BORG_UNKNOWN_UNENCRYPTED_REPO_ACCESS_IS_OK='yes')
            repo = str(root / 'repository')
            def borg(*args):
                return subprocess.run(['borg', *args], env=env, check=True, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, cwd=stage).stdout
            borg('init', '--encryption=none', repo)
            expected = offsite.repository_id(repo, env)
            archive = 'data-daily-20250101T000000Z'
            target = f'{repo}::{archive}'
            with self.assertRaisesRegex(offsite.OffsiteError, 'repository identity mismatch'):
                offsite.bound('create', target, '0' * 64, env, stage, 0)
            self.assertEqual([], json.loads(borg('list', '--json', repo))['archives'])
            original = offsite.bound('create', target, expected, env, stage, 0)
            borg('rename', target, 'preserved-fixture')
            (stage / 'synthetic').write_text('replacement content')
            replacement = offsite.bound('create', target, expected, env, stage, 0)
            self.assertNotEqual(original['id'], replacement['id'])
            with self.assertRaisesRegex(offsite.OffsiteError, 'verified archive ID changed'):
                offsite.bound('extract', target, expected, env, extracted, 0, original['id'])
            self.assertEqual([], list(extracted.iterdir()))
            with self.assertRaisesRegex(offsite.OffsiteError, 'repository identity mismatch'):
                offsite.bound('extract', target, '0' * 64, env, extracted, 0, replacement['id'])
            self.assertEqual([], list(extracted.iterdir()))
