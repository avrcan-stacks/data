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
import offsite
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
        raise RecoveryError('recovery interrupted')


@contextmanager
def managed_storage(scratch):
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
            if original is None:
                raise RecoveryError(detail) from exc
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
def isolated(image, bootstrap, storage=None, reserve=0):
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
        if (actual != expected or host['NetworkMode'] != 'none' or host['Privileged'] or host['PortBindings']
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
                if original is None:
                    raise RecoveryError(detail) from exc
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
        raise RecoveryError(f'restored {label} differs from captured evidence; '
                            + json.dumps(detail, sort_keys=True, ensure_ascii=True))


def compare_database_evidence(target, instance, major, db, actual, label, on_mismatch=None):
    def query(statement):
        prefix = ("BEGIN READ ONLY; SET LOCAL search_path=pg_catalog; "
                  "SET LOCAL standard_conforming_strings=on; ")
        return json.loads(target.query(db['name'], prefix + statement))

    if evidence_compare.database_equal(db['evidence'], actual, major, query):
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
        raise


def database_inventory(metadata):
    databases = [d for d in metadata['databases'] if d['allow_connections']]
    names = {d['name'] for d in databases}
    if len(names) != len(databases) or names != metadata['database_metadata'].keys():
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
    expected_roles = evidence.sorted_roles(metadata['roles'])
    roles = json.loads(target.query(maintenance, evidence.ROLES))
    compare(expected_roles, evidence.sorted_roles(roles), 'roles and memberships', instance=path.name, category='roles')
    space_sql, mapping = tablespace_sql((path / 'tablespaces.sql').read_text(), metadata['tablespace_metadata'])
    for location in mapping.values():
        target.execute('mkdir', '-m', '700', location)
    target.load(space_sql.encode())
    spaces = {name: {**info, 'path': mapping[name]} for name, info in metadata['tablespace_metadata'].items()}
    compare(spaces, json.loads(target.query(maintenance, evidence.TABLESPACES)), 'tablespaces', instance=path.name, category='tablespaces')
    target.query(maintenance, 'ALTER DATABASE template1 IS_TEMPLATE false')
    return version


def restore_cluster(path, metadata, major, image, storage, reserve, *, on_mismatch=None):
    databases = database_inventory(metadata)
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
        compare(metadata['database_metadata'], actual, 'database identities, owners and ACLs', instance=path.name, category='database_metadata')
    return len(databases)


def restore_estimate(metadata):
    return 2 * sum(db['size'] for db in metadata['databases'] if db['allow_connections']) + capacity.GIB


def recover(state, scratch, repository, expected_id, env, clusters=capture.CLUSTERS, images=IMAGES, reserve=0, *, on_mismatch=None, expected_database_count=None):
    if offsite.repository_id(repository, env) != expected_id:
        raise RecoveryError('repository identity mismatch')
    archive = state['archive']
    if not valid_daily(archive) or state['repository_id'] != expected_id:
        raise RecoveryError('invalid successful backup record')
    location = repository + '::' + archive
    capacity.require(reserve, (scratch, state['uncompressed_archive_bytes']),
                     (scratch, state['restore_peak_bytes']))
    with tempfile.TemporaryDirectory(prefix='data-recovery-', dir=scratch) as temporary:
        root = Path(temporary)
        extracted = offsite.bound('extract', location, expected_id, env, root, reserve, state['archive_id'])
        if extracted['id'] != state['archive_id']:
            raise RecoveryError('verified archive ID changed')
        capture.verify(root)
        if not (root / 'CAPTURE_COMPLETE').is_file():
            raise RecoveryError('archive has no capture completion marker')
        if hashlib.sha256((root / 'SHA256SUMS.json').read_bytes()).hexdigest() != state['manifest_sha256']:
            raise RecoveryError('archive manifest differs from verified backup')
        inventory = json.loads((root / 'inventory.json').read_text())
        if set(inventory) != {name for name, _ in clusters}:
            raise RecoveryError('archive does not contain every configured cluster')
        if expected_database_count is not None:
            found_count = sum(db['allow_connections'] for cluster in inventory.values()
                              for db in cluster['databases'])
            if found_count != expected_database_count:
                raise RecoveryError('diagnostic database count differs from authorization')
        count = 0
        for name, major in clusters:
            with managed_storage(scratch) as pgdata:
                options = {} if on_mismatch is None else {'on_mismatch': on_mismatch}
                count += restore_cluster(root / name, inventory[name], major, images[name], pgdata, reserve, **options)
    return {'archive': archive, 'archive_id': extracted['id'], 'database_count': count}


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
        state = json.loads((args.state_dir / 'last-success.json').read_text())
        images = IMAGES if args.images_json is None else json.loads(args.images_json.read_text())
        if set(images) != set(IMAGES):
            raise RecoveryError('recovery image configuration must cover all three clusters')
        return recover(state, args.scratch, offsite.REPOSITORY, offsite.REPOSITORY_ID,
                       offsite.production_env(), images=images, reserve=capacity.configured_reserve())
    return backup.run_job('restore', args.lock_file, args.state_dir, execute)


def terminate(_signal, _frame):
    raise RecoveryError('recovery interrupted')


if __name__ == '__main__':
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, terminate)
    raise SystemExit(main())
