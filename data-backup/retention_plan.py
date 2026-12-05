#!/usr/bin/env python3
"""Plan Borg retention on a disposable local repository; never prune."""
import argparse
import datetime
import json
from pathlib import Path
import re
import subprocess
import sys

DAILY = re.compile(r'data-daily-[0-9]{8}T[0-9]{6}Z\Z')

def valid_daily(name):
    if not DAILY.fullmatch(name):
        return False
    try:
        datetime.datetime.strptime(name, 'data-daily-%Y%m%dT%H%M%SZ')
        return True
    except ValueError:
        return False

def run(args):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    if p.returncode != 0:
        raise ValueError(f'Borg returned {p.returncode}; warning or error is a failure')
    return p.stdout, p.stderr

def plan(repository, expected_id):
    # This implementation is intentionally restricted to local disposable repos.
    if not Path(repository).is_absolute() or '::' in repository or repository.startswith('//'):
        raise ValueError('only an absolute disposable local repository is supported')
    info = json.loads(run(['borg', 'info', '--json', repository])[0])
    if info['repository']['id'] != expected_id:
        raise ValueError('repository identity mismatch')
    archives = json.loads(run(['borg', 'list', '--json', repository])[0])['archives']
    names = [a['name'] for a in archives]
    if len(set(names)) != len(names):
        raise ValueError('duplicate archive names')
    if any(n.startswith('data-daily-') and not valid_daily(n) for n in names):
        raise ValueError('unsafe daily namespace candidate')
    stdout, stderr = run(['borg', 'prune', '--dry-run', '--list', '--glob-archives', 'data-daily-*',
                          '--keep-daily', '7', '--keep-weekly', '4', '--keep-monthly', '12',
                          '--keep-yearly', '3', repository])
    return {'repository_id': expected_id, 'daily_archive_count': sum(valid_daily(n) for n in names),
            'protected_other_archive_count': sum(not n.startswith('data-daily-') for n in names),
            'borg_plan': stdout + stderr, 'applied': False}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('repository')
    p.add_argument('--repository-id', required=True)
    args = p.parse_args()
    try:
        print(json.dumps(plan(args.repository, args.repository_id), sort_keys=True))
    except (ValueError, KeyError, OSError, json.JSONDecodeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
