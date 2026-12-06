"""Read PostgreSQL 16 definition evidence for DATA-BACKUP-03 diagnostics."""
from collections import Counter
import json
import re

from pglast.parser import parse_sql_json

from recovery import identifier, literal

SESSION = ("SET LOCAL search_path=pg_catalog; "
           "SET LOCAL standard_conforming_strings=on; "
           "SET LOCAL timezone='UTC'; SET LOCAL datestyle='ISO, YMD'; "
           "SET LOCAL lock_timeout='2s'; SET LOCAL statement_timeout='60s'; ")
COORDINATES = {'location', 'stmt_len', 'stmt_location', 'list_start', 'list_end'}
NODE_FIELDS = {
    'type': {'consttype', 'vartype', 'resulttype', 'array_typeid', 'element_typeid',
             'typeId', 'funcresulttype', 'opresulttype'},
    'operator': {'opno'},
    'function': {'opfuncid', 'funcid', 'hashfuncid', 'negfuncid', 'elemfuncid'},
    'collation': {'constcollid', 'varcollid', 'inputcollid', 'resultcollid', 'array_collid',
                  'collOid', 'funccollid', 'opcollid'},
}
NODE_METADATA = re.compile(r':([a-zA-Z_]+) (-?\d+)(?=\s|})')
NODE_CLASSES = re.compile(r'\{([A-Z][A-Z_]+)(?=\s)')


def parse_shape(sql, statement):
    """Return one expected raw AST with only positional metadata removed."""
    def clean(value):
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items() if key not in COORDINATES}
        if isinstance(value, list):
            return [clean(item) for item in value]
        return value

    statements = json.loads(parse_sql_json(sql))['stmts']
    if len(statements) != 1 or statement not in statements[0]['stmt']:
        raise ValueError('unexpected definition statement')
    return clean(statements[0]['stmt'][statement])


def expression_shape(node):
    """Compare raw PG16 catalog nodes privately, ignoring source coordinates."""
    return re.sub(r':location -?\d+(?=\s|})', ':location -1', node) if node else node


def array_operands(tree):
    """Report scalar-array syntax for diagnostics, retaining constants privately."""
    def visit(value):
        if isinstance(value, dict):
            yield value
            for item in value.values():
                yield from visit(item)
        elif isinstance(value, list):
            for item in value:
                yield from visit(item)

    operands = []
    for node in visit(tree):
        expression = node.get('A_Expr', {})
        if expression.get('kind') not in ('AEXPR_OP_ANY', 'AEXPR_OP_ALL'):
            continue
        right = expression['rexpr']
        casts = Counter()
        constants = []
        for item in visit(right):
            if 'TypeCast' in item:
                cast = item['TypeCast']
                spec = cast['typeName']
                name = tuple(part['String']['sval'] for part in spec.get('names', []))
                arg = next(iter(cast['arg']))
                casts[name, len(spec.get('arrayBounds', [])), bool(spec.get('typmods')), arg] += 1
            if 'A_Const' in item:
                constants.append(item['A_Const'])
        operands.append({'quantifier': expression['kind'], 'casts': casts, 'constants': constants})
    return operands


def expression_evidence(query, *nodes):
    """Resolve referenced types, casts, operators, functions and collations privately."""
    fields = [NODE_METADATA.findall(node) for node in nodes if node]
    identities = {
        category: sorted({int(value) for pairs in fields for field, value in pairs
                          if field in names and int(value) > 0})
        for category, names in NODE_FIELDS.items()
    }
    # Interpolated values are positive OIDs parsed exclusively from catalog nodes.
    def oids(category):
        return ','.join(map(str, identities[category])) or '0'

    resolved = query(f"""
      SELECT jsonb_build_object(
        'types', (SELECT jsonb_agg(jsonb_build_array(t.oid,n.nspname,t.typname,
               t.typtype,t.typelem,t.typbasetype,t.typtypmod,t.typcollation) ORDER BY t.oid)
          FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
          WHERE t.oid IN ({oids('type')}) OR t.oid IN
            (SELECT typelem FROM pg_type WHERE oid IN ({oids('type')}))),
        'casts', (SELECT jsonb_agg(jsonb_build_array(castsource,casttarget,castcontext,castmethod,castfunc)
               ORDER BY castsource,casttarget) FROM pg_cast
          WHERE castsource IN ({oids('type')}) AND casttarget IN ({oids('type')})),
        'operators', (SELECT jsonb_agg(jsonb_build_array(o.oid,n.nspname,o.oprname,
               o.oprleft,o.oprright,o.oprcode::oid,o.oprresult,o.oprcanmerge,o.oprcanhash,
               (SELECT jsonb_agg(jsonb_build_array(fn.nspname,f.opfname,a.amopstrategy) ORDER BY f.oid)
                FROM pg_amop a JOIN pg_opfamily f ON f.oid=a.amopfamily
                JOIN pg_namespace fn ON fn.oid=f.opfnamespace WHERE a.amopopr=o.oid))
             ORDER BY o.oid)
          FROM pg_operator o JOIN pg_namespace n ON n.oid=o.oprnamespace
          WHERE o.oid IN ({oids('operator')})),
        'functions', (SELECT jsonb_agg(jsonb_build_array(p.oid,n.nspname,p.proname,
               p.proargtypes::text,p.prorettype,p.provolatile,p.proisstrict) ORDER BY p.oid)
          FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
          WHERE p.oid IN ({oids('function')})),
        'collations', (SELECT jsonb_agg(jsonb_build_array(c.oid,n.nspname,c.collname,
               c.collprovider,c.collisdeterministic,c.collversion,pg_collation_actual_version(c.oid))
               ORDER BY c.oid)
          FROM pg_collation c JOIN pg_namespace n ON n.oid=c.collnamespace
          WHERE c.oid IN ({oids('collation')})))::text
    """)
    return {
        'resolved': resolved,
        'nodes': [sorted(set(NODE_CLASSES.findall(node))) if node else [] for node in nodes],
        'quantifiers': [re.findall(r':useOr (true|false)(?=\s|})', node or '') for node in nodes],
        'array_types': [
            re.findall(r':array_typeid (\d+) :array_collid (\d+) :element_typeid (\d+)', node or '')
            for node in nodes
        ],
        'relabel_formats': [sorted(set(re.findall(r':relabelformat (\d+)(?=\s|})', node or '')))
                            for node in nodes],
        'typmods': [sorted({int(v) for f, v in NODE_METADATA.findall(node or '')
                            if f.lower().endswith('typmod')}) for node in nodes],
        'same': len(nodes) == 2 and expression_shape(nodes[0]) == expression_shape(nodes[1]),
    }


# Metadata and expression columns read together from the same immutable snapshot.
CATALOG = {
    'constraint': """
      SELECT jsonb_build_array(to_jsonb(k)-'oid'-'conname'-'conbin', k.conbin::text)::text
      FROM pg_constraint k WHERE k.conrelid={table} AND k.conname={name}
    """,
    'index': """
      SELECT jsonb_build_array(
        jsonb_build_array(to_jsonb(i)-'indexrelid'-'indexprs'-'indpred',
          c.relam, c.reloptions, c.reltablespace, c.relkind, c.relpersistence,
          (SELECT jsonb_agg(a.attoptions ORDER BY a.attnum) FROM pg_attribute a
           WHERE a.attrelid=i.indexrelid AND a.attnum>0)),
        i.indexprs::text,i.indpred::text)::text
      FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid
      WHERE i.indrelid={table} AND i.indexrelid={name}::regclass
    """,
    'trigger': """
      SELECT jsonb_build_array(to_jsonb(t)-'oid'-'tgname'-'tgqual',t.tgqual::text)::text
      FROM pg_trigger t WHERE t.tgrelid={table} AND t.tgname={name}
    """,
}


def read_catalog(kind, table, name):
    return CATALOG[kind].format(table=f'{literal(table)}::regclass', name=literal(name))


def compare_definitions(target, database, kind, table, name, captured):
    """Rebind one captured definition beside its restored catalog snapshot.

    Always roll back. The caller must pass a disposable PG16 recovery target.
    The returned catalog data stays private and never changes verifier state.
    """
    if target.storage is None or not target.storage.name.startswith('data-recovery-db-'):
        raise ValueError('definition rebinding requires a managed recovery target')
    before = read_catalog(kind, table, name)
    if kind == 'constraint':
        parse_shape(f'ALTER TABLE {table} ADD CONSTRAINT {identifier(name)} {captured}', 'AlterTableStmt')
        drop = f'ALTER TABLE {table} DROP CONSTRAINT {identifier(name)}'
        create = f'ALTER TABLE {table} ADD CONSTRAINT {identifier(name)} {captured}'
    elif kind == 'index':
        parse_shape(captured, 'IndexStmt')
        drop = f'DROP INDEX {name}'
        create = captured
    elif kind == 'trigger':
        parse_shape(captured, 'CreateTrigStmt')
        drop = f'DROP TRIGGER {identifier(name)} ON {table}'
        create = captured
    else:
        raise ValueError('unsupported object category')

    result = target.query(database, f'BEGIN; {SESSION}{before}; {drop}; {create}; {before}; ROLLBACK;')
    lines = result.splitlines()
    if len(lines) != 2:
        raise ValueError('missing or ambiguous catalog evidence')
    restored, rebound = map(json.loads, lines)
    def query(statement):
        return json.loads(target.query(database, 'BEGIN READ ONLY; ' + SESSION + statement))

    expressions = [expression_evidence(query, left, right)
                   for left, right in zip(restored[1:], rebound[1:], strict=True)]
    return {
        'metadata_same': restored[0] == rebound[0],
        'expressions': expressions,
        'restored_metadata': restored[0],
        'rebound_metadata': rebound[0],
    }
