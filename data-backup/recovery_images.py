"""Approve local image identities and match the complete captured inventory."""
import json
import re

from restore_errors import CONFLICTING, OBSOLETE


IMAGE_ID = re.compile(r'sha256:[a-f0-9]{64}')
CLUSTER_ID = re.compile(r'[a-z0-9][a-z0-9_-]{0,62}')


class ImageError(RuntimeError):
    """Fixed category for policy or platform failures."""


# pg_dump restores extensions through CREATE EXTENSION without VERSION. A
# supported fresh default and its prerequisite contract are both necessary.
PROFILE_SQL = """
SELECT jsonb_build_object(
 'major', current_setting('server_version_num')::integer / 10000,
 'extensions', coalesce(jsonb_object_agg(a.name,
   jsonb_build_array(a.default_version, v.schema, coalesce(v.requires, '{}'))), '{}')
)::text
FROM pg_available_extensions a
JOIN pg_available_extension_versions v ON v.name=a.name AND v.version=a.default_version
"""


# Older packages can have the same default SQL version and different routine
# inventories because their build-time GEOS versions differ. The known legacy
# archive requires the old members and has standalone versions of these three
# newer signatures. Probe actual installed objects in an empty disposable DB.
def legacy_postgis_contract():
    expected = [(signature, True) for signature in sorted(OBSOLETE)]
    expected += [(signature, False) for signature in sorted(CONFLICTING)]
    rows = ', '.join(f"('public.{signature.replace('geometry', 'public.geometry')}', {want})"
                     for signature, want in expected)
    return f"""SELECT bool_and(CASE WHEN required THEN EXISTS (
      SELECT FROM pg_depend d JOIN pg_extension e ON e.oid=d.refobjid
      WHERE d.classid='pg_proc'::regclass AND d.objid=to_regprocedure(signature)
      AND d.refclassid='pg_extension'::regclass AND d.deptype='e'
      AND e.extname='postgis'
    ) ELSE to_regprocedure(signature) IS NULL END)::text
    FROM (VALUES {rows}) checks(signature, required)
    """


def approved_images(images, clusters):
    if (not isinstance(images, dict) or set(images) != set(clusters)
            or not all(isinstance(name, str) and CLUSTER_ID.fullmatch(name) for name in clusters)):
        raise ImageError('invalid_image_policy')
    result = {}
    for cluster, values in images.items():
        values = [values] if isinstance(values, str) else values
        if (not isinstance(values, list) or not values
                or not all(isinstance(image, str) and IMAGE_ID.fullmatch(image) for image in values)
                or len(values) != len(set(values))):
            raise ImageError('invalid_image_policy')
        result[cluster] = values
    return result


def engine_platform(docker):
    result = json.loads(docker('version', '--format', '{{json .Server}}'))
    platform = result.get('Os'), result.get('Arch')
    if platform not in (('linux', 'amd64'), ('linux', 'arm64')):
        raise ImageError('unsupported_engine_platform')
    return platform


def verify_identity(docker, image, platform):
    output = docker('image', 'inspect', '--format', '{{json .}}', image)
    actual = json.loads(output)
    if actual.get('Id') != image:
        raise ImageError('image_identity_mismatch')
    if (actual.get('Os'), actual.get('Architecture')) != platform:
        raise ImageError('image_architecture_mismatch')
    allowed_variants = ('', 'v8') if platform[1] == 'arm64' else ('',)
    if actual.get('Variant', '') not in allowed_variants:
        raise ImageError('image_architecture_mismatch')


def extension_inventory(extensions):
    if not isinstance(extensions, list):
        raise ImageError('invalid_extension_inventory')
    names = {}
    for item in extensions:
        if (not isinstance(item, dict) or set(item) != {'name', 'version', 'schema'}
                or not all(isinstance(value, str) and value for value in item.values())
                or item['name'] in names):
            raise ImageError('invalid_extension_inventory')
        names[item['name']] = item['version'], item['schema']
    if 'plpgsql' not in names:
        # The approved PostgreSQL images install plpgsql in their seed
        # databases. Dropping it would alter the archive restore semantics.
        raise ImageError('unsupported_extension_inventory')
    return names


def compatibility(profile, major, inventory, *, check_legacy_contract=True):
    if profile['major'] != major:
        return 'postgres_major_mismatch'
    available = profile['extensions']
    for name, (version, schema) in inventory.items():
        spec = available.get(name)
        if spec is None:
            return 'extension_unavailable'
        default, fixed_schema, required = spec
        if default != version:
            return 'extension_version_mismatch'
        if fixed_schema is not None and fixed_schema != schema:
            return 'extension_schema_mismatch'
        if not set(required) <= inventory.keys():
            return 'extension_dependency_mismatch'
    if (check_legacy_contract and inventory.get('postgis', (None,))[0] == '3.4.3'
            and profile.get('legacy_postgis') is not True):
        return 'legacy_postgis_contract_mismatch'
    return 'PASS'
