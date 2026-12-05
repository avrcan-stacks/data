import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import postgis_diagnostic as diagnostic
import postgis_diagnostic_rehearsal as rehearsal
import postgis_diagnostic_focus as focus
import recovery


class RestoreDiagnosticTests(unittest.TestCase):
    def summarize(self, raw):
        return diagnostic.stderr_summary(io.BytesIO(raw.encode()))

    def test_duplicate_function_keeps_only_fixed_identity_and_toc(self):
        actual = self.summarize(
            'pg_restore: from TOC entry 123; 1255 993 FUNCTION public '
            'st_asgeojson(record, text, integer, boolean, text) sensitive_role\n'
            'pg_restore: error: could not execute query: ERROR:  '
            'function "st_asgeojson" already exists with same argument types\n'
            'Command was: CREATE FUNCTION secret body and row values\n'
        )
        self.assertEqual({
            'phase': 'pre-data/function', 'classification': 'duplicate_function', 'toc_entry': 123,
            'object': 'st_asgeojson(record,text,integer,boolean,text)',
        }, actual)

    def test_obsolete_acl_uses_first_error_and_safe_signature(self):
        actual = self.summarize(
            'pg_restore: from TOC entry 294; 0 0 ACL public FUNCTION _st_concavehull(geometry) role\n'
            'pg_restore: error: could not execute query: ERROR:  '
            'function public._st_concavehull(public.geometry) does not exist\n'
            'pg_restore: error: could not execute query: ERROR:  role secret does not exist\n'
        )
        self.assertEqual({'phase': 'post-data/acl', 'classification': 'undefined_function',
                          'toc_entry': 294, 'object': '_st_concavehull(geometry)'}, actual)

    def test_verbose_creation_context_sets_function_phase_and_exact_signature(self):
        actual = self.summarize(
            'pg_restore: creating FUNCTION "public.st_hasz(public.geometry)"\n'
            'pg_restore: error: could not execute query: ERROR:  '
            'function "st_hasz" already exists with same argument types\n'
        )
        self.assertEqual({'phase': 'pre-data/function', 'classification': 'duplicate_function',
                          'object': 'st_hasz(geometry)'}, actual)

    def test_grant_command_refines_phase_and_strips_parameter_name(self):
        actual = self.summarize(
            'pg_restore: creating CONSTRAINT "private"\n'
            'pg_restore: error: could not execute query: ERROR:  '
            'function private_name() does not exist\n'
            'Command was: GRANT ALL ON FUNCTION public._st_concavehull(geom public.geometry) '
            'TO private_role;\n'
        )
        self.assertEqual({'phase': 'post-data/acl', 'classification': 'undefined_function',
                          'object': '_st_concavehull(geometry)'}, actual)

    def test_first_error_after_many_verbose_entries_is_retained(self):
        actual = self.summarize(
            'pg_restore: processing data for a private table\n' * 700
            + 'pg_restore: executing ACL "public.FUNCTION _st_concavehull(geom public.geometry)"\n'
            'pg_restore: error: could not execute query: ERROR:  '
            'function public._st_concavehull(public.geometry) does not exist\n'
        )
        self.assertEqual({'phase': 'post-data/acl', 'classification': 'undefined_function',
                          'object': '_st_concavehull(geometry)'}, actual)

    def test_nonallowlisted_context_never_echoes_sql_identifiers_or_values(self):
        actual = self.summarize(
            'WARNING: collation version mismatch\n'
            'pg_restore: from TOC entry 90; 0 992 TABLE DATA xyz somesecret role\n'
            'pg_restore: error: COPY failed for table "somesecret": '
            'ERROR:  duplicate key value violates unique constraint "private_name"\n'
            'DETAIL: Key (card)=(4111999911112222) already exists.\n'
        )
        self.assertEqual({'phase': 'data/copy', 'classification': 'unique_violation',
                          'toc_entry': 90}, actual)

    def test_docker_or_unknown_stderr_is_never_returned(self):
        self.assertEqual({'phase': 'pg_restore', 'classification': 'unclassified_pg_restore_exit'},
                         self.summarize('Error response from daemon: secret\n'))
        self.assertEqual({'phase': 'pg_restore', 'classification': 'unclassified_pg_restore_exit'},
                         self.summarize('x' * 9000))

    def test_matrix_unapproved_identity_uses_verified_dump_token(self):
        db = {'name': 'name_that_must_not_appear', 'file': 'db-0011.dump'}
        self.assertEqual('db-0011', diagnostic.db_token('postgres', db))

    def test_default_stderr_stays_discarded_and_override_preserves_strict_flags(self):
        target = recovery.Cluster('fixture', 'postgres', '/private')
        with tempfile.TemporaryDirectory() as temporary, \
                mock.patch.object(recovery.capacity, 'run') as command:
            dump = Path(temporary) / 'db-0001.dump'
            dump.write_bytes(b'fixture')
            command.return_value = subprocess.CompletedProcess([], 1)
            with self.assertRaisesRegex(recovery.RestoreError, 'exit 1, dump db-0001.dump'):
                target.restore(dump)
            self.assertEqual(subprocess.DEVNULL, command.call_args.kwargs['stderr'])
            with tempfile.TemporaryFile(dir=temporary) as errors:
                with self.assertRaises(recovery.RestoreError) as failure:
                    target.restore(dump, stderr=errors)
                self.assertEqual(1, failure.exception.returncode)
                self.assertIs(errors, command.call_args.kwargs['stderr'])
            self.assertIn('--exit-on-error', command.call_args.args[0])
            self.assertIn('--create', command.call_args.args[0])


class RehearsalTests(unittest.TestCase):
    def test_toc_reconciliation_counts_known_function_signatures_without_filtering_dump(self):
        target = recovery.Cluster('fixture', 'postgres', '/private')
        listing = (
            b'12; 0 0 ACL public FUNCTION _st_concavehull(public.geometry) private_role\n'
            b'13; 1255 124 FUNCTION public st_hasz(geometry) private_role\n'
            b'14; 0 0 ACL public FUNCTION st_hasz(geometry) private_role\n'
            b'15; 1255 457 FUNCTION public st_private(geometry) private_role\n'
        )
        with tempfile.TemporaryDirectory() as temporary, \
                mock.patch.object(recovery.capacity, 'run') as command:
            dump = Path(temporary) / 'db-0001.dump'
            dump.write_bytes(b'unchanged')
            command.return_value = subprocess.CompletedProcess([], 0, listing)
            self.assertEqual({
                'obsolete_acl': ['_st_concavehull(geometry)'],
                'conflicting_function': ['st_hasz(geometry)'],
                'acl_on_conflicting_signature': ['st_hasz(geometry)'],
            }, rehearsal.toc_matches(target, dump))
            self.assertEqual('--list', command.call_args.args[0][-1])
            self.assertEqual(b'unchanged', dump.read_bytes())

    def test_upgrade_error_is_classified_without_publishing_psql_details(self):
        target = recovery.Cluster('fixture', 'postgres', '/private')
        with tempfile.TemporaryDirectory() as temporary, \
                mock.patch.object(recovery.capacity, 'run') as command:
            def failed(*_, **kwargs):
                kwargs['stderr'].write(
                    b'NOTICE: ignore private setup\n'
                    b'ERROR:  function "st_hasz" is not a member of extension "postgis"\n'
                    b'CONTEXT:  hidden SQL and application values\n'
                )
                return subprocess.CompletedProcess([], 3)
            command.side_effect = failed
            self.assertEqual({'classification': 'extension_membership_conflict',
                              'object': 'st_hasz', 'exit_status': 3},
                             rehearsal.alter_extension(target, 'fixture', 'postgis', Path(temporary)))

    def test_topology_configuration_sequence_has_a_separate_state_probe(self):
        query = mock.Mock(return_value=[1, 'synthetic-digest'])
        self.assertEqual([1, 'synthetic-digest'], rehearsal.table_signal(query, 'topology', 'sequence', 'S'))
        statement = query.call_args.args[0]
        self.assertIn('last_value,is_called', statement)
        self.assertIn('"topology"."sequence"', statement)

    def test_privilege_delta_records_removed_grants_and_changed_surviving_grants(self):
        before = [['routine', 'retired', 'owner', ['grantee=X/owner'], 'f'],
                  ['routine', 'replacement', 'owner', ['grantee=X/owner'], 'f']]
        after = [['routine', 'replacement', 'other_owner', None, 'f']]
        self.assertEqual({'owners_changed': 1, 'acl_changed_on_surviving_objects': 1,
                          'removed_objects_with_explicit_acl': 1},
                         rehearsal.privilege_delta(before, after))

    def test_known_signatures_have_extension_membership_and_exact_argument_types(self):
        rows = [['lockrow', 'text, text, text, timestamp without time zone', 'postgis', True, 2],
                ['st_hasz', 'public.geometry', None, False, 1],
                ['st_hasz', 'integer', None, False, 0],
                ['private_routine', 'integer', None, False, 0]]
        self.assertEqual({
            'lockrow(text,text,text,timestamp)': {'owner_extension': 'postgis', 'explicit_acl': True,
                                                   'direct_nonmember_dependents': 2},
            'st_hasz(geometry)': {'owner_extension': 'standalone', 'explicit_acl': False,
                                  'direct_nonmember_dependents': 1},
        }, rehearsal.function_summary(lambda _: rows))


class FocusTests(unittest.TestCase):
    def test_index_collation_probe_distinguishes_index_keys_and_collation_clauses(self):
        before = 'CREATE INDEX ix ON private_table (a COLLATE "C")'
        after = 'CREATE INDEX ix ON private_table (a COLLATE "C" DESC)'
        self.assertEqual({'parse_status': 'PASS', 'changed_fields': ['indexParams'],
                          'other_changed_fields': 0, 'explicit_collation_clauses_match': True},
                         focus.compare_index_definition(before, after))
        different = focus.compare_index_definition(before, after.replace('"C"', '"POSIX"'))
        self.assertFalse(different['explicit_collation_clauses_match'])

    def test_database_metadata_default_is_proven_without_grant_values_in_summary(self):
        target = recovery.Cluster('fixture', 'postgres')
        before = ['owner', False, True, -1, 'UTF8', 'C', 'C', 'c', None, 'pg_default', ['=Tc/owner']]
        after = [*before[:-1], None]
        with mock.patch.object(focus, 'query_json', side_effect=[
            {'private_database': after}, ['owner', True, before[-1]]
        ]):
            self.assertEqual({'changed_fields': ['acl'], 'acl': 'captured_default_equals_target_catalog_null'},
                             focus.database_difference(target, 'private_database', before))

    def test_routine_default_and_missing_nondefault_grants_remain_distinguishable(self):
        left = [['routine', 'private_1(geometry)', 'owner', ['=X/owner'], 'f'],
                ['routine', 'private_2(geometry)', 'owner', ['other=X/owner'], 'f']]
        right = [[*row[:3], None, row[4]] for row in left]
        proof = {row[1]: ['owner', True, ['=X/owner'], 'postgis'] for row in right}
        with mock.patch.object(focus, 'routine_acl_defaults', return_value=proof):
            self.assertEqual({
                'changed_object_fields': {'routine/acl': 2},
                'explanations': {'routine_captured_default_equals_target_catalog_null/postgis': 1,
                                 'routine_explicit_acl_missing_in_restored_catalog/postgis': 1},
            }, focus.object_explanation(None, left, right, 16))


if __name__ == '__main__':
    unittest.main()
