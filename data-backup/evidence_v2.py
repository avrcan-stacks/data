"""Authenticated, versioned PostgreSQL semantic evidence."""
import json
from pathlib import Path
import re
from collections import defaultdict

from evidence_v2_catalog import CATALOG, DRIFT, SESSION
from evidence_v2_nodes import Unsupported, STANDARD_DATUM, digest, datum_bytes, normalize
import postgis_ownership

VERSION = 2
MAJORS = (16, 18, 19)
FORMAT_FILE = 'EVIDENCE-FORMAT.json'
FORMAT = {'format': 'data-backup-postgresql-evidence', 'version': VERSION}
SHA256 = re.compile(r'[0-9a-f]{64}\Z')
DUMP_NAME = re.compile(r'db-[0-9]{4,}\.dump\Z')
CATALOG_FIELDS = {'database_collation', 'constraints', 'indexes', 'triggers', 'types',
                  'operators', 'functions', 'opclasses', 'opfamilies', 'collations', 'postgis_members', 'partitions'}
RECORD_COLLECTIONS = CATALOG_FIELDS - {'database_collation', 'postgis_members'}
CONSTRAINT_BASE = frozenset('''oid conname connamespace contype condeferrable condeferred convalidated
    conrelid contypid conindid conparentid confrelid confupdtype confdeltype confmatchtype conislocal
    coninhcount connoinherit conkey confkey conpfeqop conppeqop conffeqop confdelsetcols conexclop conbin'''.split())
INDEX_FIELDS = frozenset('''indexrelid indrelid indnatts indnkeyatts indisunique indnullsnotdistinct
    indisprimary indisexclusion indimmediate indisclustered indisvalid indcheckxmin indisready indislive
    indisreplident indkey indcollation indclass indoption indexprs indpred relation_kind persistence options
    tablespace method attributes parents'''.split())
TRIGGER_FIELDS = frozenset('''oid tgrelid tgparentid tgname tgfoid tgtype tgenabled tgisinternal tgconstrrelid
    tgconstrindid tgconstraint tgdeferrable tginitdeferred tgnargs tgattr tgargs tgqual tgoldtable tgnewtable'''.split())


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


def strict_json(data):
    def unique(items):
        result = dict(items)
        if len(result) != len(items):
            raise Unsupported('duplicate evidence key')
        return result

    def invalid(_value):
        raise Unsupported('invalid JSON literal')

    try:
        return json.loads(data, object_pairs_hook=unique, parse_constant=invalid)
    except (ValueError, RecursionError):
        raise Unsupported('malformed evidence JSON') from None


def keyed(rows):
    return {oid_number(row[0]): row[1:] for row in rows}


def oid_number(value):
    if isinstance(value, str) and re.fullmatch(r'[0-9]{1,10}', value):
        value = int(value)
    if type(value) is not int or not 0 <= value <= 0xffffffff:
        raise Unsupported('invalid catalog object reference')
    return value


LOCAL_FIELDS = frozenset('''conrelid confrelid conindid contypid conparentid tgrelid
    tgconstrrelid tgconstrindid tgfoid tgparentid tgconstraint'''.split())


def vector(items):
    if isinstance(items, str):
        items = items.split()
    if isinstance(items, list) and all(type(item) is int or
            (isinstance(item, str) and re.fullmatch(r'-?[0-9]{1,10}', item)) for item in items):
        return [int(item) for item in items]
    raise Unsupported('invalid catalog vector')


class Catalog:
    def __init__(self, raw):
        self.version = raw['version']
        self.major = self.version // 10000
        if self.major not in MAJORS or not re.search(r'on x86_64[^,]*linux', raw['machine']):
            raise Unsupported('unsupported PostgreSQL evidence adapter or datum ABI')
        self.rows = {kind: keyed(raw[plural]) for kind, plural in (
            ('type', 'types'), ('relation', 'relations'), ('operator', 'operators'), ('function', 'functions'),
            ('opclass', 'opclasses'), ('opfamily', 'opfamilies'), ('collation', 'collations'))}
        self.namespaces = keyed(raw['namespaces'])
        for row in self.rows['type'].values():
            row[3], row[4] = oid_number(row[3]), oid_number(row[4])
        self.used = defaultdict(set)
        self.types_by_name = {tuple(value[:2]): key for key, value in self.rows['type'].items()}
        self.columns = {(oid_number(relation), number): name for relation, number, name in raw['columns']}
        self.enums = {oid_number(oid): [oid_number(type_id), label] for oid, type_id, label in raw['enums']}
        self.enum_labels = defaultdict(list)
        for type_id, label in self.enums.values():
            self.enum_labels[type_id].append(label)
        self.casts = {(oid_number(row[0]), oid_number(row[1])): row[2:] for row in raw['casts']}
        self.subjects = [(kind, oid_number(oid), oid_number(parent), identity,
                          {k: oid_number(v) if k in LOCAL_FIELDS else v for k, v in fields.items()})
                         for kind, oid, parent, identity, fields in raw['subjects']]
        self.constraints = {oid: identity for k, oid, _, identity, _ in self.subjects if k == 'constraint'}
        self.trigger_ids = {oid: self.trigger_identity(identity, fields)
                            for k, oid, _, identity, fields in self.subjects if k == 'trigger'}
        self.deps = defaultdict(list)
        for kind, oid, dependency, ref_table, ref, subid, name_kind, names, args in raw['dependencies']:
            oid, ref = oid_number(oid), oid_number(ref)
            if ref_table == 'pg_trigger':
                address = self.trigger_ids[ref]
            else:
                if not name_kind or not names or any(name is None for name in names):
                    raise Unsupported('unresolved catalog dependency')
                address = [name_kind, names, args]
                resolve = {'pg_type': 'type', 'pg_operator': 'operator', 'pg_proc': 'function',
                           'pg_opclass': 'opclass', 'pg_opfamily': 'opfamily', 'pg_collation': 'collation'}
                if ref_table in resolve:
                    self.ref(resolve[ref_table], ref)
            self.deps[kind, oid].append([dependency, address])
        self.inheritance = defaultdict(list)
        for child, parent, order, detaching in raw['inheritance']:
            self.inheritance[oid_number(child)].append([order, self.ref('relation', parent), detaching])

    def ref(self, kind, oid):
        oid = oid_number(oid)
        if oid == 0:
            return None
        self.used[kind].add(oid)
        value = self.rows[kind][oid]
        if kind in ('operator', 'function'):
            arguments = value[2:4] if kind == 'operator' else value[2]
            return [*value[:2], [self.ref('type', item) for item in arguments]]
        if kind in ('opclass', 'opfamily'):
            return value[:3]
        if kind == 'collation':
            return [*value[:2], value[4]]
        return value[:2]

    def column(self, relation, column):
        if column == 0:
            return None
        return self.columns[relation, column]

    def trigger_identity(self, identity, fields):
        if fields['tgisinternal'] and fields['tgconstraint']:
            function = self.ref('function', fields['tgfoid'])
            if function[0] == 'pg_catalog' and function[1].startswith('RI_FKey_'):
                return ['fk', self.ref('relation', fields['tgrelid']),
                        self.constraints[fields['tgconstraint']], function, fields['tgtype']]
        return ['named', identity]

    def constant(self, fields, value):
        data = datum_bytes(fields, value)
        if data is None:
            return None
        oid = fields['consttype']
        namespace, name, kind, element, base, *_ = self.rows['type'][oid]
        if kind == 'e':
            enum_type, label = self.enums[int.from_bytes(data, 'little')]
            if enum_type != oid:
                raise Unsupported('enum datum type differs')
            return {'enum_label_sha256': digest(label.encode())}
        aliases = {'regclass': 'relation', 'regtype': 'type', 'regproc': 'function',
                   'regprocedure': 'function', 'regoper': 'operator', 'regoperator': 'operator',
                   'regcollation': 'collation'}
        if namespace == 'pg_catalog' and name in aliases:
            return {'object': self.ref(aliases[name], int.from_bytes(data, 'little'))}
        if element:
            if len(data) < 16:
                raise Unsupported('invalid array datum')
            length = int.from_bytes(data[:4], 'little')
            element_oid = int.from_bytes(data[12:16], 'little')
            ns, type_name, *_ = self.rows['type'][element]
            if length != len(data) << 2 or element != element_oid or ns != 'pg_catalog' or type_name not in STANDARD_DATUM:
                raise Unsupported('unsupported constant array layout or element type')
            return {'array_element': self.ref('type', element), 'sha256': digest(data[:12] + data[16:])}
        if base:
            namespace, name, *_ = self.rows['type'][base]
        if namespace != 'pg_catalog' or name not in STANDARD_DATUM:
            raise Unsupported('unsupported constant type')
        return {'sha256': digest(data)}

    def cast(self, start, end, kind):
        if start is None or end is None:
            raise Unsupported('unresolved cast operand type')
        pair = self.types_by_name[tuple(start)], self.types_by_name[tuple(end)]
        spec = self.casts.get(pair)
        io = {}
        if kind == 'COERCEVIAIO':
            io = {'output': self.ref('function', self.rows['type'][pair[0]][11]),
                  'input': self.ref('function', self.rows['type'][pair[1]][10])}
        if spec is not None:
            context, method, function = spec
            return {'source': start, 'target': end, 'context': context, 'method': method,
                    'function': self.ref('function', function), **io}
        # PostgreSQL may derive conversions that have no pg_cast row (array
        # element conversion, domain constraints, I/O and binary relabels).
        generated = {'ARRAYCOERCEEXPR': 'array', 'COERCETODOMAIN': 'domain', 'COERCEVIAIO': 'io',
                     'RELABELTYPE': 'binary'}
        if kind not in generated:
            raise Unsupported('unresolved function cast')
        return {'source': start, 'target': end, 'context': 'node', 'method': generated[kind],
                'function': None, **io}

    def constraint(self, fields, relation):
        expected = CONSTRAINT_BASE | ({'conenforced', 'conperiod'} if self.major >= 18 else set())
        if set(fields) != expected:
            raise Unsupported('unsupported constraint catalog fields')
        result = {k: v for k, v in fields.items() if k != 'oid'}
        result['connamespace'] = self.namespaces[oid_number(fields['connamespace'])][0]
        for field in ('conrelid', 'confrelid', 'conindid'):
            result[field] = self.ref('relation', fields[field])
        result['contypid'] = self.ref('type', fields['contypid'])
        result['conparentid'] = self.constraints.get(fields['conparentid'])
        if fields['conparentid'] and result['conparentid'] is None:
            raise Unsupported('unresolved constraint parent')
        for field in ('conkey', 'confkey', 'confdelsetcols'):
            parent = fields['confrelid'] if field == 'confkey' else relation
            result[field] = None if fields[field] is None else [self.column(parent, n) for n in fields[field]]
        for field in ('conpfeqop', 'conppeqop', 'conffeqop', 'conexclop'):
            result[field] = None if fields[field] is None else [self.ref('operator', o) for o in fields[field]]
        result['conbin'] = normalize(fields['conbin'], self, relation)
        result['inheritance'] = sorted(self.inheritance[relation], key=canonical)
        return result

    def index(self, fields, relation):
        if set(fields) != INDEX_FIELDS:
            raise Unsupported('unsupported index catalog fields')
        result = {k: v for k, v in fields.items() if k != 'indexrelid'}
        result['indrelid'] = self.ref('relation', relation)
        name, kind, handler = fields['method']
        result['method'] = [name, kind, self.ref('function', handler)]
        result['indkey'] = [self.column(relation, n) for n in vector(fields['indkey'])]
        result['indcollation'] = [self.ref('collation', n) for n in vector(fields['indcollation'])]
        result['indclass'] = [self.ref('opclass', n) for n in vector(fields['indclass'])]
        result['indoption'] = vector(fields['indoption'])
        result['indexprs'] = normalize(fields['indexprs'], self, relation)
        result['indpred'] = normalize(fields['indpred'], self, relation)
        result['attributes'] = [[n, name, self.ref('type', typ), mod, self.ref('collation', coll), options]
                                for n, name, typ, mod, coll, options in fields['attributes']]
        result['parents'] = [] if fields['parents'] is None else [
            [order, self.ref('relation', oid), detaching] for oid, order, detaching in fields['parents']]
        return result

    def trigger(self, fields, relation, identity):
        if set(fields) != TRIGGER_FIELDS:
            raise Unsupported('unsupported trigger catalog fields')
        result = {k: v for k, v in fields.items() if k not in ('oid', 'tgname')}
        for field in ('tgrelid', 'tgconstrrelid', 'tgconstrindid'):
            result[field] = self.ref('relation', fields[field])
        result['tgfoid'] = self.ref('function', fields['tgfoid'])
        result['tgattr'] = [self.column(relation, n) for n in vector(fields['tgattr'])]
        if not fields['tgargs'].startswith('\\x'):
            raise Unsupported('unsupported trigger argument encoding')
        result['tgargs'] = digest(bytes.fromhex(fields['tgargs'][2:]))
        result['tgqual'] = normalize(fields['tgqual'], self, relation)
        result['tgparentid'] = self.trigger_ids[fields['tgparentid']] if fields['tgparentid'] else None
        result['tgconstraint'] = self.constraints[fields['tgconstraint']] if fields['tgconstraint'] else None
        return result

    def definitions(self):
        output = {'constraints': [], 'indexes': [], 'triggers': []}
        for kind, oid, relation, identity, fields in self.subjects:
            if kind == 'constraint':
                group, key, details = 'constraints', identity, self.constraint(fields, relation)
            elif kind == 'index':
                group, key, details = 'indexes', identity, self.index(fields, relation)
            elif kind == 'trigger':
                group, key = 'triggers', self.trigger_ids[oid]
                details = self.trigger(fields, relation, key)
            else:
                raise Unsupported('unknown semantic evidence subject')
            output[group].append({'identity': key, 'fields': details,
                                  'dependencies': sorted(self.deps[kind, oid], key=canonical)})
        return output

    def partitions(self, records):
        result = []
        for oid, child, bound, strategy, size, default, keys, opclasses, collations, expressions in records:
            oid = oid_number(oid)
            specification = None if strategy is None else {
                'strategy': strategy, 'size': size, 'default': self.ref('relation', default),
                'keys': [self.column(oid, n) for n in vector(keys)],
                'opclasses': [self.ref('opclass', n) for n in vector(opclasses)],
                'collations': [self.ref('collation', n) for n in vector(collations)],
                'expressions': normalize(expressions, self, oid),
            }
            result.append({'identity': self.ref('relation', oid), 'is_partition': child,
                           'bound': normalize(bound, self, oid), 'key': specification,
                           'parents': sorted(self.inheritance[oid], key=canonical)})
        return result

    def references(self, query):
        opclasses = []
        for oid in self.used['opclass']:
            row = self.rows['opclass'][oid]
            self.ref('opfamily', row[8])
            opclasses.append({'identity': self.ref('opclass', oid), 'family': row[2:5],
                              'input': self.ref('type', row[5]), 'key': self.ref('type', row[6]),
                              'default': row[7]})
        families = []
        covered = set()
        while self.used['opfamily'] - covered:
            for oid in self.used['opfamily'] - covered:
                row = self.rows['opfamily'][oid]
                families.append({'identity': row[:3],
                                 'operators': sorted([[*v[:2], self.ref('type', v[2]), self.ref('type', v[3]),
                                                       self.ref('operator', v[4]), self.ref('opfamily', v[5])]
                                                      for v in row[3]], key=canonical),
                                 'support': sorted([[v[0], self.ref('type', v[1]), self.ref('type', v[2]),
                                                     self.ref('function', v[3])] for v in row[4]], key=canonical)})
                covered.add(oid)
        operators = []
        for oid in self.used['operator']:
            _, _, result, function, kind, memberships = self.rows['operator'][oid][2:]
            operators.append({'identity': self.ref('operator', oid), 'result': self.ref('type', result),
                              'function': self.ref('function', function), 'kind': kind,
                              'families': sorted([[*f[:5], self.ref('type', f[5]), self.ref('type', f[6])]
                                                  for f in memberships], key=canonical)})
        function_ids = sorted(self.used['function'])
        functions = []
        if function_ids:
            ids = ','.join(map(str, function_ids))
            bodies = keyed(query(f"""
             WITH selected AS (
              SELECT p.*, l.lanname FROM pg_proc p JOIN pg_language l ON l.oid=p.prolang
              WHERE p.oid IN ({ids})
             ), libraries AS (
              SELECT DISTINCT probin FROM selected WHERE lanname='c'
              AND probin ~ '^[$]libdir/[A-Za-z0-9_-]+([.][A-Za-z0-9_-]+)*$'
             ), fingerprints AS MATERIALIZED (
              SELECT probin, encode(sha256(pg_read_binary_file(
                (SELECT setting FROM pg_config() WHERE name='PKGLIBDIR') || '/' ||
                substring(probin FROM 9) ||
                CASE WHEN right(probin,3)='.so' THEN '' ELSE '.so' END)), 'hex') AS digest
              FROM libraries
             )
             SELECT coalesce(jsonb_agg(jsonb_build_array(p.oid,encode(sha256(convert_to(
                CASE WHEN p.prokind IN ('f','p','w') THEN pg_get_functiondef(p.oid)
                     ELSE p.prosrc END,'UTF8')),'hex'),f.digest)),'[]')::text
             FROM selected p LEFT JOIN fingerprints f ON f.probin=p.probin AND p.lanname='c'
            """))
            for oid in function_ids:
                row = self.rows['function'][oid]
                definition_hash, binary_hash = bodies[oid]
                if row[4] == 'c' and binary_hash is None:
                    raise Unsupported('unresolved external routine library')
                functions.append({'identity': self.ref('function', oid), 'returns': self.ref('type', row[3]),
                                  'properties': row[4:], 'definition_sha256': definition_hash,
                                  'library_sha256': binary_hash})
        types = []
        scanned = set()
        while self.used['type'] - scanned:
            for oid in self.used['type'] - scanned:
                row = self.rows['type'][oid]
                types.append({'identity': row[:2], 'kind': row[2], 'element': self.ref('type', row[3]),
                              'base': self.ref('type', row[4]), 'typmod': row[5],
                              'collation': self.ref('collation', row[6]), 'storage': row[7:9],
                              'not_null': row[9],
                              'enum_labels_sha256': [digest(label.encode()) for label in self.enum_labels[oid]]})
                scanned.add(oid)
        collations = []
        if self.used['collation']:
            ids = ','.join(map(str, sorted(self.used['collation'])))
            versions = keyed(query(f"""
             SELECT coalesce(jsonb_agg(jsonb_build_array(oid,pg_collation_actual_version(oid))),'[]')::text
             FROM pg_collation WHERE oid IN ({ids})
            """))
            for oid in self.used['collation']:
                row = self.rows['collation'][oid]
                collations.append({'identity': self.ref('collation', oid), 'provider': row[2],
                                  'deterministic': row[3], 'locale': row[5:9],
                                  'recorded': row[9], 'actual': versions[oid][0]})
        return {'types': types, 'operators': operators, 'functions': functions, 'opclasses': opclasses,
                'opfamilies': families, 'collations': collations}


def collect(query):
    try:
        raw = query(CATALOG)
        catalog = Catalog(raw)
        output = catalog.definitions()
        output['partitions'] = catalog.partitions(raw['partitions'])
        output.update(catalog.references(query))
        db = raw['database']
        output['database_collation'] = dict(zip(
            ('encoding', 'provider', 'collate', 'ctype', 'locale', 'rules', 'recorded', 'actual'), db, strict=True))
        output['postgis_members'] = postgis_ownership.semantic_profile(query)
        for category in RECORD_COLLECTIONS:
            output[category].sort(key=lambda row: canonical(row['identity']))
        validate_catalog(output, catalog.version)
        return {'postgres': catalog.version, 'catalog': output}
    except Unsupported:
        raise
    except (KeyError, TypeError, IndexError, ValueError, UnicodeError, RecursionError):
        raise Unsupported('invalid PostgreSQL semantic catalog evidence') from None


def subject_fields(version):
    return {
        'constraints': (CONSTRAINT_BASE - {'oid'}) | {'inheritance'} |
                       ({'conenforced', 'conperiod'} if version // 10000 >= 18 else set()),
        'indexes': INDEX_FIELDS - {'indexrelid'},
        'triggers': TRIGGER_FIELDS - {'oid', 'tgname'},
    }


RECORD_FIELDS = {
    'partitions': {'identity', 'is_partition', 'bound', 'key', 'parents'},
    'types': {'identity', 'kind', 'element', 'base', 'typmod', 'collation', 'storage', 'not_null',
              'enum_labels_sha256'},
    'operators': {'identity', 'result', 'function', 'kind', 'families'},
    'functions': {'identity', 'returns', 'properties', 'definition_sha256', 'library_sha256'},
    'opclasses': {'identity', 'family', 'input', 'key', 'default'},
    'opfamilies': {'identity', 'operators', 'support'},
    'collations': {'identity', 'provider', 'deterministic', 'locale', 'recorded', 'actual'},
}
COLLATION_FIELDS = {'encoding', 'provider', 'collate', 'ctype', 'locale', 'rules', 'recorded', 'actual'}


def validate_catalog(catalog, version):
    if (type(version) is not int or version // 10000 not in MAJORS
            or not isinstance(catalog, dict) or set(catalog) != CATALOG_FIELDS):
        raise Unsupported('missing or unsupported semantic catalog')
    database = catalog['database_collation']
    if (not isinstance(database, dict) or database.keys() != COLLATION_FIELDS
            or database['provider'] not in ('c', 'i', 'b')
            or any(value is not None and not isinstance(value, str) for value in database.values())
            or not database['encoding']):
        raise Unsupported('invalid database collation evidence')
    subjects = subject_fields(version)
    members = catalog['postgis_members']
    if members is not None and (not isinstance(members, dict)
            or members.keys() != {'members', 'addresses', 'dependencies', 'effective'}
            or not members['members'] or any(not isinstance(value, list) for value in members.values())):
        raise Unsupported('invalid PostGIS member evidence')
    for category in RECORD_COLLECTIONS:
        rows = catalog[category]
        if not isinstance(rows, list):
            raise Unsupported('invalid semantic evidence collection')
        identities = []
        for record in rows:
            expected = {'identity', 'fields', 'dependencies'} if category in subjects else RECORD_FIELDS[category]
            if not isinstance(record, dict) or record.keys() != expected:
                raise Unsupported('missing mandatory semantic evidence fields')
            identity = record['identity']
            if category in ('constraints', 'indexes'):
                if not isinstance(identity, str) or not identity:
                    raise Unsupported('invalid semantic subject identity')
            elif not isinstance(identity, list) or len(identity) < 2:
                raise Unsupported('invalid resolved catalog identity')
            if category in subjects and (not isinstance(record['fields'], dict)
                    or record['fields'].keys() != subjects[category]
                    or not isinstance(record['dependencies'], list)):
                raise Unsupported('missing mandatory semantic subject fields')
            if category == 'collations' and (record['provider'] not in ('c', 'i', 'b', 'd')
                    or type(record['deterministic']) is not bool
                    or not isinstance(record['locale'], list) or len(record['locale']) != 4
                    or any(v is not None and not isinstance(v, str) for v in
                           (record['recorded'], record['actual'], *record['locale']))):
                raise Unsupported('invalid resolved collation evidence')
            if category == 'functions':
                library = record['library_sha256']
                if (not isinstance(record['definition_sha256'], str) or not SHA256.fullmatch(record['definition_sha256'])
                        or not isinstance(record['properties'], list) or not record['properties']
                        or (record['properties'][0] == 'c') != (library is not None)
                        or library is not None and (not isinstance(library, str) or not SHA256.fullmatch(library))):
                    raise Unsupported('invalid routine or library fingerprint')
            identities.append(canonical(identity))
        if identities != sorted(set(identities)):
            raise Unsupported('duplicate or unordered semantic evidence identity')


def bind(snapshot, database, filename, checksum, size):
    return {'version': VERSION, 'database': database, 'dump': {'name': filename, 'sha256': checksum, 'size': size},
            'snapshot': 'pg-exported-repeatable-read', **snapshot}


def write_format(path):
    with path.open('x', encoding='utf-8') as stream:
        stream.write(canonical(FORMAT) + '\n')


def validate_inventory(root, inventory, manifest):
    """Distinguish V1 from V2 and bind every V2 subject to its checked dump.

    The external Borg archive ID and receipt's manifest hash authenticate this
    marker alongside inventory and dumps. A stripped marker alone is invalid.
    """
    format_path = root / FORMAT_FILE
    if not isinstance(inventory, dict) or not inventory:
        raise Unsupported('invalid evidence inventory')
    if not format_path.exists():
        for cluster in inventory.values():
            if ('evidence_version' in cluster or any('evidence_v2' in db or 'evidence_version' in db
                                                     for db in cluster['databases'])):
                raise Unsupported('evidence format marker missing')
        return 1
    marker = strict_json(format_path.read_bytes())
    if (marker != FORMAT or type(marker['version']) is not int or
            format_path.read_text(encoding='utf-8') != canonical(FORMAT) + '\n'):
        raise Unsupported('unsupported evidence format version')
    for name, cluster in inventory.items():
        if not isinstance(name, str) or not name or Path(name).name != name or name in ('.', '..'):
            raise Unsupported('invalid evidence cluster identity')
        if type(cluster.get('evidence_version')) is not int or cluster['evidence_version'] != VERSION:
            raise Unsupported('evidence version mismatch')
        for db in cluster['databases']:
            if not db['allow_connections']:
                if 'evidence_v2' in db:
                    raise Unsupported('unexpected evidence for excluded database')
                continue
            body = db.get('evidence_v2')
            if (not isinstance(body, dict) or
                    body.keys() != {'version', 'database', 'dump', 'postgres', 'catalog', 'snapshot'}
                    or type(body['version']) is not int or body['version'] != VERSION
                    or body['snapshot'] != 'pg-exported-repeatable-read'
                    or body['database'] != db['name'] or body['postgres'] != cluster['server_version_num']):
                raise Unsupported('missing or mismatched database semantic evidence')
            filename = db['file']
            if not isinstance(filename, str) or not DUMP_NAME.fullmatch(filename):
                raise Unsupported('invalid evidence dump identity')
            member = manifest.get(f'{name}/{filename}')
            if (not isinstance(member, dict) or body['dump'] != {'name': filename, **member}
                    or type(body['dump']['size']) is not int):
                raise Unsupported('evidence dump binding differs')
            validate_catalog(body['catalog'], body['postgres'])
            objects = {(row[0], row[1]) for row in db['evidence']['objects']}
            covered = {
                (kind, r['identity'][1] if kind == 'trigger' else r['identity'])
                for kind, group in (('constraint', 'constraints'), ('index', 'indexes'), ('trigger', 'triggers'))
                for r in body['catalog'][group] if kind != 'trigger' or r['identity'][0] == 'named'}
            if any(k not in covered for k in objects if k[0] in ('constraint', 'index', 'trigger')):
                raise Unsupported('missing semantic evidence for captured object')
    return VERSION


def collation_failure(source, target):
    """Distinguish a stale source's own version from a different target."""
    if any(row['provider'] != 'd' and row['recorded'] != row['actual']
           for row in [source['database_collation'], *source['collations']]):
        return 'source_collation_version_mismatch'
    database = source['database_collation']
    if any(row['actual'] is None and (row['provider'] == 'i' or
              row['provider'] == 'c' and locale not in ('C', 'POSIX')) for row, locale in
           [(database, database['collate']), *((row, row['locale'][0]) for row in source['collations'])]):
        return 'unsupported_collation_version_evidence'
    if (source['database_collation'] != target['database_collation']
            or source['collations'] != target['collations']):
        return 'recovery_collation_evidence_differs'
    return None


def equivalent_catalog(source, target):
    """Compare independently resolved trees, including their casts.

    pg_dump can print a relabel explicitly that was originally inserted by
    the parser. Only the reviewed builtin varchar-to-text binary relabel
    admits both display forms. Typmods, collations, and operands still match.
    """
    cast = {'source': ['pg_catalog', 'varchar'], 'target': ['pg_catalog', 'text'],
            'context': 'i', 'method': 'b', 'function': None}

    def comparable(value):
        if isinstance(value, list):
            return [comparable(item) for item in value]
        if not isinstance(value, dict):
            return value
        out = {k: comparable(v) for k, v in value.items()}
        if value.get('node') == 'RELABELTYPE' and value.get('cast') == cast:
            fields = out['fields']
            arg = fields.get('arg') or {}
            source_fields = arg.get('fields', {})
            if (type(fields.get('relabelformat')) is int and fields['relabelformat'] in (1, 2)
                    and fields.get('resulttypmod') == -1 and fields.get('resulttype') == cast['target']
                    and any(k in source_fields and source_fields[k] == fields.get('resultcollid')
                            for k in ('constcollid', 'varcollid', 'resultcollid', 'funccollid'))):
                fields['relabelformat'] = 'builtin-varchar-text-relabel'
        return out

    return canonical(comparable(source)) == canonical(comparable(target))
