#!/bin/bash
set -euo pipefail
umask 077
ops="$(cd "$(dirname "$0")" && pwd)"
backup_dir="$(dirname "$ops")/backups"
test -d "$backup_dir"
command -v sha256sum > /dev/null
stage="$(mktemp "$backup_dir/ledgeros-$(date -u +%Y%m%dT%H%M%SZ).XXXXXX")"
"$ops/compose.sh" exec -T db sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$stage"
test -s "$stage"
"$ops/compose.sh" exec -T db pg_restore --list < "$stage" > /dev/null
digest="$(sha256sum "$stage")"
final="$stage.dump"
mv "$stage" "$final"
printf '%s  %s\n' "${digest%% *}" "$final" > "$final.sha256"
printf 'Local backup complete: %s\n' "$final"
