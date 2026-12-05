import datetime as dt
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import guarded_prune
from borg.helpers import prune_split
from borg.helpers.manifest import ArchiveInfo


class GuardTests(unittest.TestCase):
    def archive(self, name, ident):
        return ArchiveInfo(name, bytes([ident]) * 32, dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc))

    def test_namespace_and_receipt_fail_closed(self):
        old = self.archive('historical', 1)
        good = self.archive('data-daily-20250101T000000Z', 2)
        protected = {old.name: old.id.hex()}
        verified = {good.name: good.id.hex()}
        self.assertEqual([good], guarded_prune.candidates([old, good], protected, verified))
        for name in ('data-daily-20250101T000000Z.checkpoint', 'data-daily-20251301T000000Z',
                     'data-daily-*', 'data-daily-20250101T000000Z\nprotected'):
            with self.subTest(name=name), self.assertRaises(guarded_prune.PruneError):
                guarded_prune.candidates([old, good, self.archive(name, 3)], protected, verified)
        with self.assertRaisesRegex(guarded_prune.PruneError, 'unverified'):
            guarded_prune.candidates([old, good], protected, {good.name: '0' * 64})

    def test_all_four_calendar_tiers(self):
        latest = dt.datetime(2026, 12, 31, tzinfo=dt.timezone.utc)
        archives = [ArchiveInfo('fixture', i.to_bytes(32, 'big'), latest - dt.timedelta(days=i))
                    for i in range(365 * 6)]
        keep = {}
        for rule, count in guarded_prune.RULES:
            prune_split(archives, rule, count, keep)
        totals = {rule: sum(value[0] == rule for value in keep.values()) for rule, _ in guarded_prune.RULES}
        self.assertEqual(totals, {'daily': 7, 'weekly': 4, 'monthly': 12, 'yearly': 3})
