#!/usr/bin/env python3
"""Borg 1.2 guarded retention in one exclusive repository transaction."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import time

import backup
import offsite
from retention_plan import valid_daily

RULES = (('daily', 7), ('weekly', 4), ('monthly', 12), ('yearly', 3))
ID = re.compile(r'[a-f0-9]{64}')


class PruneError(RuntimeError):
    pass


def candidates(records, historical, receipts):
    current = {record.name: record.id.hex() for record in records}
    if len(set(current.values())) != len(current):
        raise PruneError('duplicate repository archive identifiers')
    if not historical or any(valid_daily(name) or not ID.fullmatch(ident)
                             for name, ident in historical.items()):
        raise PruneError('invalid protected archive inventory')
    if any(current.get(name) != ident for name, ident in historical.items()):
        raise PruneError('protected archive missing or changed')
    if any(not valid_daily(name) or not ID.fullmatch(ident) for name, ident in receipts.items()):
        raise PruneError('invalid archive receipts')
    daily = []
    for record in records:
        if record.name.startswith('data-daily-'):
            if not valid_daily(record.name) or receipts.get(record.name) != record.id.hex():
                raise PruneError('malformed, incomplete or unverified daily archive')
            if record.id.hex() in historical.values():
                raise PruneError('daily archive matches a protected ID')
            daily.append(record)
    if not daily:
        raise PruneError('no verified daily archives')
    return daily


def transaction(repository, expected_id, historical, receipts, apply=False):
    """Use Borg's lock, policy and delete API against the same manifest."""
    import borg
    from borg.archive import Archive, Statistics
    from borg.archiver import Archiver, with_repository
    from borg.cache import Cache
    from borg.helpers import Manifest, prune_split
    from borg.logger import setup_logging

    production = repository == offsite.REPOSITORY
    if not borg.__version__.startswith('1.2.') or (production and borg.__version__ != '1.2.0'):
        raise PruneError('unsupported Borg retention API version')
    if production:
        if expected_id != offsite.REPOSITORY_ID or len(historical) != 13:
            raise PruneError('production requires the correct repository and 13 reviewed archive IDs')
        if apply and os.environ.get('DATA_BACKUP_REMOTE_RETENTION') != 'enabled':
            raise PruneError('production remote retention is disabled')
    elif ('::' in repository or not Path(repository).is_absolute()
          or not Path(repository).resolve().is_relative_to('/tmp')
          or expected_id == offsite.REPOSITORY_ID):
        raise PruneError('unsupported retention repository')
    if not ID.fullmatch(expected_id):
        raise PruneError('invalid expected repository ID')

    class GuardedPrune(Archiver):
        @with_repository(exclusive=True, compatibility=(Manifest.Operation.DELETE,))
        def guarded(self, args, repository, manifest, key):
            if production and key.ARG_NAME != 'repokey-blake2':
                raise PruneError('unexpected production repository encryption mode')
            if repository.id.hex() != expected_id:
                raise PruneError('repository identity mismatch')
            records = list(manifest.archives.values())
            daily = candidates(records, historical, receipts)
            keep = {}
            for rule, count in RULES:
                prune_split(daily, rule, count, keep)
            remove = [item for item in daily if item.id not in keep]
            if not keep:
                raise PruneError('retention would remove all verified archives')
            if apply and remove:
                with Cache(repository, key, manifest, lock_wait=self.lock_wait) as cache:
                    stats = Statistics()
                    for item in remove:
                        if manifest.archives[item.name].id != item.id or not valid_daily(item.name):
                            raise PruneError('candidate changed while locked')
                        Archive(repository, key, manifest, item.name, cache).delete(stats)
                        if self.exit_code:
                            raise PruneError('Borg reported a warning during deletion')
                    expected = {item.name: item.id for item in records if item not in remove}
                    if {item.name: item.id for item in manifest.archives.values()} != expected:
                        raise PruneError('unexpected changes to archive inventory')
                    manifest.write()
                    repository.commit(compact=False)
                    cache.commit()
            return {'removed': len(remove) if apply else 0,
                    'candidates': [item.name for item in remove], 'kept': len(keep),
                    'historical_count': len(historical), 'applied': apply}

    setup_logging()
    archiver = GuardedPrune(lock_wait=10)
    args = archiver.parse_args(['prune', repository])
    os.environ['TZ'] = 'UTC'
    time.tzset()
    return archiver.guarded(args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--historical', type=Path, required=True)
    parser.add_argument('--state-dir', type=Path, required=True)
    parser.add_argument('--lock-file', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if args.apply and os.environ.get('DATA_BACKUP_REMOTE_RETENTION') != 'enabled':
        parser.error('production remote retention is disabled')
    def execute():
        backup.private_directory(args.historical.parent)
        if args.historical.is_symlink() or args.historical.stat().st_mode & 0o077:
            raise PruneError('historical inventory must be a private regular file')
        historical = json.loads(args.historical.read_text())
        receipts = {}
        for file in (args.state_dir / 'verified-archives').glob('*.json'):
            record = json.loads(file.read_text())
            if file.stem != record['archive'] or record['repository_id'] != offsite.REPOSITORY_ID:
                raise PruneError('receipt does not match expected repository or archive')
            receipts[file.stem] = record['archive_id']
        env = offsite.production_env()
        for key in list(os.environ):
            if key.startswith('BORG_'):
                del os.environ[key]
        os.environ.update({key: value for key, value in env.items() if key.startswith('BORG_')})
        return transaction(offsite.REPOSITORY, offsite.REPOSITORY_ID, historical, receipts, args.apply)
    return backup.run_job('retention', args.lock_file, args.state_dir, execute)


if __name__ == '__main__':
    raise SystemExit(main())
