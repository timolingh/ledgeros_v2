#!/bin/bash
set -euo pipefail
ops="$(cd "$(dirname "$0")" && pwd)"
project=ledgeros-server
if [ "${1:-}" = --project ]; then
  project="${2:?Supply an isolated project name}"
  [[ "$project" =~ ^ledgeros-[a-z0-9_-]+$ ]] || { echo 'Invalid project name' >&2; exit 1; }
  shift 2
fi
# The file is data, never sourced. Prevent caller exports from overriding its values.
while IFS='=' read -r key value || [ -n "$key" ]; do
  if [[ "$key" =~ ^[A-Z][A-Z0-9_]*$ ]]; then unset "$key"; fi
done < "$ops/runtime.env"
exec docker compose --project-name "$project" --env-file "$ops/runtime.env" -f "$ops/compose.server.yml" "$@"
