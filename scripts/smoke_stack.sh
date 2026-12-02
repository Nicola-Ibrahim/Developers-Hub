#!/usr/bin/env bash
# Exercise image-based Compose from an isolated directory and generated credentials.
set -euo pipefail
[[ $# -eq 0 ]] || { echo 'Usage: scripts/smoke_stack.sh' >&2; exit 2; }

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
workspace="$(mktemp -d)"
chmod 700 "$workspace"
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
cp "$root/compose.yaml" "$workspace/compose.yaml"
cp "$root/scripts/helpers/init_env.py" "$workspace/"
cd "$workspace"
python3 init_env.py . --project-name "$project"
export API_PORT="$(python3 - <<'PY'
import socket

with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    print(sock.getsockname()[1])
PY
)"
compose=(docker compose --project-name "$project" --env-file .env)
"${compose[@]}" up --no-build --wait --wait-timeout 180
test "$("${compose[@]}" ps --services --status running | sort)" = $'api\nopa\npostgres'
endpoint="$("${compose[@]}" port api 8000)"
curl --fail --silent --show-error "http://$endpoint/health/ready" >/dev/null
curl --fail --silent --show-error "http://$endpoint/health/authorization" >/dev/null
printf 'Portable stack passed readiness and authorization from a clean directory.\n'
