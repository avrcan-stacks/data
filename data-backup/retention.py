#!/usr/bin/env python3
"""Validate and retain completed local backup sets."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import uuid

import capture
import retention_plan


class RetentionError(RuntimeError):
    pass


STAGE = re.compile(r'capture-[a-z0-9_]{1,32}')
TRASH = '.retention-trash'
PENDING = re.compile(r'([a-f0-9]{32})\.json')
DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW


@contextmanager
def opened(name, flags, parent=None):
    fd = os.open(name, flags, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def managed_root(path):
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise RetentionError('retention root must be a canonical absolute path')
    fd = os.open(path.anchor, DIRECTORY)
    try:
        for component in path.parts[1:]:
            parent = os.fstat(fd)
            if (parent.st_uid not in (0, os.geteuid()) or
                    (parent.st_mode & 0o022 and not parent.st_mode & stat.S_ISVTX)):
                raise RetentionError('retention root has an unsafe ancestor')
            child = os.open(component, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def mount_id(fd):
    for line in Path(f'/proc/self/fdinfo/{fd}').read_text().splitlines():
        if line.startswith('mnt_id:'):
            return int(line.split()[1])
    raise RetentionError('cannot identify filesystem mount')


def require_private(fd):
    info = os.fstat(fd)
    if info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise RetentionError('retention path must be private and owner controlled')
    return info


def entries(fd, root_mount, *, delete=False):
    """Descend by directory descriptor, checking regular files and mount IDs."""
    for name in os.listdir(fd):
        with opened(name, os.O_PATH | os.O_NOFOLLOW, fd) as node:
            info = os.fstat(node)
            if info.st_uid != os.geteuid() or mount_id(node) != root_mount:
                raise RetentionError('foreign or mounted entry in retention tree')
            if stat.S_ISDIR(info.st_mode):
                with opened(name, DIRECTORY, fd) as subdir:
                    if os.fstat(subdir).st_ino != info.st_ino or mount_id(subdir) != root_mount:
                        raise RetentionError('directory changed during retention')
                    entries(subdir, root_mount, delete=delete)
                if delete:
                    os.rmdir(name, dir_fd=fd)
            elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise RetentionError('unsafe retention tree entry')
            elif delete:
                os.unlink(name, dir_fd=fd)


def read_marker(name, directory, root_mount):
    with opened(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, directory) as fd:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_nlink != 1 or info.st_mode & 0o077 or mount_id(fd) != root_mount):
            raise RetentionError('unsafe retention marker')
        with os.fdopen(os.dup(fd), encoding='utf-8') as file:
            return json.load(file)


def resume(trash, root_mount):
    for marker in os.listdir(trash):
        match = PENDING.fullmatch(marker)
        if not match:
            continue
        name = match[1]
        record = read_marker(marker, trash, root_mount)
        if not STAGE.fullmatch(record['stage']) or not retention_plan.valid_daily(record['archive']):
            raise RetentionError('invalid pending deletion receipt')
        try:
            with opened(name, DIRECTORY, trash) as pending:
                info = require_private(pending)
                if [info.st_dev, info.st_ino] != record['identity'] or mount_id(pending) != root_mount:
                    raise RetentionError('pending deletion directory changed')
                entries(pending, root_mount)
                entries(pending, root_mount, delete=True)
            os.rmdir(name, dir_fd=trash)
        except FileNotFoundError:
            # The journal can survive a crash before rename or after rmdir.
            if name in os.listdir(trash):
                raise
        os.unlink(marker, dir_fd=trash)
        os.fsync(trash)


def local(root, current_stage, expected_repository=None):
    """Keep three verified successes. Caller holds the common lock."""
    root = Path(root)
    with managed_root(root) as root_fd:
        require_private(root_fd)
        root_mount = mount_id(root_fd)
        completed = []
        for name in os.listdir(root_fd):
            if not STAGE.fullmatch(name):
                continue
            with opened(name, DIRECTORY, root_fd) as stage_fd:
                info = require_private(stage_fd)
                if mount_id(stage_fd) != root_mount:
                    raise RetentionError('mounted staging directory')
                try:
                    success = read_marker('OFFSITE_COMPLETE', stage_fd, root_mount)
                except FileNotFoundError:
                    continue
                try:
                    read_marker('CAPTURE_COMPLETE', stage_fd, root_mount)
                    entries(stage_fd, root_mount)
                    archive = success['archive']
                    if not retention_plan.valid_daily(archive) or success['local_stage'] != str(root / name):
                        raise ValueError('invalid success metadata')
                    # The anchored path keeps verification on the opened inode.
                    stage = Path(f'/proc/self/fd/{stage_fd}')
                    if expected_repository is not None and (
                            success['repository_id'] != expected_repository
                            or not re.fullmatch(r'[a-f0-9]{64}', success['archive_id'])
                            or success['manifest_sha256'] != capture.sha256(stage / 'SHA256SUMS.json')):
                        raise ValueError('success receipt verification failed')
                    capture.verify(stage)
                except (OSError, ValueError, KeyError, TypeError, capture.CaptureError) as exc:
                    raise RetentionError('invalid successful capture; no deletion') from exc
                completed.append((archive, name, [info.st_dev, info.st_ino]))
        if len({archive for archive, _, _ in completed}) != len(completed):
            raise RetentionError('duplicate archive identifiers')
        ordered = sorted(completed, reverse=True)
        if not ordered or root / ordered[0][1] != Path(current_stage):
            raise RetentionError('latest successful capture not confirmed')
        try:
            os.mkdir(TRASH, mode=0o700, dir_fd=root_fd)
        except FileExistsError:
            pass
        with opened(TRASH, DIRECTORY, root_fd) as trash:
            require_private(trash)
            if mount_id(trash) != root_mount:
                raise RetentionError('mounted retention quarantine')
            resume(trash, root_mount)
            for archive, name, identity in ordered[3:]:
                unique = uuid.uuid4().hex
                journal = f'{unique}.json'
                capture.write_json(Path(f'/proc/self/fd/{trash}') / journal,
                                   {'stage': name, 'archive': archive, 'identity': identity})
                os.fsync(trash)
                item = os.stat(name, dir_fd=root_fd, follow_symlinks=False)
                if [item.st_dev, item.st_ino] != identity or not stat.S_ISDIR(item.st_mode):
                    raise RetentionError('staging directory changed before quarantine')
                os.rename(name, unique, src_dir_fd=root_fd, dst_dir_fd=trash)
                os.fsync(root_fd)
                os.fsync(trash)
                resume(trash, root_mount)
        return [name for _, name, _ in ordered[3:]]
