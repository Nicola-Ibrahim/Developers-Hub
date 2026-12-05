"""Compose-only database CLI tests; never contacts a real database."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "scripts" / "helpers" / "local_database.py"
ENTRYPOINT = ROOT / "scripts" / "db.sh"


class LocalDatabaseHelperTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / ".env").write_text("", encoding="utf-8")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def run_helper(self, content: str = "", env: dict[str, str] | None = None):
        (self.root / ".env").write_text(content, encoding="utf-8")
        merged = {
            key: value
            for key, value in os.environ.items()
            if key in ("PATH", "SYSTEMROOT", "TMPDIR")
        }
        merged.update(env or {})
        return subprocess.run(
            ["python3", str(HELPER), "--root", str(self.root)],
            text=True,
            capture_output=True,
            env=merged,
            check=False,
        )

    def test_valid_compose_url_matches_postgres_credentials_without_echo(self) -> None:
        url = "postgresql+psycopg://tester:synthetic@postgres:5432/app"
        result = self.run_helper(
            "POSTGRES_USER=tester\nPOSTGRES_PASSWORD=synthetic\nPOSTGRES_DB=app\n"
            f"DATABASE_URL={url}\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(url, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")

    def test_process_environment_overrides_compose_file(self) -> None:
        result = self.run_helper(
            "POSTGRES_USER=file-user\nPOSTGRES_PASSWORD=file-password\nPOSTGRES_DB=file-db\n"
            "DATABASE_URL=postgresql+psycopg://file-user:file-password@postgres:5432/file-db\n",
            env={
                "POSTGRES_USER": "system-user",
                "POSTGRES_PASSWORD": "system-password",
                "POSTGRES_DB": "system-db",
                "DATABASE_URL": "postgresql+psycopg://system-user:system-password@postgres:5432/system-db",
            },
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_mismatched_credentials_without_echoing_them(self) -> None:
        result = self.run_helper(
            "POSTGRES_USER=platform\nPOSTGRES_PASSWORD=expected-secret\nPOSTGRES_DB=platform\n"
            "DATABASE_URL=postgresql+psycopg://platform:other-secret@postgres:5432/platform\n"
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must match POSTGRES_PASSWORD", result.stderr)
        self.assertNotIn("expected-secret", result.stderr)
        self.assertNotIn("other-secret", result.stderr)

    def test_rejects_file_interpolation_and_non_compose_urls(self) -> None:
        invalid = (
            "DATABASE_URL=${DATABASE_URL}\n",
            "DATABASE_URL_FILE=/run/secrets/db\n",
            "DATABASE_URL=postgresql+psycopg://u:p@localhost:5432/db\n",
            "DATABASE_URL=postgresql+psycopg://u:p@postgres:5432/db?host=remote\n",
        )
        for content in invalid:
            with self.subTest(content=content):
                result = self.run_helper(content)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("postgresql+psycopg://", result.stderr)

    def test_rejects_libpq_redirects_and_non_local_environment(self) -> None:
        url = "postgresql+psycopg://u:p@postgres:5432/db"
        valid = f"POSTGRES_PASSWORD=p\nDATABASE_URL={url}\n"
        for content in (
            valid + "PGSERVICE=remote\n",
            valid + "BACKEND_ENVIRONMENT=production\n",
        ):
            result = self.run_helper(content)
            self.assertNotEqual(result.returncode, 0)

    def test_process_database_url_file_and_case_conflicts_are_refused(self) -> None:
        file_path = self.root / "url"
        file_path.write_text("postgresql+psycopg://u:p@postgres:5432/db")
        result = self.run_helper(
            "POSTGRES_PASSWORD=p\nDATABASE_URL=postgresql+psycopg://u:p@postgres:5432/db\n",
            env={"DATABASE_URL_FILE": str(file_path)},
        )
        self.assertNotEqual(result.returncode, 0)
        result = self.run_helper(env={"database_url": "postgresql+psycopg://u:p@remote.invalid/db"})
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("remote.invalid", result.stderr)


class DatabaseCommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "repo"
        self.root.mkdir(parents=True)
        (self.root / "scripts/helpers").mkdir(parents=True)
        shutil.copytree(ROOT / "scripts/shell", self.root / "scripts/shell")
        shutil.copy(ENTRYPOINT, self.root / "scripts/db.sh")
        shutil.copy(HELPER, self.root / "scripts/helpers/local_database.py")
        self.entrypoint = self.root / "scripts/db.sh"
        (self.root / ".env").write_text(
            "BACKEND_ENVIRONMENT=local\nPOSTGRES_USER=fake\nPOSTGRES_PASSWORD=synthetic\n"
            "POSTGRES_DB=local\n"
            "DATABASE_URL=postgresql+psycopg://fake:synthetic@postgres:5432/local\n"
        )
        self.bin = Path(self.temp.name) / "bin"
        self.bin.mkdir()
        self.log = self.bin / "commands.log"
        for name in ("docker",):
            command = self.bin / name
            command.write_text(
                "#!/bin/sh\n"
                f"printf '{name}' >> \"$DB_TEST_LOG\"\n"
                'for arg in "$@"; do printf \' <%s>\' "$arg" >> "$DB_TEST_LOG"; done\n'
                "printf '\\n' >> \"$DB_TEST_LOG\"\nexit 0\n",
                encoding="utf-8",
            )
            command.chmod(0o755)
        self.env = {
            key: value
            for key, value in os.environ.items()
            if key in ("PATH", "SYSTEMROOT", "TMPDIR")
        }
        self.env.update(
            {
                "PATH": f"{self.bin}:{self.env['PATH']}",
                "DB_TEST_LOG": str(self.log),
                "DOCKER_HOST": "unix:///var/run/docker.sock",
            }
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def invoke(self, *args: str, input_text: str | None = None):
        return subprocess.run(
            [str(self.entrypoint), *args],
            text=True,
            input=input_text,
            capture_output=True,
            env=self.env,
            check=False,
        )

    def test_database_menu_reprompts_and_routes_to_compose(self) -> None:
        result = self.invoke("menu", input_text="99\n3\nb\nq\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Invalid choice", result.stderr)
        self.assertIn("<history> <--verbose>", self.log.read_text())
        self.assertNotIn("uv ", self.log.read_text())

    def test_database_menu_cancellation_and_eof_are_safe(self) -> None:
        result = self.invoke("menu", input_text="8\nn\nb\nq\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.log.exists())
        self.assertEqual(self.invoke("menu", input_text="").returncode, 0)

    def test_quit_during_upgrade_confirmation_exits_menu(self) -> None:
        result = self.invoke("menu", input_text="8\nq\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.log.exists())

    def test_database_commands_run_in_the_migration_container(self) -> None:
        cases = {
            "status": ("<current>", "<heads>"),
            "current": ("<current>",),
            "heads": ("<heads>",),
            "history": ("<history>", "<--verbose>"),
            "branches": ("<branches>", "<--verbose>"),
            "check": ("<check>",),
        }
        for action, expected in cases.items():
            with self.subTest(action=action):
                self.log.unlink(missing_ok=True)
                result = self.invoke(action)
                self.assertEqual(result.returncode, 0, result.stderr)
                recorded = self.log.read_text(encoding="utf-8")
                self.assertIn("<migrate>", recorded)
                self.assertIn("<--no-deps>", recorded)
                for item in expected:
                    self.assertIn(item, recorded)
                self.assertNotIn("synthetic", recorded)

    def test_sql_preview_never_applies_upgrade(self) -> None:
        result = self.invoke("sql")
        self.assertEqual(result.returncode, 0, result.stderr)
        commands = [
            line for line in self.log.read_text().splitlines() if "<upgrade> <head>" in line
        ]
        self.assertEqual(len(commands), 1)
        self.assertTrue(commands[0].endswith("<--sql>"))

    def test_psql_runs_inside_the_compose_database_container(self) -> None:
        result = self.invoke("psql")
        self.assertEqual(result.returncode, 0, result.stderr)
        recorded = self.log.read_text()
        self.assertIn("<compose>", recorded)
        self.assertIn("<exec>", recorded)
        self.assertIn("<postgres>", recorded)
        self.assertIn("psql --username", recorded)
        self.assertNotIn("synthetic", recorded)

    def test_upgrade_requires_explicit_confirmation_noninteractively(self) -> None:
        result = self.invoke("upgrade")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.log.exists())
        self.assertEqual(self.invoke("upgrade", "--yes").returncode, 0)

    def test_help_unknown_options_and_unsupported_host_mode_have_no_effects(self) -> None:
        for arguments in ((), ("--help",), ("-h",), ("help",)):
            result = self.invoke(*arguments)
            self.assertEqual(result.returncode, 0)
            self.assertIn("Usage:", result.stdout)
        unsupported = self.invoke("host", "history")
        self.assertNotEqual(unsupported.returncode, 0)
        unknown = self.invoke("upgrade", "--force")
        self.assertNotEqual(unknown.returncode, 0)
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
