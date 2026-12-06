"""Compose-only database CLI tests; never contacts a real database."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENTRYPOINT = ROOT / "scripts" / "db.sh"


class DatabaseCommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "repo"
        self.root.mkdir(parents=True)
        shutil.copytree(ROOT / "scripts/shell", self.root / "scripts/shell")
        shutil.copy(ENTRYPOINT, self.root / "scripts/db.sh")
        self.entrypoint = self.root / "scripts/db.sh"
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
        doppler = self.bin / "doppler"
        doppler.write_text(
            "#!/bin/sh\n"
            'if [ "$1" = configure ]; then\n'
            '  [ "${DOPPLER_TEST_AUTH:-0}" = 0 ] || exit "$DOPPLER_TEST_AUTH"\n'
            '  case "$3" in\n'
            '    token) printf "mock-token\\n" ;;\n'
            '    project) printf "developers-hub\\n" ;;\n'
            '    config) printf "dev\\n" ;;\n'
            '  esac\n'
            '  exit 0\n'
            'fi\n'
            'if [ "$1" = me ]; then exit "${DOPPLER_TEST_AUTH:-0}"; fi\n'
            'if [ "$1" = run ]; then\n'
            '  while [ "$#" -gt 0 ] && [ "$1" != -- ]; do shift; done\n'
            '  [ "$#" -gt 0 ] && shift\n'
            '  exec "$@"\n'
            'fi\n'
            'if [ "$1" = login ]; then exit "${DOPPLER_TEST_LOGIN:-0}"; fi\n'
            "exit 0\n",
            encoding="utf-8",
        )
        doppler.chmod(0o755)
        self.env = {
            key: value
            for key, value in os.environ.items()
            if key in ("PATH", "SYSTEMROOT", "TMPDIR")
        }
        self.env.update(
            {
                "PATH": f"{self.bin}:{self.env['PATH']}",
                "DB_TEST_LOG": str(self.log),
                "DOPPLER_TEST_AUTH": "0",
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
