"""Sanitized structural positives and fail-closed regression matrix."""
import copy
import importlib.metadata
import json
from pathlib import Path
import sys
import unittest
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evidence_compare as comparison
import recovery


# Shared with the real PostgreSQL fixture; no production definition is copied.
CHECK_PAIRS = [
    ('CHECK (((x > 1)))', 'CHECK (x > 1)'),
    ('CHECK (((x > 1) AND ((x < 100) OR (x IS NULL))))',
     'CHECK (x > 1 AND (x < 100 OR x IS NULL))'),
    ('CHECK (((x::bigint) > (1::bigint)))', 'CHECK (x::bigint > 1::bigint)'),
    ('CHECK ((("Mixed Name" > 1)))', 'CHECK ("Mixed Name" > 1)'),
    ("CHECK (((label <> '(private)'))) ", "CHECK (label <> '(private)')"),
    ('CHECK (((x IS NULL) OR ((x > 1))))', 'CHECK (x IS NULL OR x > 1)'),
    ('CHECK (((pg_catalog.abs(x)) > (1))) NO INHERIT',
     'CHECK (pg_catalog.abs(x) > 1) NO INHERIT'),
    ('CHECK (((label COLLATE "C") > (\'a\')))', 'CHECK (label COLLATE "C" > \'a\')'),
]
CHECK_DIFFERENCES = [
    ('CHECK ((x + 1) * 2 > 4)', 'CHECK (x + 1 * 2 > 4)'),
    ('CHECK (x > 1)', 'CHECK (x >= 1)'),
    ('CHECK (x > 1)', 'CHECK (x > 2)'),
    ('CHECK (x::integer > 1)', 'CHECK (x::bigint > 1)'),
    ('CHECK ("Mixed Name" > 1)', 'CHECK ("mixed name" > 1)'),
    ("CHECK (label <> '(private)')", "CHECK (label <> 'private')"),
    ('CHECK (x IS NULL)', 'CHECK (x IS NOT NULL)'),
    ('CHECK (x > 1)', 'CHECK (coalesce(x > 1, false))'),
    ('CHECK (pg_catalog.abs(x) > 1)', 'CHECK (pg_catalog.sign(x) > 1)'),
    ('CHECK (label COLLATE "C" > \'a\')', 'CHECK (label COLLATE "POSIX" > \'a\')'),
    ('CHECK (x > 1)', 'CHECK (x > 1) NO INHERIT'),
    ('CHECK (x > 1)', 'CHECK (x > 1) NOT VALID'),
    ('CHECK (x > 1)', 'CHECK (x > 1) NOT ENFORCED'),
    ('CHECK (x::numeric(8,2) > 1)', 'CHECK (x::numeric(8,3) > 1)'),
    ('CHECK (custom.first(x) > 1)', 'CHECK (custom.second(x) > 1)'),
]


def evidence(row):
    return {'objects': [row], 'samples': []}


class CheckComparisonTests(unittest.TestCase):
    def test_pinned_parser_available(self):
        self.assertEqual('8.9', importlib.metadata.version('pglast'))

    def test_positive_structural_matrix(self):
        for major in (16, 18, 19):
            for left, right in CHECK_PAIRS:
                with self.subTest(major=major, case=CHECK_PAIRS.index((left, right))):
                    self.assertTrue(comparison.checks_equal(left, right, major))
                    self.assertTrue(comparison.checks_equal(right, left, major))

    def test_negative_structural_matrix(self):
        for major in (16, 18, 19):
            for left, right in CHECK_DIFFERENCES:
                with self.subTest(major=major, case=CHECK_DIFFERENCES.index((left, right))):
                    self.assertFalse(comparison.checks_equal(left, right, major))

    def test_unsupported_and_malformed_rejected(self):
        for value in (None, '', 'CHECK (', 'CHECK (x >)', 'UNIQUE (x)',
                      'CHECK (EXISTS (SELECT 1))', 'CHECK (x > $1)',
                      'CHECK (x > 1); SELECT 1',
                      'CHECK (x > 1), ADD CHECK (x < 100)', 'CHECK (' + ' ' * 65536 + 'true)'):
            with self.subTest(case=str(value)[:20]):
                self.assertIsNone(comparison.check_tree(value, 19))

    def test_unsupported_major_rejected(self):
        self.assertFalse(comparison.checks_equal(*CHECK_PAIRS[0], 17))

    def test_parser_missing_rejected(self):
        with mock.patch.dict(sys.modules, {'pglast': None}):
            self.assertFalse(comparison.checks_equal(*CHECK_PAIRS[0], 19))

    def test_parser_version_change_rejected(self):
        with mock.patch('pglast.__version__', 'v99'):
            self.assertFalse(comparison.checks_equal(*CHECK_PAIRS[0], 19))

    def test_no_mutation(self):
        first = evidence(['constraint', 'synthetic.t:c', 'owner', None, CHECK_PAIRS[0][0]])
        second = evidence(['constraint', 'synthetic.t:c', 'owner', None, CHECK_PAIRS[0][1]])
        before = copy.deepcopy((first, second))
        self.assertTrue(comparison.database_equal(first, second, 19, mock.Mock()))
        self.assertEqual(before, (first, second))

    def test_other_definition_categories_remain_exact(self):
        for kind in ('index', 'view', 'policy', 'column_default', 'trigger', 'unknown'):
            first = evidence([kind, 'synthetic.t', 'owner', None, CHECK_PAIRS[0][0]])
            second = evidence([kind, 'synthetic.t', 'owner', None, CHECK_PAIRS[0][1]])
            self.assertFalse(comparison.database_equal(first, second, 19, mock.Mock()))

    def test_other_categories_remain_exact(self):
        for key in ('samples', 'cron', 'unknown'):
            self.assertFalse(comparison.database_equal({key: [1]}, {key: [2]}, 19, mock.Mock()))
        self.assertFalse(comparison.database_equal({'objects': []}, {'objects': [], 'unknown': []}, 19, mock.Mock()))

    def test_order_and_duplicates_fail_closed(self):
        a = ['constraint', 'synthetic.t:a', 'owner', None, CHECK_PAIRS[0][0]]
        b = ['constraint', 'synthetic.t:b', 'owner', None, CHECK_PAIRS[0][1]]
        self.assertFalse(comparison.database_equal({'objects': [a,b]}, {'objects': [b,a]}, 19, mock.Mock()))
        self.assertFalse(comparison.database_equal({'objects': [a,a]}, {'objects': [b,b]}, 19, mock.Mock()))

    def test_malformed_evidence_fails_closed(self):
        for bad in (None, [], 'invalid', {'objects': None}, {'objects': [[]]}, {'objects': [[1,2,3,4,5]]}):
            self.assertFalse(comparison.database_equal(bad, {'objects': []}, 19, mock.Mock()))

    def test_callsite_accepts_structural_equivalence(self):
        db = {'name': 'synthetic_db', 'evidence': evidence(['constraint', 's.t:c', 'o', None, CHECK_PAIRS[0][0]])}
        actual = evidence(['constraint', 's.t:c', 'o', None, CHECK_PAIRS[0][1]])
        observer = mock.Mock()
        recovery.compare_database_evidence(None, 'postgres', 19, db, actual, 'fixture', observer)
        observer.assert_not_called()

    def test_callsite_failure_stays_value_free(self):
        db = {'name': 'synthetic_db', 'evidence': evidence(['constraint', 's.t:c', 'o', None, "CHECK (label <> 'PRIVATE_SQL')"])}
        actual = evidence(['constraint', 's.t:c', 'o', None, "CHECK (label <> 'OTHER_PRIVATE_SQL')"])
        with self.assertRaises(recovery.RecoveryError) as caught:
            recovery.compare_database_evidence(None, 'postgres', 19, db, actual, 'fixture')
        self.assertNotIn('PRIVATE', str(caught.exception))
        self.assertIn('identifier_token', str(caught.exception))


class ACLComparisonTests(unittest.TestCase):
    def setUp(self):
        self.row = ['schema', 'synthetic', 'owner', ['owner=UC/owner'], None]
        self.actual = [*self.row[:3], None, self.row[4]]
        self.query = mock.Mock(return_value=[['owner', True, self.row[3]]])

    def same(self, left=None, right=None):
        return comparison.database_equal(evidence(left or self.row), evidence(right or self.actual), 19, self.query)

    def test_unsupported_major_stays_exact(self):
        self.assertFalse(comparison.database_equal(evidence(self.row), evidence(self.actual), 17, self.query))
        self.query.assert_not_called()

    def test_explicit_owner_default_to_true_null(self):
        self.assertTrue(self.same())
        self.assertIn("('n')::", self.query.call_args.args[0])

    def test_relation_object_specific_defaults(self):
        for relkind, privileges in (('r','arwdDxtm'),('S','rwU')):
            self.row = ['relation', 'synthetic.t', 'owner', [f'owner={privileges}/owner'], relkind + ':p:false:false']
            self.actual = [*self.row[:3], None, self.row[4]]
            self.query.return_value = [['owner', True, self.row[3]]]
            self.assertTrue(self.same())
            self.assertIn("WHEN relkind='S' THEN 's' ELSE 'r'", self.query.call_args.args[0])

    def test_captured_null_is_ambiguous(self):
        self.assertFalse(self.same(self.actual, self.row))
        self.query.assert_not_called()

    def test_explicitly_empty_restored_acl_is_not_default(self):
        self.query.return_value = [['owner', False, self.row[3]]]
        self.assertFalse(self.same())

    def test_explicitly_empty_evidence_is_not_default(self):
        empty = [*self.row[:3], [], None]
        self.assertFalse(self.same(empty))
        self.assertFalse(self.same(right=empty))

    def test_changed_object_type(self):
        changed = self.actual.copy(); changed[0] = 'relation'
        self.assertFalse(self.same(right=changed))

    def test_changed_relation_subtype(self):
        left = ['relation', 's.t', 'owner', ['owner=rwU/owner'], 'S:p:false:false']
        right = [*left[:3], None, 'r:p:false:false']
        self.assertFalse(self.same(left,right))

    def test_changed_owner(self):
        changed = self.actual.copy(); changed[2] = 'another_owner'
        self.assertFalse(self.same(right=changed))

    def test_changed_catalog_owner(self):
        self.query.return_value = [['another_owner', True, self.row[3]]]
        self.assertFalse(self.same())

    def test_changed_grantor(self):
        self.row[3] = ['owner=UC/another_grantor']
        self.assertFalse(self.same())

    def test_changed_grantee(self):
        self.row[3] = ['another_grantee=UC/owner']
        self.assertFalse(self.same())

    def test_missing_privilege(self):
        self.row[3] = ['owner=U/owner']
        self.assertFalse(self.same())

    def test_additional_privilege(self):
        self.row[3] = ['owner=UC/owner', 'reader=U/owner']
        self.assertFalse(self.same())

    def test_grant_option(self):
        self.row[3] = ['owner=U*C/owner']
        self.assertFalse(self.same())

    def test_public_privileges(self):
        self.row[3] = ['=U/owner','owner=UC/owner']
        self.assertFalse(self.same())

    def test_column_acl_differences_stay_exact(self):
        self.row[0] = self.actual[0] = 'column'
        self.row[4] = self.actual[4] = 'text:false'
        self.row[3] = ['reader=r/owner']
        self.assertFalse(self.same())

    def test_unsupported_acl_categories_remain_exact(self):
        for kind in ('routine','type','default_acl','foreign_server','large_object'):
            self.row[0] = self.actual[0] = kind
            self.assertFalse(self.same())

    def test_catalog_failure_is_fail_closed(self):
        self.query.side_effect = ValueError('PRIVATE_SQL_OR_ROW')
        self.assertFalse(self.same())

    def test_ambiguous_catalog_identity(self):
        self.query.return_value = [['owner',True,self.row[3]]] * 2
        self.assertFalse(self.same())

    def test_no_arbitrary_acl_reordering(self):
        left = self.row.copy(); left[3] = ['reader=U/owner','owner=UC/owner']
        right = self.row.copy(); right[3] = left[3][::-1]
        self.assertFalse(self.same(left,right))

    def test_sql_literal_escaping(self):
        self.row[1] = self.actual[1] = "schema'\\name"
        self.assertTrue(self.same())
        self.assertIn("schema''\\name", self.query.call_args.args[0])

    def test_recovery_catalog_query_is_read_only(self):
        target = mock.Mock()
        target.query.return_value = json.dumps(self.query.return_value).encode()
        recovery.compare_database_evidence(target, 'postgres', 19,
            {'name':'synthetic_db', 'evidence':evidence(self.row)}, evidence(self.actual), 'fixture')
        sql = target.query.call_args.args[1]
        self.assertTrue(sql.startswith('BEGIN READ ONLY;'))
        self.assertIn('SET LOCAL standard_conforming_strings=on;', sql)


if __name__ == '__main__':
    unittest.main()
