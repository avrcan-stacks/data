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
import subprocess
import tempfile
import time
import uuid

import backup
import capacity
import capture
import evidence
import offsite
from retention_plan import valid_daily

IMAGES = {
    'postgres': 'sha256:9762c76df6c6c2e60292d9e47efe1008a142def55691a8337bbfe0e3a1bd6a65',
    'postgis': 'sha256:33e372cc42ccaa91156d5072e48836abb2e532063dfdc79aa30e17df333a3bf0',
    'immich-db': 'sha256:f03c22cfc33cb739d7f8e05b3723b5011ee6b69bf7b3243905ddd0632938e6e3',
}

class RecoveryError(RuntimeError):
    pass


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

    def restore(self, dump):
        with dump.open('rb') as stream:
            outcome = capacity.run(
                ['docker', 'exec', '-i', self.name, 'pg_restore', '-w', '--exit-on-error',
                 '--create', '--clean', '--if-exists', '-U', self.bootstrap, '-d', self.maintenance],
                [self.storage], reserve=self.reserve, stdin=stream,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if outcome.returncode:
            raise RecoveryError(f'pg_restore failed (exit {outcome.returncode}, dump {dump.name})')


@contextmanager
def isolated(image, bootstrap, storage=None, reserve=0):
    if not re.fullmatch(r'sha256:[a-f0-9]{64}', image):
        raise RecoveryError('restore image must be an approved local image ID')
    nonce = uuid.uuid4().hex
    name = 'data-backup-recovery-' + nonce
    # Reserve the name first and only clean up by the ID returned by docker.
    mount = []
    if storage is not None:
        storage = storage.resolve(strict=True)
        if any(c in str(storage) for c in (':', ',', '\n')):
            raise RecoveryError('unsupported disposable storage path')
        mount = ['--mount', f'type=bind,src={storage},dst=/tmp,bind-propagation=rprivate']
    container_id = docker('create', '--pull=never', '--name', name, '--network=none',
                          '--cap-drop=ALL', '--security-opt=no-new-privileges', '--user=postgres',
                          '--env=PGHOST=/tmp', '--env=LC_ALL=C.UTF-8',
                          *mount, '--entrypoint=sleep', image, 'infinity').decode().strip()
    if not re.fullmatch(r'[a-f0-9]{64}', container_id):
        raise RecoveryError('invalid verification container ID')
    try:
        config = json.loads(docker('inspect', container_id))[0]
        host = config['HostConfig']
        binds = [m for m in config['Mounts'] if m['Type'] == 'bind']
        expected = [] if storage is None else [(str(storage), '/tmp', 'rprivate')]
        actual = [(m['Source'], m['Destination'], m['Propagation']) for m in binds]
        if (actual != expected or host['NetworkMode'] != 'none' or host['Privileged'] or host['PortBindings']
                or any(m['Type'] not in ('bind', 'volume') or
                       (m['Type'] == 'volume' and not m.get('Name')) for m in config['Mounts'])
                or host['Binds']
                or set(config.get('NetworkSettings', {}).get('Networks', {})) - {'none'}):
            raise RecoveryError('restore environment is not isolated')
        docker('start', container_id)
        instance = Cluster(container_id, bootstrap, storage, reserve)
        instance.execute('initdb', '-D', '/tmp/recovery-pgdata', '-U', instance.bootstrap,
                         '--auth-local=trust', '--auth-host=reject', '--no-instructions')
        yield instance
    finally:
        docker('rm', '-f', '-v', container_id)


def compare(expected, actual, label):
    if expected != actual:
        raise RecoveryError(f'restored {label} differs from captured evidence')


def restore_cluster(path, metadata, major, image, storage, reserve):
    databases = [d for d in metadata['databases'] if d['allow_connections']]
    names = {d['name'] for d in databases}
    if len(names) != len(databases) or names != metadata['database_metadata'].keys():
        raise RecoveryError('incomplete database inventory')
    if {d['name'] for d in metadata['databases'] if not d['allow_connections']} != {'template0'}:
        raise RecoveryError('unsupported non-connectable database inventory')
    if {d['file'] for d in databases} != {f'db-{i:04d}.dump' for i in range(len(databases))}:
        raise RecoveryError('invalid dump inventory')
    cron_names = {d['name'] for d in databases if any(e['name']=='pg_cron' for e in d['extensions'])}
    extensions = {e['name'] for d in databases for e in d['extensions']}
    preload = [e for e in ('pg_cron','vchord') if e in extensions]
    bootstrap = metadata['roles']['bootstrap']
    capacity.require(reserve, (storage, restore_estimate(metadata)))
    # This empty bind is private to the verifier, inside the root-only scratch
    # parent. The sticky mode lets the unprivileged PostgreSQL user initialize it.
    storage.chmod(0o1777)
    with isolated(image, bootstrap, storage, reserve) as target:
        maintenance = 'verify_' + uuid.uuid4().hex
        cron_db = next(iter(sorted(cron_names)), maintenance)
        target.start(cron_db, preload)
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
        compare(expected_roles, evidence.sorted_roles(roles), 'roles and memberships')
        space_sql, mapping = tablespace_sql((path / 'tablespaces.sql').read_text(), metadata['tablespace_metadata'])
        for location in mapping.values():
            target.execute('mkdir', '-m', '700', location)
        target.load(space_sql.encode())
        spaces = {name: {**info, 'path': mapping[name]} for name, info in metadata['tablespace_metadata'].items()}
        compare(spaces, json.loads(target.query(maintenance, evidence.TABLESPACES)), 'tablespaces')
        target.query(maintenance, 'ALTER DATABASE template1 IS_TEMPLATE false')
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
            compare(db['extensions'], query(capture.EXTENSIONS), 'extensions')
            compare(db['evidence'], evidence.database(query, db['extensions']), 'schema, object ACLs and data')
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
                    compare(db['evidence'], evidence.database(query, db['extensions']),
                            'cron jobs and data after scheduler check')
                    active = target.query(db['name'], "SELECT count(*) FROM pg_stat_activity WHERE backend_type LIKE 'pg_cron%'")
                    if active.strip() != b'0':
                        raise RecoveryError('unexpected pg_cron worker')
        actual = json.loads(target.query(maintenance, evidence.DATABASES))
        actual.pop(maintenance)
        compare(metadata['database_metadata'], actual, 'database identities, owners and ACLs')
    return len(databases)


def restore_estimate(metadata):
    return 2 * sum(db['size'] for db in metadata['databases'] if db['allow_connections']) + capacity.GIB


def recover(state, scratch, repository, expected_id, env, clusters=capture.CLUSTERS, images=IMAGES, reserve=0):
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
        count = 0
        for name, major in clusters:
            with tempfile.TemporaryDirectory(prefix='data-recovery-db-', dir=scratch) as pgdata:
                count += restore_cluster(root / name, inventory[name], major, images[name], Path(pgdata), reserve)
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


if __name__ == '__main__':
    def terminate(_signal, _frame):
        raise RecoveryError('recovery interrupted')
    signal.signal(signal.SIGTERM, terminate)
    raise SystemExit(main())
