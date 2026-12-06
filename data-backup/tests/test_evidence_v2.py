"""Contract tests for the authenticated V2 envelope and fail-closed readers."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import capture
import evidence_compare
import evidence_v2 as v2
from evidence_v2_fixtures import ARRAY_RESTORED, ARRAY_SOURCE
from evidence_v2_nodes import datum_bytes, parse, Unsupported


class EvidenceV2Tests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.format = self.root / v2.FORMAT_FILE
        self.dump = {'sha256': 'a' * 64, 'size': 100}
        self.manifest = {'fixture/db-0000.dump': self.dump}
        self.catalog = {key: [] for key in v2.RECORD_COLLECTIONS}
        self.catalog['postgis_members'] = None
        self.catalog['database_collation'] = {
            'encoding': 'UTF8', 'provider': 'c', 'collate': 'C', 'ctype': 'C', 'locale': None,
            'rules': None, 'recorded': None, 'actual': None,
        }
        self.envelope = v2.bind({'postgres': 160013, 'catalog': self.catalog}, 'fixture database',
                                'db-0000.dump', self.dump['sha256'], self.dump['size'])
        self.db = {'allow_connections': True, 'name': self.envelope['database'], 'file': 'db-0000.dump',
                   'evidence': {'objects': []}, 'evidence_v2': self.envelope}
        self.inventory = {'fixture': {'evidence_version': 2, 'server_version_num': 160013,
                                      'databases': [self.db]}}
        v2.write_format(self.format)

    def verify(self):
        return v2.validate_inventory(self.root, self.inventory, self.manifest)

    def test_exact_v2_accepted(self):
        self.assertEqual(self.verify(), 2)

    def test_original_v1_inventory_without_marker(self):
        self.format.unlink()
        del self.inventory['fixture']['evidence_version']
        del self.db['evidence_v2']
        self.assertEqual(self.verify(), 1)

    def test_missing_marker_cannot_downgrade_v2(self):
        self.format.unlink()
        with self.assertRaisesRegex(Unsupported, 'marker missing'):
            self.verify()

    def test_unknown_version_rejected(self):
        self.format.write_text(v2.canonical({**v2.FORMAT, 'version': 3}) + '\n')
        with self.assertRaisesRegex(Unsupported, 'unsupported evidence format version'):
            self.verify()

    def test_missing_db_envelope_rejected(self):
        del self.db['evidence_v2']
        with self.assertRaisesRegex(Unsupported, 'missing or mismatched'):
            self.verify()

    def test_missing_collection_rejected(self):
        del self.catalog['indexes']
        with self.assertRaisesRegex(Unsupported, 'missing or unsupported'):
            self.verify()

    def test_missing_subject_fields_rejected(self):
        self.catalog['indexes'].append({'identity': 'public.index_fixture', 'fields': {}, 'dependencies': []})
        with self.assertRaisesRegex(Unsupported, 'mandatory semantic subject'):
            self.verify()

    def test_legacy_object_requires_independent_v2_record(self):
        self.db['evidence']['objects'].append(['index', 'public.idx', 'postgres', None, 'fixture'])
        with self.assertRaisesRegex(Unsupported, 'missing semantic evidence for captured object'):
            self.verify()

    def test_duplicate_or_nonfinite_json_rejected(self):
        for data in ('{"format": "a", "format": "b"}', '{"value":NaN}', '{"value":}'):
            with self.subTest(data=data), self.assertRaises(Unsupported):
                v2.strict_json(data)

    def test_noncanonical_format_rejected(self):
        self.format.write_text(json.dumps(v2.FORMAT, indent=2))
        with self.assertRaises(Unsupported):
            self.verify()

    def test_malicious_dump_paths_and_token_substitution_rejected(self):
        for value in ('../db-0000.dump', 'x.sql', 'db-0000.dump;DROP TABLE x', 'db-0001.dump'):
            with self.subTest(value=value), self.assertRaises(Unsupported):
                self.db['file'] = value
                self.verify()

    def test_manifest_digest_binding(self):
        self.manifest['fixture/db-0000.dump'] = {**self.dump, 'sha256': 'b' * 64}
        with self.assertRaisesRegex(Unsupported, 'binding differs'):
            self.verify()

    def test_database_identity_binding(self):
        self.envelope['database'] = 'another fixture database'
        with self.assertRaisesRegex(Unsupported, 'mismatched'):
            self.verify()

    def test_archived_postgres_version_must_match_cluster(self):
        self.inventory['fixture']['server_version_num'] = 160012
        with self.assertRaisesRegex(Unsupported, 'mismatched'):
            self.verify()

    def test_catalog_adapter_rejects_an_unsupported_major(self):
        self.envelope['postgres'] = self.inventory['fixture']['server_version_num'] = 170009
        with self.assertRaisesRegex(Unsupported, 'unsupported semantic catalog'):
            self.verify()

    def test_collation_classification_is_source_specific(self):
        source, target = deepcopy(self.catalog), deepcopy(self.catalog)
        source['database_collation']['recorded'] = '2.31'
        source['database_collation']['actual'] = target['database_collation']['recorded'] = '2.36'
        target['database_collation']['actual'] = '2.36'
        self.assertEqual(v2.collation_failure(source, target), 'source_collation_version_mismatch')
        source['database_collation']['recorded'] = source['database_collation']['actual'] = '2.31'
        self.assertEqual(v2.collation_failure(source, target), 'recovery_collation_evidence_differs')
        self.assertIsNone(v2.collation_failure(target, target))

    def test_resolved_node_parser_fails_on_truncation_or_duplicate_field(self):
        for tree in ('{VAR :varno 1', '{VAR :varno 1 :varno 2}', '(i 1 2', '{VAR :varno 1} junk'):
            with self.subTest(tree=tree), self.assertRaises(Unsupported):
                parse(tree)

    def test_datum_byte_width(self):
        self.assertEqual(datum_bytes({'constisnull': False, 'constbyval': True},
                                     [2, [1, -1, 0, 0, 0, 0, 0, 0]]), b'\x01\xff')
        with self.assertRaises(Unsupported):
            datum_bytes({'constisnull': False, 'constbyval': True}, [2, [1, -1]])

    def test_v1_known_array_residual_is_insufficient_and_fails(self):
        a = {'objects': [['constraint', 'public.fixture:ck', 'postgres', None, f'CHECK ({ARRAY_SOURCE})']]}
        b = {'objects': [['constraint', 'public.fixture:ck', 'postgres', None, f'CHECK ({ARRAY_RESTORED})']]}
        self.assertFalse(evidence_compare.database_equal(a, b, 16, None))
        self.assertTrue(evidence_compare.historical_semantics_missing(a, b, 16, None))
        b['objects'][0][4] = b['objects'][0][4].replace("'fixture'", "'changed'")
        self.assertFalse(evidence_compare.historical_semantics_missing(a, b, 16, None))

    def test_v2_verified_definitions_cannot_mask_acl_or_owner_change(self):
        key = ['trigger', 'public.fixture:ck']
        left = {'objects': [[*key, 'postgres', ['reader=r/postgres'], 'captured trigger']]}
        right = {'objects': [[*key, 'postgres', ['reader=r/postgres'], 'restored trigger']]}
        allowed = {tuple(key)}
        self.assertTrue(evidence_compare.database_equal(left, right, 16, None, proven_definitions=allowed))
        right['objects'][0][3] = ['reader=r/other_grantor']
        self.assertFalse(evidence_compare.database_equal(left, right, 16, None, proven_definitions=allowed))
        right['objects'][0][2] = 'other_owner'
        self.assertFalse(evidence_compare.database_equal(left, right, 16, None, proven_definitions=allowed))

    def test_only_reviewed_binary_relabel_display_formats_are_equivalent(self):
        source = {'node':'RELABELTYPE',
                  'fields': {'arg': {'node':'VAR', 'fields': {'varcollid':['pg_catalog','default',-1]}},
                             'resulttypmod':-1, 'resultcollid':['pg_catalog','default',-1],
                             'resulttype':['pg_catalog','text'],'relabelformat':1},
                  'cast': {'source':['pg_catalog','varchar'],'target':['pg_catalog','text'],
                           'context':'i','method':'b','function':None}}
        target = deepcopy(source)
        target['fields']['relabelformat'] = 2
        self.assertTrue(v2.equivalent_catalog(source, target))
        target['fields']['resulttypmod'] = 12
        self.assertFalse(v2.equivalent_catalog(source, target))
        target['fields']['resulttypmod'] = -1
        target['fields']['resultcollid'] = ['pg_catalog','C',-1]
        self.assertFalse(v2.equivalent_catalog(source, target))
        target = deepcopy(source)
        target['cast']['context'] = 'e'
        self.assertFalse(v2.equivalent_catalog(source, target))

    def test_inventory_errors_do_not_report_private_values(self):
        (self.root / 'inventory.json').write_text('{"private_label":"very_sensitive_application_sql",')
        with self.assertRaisesRegex(capture.CaptureError, '^invalid or unsupported archive evidence format$'):
            capture.read_inventory(self.root, self.manifest)
