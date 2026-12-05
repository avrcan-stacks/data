#!/usr/bin/env python3
"""Measure strict recovery of each pinned DATA-BACKUP-03 dump in a fresh target."""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import sys
import tempfile
import time

import backup
import capacity
import capture
import evidence
import evidence_diff
import recovery
from postgis_diagnostic_prepare import (ARCHIVE_ID, CLUSTERS, LOCK, MANIFEST, check,
                                        private_file, settings, verified_inventory)

KNOWN_DATABASES = {
    ('postgres', 'autotramita_dev'), ('postgres', 'mozzart_db'), ('postgis', 'farma_db'),
    ('postgis', 'mozzart_db'), ('postgis', 'postgres'), ('postgis', 'template_postgis'),
    ('immich-db', 'immich_failed_20261115t150714z_'),
}
POSTGIS = ('postgis', 'postgis_topology', 'postgis_tiger_geocoder')
MISMATCHED = {'farma_db', 'mozzart_db', 'postgres', 'template_postgis'}
OLD_IMAGE = 'sha256:151cbe7cad8075191571b825f9eb1af95726860325ca7112d7a71b13e981bc39'

# These fixed identities come from the historical PostGIS exception list. No
# identifier text is copied from a PostgreSQL error or TOC descriptor.
OBSOLETE = {
    '_st_concavehull(geometry)', 'addauth(text)', 'checkauth(text,text)',
    'checkauth(text,text,text)', 'checkauthtrigger()', 'disablelongtransactions()',
    'enablelongtransactions()', 'gettransactionid()', 'lockrow(text,text,text)',
    'lockrow(text,text,text,text)', 'lockrow(text,text,text,timestamp)',
    'lockrow(text,text,text,text,timestamp)', 'longtransactionsenabled()',
    'unlockrows(text)', 'st_asgeojson(record,text,integer,boolean)',
}
CONFLICTING = {'st_asgeojson(record,text,integer,boolean,text)',
               'st_hasm(geometry)', 'st_hasz(geometry)'}
OBJECTS = OBSOLETE | CONFLICTING
OBJECT_NAMES = {signature.partition('(')[0] for signature in OBJECTS}
KNOWN_ARGUMENT = re.compile(
    r'(?:(?:[a-z_][a-z0-9_]*|"[^"]+")\s+)?(?:(?:pg_catalog|public)\.)?'
    r'(record|text|integer|boolean|geometry|timestamp(?: without time zone)?)'
)
SAFE_EXTENSIONS = set(POSTGIS) | {'plpgsql', 'fuzzystrmatch', 'pg_cron', 'vector', 'vchord', 'pg_trgm',
                                 'uuid-ossp', 'unaccent', 'pgcrypto', 'btree_gist', 'earthdistance'}
VERSION = re.compile(r'[0-9]{1,3}(?:\.[0-9]{1,3}){0,3}')
TOC = re.compile(r'pg_restore: from TOC entry (\d{1,9}); \d+ \d+ (.*)')
RESTORE_KINDS = {
    'ACL': 'post-data/acl', 'DEFAULT ACL': 'post-data/acl', 'TABLE DATA': 'data/copy',
    'MATERIALIZED VIEW DATA': 'post-data/materialized-view', 'SEQUENCE SET': 'data/sequence',
    'EXTENSION': 'pre-data/extension', 'FUNCTION': 'pre-data/function',
    'PROCEDURE': 'pre-data/procedure', 'TABLE': 'pre-data/table',
    'INDEX': 'post-data/index', 'FK CONSTRAINT': 'post-data/foreign-key',
    'CONSTRAINT': 'post-data/constraint', 'TRIGGER': 'post-data/trigger',
    'DATABASE': 'database/create', 'DATABASE PROPERTIES': 'database/properties',
    'SCHEMA': 'pre-data/schema', 'POLICY': 'post-data/policy', 'SUBSCRIPTION': 'post-data/subscription',
    'COMMENT': 'object/comment',
}
KINDS = sorted(RESTORE_KINDS, key=len, reverse=True)
ERRORS = (
    (re.compile(r'^function .+ already exists with same argument types'), 'duplicate_function'),
    (re.compile(r'^function .+ does not exist'), 'undefined_function'),
    (re.compile(r'^extension .+ (?:is not available|has no installation script)'), 'extension_unavailable'),
    (re.compile(r'^extension .+ has no update path'), 'extension_upgrade_path_unavailable'),
    (re.compile(r'^.+ is not a member of extension '), 'extension_membership_conflict'),
    (re.compile(r'^cannot drop .+ because other objects depend on it'), 'dependent_objects'),
    (re.compile(r'^cannot change (?:return type|name of input parameter)'), 'incompatible_function_signature'),
    (re.compile(r'^could not access file '), 'library_unavailable'),
    (re.compile(r'^.*collation.*(?:not exist|not match|mismatch|invalid|not supported)', re.I), 'collation_error'),
    (re.compile(r'^duplicate key value violates unique constraint'), 'unique_violation'),
    (re.compile(r'^.*violates (?:foreign key|check|not-null) constraint'), 'constraint_violation'),
    (re.compile(r'^role .+ does not exist'), 'undefined_role'),
    (re.compile(r'^relation .+ does not exist'), 'undefined_relation'),
    (re.compile(r'^type .+ does not exist'), 'undefined_type'),
    (re.compile(r'^permission denied'), 'permission_denied'),
    (re.compile(r'^.*(?:No space left on device|Disk quota exceeded)'), 'storage_error'),
)


def safe_version(value):
    return value if isinstance(value, str) and VERSION.fullmatch(value) else None


def db_token(cluster, db):
    return db['name'] if (cluster, db['name']) in KNOWN_DATABASES else db['file'].removesuffix('.dump')


def historical_object(text):
    match = re.search(r'(?:^|[ ."])([a-z_]+)\(([^()]*)\)', text)
    if not match:
        match = re.match(r'^function "([a-z_]+)" ', text)
        return match[1] if match and match[1] in OBJECT_NAMES else None
    arguments = []
    for arg in match[2].split(',') if match[2] else []:
        known = KNOWN_ARGUMENT.fullmatch(arg.strip())
        if not known:
            return None
        arguments.append(known[1].replace('timestamp without time zone', 'timestamp'))
    candidate = f'{match[1]}({",".join(arguments)})'
    return candidate if candidate in OBJECTS else None


def postgres_error(reason):
    return next((label for pattern, label in ERRORS if pattern.match(reason)), 'other_postgresql_error')


def stderr_summary(stream):
    """Read only the first pg_restore error header and its preceding TOC context."""
    detail = {'phase': 'pg_restore', 'classification': 'unclassified_pg_restore_exit'}
    descriptor = ''
    stream.seek(0)
    for _ in range(16_384):
        raw = stream.readline(8193)
        if not raw or len(raw) > 8192 or stream.tell() > 2 * 1024**2:
            break
        line = raw.decode('utf-8', errors='replace').rstrip('\r\n')
        toc = TOC.fullmatch(line)
        progress = next((line.removeprefix(prefix) for prefix in
                         ('pg_restore: creating ', 'pg_restore: executing ') if line.startswith(prefix)), '')
        if toc or progress:
            descriptor = toc[2] if toc else progress
            if toc:
                detail['toc_entry'] = int(toc[1])
            kind = next((kind for kind in KINDS if descriptor.startswith(kind + ' ')), None)
            if kind:
                detail['phase'] = RESTORE_KINDS[kind]
        if not line.startswith('pg_restore: error: '):
            continue
        reason = line.removeprefix('pg_restore: error: ')
        marker = re.match(r'^(?:could not execute query|COPY failed for table "[^"\n]*"): ERROR:\s*(.*)$',
                          reason)
        if marker:
            reason = marker[1]
            detail['classification'] = postgres_error(reason)
            if detail['phase'] == 'pg_restore' and detail['classification'] == 'duplicate_function':
                detail['phase'] = 'pre-data/function'
        elif reason.startswith(('connection to server', 'could not connect to database')):
            detail['classification'] = 'database_connection_error'
        elif reason.startswith(('unsupported version', 'did not find magic string', 'input file is too short')):
            detail['classification'] = 'dump_format_error'
        else:
            detail['classification'] = 'other_pg_restore_error'
        obj = historical_object(reason)
        if obj not in OBJECTS:
            obj = historical_object(descriptor) or obj
        # Read a bounded number of subsequent lines to identify the failed
        # command, since --exit-on-error can omit the TOC diagnostic.
        for _ in range(8):
            follow = stream.readline(8193)
            if not follow or len(follow) > 8192 or follow.startswith(b'pg_restore: error:'):
                break
            if not follow.startswith(b'Command was: '):
                continue
            command = follow[13:].decode('utf-8', errors='replace')
            if re.match(r'^CREATE (?:OR REPLACE )?FUNCTION ', command):
                detail['phase'] = 'pre-data/function'
                obj = historical_object(command) or obj
            elif re.match(r'^(?:GRANT|REVOKE) [A-Z ,]+ ON (?:FUNCTION|PROCEDURE) ', command):
                detail['phase'] = 'post-data/acl'
                obj = historical_object(command) or obj
            break
        if obj:
            detail['object'] = obj
        return detail
    return detail


def query_json(target, database, statement):
    prefix = ('BEGIN READ ONLY; SET LOCAL search_path=pg_catalog; '
              'SET LOCAL standard_conforming_strings=on; ')
    return json.loads(target.query(database, prefix + statement))


def extension_compatibility(target, db):
    available = query_json(target, target.maintenance, """
        SELECT coalesce(jsonb_object_agg(name, default_version), '{}')::text
        FROM pg_available_extensions
    """)
    mismatches = []
    for ext in db['extensions']:
        version = available.get(ext['name'])
        if version != ext['version']:
            mismatches.append({'extension': ext['name'] if ext['name'] in SAFE_EXTENSIONS else 'other',
                               'captured': safe_version(ext['version']), 'default': safe_version(version)})
    return mismatches


def summarize_difference(expected, actual):
    return [{key: value for key, value in section.items() if key != 'details'}
            for section in evidence_diff.database(expected, actual)]


def compare_evidence(target, path, metadata, major, db, row, is_cron):
    name = db['name']
    query = lambda statement: query_json(target, name, statement)
    expected_extensions = db['extensions']
    actual_extensions = query(capture.EXTENSIONS)
    failures = []
    row['extensions_installed_match'] = expected_extensions == actual_extensions
    if not row['extensions_installed_match']:
        failures.append('extension_evidence_mismatch')
    def on_mismatch(_target, _cluster, _major, _db, actual):
        row['evidence_differences'] = summarize_difference(db['evidence'], actual)
    try:
        recovery.compare_database_evidence(target, path.name, major, db,
            evidence.database(query, expected_extensions), 'schema, object ACLs and data', on_mismatch)
    except recovery.RecoveryError:
        failures.append('database_evidence_mismatch' if 'evidence_differences' in row else 'evidence_probe_failed')
    if target.query(target.maintenance, 'SELECT NOT EXISTS (SELECT FROM pg_subscription WHERE subenabled)').strip() != b't':
        failures.append('subscription_enabled')
    if is_cron:
        time.sleep(2)
        try:
            recovery.compare_database_evidence(target, path.name, major, db,
                evidence.database(query, expected_extensions), 'cron jobs and data after scheduler check', on_mismatch)
        except recovery.RecoveryError:
            failures.append('scheduler_evidence_mismatch')
        active = target.query(name, "SELECT count(*) FROM pg_stat_activity WHERE backend_type LIKE 'pg_cron%'")
        if active.strip() != b'0':
            failures.append('cron_worker_active')
    actual = query_json(target, target.maintenance, evidence.DATABASES)
    if metadata['database_metadata'][name] != actual.get(name):
        failures.append('database_metadata_mismatch')
    return failures


def setup_failure(target, exc):
    operation = re.fullmatch(r'isolated Docker (initdb|pg_ctl|psql|createdb|mkdir) failed \(exit (\d+)\)',
                             str(exc))
    if not operation:
        if str(exc).startswith('restored roles and memberships differs'):
            return {'operation': 'roles_comparison'}
        if str(exc).startswith('restored tablespaces differs'):
            return {'operation': 'tablespace_comparison'}
        return {'operation': 'unknown_setup'}
    details = {'operation': operation[1], 'exit_status': int(operation[2])}
    if operation[1] == 'pg_ctl':
        try:
            server_log = target.execute('head', '-c', '16384', '/tmp/recovery-server.log').decode(errors='replace')
        except recovery.RecoveryError:
            return details
        if re.search(r'(?:FATAL|ERROR):.*(?:could not access file|could not load library)', server_log):
            details['reason'] = 'preload_library_unavailable'
        elif re.search(r'(?:FATAL|ERROR):.*(?:configuration parameter|outside the valid range)', server_log):
            details['reason'] = 'server_setting_rejected'
        else:
            details['reason'] = 'unclassified_startup_error'
        details['preload_mentions'] = sorted(ext for ext in ('pg_cron', 'vchord') if ext in server_log)
    return details


def target_result(path, metadata, major, image, scratch, reserve, db, state, *, inspect_restored=None, verbose=False, database_preload=False):
    row = {'cluster': path.name, 'database': db_token(path.name, db), 'dump': db['file'],
           'source_version_num': metadata['server_version_num'], 'strict': 'NOT TESTED',
           'evidence': 'NOT TESTED', 'extension_defaults': 'NOT TESTED'}
    cron_names, preload = recovery.scheduler_settings(recovery.database_inventory(metadata))
    if database_preload:
        cron_names, preload = recovery.scheduler_settings([db])
    is_cron = db['name'] in cron_names
    cron_db = db['name'] if is_cron else next(iter(sorted(cron_names)), None)
    phase = 'isolated_setup'
    started = time.monotonic()
    target = None
    try:
        capacity.require(reserve, (scratch, 2 * db['size'] + capacity.GIB))
        with recovery.managed_storage(scratch) as storage:
            with recovery.isolated(image, metadata['roles']['bootstrap'], storage, reserve) as target:
                try:
                    row['target_version_num'] = recovery.prepare_target(target, path, metadata, major, cron_db, preload)
                except recovery.RecoveryError as exc:
                    row['setup'] = setup_failure(target, exc)
                    raise
                phase = 'extension_preflight'
                row['extension_defaults'] = extension_compatibility(target, db)
                phase = 'pg_restore'
                # An anonymous owner-only file keeps diagnostic bytes out of tool, journal and
                # exception output even if Docker, PostgreSQL, or the classifier fails.
                with tempfile.TemporaryFile(dir=state) as errors:
                    try:
                        target.restore(path / db['file'], stderr=errors, verbose=verbose)
                    except recovery.RestoreError as exc:
                        row.update(stderr_summary(errors), strict='FAIL', exit_status=exc.returncode)
                        return row
                row.update(strict='PASS', exit_status=0)
                phase = 'evidence'
                failures = compare_evidence(target, path, metadata, major, db, row, is_cron)
                row.update(evidence='FAIL' if failures else 'PASS', failures=failures)
                if inspect_restored is not None:
                    phase = 'rehearsal'
                    row['rehearsal'] = inspect_restored(target, db)
                phase = 'isolated_cleanup'
    except capacity.CapacityError:
        row.update(phase=phase, classification='capacity_stop')
        raise
    except (recovery.RecoveryError, OSError, ValueError, KeyError) as exc:
        # Never pass an exception string to progress or state output.
        if type(exc).__name__ == 'RecoveryError' and str(exc) == 'recovery interrupted':
            raise
        row.update(phase=phase, classification='diagnostic_probe_failed', error_type=type(exc).__name__)
        if phase == 'isolated_setup' and target is None:
            row['setup'] = setup_failure(target, exc)
        if phase == 'evidence':
            row['evidence'] = 'FAIL'
        if phase == 'isolated_cleanup' or any(scratch.glob('data-recovery-db-*')):
            raise recovery.RecoveryError('diagnostic target cleanup requires inspection') from None
    finally:
        row['seconds'] = round(time.monotonic() - started, 2)
    return row


def survey(root, inventory, scratch, state, reserve, images, *, version_matched=False, inspect_restored=None, database_preload=False):
    filename = 'survey.jsonl'
    if version_matched:
        filename = 'version-matched-db-preload.jsonl' if database_preload else 'version-matched.jsonl'
    output = state / filename
    done = {}
    if output.exists():
        for line in output.read_text().splitlines():
            item = json.loads(line)
            done[item['cluster'], item['dump']] = item
    for cluster, major in CLUSTERS.items():
        metadata = inventory[cluster]
        for db in recovery.database_inventory(metadata):
            if version_matched and (cluster != 'postgis' or db['name'] not in MISMATCHED):
                continue
            if (cluster, db['file']) in done:
                continue
            print(f'start {cluster} PG{major} {db_token(cluster, db)} {db["file"]}', flush=True)
            image = OLD_IMAGE if version_matched else images[cluster]
            row = target_result(root / cluster, metadata, major, image, scratch, reserve, db, state,
                                inspect_restored=inspect_restored, database_preload=database_preload)
            with output.open('a') as log:
                log.write(json.dumps(row, sort_keys=True) + '\n')
                log.flush()
                os.fsync(log.fileno())
            print(json.dumps(row, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scratch', required=True, type=Path)
    parser.add_argument('--state', required=True, type=Path)
    parser.add_argument('--mode', choices=('survey', 'version-matched', 'source-catalog', 'archived-toc', 'focus', 'restore-errors',
                                                 'collation-evidence'), default='survey')
    parser.add_argument('--db-preload', action='store_true', help='load only this rehearsal database’s schedulers')
    args = parser.parse_args()
    os.umask(0o077)
    for path in (args.scratch, args.state):
        backup.private_directory(path)
    try:
        check(os.geteuid() == 0 and LOCK.is_file(), 'root and the production shared lock are required')
        with backup.shared_lock(LOCK):
            root = args.scratch / 'archive'
            proof = json.loads(private_file(args.state / 'prepared.json'))
            check(proof == {'archive_id': ARCHIVE_ID, 'manifest': MANIFEST}, 'invalid extraction proof')
            inventory = verified_inventory(root)
            values, reserve = settings()
            images = recovery.IMAGES
            if 'DATA_BACKUP_RECOVERY_IMAGES' in values:
                images = json.loads(private_file(Path(values['DATA_BACKUP_RECOVERY_IMAGES'])))
            check(set(images) == set(CLUSTERS), 'wrong recovery image mapping')
            check(not args.db_preload or args.mode == 'version-matched', 'database preloads are rehearsal-only')
            if args.mode == 'version-matched':
                from postgis_diagnostic_rehearsal import inspect_matched
                def rehearse(target, db):
                    return inspect_matched(target, db, args.scratch, args.state, images['postgis'])
                survey(root, inventory, args.scratch, args.state, reserve, images,
                       version_matched=True, inspect_restored=rehearse, database_preload=args.db_preload)
            elif args.mode in ('source-catalog', 'archived-toc'):
                from postgis_diagnostic_rehearsal import current_image_probe, source_probe
                if args.mode == 'source-catalog':
                    source_probe(inventory, args.state)
                current_image_probe(root, inventory, args.scratch, args.state, reserve, images['postgis'])
            elif args.mode in ('focus', 'restore-errors', 'collation-evidence'):
                from postgis_diagnostic_focus import focus
                focus(root, inventory, args.scratch, args.state, reserve, images,
                      restore_errors_only=args.mode == 'restore-errors',
                      collation_only=args.mode == 'collation-evidence')
            else:
                survey(root, inventory, args.scratch, args.state, reserve, images)
    except Exception as exc:
        print(f'diagnostic stopped ({type(exc).__name__})', file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == '__main__':
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, recovery.terminate)
    raise SystemExit(main())
