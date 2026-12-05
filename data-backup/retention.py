#!/usr/bin/env python3
"""Experimental retention components: not connected to production scheduling."""
import json
from pathlib import Path
import shutil
import capture
import retention_plan

PRODUCTION_ID = '0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b'

class RetentionError(Exception):
    pass

def local(root, current_stage):
    """Keep three verified successes. Caller MUST hold the common lock.

    This is not wired into the production backup. Failed and unrelated entries
    are preserved. Any inconsistent success marker stops all deletion.
    """
    root = Path(root)
    current_stage = Path(current_stage)
    if root.is_symlink() or not root.is_dir() or root.stat().st_mode & 0o077:
        raise RetentionError('retention root must be a private directory')
    entries = []
    for stage in root.iterdir():
        if not stage.name.startswith('capture-'):
            continue
        if stage.is_symlink() or not stage.is_dir():
            raise RetentionError('unsafe staging entry')
        marker = stage / 'OFFSITE_COMPLETE'
        if marker.is_symlink():
            raise RetentionError('unsafe success marker')
        if not marker.exists():
            continue
        if not (stage / 'CAPTURE_COMPLETE').is_file():
            raise RetentionError('invalid success marker')
        try:
            success = json.loads(marker.read_text())
            name = success['archive']
            if not retention_plan.valid_daily(name) or success['local_stage'] != str(stage):
                raise ValueError('invalid success metadata')
            capture.verify(stage)
        except (OSError, ValueError, KeyError, TypeError, capture.CaptureError) as exc:
            raise RetentionError('invalid successful capture; no deletion') from exc
        entries.append((name, stage))
    names = [name for name, _ in entries]
    if len(set(names)) != len(names):
        raise RetentionError('duplicate archive identifiers')
    ordered = sorted(entries, reverse=True)
    if not ordered or ordered[0][1] != current_stage:
        raise RetentionError('latest successful capture not confirmed')
    deleted = []
    for _, path in ordered[3:]:
        shutil.rmtree(path)
        deleted.append(path.name)
    return deleted

def prune_disposable(repo, expected_id):
    """Delete only daily archives from a disposable local Borg test repository.

    No production repository support is provided. Caller MUST hold the common
    lock; this helper is never connected to production scheduling.
    """
    path = Path(repo)
    if not path.is_absolute() or path.is_symlink() or not path.resolve().is_relative_to(Path('/tmp')):
        raise RetentionError('disposable repository must be a local /tmp directory')
    if expected_id == PRODUCTION_ID:
        raise RetentionError('production repository is forbidden')
    retention_plan.plan(str(path), expected_id)
    before = json.loads(retention_plan.run(['borg', 'list', '--json', str(path)])[0])['archives']
    protected = {a['name']: a['id'] for a in before if not a['name'].startswith('data-daily-')}
    retention_plan.run(['borg', 'prune', '--glob-archives', 'data-daily-*', '--keep-daily', '7',
                        '--keep-weekly', '4', '--keep-monthly', '12', '--keep-yearly', '3', str(path)])
    after = json.loads(retention_plan.run(['borg', 'list', '--json', str(path)])[0])['archives']
    protected_after = {a['name']: a['id'] for a in after if not a['name'].startswith('data-daily-')}
    if protected != protected_after:
        raise RetentionError('protected archives changed')
    return len(before) - len(after)
