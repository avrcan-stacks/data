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


class RecoveryGroupTests(unittest.TestCase):
    """R3: a root verifier must not grant the container supplementary group 0."""

    def test_root_scratch_is_handed_to_unprivileged_group(self):
        storage = Path('/fixture/data-recovery-db-x')
        reassigned = mock.Mock(st_gid=recovery.RECOVERY_GROUP)
        with mock.patch.object(recovery.os, 'geteuid', return_value=0), \
             mock.patch.object(recovery.os, 'chown') as chown, \
             mock.patch.object(Path, 'lstat', return_value=reassigned):
            result = recovery.container_group(storage, mock.Mock(st_gid=0))
        chown.assert_called_once_with(storage, -1, recovery.RECOVERY_GROUP, follow_symlinks=False)
        self.assertEqual(recovery.RECOVERY_GROUP, result.st_gid)
        self.assertNotEqual(0, recovery.RECOVERY_GROUP)

    def test_failed_group_reassignment_is_rejected(self):
        with mock.patch.object(recovery.os, 'geteuid', return_value=0), \
             mock.patch.object(recovery.os, 'chown'), \
             mock.patch.object(Path, 'lstat', return_value=mock.Mock(st_gid=0)):
            with self.assertRaisesRegex(recovery.RecoveryError, 'scratch group'):
                recovery.container_group(Path('/fixture/x'), mock.Mock(st_gid=0))

    def test_non_root_group_is_unchanged_and_group_zero_refused(self):
        metadata = mock.Mock(st_gid=1001)
        with mock.patch.object(recovery.os, 'chown') as chown:
            self.assertIs(metadata, recovery.container_group(Path('/fixture/x'), metadata))
            chown.assert_not_called()
            with mock.patch.object(recovery.os, 'geteuid', return_value=1001):
                with self.assertRaisesRegex(recovery.RecoveryError, 'group 0'):
                    recovery.container_group(Path('/fixture/x'), mock.Mock(st_gid=0))
            chown.assert_not_called()

    def test_container_with_group_zero_is_rejected_and_removed(self):
        ident = '0' * 64
        inspect = [{'HostConfig': {'NetworkMode': 'none', 'Privileged': False, 'PortBindings': {},
                                   'Binds': [], 'GroupAdd': ['0']}, 'Mounts': []}]
        with mock.patch.object(recovery, 'docker', side_effect=[
                ident.encode(), json.dumps(inspect).encode(), b'']) as command:
            with self.assertRaisesRegex(recovery.RecoveryError, 'not isolated'):
                with recovery.isolated('sha256:' + ident, 'postgres'):
                    self.fail('a container with supplementary group 0 was accepted')
            command.assert_called_with('rm', '-f', '-v', ident)
