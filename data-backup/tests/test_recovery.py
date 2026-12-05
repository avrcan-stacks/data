import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import recovery


class RecoveryTests(unittest.TestCase):
    def test_tablespace_mapping_never_replays_source_path(self):
        source = """CREATE TABLESPACE "weird name" OWNER "a""b" LOCATION '/source/it''s private';
GRANT CREATE ON TABLESPACE "weird name" TO reader;
"""
        sql, mapping = recovery.tablespace_sql(source, {'weird name': {'path': "/source/it's private"}})
        self.assertNotIn('/source/', sql)
        self.assertIn('GRANT CREATE', sql)
        self.assertEqual({'weird name': '/tmp/recovery-space-0000'}, mapping)
        with self.assertRaises(recovery.RecoveryError):
            recovery.tablespace_sql(source, {})

    def test_archive_id_mismatch_stops_before_extraction(self):
        with mock.patch.object(recovery.offsite, 'repository_id', return_value='repo'), \
             mock.patch.object(recovery.offsite, 'bound', side_effect=recovery.offsite.OffsiteError('verified archive ID changed')) as bound, \
             mock.patch.object(recovery, 'restore_cluster') as restore:
            with self.assertRaisesRegex(recovery.offsite.OffsiteError, 'ID changed'):
                recovery.recover({'archive': 'data-daily-20250101T000000Z', 'archive_id': 'verified',
                                  'repository_id': 'repo', 'restore_peak_bytes': 0,
                                  'uncompressed_archive_bytes': 0}, Path('/tmp'), '/fixture', 'repo', {})
            self.assertEqual('verified', bound.call_args.args[-1])
            restore.assert_not_called()

    def test_failed_restore_container_is_removed_by_id(self):
        ident = '0' * 64
        inspect = [{'HostConfig': {'NetworkMode': 'none', 'Privileged': False,
                                   'PortBindings': {}, 'Binds': []}, 'Mounts': []}]
        with mock.patch.object(recovery, 'docker', side_effect=[
                ident.encode(), json.dumps(inspect).encode(), b'', b'', b'']) as command:
            with self.assertRaisesRegex(recovery.RecoveryError, 'injected restore failure'):
                with recovery.isolated('sha256:' + ident, 'postgres'):
                    raise recovery.RecoveryError('injected restore failure')
            command.assert_called_with('rm', '-f', '-v', ident)

    def test_cleanup_error_reports_without_hiding_original_failure(self):
        ident = '0' * 64
        inspect = [{'HostConfig': {'NetworkMode': 'none', 'Privileged': False,
                                   'PortBindings': {}, 'Binds': []}, 'Mounts': []}]
        with mock.patch.object(recovery, 'docker', side_effect=[
                ident.encode(), json.dumps(inspect).encode(), b'', b'']), \
             mock.patch.object(recovery, 'remove_container', side_effect=recovery.RecoveryError('daemon unavailable')), \
             contextlib.redirect_stderr(io.StringIO()) as errors:
            with self.assertRaisesRegex(recovery.RecoveryError, 'injected restore failure'):
                with recovery.isolated('sha256:' + ident, 'postgres'):
                    raise recovery.RecoveryError('injected restore failure')
        self.assertIn('recovery cleanup failed', errors.getvalue())
        self.assertIn('daemon unavailable', errors.getvalue())
