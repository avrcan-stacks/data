"""Classify restore stderr with fixed categories and approved PostGIS tokens."""
import re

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
