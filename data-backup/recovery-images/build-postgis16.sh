#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
    3.4.3) dockerfile=Dockerfile.postgis16-legacy ;;
    3.6.2) dockerfile=Dockerfile.postgis16 ;;
    *) printf 'Usage: %s 3.4.3|3.6.2 OUTPUT_TAG\n' "$0" >&2; exit 2 ;;
esac
if [[ $# != 2 || -z $2 ]]; then
    printf 'Usage: %s 3.4.3|3.6.2 OUTPUT_TAG\n' "$0" >&2
    exit 2
fi

recipe=$(cd -- "$(dirname -- "$0")" && pwd)
docker build --pull --no-cache --platform linux/amd64 --progress plain \
    --secret "id=pgdg_ca,src=${DATA_BACKUP_BUILD_CA_BUNDLE:-/etc/ssl/certs/ca-certificates.crt}" \
    --tag "$2" --file "$recipe/$dockerfile" "$recipe"
identity=$(docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$2")
[[ $identity =~ ^sha256:[0-9a-f]{64}\ linux/amd64$ ]]
printf '%s\n' "$identity"
