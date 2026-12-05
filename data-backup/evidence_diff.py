"""Value-free diagnostics. These summaries never decide verification success."""
from collections import Counter, defaultdict
import hashlib
import json

LIMIT = 20
OBJECT_KINDS = frozenset(('schema', 'relation', 'column', 'routine', 'type',
    'large_object', 'constraint', 'index', 'view', 'column_default', 'trigger',
    'policy', 'default_acl', 'foreign_server', 'foreign_wrapper'))


def token(value):
    # Hash identifiers only, never definitions, ACLs, data or sample digests.
    return hashlib.sha256(json.dumps(value, ensure_ascii=True).encode()).hexdigest()[:20]


def context_name(value):
    # Database names are explicitly permitted context; bound and JSON-escape them.
    return value if isinstance(value, str) and len(value) <= 128 else {'identifier_token': token(value)}


def rows(expected, actual, category):
    """Count differing identities, with bounded details and no evidence values."""
    def key(row):
        if category == 'objects':
            if not isinstance(row, list) or len(row) != 5 or row[0] not in OBJECT_KINDS or not isinstance(row[1], str):
                raise ValueError
            return row[0], row[1]
        if category == 'samples':
            if not isinstance(row, list) or len(row) != 3 or not isinstance(row[0], str):
                raise ValueError
            return ('sample', row[0])
        if not isinstance(row, dict) or not isinstance(row.get('name'), str):
            raise ValueError
        return ('extension', row['name'])

    if not isinstance(expected, list) or not isinstance(actual, list):
        return {'category': category, 'type': 'shape_changed', 'count': 1}
    try:
        left, right = defaultdict(list), defaultdict(list)
        for row in expected:
            left[key(row)].append(row)
        for row in actual:
            right[key(row)].append(row)
    except (ValueError, TypeError):
        return {'category': category, 'type': 'unsupported_shape', 'count': 1}
    counts = Counter()
    details = []
    for identity in sorted(left.keys() | right.keys()):
        a, b = left.get(identity, []), right.get(identity, [])
        change = 'unexpected' if not a else 'missing' if not b else 'changed' if a != b else None
        if change:
            counts[change] += 1
            detail = {'kind': identity[0], 'identifier_token': token(identity), 'type': change}
            if len(a) == len(b) == 1:
                if category == 'objects':
                    detail['fields'] = [name for i, name in ((2, 'owner'), (3, 'acl'), (4, 'definition_or_flags')) if a[0][i] != b[0][i]]
                elif category == 'samples':
                    detail['fields'] = [name for i, name in ((1, 'sample_count'), (2, 'sample_digest')) if a[0][i] != b[0][i]]
                else:
                    detail['fields'] = [name for name in ('version', 'schema') if a[0].get(name) != b[0].get(name)]
            if len(details) < LIMIT:
                details.append(detail)
    # Compare complete rows as a multiset for diagnosis only. Equality still fails.
    canonical = lambda row: json.dumps(row, sort_keys=True, ensure_ascii=True)
    ordering_only = Counter(map(canonical, expected)) == Counter(map(canonical, actual))
    return {'category': category, 'type': 'ordering_only' if ordering_only else 'entries_differ',
            'expected_count': len(expected), 'actual_count': len(actual),
            'positions_differ': sum(a != b for a, b in zip(expected, actual)) + abs(len(expected) - len(actual)),
            'counts': dict(counts), 'duplicate_identities_expected': sum(len(v) > 1 for v in left.values()),
            'duplicate_identities_actual': sum(len(v) > 1 for v in right.values()),
            'details': details, 'details_omitted': sum(counts.values()) - len(details)}


def database(expected, actual):
    if not isinstance(expected, dict) or not isinstance(actual, dict):
        return [{'category': 'database_evidence', 'type': 'shape_changed', 'count': 1}]
    result = []
    for category in ('objects', 'samples', 'cron'):
        if category not in expected and category not in actual:
            continue
        if category not in expected or category not in actual:
            result.append({'category': category, 'type': 'missing' if category not in actual else 'unexpected', 'count': 1})
        elif expected[category] != actual[category]:
            if category in ('objects', 'samples'):
                result.append(rows(expected[category], actual[category], category))
            else:
                a, b = expected[category], actual[category]
                fields = [name for i, name in ((0, 'job_count'), (1, 'job_digest')) if a[i] != b[i]] if isinstance(a, list) and isinstance(b, list) and len(a) == len(b) == 2 else ['shape']
                result.append({'category': 'cron', 'type': 'changed', 'count': 1, 'fields': fields})
    # Unknown keys must also fail; never echo their arbitrary names or values.
    unknown = (expected.keys() | actual.keys()) - {'objects', 'samples', 'cron'}
    changed = sum(k not in expected or k not in actual or expected[k] != actual[k] for k in unknown)
    if changed:
        result.append({'category': 'unknown', 'type': 'changed', 'count': changed})
    return result
