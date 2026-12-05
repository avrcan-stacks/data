#!/usr/bin/env python3
"""Validate and retain completed local backup sets."""
import json
import os
import re
from pathlib import Path
import shutil
import capture
import retention_plan

class RetentionError(RuntimeError):
    pass

def local(root, current_stage, expected_repository=None):
    """Keep three verified successes. Caller MUST hold the common lock.

    Failed and unrelated entries are preserved. Any inconsistent success
    marker stops all deletion.
    """
    root = Path(root)
    current_stage = Path(current_stage)
    if root.is_symlink() or not root.is_dir() or root.stat().st_uid != os.geteuid() or root.stat().st_mode & 0o077:
        raise RetentionError('retention root must be a private directory')
    entries = []
    for stage in root.iterdir():
        if not stage.name.startswith('capture-'):
            continue
        if stage.is_symlink() or not stage.is_dir() or stage.stat().st_dev != root.stat().st_dev:
            raise RetentionError('unsafe staging entry')
        marker = stage / 'OFFSITE_COMPLETE'
        if marker.is_symlink():
            raise RetentionError('unsafe success marker')
        if not marker.exists():
            continue
        if (stage.stat().st_uid != os.geteuid() or stage.stat().st_mode & 0o077
                or not (stage / 'CAPTURE_COMPLETE').is_file()):
            raise RetentionError('invalid success marker')
        try:
            success = json.loads(marker.read_text())
            name = success['archive']
            if not retention_plan.valid_daily(name) or success['local_stage'] != str(stage):
                raise ValueError('invalid success metadata')
            if expected_repository is not None and (
                    success['repository_id'] != expected_repository
                    or not re.fullmatch(r'[a-f0-9]{64}', success['archive_id'])
                    or success['manifest_sha256'] != capture.sha256(stage / 'SHA256SUMS.json')):
                raise ValueError('success receipt verification failed')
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
