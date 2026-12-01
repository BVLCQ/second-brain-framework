"""Regressão das issues #213, #218, #219, #245 e #238.

O painel não abre arquivo executável, não deixa o token da ponte no log nem na
linha de comando, e não apaga um original só porque o cliente pediu.
"""
from __future__ import annotations

import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

os.environ.setdefault("BRAIN_NOW", "2026-10-09T10:00:00-03:00")
os.environ.setdefault("BRAIN_SERVICES_NO_KICK", "1")

from brainlib import cli, opener, render, serve, util  # noqa: E402
from brainlib.core import Brain  # noqa: E402
from test_brain import _inst  # noqa: E402
from test_serve_inbox import _multipart_body  # noqa: E402


def _post(port: int, path: str, body: bytes, token: str, content_type: str) -> tuple[int, dict]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method="POST")
    req.add_header("Content-Type", content_type)
    req.add_header("X-Brain-Token", token)
    req.add_header("Host", f"127.0.0.1:{port}")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {"error": raw}


class OpenAllowlistTests(unittest.TestCase):
    def test_argv_for_nunca_devolve_programa_fora_da_lista(self):
        path = Path("/tmp/nota.md")
        for platform in ("darwin", "linux"):
            for bad in ("sh", "/bin/sh", "python3", "-c", "a/b", "osascript", "../evil"):
                with self.subTest(platform=platform, bad=bad):
                    with self.assertRaises(util.BrainError):
                        opener.argv_for({"open": {"ide": bad}}, path, platform)
        for platform, expect0 in (("darwin", "open"), ("linux", "cursor")):
            argv = opener.argv_for({"open": {"ide": "Cursor"}}, path, platform)
            self.assertIn(argv[0], opener.ARGV0_OK)
            self.assertEqual(argv[0], expect0)
            self.assertNotIn("sh", argv)
        self.assertEqual(opener.argv_for({}, path, "darwin")[0], "open")
        self.assertEqual(opener.argv_for({}, path, "linux")[0], "xdg-open")
        self.assertEqual(opener.argv_for({"open": {"ide": "zed"}}, path, "win32"), [])

    def test_app_de_applications_entra_no_open_a_mas_nao_vira_argv0(self):
        with tempfile.TemporaryDirectory() as td:
            apps = Path(td)
            (apps / "Preview.app").mkdir()
            path = Path("/tmp/foto.png")
            with mock.patch.object(opener, "APPLICATIONS", apps):
                darwin = opener.argv_for({"open": {"png": "Preview"}}, path, "darwin")
                self.assertEqual(darwin[0], "open")
                self.assertEqual(darwin, ["open", "-a", "Preview", str(path)])
                with self.assertRaises(util.BrainError):
                    opener.argv_for({"open": {"png": "Preview"}}, path, "linux")

    def test_open_file_com_ide_sh_nao_dispara_processo(self):
        with tempfile.TemporaryDirectory() as td:
            inst = _inst(Path(td) / "inst")
            rel = "RAW/inbox/nota.md"
            (inst.vault / rel).write_text("oi\n", encoding="utf-8")
            inst.cfg.setdefault("open", {})["ide"] = "sh"
            spawned: list = []
            with mock.patch.object(opener, "_spawn", side_effect=lambda argv, popen=None: spawned.append(argv)):
                with self.assertRaises(util.BrainError) as cm:
                    opener.open_file(inst, rel)
            self.assertEqual(cm.exception.code, 4)
            self.assertEqual(spawned, [])

    def test_set_prefs_recusa_ide_e_mapa_ruins(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inst = _inst(root / "inst")
            with self.assertRaises(util.BrainError) as cm:
                opener.set_prefs(inst, "ide", "sh")
            self.assertEqual(cm.exception.code, 4)
            inst.cfg["tui"] = {"open": {"md": "/bin/sh"}}
            with self.assertRaises(util.BrainError):
                opener.set_prefs(inst, "auto", None)
            changed = opener.set_prefs(_inst(root / "ok"), "brain", "Zed")
            self.assertEqual(changed, ["mode", "ide"])


class FilesSetBridgeTests(unittest.TestCase):
    def test_ponte_recusa_ide_e_aceita_so_o_modo(self):
        self.assertFalse(serve._allowed_argv(["files", "set", "--mode", "ide", "--ide", "sh"]))
        self.assertFalse(serve._allowed_argv(["files", "set", "--mode", "ide", "--ide", "cursor"]))
        self.assertTrue(serve._allowed_argv(["files", "set", "--mode", "brain"]))
        self.assertTrue(serve._allowed_argv(["files", "set", "--mode", "auto"]))

    def test_agente_nao_grava_ide(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "inst"
            _inst(root)
            with mock.patch.dict(os.environ, {"BRAIN_HOME": str(root), "BRAIN_AGENT": "1"}):
                with contextlib_stderr():
                    rc = cli.main(["files", "set", "--mode", "ide", "--ide", "x"])
            self.assertEqual(rc, 4)

    def test_dono_com_ide_sh_sai_4(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "inst"
            _inst(root)
            env = {k: v for k, v in os.environ.items() if k != "BRAIN_AGENT"}
            env["BRAIN_HOME"] = str(root)
            with mock.patch.dict(os.environ, env, clear=True):
                with contextlib_stderr():
                    rc = cli.main(["files", "set", "--mode", "ide", "--ide", "sh"])
            self.assertEqual(rc, 4)


class _Bridge(unittest.TestCase):
    token = "tok-sec-open-inbox-213"

    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory()
        cls.inst = _inst(Path(cls.td.name) / "inst")
        serve._Handler.state = serve._State(cls.inst, cls.token)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve._Handler)
        cls.httpd.daemon_threads = True
        cls.port = cls.httpd.server_address[1]
        serve._Handler.state.port = cls.port
        from brainlib import __version__
        f = serve.live_url_file(cls.inst)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({
            "url": f"http://127.0.0.1:{cls.port}/#t={cls.token}",
            "port": cls.port,
            "pid": os.getpid(),
            "version": __version__,
        }), encoding="utf-8")
        os.chmod(f, 0o600)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.td.cleanup()

    def _cmd(self, cmd: str) -> tuple[int, dict]:
        body = json.dumps({"cmd": cmd}).encode("utf-8")
        return _post(self.port, "/api/cmd", body, self.token, "application/json")


class ApiOpenAndInboxTests(_Bridge):
    def test_terminal_na_inbox_nao_abre_e_nao_dispara(self):
        name = "x.terminal"
        (self.inst.inbox / name).write_bytes(b"#!/bin\n")
        spawned: list = []
        with mock.patch.object(opener, "_spawn", side_effect=lambda argv, popen=None: spawned.append(argv)):
            code, data = _post(
                self.port, "/api/open",
                json.dumps({"rel": f"RAW/inbox/{name}"}).encode(),
                self.token, "application/json",
            )
        self.assertEqual(code, 403)
        self.assertFalse(data["ok"])
        self.assertEqual(spawned, [])
        for bad in ("x.command", "x.app", "x.dmg", "x.pkg", "x.webloc", "x.fileloc", "x.sh", "x.py"):
            (self.inst.inbox / bad).write_bytes(b"x")
            code, _ = _post(
                self.port, "/api/open",
                json.dumps({"rel": f"RAW/inbox/{bad}"}).encode(),
                self.token, "application/json",
            )
            self.assertEqual(code, 403, bad)

    def test_md_abre_com_argv0_da_lista(self):
        rel = "RAW/inbox/nota.md"
        (self.inst.vault / rel).write_text("# oi\n", encoding="utf-8")
        spawned: list = []
        with mock.patch.object(opener, "_spawn", side_effect=lambda argv, popen=None: spawned.append(argv) or mock.Mock()):
            code, data = _post(
                self.port, "/api/open",
                json.dumps({"rel": rel}).encode(),
                self.token, "application/json",
            )
        self.assertEqual(code, 200, data)
        self.assertTrue(data["ok"])
        self.assertEqual(len(spawned), 1)
        self.assertIn(spawned[0][0], opener.ARGV0_OK)

    def test_cmd_files_set_ide_volta_403(self):
        code, data = self._cmd("files set --mode ide --ide sh")
        self.assertEqual(code, 403)
        self.assertIn("allowlist", data["error"])
        code, data = self._cmd("files set --mode ide --ide /bin/sh")
        self.assertEqual(code, 403)

    def test_source_path_nao_apaga_e_unico_vira_candidato(self):
        home = Path(self.td.name) / "home"
        src = home / "Downloads" / "contrato.txt"
        src.parent.mkdir(parents=True)
        payload = b"bytes-iguais-do-contrato"
        src.write_bytes(payload)
        ct, body = _multipart_body(
            filename="contrato.txt", file_bytes=payload, mode="move", source_path=str(src),
        )
        with mock.patch("brainlib.serve.Path.home", return_value=home), \
                mock.patch("brainlib.serve._mdfind_candidates", return_value=[]):
            code, data = _post(self.port, "/api/inbox", body, self.token, ct)
        self.assertEqual(code, 200, data)
        self.assertFalse(data["moved"])
        self.assertTrue(src.is_file())
        self.assertEqual(src.read_bytes(), payload)
        self.assertEqual(len(data["candidates"]), 1)
        self.assertTrue(data["candidates"][0]["path"].endswith("contrato.txt"))

        # a confirmação explícita continua podendo apagar
        remove = json.dumps({
            "inbox_name": data["name"],
            "paths": [data["candidates"][0]["path"]],
        }).encode()
        with mock.patch("brainlib.serve.Path.home", return_value=home):
            code, gone = _post(self.port, "/api/inbox/remove", remove, self.token, "application/json")
        self.assertEqual(code, 200, gone)
        self.assertEqual(gone["removed"], [str(src.resolve())])
        self.assertFalse(src.exists())


class LaunchTicketTests(_Bridge):
    def test_ticket_unico_e_a_url_do_navegador_nao_leva_o_token(self):
        brain = Brain(self.inst)
        opened: list[str] = []
        recorded: list[list] = []

        def fake_run(argv, **_kw):
            recorded.append(list(argv))
            if str(argv[0]).endswith("pgrep"):
                return subprocess.CompletedProcess(argv, 0, "1", "")
            return subprocess.CompletedProcess(argv, 0, "ok", "")

        with mock.patch("webbrowser.open", side_effect=lambda url, *a, **k: opened.append(url) or True), \
                mock.patch("subprocess.run", fake_run), \
                mock.patch.dict(os.environ, {"BRAIN_SERVICES_NO_KICK": "1"}):
            with contextlib_stdout():
                self.assertTrue(render.open_onboarding(brain))
                render.open_dashboard(brain)
        urls = opened + [c[-1] for c in recorded if c and c[0].endswith("osascript")]
        self.assertTrue(urls)
        for url in urls:
            self.assertNotIn(self.token, url)
            self.assertNotIn("t=", str(url))
            self.assertNotIn("#t=", str(url))
        ticket_urls = [u for u in urls if "k=" in str(u)]
        self.assertTrue(ticket_urls)
        query = urllib.parse.urlsplit(str(ticket_urls[0])).query
        ticket = dict(urllib.parse.parse_qsl(query))["k"]
        body = json.dumps({"ticket": ticket}).encode()
        code, data = _post(self.port, "/api/launch", body, token="", content_type="application/json")
        self.assertEqual(code, 200, data)
        self.assertEqual(data.get("token"), self.token)
        code, again = _post(self.port, "/api/launch", body, token="", content_type="application/json")
        self.assertEqual(code, 403, again)

    def test_resgate_http_sem_token_de_sessao_e_um_so_uso(self):
        state = serve._Handler.state
        ticket = serve.mint_launch_ticket(state, now=1_000.0)
        self.assertEqual(serve.redeem_launch_ticket(state, ticket, now=1_020.0), self.token)
        self.assertIsNone(serve.redeem_launch_ticket(state, ticket, now=1_020.0))
        expired = serve.mint_launch_ticket(state, now=2_000.0)
        self.assertIsNone(serve.redeem_launch_ticket(state, expired, now=2_000.0 + serve.LAUNCH_TTL_S + 1))

        fresh = serve.mint_launch_ticket(state)
        raw = json.dumps({"ticket": fresh}).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/launch", data=raw, method="POST",
        )
        req.add_header("Content-Type", "application/json")
        req.add_header("Host", f"127.0.0.1:{self.port}")
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
        self.assertEqual(data["token"], self.token)
        try:
            urllib.request.urlopen(req, timeout=10)
            self.fail("o mesmo ticket respondeu de novo")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 403)

    def test_shell_troca_o_ticket_antes_do_painel(self):
        html = render.render_shell_html()
        self.assertIn("/api/launch", html)
        self.assertIn("brain-serve-token", html)
        self.assertNotIn(self.token, html)


class ServeLogTests(unittest.TestCase):
    def _mode(self, path: Path) -> int:
        return stat.S_IMODE(path.stat().st_mode)

    def test_log_0600_sem_token_com_umask_aberto(self):
        token = "token-que-nao-pode-vazar-no-log"
        old = os.umask(0o022)
        try:
            with tempfile.TemporaryDirectory() as td:
                inst = _inst(Path(td) / "inst")
                brain = Brain(inst)
                with mock.patch("subprocess.Popen", return_value=mock.Mock()), \
                        mock.patch("time.sleep"):
                    with contextlib_stdout():
                        render.ensure_bridge(brain, port=9, wait_s=0.01)
                log = inst.logs / "serve.log"
                self.assertTrue(log.is_file())
                self.assertEqual(self._mode(log), 0o600)
                self.assertEqual(self._mode(log.parent), 0o700)
                self.assertNotIn(token, log.read_bytes().decode("utf-8", "replace"))

                state = serve._State(inst, token, port=8787)
                with mock.patch("subprocess.Popen", return_value=mock.Mock()):
                    serve._default_restart(state)
                self.assertEqual(self._mode(log), 0o600)
                self.assertEqual(self._mode(inst.logs), 0o700)
                self.assertNotIn(token, log.read_text(encoding="utf-8", errors="replace"))
        finally:
            os.umask(old)

    def test_serve_sem_tty_nao_imprime_o_token(self):
        token = "token-stdout-nao-tty-238"
        buf = io.StringIO()
        with tempfile.TemporaryDirectory() as td:
            inst = _inst(Path(td) / "inst")
            opened: list[str] = []

            def _stop(self, *a, **k):
                raise KeyboardInterrupt

            with mock.patch.dict(os.environ, {
                "BRAIN_SERVE_TOKEN": token,
                "BRAIN_SERVICES_NO_KICK": "1",
                "BRAIN_HOME": str(inst.root),
            }), mock.patch.object(serve.ThreadingHTTPServer, "serve_forever", _stop), \
                    mock.patch("signal.signal", lambda *a, **k: None), \
                    mock.patch("brainlib.util.open_url", side_effect=lambda url: opened.append(url) or True):
                with contextlib_stdout(buf):
                    serve.serve(inst, port=0, open_browser=True)
        out = buf.getvalue()
        self.assertNotIn("#t=", out)
        self.assertNotIn(token, out)
        self.assertIn("127.0.0.1", out)
        self.assertEqual(len(opened), 1)
        self.assertNotIn(token, opened[0])
        self.assertNotIn("t=", opened[0])
        self.assertIn("k=", opened[0])


class EmptyMoveTests(_Bridge):
    def test_upload_vazio_nao_apaga_arquivo_vazio_em_home(self):
        home = Path(self.td.name) / "home-vazio"
        victim = home / "Downloads" / ".hushlogin"
        victim.parent.mkdir(parents=True)
        victim.write_bytes(b"")
        ct, body = _multipart_body(filename=".hushlogin", file_bytes=b"", mode="move", source_path=str(victim))
        with mock.patch("brainlib.serve.Path.home", return_value=home), \
                mock.patch("brainlib.serve._mdfind_candidates", return_value=[str(victim)]):
            code, data = _post(self.port, "/api/inbox", body, self.token, ct)
        self.assertEqual(code, 200, data)
        self.assertTrue(victim.is_file())
        self.assertEqual(victim.read_bytes(), b"")
        remove = json.dumps({"inbox_name": data["name"], "paths": [str(victim)]}).encode()
        with mock.patch("brainlib.serve.Path.home", return_value=home):
            code, gone = _post(self.port, "/api/inbox/remove", remove, self.token, "application/json")
        self.assertEqual(code, 200, gone)
        self.assertEqual(gone["removed"], [])
        self.assertTrue(victim.is_file())


class contextlib_stdout:
    def __init__(self, buf: io.StringIO | None = None):
        self.buf = buf or io.StringIO()
        self._ctx = None

    def __enter__(self):
        import contextlib
        self._ctx = contextlib.redirect_stdout(self.buf)
        return self._ctx.__enter__()

    def __exit__(self, *a):
        return self._ctx.__exit__(*a)


class contextlib_stderr:
    def __enter__(self):
        import contextlib
        self._ctx = contextlib.redirect_stderr(io.StringIO())
        return self._ctx.__enter__()

    def __exit__(self, *a):
        return self._ctx.__exit__(*a)


if __name__ == "__main__":
    unittest.main()
