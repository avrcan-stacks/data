"""Synthetic evidence fixtures only; no Docker, database or archive access."""
import contextlib
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evidence
import evidence_diff
import recovery


class EvidenceDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.expected = {'objects': [
            ['relation', 'synthetic.items', 'owner', ['reader=r/owner'], 'r:p:false:false'],
            ['column_default', 'synthetic.items.label', 'owner', None, "'PRIVATE_SQL_VALUE'::text"],
            ['routine', 'synthetic.extension_fn()', 'owner', None, 'f']],
            'samples': [['synthetic.items', 3, 'PRIVATE_SAMPLE_DIGEST']],
            'cron': [2, 'PRIVATE_CRON_DIGEST']}

    def compare(self, actual):
        with self.assertRaises(recovery.RecoveryError) as caught:
            recovery.compare(self.expected, actual, 'schema, object ACLs and data',
                             instance='postgis', database='synthetic_db', category='database_evidence')
        message = str(caught.exception)
        for secret in ('PRIVATE_SQL_VALUE', 'PRIVATE_SAMPLE_DIGEST', 'PRIVATE_CRON_DIGEST',
                       'PRIVATE_PASSWORD_HASH', 'PRIVATE_ROW_VALUE', 'synthetic.extension_fn', 'reader=r/owner'):
            self.assertNotIn(secret, message)
        detail = json.loads(message.split('; ', 1)[1])
        self.assertEqual('postgis', detail['instance'])
        self.assertEqual('synthetic_db', detail['database'])
        return detail['differences']

    def test_restore_path_reports_source_instance_and_database(self):
        roles = {'bootstrap': 'postgres', 'roles': {}, 'membership': []}
        db = {'name': 'synthetic_db', 'allow_connections': True, 'size': 1,
              'file': 'db-0000.dump', 'extensions': [], 'evidence': self.expected}
        metadata = {'databases': [db, {'name': 'template0', 'allow_connections': False}],
                    'database_metadata': {'synthetic_db': []}, 'roles': roles,
                    'tablespace_metadata': {}, 'server_version_num': 160000}
        target = mock.Mock(bootstrap='postgres')
        target.query.side_effect = [b'160000', json.dumps(roles).encode(), b'{}', b'', b'[]']
        actual = copy.deepcopy(self.expected)
        actual['samples'][0][2] = 'PRIVATE_ROW_VALUE'
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'postgis'
            path.mkdir()
            (path / 'roles.sql').write_text('\nCREATE ROLE "postgres";\n')
            (path / 'tablespaces.sql').write_text('')
            with mock.patch.object(recovery, 'isolated', return_value=contextlib.nullcontext(target)), \
                 mock.patch.object(recovery.capacity, 'require'), \
                 mock.patch.object(evidence, 'database', return_value=actual):
                with self.assertRaises(recovery.RecoveryError) as caught:
                    recovery.restore_cluster(path, metadata, 16, 'unused', Path(temporary), 0)
        detail = json.loads(str(caught.exception).split('; ', 1)[1])
        self.assertEqual('postgis', detail['instance'])
        self.assertEqual('synthetic_db', detail['database'])
        self.assertEqual('samples', detail['differences'][0]['category'])
        target.restore.assert_called_once_with(path / 'db-0000.dump')

    def test_equal_passes_without_diagnostics_or_mutation(self):
        before = copy.deepcopy(self.expected)
        with mock.patch.object(evidence_diff, 'database') as diagnostic:
            recovery.compare(self.expected, copy.deepcopy(self.expected), 'fixture', category='database_evidence')
        diagnostic.assert_not_called()
        self.assertEqual(before, self.expected)

    def test_missing_extra_and_changed_extension_member_metadata(self):
        actual = copy.deepcopy(self.expected)
        actual['objects'].pop(2)
        actual['objects'].append(['type', 'synthetic.new_type', 'owner', None, 'b'])
        actual['objects'][0][2] = 'other_owner'
        actual['objects'][0][3] = None
        actual['objects'][1][4] = "'PRIVATE_ROW_VALUE'::text"
        result = self.compare(actual)[0]
        self.assertEqual({'changed': 2, 'missing': 1, 'unexpected': 1}, result['counts'])
        fields = [d.get('fields') for d in result['details']]
        self.assertIn(['owner', 'acl'], fields)
        self.assertIn(['definition_or_flags'], fields)

    def test_object_order_only_still_fails(self):
        actual = copy.deepcopy(self.expected)
        actual['objects'].reverse()
        result = self.compare(actual)[0]
        self.assertEqual('ordering_only', result['type'])
        self.assertEqual({}, result['counts'])

    def test_acl_array_order_is_reported_as_acl_change_and_fails(self):
        self.expected['objects'][0][3].append('second=r/owner')
        actual = copy.deepcopy(self.expected)
        actual['objects'][0][3].reverse()
        self.assertEqual(['acl'], self.compare(actual)[0]['details'][0]['fields'])

    def test_sample_count_digest_and_cron_changes(self):
        actual = copy.deepcopy(self.expected)
        actual['samples'][0][1:] = [2, 'PRIVATE_ROW_VALUE']
        actual['cron'][1] = 'PRIVATE_PASSWORD_HASH'
        result = self.compare(actual)
        self.assertEqual(['samples', 'cron'], [d['category'] for d in result])
        self.assertEqual(['sample_count', 'sample_digest'], result[0]['details'][0]['fields'])
        self.assertEqual(['job_digest'], result[1]['fields'])

    def test_duplicate_identity_and_missing_category_are_visible(self):
        actual = copy.deepcopy(self.expected)
        actual['objects'].append(actual['objects'][0])
        del actual['cron']
        result = self.compare(actual)
        self.assertEqual(1, result[0]['duplicate_identities_actual'])
        self.assertEqual('missing', result[1]['type'])

    def test_unknown_category_and_bad_shape_fail_without_echoing(self):
        actual = copy.deepcopy(self.expected)
        actual['PRIVATE_PASSWORD_HASH'] = 'PRIVATE_ROW_VALUE'
        actual['objects'] = [['PRIVATE_SQL_VALUE']]
        result = self.compare(actual)
        self.assertEqual('unsupported_shape', result[0]['type'])
        self.assertEqual('unknown', result[1]['category'])

    def test_bounded_output_exact_identity_counts(self):
        actual = copy.deepcopy(self.expected)
        actual['objects'] += [['relation', f'synthetic.extra_{n}', 'owner', None, None] for n in range(100)]
        result = self.compare(actual)[0]
        self.assertEqual(100, result['counts']['unexpected'])
        self.assertEqual(20, len(result['details']))
        self.assertEqual(80, result['details_omitted'])

    def test_diagnostic_failure_cannot_mask_mismatch_or_leak(self):
        actual = copy.deepcopy(self.expected)
        actual['cron'][0] = 4
        with mock.patch.object(evidence_diff, 'database', side_effect=ValueError('PRIVATE_SQL_VALUE')):
            self.assertEqual('diagnostic_unavailable', self.compare(actual)[0]['type'])

    def test_extensions_version_schema_and_order_fail(self):
        expected = [{'name': 'postgis', 'version': 'synthetic-v1', 'schema': 'spatial'},
                    {'name': 'plpgsql', 'version': '1.0', 'schema': 'pg_catalog'}]
        actual = copy.deepcopy(expected)
        actual[0]['version'] = 'synthetic-v2'
        actual[0]['schema'] = 'public'
        result = evidence_diff.rows(expected, actual, 'extensions')
        self.assertEqual(['version', 'schema'], result['details'][0]['fields'])
        with self.assertRaises(recovery.RecoveryError):
            recovery.compare(expected, expected[::-1], 'extensions', category='extensions')

    def test_context_is_json_escaped_and_bounded(self):
        with self.assertRaises(recovery.RecoveryError) as caught:
            recovery.compare(1, 2, 'fixture', instance='postgis', database='db\n"injected', category='fixture')
        self.assertNotIn('\n', str(caught.exception))
        self.assertNotIn('secret', json.dumps(evidence_diff.context_name('secret' * 100)))

    def test_repeated_capture_fixture_stable_but_changed_sample_fails(self):
        # Reproduces serialization/mismatch classes, not PostgreSQL behavior.
        values = {evidence.SAMPLE_SQL: ['sample-query'], evidence.OBJECTS: self.expected['objects'],
                  'sample-query': self.expected['samples'][0], evidence.CRON: self.expected['cron']}
        query = lambda statement: copy.deepcopy(values[statement])
        extensions = [{'name': 'pg_cron'}]
        first = evidence.database(query, extensions)
        self.assertEqual(first, evidence.database(query, extensions))
        values['sample-query'][2] = 'changed'
        with self.assertRaises(recovery.RecoveryError):
            recovery.compare(first, evidence.database(query, extensions), 'fixture', category='database_evidence')


if __name__ == '__main__':
    unittest.main()
