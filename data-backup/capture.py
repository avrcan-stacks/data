#!/usr/bin/env python3
"""Capture local logical dumps. This component does not create offsite backups."""
import argparse
from contextlib import contextmanager
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import tempfile
from urllib.parse import quote
import evidence
import evidence_v2
import capacity

CLUSTERS = (("postgres", 19), ("postgis", 16), ("immich-db", 18))
DISCOVERY = """SELECT json_build_object(
 'server_version_num', current_setting('server_version_num')::int,
 'databases', (SELECT json_agg(json_build_object('name',datname,'oid',oid,'allow_connections',datallowconn,
  'is_template',datistemplate,'size',pg_database_size(oid)) ORDER BY datname) FROM pg_database),
 'tablespaces', (SELECT json_agg(json_build_object('name',spcname,'location',pg_tablespace_location(oid)) ORDER BY spcname) FROM pg_tablespace)
)::text"""
EXTENSIONS = "SELECT coalesce(json_agg(json_build_object('name',extname,'version',extversion,'schema',nspname) ORDER BY extname),'[]'::json)::text FROM pg_extension JOIN pg_namespace ON pg_namespace.oid=extnamespace"

class CaptureError(Exception):
    pass


class InventoryDrift(CaptureError):
    pass


def docker(container, script, *args, stdout=subprocess.PIPE, stdin=None, storage=None, reserve=0):
    # Do not log stderr: server diagnostics can contain sensitive object names.
    command = ["docker", "exec"]
    if stdin is not None:
        command.append("-i")
    command += [container, "sh", "-c", script, "backup", *args]
    kwargs = {'stdin': stdin, 'stdout': stdout, 'stderr': subprocess.PIPE}
    if storage is None:
        result = subprocess.run(command, **kwargs, check=False)
    else:
        result = capacity.run(command, [storage], reserve=reserve, **kwargs)
    if result.returncode:
        raise CaptureError(f"{container}: command failed (exit {result.returncode})")
    return result.stdout

def database_arg(name):
    return 'postgresql:///' + quote(name, safe='')


def sql(container, database, query):
    output = docker(container, 'exec psql -X -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1" -c "$2"', database_arg(database), query)
    try:
        return json.loads(output)
    except (ValueError, TypeError) as exc:
        raise CaptureError(f"{container}: invalid discovery output") from exc

@contextmanager
def snapshot(container, database, *, semantic=True):
    """Keep the exporting read-only transaction open until the dump finishes."""
    connection = database_arg(database)
    command = ['docker', 'exec', '-i', container, 'sh', '-c',
               'exec psql -X -qAt -w -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1"',
               'backup', connection]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as process:
        try:
            process.stdin.write(b"BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\nSELECT pg_export_snapshot();\n")
            process.stdin.flush()
            if not select.select([process.stdout], [], [], 30)[0]:
                raise CaptureError('snapshot export timed out')
            token = process.stdout.readline().decode('ascii').strip()
            if not re.fullmatch(r'[0-9A-Fa-f]+-[0-9A-Fa-f]+-[0-9]+', token):
                raise CaptureError('snapshot export failed')

            def query(statement):
                settings = (evidence_v2.SESSION if semantic else
                            "SET LOCAL timezone='UTC'; SET LOCAL datestyle='ISO, YMD'; "
                            "SET LOCAL search_path=pg_catalog; ")
                prefix = ("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; "
                          f"SET TRANSACTION SNAPSHOT '{token}'; SET LOCAL statement_timeout='5min'; "
                          + settings)
                return sql(container, database, prefix + statement)
            yield token, query
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()

def write_json(path, value):
    with path.open('x', encoding='utf-8') as f:
        json.dump(value, f, sort_keys=True, ensure_ascii=True, indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())

def manifest(stage):
    entries = list(stage.rglob('*'))
    if any(p.is_symlink() or not (p.is_file() or p.is_dir()) for p in entries):
        raise CaptureError('unsafe filesystem entry in capture')
    files = sorted(p for p in entries if p.is_file() and p.relative_to(stage).as_posix() not in ('SHA256SUMS.json', 'CAPTURE_COMPLETE', 'OFFSITE_COMPLETE'))
    if not files:
        raise CaptureError('empty capture')
    return {str(p.relative_to(stage)): {'sha256': sha256(p), 'size': p.stat().st_size} for p in files}

def verify(stage):
    try:
        expected = evidence_v2.strict_json((stage / 'SHA256SUMS.json').read_bytes())
    except (OSError, ValueError) as exc:
        raise CaptureError('missing or malformed manifest') from exc
    if not isinstance(expected, dict) or not expected or manifest(stage) != expected:
        raise CaptureError('manifest mismatch')
    return expected


def read_inventory(stage, checksums):
    try:
        inventory = evidence_v2.strict_json((stage / 'inventory.json').read_bytes())
        version = evidence_v2.validate_inventory(stage, inventory, checksums)
        return inventory, version
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        raise CaptureError('invalid or unsupported archive evidence format') from None

def capture(root, reserve_bytes, scratch=None, *, evidence_version=evidence_v2.VERSION):
    if type(evidence_version) is not int or evidence_version not in (1, evidence_v2.VERSION):
        raise CaptureError('unsupported capture evidence version')
    os.umask(0o077)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.geteuid() or root.stat().st_mode & 0o077:
        raise CaptureError('staging root must be private and not a symlink')
    stage = Path(tempfile.mkdtemp(prefix='capture-', dir=root))
    try:
        inventory = {}
        reconciled = {}
        total = 0
        for container, major in CLUSTERS:
            for tool in ('pg_dump', 'pg_dumpall', 'pg_restore'):
                version = docker(container, 'exec "$1" --version', tool).decode('ascii', 'strict')
                match = re.search(r'\b(\d+)\.[0-9]+', version)
                if not match or int(match[1]) != major:
                    raise CaptureError(f'{container}: incompatible {tool}')
            reconciled[container] = sql(container, 'postgres', evidence.RECONCILE)
            found = sql(container, 'postgres', DISCOVERY)
            if found['server_version_num'] // 10000 != major:
                raise CaptureError(f'{container}: unexpected server major')
            databases = found['databases']
            if not isinstance(databases, list) or not databases:
                raise CaptureError(f'{container}: no databases discovered')
            names = [entry['name'] for entry in databases]
            if len(names) != len(set(names)) or 'postgres' not in names or 'template0' not in names:
                raise CaptureError(f'{container}: incomplete or duplicate discovery')
            excluded = []
            for entry in databases:
                if entry['name'] == 'template0' and not entry['allow_connections']:
                    excluded.append({'name': 'template0', 'reason': 'system template does not allow connections'})
                elif not entry['allow_connections']:
                    raise CaptureError(f'{container}: non-connectable database requires explicit handling')
                else:
                    total += int(entry['size'])
            found['excluded'] = excluded
            if evidence_version == evidence_v2.VERSION:
                found['evidence_version'] = evidence_version
            inventory[container] = found
        # Logical output can be larger than its on-disk input. Budget a second
        # copy on the readback filesystem, including when both paths share it.
        estimate = max(64 * 1024**2, 2 * total)
        demand = [(root, estimate)]
        if scratch is not None:
            demand.append((scratch, estimate))
        capacity.require(reserve_bytes, *demand)
        writer = {'storage': stage, 'reserve': reserve_bytes}
        for container, _ in CLUSTERS:
            cluster = stage / container
            cluster.mkdir(mode=0o700)
            with (cluster / 'globals.sql').open('xb') as f:
                docker(container, 'exec pg_dumpall -U "$POSTGRES_USER" --globals-only', stdout=f, **writer)
            if (cluster / 'globals.sql').stat().st_size == 0:
                raise CaptureError(f'{container}: empty globals')
            with (cluster / 'roles.sql').open('xb') as f:
                docker(container, 'exec pg_dumpall -w -U "$POSTGRES_USER" --roles-only --quote-all-identifiers', stdout=f, **writer)
            with (cluster / 'tablespaces.sql').open('xb') as f:
                docker(container, 'exec pg_dumpall -w -U "$POSTGRES_USER" --tablespaces-only', stdout=f, **writer)
            database_sql = evidence.DATABASES_V2 if evidence_version == evidence_v2.VERSION else evidence.DATABASES
            for key, statement in (('roles', evidence.ROLES), ('database_metadata', database_sql),
                                   ('tablespace_metadata', evidence.TABLESPACES)):
                inventory[container][key] = sql(container, 'postgres', statement)
            dbs = [x for x in inventory[container]['databases'] if x['allow_connections']]
            for index, db in enumerate(dbs):
                capacity.require(reserve_bytes, (stage, 0))
                name = db['name']
                db['file'] = f'db-{index:04d}.dump'
                path = cluster / db['file']
                with snapshot(container, name, semantic=evidence_version == evidence_v2.VERSION) as (token, query):
                    if evidence_version == evidence_v2.VERSION:
                        witness = query(evidence_v2.DRIFT)
                    db['extensions'] = query(EXTENSIONS)
                    db['evidence'] = evidence.database(query, db['extensions'],
                                                       semantic=evidence_version == evidence_v2.VERSION)
                    if evidence_version == evidence_v2.VERSION:
                        semantic = evidence_v2.collect(query)
                    with path.open('xb') as f:
                        docker(container, 'exec pg_dump -U "$POSTGRES_USER" -w -Fc --create --snapshot="$2" --lock-wait-timeout=30s -d "$1"',
                               database_arg(name), token, stdout=f, **writer)
                    if evidence_version == evidence_v2.VERSION:
                        current = sql(container, name, 'BEGIN READ ONLY; ' + evidence_v2.SESSION + evidence_v2.DRIFT)
                        if current != witness:
                            raise InventoryDrift(f'{container}: database schema inventory changed during capture')
                if path.stat().st_size == 0:
                    raise CaptureError(f'{container}: empty dump')
                if evidence_version == evidence_v2.VERSION:
                    db['evidence_v2'] = evidence_v2.bind(
                        semantic, name, db['file'], sha256(path), path.stat().st_size)
                with path.open('rb') as f:
                    if not docker(container, 'exec pg_restore --list', stdin=f):
                        raise CaptureError(f'{container}: dump has no table of contents')
                with path.open('rb') as f:
                    docker(container, 'exec pg_restore --file=/dev/null', stdin=f)
        for container, _ in CLUSTERS:
            if sql(container, 'postgres', evidence.RECONCILE) != reconciled[container]:
                raise InventoryDrift(f'{container}: database or global role inventory changed during capture')
        capacity.require(reserve_bytes, (stage, 0))
        write_json(stage / 'inventory.json', inventory)
        if evidence_version == evidence_v2.VERSION:
            evidence_v2.write_format(stage / evidence_v2.FORMAT_FILE)
        checksums = manifest(stage)
        evidence_v2.validate_inventory(stage, inventory, checksums)
        for filename in checksums:
            with (stage / filename).open('rb') as file:
                os.fsync(file.fileno())
        write_json(stage / 'SHA256SUMS.json', checksums)
        verify(stage)
        capacity.require(reserve_bytes, (stage, 0))
        # This marker certifies capture only, not Borg upload or recovery.
        write_json(stage / '.capture-complete.tmp', {'at': dt.datetime.now(dt.timezone.utc).isoformat()})
        os.replace(stage / '.capture-complete.tmp', stage / 'CAPTURE_COMPLETE')
        return stage
    except InventoryDrift as exc:
        raise InventoryDrift(f'capture failed; staging retained at {stage}: {exc}') from exc
    except Exception as exc:
        raise CaptureError(f'capture failed; staging retained at {stage}: {exc}') from exc

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--staging-root', type=Path, required=True)
    parser.add_argument('--lock-file', type=Path, required=True)
    parser.add_argument('--reserve-bytes', type=int, default=80 * 1024**3)
    args = parser.parse_args()
    if args.reserve_bytes < 0:
        parser.error('reserve must be nonnegative')
    try:
        os.umask(0o077)
        with args.lock_file.open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise CaptureError('another backup operation holds the lock') from exc
            path = capture(args.staging_root, args.reserve_bytes)
        print(json.dumps({'event': 'local_capture_complete', 'path': str(path)}))
    except (CaptureError, OSError, KeyError, TypeError, ValueError) as exc:
        print(json.dumps({'event': 'local_capture_failed', 'error': str(exc)}), file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
