"""Explain additional strict evidence failures without changing acceptance."""
from collections import Counter
import json

import backup
import evidence
import evidence_compare
import recovery
from postgis_diagnostic import query_json, summarize_difference, target_result
from postgis_diagnostic_prepare import CLUSTERS, check

DATABASE_FIELDS = ('owner', 'template', 'allow_connections', 'connection_limit', 'encoding',
                   'collation', 'ctype', 'locale_provider', 'provider_locale', 'tablespace', 'acl')


def database_difference(target, name, expected):
    actual = query_json(target, target.maintenance, evidence.DATABASES).get(name)
    if actual is None or len(actual) != len(expected) or len(expected) != len(DATABASE_FIELDS):
        return {'shape_mismatch': True}
    changed = [key for key, before, after in zip(DATABASE_FIELDS, expected, actual) if before != after]
    result = {'changed_fields': changed}
    if 'acl' in changed:
        acl = query_json(target, target.maintenance, f"""
            SELECT jsonb_build_array(pg_get_userbyid(datdba), datacl IS NULL,
                (SELECT jsonb_agg(a::text ORDER BY a::text COLLATE "C")
                 FROM unnest(acldefault('d',datdba)) a))::text
            FROM pg_database WHERE datname={recovery.literal(name)}
        """)
        if expected[-1] and actual[-1] is None and acl == [expected[0], True, expected[-1]]:
            result['acl'] = 'captured_default_equals_target_catalog_null'
        elif expected[-1] is None and actual[-1] == acl[2]:
            result['acl'] = 'ambiguous_captured_null_to_target_default'
        else:
            result['acl'] = 'unexplained_acl_difference'
    return result


def routine_acl_defaults(query, identities):
    rows = []
    for start in range(0, len(identities), 32):
        names = ','.join(map(recovery.literal, identities[start:start + 32]))
        rows.extend(query(f"""
            SELECT coalesce(jsonb_agg(jsonb_build_array(
                  format('%I.%I(%s)',nspname,proname,pg_get_function_identity_arguments(p.oid)),
                  pg_get_userbyid(proowner), proacl IS NULL,
                  (SELECT jsonb_agg(a::text ORDER BY a::text COLLATE "C")
                   FROM unnest(acldefault('f',proowner)) a), ext.extname)), '[]')::text
            FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            LEFT JOIN pg_depend d ON d.classid='pg_proc'::regclass AND d.objid=p.oid
             AND d.refclassid='pg_extension'::regclass AND d.deptype='e'
            LEFT JOIN pg_extension ext ON ext.oid=d.refobjid
            WHERE format('%I.%I(%s)',nspname,proname,pg_get_function_identity_arguments(p.oid))
                  IN ({names})
        """))
    return {row[0]: row[1:] for row in rows}


def object_explanation(query, expected, actual, major):
    before = {tuple(row[:2]): row for row in expected}
    after = {tuple(row[:2]): row for row in actual}
    changes = {key: (before[key], after[key]) for key in before.keys() & after.keys()
               if before[key] != after[key]}
    routine_names = sorted(key[1] for key, (left, right) in changes.items()
                           if key[0] == 'routine' and left[3] != right[3])
    catalog = routine_acl_defaults(query, routine_names)
    counts, explanations = Counter(), Counter()
    for (kind, identity), (left, right) in changes.items():
        fields = '+'.join(label for i, label in ((2, 'owner'), (3, 'acl'), (4, 'definition_or_flags'))
                          if left[i] != right[i])
        counts[kind + '/' + fields] += 1
        if fields != 'acl':
            if kind == 'constraint' and fields == 'definition_or_flags':
                if evidence_compare.checks_equal(left[4], right[4], major):
                    explanations['constraint_grouping_equivalent'] += 1
            continue
        if kind != 'routine':
            if evidence_compare.default_acl_equal(left, right, query):
                explanations['existing_policy_proves_default_acl'] += 1
            continue
        proof = catalog.get(identity)
        if proof and left[3] and right[3] is None and proof[:3] == [left[2], True, left[3]]:
            label = 'routine_captured_default_equals_target_catalog_null'
        elif proof and left[3] is None and right[3] == proof[2]:
            label = 'routine_ambiguous_captured_null_to_target_default'
        elif left[3] and right[3] is None:
            label = 'routine_explicit_acl_missing_in_restored_catalog'
        elif left[3] is None and right[3]:
            label = 'routine_restored_acl_absent_in_captured_evidence'
        else:
            label = 'routine_explicit_acl_entries_differ'
        if proof and proof[3] in ('postgis', 'postgis_topology', 'postgis_tiger_geocoder'):
            label += '/' + proof[3]
        explanations[label] += 1
    return {'changed_object_fields': dict(counts), 'explanations': dict(explanations)}


def explain(target, metadata, db, major):
    def query(statement):
        return query_json(target, db['name'], statement)
    actual = evidence.database(query, db['extensions'])
    return {
        'database_metadata': database_difference(target, db['name'], metadata['database_metadata'][db['name']]),
        'schema_and_data': summarize_difference(db['evidence'], actual),
        **object_explanation(query, db['evidence']['objects'], actual['objects'], major),
    }


def parsed_index_shape(definition):
    def without_locations(value):
        if isinstance(value, dict):
            return {key: without_locations(item) for key, item in value.items()
                    if key not in ('location', 'stmt_len', 'stmt_location')}
        if isinstance(value, list):
            return [without_locations(item) for item in value]
        return value
    from pglast.parser import parse_sql_json
    tree = json.loads(parse_sql_json(definition))['stmts']
    if len(tree) != 1:
        raise ValueError('expected one index statement')
    return without_locations(tree[0]['stmt']['IndexStmt'])


def index_collations(tree):
    entries = []
    def visit(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in ('collation', 'CollateClause'):
                    entries.append(item)
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)
    visit(tree)
    return entries


def compare_index_definition(before, after):
    try:
        archived = parsed_index_shape(before)
        restored = parsed_index_shape(after)
    except Exception:
        return {'parse_status': 'NOT TESTED'}
    known_fields = {'idxname', 'relation', 'accessMethod', 'tableSpace', 'indexParams',
                    'indexIncludingParams', 'options', 'whereClause', 'unique', 'nulls_not_distinct'}
    differences = {key for key in archived.keys() | restored.keys() if archived.get(key) != restored.get(key)}
    return {'parse_status': 'PASS', 'changed_fields': sorted(differences & known_fields),
            'other_changed_fields': len(differences - known_fields),
            'explicit_collation_clauses_match': index_collations(archived) == index_collations(restored)}


def collation_evidence(target, db):
    actual = query_json(target, db['name'], evidence.OBJECTS)
    by_index = {row[1]: row[4] for row in actual if row[0] == 'index'}
    return {'index_differences': [
        compare_index_definition(row[4], by_index[row[1]]) for row in db['evidence']['objects']
        if row[0] == 'index' and row[1] in by_index and row[4] != by_index[row[1]]
    ]}


def focus(root, inventory, scratch, state, reserve, images, *, restore_errors_only=False, collation_only=False):
    survey = [json.loads(line) for line in (state / 'survey.jsonl').read_text().splitlines()]
    originals = {(row['cluster'], row['dump']): row for row in survey}
    check(len(survey) == len(originals) == 39, 'strict survey is incomplete')
    results = []
    filename = 'restore-errors.json' if restore_errors_only else 'focused.json'
    if collation_only:
        filename = 'collation-evidence.json'
        source = json.loads((state / 'source-catalog.json').read_text())
        collations = {(row['cluster'], row['database']) for row in source['collation']}
    output = state / filename
    for cluster, major in CLUSTERS.items():
        metadata = inventory[cluster]
        for db in recovery.database_inventory(metadata):
            original = originals[cluster, db['file']]
            first_error = original['strict'] == 'FAIL'
            if collation_only:
                if ((cluster, original['database']) not in collations
                        or 'database_evidence_mismatch' not in original.get('failures', [])):
                    continue
            elif not first_error and (restore_errors_only or original['evidence'] != 'FAIL'):
                continue
            def explain_result(target, selected):
                if collation_only:
                    return collation_evidence(target, selected)
                return explain(target, metadata, selected, major)
            result = target_result(root / cluster, metadata, major, images[cluster], scratch,
                                   reserve, db, state, inspect_restored=explain_result, verbose=first_error)
            results.append(result)
            backup.atomic_json(output, results)
            print(json.dumps(result, sort_keys=True), flush=True)
