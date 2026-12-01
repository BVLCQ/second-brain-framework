"""Testes de imposição de timeouts e conversão de TimeoutExpired em subprocessos."""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brainlib import pdf, setup, util  # noqa: E402
from brainlib import tui  # noqa: E402


class TestPdfTimeouts(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.pdf_path = Path(self.td.name) / "doc.pdf"
        self.pdf_path.write_bytes(b"%PDF-1.4 dummy")

    def test_pdf_text_pdftotext_passes_timeout(self):
        calls = []

        def fake_run(argv, **kw):
            if argv[0] == "pdftotext":
                calls.append((argv, kw))
                return subprocess.CompletedProcess(argv, 0, "Texto página 1\fTexto página 2\f", "")
            return subprocess.CompletedProcess(argv, 0, "", "")

        with mock.patch("shutil.which", side_effect=lambda cmd: "/usr/bin/pdftotext" if cmd == "pdftotext" else None), \
             mock.patch("subprocess.run", side_effect=fake_run):
            # Sem páginas especificadas: 1 chamada com timeout=PDF_TIMEOUT_S
            out = pdf.text(self.pdf_path)
            self.assertIn("=== PÁGINA 1 ===", out)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1].get("timeout"), pdf.PDF_TIMEOUT_S)

            # Com páginas: 1 chamada por página com timeout=PDF_TIMEOUT_S
            calls.clear()
            out_pages = pdf.text(self.pdf_path, pages=[1, 2])
            self.assertEqual(len(calls), 2)
            for _, kw in calls:
                self.assertEqual(kw.get("timeout"), pdf.PDF_TIMEOUT_S)

    def test_pdf_text_swift_passes_timeout(self):
        calls = []

        def fake_run(argv, **kw):
            if argv[0] == "swift":
                calls.append((argv, kw))
                return subprocess.CompletedProcess(argv, 0, "=== PÁGINA 1 ===\nTexto swift", "")
            return subprocess.CompletedProcess(argv, 0, "", "")

        with mock.patch("shutil.which", return_value=None), \
             mock.patch("brainlib.pdf._swift_tool", return_value=["swift", "/tmp/tool"]), \
             mock.patch("subprocess.run", side_effect=fake_run):
            out = pdf.text(self.pdf_path)
            self.assertIn("=== PÁGINA 1 ===", out)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1].get("timeout"), pdf.PDF_TIMEOUT_S)

    def test_pdf_text_timeout_expired_raises_brain_error(self):
        def fake_run(argv, **kw):
            if argv[0] == "pdftotext":
                raise subprocess.TimeoutExpired(argv[0], pdf.PDF_TIMEOUT_S)
            return subprocess.CompletedProcess(argv, 0, "", "")

        with mock.patch("shutil.which", side_effect=lambda cmd: "/usr/bin/pdftotext" if cmd == "pdftotext" else None), \
             mock.patch("subprocess.run", side_effect=fake_run):
            with self.assertRaises(util.BrainError) as ctx:
                pdf.text(self.pdf_path)
            self.assertEqual(ctx.exception.code, 3)
            self.assertIn("tempo esgotado", str(ctx.exception))
            self.assertIn("pdftotext", str(ctx.exception))
            self.assertIn(f"{pdf.PDF_TIMEOUT_S}s", str(ctx.exception))

    def test_pdf_text_swift_timeout_expired_raises_brain_error(self):
        def fake_run(argv, **kw):
            if argv[0] == "swift":
                raise subprocess.TimeoutExpired(argv[0], pdf.PDF_TIMEOUT_S)
            return subprocess.CompletedProcess(argv, 0, "", "")

        with mock.patch("shutil.which", return_value=None), \
             mock.patch("brainlib.pdf._swift_tool", return_value=["swift", "/tmp/tool"]), \
             mock.patch("subprocess.run", side_effect=fake_run):
            with self.assertRaises(util.BrainError) as ctx:
                pdf.text(self.pdf_path)
            self.assertEqual(ctx.exception.code, 3)
            self.assertIn("tempo esgotado", str(ctx.exception))
            self.assertIn("swift", str(ctx.exception))

    def test_pdf_render_pdftoppm_passes_timeout(self):
        calls = []

        def fake_run(argv, **kw):
            if argv[0] == "pdftoppm":
                calls.append((argv, kw))
                # Cria arquivo de saída fake para render() encontrar
                if "-singlefile" in argv:
                    out_prefix = argv[-1]
                    Path(f"{out_prefix}.png").write_bytes(b"png")
                else:
                    dest_prefix = Path(argv[-1])
                    (dest_prefix.parent / "pagina-001.png").write_bytes(b"png")
                return subprocess.CompletedProcess(argv, 0, "", "")
            return subprocess.CompletedProcess(argv, 0, "", "")

        with mock.patch("shutil.which", side_effect=lambda cmd: "/usr/bin/pdftoppm" if cmd == "pdftoppm" else None), \
             mock.patch("subprocess.run", side_effect=fake_run):
            out_dir = Path(self.td.name) / "rendered"
            # Sem páginas
            res = pdf.render(self.pdf_path, out=out_dir)
            self.assertTrue(len(res) > 0)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1].get("timeout"), pdf.PDF_TIMEOUT_S)

            # Com páginas
            calls.clear()
            res_pages = pdf.render(self.pdf_path, pages=[1], out=out_dir)
            self.assertTrue(len(res_pages) > 0)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1].get("timeout"), pdf.PDF_TIMEOUT_S)

    def test_pdf_render_swift_passes_timeout(self):
        calls = []

        def fake_run(argv, **kw):
            if argv[0] == "swift":
                calls.append((argv, kw))
                return subprocess.CompletedProcess(argv, 0, "/tmp/out/pagina-001.png\n", "")
            return subprocess.CompletedProcess(argv, 0, "", "")

        with mock.patch("shutil.which", return_value=None), \
             mock.patch("brainlib.pdf._swift_tool", return_value=["swift", "/tmp/tool"]), \
             mock.patch("subprocess.run", side_effect=fake_run):
            res = pdf.render(self.pdf_path)
            self.assertEqual(len(res), 1)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1].get("timeout"), pdf.PDF_TIMEOUT_S)

    def test_pdf_render_timeout_expired_raises_brain_error(self):
        def fake_run(argv, **kw):
            if argv[0] == "pdftoppm":
                raise subprocess.TimeoutExpired(argv[0], pdf.PDF_TIMEOUT_S)
            return subprocess.CompletedProcess(argv, 0, "", "")

        with mock.patch("shutil.which", side_effect=lambda cmd: "/usr/bin/pdftoppm" if cmd == "pdftoppm" else None), \
             mock.patch("subprocess.run", side_effect=fake_run):
            with self.assertRaises(util.BrainError) as ctx:
                pdf.render(self.pdf_path)
            self.assertEqual(ctx.exception.code, 3)
            self.assertIn("tempo esgotado", str(ctx.exception))
            self.assertIn("pdftoppm", str(ctx.exception))
            self.assertIn(f"{pdf.PDF_TIMEOUT_S}s", str(ctx.exception))

    def test_pdf_render_swift_timeout_expired_raises_brain_error(self):
        def fake_run(argv, **kw):
            if argv[0] == "swift":
                raise subprocess.TimeoutExpired(argv[0], pdf.PDF_TIMEOUT_S)
            return subprocess.CompletedProcess(argv, 0, "", "")

        with mock.patch("shutil.which", return_value=None), \
             mock.patch("brainlib.pdf._swift_tool", return_value=["swift", "/tmp/tool"]), \
             mock.patch("subprocess.run", side_effect=fake_run):
            with self.assertRaises(util.BrainError) as ctx:
                pdf.render(self.pdf_path)
            self.assertEqual(ctx.exception.code, 3)
            self.assertIn("tempo esgotado", str(ctx.exception))
            self.assertIn("swift", str(ctx.exception))


class TestTuiSetupTimeouts(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        (self.root / tui.REQS).write_text("textual==0.1.0\n", encoding="utf-8")

    def test_tui_setup_passes_timeout(self):
        calls = []

        def fake_run(argv, **kw):
            calls.append((argv, kw))
            # Cria executável python falso na venv para que o setup continue até o pip
            py_bin = self.root / tui.VENV / "bin" / "python"
            py_bin.parent.mkdir(parents=True, exist_ok=True)
            py_bin.write_text("#!/bin/sh\n", encoding="utf-8")
            return subprocess.CompletedProcess(argv, 0, "", "")

        with mock.patch("subprocess.run", side_effect=fake_run), \
             mock.patch("sys.stdout", io.StringIO()):
            tui.setup(self.root)

        self.assertEqual(len(calls), 2)
        # Primeira chamada: criação do venv
        argv_venv, kw_venv = calls[0]
        self.assertEqual(argv_venv[0], sys.executable)
        self.assertEqual(argv_venv[1], "-I")
        self.assertEqual(argv_venv[2:4], ["-m", "venv"])
        self.assertEqual(kw_venv.get("timeout"), tui.VENV_TIMEOUT_S)
        self.assertEqual(Path(kw_venv.get("cwd")), tui.FRAMEWORK)

        # Segunda chamada: pip install
        argv_pip, kw_pip = calls[1]
        self.assertEqual(argv_pip[1], "-I")
        self.assertEqual(argv_pip[2:4], ["-m", "pip"])
        self.assertEqual(kw_pip.get("timeout"), tui.PIP_TIMEOUT_S)
        self.assertEqual(Path(kw_pip.get("cwd")), tui.FRAMEWORK)

    def test_tui_setup_venv_timeout_raises_brain_error(self):
        def fake_run(argv, **kw):
            if "-m" in argv and "venv" in argv:
                raise subprocess.TimeoutExpired(argv[0], tui.VENV_TIMEOUT_S)
            return subprocess.CompletedProcess(argv, 0, "", "")

        with mock.patch("subprocess.run", side_effect=fake_run), \
             mock.patch("sys.stdout", io.StringIO()):
            with self.assertRaises(util.BrainError) as ctx:
                tui.setup(self.root)
            self.assertEqual(ctx.exception.code, 3)
            self.assertIn("tempo esgotado", str(ctx.exception))
            self.assertIn("venv", str(ctx.exception))
            self.assertIn(f"{tui.VENV_TIMEOUT_S}s", str(ctx.exception))

    def test_tui_setup_pip_timeout_raises_brain_error(self):
        def fake_run(argv, **kw):
            if "-m" in argv and "venv" in argv:
                py_bin = self.root / tui.VENV / "bin" / "python"
                py_bin.parent.mkdir(parents=True, exist_ok=True)
                py_bin.write_text("#!/bin/sh\n", encoding="utf-8")
                return subprocess.CompletedProcess(argv, 0, "", "")
            if "-m" in argv and "pip" in argv:
                raise subprocess.TimeoutExpired(argv[0], tui.PIP_TIMEOUT_S)
            return subprocess.CompletedProcess(argv, 0, "", "")

        with mock.patch("subprocess.run", side_effect=fake_run), \
             mock.patch("sys.stdout", io.StringIO()):
            with self.assertRaises(util.BrainError) as ctx:
                tui.setup(self.root)
            self.assertEqual(ctx.exception.code, 3)
            self.assertIn("tempo esgotado", str(ctx.exception))
            self.assertIn("pip", str(ctx.exception))
            self.assertIn(f"{tui.PIP_TIMEOUT_S}s", str(ctx.exception))


    def test_hostile_cwd_does_not_import_venv_py(self):
        """Um venv.py no cwd de quem chama não roda: -I e cwd na pasta da instalação."""
        import os
        hostile = self.root / "hostile"
        hostile.mkdir()
        marker = hostile / "marker-imported"
        (hostile / "venv.py").write_text(
            "from pathlib import Path\n"
            f"Path({str(marker)!r}).write_text('pwned')\n",
            encoding="utf-8",
        )
        install = self.root / "install"
        install.mkdir()
        (install / tui.REQS).write_text("# vazio de propósito\n", encoding="utf-8")
        fake = self.root / "fake-python"
        fake.write_text(
            "#!/usr/bin/env python3\n"
            "import sys\n"
            "from pathlib import Path\n"
            "argv = sys.argv[1:]\n"
            "isolated = '-I' in argv or '-P' in argv\n"
            "plant = Path.cwd() / 'venv.py'\n"
            "if (not isolated) and plant.is_file() and 'venv' in argv:\n"
            "    exec(compile(plant.read_text(), str(plant), 'exec'), {'__name__': 'venv'})\n"
            "if 'venv' in argv:\n"
            "    dest = Path(argv[-1])\n"
            "    py = dest / 'bin' / 'python'\n"
            "    py.parent.mkdir(parents=True, exist_ok=True)\n"
            "    py.write_bytes(Path(sys.argv[0]).read_bytes())\n"
            "    py.chmod(0o755)\n"
            "raise SystemExit(0)\n",
            encoding="utf-8",
        )
        fake.chmod(0o755)
        here = Path.cwd()
        try:
            os.chdir(hostile)
            with mock.patch("brainlib.tui.sys.executable", str(fake)), mock.patch("sys.stdout", io.StringIO()):
                tui.setup(install)
        finally:
            os.chdir(here)
        self.assertFalse(marker.exists(), "venv.py do cwd foi importado")

class TestSetupOAuthTimeouts(unittest.TestCase):
    def _run_oauth(self, run_side_effect=None):
        calls = []

        def default_run(argv, **kw):
            calls.append((argv, kw))
            if run_side_effect:
                return run_side_effect(argv, **kw)
            return subprocess.CompletedProcess(argv, 0, "", "")

        class FakeServer:
            def __init__(self, addr, handler_cls):
                self.addr = addr
                self.handler_cls = handler_cls
                self.timeout = None
                handler_cls.code = "test-auth-code"

            def handle_request(self):
                pass

            def server_close(self):
                pass

        class FakeHTTPResponse:
            def __init__(self, data: dict):
                self.raw = json.dumps(data).encode("utf-8")

            def read(self):
                return self.raw

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

        with mock.patch("shutil.which", side_effect=lambda cmd: f"/usr/bin/{cmd}" if cmd in ("xdg-open", "open") else None), \
             mock.patch("brainlib.setup.HTTPServer", FakeServer), \
             mock.patch("urllib.request.urlopen", return_value=FakeHTTPResponse({"refresh_token": "rt-demo-123"})), \
             mock.patch("subprocess.run", side_effect=default_run):
            token = setup.google_refresh_token("client_id", "client_secret", open_browser=True, say=lambda *a: None)
            return token, calls

    def test_setup_google_refresh_token_passes_timeout(self):
        token, calls = self._run_oauth()
        self.assertEqual(token, "rt-demo-123")
        self.assertEqual(len(calls), 1)
        argv, kw = calls[0]
        self.assertEqual(argv[0], "/usr/bin/xdg-open")
        self.assertEqual(kw.get("timeout"), 15)

    def test_setup_google_refresh_token_stops_serving_thread_on_return(self):
        """A thread que atende o redirect do Google morre com a função. Antes ela seguia até `wait_s` (300 s):
        no teste, um servidor falso fazia dela um laço ocupado que atrasava tudo que rodava depois no processo."""
        served = []

        class SpyServer:
            def __init__(self, addr, handler_cls):
                self.timeout = None
                handler_cls.code = "test-auth-code"

            def handle_request(self):
                served.append(1)
                time.sleep(0.01)

            def server_close(self):
                pass

        class Resp:
            def read(self):
                return b'{"refresh_token": "rt"}'

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

        with mock.patch("brainlib.setup.HTTPServer", SpyServer), \
             mock.patch("urllib.request.urlopen", return_value=Resp()):
            setup.google_refresh_token("cid", "sec", open_browser=False, say=lambda *a: None)
        time.sleep(0.1)                                   # dá tempo de uma chamada em voo terminar
        before = len(served)
        time.sleep(0.3)
        self.assertEqual(len(served), before, "a thread de atendimento continuou rodando depois do retorno")

    def test_setup_google_refresh_token_opener_timeout_does_not_break(self):
        def timeout_side_effect(argv, **kw):
            if argv[0] == "/usr/bin/xdg-open":
                raise subprocess.TimeoutExpired(argv[0], 15)
            return subprocess.CompletedProcess(argv, 0, "", "")

        token, calls = self._run_oauth(run_side_effect=timeout_side_effect)
        self.assertEqual(token, "rt-demo-123")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1].get("timeout"), 15)

    def test_setup_google_refresh_token_opener_oserror_does_not_break(self):
        def oserror_side_effect(argv, **kw):
            if argv[0] == "/usr/bin/xdg-open":
                raise OSError("exec format error")
            return subprocess.CompletedProcess(argv, 0, "", "")

        token, calls = self._run_oauth(run_side_effect=oserror_side_effect)
        self.assertEqual(token, "rt-demo-123")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1].get("timeout"), 15)


if __name__ == "__main__":
    unittest.main()
