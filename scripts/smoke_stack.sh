#!/usr/bin/env bash
# Exercise the image-based Compose stack with root .env or process-provided values.
set -euo pipefail
[[ $# -eq 0 ]] || { echo 'Usage: scripts/smoke_stack.sh' >&2; exit 2; }
unset COMPOSE_FILE COMPOSE_PROFILES COMPOSE_PROJECT_NAME COMPOSE_ENV_FILES

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
workspace="$(mktemp -d)"
chmod 700 "$workspace"
project="devops-hub-smoke-$(basename "$workspace" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9')"
environment_file="$root/.env"
if [[ ! -f "$environment_file" ]]; then
  environment_file=/dev/null
fi
compose=(
  docker compose
  --project-name "$project"
  --env-file "$environment_file"
  --file "$root/compose.yaml"
  --project-directory "$root"
)
cleanup() {
  "${compose[@]}" down --volumes --remove-orphans || true
  rm -r -- "$workspace"
}
trap cleanup EXIT

# Use an ephemeral loopback port to avoid colliding with a developer stack.
export API_PORT="$(python3 - <<'PY'
import socket

with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    print(sock.getsockname()[1])
PY
)"
"${compose[@]}" up --no-build --wait --wait-timeout 180
test "$("${compose[@]}" ps --services --status running | sort)" = $'api\nopa\npostgres\nredis\ntask-scheduler\ntask-worker'
endpoint="$("${compose[@]}" port api 8000)"
curl --fail --silent --show-error "http://$endpoint/health/ready" >/dev/null
curl --fail --silent --show-error "http://$endpoint/health/authorization" >/dev/null
for attempt in $(seq 1 60); do
  if "${compose[@]}" logs --no-color task-worker 2>/dev/null | grep -q 'shared.outbox.publish_due'; then
    printf 'Portable stack passed readiness, authorization and scheduled Taskiq execution.\n'
    exit 0
  fi
  sleep 1
done
echo 'Taskiq worker did not execute the scheduled outbox relay task.' >&2
"${compose[@]}" logs --no-color task-scheduler task-worker >&2
exit 1
