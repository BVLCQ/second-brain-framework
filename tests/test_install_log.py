"""Log da instalação e o diagnóstico sem dado pessoal.

O instalador de verdade não roda aqui: o teste usa uma casa falsa e, quando
força a falha, stubs no PATH — sem rede.
"""
from __future__ import annotations

import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainlib import install_log  # noqa: E402

INSTALL = ROOT / "install.sh"


def _stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class DiagnosticTest(unittest.TestCase):
    def test_failure_line_names_the_step_in_portuguese(self):
        line = install_log.failure_line("Python (mise install)", "rede cortada", "/tmp/casa/install.log")
        self.assertIn("«Python (mise install)»", line)
        self.assertIn("rede cortada", line)
        self.assertIn("/tmp/casa/install.log", line)
        self.assertIn("sh install.sh", line)

    def test_copied_diagnostic_hides_the_home_the_user_and_the_key(self):
        user = "padaria-user"
        home = f"/tmp/casa-{user}"
        log = "\n".join([
            f"clonando em {home}/Apps/second-brain-framework",
            f"olá {user}",
            "API_KEY=sk-curto",
            "HINDSIGHT_API_LLM_API_KEY=hsk-nao-pode-sair",
            "passo ok",
        ])
        text = install_log.diagnostic(
            {"result": "failed", "step": "Python (mise install)", "when": "2026-12-01T08:00:00",
             "message": "rede cortada", "steps": [{"name": "Python (mise install)", "state": "failed", "seconds": 3}]},
            home=home, user=user, version="2.64.1", system="Linux", arch="arm64", log_text=log,
        )
        self.assertNotIn(user, text)
        self.assertNotIn(home, text)
        self.assertNotIn("sk-curto", text)
        self.assertNotIn("hsk-nao-pode-sair", text)
        self.assertIn("2.64.1", text)
        self.assertIn("Linux", text)
        self.assertIn("Python (mise install)", text)
        self.assertIn("~", text)

    def test_log_dir_follows_the_system(self):
        home = Path("/tmp/casa-heitor-demo")
        self.assertEqual(install_log.log_dir(home, system="Darwin"), home / "Library" / "Logs" / "Brain")
        self.assertEqual(
            install_log.log_dir(home, system="Linux", xdg_state=""),
            home / ".local" / "state" / "brain",
        )
        self.assertEqual(
            install_log.log_dir(home, system="Linux", xdg_state="/tmp/estado"),
            Path("/tmp/estado/brain"),
        )


class InstallScriptFixtureTest(unittest.TestCase):
    def test_a_failed_step_is_named_and_logged_outside_the_real_home(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            home = tmp / "casa"
            home.mkdir()
            bindir = tmp / "bin"
            bindir.mkdir()
            for tool in ("sh", "id", "mktemp", "rm", "tr", "dirname", "grep", "cat", "touch", "mkdir", "date", "sed"):
                found = shutil.which(tool)
                if found and not (bindir / tool).exists():
                    (bindir / tool).symlink_to(found)
            repo = tmp / "repo"
            repo.mkdir()
            (repo / "brainlib").mkdir()
            (repo / "brain").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            (repo / "brain").chmod(0o755)
            _stub(bindir, "uname", 'echo "Linux"')
            _stub(bindir, "git", "exit 0")
            _stub(bindir, "python3", "exit 1")
            _stub(bindir, "mise", 'if [ "$1" = "install" ]; then echo "rede cortada" >&2; exit 1; fi\nexit 0')
            env = {
                "PATH": str(bindir),
                "HOME": str(home),
                "TMPDIR": str(tmp / "tmp"),
                "USER": "padaria-user",
                "BRAIN_INSTALL_NO_OPEN": "1",
            }
            (tmp / "tmp").mkdir()
            res = subprocess.run(["sh", str(INSTALL)], cwd=repo, env=env, capture_output=True, text=True)
            self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("«Python (mise install)»", res.stdout)
            self.assertIn("rede cortada", res.stdout)
            log = home / ".local" / "state" / "brain" / "install.log"
            self.assertTrue(log.is_file(), res.stdout)
            body = log.read_text(encoding="utf-8")
            self.assertIn("INÍCIO passo=Python (mise install)", body)
            self.assertIn("FIM passo=Python (mise install)", body)
            status = install_log.read_last(log.parent)
            self.assertEqual(status["result"], "failed")
            self.assertEqual(status["step"], "Python (mise install)")
            self.assertNotIn(os.environ.get("USER", "___none___"), res.stdout)


if __name__ == "__main__":
    unittest.main()
