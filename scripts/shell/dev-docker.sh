#!/usr/bin/env bash
# Local Compose operations and interactive service routing.

docker_start() {
  local api_only=false
  if [[ $# -eq 1 && "$1" == '--api-only' ]]; then
    api_only=true
  elif [[ $# -ne 0 ]]; then
    fail 'up accepts only --api-only' 2
    return $?
  fi
  require_doppler_ready || return 1
  require_local_docker || return 1
  if [[ "$api_only" == true ]]; then
    local_compose build api opa || { fail 'Could not build local Compose images.'; return 1; }
  else
    local_compose build api opa infrastructure-worker || {
      fail 'Could not build local Compose images.'
      return 1
    }
  fi
  if ! local_compose up -d --wait postgres; then
    local_compose stop postgres >/dev/null 2>&1 || true
    fail 'PostgreSQL rejected the configured credentials. For an existing volume, restore its original POSTGRES_PASSWORD and matching DATABASE_URL; do not delete the volume or generate new credentials.'
    return 1
  fi
  if [[ "$api_only" == true ]]; then
    local_compose stop task-worker task-scheduler infrastructure-worker infrastructure-scheduler redis >/dev/null 2>&1 || true
    local_compose up -d --wait --remove-orphans postgres opa migrate api || {
      fail 'API-only Compose startup or migration failed. Check the migrate and api logs; credentials are not printed by this command.'
      return 1
    }
    printf 'API-only services passed Compose readiness. API: http://127.0.0.1:8000/health/ready\n'
    return 0
  fi
  local_compose up -d --wait --remove-orphans || {
    fail 'Compose startup or migration failed. Check the migrate and api logs with the Local Docker menu; credentials are not printed by this command.'
    return 1
  }
  printf 'Full platform services passed Compose readiness. API: http://127.0.0.1:8000/health/ready\n'
}

docker_cli() {
  local action="$1"; shift
  case "$action" in
    up) docker_start "$@" ;;
    down)
      [[ $# -eq 0 ]] || { fail 'down takes no options' 2; return $?; }
      require_doppler_ready && require_local_docker && local_compose down --remove-orphans || { fail 'Compose shutdown failed.'; return 1; } ;;
    status)
      [[ $# -eq 0 ]] || { fail 'status takes no options' 2; return $?; }
      require_doppler_ready && require_local_docker && local_compose ps || { fail 'Could not read Compose status.'; return 1; } ;;
    logs)
      [[ $# -eq 1 ]] || { fail 'logs requires exactly one allowlisted service' 2; return $?; }
      case "$1" in api|migrate|opa|postgres|redis|task-worker|task-scheduler|infrastructure-worker|infrastructure-scheduler) ;; *) fail "service is not allowlisted: $1" 2; return $? ;; esac
      require_doppler_ready && require_local_docker && local_compose logs --follow "$1" || { fail 'Could not read service logs.'; return 1; } ;;
  esac
}

docker_menu() {
  local choice selected index
  local -a services
  services=(api postgres redis opa migrate task-worker task-scheduler infrastructure-worker infrastructure-scheduler)
  while true; do
    menu_choose 'Local Docker' 'Start full platform' 'Stop services' 'Service status' 'Follow service logs'
    choice="$MENU_CHOICE"
    case "$choice" in
      quit|back) return 0 ;;
      1)
        menu_run docker_start ;;
      2) menu_run docker_cli down ;;
      3) menu_run docker_cli status ;;
      4)
        menu_choose 'Choose a service' api postgres redis opa migrate task-worker task-scheduler infrastructure-worker infrastructure-scheduler
        selected="$MENU_CHOICE"
        case "$selected" in
          quit) return 0 ;;
          back) continue ;;
          *) index=$((selected - 1)); menu_run docker_cli logs "${services[$index]}" ;;
        esac ;;
    esac
  done
}
