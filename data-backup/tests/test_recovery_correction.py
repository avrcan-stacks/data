import contextlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evidence_compare
import recovery
import recovery_images as images


LEGACY = 'sha256:' + '1' * 64
MODERN = 'sha256:' + '2' * 64
CLUSTER = 'synthetic'


def extensions(version, names=('postgis',)):
    return [{'name': 'plpgsql', 'version': '1.0', 'schema': 'pg_catalog'}, *(
        {'name': name, 'version': version, 'schema': 'topology' if name == 'postgis_topology' else 'public'}
        for name in names
    )]


def profile(version, major=16):
    return {'major': major, 'legacy_postgis': True, 'extensions': {
        'plpgsql': ['1.0', 'pg_catalog', []],
        'postgis': [version, None, []],
        'postgis_topology': [version, 'topology', ['postgis']],
        'vchord': ['1.1.1', None, ['vector']],
        'vector': ['0.8.2', None, []],
    }}


class ImageSelectionTests(unittest.TestCase):
    def test_policy_accepts_ordered_ids_and_existing_single_id(self):
        self.assertEqual({CLUSTER: [MODERN, LEGACY]}, images.approved_images({CLUSTER: [MODERN, LEGACY]}, [CLUSTER]))
        self.assertEqual({CLUSTER: [MODERN]}, images.approved_images({CLUSTER: MODERN}, [CLUSTER]))
        for candidate in ('postgres:16', [], [LEGACY, LEGACY], ['sha256:123'], None):
            with self.subTest(candidate=candidate), self.assertRaisesRegex(images.ImageError, 'invalid_image_policy'):
                images.approved_images({CLUSTER: candidate}, [CLUSTER])

    def test_mixed_versions_choose_distinct_exact_defaults(self):
        profiles = {LEGACY: (profile('3.4.3'), 'PASS'), MODERN: (profile('3.6.2'), 'PASS')}
        for version, expected in (('3.4.3', LEGACY), ('3.6.2', MODERN)):
            row = {'postgres_major': 16}
            recovery.select_image(row, {'extensions': extensions(version)}, [MODERN, LEGACY], profiles)
            self.assertEqual(expected, row['image_id'])
            self.assertEqual('PASS', row['extension_compatibility'])

    def test_missing_image_and_wrong_version_are_closed(self):
        profiles = {LEGACY: (None, 'image_unavailable'), MODERN: (profile('3.6.2'), 'PASS')}
        row = {'postgres_major': 16, 'pg_restore': 'NOT TESTED'}
        self.assertIsNone(recovery.select_image(row, {'extensions': extensions('3.4.3')}, [MODERN, LEGACY], profiles))
        self.assertEqual('FAIL', row['result'])
        self.assertEqual('NOT TESTED', row['pg_restore'])
        self.assertEqual(['extension_version_mismatch', 'image_unavailable'],
                         [image['category'] for image in row['candidates']])

    def test_preflight_checks_major_dependencies_schema_and_inventory(self):
        topo_only = images.extension_inventory(extensions('3.4.3', ('postgis_topology',)))
        full = images.extension_inventory(extensions('3.4.3', ('postgis', 'postgis_topology')))
        self.assertEqual('extension_dependency_mismatch', images.compatibility(profile('3.4.3'), 16, topo_only))
        self.assertEqual('postgres_major_mismatch', images.compatibility(profile('3.4.3', 18), 16, full))
        self.assertEqual('extension_schema_mismatch',
                         images.compatibility(profile('3.4.3'), 16, {**full, 'postgis_topology': ('3.4.3', 'other')}))
        self.assertEqual('extension_unavailable',
                         images.compatibility(profile('3.4.3'), 16, {**full, 'absent_extension': ('1.0', 'public')}))
        for bad in ([*extensions('3.4.3'), *extensions('3.6.2')], [{'name': 'plpgsql'}], []):
            with self.assertRaises(images.ImageError):
                images.extension_inventory(bad)

    def test_matching_version_without_legacy_routine_contract_is_rejected(self):
        expected = images.extension_inventory(extensions('3.4.3'))
        self.assertEqual('legacy_postgis_contract_mismatch', images.compatibility(
            {**profile('3.4.3'), 'legacy_postgis': False}, 16, expected))

    def test_docker_identity_and_architecture_rejection(self):
        def inspect(image_id=LEGACY, architecture='amd64', variant=''):
            return mock.Mock(return_value=json.dumps({'Id': image_id, 'Os': 'linux',
                                                      'Architecture': architecture, 'Variant': variant}))

        images.verify_identity(inspect(), LEGACY, ('linux', 'amd64'))
        with self.assertRaisesRegex(images.ImageError, 'image_identity_mismatch'):
            images.verify_identity(inspect(image_id=MODERN), LEGACY, ('linux', 'amd64'))
        with self.assertRaisesRegex(images.ImageError, 'image_architecture_mismatch'):
            images.verify_identity(inspect(architecture='arm64'), LEGACY, ('linux', 'amd64'))

    def test_policy_file_rejects_duplicate_keys_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'images.json'
            path.write_text(f'{{"postgis":"{LEGACY}","postgis":"{MODERN}"}}')
            with self.assertRaisesRegex(recovery.RecoveryError, 'duplicate recovery image policy key'):
                recovery.load_image_policy(path)
            path.write_text(json.dumps({'postgis': [LEGACY, MODERN]}))
            self.assertEqual({'postgis': [LEGACY, MODERN]}, recovery.load_image_policy(path))
            link = path.with_name('linked.json')
            link.symlink_to(path)
            with self.assertRaises(OSError):
                recovery.load_image_policy(link)


class DatabaseEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.expected = ['owner', False, True, -1, 'UTF8', 'C', 'C', 'c', None, 'pg_default',
                         ['=Tc/owner', 'owner=CTc/owner']]
        self.actual = [*self.expected[:-1], None]
        self.query = mock.Mock(return_value=[['owner', True, self.expected[-1]]])

    def test_captured_default_requires_catalog_proof_and_quotes_names(self):
        self.assertTrue(evidence_compare.database_metadata_equal("one'quoted", self.expected, self.actual, self.query))
        statement = self.query.call_args.args[0]
        self.assertIn("datname='one''quoted'", statement)
        self.assertIn("acldefault('d',datdba)", statement)

    def test_changes_to_metadata_and_ambiguous_acl_are_rejected(self):
        for index, value in ((0, 'different'), (1, True), (2, False), (3, 10), (4, 'LATIN1'), (5, 'C.utf8'),
                             (6, 'C.utf8'), (7, 'i'), (8, 'en'), (9, 'other'), (10, [])):
            with self.subTest(index=index):
                after = list(self.actual)
                after[index] = value
                self.assertFalse(evidence_compare.database_metadata_equal('db', self.expected, after, self.query))
        self.assertFalse(evidence_compare.database_metadata_equal('db', self.actual, self.expected, self.query))
        self.query.assert_not_called()

    def test_privileges_grant_option_owner_and_catalog_empty_are_significant(self):
        for proof in ([['owner', True, ['owner=CTc/owner']]],
                      [['owner', True, ['=Tc/owner', 'owner=C*Tc/owner']]],
                      [['owner', True, ['=Tc/other', 'owner=CTc/owner']]],
                      [['other', True, self.expected[-1]]],
                      [['owner', False, self.expected[-1]]], []):
            with self.subTest(proof=proof):
                self.query.return_value = proof
                self.assertFalse(evidence_compare.database_metadata_equal('db', self.expected, self.actual, self.query))

    def test_unproved_owner_predicate_constraint_and_trigger_changes_fail(self):
        cases = [
            (['relation', 'public.items', 'owner', None, 'r:p:false:false'],
             ['relation', 'public.items', 'other', None, 'r:p:false:false']),
            (['index', 'public.idx', 'owner', None, 'CREATE INDEX idx ON items (id) WHERE id>1'],
             ['index', 'public.idx', 'owner', None, 'CREATE INDEX idx ON items (id) WHERE id>2']),
            (['constraint', 'public.items:c', 'owner', None, 'CHECK ((id > 1))'],
             ['constraint', 'public.items:c', 'owner', None, 'CHECK ((id >= 1))']),
            (['trigger', 'public.items:t', 'owner', None,
              'CREATE TRIGGER t BEFORE UPDATE ON items FOR EACH ROW EXECUTE FUNCTION f()'],
             ['trigger', 'public.items:t', 'owner', None,
              'CREATE TRIGGER t AFTER UPDATE ON items FOR EACH ROW EXECUTE FUNCTION f()']),
        ]
        for before, after in cases:
            with self.subTest(kind=before[0]):
                self.assertFalse(evidence_compare.database_equal(
                    {'objects': [before], 'samples': []}, {'objects': [after], 'samples': []}, 16, self.query))

    def test_sample_data_difference_cannot_authorize_an_evidence_pass(self):
        self.assertFalse(evidence_compare.database_equal(
            {'objects': [], 'samples': [['public.items', 1, 'a' * 64]]},
            {'objects': [], 'samples': [['public.items', 1, 'b' * 64]]}, 16, self.query))


class AttemptReportingTests(unittest.TestCase):
    def call(self, error, *, cleanup_error=False):
        target = mock.Mock()
        target.restore.side_effect = error
        @contextlib.contextmanager
        def isolated(*_args, **_kwargs):
            yield target
            if cleanup_error:
                raise recovery.CleanupError('controlled test cleanup failure')

        row = {'image_id': LEGACY, 'pg_restore': 'NOT TESTED', 'evidence': 'NOT TESTED',
               'cleanup': 'NOT TESTED'}
        db = {'name': 'not-for-reporting', 'file': 'db-0000.dump', 'extensions': extensions('3.4.3'), 'size': 1}
        with tempfile.TemporaryDirectory() as temporary, contextlib.ExitStack() as stack:
            path = Path(temporary)
            stack.enter_context(mock.patch.object(recovery, 'isolated', isolated))
            stack.enter_context(mock.patch.object(recovery, 'prepare_target'))
            stack.enter_context(mock.patch.object(recovery, 'read_catalog', return_value=profile('3.4.3')))
            stack.enter_context(mock.patch.object(recovery.capacity, 'require'))
            if cleanup_error or isinstance(error, recovery.RecoveryInterrupted):
                expected_error = recovery.CleanupError if cleanup_error else recovery.RecoveryInterrupted
                with self.assertRaises(expected_error):
                    recovery.attempt_database(path, {'roles': {'bootstrap': 'postgres'}}, 16, db, row,
                                              images.extension_inventory(db['extensions']), path, 0, None)
            else:
                recovery.attempt_database(path, {'roles': {'bootstrap': 'postgres'}}, 16, db, row,
                                          images.extension_inventory(db['extensions']), path, 0, None)
        return row

    def test_restore_failure_stays_failed_with_safe_context_and_cleanup(self):
        def fail(dump, *, stderr):
            stderr.write(b'pg_restore: error: could not execute query: ERROR:  role secret does not exist\n')
            stderr.write(b'Command was: leaked raw SQL\n')
            raise recovery.RestoreError(1, dump)
        row = self.call(fail)
        self.assertEqual(('FAIL', 'FAIL', 'NOT TESTED', 'PASS'),
                         (row['result'], row['pg_restore'], row['evidence'], row['cleanup']))
        self.assertEqual('undefined_role', row['failure'])
        self.assertNotIn('secret', json.dumps(row))
        self.assertNotIn('not-for-reporting', json.dumps(row))

    def test_cleanup_failure_preserves_strict_failure_and_stops_the_campaign(self):
        row = self.call(recovery.RestoreError(1, Path('db-0000.dump')), cleanup_error=True)
        self.assertEqual('FAIL', row['pg_restore'])
        self.assertEqual('FAIL', row['cleanup'])
        self.assertEqual('unclassified_pg_restore_exit', row['failure'])

    def test_interruption_preserves_not_tested_evidence(self):
        row = self.call(recovery.RecoveryInterrupted('recovery interrupted'))
        self.assertEqual('FAIL', row['result'])
        self.assertEqual('NOT TESTED', row['evidence'])
        self.assertEqual('PASS', row['cleanup'])
