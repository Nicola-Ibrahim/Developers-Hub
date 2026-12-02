#!/usr/bin/env bash
# Foreground native backend development server and top-level menu.

native_backend() {
  python3 "${REPO_ROOT}/scripts/helpers/local_database.py" --target host --root "$REPO_ROOT" --native >/dev/null || {
    printf 'Backend prerequisites are not configured. Configure loopback PostgreSQL and OPA, and set the token pepper; see docs/platform-dev.md.\n' >&2
    return 1
  }
  cd "$REPO_ROOT" || return 1
  UV_PYTHON_DOWNLOADS=never uv run --offline --frozen --no-sync --no-env-file fastapi dev --host 127.0.0.1 --port 8000 || {
    printf 'Backend launch failed. If its locked environment is missing, run uv sync --frozen from the repository root, then retry.\n' >&2
    return 1
  }
}

native_menu() {
  menu_choose 'Native development' 'Backend API (local PostgreSQL + OPA)'
  case "$MENU_CHOICE" in
    1) menu_run native_backend ;;
    quit|back) return 0 ;;
  esac
}

dev_menu() {
  local choice
  while true; do
    menu_choose 'Development' 'Local Docker services' 'Native backend API' 'Database management' 'Cache cleanup' 'Help and commands'
    choice="$MENU_CHOICE"
    case "$choice" in
      quit|back) return 0 ;;
      1) docker_menu ;;
      2) menu_run native_backend ;;
      3) database_menu || printf 'Database menu returned an error.\\n' >&2 ;;
      4) menu_run cleanup_menu ;;
      5) usage ;;
    esac
    [[ "${MENU_QUIT:-0}" != 1 ]] || return 0
  done
}

database_menu() {
  source "${SCRIPT_DIR}/shell/database.sh"
  db_menu
}
