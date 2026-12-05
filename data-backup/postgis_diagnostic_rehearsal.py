"""Read-only PostGIS inventory and disposable version compatibility checks."""
import json
import subprocess
import tempfile

import backup
import capacity
import capture
import evidence
import recovery
from postgis_diagnostic import (CONFLICTING, MISMATCHED, OBJECT_NAMES, OBJECTS, OBSOLETE,
                                POSTGIS, db_token, historical_object, postgres_error, query_json, safe_version)
from postgis_diagnostic_prepare import CLUSTERS

OLD_VERSION = '3.4.3'
NEW_VERSION = '3.6.2'
EXTENSION_NAMES = ','.join(map(recovery.literal, POSTGIS))
ROUTINE_NAMES = ','.join(map(recovery.literal, sorted(OBJECT_NAMES)))

VERSION_PATHS = f"""
SELECT coalesce(jsonb_object_agg(a.name, jsonb_build_object(
 'default',a.default_version, 'installed',a.installed_version,
 'available', (SELECT coalesce(jsonb_agg(v.version ORDER BY v.version), '[]')
               FROM pg_available_extension_versions v WHERE v.name=a.name),
 'path', (SELECT path FROM pg_extension_update_paths(a.name)
          WHERE source='{OLD_VERSION}' AND target='{NEW_VERSION}')
)), '{{}}')::text
FROM pg_available_extensions a WHERE a.name IN ({EXTENSION_NAMES})
"""

FUNCTIONS = f"""
SELECT coalesce(jsonb_agg(jsonb_build_array(
  p.proname, oidvectortypes(p.proargtypes), e.extname, p.proacl IS NOT NULL,
  (SELECT count(*) FROM pg_depend d
   WHERE d.refclassid='pg_proc'::regclass AND d.refobjid=p.oid AND d.deptype='n'
   AND NOT EXISTS (SELECT FROM pg_depend m WHERE m.classid=d.classid AND m.objid=d.objid
                   AND m.refclassid='pg_extension'::regclass AND m.deptype='e')
  )
)), '[]')::text
FROM pg_proc p
JOIN pg_namespace n ON n.oid=p.pronamespace
LEFT JOIN pg_depend d ON d.classid='pg_proc'::regclass AND d.objid=p.oid
 AND d.refclassid='pg_extension'::regclass AND d.deptype='e'
LEFT JOIN pg_extension e ON e.oid=d.refobjid
WHERE n.nspname='public' AND p.proname IN ({ROUTINE_NAMES})
"""

SPATIAL_COLUMNS = """
WITH spatial AS (
 SELECT n.nspname, c.relname, c.relkind, a.attname, t.typname, format_type(t.oid,a.atttypmod) AS type
 FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
 JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_type t ON t.oid=a.atttypid
 JOIN pg_depend d ON d.classid='pg_type'::regclass AND d.objid=t.oid AND d.deptype='e'
 JOIN pg_extension e ON e.oid=d.refobjid AND e.extname='postgis'
 WHERE t.typname IN ('geometry','geography') AND a.attnum>0 AND NOT a.attisdropped
 AND c.relkind IN ('r','p','m','v','f')
 AND NOT EXISTS (SELECT FROM pg_depend m WHERE m.classid='pg_class'::regclass AND m.objid=c.oid
   AND m.refclassid='pg_extension'::regclass AND m.deptype='e')
)
SELECT coalesce(jsonb_agg(to_jsonb(spatial) ORDER BY nspname,relname,attname), '[]')::text
FROM spatial
"""

CONFIG_TABLES = f"""
SELECT coalesce(jsonb_agg(jsonb_build_array(e.extname,n.nspname,c.relname,u.condition,c.relkind)
 ORDER BY e.extname,n.nspname,c.relname),'[]')::text
FROM pg_extension e CROSS JOIN LATERAL unnest(e.extconfig,e.extcondition) u(oid,condition)
JOIN pg_class c ON c.oid=u.oid JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE e.extname IN ({EXTENSION_NAMES})
"""

EXTENSION_DEPENDENTS = f"""
SELECT coalesce(jsonb_object_agg(name, n), '{{}}')::text
FROM (
 SELECT e.extname AS name, count(DISTINCT (d.classid,d.objid,d.objsubid)) AS n
 FROM pg_extension e JOIN pg_depend member ON member.refobjid=e.oid
  AND member.refclassid='pg_extension'::regclass AND member.deptype='e'
 JOIN pg_depend d ON d.refclassid=member.classid AND d.refobjid=member.objid AND d.deptype='n'
 WHERE e.extname IN ({EXTENSION_NAMES})
 AND NOT EXISTS (SELECT FROM pg_depend own WHERE own.classid=d.classid AND own.objid=d.objid
                 AND own.refclassid='pg_extension'::regclass AND own.deptype='e')
 GROUP BY e.extname
) refs
"""


COLLATIONS = """
SELECT coalesce(jsonb_agg(jsonb_build_array(datname, datcollversion, actual)
 ORDER BY datname), '[]')::text
FROM (SELECT datname, datcollversion, pg_database_collation_actual_version(oid) AS actual
      FROM pg_database WHERE datcollversion IS NOT NULL) d
WHERE datcollversion IS DISTINCT FROM actual
"""


def function_summary(query):
    details = {}
    for name, args, member, has_acl, dependents in query(FUNCTIONS):
        identity = historical_object(f'{name}({args})')
        if identity in OBJECTS:
            details[identity] = {'owner_extension': member if member in POSTGIS else
                                 'standalone' if member is None else 'other',
                                 'explicit_acl': has_acl, 'direct_nonmember_dependents': dependents}
    return details


def version_paths(query):
    records = query(VERSION_PATHS)
    result = {}
    for name in POSTGIS:
        if name not in records:
            continue
        row = records[name]
        path = row['path']
        available = [release for release in row['available'] if safe_version(release)]
        result[name] = {'default': safe_version(row['default']), 'installed': safe_version(row['installed']),
                        'available': available, 'can_install_3_4_3': OLD_VERSION in available,
                        'upgrade_path': path if path and all(safe_version(v) or v == 'ANY' for v in path.split('--')) else
                        'available' if path else 'absent'}
    return result


def spatial_summary(query):
    columns = query(SPATIAL_COLUMNS)
    config = query(CONFIG_TABLES)
    return {
        'geometry_columns': sum(col['typname'] == 'geometry' for col in columns),
        'geography_columns': sum(col['typname'] == 'geography' for col in columns),
        'configuration_tables': {name: sum(row[0] == name for row in config) for name in POSTGIS},
        'direct_nonmember_dependents': {
            name: count for name, count in query(EXTENSION_DEPENDENTS).items() if name in POSTGIS
        },
    }


def source_probe(inventory, state):
    def sql(cluster, database, statement):
        prefix = ("BEGIN READ ONLY; SET LOCAL statement_timeout='30s'; "
                  "SET LOCAL lock_timeout='3s'; SET LOCAL search_path=pg_catalog; ")
        return capture.sql(cluster, database, prefix + statement)
    report = {'collation': [], 'postgis': {}}
    for cluster in CLUSTERS:
        dbs = {db['name']: db for db in recovery.database_inventory(inventory[cluster])}
        for name, recorded, actual in sql(cluster, 'postgres', COLLATIONS):
            if name in dbs:
                token = db_token(cluster, dbs[name])
            else:
                token = 'template0' if name == 'template0' else 'outside-pinned-inventory'
            report['collation'].append({'cluster': cluster, 'database': token,
                                        'recorded': safe_version(recorded), 'actual': safe_version(actual)})
    for name in sorted(MISMATCHED):
        def query(statement):
            return sql('postgis', name, statement)
        report['postgis'][name] = {
            'library': safe_version(query('SELECT to_json(public.postgis_lib_version())::text')),
            'versions': version_paths(query), 'functions': function_summary(query),
            'spatial': spatial_summary(query),
        }
    backup.atomic_json(state / 'source-catalog.json', report)
    print(f'read-only catalog checks completed; {len(report["collation"])} collation mismatches', flush=True)


def toc_matches(target, dump):
    with dump.open('rb') as data:
        result = capacity.run(['docker', 'exec', '-i', target.name, 'pg_restore', '--list'],
                              [target.storage], reserve=target.reserve, stdin=data,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if result.returncode:
        raise recovery.RecoveryError('diagnostic TOC listing failed')
    acl, standalone = set(), set()
    for line in result.stdout.decode('utf-8', errors='replace').splitlines():
        # The TOC label appears before arbitrary owner text. The known routine
        # set is used solely for reconciliation, never to alter the restore.
        line = line.partition('; ')[2].split(' ', 2)
        if len(line) != 3:
            continue
        descriptor = line[2]
        if descriptor.startswith('ACL public FUNCTION '):
            identity = historical_object(descriptor.removeprefix('ACL public FUNCTION '))
            if identity in OBJECTS:
                acl.add(identity)
        elif descriptor.startswith('FUNCTION public '):
            identity = historical_object(descriptor.removeprefix('FUNCTION public '))
            if identity in OBJECTS:
                standalone.add(identity)
    return {'obsolete_acl': sorted(acl & OBSOLETE), 'conflicting_function': sorted(standalone & CONFLICTING),
            'acl_on_conflicting_signature': sorted(acl & CONFLICTING)}


class SpatialProbeError(recovery.RecoveryError):
    def __init__(self, detail):
        super().__init__('spatial diagnostic probe failed')
        self.detail = detail


def table_signal(query, schema, table, kind='r'):
    qualified = f'{recovery.identifier(schema)}.{recovery.identifier(table)}'
    if kind == 'S':
        return query(f"""
            SELECT jsonb_build_array(1, encode(sha256(convert_to(
              jsonb_build_array(last_value,is_called)::text,'UTF8')),'hex'))::text FROM {qualified}
        """)
    return query(f"""
        SELECT jsonb_build_array(count(*), encode(sha256(convert_to(coalesce(
          string_agg(rowtext, E'\\n' ORDER BY rowtext COLLATE "C"), ''),'UTF8')),'hex'))::text
        FROM (SELECT to_jsonb(t)::text AS rowtext FROM {qualified} t) r
    """)


def spatial_signals(catalog_query, data_query):
    columns = catalog_query(SPATIAL_COLUMNS)
    failed = []
    data = {}
    for col in columns:
        if col['relkind'] not in ('r', 'p', 'm'):
            continue
        schema, table, column = (col[key] for key in ('nspname', 'relname', 'attname'))
        qualified = f'{recovery.identifier(schema)}.{recovery.identifier(table)}'
        identifier = recovery.identifier(column)
        try:
            data[schema, table, column] = data_query(f"""
                SELECT jsonb_build_array(count(*), count(geom), encode(sha256(convert_to(
                  coalesce(string_agg(geom, ':' ORDER BY geom COLLATE "C"), ''),'UTF8')),'hex'))::text
                FROM (SELECT encode(public.ST_AsEWKB({identifier}::public.geometry), 'hex') AS geom
                      FROM {qualified}) spatial_values
            """)
        except SpatialProbeError as exc:
            failed.append({'probe': 'spatial_column_data', **exc.detail})
    config = {}
    registration = catalog_query(CONFIG_TABLES)
    for extension, schema, table, _, kind in registration:
        try:
            config[schema, table] = table_signal(data_query, schema, table, kind)
        except SpatialProbeError as exc:
            failed.append({'probe': 'extension_configuration_data', 'extension': extension,
                           'catalog_kind': kind, **exc.detail})
    try:
        srid = table_signal(data_query, 'public', 'spatial_ref_sys')
    except SpatialProbeError as exc:
        failed.append({'probe': 'spatial_reference_data', **exc.detail})
        srid = None
    return {'columns': columns, 'data': data, 'config': config, 'registration': registration,
            'srid': srid, 'failed': failed}


def copy_stopped_cluster(source, destination, state):
    # All paths below are inside verified, disposable binds. The target starts
    # fresh, its empty initdb is discarded, and the source PostgreSQL is stopped.
    source.execute('pg_ctl', '-D', '/tmp/recovery-pgdata', '-w', 'stop', '-m', 'fast')
    destination.execute('find', '-P', '/tmp/recovery-pgdata', '-xdev', '-depth', '-delete')
    pack = ['docker', 'exec', source.name, 'sh', '-ec',
            'cd /tmp; set -- recovery-pgdata; for path in recovery-space-*; do '
            '[ ! -d "$path" ] || set -- "$@" "$path"; done; exec tar -cf - -- "$@"']
    unpack = ['docker', 'exec', '-i', destination.name, 'tar', '-xpf', '-', '-C', '/tmp']
    with tempfile.TemporaryFile(dir=state) as payload:
        paths = [source.storage, destination.storage, state]
        result = capacity.run(pack, paths, reserve=source.reserve, stdout=payload, stderr=subprocess.DEVNULL)
        if result.returncode:
            raise recovery.RecoveryError('disposable PGDATA packaging failed')
        payload.seek(0)
        result = capacity.run(unpack, paths, reserve=source.reserve, stdin=payload,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode:
            raise recovery.RecoveryError('disposable PGDATA transfer failed')


def privilege_delta(before, after):
    left = {(row[0], row[1]): tuple(row[2:4]) for row in before}
    right = {(row[0], row[1]): tuple(row[2:4]) for row in after}
    return {
        'owners_changed': sum(left[key][0] != right[key][0] for key in left.keys() & right.keys()),
        'acl_changed_on_surviving_objects': sum(left[key][1] != right[key][1] for key in left.keys() & right.keys()),
        'removed_objects_with_explicit_acl': sum(left[key][1] is not None for key in left.keys() - right.keys()),
    }


def diagnostic_psql(target, name, statement, state, *, read_only=False):
    if read_only:
        statement = ("BEGIN READ ONLY; SET LOCAL search_path=pg_catalog; "
                     "SET LOCAL standard_conforming_strings=on; SET LOCAL statement_timeout='2min'; "
                     + statement)
    command = ['docker', 'exec', target.name, 'psql', '-X', '-w', '-qAt', '-v', 'ON_ERROR_STOP=1',
               '-v', 'VERBOSITY=verbose', '-U', target.bootstrap,
               '-d', capture.database_arg(name), '-c', statement]
    with tempfile.TemporaryFile(dir=state) as errors:
        result = capacity.run(command, [target.storage, state], reserve=target.reserve,
                              stdout=subprocess.PIPE if read_only else subprocess.DEVNULL, stderr=errors)
        if result.returncode == 0:
            return (json.loads(result.stdout) if read_only else None), None
        detail = {'classification': 'unclassified_psql_error', 'exit_status': result.returncode}
        errors.seek(0)
        for _ in range(512):
            line = errors.readline(8193)
            if not line or len(line) > 8192:
                break
            if line.startswith(b'ERROR:'):
                reason = line[6:].decode('utf-8', errors='replace').strip()
                sqlstate, separator, message = reason.partition(': ')
                if separator and len(sqlstate) == 5 and sqlstate.isascii() and sqlstate.isalnum():
                    detail['sqlstate'] = sqlstate
                    reason = message
                detail['classification'] = postgres_error(reason)
                identity = historical_object(reason)
                if identity:
                    detail['object'] = identity
                break
        return None, detail


def alter_extension(target, name, extension, state):
    statement = (f'ALTER EXTENSION {recovery.identifier(extension)} '
                 f'UPDATE TO {recovery.literal(NEW_VERSION)}')
    return diagnostic_psql(target, name, statement, state)[1]


def spatial_data_query(target, name, state, statement):
    data, error = diagnostic_psql(target, name, statement, state, read_only=True)
    if error:
        raise SpatialProbeError(error)
    return data


def spatial_comparison(before, after, key, probe):
    if any(failure['probe'] == probe for phase in (before, after) for failure in phase['failed']):
        return 'NOT TESTED'
    return before[key] == after[key]


def rehearse_upgrade(source, db, scratch, state, image, old_objects, old_spatial, old_evidence):
    name = db['name']
    stage = 'prepare_clone'
    try:
        # The archive extraction, old PGDATA, clone and ephemeral tar share reserve checks.
        capacity.require(source.reserve, (scratch, 2 * db['size'] + capacity.GIB))
        with recovery.managed_storage(scratch) as storage:
            with recovery.isolated(image, source.bootstrap, storage, source.reserve) as clone:
                copy_stopped_cluster(source, clone, state)
                clone.maintenance = source.maintenance
                cron = name if any(ext['name'] == 'pg_cron' for ext in db['extensions']) else clone.maintenance
                preload = [ext for ext in ('pg_cron', 'vchord') if any(row['name'] == ext for row in db['extensions'])]
                clone.start(cron, preload)
                def query(statement):
                    return query_json(clone, name, statement)
                versions = version_paths(query)
                upgrades = [extension for extension in POSTGIS if versions.get(extension, {}).get('installed') == OLD_VERSION]
                if not upgrades or any(versions[extension]['upgrade_path'] == 'absent' for extension in upgrades):
                    return {'status': 'NOT TESTED', 'reason': 'packaged_upgrade_path_missing', 'versions': versions}
                stage = 'alter_extension'
                for extension in upgrades:
                    stage = f'alter_extension/{extension}'
                    failure = alter_extension(clone, name, extension, state)
                    if failure:
                        return {'status': 'FAIL', 'phase': stage, **failure}
                stage = 'post_upgrade_validation'
                updated = version_paths(query)
                post = evidence.database(query, db['extensions'])
                def data_query(statement):
                    return spatial_data_query(clone, name, state, statement)
                spatial = spatial_signals(query, data_query)
                return {
                    'status': 'EXECUTED', 'versions': updated,
                    'all_requested_versions_match': all(updated[ext]['installed'] == NEW_VERSION for ext in upgrades),
                    'spatial_column_catalog_match': old_spatial['columns'] == spatial['columns'],
                    'spatial_data_match': spatial_comparison(old_spatial, spatial, 'data', 'spatial_column_data'),
                    'extension_config_data_match': spatial_comparison(old_spatial, spatial, 'config',
                                                                      'extension_configuration_data'),
                    'configuration_registration_match': old_spatial['registration'] == spatial['registration'],
                    'spatial_ref_sys_match': spatial_comparison(old_spatial, spatial, 'srid', 'spatial_reference_data'),
                    'spatial_probes_failed_after': spatial['failed'],
                    'samples_match': old_evidence['samples'] == post['samples'],
                    'privileges': privilege_delta(old_objects, post['objects']),
                    'functions': function_summary(query),
                }
    except capacity.CapacityError:
        raise
    except (recovery.RecoveryError, OSError, ValueError, KeyError) as exc:
        if str(exc) == 'recovery interrupted' or len(list(scratch.glob('data-recovery-db-*'))) != 1:
            raise
        return {'status': 'FAIL', 'phase': stage, 'classification': type(exc).__name__}


def inspect_matched(target, db, scratch, state, image):
    def query(statement):
        return query_json(target, db['name'], statement)
    details = {'versions': version_paths(query), 'functions': function_summary(query), 'spatial': spatial_summary(query)}
    def data_query(statement):
        return spatial_data_query(target, db['name'], state, statement)
    old_spatial = spatial_signals(query, data_query)
    old_evidence = evidence.database(query, db['extensions'])
    details['spatial'].update({
        'spatial_ref_sys_rows': old_spatial['srid'][0] if old_spatial['srid'] else 'NOT TESTED',
        'configuration_rows': sum(value[0] for value in old_spatial['config'].values()),
        'physical_spatial_columns_checked': len(old_spatial['data']),
        'probes_failed': old_spatial['failed'],
    })
    details['upgrade'] = rehearse_upgrade(target, db, scratch, state, image,
                                          old_evidence['objects'], old_spatial, old_evidence)
    return details


def current_image_probe(archive, inventory, scratch, state, reserve, image):
    """Measure the approved image's actual function membership and the pinned TOCs."""
    results = {'toc': {}}
    with recovery.managed_storage(scratch) as storage:
        with recovery.isolated(image, 'diag_bootstrap', storage, reserve) as target:
            target.start('postgres', [])
            target.query('postgres', 'CREATE EXTENSION postgis')
            target.query('postgres', 'CREATE EXTENSION postgis_topology')
            target.query('postgres', 'CREATE EXTENSION postgis_tiger_geocoder CASCADE')
            def query(statement):
                return query_json(target, 'postgres', statement)
            results['versions'] = version_paths(query)
            results['functions'] = function_summary(query)
            for db in recovery.database_inventory(inventory['postgis']):
                if db['name'] in MISMATCHED:
                    results['toc'][db['name']] = toc_matches(target, archive / 'postgis' / db['file'])
    backup.atomic_json(state / 'current-postgis-image.json', results)
    print('approved PostGIS image catalog and four pinned TOCs reconciled', flush=True)
