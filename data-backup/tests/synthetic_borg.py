#!/usr/bin/env python3
"""Exercise locked backup and retention against a disposable encrypted Borg repository."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import guarded_prune
import offsite


def exercise(root, version):
    # Give Borg private state, an isolated repo, and a synthetic-only passphrase.
    for key in list(os.environ):
        if key.startswith('BORG_'):
            del os.environ[key]
    os.environ.update(BORG_PASSPHRASE='disposable-fixture-only', BORG_CACHE_DIR=str(root / 'cache'),
                      BORG_CONFIG_DIR=str(root / 'config'), BORG_SECURITY_DIR=str(root / 'security'))
    stage, extract = root / 'stage', root / 'extract'
    stage.mkdir()
    extract.mkdir()
    payload = stage / 'payload'
    payload.write_text('original archive content\n')
    repo = str(root / 'repository')

    def borg(*args):
        return subprocess.check_output(['borg', *args], cwd=stage, text=True)

    def listing():
        return {entry['name']: entry['id'] for entry in json.loads(borg('list', '--json', repo))['archives']}

    def bound(action, name, expected_repo, archive_id=None, rejection=None, encryption=None):
        args = [sys.executable, str(Path(offsite.__file__).with_name('borg_bound.py')),
                action, f'{repo}::{name}', expected_repo]
        if encryption is None and version == '1.2.0':
            encryption = 'repokey-blake2'
        if encryption:
            args += ['--encryption', encryption]
        if archive_id:
            args += ['--archive-id', archive_id]
        result = subprocess.run(args, cwd=stage if action == 'create' else extract,
                                capture_output=True, text=True)
        if rejection:
            assert result.returncode == 1 and rejection in result.stderr.splitlines(), result.stderr
            return None
        result.check_returncode()
        return json.loads(result.stdout)['id']

    assert borg('--version').strip() == f'borg {version}'
    borg('init', '--encryption=repokey-blake2', repo)
    info = json.loads(borg('info', '--json', repo))
    assert info['encryption']['mode'] == 'repokey-blake2'
    repo_id = info['repository']['id']
    assert offsite.repository_id(repo, os.environ) == repo_id
    primary = 'data-daily-20250101T000000Z'
    bad_id = '0' * 64
    bound('create', primary, bad_id, rejection='repository identity mismatch')
    if version == '1.2.0':
        bound('create', primary, repo_id, rejection='unexpected repository encryption mode', encryption='repokey')
    else:
        bound('create', primary, repo_id, rejection='unsupported Borg client version', encryption='repokey-blake2')
    assert not listing()
    original = bound('create', primary, repo_id)
    assert listing()[primary] == original
    assert json.loads(borg('info', '--json', f'{repo}::{primary}'))['archives'][0]['id'] == original
    bound('extract', primary, bad_id, original, rejection='repository identity mismatch')
    assert not list(extract.iterdir())
    assert bound('extract', primary, repo_id, original) == original
    extracted = extract / 'payload'
    assert extracted.read_bytes() == payload.read_bytes()
    extracted.unlink()

    borg('rename', f'{repo}::{primary}', 'historical-00')
    payload.write_text('replacement content\n')
    replacement = bound('create', primary, repo_id)
    assert listing()[primary] == replacement and replacement != original
    bound('extract', primary, repo_id, original, rejection='verified archive ID changed')
    assert not list(extract.iterdir())

    for index in range(1, 13):
        borg('create', f'{repo}::historical-{index:02d}', 'payload')
    borg('create', f'{repo}::manual-data-daily-note', 'payload')
    receipts = {primary: replacement}
    for index in range(1, 7):
        name = f'data-daily-20250101T0000{index:02d}Z'
        receipts[name] = bound('create', name, repo_id)
    before = listing()
    historical = {name: ident for name, ident in before.items() if name.startswith('historical-')}
    assert len(historical) == 13
    invalid = {**historical, 'historical-00': bad_id}
    for expected, history, reason in ((repo_id, invalid, 'protected archive missing or changed'),
                                      (bad_id, historical, 'repository identity mismatch')):
        try:
            guarded_prune.transaction(repo, expected, history, receipts, apply=True)
        except guarded_prune.PruneError as exc:
            assert reason == str(exc), str(exc)
        else:
            raise AssertionError(f'guarded retention accepted invalid identity ({reason})')
        assert listing() == before
    plan = guarded_prune.transaction(repo, repo_id, historical, receipts)
    assert 0 < len(plan['candidates']) < len(receipts)
    assert set(plan['candidates']) <= receipts.keys()
    assert listing() == before
    applied = guarded_prune.transaction(repo, repo_id, historical, receipts, apply=True)
    assert applied['removed'] == len(plan['candidates'])
    assert listing() == {name: ident for name, ident in before.items() if name not in plan['candidates']}
    print(f'PASS Borg {version}: repokey-blake2, locked identity, replacement rejection, extraction, '
          f'13 historical archives preserved, {applied["removed"]} managed archives removed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-version', required=True, choices=('1.2.0', '1.2.8'))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='data-backup-borg-test-', dir='/tmp') as tmp:
        exercise(Path(tmp), args.expected_version)
