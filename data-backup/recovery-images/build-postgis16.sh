#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 3 || ! $1 =~ ^sha256:[0-9a-f]{64}$ ]]; then
    printf 'Usage: %s sha256:BASE_IMAGE_ID 3.4.3|3.6.2 OUTPUT_TAG\n' "$0" >&2
    exit 2
fi
parent_id=$1
case "$2" in
    3.4.3)
        upstream=postgis/postgis@sha256:44126d872ac91993766c341e369c539e8196614321765d36a6f1bab0419a5fa5
        [[ $(docker image inspect --format '{{.Id}}' "$upstream") == "$parent_id" ]]
        dockerfile=Dockerfile.postgis16-legacy
        ;;
    3.6.2) dockerfile=Dockerfile.postgis16 ;;
    *) exit 2 ;;
esac
output_tag=$3
recipe=$(cd -- "$(dirname -- "$0")" && pwd)
[[ $(docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$parent_id") == "$parent_id linux/amd64" ]]
# A unique local alias makes the inspected image available to Docker's builder.
build_ref="data-backup-postgis-build-parent:$(cat /proc/sys/kernel/random/uuid)"
docker image tag "$parent_id" "$build_ref"
trap 'docker image rm "$build_ref" >/dev/null' EXIT
[[ $(docker image inspect --format '{{.Id}}' "$build_ref") == "$parent_id" ]]
docker build --pull=false --platform linux/amd64 \
    --secret "id=pgdg_ca,src=${DATA_BACKUP_BUILD_CA_BUNDLE:-/etc/ssl/certs/ca-certificates.crt}" \
    --build-arg "POSTGIS_BASE=$build_ref" \
    -t "$output_tag" -f "$recipe/$dockerfile" "$recipe"
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$output_tag"
