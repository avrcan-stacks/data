#!/usr/bin/env python3
"""Bind a Borg 1.2 create or extract to IDs under the repository lock."""
import argparse
import json
from pathlib import Path
import re
import stat
from pathlib import PurePosixPath
import sys

import capacity
from retention_plan import valid_daily


def identity(repository, key, expected_id, encryption):
    if repository.id.hex() != expected_id:
        raise RuntimeError('repository identity mismatch')
    if encryption and key.ARG_NAME != encryption:
        raise RuntimeError('unexpected repository encryption mode')


def operate(action, location, repository_id, archive_id, encryption, reserve):
    import borg
    from borg.archive import Archive
    from borg.archiver import Archiver, with_repository
    from borg.helpers import Manifest
    from borg.logger import setup_logging

    if not borg.__version__.startswith('1.2.') or (encryption and borg.__version__ != '1.2.0'):
        raise RuntimeError('unsupported Borg client version')
    if not re.fullmatch(r'[a-f0-9]{64}', repository_id):
        raise RuntimeError('invalid expected repository ID')

    class Bound(Archiver):
        @with_repository(exclusive=True, compatibility=(Manifest.Operation.WRITE,))
        def create_bound(self, args, repository, manifest, key):
            identity(repository, key, repository_id, encryption)
            code = Archiver.do_create.__wrapped__(self, args, repository, manifest, key)
            if code:
                raise RuntimeError(f'Borg create failed or warned (exit {code})')
            return {'id': manifest.archives[args.location.archive].id.hex()}

        @with_repository(compatibility=(Manifest.Operation.READ,))
        def extract_bound(self, args, repository, manifest, key):
            identity(repository, key, repository_id, encryption)
            current = manifest.archives[args.location.archive].id.hex()
            if current != archive_id:
                raise RuntimeError('verified archive ID changed')
            archive = Archive(repository, key, manifest, args.location.archive)
            size = archive.metadata.get('size')
            if not isinstance(size, int) or size < 0:
                raise RuntimeError('archive has no valid uncompressed size')
            capacity.require(reserve, (Path.cwd(), size))
            for item in archive.iter_items():
                path = PurePosixPath(item.path)
                if (path.is_absolute() or '..' in path.parts
                        or not (stat.S_ISDIR(item.mode) or stat.S_ISREG(item.mode))
                        or item.get('source')):
                    raise RuntimeError('unsafe archive member')
                capacity.require(reserve, (Path.cwd(), 0))
            code = Archiver.do_extract.__wrapped__(self, args, repository, key=key, manifest=manifest)
            if code:
                raise RuntimeError(f'Borg extract failed or warned (exit {code})')
            return {'id': current, 'original_size': size}

    setup_logging()
    archiver = Bound(lock_wait=10)
    archiver.log_json = False
    if action == 'create':
        args = archiver.parse_args(['create', '--compression', 'zstd,3', location, '.'])
    else:
        if not archive_id or not re.fullmatch(r'[a-f0-9]{64}', archive_id):
            raise RuntimeError('invalid expected archive ID')
        args = archiver.parse_args(['extract', '--noacls', '--noxattrs', '--noflags', location])
    if not valid_daily(args.location.archive or ''):
        raise RuntimeError('archive outside managed namespace')
    return archiver.create_bound(args) if action == 'create' else archiver.extract_bound(args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('create', 'extract'))
    parser.add_argument('location')
    parser.add_argument('repository_id')
    parser.add_argument('--archive-id')
    parser.add_argument('--encryption', default='')
    parser.add_argument('--reserve', type=int, default=0)
    args = parser.parse_args()
    try:
        result = operate(args.action, args.location, args.repository_id, args.archive_id,
                         args.encryption, args.reserve)
    except Exception as exc:
        # Keep Borg path/key diagnostics local to the subprocess.
        print(str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__, file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
