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
  unset DATABASE_URL BACKEND_TOKEN_PEPPER BACKEND_INSTALLATION_ID BACKEND_RESOURCE_KEY
  unset DATABASE_CONNECT_TIMEOUT DATABASE_POOL_SIZE DATABASE_MAX_OVERFLOW
  unset DATABASE_POOL_TIMEOUT DATABASE_POOL_RECYCLE_SECONDS
  unset BACKEND_RESOURCE_KEY_ID API_METRICS_TOKEN BACKEND_ENVIRONMENT BACKEND_OPA_URL
  unset BACKEND_LOCAL_PROVIDER_ENABLED API_COOKIE_SECURE BACKEND_ADVERTISED_HOST
  unset BACKEND_APPROVED_LOCAL_IMAGES BACKEND_DOCKER_URL API_ALLOWED_ORIGINS
  unset BACKEND_POSTGRES_IMAGE BACKEND_TEMPLATE_ROOT BACKEND_GITHUB_ORGANIZATION
  unset BACKEND_GITHUB_TOKEN BACKEND_GITHUB_API_URL BACKEND_GITHUB_WEBHOOK_SECRET
  unset BACKEND_GITHUB_ALLOWED_REPOSITORY_OWNER BACKEND_PREVIEW_OWNER_ID
  unset BACKEND_PREVIEW_TTL_SECONDS DATABASE_URL_FILE BACKEND_TOKEN_PEPPER_FILE API_TRUSTED_HOSTS
  unset BACKEND_INSTALLATION_ID_FILE BACKEND_RESOURCE_KEY_FILE BACKEND_RESOURCE_KEY_ID_FILE
  unset BACKEND_GITHUB_TOKEN_FILE BACKEND_GITHUB_WEBHOOK_SECRET_FILE API_METRICS_TOKEN_FILE
  API_IMAGE=devops-hub-api:local OPA_IMAGE=devops-hub-opa:local \
    docker compose --env-file "$REPO_ROOT/.env" --file "$REPO_ROOT/compose.yaml" \
      --project-directory "$REPO_ROOT" --project-name "${DEVOPS_HUB_PROJECT:-devops-hub}" "$@"
)
