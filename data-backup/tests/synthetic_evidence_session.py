#!/usr/bin/env python3
"""Reproduce evidence session asymmetry on synthetic rows, without a backup.

Uses only the baseline local image in a fresh network-disabled disposable target.
No source connections, archive reads, image pulls or host data mounts.
"""
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evidence
import diagnose_restore
import recovery


def main():
    with recovery.isolated(recovery.IMAGES['postgis'], 'postgres') as target:
        target.start('postgres', [])
        target.query('postgres', "CREATE TABLE public.synthetic_times(id int PRIMARY KEY, happened_at timestamptz); "
                     "INSERT INTO public.synthetic_times VALUES (1, TIMESTAMPTZ '2026-01-01 00:00:00+00'); "
                     "ALTER DATABASE postgres SET timezone='Europe/Zagreb'")

        def query(prefix):
            return lambda statement: json.loads(target.query('postgres', prefix + statement))

        source = query("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; "
                       "SET LOCAL timezone='UTC'; SET LOCAL datestyle='ISO, YMD'; "
                       "SET LOCAL search_path=pg_catalog; ")
        restored = query("BEGIN READ ONLY; SET LOCAL search_path=pg_catalog; ")
        expected = evidence.database(source, [])
        actual = evidence.database(restored, [])
        assert expected['objects'] == actual['objects']
        assert expected['samples'][0][1] == actual['samples'][0][1] == 1
        assert expected['samples'] != actual['samples']
        try:
            recovery.compare(expected, actual, 'schema, object ACLs and data',
                             instance='synthetic-postgis', database='postgres', category='database_evidence')
        except recovery.RecoveryError as exc:
            detail = json.loads(str(exc).split('; ', 1)[1])
            assert detail['differences'][0]['category'] == 'samples'
            assert detail['differences'][0]['details'][0]['fields'] == ['sample_digest']
        else:
            raise AssertionError('session mismatch was accepted')
        with tempfile.TemporaryDirectory(prefix='synthetic-evidence-observer-') as temporary:
            diagnose_restore.observe(target, 'synthetic-postgis', 16,
                {'name': 'postgres', 'evidence': expected, 'extensions': []}, actual,
                Path(temporary), wait_seconds=0)
            report = json.loads((Path(temporary) / 'first-mismatch.json').read_text())
            assert report['strict_comparison_failed']
            assert report['utc_only']['matches_captured_evidence']
            assert report['capture_normalized']['matches_captured_evidence']
        assert evidence.database(source, []) == expected
        print('PASS synthetic timezone override: identical stored rows and objects, different sample digest; strict verifier rejected')
        print('PASS synthetic capture-normalized session: repeated evidence equal; no production data or backup accessed')
    print('PASS disposable synthetic target removed')


if __name__ == '__main__':
    main()
