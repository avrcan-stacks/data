"""Comparison policy v1 for immutable legacy database evidence.

Only identical PostgreSQL parse trees (apart from source locations) and a
proven explicit-default -> catalog-NULL ACL transition can relax exact equality.
No evidence is mutated, no SQL from CHECK definitions is executed.
"""
import json

POLICY = 'legacy-representation-v1'
PARSER_VERSION = 'v8.9'
# Deliberately bounded expression vocabulary. New parser nodes need review.
NODES = frozenset('''AlterTableStmt AlterTableCmd Constraint A_Expr A_Const
    ColumnRef String Integer Float Boolean BitString BoolExpr NullTest BooleanTest
    TypeCast TypeName FuncCall CollateClause A_ArrayExpr A_Indirection A_Indices
    CaseExpr CaseWhen CoalesceExpr MinMaxExpr SQLValueFunction RowExpr'''.split())
MAX_DEFINITION = 65536


def _tree(value):
    if isinstance(value, dict):
        if any(key[0].isupper() and key not in NODES for key in value):
            raise ValueError('unsupported parse node')
        return {key: _tree(item) for key, item in value.items() if key != 'location'}
    if isinstance(value, list):
        return [_tree(item) for item in value]
    return value


def check_tree(definition, major):
    """Return a structural CHECK definition, or None on any unsupported input.

    This is syntax equivalence in the same relation/catalog context, not an
    algebraic equivalence prover. The PG18 grammar is restricted to this shared
    expression subset for 16/18/19; unsupported syntax remains exact-only.
    """
    if major not in (16, 18, 19) or not isinstance(definition, str):
        return None
    if len(definition) > MAX_DEFINITION or not definition.startswith('CHECK ('):
        return None
    try:
        import pglast
        from pglast.parser import parse_sql_json, get_postgresql_version
        if pglast.__version__ != PARSER_VERSION or get_postgresql_version() != (18, 6):
            return None
        parsed = json.loads(parse_sql_json(
            'ALTER TABLE comparison_relation ADD CONSTRAINT comparison_check ' + definition))
        statements = parsed['stmts']
        if len(statements) != 1:
            return None
        stmt = statements[0]['stmt']['AlterTableStmt']
        commands = stmt['cmds']
        if len(commands) != 1:
            return None
        command = commands[0]['AlterTableCmd']
        constraint = command['def']['Constraint']
        if command['subtype'] != 'AT_AddConstraint' or constraint['contype'] != 'CONSTR_CHECK':
            return None
        if constraint.get('conname') != 'comparison_check' or 'raw_expr' not in constraint:
            return None
        # Keep the entire statement and every constraint attribute; only byte
        # offsets are irrelevant. Statement length/offset are outside stmt.
        return _tree(statements[0]['stmt'])
    except Exception:
        # Parser errors can contain SQL; never propagate their values.
        return None


def checks_equal(expected, actual, major):
    first = check_tree(expected, major)
    return first is not None and first == check_tree(actual, major)


def _literal(value):
    return "'" + value.replace("'", "''") + "'"


def default_acl_equal(expected, actual, query):
    """Prove the two confirmed object classes using PG's own default semantics.

    Legacy capture collapses empty ACLs to NULL. Thus a captured NULL cannot be
    expanded safely; only an explicit captured default can be proven equivalent
    to a restored catalog NULL. All other ACL representations remain exact.
    """
    kind, name, owner, acl, extra = expected
    if not isinstance(acl, list) or not acl or actual[3] is not None:
        return False
    if not all(isinstance(item, str) for item in acl):
        return False
    if kind == 'schema' and extra is None:
        source = 'pg_namespace'
        owner_column, acl_column = 'nspowner', 'nspacl'
        predicate = 'quote_ident(nspname)=' + _literal(name)
        acl_type = "'n'"
    elif kind == 'relation' and isinstance(extra, str) and extra.split(':')[0] in ('r', 'p', 'v', 'm', 'f', 'S'):
        source = 'pg_class JOIN pg_namespace n ON n.oid=relnamespace'
        owner_column, acl_column = 'relowner', 'relacl'
        predicate = ("format('%I.%I',nspname,relname)=" + _literal(name)
                     + ' AND relkind::text=' + _literal(extra.split(':')[0]))
        acl_type = "CASE WHEN relkind='S' THEN 's' ELSE 'r' END"
    else:
        return False
    statement = f"""SELECT coalesce(jsonb_agg(jsonb_build_array(
        pg_get_userbyid({owner_column}), {acl_column} IS NULL,
        (SELECT jsonb_agg(a::text ORDER BY a::text COLLATE "C")
         FROM unnest(acldefault(({acl_type})::"char",{owner_column})) a)
        )), '[]')::text FROM {source} WHERE {predicate}"""
    try:
        # Query is executed only against the disposable restored target. SQL
        # string literal interpretation is fixed by the caller's transaction.
        proof = query(statement)
        return proof == [[owner, True, acl]]
    except Exception:
        return False


def database_equal(expected, actual, major, query, *, proven_definitions=None):
    """Compare without mutation. Unknown categories, order, and flags stay exact."""
    if expected == actual:
        return True
    if major not in (16, 18, 19):
        return False
    if not isinstance(expected, dict) or not isinstance(actual, dict) or expected.keys() != actual.keys():
        return False
    if 'objects' not in expected or any(expected[k] != actual[k] for k in expected if k != 'objects'):
        return False
    first, second = expected['objects'], actual['objects']
    if not isinstance(first, list) or not isinstance(second, list) or len(first) != len(second):
        return False
    identities = []
    for row in first:
        if not isinstance(row, list) or len(row) != 5 or not all(isinstance(x, str) for x in row[:3]):
            return False
        identities.append(tuple(row[:2]))
    if len(set(identities)) != len(identities):
        return False
    for left, right in zip(first, second):
        if not isinstance(right, list) or len(right) != 5 or left[:3] != right[:3]:
            return False
        if left == right:
            continue
        if left[4] != right[4]:
            if proven_definitions is not None:
                if tuple(left[:2]) not in proven_definitions:
                    return False
            elif left[0] != 'constraint' or not checks_equal(left[4], right[4], major):
                return False
        if left[3] != right[3] and not default_acl_equal(left, right, query):
            return False
    return True


def historical_semantics_missing(expected, actual, major, query):
    """Classify a legacy definition-only mismatch without accepting it."""
    if major not in (16, 18, 19) or 'objects' not in actual:
        return False
    unresolved = set()
    for left, right in zip(expected['objects'], actual['objects']):
        if left[:2] == right[:2] and left[4] != right[4] and left[0] in ('constraint', 'index', 'trigger'):
            if left[0] == 'constraint' and checks_equal(left[4], right[4], major):
                unresolved.add(tuple(left[:2]))
                continue
            if not potential_representation(left[0], left[4], right[4]):
                return False
            unresolved.add(tuple(left[:2]))
    return bool(unresolved) and database_equal(expected, actual, major, query, proven_definitions=unresolved)


def potential_representation(kind, first, second):
    """Recognize only the diagnostic spelling families for failure reporting."""
    from postgis_final_probe import parse_shape

    def array_form(value):
        if isinstance(value, dict):
            cast = value.get('TypeCast')
            if cast and 'A_ArrayExpr' in cast['arg']:
                spec = cast['typeName']
                if spec.get('arrayBounds') == [{'Integer': {'ival': -1}}] and not spec.get('typmods'):
                    elements = cast['arg']['A_ArrayExpr'].get('elements', [])
                    if elements and all('TypeCast' in item for item in elements):
                        scalar = {k: v for k, v in spec.items() if k != 'arrayBounds'}
                        return {'A_ArrayExpr': {'elements': [
                            {'TypeCast': {'arg': item, 'typeName': scalar}} for item in elements]}}
            return {k: array_form(v) for k, v in value.items()}
        if isinstance(value, list):
            return [array_form(v) for v in value]
        return value

    try:
        if not all(isinstance(s, str) and len(s) <= MAX_DEFINITION for s in (first, second)):
            return False
        if kind == 'trigger':
            return parse_shape(first, 'CreateTrigStmt') == parse_shape(second, 'CreateTrigStmt')
        statement = 'IndexStmt'
        if kind == 'constraint':
            statement = 'AlterTableStmt'
            first, second = ('ALTER TABLE legacy_evidence ADD CONSTRAINT legacy_check ' + s for s in (first, second))
        return array_form(parse_shape(first, statement)) == array_form(parse_shape(second, statement))
    except Exception:
        # A parser exception can contain archived SQL.
        return False


def database_metadata_equal(name, expected, actual, query):
    """Prove only explicit captured database defaults against catalog NULL."""
    if expected == actual:
        return True
    if (not isinstance(expected, list) or not isinstance(actual, list)
            or len(expected) != 11 or len(actual) != 11 or expected[:-1] != actual[:-1]
            or not isinstance(expected[0], str) or not isinstance(expected[-1], list)
            or not expected[-1] or not all(isinstance(entry, str) for entry in expected[-1])
            or actual[-1] is not None):
        return False
    statement = f"""SELECT coalesce(jsonb_agg(jsonb_build_array(
        pg_get_userbyid(datdba), datacl IS NULL,
        (SELECT jsonb_agg(a::text ORDER BY a::text COLLATE "C")
         FROM unnest(acldefault('d',datdba)) a)
        )), '[]')::text FROM pg_database WHERE datname={_literal(name)}"""
    try:
        return query(statement) == [[expected[0], True, expected[-1]]]
    except Exception:
        return False
