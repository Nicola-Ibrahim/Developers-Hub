#!/usr/bin/env python3
"""Fail-closed validation for local Compose database commands (stdlib only)."""

import argparse
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit


class InvalidConfiguration(Exception):
    pass


def _dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        raise InvalidConfiguration(".env could not be read") from None
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            raise InvalidConfiguration("Unsupported .env syntax")
        match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)", stripped)
        if not match:
            raise InvalidConfiguration("Unsupported .env syntax")
        key, raw = match.groups()
        if "${" in raw or re.search(r"\$[A-Za-z_]", raw):
            raise InvalidConfiguration("Interpolated .env values are unsupported")
        if raw.startswith(("'", '"')):
            quote = raw[0]
            if len(raw) < 2 or raw[-1] != quote:
                raise InvalidConfiguration("Unsupported .env quoting")
            value = raw[1:-1]
            if quote == '"' and "\\" in value:
                raise InvalidConfiguration("Escaped .env values are unsupported")
        else:
            value = raw.split(" #", 1)[0].rstrip()
            if any(char in value for char in ("'", '"', "`", "\\")):
                raise InvalidConfiguration("Unsupported .env value syntax")
        values[key.upper()] = value
    return values


def _database_url(values: dict[str, str]) -> str:
    if any(key.endswith("_FILE") for key in values) or "DATABASE_URL_FILE" in os.environ:
        raise InvalidConfiguration("Compose database commands require DATABASE_URL directly")
    for name in ("PGSERVICE", "PGSERVICEFILE", "PGHOSTADDR"):
        if name in values or name in os.environ:
            raise InvalidConfiguration("Compose configuration refuses libpq redirection variables")
    value = values.get("DATABASE_URL")
    if not value:
        raise InvalidConfiguration(".env or the process environment must configure DATABASE_URL")
    return value


def _validate_database(values: dict[str, str], value: str) -> None:
    try:
        parsed = urlsplit(value)
        port = parsed.port
        username = unquote(parsed.username or "")
        password = unquote(parsed.password or "")
        database = unquote(parsed.path.lstrip("/"))
    except (ValueError, UnicodeError):
        raise InvalidConfiguration("The configured database URL is invalid") from None
    if parsed.scheme not in {"postgresql", "postgresql+psycopg"}:
        raise InvalidConfiguration("The configured database must use PostgreSQL with psycopg")
    if parsed.hostname != "postgres" or port != 5432 or parsed.query or parsed.fragment:
        raise InvalidConfiguration("Compose migrations require postgres:5432")
    if not username or not database:
        raise InvalidConfiguration("The configured database URL is incomplete")

    postgres_user = values.get("POSTGRES_USER", "platform")
    postgres_password = values.get("POSTGRES_PASSWORD", "")
    postgres_database = values.get("POSTGRES_DB", "platform")
    if not postgres_password:
        raise InvalidConfiguration(".env must configure POSTGRES_PASSWORD")
    if username != postgres_user or database != postgres_database:
        raise InvalidConfiguration(
            "DATABASE_URL user/database must match POSTGRES_USER and POSTGRES_DB"
        )
    if password != postgres_password:
        raise InvalidConfiguration("DATABASE_URL password must match POSTGRES_PASSWORD")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args()
    try:
        values = _dotenv(args.root / ".env")
        for name in (
            "DATABASE_URL",
            "POSTGRES_DB",
            "POSTGRES_USER",
            "POSTGRES_PASSWORD",
            "BACKEND_ENVIRONMENT",
        ):
            if name in os.environ:
                values[name] = os.environ[name]
        relevant = {"DATABASE_URL", "POSTGRES_USER", "POSTGRES_PASSWORD"}
        if any(key != key.upper() and key.upper() in relevant for key in os.environ):
            raise InvalidConfiguration("Local commands require uppercase configuration names")
        if values.get("BACKEND_ENVIRONMENT", "local") != "local":
            raise InvalidConfiguration("Local database commands require BACKEND_ENVIRONMENT=local")
        _validate_database(values, _database_url(values))
    except InvalidConfiguration as error:
        print(f"Database configuration error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
