#!/usr/bin/env python3
"""Verify a completed Borg backup in disposable, socket-only PostgreSQL clusters."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid

import backup
import capacity
import capture
import evidence
import evidence_diff
import evidence_compare
import evidence_v2
import offsite
import postgis_ownership
import recovery_images
from restore_errors import stderr_summary
from retention_plan import valid_daily

IMAGES = {
    'postgres': 'sha256:9762c76df6c6c2e60292d9e47efe1008a142def55691a8337bbfe0e3a1bd6a65',
    'postgis': 'sha256:33e372cc42ccaa91156d5072e48836abb2e532063dfdc79aa30e17df333a3bf0',
    'immich-db': 'sha256:f03c22cfc33cb739d7f8e05b3723b5011ee6b69bf7b3243905ddd0632938e6e3',
}

# Unprivileged group (nogroup) for root-run verifier scratch binds.
RECOVERY_GROUP = 65534


class RecoveryError(RuntimeError):
    pass


class RecoveryInterrupted(RecoveryError):
    pass


class CleanupError(RecoveryError):
    pass


class ComparisonFailure(RecoveryError):
    def __init__(self, message, category):
        super().__init__(message)
        self.category = category


class RestoreError(RecoveryError):
    def __init__(self, returncode, dump):
        self.returncode = returncode
        super().__init__(f'pg_restore failed (exit {returncode}, dump {dump.name})')


def docker(*args, stdin=None, storage=None, reserve=0):
    command = ['docker', *args]
    if storage is None:
        process = subprocess.run(command, input=stdin, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, check=False)
    else:
        process = capacity.run(command, [storage], reserve=reserve, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE,
                               stdin=subprocess.DEVNULL if stdin is None else subprocess.PIPE,
                               input_bytes=stdin)
    if process.returncode:
        # Docker/PostgreSQL diagnostics can include SQL or restored row values.
        operation = args[3 if args[1:2] == ('-i',) else 2] if args[0] == 'exec' else args[0]
        raise RecoveryError(f'isolated Docker {operation} failed (exit {process.returncode})')
    return process.stdout


def identifier(value):
    return '"' + value.replace('"', '""') + '"'


def literal(value):
    return "'" + value.replace("'", "''") + "'"


# pg_dumpall emits CREATE TABLESPACE as one statement. Reject unexpected
# serialization and never run an unrewritten LOCATION statement.
CREATE_SPACE = re.compile(
    r'''^CREATE TABLESPACE ("(?:[^"]|"")+"|[a-z_][a-z0-9_$]*) OWNER '''
    r'''("(?:[^"]|"")+"|[a-z_][a-z0-9_$]*) LOCATION ('(?:[^']|'')*');$'''
)


def tablespace_sql(source, metadata):
    mapped = {}
    output = []
    for line in source.splitlines(keepends=True):
        if line.startswith('CREATE TABLESPACE'):
            match = CREATE_SPACE.fullmatch(line.rstrip('\n'))
            if not match:
                raise RecoveryError('unsupported tablespace declaration')
            name = match[1]
            name = name[1:-1].replace('""', '"') if name.startswith('"') else name
            if name in mapped or name not in metadata or match[3] != literal(metadata[name]['path']):
                raise RecoveryError('tablespace declaration does not match inventory')
            path = f'/tmp/recovery-space-{len(mapped):04d}'
            mapped[name] = path
            line = f'CREATE TABLESPACE {match[1]} OWNER {match[2]} LOCATION {literal(path)};\n'
        output.append(line)
    if mapped.keys() != metadata.keys():
        raise RecoveryError('missing tablespace declarations')
    return ''.join(output), mapped


class Cluster:
    def __init__(self, name, bootstrap, storage=None, reserve=0):
        self.name = name
        self.bootstrap = bootstrap
        self.maintenance = 'postgres'
        self.storage = storage
        self.reserve = reserve

    def execute(self, *args, stdin=None):
        return docker('exec', *(['-i'] if stdin is not None else []), self.name, *args, stdin=stdin, storage=self.storage, reserve=self.reserve)

    def query(self, database, statement):
        return self.execute('psql', '-X', '-w', '-qAt', '-v', 'ON_ERROR_STOP=1', '-U',
                            self.bootstrap, '-d', capture.database_arg(database), '-c', statement)

    def query_script(self, database, script):
        return self.execute('psql', '-X', '-w', '-qAt', '-v', 'ON_ERROR_STOP=1', '-U',
                            self.bootstrap, '-d', capture.database_arg(database), '-f', '-', stdin=script)

    def require_managed_isolation(self):
        if (self.storage is None or not self.storage.name.startswith('data-recovery-db-')
                or not re.fullmatch(r'[a-f0-9]{64}', self.name)):
            raise RecoveryError('owner repair requires a managed recovery target')
        config, = json.loads(docker('inspect', self.name))
        host = config['HostConfig']
        binds = [(item['Source'], item['Destination']) for item in config['Mounts'] if item['Type'] == 'bind']
        if (config['Id'] != self.name or host['NetworkMode'] != 'none' or host['PortBindings']
                or host['Privileged'] or host['Binds'] or binds != [(str(self.storage), '/tmp')]
                or set(config['NetworkSettings']['Networks']) - {'none'}):
            raise RecoveryError('owner repair target isolation proof failed')

    def load(self, sql):
        self.execute('psql', '-X', '-w', '-q', '-v', 'ON_ERROR_STOP=1', '-U',
                     self.bootstrap, '-d', self.maintenance, '-f', '-', stdin=sql)

    def start(self, cron_db, preload):
        settings = {'listen_addresses': '', 'unix_socket_directories': '/tmp',
                    'max_worker_processes': '0', 'max_logical_replication_workers': '0',
                    'shared_preload_libraries': ','.join(preload), 'timezone': 'UTC',
                    'datestyle': 'ISO, YMD', 'cron.launch_active_jobs': 'off',
                    'cron.max_running_jobs': '0', 'cron.database_name': cron_db}
        options = [item for k, v in settings.items() for item in ('-c', f'{k}={v}')]
        self.execute('pg_ctl', '-D', '/tmp/recovery-pgdata', '-l', '/tmp/recovery-server.log',
                     '-w', '-t', '60', '-o', shlex.join(options), 'start')
        checks = self.query(self.maintenance, """SELECT current_setting('listen_addresses')=''
             AND current_setting('max_worker_processes')='0'
             AND current_setting('max_logical_replication_workers')='0'
             AND current_setting('cron.launch_active_jobs')='off'
             AND current_setting('cron.max_running_jobs')='0'""")
        if checks.strip() != b't':
            raise RecoveryError('scheduler isolation settings differ')

    def restore(self, dump, *, stderr=subprocess.DEVNULL, verbose=False):
        command = ['docker', 'exec', '-i', self.name, 'pg_restore', '-w', '--exit-on-error',
                   '--create', '--clean', '--if-exists', '-U', self.bootstrap, '-d', self.maintenance]
        if verbose:
            command.append('--verbose')
        with dump.open('rb') as stream:
            outcome = capacity.run(
                command,
                [self.storage], reserve=self.reserve, stdin=stream,
                stdout=subprocess.DEVNULL, stderr=stderr)
        if outcome.returncode:
            raise RestoreError(outcome.returncode, dump)


@contextmanager
def defer_interrupts():
    # Finish acquiring the container ID or cleaning up before handling a signal.
    interrupted = False

    def remember(_signal, _frame):
        nonlocal interrupted
        interrupted = True

    handlers = {}
    try:
        for sig in (signal.SIGTERM, signal.SIGINT):
            handlers[sig] = signal.signal(sig, remember)
        yield
    finally:
        for sig, handler in handlers.items():
            signal.signal(sig, handler)
    if interrupted:
        raise RecoveryInterrupted('recovery interrupted')


@contextmanager
def managed_storage(scratch, *, strict_cleanup=False):
    backup.private_directory(scratch)
    path = Path(tempfile.mkdtemp(prefix='data-recovery-db-', dir=scratch.resolve(strict=True)))
    try:
        yield path
    finally:
        original = sys.exc_info()[1]
        try:
            # Only the owning container user can remove its mode-0700 contents.
            path.rmdir()
        except OSError as exc:
            detail = f'could not remove managed recovery scratch {path} (errno {exc.errno})'
            if original is None or strict_cleanup:
                raise CleanupError(detail) from exc
            print(detail, file=sys.stderr)


def remove_container(container_id):
    try:
        docker('rm', '-f', '-v', container_id)
    except RecoveryError:
        # A stopped container can be removed normally. If it disappeared, verify
        # its absence before allowing another process to write the same bind.
        if docker('container', 'ls', '-aq', '--no-trunc', '--filter', f'id={container_id}').strip():
            raise


def container_group(storage, metadata):
    """Choose the scratch group the container joins, never granting group 0."""
    if metadata.st_gid == 0:
        if os.geteuid() != 0:
            raise RecoveryError('recovery scratch must not belong to group 0')
        # A root verifier's primary group is 0. Hand only this new, empty,
        # verified directory to an unprivileged group so the container does not
        # receive supplementary group 0. The private parent still blocks host access.
        os.chown(storage, -1, RECOVERY_GROUP, follow_symlinks=False)
        metadata = storage.lstat()
        if metadata.st_gid != RECOVERY_GROUP:
            raise RecoveryError('could not assign the recovery scratch group')
    return metadata


@contextmanager
def isolated(image, bootstrap, storage=None, reserve=0, *, strict_cleanup=False):
    if not re.fullmatch(r'sha256:[a-f0-9]{64}', image):
        raise RecoveryError('restore image must be an approved local image ID')
    nonce = uuid.uuid4().hex
    name = 'data-backup-recovery-' + nonce
    options = ['--pull=never', '--network=none', '--cap-drop=ALL',
               '--security-opt=no-new-privileges', '--user=postgres']
    if storage is not None:
        backup.private_directory(storage.parent)
        metadata = storage.lstat()
        if (storage.resolve(strict=True) != storage or not stat.S_ISDIR(metadata.st_mode)
                or metadata.st_uid != os.geteuid() or stat.S_IMODE(metadata.st_mode) != 0o700
                or not storage.name.startswith('data-recovery-db-') or any(storage.iterdir())):
            raise RecoveryError('invalid managed recovery scratch directory')
        if any(c in str(storage) for c in (':', ',', '\n', '"')):
            raise RecoveryError('unsupported disposable storage path')
        metadata = container_group(storage, metadata)
        options += ['--group-add', str(metadata.st_gid), '--mount',
                    f'type=bind,src={storage},dst=/tmp,bind-propagation=rprivate,bind-recursive=disabled']
        # The private parent controls access. The sticky bind lets postgres
        # create files through the scratch group without granting world access.
        storage.chmod(0o1770)
    container_id = None
    started = False
    try:
        with defer_interrupts():
            ident = docker('create', '--name', name, *options, '--env=PGHOST=/tmp', '--env=LC_ALL=C.UTF-8',
                           '--entrypoint=sleep', image, 'infinity').decode().strip()
            if not re.fullmatch(r'[a-f0-9]{64}', ident):
                raise RecoveryError('invalid verification container ID')
            container_id = ident
        config = json.loads(docker('inspect', container_id))[0]
        host = config['HostConfig']
        binds = [m for m in config['Mounts'] if m['Type'] == 'bind']
        expected = [] if storage is None else [(str(storage), '/tmp', 'rprivate')]
        actual = [(m['Source'], m['Destination'], m['Propagation']) for m in binds]
        if ((strict_cleanup and config.get('Image') != image)
                or actual != expected or host['NetworkMode'] != 'none' or host['Privileged'] or host['PortBindings']
                or any(m['Type'] not in ('bind', 'volume') or
                       (m['Type'] == 'volume' and not m.get('Name')) for m in config['Mounts'])
                or host['Binds']
                or {'0', 'root'} & set(host.get('GroupAdd') or [])
                or set(config.get('NetworkSettings', {}).get('Networks', {})) - {'none'}):
            raise RecoveryError('restore environment is not isolated')
        # A failed start may already have launched the container.
        started = True
        docker('start', container_id)
        instance = Cluster(container_id, bootstrap, storage, reserve)
        instance.execute('initdb', '-D', '/tmp/recovery-pgdata', '-U', instance.bootstrap,
                         '--auth-local=trust', '--auth-host=reject', '--no-instructions')
        yield instance
    finally:
        original = sys.exc_info()[1]
        if container_id is not None:
            try:
                with defer_interrupts():
                    remove_container(container_id)
                    if started and storage is not None:
                        current = storage.lstat()
                        if (current.st_dev, current.st_ino) != (metadata.st_dev, metadata.st_ino):
                            raise RecoveryError('managed recovery scratch identity changed')
                        # The writer is gone. Reuse its user and exact bind even
                        # after a crash. find unlinks symlinks without following them.
                        docker('run', '--rm', *options, '--entrypoint=find', image,
                               '-P', '/tmp', '-xdev', '-mindepth', '1', '-delete')
            except (OSError, RecoveryError) as exc:
                detail = f'recovery cleanup failed for container {container_id}: {exc}'
                if original is None or strict_cleanup:
                    # Surface the verified container identity and scratch path for cleanup,
                    # without allowing an unconfirmed cleanup to start another target.
                    raise CleanupError(detail) from exc
                print(detail, file=sys.stderr)


def compare(expected, actual, label, *, instance=None, database=None, category=None):
    if expected != actual:
        # Preserve the exact comparison. Diagnostics cannot authorize a pass.
        detail = {'instance': evidence_diff.context_name(instance),
                  'database': evidence_diff.context_name(database), 'category': category}
        try:
            if category == 'database_evidence':
                detail['differences'] = evidence_diff.database(expected, actual)
            elif category == 'extensions':
                detail['differences'] = [evidence_diff.rows(expected, actual, category)]
            else:
                detail['differences'] = [{'type': 'changed', 'count': 1}]
        except Exception:
            # Never include exception text: it may contain an evidence value.
            detail['differences'] = [{'type': 'diagnostic_unavailable', 'count': 1}]
        raise ComparisonFailure(f'restored {label} differs from captured evidence; '
                                + json.dumps(detail, sort_keys=True, ensure_ascii=True), category)


def read_catalog(target, database, statement, *, semantic=False):
    settings = (evidence_v2.SESSION if semantic else
                'SET LOCAL search_path=pg_catalog; SET LOCAL standard_conforming_strings=on; ')
    prefix = 'BEGIN READ ONLY; ' + settings
    return json.loads(target.query(database, prefix + statement))


def compare_database_metadata(target, cluster, expected, actual):
    def query(statement):
        return read_catalog(target, target.maintenance, statement)

    if expected.keys() != actual.keys() or any(
        not evidence_compare.database_metadata_equal(name, expected[name], actual[name], query)
        for name in expected
    ):
        compare(expected, actual, 'database identities, owners and ACLs',
                instance=cluster, category='database_metadata')


def compare_database_evidence(target, instance, major, db, actual, label, on_mismatch=None,
                              *, proven_definitions=None):
    def query(statement):
        return read_catalog(target, db['name'], statement)

    if evidence_compare.database_equal(db['evidence'], actual, major, query,
                                       proven_definitions=proven_definitions):
        return
    try:
        compare(db['evidence'], actual, label, instance=instance,
                database=db['name'], category='database_evidence')
    except RecoveryError:
        if on_mismatch is not None:
            try:
                on_mismatch(target, instance, major, db, actual)
            except Exception:
                # Preserve the original strict error, never callback exception values.
                pass
        if proven_definitions is None and evidence_compare.historical_semantics_missing(db['evidence'], actual, major, query):
            raise ComparisonFailure('insufficient historical semantic evidence',
                                    'insufficient_historical_semantic_evidence') from None
        raise


def database_inventory(metadata):
    databases = [d for d in metadata['databases'] if d['allow_connections']]
    names = {d['name'] for d in databases}
    if (len(names) != len(databases) or names != metadata['database_metadata'].keys()
            or any(type(db['size']) is not int or db['size'] < 0 for db in databases)):
        raise RecoveryError('incomplete database inventory')
    if {d['name'] for d in metadata['databases'] if not d['allow_connections']} != {'template0'}:
        raise RecoveryError('unsupported non-connectable database inventory')
    if {d['file'] for d in databases} != {f'db-{i:04d}.dump' for i in range(len(databases))}:
        raise RecoveryError('invalid dump inventory')
    return databases


def scheduler_settings(databases):
    cron_names = {d['name'] for d in databases if any(e['name']=='pg_cron' for e in d['extensions'])}
    extensions = {e['name'] for d in databases for e in d['extensions']}
    preload = [e for e in ('pg_cron','vchord') if e in extensions]
    return cron_names, preload


def prepare_target(target, path, metadata, major, cron_db, preload):
    bootstrap = target.bootstrap
    maintenance = 'verify_' + uuid.uuid4().hex
    target.start(cron_db or maintenance, preload)
    target.execute('createdb', '-w', '-U', target.bootstrap, maintenance)
    target.maintenance = maintenance
    version = int(json.loads(target.query(maintenance, "SELECT current_setting('server_version_num')::int")))
    if version // 10000 != major or metadata['server_version_num'] // 10000 != major:
        raise RecoveryError('PostgreSQL major version differs from configuration')
    roles_sql = (path / 'roles.sql').read_bytes()
    declaration = f'\nCREATE ROLE {identifier(bootstrap)};\n'.encode()
    if roles_sql.count(declaration) != 1:
        raise RecoveryError('missing or ambiguous bootstrap role declaration')
    target.load(roles_sql.replace(declaration, b'\n', 1))
    space_sql, mapping = tablespace_sql((path / 'tablespaces.sql').read_text(), metadata['tablespace_metadata'])
    for location in mapping.values():
        target.execute('mkdir', '-m', '700', location)
    target.load(space_sql.encode())
    verify_globals(target, path.name, metadata, mapping)
    target.query(maintenance, 'ALTER DATABASE template1 IS_TEMPLATE false')
    return version


def verify_globals(target, cluster, metadata, mapping):
    roles = read_catalog(target, target.maintenance, evidence.ROLES)
    compare(evidence.sorted_roles(metadata['roles']), evidence.sorted_roles(roles), 'roles and memberships',
            instance=cluster, category='roles')
    spaces = {name: {**info, 'path': mapping[name]} for name, info in metadata['tablespace_metadata'].items()}
    compare(spaces, read_catalog(target, target.maintenance, evidence.TABLESPACES), 'tablespaces',
            instance=cluster, category='tablespaces')


def restore_cluster(path, metadata, major, image, storage, reserve, *, on_mismatch=None):
    databases = database_inventory(metadata)
    if any('evidence_v2' in db for db in databases):
        raise RecoveryError('semantic evidence requires per-database isolated verification')
    cron_names, preload = scheduler_settings(databases)
    bootstrap = metadata['roles']['bootstrap']
    capacity.require(reserve, (storage, restore_estimate(metadata)))
    with isolated(image, bootstrap, storage, reserve) as target:
        cron_db = next(iter(sorted(cron_names)), None)
        prepare_target(target, path, metadata, major, cron_db, preload)
        maintenance = target.maintenance
        for db in databases:
            if db['name'] in cron_names and db['name'] != cron_db:
                target.execute('pg_ctl', '-D', '/tmp/recovery-pgdata', '-w', 'stop', '-m', 'fast')
                cron_db = db['name']
                target.start(cron_db, preload)
            target.restore(path / db['file'])
            dbname = db['name']
            def query(statement):
                prefix = "BEGIN READ ONLY; SET LOCAL search_path=pg_catalog; "
                return json.loads(target.query(dbname, prefix + statement))
            compare(db['extensions'], query(capture.EXTENSIONS), 'extensions', instance=path.name, database=dbname, category='extensions')
            compare_database_evidence(target, path.name, major, db, evidence.database(query, db['extensions']),
                                      'schema, object ACLs and data', on_mismatch)
        if target.query(maintenance, 'SELECT NOT EXISTS (SELECT FROM pg_subscription WHERE subenabled)').strip() != b't':
            raise RecoveryError('a restored subscription is enabled')
        if cron_names:
            # Give an immediate-interval synthetic job a chance to expose a broken guard.
            time.sleep(2)
            for db in databases:
                if db['name'] in cron_names:
                    def query(statement):
                        prefix = "BEGIN READ ONLY; SET LOCAL search_path=pg_catalog; "
                        return json.loads(target.query(db['name'], prefix + statement))
                    compare_database_evidence(target, path.name, major, db, evidence.database(query, db['extensions']),
                                              'cron jobs and data after scheduler check', on_mismatch)
                    active = target.query(db['name'], "SELECT count(*) FROM pg_stat_activity WHERE backend_type LIKE 'pg_cron%'")
                    if active.strip() != b'0':
                        raise RecoveryError('unexpected pg_cron worker')
        actual = json.loads(target.query(maintenance, evidence.DATABASES))
        actual.pop(maintenance)
        compare_database_metadata(target, path.name, metadata['database_metadata'], actual)
    return len(databases)


def restore_estimate(metadata):
    return 2 * sum(db['size'] for db in metadata['databases'] if db['allow_connections']) + capacity.GIB


def probe_image(image, platform, scratch, reserve):
    try:
        # Docker resolves the exact local ID before a recovery container is created.
        recovery_images.verify_identity(docker, image, platform)
    except RecoveryError:
        return None, 'image_unavailable'
    except recovery_images.ImageError as exc:
        return None, str(exc)
    with managed_storage(scratch, strict_cleanup=True) as storage:
        with isolated(image, 'backup_probe', storage, reserve, strict_cleanup=True) as target:
            target.start('postgres', [])
            profile = read_catalog(target, 'postgres', recovery_images.PROFILE_SQL)
            postgis = profile['extensions'].get('postgis')
            if postgis is not None and postgis[0] == '3.4.3':
                target.query('postgres', 'CREATE EXTENSION postgis WITH SCHEMA public')
                profile['legacy_postgis'] = target.query(
                    'postgres', recovery_images.legacy_postgis_contract()).strip() == b'true'
    return profile, 'PASS'


def select_image(row, db, candidates, profiles):
    try:
        expected = recovery_images.extension_inventory(db['extensions'])
    except recovery_images.ImageError as exc:
        row.update(result='FAIL', phase='image_selection', extension_compatibility='FAIL',
                   failure=str(exc))
        return None
    reasons = []
    for image in candidates:
        profile, reason = profiles[image]
        if profile is not None:
            reason = recovery_images.compatibility(profile, row['postgres_major'], expected)
        if reason == 'PASS':
            row.update(image_id=image, extension_compatibility='PASS')
            return expected
        reasons.append({'image_id': image, 'category': reason})
    row.update(result='FAIL', phase='image_selection', extension_compatibility='FAIL',
               failure='no_compatible_image', candidates=reasons)
    return None


def verify_one_database(target, path, metadata, major, db, on_mismatch):
    name = db['name']
    captured = db.get('evidence_v2')
    semantic = captured is not None
    def query(statement):
        return read_catalog(target, name, statement, semantic=semantic)

    compare(db['extensions'], query(capture.EXTENSIONS), 'extensions',
            instance=path.name, database=name, category='extensions')
    try:
        repaired = postgis_ownership.repair(
            target, name, db['evidence']['objects'], metadata, db['extensions'], query,
            objects_sql=evidence.OBJECTS_V2 if semantic else evidence.OBJECTS,
            archived_members=captured['catalog']['postgis_members'] if semantic else None)
    except RecoveryInterrupted:
        raise
    except (RecoveryError, postgis_ownership.RepairError):
        raise ComparisonFailure('cannot reconcile archived PostGIS ownership and ACLs',
                                'postgis_ownership_discrepancy') from None
    proven = None
    if semantic:
        try:
            restored = evidence_v2.collect(query)
        except RecoveryInterrupted:
            raise
        except (ValueError, RecoveryError):
            raise ComparisonFailure('restored catalog evidence unavailable',
                                    'unsupported_semantic_evidence') from None
        if restored['postgres'] != captured['postgres']:
            raise ComparisonFailure('PostgreSQL semantic evidence version differs',
                                    'unsupported_postgresql_evidence_version')
        source, current = captured['catalog'], restored['catalog']
        failure = evidence_v2.collation_failure(source, current)
        if failure is not None:
            raise ComparisonFailure('collation evidence differs', failure)
        if not evidence_v2.equivalent_catalog(source, current):
            raise ComparisonFailure('resolved catalog evidence differs', 'semantic_catalog_difference')
        proven = {(kind, r['identity'][1] if kind == 'trigger' else r['identity'])
                  for kind, group in (('constraint', 'constraints'), ('index', 'indexes'), ('trigger', 'triggers'))
                  for r in source[group] if kind != 'trigger' or r['identity'][0] == 'named'}
    compare_database_evidence(target, path.name, major, db, evidence.database(query, db['extensions'], semantic=semantic),
                              'schema, object ACLs and data', on_mismatch, proven_definitions=proven)
    if target.query(target.maintenance, 'SELECT NOT EXISTS (SELECT FROM pg_subscription WHERE subenabled)').strip() != b't':
        raise ComparisonFailure('a restored subscription is enabled', 'scheduler')
    if any(ext['name'] == 'pg_cron' for ext in db['extensions']):
        time.sleep(2)
        compare_database_evidence(target, path.name, major, db, evidence.database(query, db['extensions'], semantic=semantic),
                                  'cron jobs and data after scheduler check', on_mismatch, proven_definitions=proven)
        if target.query(name, "SELECT count(*) FROM pg_stat_activity WHERE backend_type LIKE 'pg_cron%'").strip() != b'0':
            raise ComparisonFailure('unexpected pg_cron worker', 'scheduler')
    actual = read_catalog(target, target.maintenance, evidence.DATABASES_V2 if semantic else evidence.DATABASES)
    if set(actual) != {name, 'postgres', 'template1', target.maintenance}:
        raise ComparisonFailure('unexpected databases in recovery target', 'database_metadata')
    compare_database_metadata(target, path.name, {name: metadata['database_metadata'][name]}, {name: actual[name]})
    _, mapping = tablespace_sql((path / 'tablespaces.sql').read_text(), metadata['tablespace_metadata'])
    verify_globals(target, path.name, metadata, mapping)
    return repaired


def attempt_database(path, metadata, major, db, row, expected, scratch, reserve, on_mismatch):
    row.update(result='FAIL', phase='target_setup')
    storage_created = False
    try:
        capacity.require(reserve, (scratch, 2 * db['size'] + capacity.GIB))
        cron_names, preload = scheduler_settings([db])
        with managed_storage(scratch, strict_cleanup=True) as storage:
            storage_created = True
            with isolated(row['image_id'], metadata['roles']['bootstrap'], storage, reserve,
                          strict_cleanup=True) as target:
                prepare_target(target, path, metadata, major, db['name'] if cron_names else None, preload)
                profile = read_catalog(target, target.maintenance, recovery_images.PROFILE_SQL)
                # The disposable probe verified legacy members in this exact
                # image. Check defaults again without populating this target.
                category = recovery_images.compatibility(profile, major, expected, check_legacy_contract=False)
                if category != 'PASS':
                    row.update(extension_compatibility='FAIL', phase='image_selection', failure=category)
                    return
                row['phase'] = 'pg_restore'
                with tempfile.TemporaryFile(dir=scratch) as errors:
                    try:
                        target.restore(path / db['file'], stderr=errors)
                    except RestoreError as exc:
                        detail = stderr_summary(errors)
                        row.update(pg_restore='FAIL', exit_status=exc.returncode, failure=detail.pop('classification'),
                                   diagnostic=detail)
                        return
                row.update(pg_restore='PASS', exit_status=0, phase='evidence')
                if verify_one_database(target, path, metadata, major, db, on_mismatch):
                    row['ownership_repair'] = 'PASS'
                row.update(evidence='PASS', result='PASS', phase='complete')
    except CleanupError:
        row.update(result='FAIL', cleanup='FAIL')
        row.setdefault('failure', 'target_cleanup_failed')
        raise
    except (RecoveryInterrupted, capacity.CapacityError):
        row.update(result='FAIL', failure='interrupted_or_reserve')
        raise
    except ComparisonFailure as exc:
        row.update(evidence='FAIL', failure=exc.category or 'comparison_failed')
        if exc.category == 'extensions':
            row['extension_compatibility'] = 'FAIL'
    except (OSError, ValueError, RecoveryError):
        if row['phase'] == 'evidence':
            row['evidence'] = 'FAIL'
        row['failure'] = row['phase'] + '_failed'
    finally:
        if storage_created and row['cleanup'] != 'FAIL':
            row['cleanup'] = 'PASS'


def verify_inventory(root, inventory, clusters, images, scratch, reserve, report, record, on_mismatch):
    platform = recovery_images.engine_platform(docker)
    profiles = {}
    for cluster, major in clusters:
        rows = [row for row in report['databases'] if row['cluster'] == cluster]
        metadata = inventory[cluster]
        for image in images[cluster]:
            if image in profiles:
                continue
            try:
                profiles[image] = probe_image(image, platform, scratch, reserve)
            except (CleanupError, RecoveryInterrupted, capacity.CapacityError):
                raise
            except (OSError, ValueError, RecoveryError):
                profiles[image] = None, 'image_probe_failed'
            report['image_probes'][image] = profiles[image][1]
        for db, row in zip(database_inventory(metadata), rows):
            started = time.monotonic()
            try:
                expected = select_image(row, db, images[cluster], profiles)
                if expected is not None:
                    attempt_database(root / cluster, metadata, major, db, row, expected, scratch, reserve, on_mismatch)
            finally:
                row['duration_seconds'] = round(time.monotonic() - started, 3)
                if record is not None:
                    record(report)


def recover(state, scratch, repository, expected_id, env, clusters=capture.CLUSTERS, images=IMAGES, reserve=0,
            *, on_mismatch=None, expected_database_count=None, record=None):
    if offsite.repository_id(repository, env) != expected_id:
        raise RecoveryError('repository identity mismatch')
    archive = state['archive']
    if not valid_daily(archive) or state['repository_id'] != expected_id:
        raise RecoveryError('invalid successful backup record')
    location = repository + '::' + archive
    capacity.require(reserve, (scratch, state['uncompressed_archive_bytes']),
                     (scratch, state['restore_peak_bytes']))
    report = None
    try:
        with tempfile.TemporaryDirectory(prefix='data-recovery-', dir=scratch) as temporary:
            root = Path(temporary)
            extracted = offsite.bound('extract', location, expected_id, env, root, reserve, state['archive_id'])
            if extracted['id'] != state['archive_id']:
                raise RecoveryError('verified archive ID changed')
            checksums = capture.verify(root)
            if not (root / 'CAPTURE_COMPLETE').is_file():
                raise RecoveryError('archive has no capture completion marker')
            if hashlib.sha256((root / 'SHA256SUMS.json').read_bytes()).hexdigest() != state['manifest_sha256']:
                raise RecoveryError('archive manifest differs from verified backup')
            inventory, evidence_version = capture.read_inventory(root, checksums)
            if ('evidence_version' in state and
                    (type(state['evidence_version']) is not int or state['evidence_version'] != evidence_version)):
                raise RecoveryError('archive evidence version differs from verified backup')
            if set(inventory) != {name for name, _ in clusters} or len(inventory) != len(clusters):
                raise RecoveryError('archive does not contain every configured cluster')
            databases = []
            for name, major in clusters:
                if inventory[name]['server_version_num'] // 10000 != major:
                    raise RecoveryError('captured PostgreSQL major differs from configuration')
                for db in database_inventory(inventory[name]):
                    databases.append({'cluster': name, 'postgres_major': major, 'database_token': db['file'],
                                      'image_id': None, 'extension_compatibility': 'NOT TESTED',
                                      'pg_restore': 'NOT TESTED', 'evidence': 'NOT TESTED', 'cleanup': 'NOT TESTED',
                                      'duration_seconds': None, 'phase': 'pending', 'result': 'NOT TESTED'})
            count = len(databases)
            if (not count or ('database_count' in state and count != state['database_count'])
                    or (expected_database_count is not None and count != expected_database_count)):
                raise RecoveryError('database count differs from verified inventory')
            report = {'archive': archive, 'archive_id': extracted['id'], 'expected_databases': count,
                      'evidence_version': evidence_version,
                      'result': 'NOT TESTED', 'extraction_cleanup': 'NOT TESTED',
                      'databases': databases, 'image_probes': {}}
            if record is not None:
                record(report)
            policy = recovery_images.approved_images(images, [name for name, _ in clusters])
            verify_inventory(root, inventory, clusters, policy, scratch, reserve, report, record, on_mismatch)
        report['result'] = 'PASS' if all(row['result'] == 'PASS' for row in databases) else 'FAIL'
    except Exception as exc:
        if report is not None:
            report.update(result='FAIL', failure=type(exc).__name__)
        raise
    finally:
        if report is not None:
            report['extraction_cleanup'] = 'FAIL' if root.exists() else 'PASS'
            if record is not None:
                record(report)
    if report['result'] != 'PASS':
        passed = sum(row['result'] == 'PASS' for row in databases)
        raise RecoveryError(f'recovery verification failed ({passed} of {count} databases passed)')
    return {'archive': archive, 'archive_id': extracted['id'], 'database_count': count}


def load_image_policy(path):
    if path is None:
        return IMAGES
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor) as source:
        info = os.fstat(source.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_nlink != 1 or info.st_mode & 0o022):
            raise RecoveryError('unsafe recovery image policy file')
        def unique_keys(pairs):
            policy = dict(pairs)
            if len(policy) != len(pairs):
                raise RecoveryError('duplicate recovery image policy key')
            return policy
        return json.load(source, object_pairs_hook=unique_keys)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scratch', required=True, type=Path)
    parser.add_argument('--lock-file', required=True, type=Path)
    parser.add_argument('--state-dir', required=True, type=Path)
    parser.add_argument('--images-json', type=Path, default=(
        Path(os.environ['DATA_BACKUP_RECOVERY_IMAGES']) if 'DATA_BACKUP_RECOVERY_IMAGES' in os.environ else None))
    args = parser.parse_args()
    def execute():
        backup.private_directory(args.scratch)
        attempted = {'result': 'NOT TESTED', 'databases': [], 'phase': 'archive_validation'}

        def record(report):
            backup.atomic_json(args.state_dir / 'last-restore-report.json', report)
            attempted.update(report)

        record(attempted)
        try:
            state = json.loads((args.state_dir / 'last-success.json').read_text())
            images = load_image_policy(args.images_json)
            return recover(state, args.scratch, offsite.REPOSITORY, offsite.REPOSITORY_ID,
                           offsite.production_env(), images=images, reserve=capacity.configured_reserve(),
                           record=record)
        except Exception as exc:
            if 'archive_id' not in attempted:
                record(dict(attempted, result='FAIL', failure=type(exc).__name__))
            raise
    return backup.run_job('restore', args.lock_file, args.state_dir, execute)


def terminate(_signal, _frame):
    raise RecoveryInterrupted('recovery interrupted')


if __name__ == '__main__':
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, terminate)
    raise SystemExit(main())
