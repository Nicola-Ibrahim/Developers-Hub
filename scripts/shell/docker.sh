#!/usr/bin/env bash
# Shared local Docker guard; no Docker call occurs when sourced.
require_local_docker() {
  local endpoint
  command -v docker >/dev/null 2>&1 || { printf 'Error: Docker CLI is unavailable.\n' >&2; return 1; }
  if [[ -n "${DOCKER_HOST:-}" && -z "${DOCKER_CONTEXT:-}" ]]; then
    endpoint="$DOCKER_HOST"
  else
    endpoint="$(docker context inspect --format '{{.Endpoints.docker.Host}}')" || { printf 'Error: Could not resolve Docker context.\n' >&2; return 1; }
  fi
  case "$endpoint" in
    unix://*) ;;
    *) printf 'Error: This command is local-only; select a Unix-socket Docker context.\n' >&2; return 1 ;;
  esac
  docker info >/dev/null 2>&1 || { printf 'Error: Docker daemon is unavailable.\n' >&2; return 1; }
}

local_compose() (
  unset COMPOSE_FILE COMPOSE_PROFILES COMPOSE_PROJECT_NAME COMPOSE_ENV_FILES
  # Compose must read local runtime values only from the repository .env file.
  unset API_IMAGE OPA_IMAGE API_PORT POSTGRES_IMAGE POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD
  unset PLATFORM_DATABASE_URL PLATFORM_TOKEN_PEPPER PLATFORM_INSTALLATION_ID PLATFORM_RESOURCE_KEY
  unset PLATFORM_RESOURCE_KEY_ID PLATFORM_METRICS_TOKEN PLATFORM_ENVIRONMENT PLATFORM_OPA_URL
  unset PLATFORM_LOCAL_PROVIDER_ENABLED PLATFORM_COOKIE_SECURE PLATFORM_ADVERTISED_HOST
  unset PLATFORM_APPROVED_LOCAL_IMAGES PLATFORM_DOCKER_URL PLATFORM_BROWSER_ALLOWED_ORIGINS
  API_IMAGE=devops-hub-api:local OPA_IMAGE=devops-hub-opa:local \
    docker compose --env-file "$REPO_ROOT/.env" --file "$REPO_ROOT/compose.yaml" \
      --project-directory "$REPO_ROOT" --project-name "${DEVOPS_HUB_PROJECT:-devops-hub}" "$@"
)
