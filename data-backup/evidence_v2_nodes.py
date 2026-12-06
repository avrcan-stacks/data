"""Decode supported resolved PostgreSQL expressions without executing SQL.

The input comes directly from a server catalog, never from archive text. Each
adapter preserves semantic fields and resolves local OIDs before serialization.
"""
import hashlib
import re


class Unsupported(ValueError):
    """Fixed diagnostic for unavailable semantic evidence."""


TOKEN = re.compile(r'\s+|[{}()\[\]]|(?:\\.|[^\s{}()\[\]\\])+', re.DOTALL)
INTEGER = re.compile(r'-?[0-9]+\Z')

# Shared PostgreSQL 16/18/19 node structures. Additional fields are covered below
# or rejected. Include fields used by the executor even if omitted by deparsing.
RULES = {
    'VAR': 'varno varattno vartype vartypmod varcollid varlevelsup varnosyn varattnosyn varnullingrels',
    'CONST': 'consttype consttypmod constcollid constlen constbyval constisnull constvalue',
    'OPEXPR': 'opno opfuncid opresulttype opretset opcollid inputcollid args',
    'DISTINCTEXPR': 'opno opfuncid opresulttype opretset opcollid inputcollid args',
    'NULLIFEXPR': 'opno opfuncid opresulttype opretset opcollid inputcollid args',
    'SCALARARRAYOPEXPR': 'opno opfuncid hashfuncid negfuncid useOr inputcollid args',
    'ARRAYEXPR': 'array_typeid array_collid element_typeid elements multidims',
    'RELABELTYPE': 'arg resulttype resulttypmod resultcollid relabelformat',
    'ARRAYCOERCEEXPR': 'arg elemexpr resulttype resulttypmod resultcollid coerceformat',
    'COERCEVIAIO': 'arg resulttype resultcollid coerceformat',
    'COERCETODOMAIN': 'arg resulttype resulttypmod resultcollid coercionformat',
    'COERCETODOMAINVALUE': 'typeId typeMod collation',
    'CASETESTEXPR': 'typeId typeMod collation',
    'COLLATEEXPR': 'arg collOid',
    'BOOLEXPR': 'boolop args',
    'NULLTEST': 'arg nulltesttype argisrow',
    'BOOLEANTEST': 'arg booltesttype',
    'FUNCEXPR': 'funcid funcresulttype funcretset funcvariadic funcformat funccollid inputcollid args',
    'COALESCEEXPR': 'coalescetype coalescecollid args',
    'CASEEXPR': 'casetype casecollid arg args defresult',
    'CASEWHEN': 'expr result',
    'MINMAXEXPR': 'minmaxtype minmaxcollid inputcollid op args',
    'SQLVALUEFUNCTION': 'op type typmod',
    'FIELDSELECT': 'arg fieldnum resulttype resulttypmod resultcollid',
    'CONVERTROWTYPEEXPR': 'arg resulttype convertformat',
    'ROWEXPR': 'args row_typeid row_format colnames',
    'ROWCOMPAREEXPR': 'rctype cmptype opnos opfamilies inputcollids largs rargs',
    'SUBSCRIPTINGREF': 'refcontainertype refelemtype refrestype reftypmod refcollid refupperindexpr reflowerindexpr refexpr refassgnexpr',
    'NAMEDARGEXPR': 'arg name argnumber',
    'PARTITIONBOUNDSPEC': 'strategy is_default modulus remainder listdatums lowerdatums upperdatums',
    'PARTITIONRANGEDATUM': 'kind value',
}
RULES = {kind: frozenset(fields.split()) for kind, fields in RULES.items()}
VERSION_FIELDS = {
    16: {},
    18: {'VAR': {'varreturningtype'}, 'ARRAYEXPR': {'list_start', 'list_end'}},
    19: {'VAR': {'varreturningtype'}, 'ARRAYEXPR': {'list_start', 'list_end'}},
}
OID_FIELDS = {
    'type': frozenset('''vartype consttype opresulttype resulttype array_typeid element_typeid
        typeId funcresulttype coalescetype casetype minmaxtype type row_typeid refcontainertype
        refelemtype refrestype'''.split()),
    'collation': frozenset('''varcollid constcollid opcollid inputcollid array_collid resultcollid
        collation collOid funccollid coalescecollid casecollid minmaxcollid refcollid'''.split()),
    'function': frozenset('opfuncid hashfuncid negfuncid funcid'.split()),
    'operator': {'opno'},
}
FIELD_KIND = {field: kind for kind, fields in OID_FIELDS.items() for field in fields}
STANDARD_DATUM = frozenset('''bool bytea char name int2 int4 int8 oid text bpchar varchar
    float4 float8 numeric money date time timestamp timestamptz timetz interval uuid bit varbit
    inet cidr macaddr macaddr8 json jsonb xml pg_lsn point line lseg box path polygon circle'''.split())


def parse(text):
    """Parse the nodeToString container grammar and PostgreSQL datum byte vectors."""
    if not isinstance(text, str) or len(text) > 16 * 1024**2:
        raise Unsupported('unsupported expression size')
    words = [m.group() for m in TOKEN.finditer(text) if not m.group().isspace()]
    pos = 0

    def take():
        nonlocal pos
        if pos == len(words):
            raise Unsupported('incomplete resolved expression')
        word = words[pos]
        pos += 1
        return word

    def sequence(end, depth):
        values = []
        while pos < len(words) and words[pos] != end:
            values.append(read(depth + 1))
        if take() != end:
            raise Unsupported('malformed resolved expression')
        return values

    def read(depth):
        if depth > 128:
            raise Unsupported('resolved expression nesting limit')
        word = take()
        if word == '{':
            tag = take()
            fields = {}
            while pos < len(words) and words[pos] != '}':
                field = take()
                if not field.startswith(':') or field[1:] in fields:
                    raise Unsupported('invalid resolved expression field')
                value = read(depth + 1)
                if field == ':constvalue' and type(value) is int:
                    if take() != '[':
                        raise Unsupported('missing datum vector')
                    value = [value, sequence(']', depth)]
                fields[field[1:]] = value
            take()
            return tag, fields
        if word == '(':
            return sequence(')', depth)
        if word in ('}', ')', '[', ']'):
            raise Unsupported('malformed resolved expression')
        if word == '<>':
            return None
        if INTEGER.fullmatch(word):
            return int(word)
        if word in ('true', 'false'):
            return word == 'true'
        return word

    result = read(0)
    if pos != len(words):
        raise Unsupported('trailing resolved expression data')
    return result


def expression_type(node):
    if node is None or 'node' not in node:
        return None
    fields = node['fields']
    for name in ('resulttype', 'vartype', 'consttype', 'array_typeid', 'funcresulttype',
                 'opresulttype', 'typeId', 'refrestype', 'coalescetype', 'casetype', 'minmaxtype', 'type'):
        if name in fields:
            return fields[name]
    return None


def normalize(text, identities, relation):
    if text is None:
        return None

    def visit(value):
        if isinstance(value, list):
            return [visit(item) for item in value]
        if not isinstance(value, tuple):
            return value
        kind, raw = value
        allowed = RULES.get(kind)
        if allowed is None or set(raw) - allowed - VERSION_FIELDS[identities.major].get(kind, set()) - {'location'}:
            raise Unsupported('unsupported resolved expression node or field')
        fields = {}
        for name, item in raw.items():
            if name in ('location', 'list_start', 'list_end'):
                continue
            if name in FIELD_KIND:
                fields[name] = identities.ref(FIELD_KIND[name], item)
            elif name in ('varattno', 'varattnosyn'):
                fields[name] = identities.column(relation, item)
            elif name == 'varnullingrels':
                if item not in (None, ['b']):
                    raise Unsupported('unsupported joined variable')
                fields[name] = item
            elif name in ('opnos', 'opfamilies', 'inputcollids'):
                variants = {'opnos': 'operator', 'opfamilies': 'opfamily', 'inputcollids': 'collation'}
                if not isinstance(item, list) or not item or item[0] != 'o':
                    raise Unsupported('invalid resolved OID vector')
                fields[name] = [identities.ref(variants[name], ident) for ident in item[1:]]
            elif name == 'constvalue':
                fields[name] = identities.constant(raw, item)
            else:
                fields[name] = visit(item)
        if kind in ('RELABELTYPE', 'ARRAYCOERCEEXPR', 'COERCEVIAIO', 'COERCETODOMAIN') or (
                kind == 'FUNCEXPR' and raw.get('funcformat') in (1, 2)):
            start = expression_type(fields.get('arg') or next(iter(fields.get('args') or []), None))
            end = fields.get('resulttype', fields.get('funcresulttype'))
            return {'node': kind, 'fields': fields, 'cast': identities.cast(start, end, kind)}
        return {'node': kind, 'fields': fields}

    try:
        return visit(parse(text))
    except (KeyError, TypeError, IndexError, OverflowError, RecursionError):
        raise Unsupported('invalid or unsupported resolved expression') from None


def datum_bytes(fields, item):
    if fields['constisnull']:
        if item is not None:
            raise Unsupported('invalid null datum')
        return None
    length, numbers = item
    if type(length) is not int or length < 0 or not isinstance(numbers, list):
        raise Unsupported('invalid datum size')
    if len(numbers) != (8 if fields['constbyval'] else length) or length > len(numbers):
        raise Unsupported('unsupported datum storage')
    if any(type(n) is not int or not -128 <= n <= 255 for n in numbers):
        raise Unsupported('invalid datum bytes')
    return bytes(n & 255 for n in numbers[:length])


def digest(value):
    return hashlib.sha256(value).hexdigest()
