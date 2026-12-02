"""Costura de plataforma e o guarda do Windows nativo.

Só os módulos de borda podem citar sistema operacional, fcntl e os programas
de cada plataforma. A lista nasce do plano de plataformas e inclui os módulos
que já eram borda quando o teste nasceu (travas de arquivo, launchd do decisor
e do watchdog, texto de ajuda, processo em segundo plano). Arquivo novo fora
da lista faz o teste falhar.
"""
from __future__ import annotations

import io
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainlib import opener, platform_entry, setup, util  # noqa: E402

LIB = ROOT / "brainlib"
# plano guides/plans/platform-support.md (Fase 1.5) mais a borda que já existia
ALLOWED = {
    # config.py cita osascript só como nome de programa vetado ao agente (_LAUNCHERS):
    # é política de comando, não código de plataforma.
    "config.py",
    "opener.py",
    "launcher.py",
    "runner.py",
    "swift.py",
    "pdf.py",
    "video.py",
    "util.py",
    "setup.py",
    "doctor.py",
    "platform_entry.py",
    "core.py",
    "index.py",
    "decider.py",
    "services.py",
    "render.py",
    "serve.py",
    "upstream.py",
    "cli.py",
    "tui/store.py",
}
TOKENS = re.compile(
    r"sys\.platform|\bfcntl\b|\blaunchctl\b|\bosascript\b|xdg-open|\bwslview\b|\bcrontab\b|start_new_session"
)


def _py_files() -> list[Path]:
    return [p for p in LIB.rglob("*.py") if "__pycache__" not in p.parts]


class PlatformSeamTest(unittest.TestCase):
    def test_only_edge_modules_mention_the_platform(self):
        bad = []
        for path in _py_files():
            rel = path.relative_to(LIB).as_posix()
            if rel in ALLOWED:
                continue
            text = path.read_text(encoding="utf-8")
            if TOKENS.search(text):
                bad.append(rel)
        self.assertEqual(bad, [])

    def test_the_entry_refuses_native_windows_before_the_cli(self):
        script = (ROOT / "brain").read_text(encoding="utf-8")
        self.assertLess(script.index("refuse_native_windows"), script.index("from brainlib.cli import main"))
        err = io.StringIO()
        code = platform_entry.refuse_native_windows("win32", err)
        self.assertEqual(code, platform_entry.EXIT_CODE)
        self.assertNotEqual(code, 0)
        self.assertIn("WSL2", err.getvalue())
        self.assertIn("guides/wsl2.md", err.getvalue())
        self.assertIsNone(platform_entry.refuse_native_windows("linux", io.StringIO()))
        self.assertIsNone(platform_entry.refuse_native_windows("darwin", io.StringIO()))


class WslOpenTest(unittest.TestCase):
    def test_wslview_wins_over_xdg_open(self):
        with mock.patch("shutil.which", side_effect=lambda n: "/usr/bin/" + n if n == "wslview" else None), \
                mock.patch("subprocess.Popen") as popen:
            self.assertTrue(util._open_via_wsl("http://127.0.0.1:8787/"))
        popen.assert_called_once()
        self.assertEqual(popen.call_args.args[0][0], "/usr/bin/wslview")

    def test_falls_back_to_xdg_open_and_hints_wslu_when_both_are_missing(self):
        with mock.patch("shutil.which", return_value=None):
            self.assertFalse(util._open_via_wsl("http://127.0.0.1:8787/"))
        self.assertIn("wslu", util.wsl_open_hint())
        err = io.StringIO()
        with mock.patch.object(util, "in_wsl", return_value=True), \
                mock.patch.object(util, "_open_via_wsl", return_value=False), \
                mock.patch.object(sys, "stderr", err):
            self.assertFalse(util.open_url("http://127.0.0.1:8787/"))
        self.assertIn("wslu", err.getvalue())

    def test_open_file_uses_the_wsl_helper_when_there_is_no_mapped_app(self):
        class Inst:
            cfg = {}
            vault = Path("/home/heitor-demo/vault")

        with mock.patch.object(opener, "resolve", return_value=Path("/home/heitor-demo/vault/nota.md")), \
                mock.patch.object(opener, "app_for", return_value=""), \
                mock.patch.object(util, "in_wsl", return_value=True), \
                mock.patch.object(util, "_open_via_wsl", return_value=True) as via, \
                mock.patch("shutil.which", return_value=None):
            self.assertEqual(opener.open_file(Inst(), "nota.md"), "xdg-open")
        via.assert_called_once()


class LmStudioUrlTest(unittest.TestCase):
    def test_empty_config_uses_localhost(self):
        self.assertEqual(setup.lmstudio_probe_url({}), "http://localhost:1234/v1/models")
        self.assertEqual(setup.lmstudio_probe_url(None), "http://localhost:1234/v1/models")

    def test_reads_the_embeddings_slot_and_rewrites_the_container_host(self):
        cfg = {"memory": {"embeddings_base_url": "http://10.0.0.8:1234/v1"}}
        self.assertEqual(setup.lmstudio_probe_url(cfg), "http://10.0.0.8:1234/v1/models")
        self.assertEqual(setup.lmstudio_address(cfg), "10.0.0.8:1234")
        docker = {"embeddings_base_url": "http://host.docker.internal:1234/v1"}
        self.assertEqual(setup.lmstudio_probe_url(docker), "http://localhost:1234/v1/models")

    def test_up_opens_the_configured_url(self):
        seen = []

        class Resp:
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        def urlopen(url, timeout=3):
            seen.append(url)
            return Resp()

        cfg = {"memory": {"embeddings_base_url": "http://10.0.0.8:1234/v1"}}
        with mock.patch("urllib.request.urlopen", urlopen):
            self.assertTrue(setup.lmstudio_up(cfg))
        self.assertEqual(seen, ["http://10.0.0.8:1234/v1/models"])


if __name__ == "__main__":
    unittest.main()
