#!/usr/bin/env bash
# Exercise portable Compose with only the generated model and credential initializer.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
workspace="$(mktemp -d)"
project="devops-hub-smoke-$(basename "$workspace" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9')"
cleanup() {
  if [[ -f "$workspace/.env" ]]; then
    docker compose --project-name "$project" --env-file "$workspace/.env" \
      -f "$workspace/compose.yaml" down --volumes --remove-orphans || true
  fi
  rm -r -- "$workspace"
}
trap cleanup EXIT
# Use an ephemeral loopback port to avoid colliding with a developer stack.
python3 - "$1" "$workspace/compose.yaml" <<'PY'
import json
import sys
from pathlib import Path

model = json.loads(Path(sys.argv[1]).read_text())
model["services"]["api"]["ports"][0]["published"] = "0"
Path(sys.argv[2]).write_text(json.dumps(model))
PY
cp "$root/scripts/helpers/init_env.py" "$workspace/"
cd "$workspace"
compose=(docker compose --project-name "$project" --env-file .env)
python3 init_env.py . --project-name "$project"
"${compose[@]}" up --no-build --wait --wait-timeout 180
test "$("${compose[@]}" ps --services --status running | sort)" = $'api\nopa\npostgres'
endpoint="$("${compose[@]}" port api 8000)"
curl --fail --silent --show-error "http://$endpoint/health/ready" >/dev/null
curl --fail --silent --show-error "http://$endpoint/health/authorization" >/dev/null
printf 'Portable stack passed readiness and authorization from a clean directory.\n'
