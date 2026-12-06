from contextlib import contextmanager
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capture
import evidence
import evidence_v2
import postgis_ownership


@contextmanager
def snapshot(container, database, *, semantic=True):
    yield 'mock-snapshot', lambda statement: discovery(container, database, statement)


def discovery(container, database, query):
    major = dict(capture.CLUSTERS)[container]
    if query.endswith(evidence_v2.DRIFT):
        return 'synthetic schema witness'
    if query == postgis_ownership.SCOPE:
        return [[], [], 'synthetic member graph']
    if query == evidence_v2.CATALOG:
        return {'version': major * 10000, 'machine': 'synthetic on x86_64-linux',
                'database': ['UTF8', 'c', 'C', 'C', None, None, None, None],
                **{key: [] for key in ('types', 'relations', 'operators', 'functions', 'opclasses',
                                       'opfamilies', 'collations', 'columns', 'enums', 'casts',
                                       'subjects', 'dependencies', 'inheritance', 'namespaces', 'partitions')}}
    if query == capture.EXTENSIONS:
        return [{'name': 'plpgsql', 'version': '1.0', 'schema': 'pg_catalog'}]
    if query in (evidence.OBJECTS, evidence.OBJECTS_V2, evidence.SAMPLE_SQL):
        return []
    if query != capture.DISCOVERY:
        return {}
    return {'server_version_num': major * 10000, 'databases': [
        {'name': 'template0', 'allow_connections': False, 'is_template': True, 'size': 1},
        {'name': 'postgres', 'allow_connections': True, 'is_template': False, 'size': 1},
        {'name': 'test weird / db', 'allow_connections': True, 'is_template': False, 'size': 1}], 'tablespaces': []}


def docker(container, script, *args, stdout=None, stdin=None, **_kwargs):
    if '--version' in script:
        return ('tool ' + str(dict(capture.CLUSTERS)[container]) + '.1').encode()
    if stdout is not None:
        stdout.write(b'synthetic backup content')
        return None
    if stdin is not None:
        if not stdin.read():
            raise capture.CaptureError('empty')
        return b'listing'
    raise AssertionError(script)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'staging'
        self.sql = mock.patch.object(capture, 'sql', side_effect=discovery)
        self.exec = mock.patch.object(capture, 'docker', side_effect=docker)
        patch = mock.patch.object(capture, 'snapshot', snapshot)
        patch.start()
        self.addCleanup(patch.stop)
        self.sql.start()
        self.exec.start()
        self.addCleanup(self.sql.stop)
        self.addCleanup(self.exec.stop)

    def test_capture_and_manifest(self):
        stage = capture.capture(self.root, 0)
        capture.verify(stage)
        self.assertTrue((stage / 'CAPTURE_COMPLETE').is_file())
        inventory = json.loads((stage / 'inventory.json').read_text())
        self.assertEqual(len(inventory), 3)
        self.assertEqual(inventory['postgis']['excluded'][0]['name'], 'template0')
        self.assertEqual(inventory['postgis']['databases'][2]['name'], 'test weird / db')
        (stage / 'postgis' / 'db-0000.dump').write_bytes(b'tampered')
        with self.assertRaises(capture.CaptureError):
            capture.verify(stage)

    def test_failure_retains_partial_without_marker(self):
        def fail(container, script, *args, **kwargs):
            if 'pg_dump -U' in script:
                raise capture.CaptureError('injected dump error')
            return docker(container, script, *args, **kwargs)
        with mock.patch.object(capture, 'docker', side_effect=fail):
            with self.assertRaises(capture.CaptureError):
                capture.capture(self.root, 0)
        stages = list(self.root.iterdir())
        self.assertEqual(len(stages), 1)
        self.assertFalse((stages[0] / 'CAPTURE_COMPLETE').exists())

    def test_unconnectable_database_fails_closed(self):
        def bad(container, database, query):
            result = discovery(container, database, query)
            if query == capture.DISCOVERY:
                result['databases'][2]['allow_connections'] = False
            return result
        with mock.patch.object(capture, 'sql', side_effect=bad):
            with self.assertRaises(capture.CaptureError):
                capture.capture(self.root, 0)

    def test_insufficient_capacity(self):
        with self.assertRaises(capture.CaptureError):
            capture.capture(self.root, 10**30)
        self.assertFalse(any(self.root.rglob('CAPTURE_COMPLETE')))

    def test_role_or_database_identity_change_invalidates_stage(self):
        calls = {}
        def changed(container, database, query):
            if query == evidence.RECONCILE:
                index = calls.get(container, 0)
                calls[container] = index + 1
                return f'catalog signature {index}'
            return discovery(container, database, query)
        with mock.patch.object(capture, 'sql', side_effect=changed):
            with self.assertRaisesRegex(capture.InventoryDrift, 'inventory changed'):
                capture.capture(self.root, 0)
        self.assertFalse(any(self.root.rglob('CAPTURE_COMPLETE')))
        self.assertTrue(any(self.root.rglob('*.dump')))

    def test_version_mismatch(self):
        with mock.patch.object(capture, 'docker', return_value=b'pg_dump 14.0'):
            with self.assertRaises(capture.CaptureError):
                capture.capture(self.root, 0)

    def test_symlink_rejected(self):
        stage = capture.capture(self.root, 0)
        (stage / 'linked').symlink_to(stage / 'inventory.json')
        with self.assertRaises(capture.CaptureError):
            capture.verify(stage)

if __name__ == '__main__':
    unittest.main()
