#!/usr/bin/env python3
"""Run a Borg data integrity check under the shared backup lock."""
import argparse
from pathlib import Path
import offsite
import backup

def verify(repository, expected_id, env):
    if offsite.repository_id(repository, env) != expected_id:
        raise offsite.OffsiteError('repository identity mismatch')
    offsite.borg(['check', '--verify-data', repository], env)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lock-file', type=Path, required=True)
    p.add_argument('--state-dir', type=Path, default=Path('/var/lib/data-backup'))
    args = p.parse_args()
    def execute():
        verify(offsite.REPOSITORY, offsite.REPOSITORY_ID, offsite.production_env())
        return {'event': 'integrity_verified', 'repository_id': offsite.REPOSITORY_ID}
    return backup.run_job('integrity', args.lock_file, args.state_dir, execute)


if __name__ == '__main__':
    raise SystemExit(main())
