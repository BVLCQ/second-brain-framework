"""Abrir o painel (macOS): reaproveita a aba do Brain que já está aberta em vez de abrir outra.

Tudo com mocks: nenhum teste toca no navegador real nem nas abas do dono (o `webbrowser.open` interceptado nunca chega
ao `_MacOpen`, e aqui `subprocess.run` é falso)."""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
import webbrowser
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brainlib import util  # noqa: E402

LIVE = "http://127.0.0.1:8787/#t=novo-token"


def _run(running=True, out="ok", code=0, calls=None):
    def fake(argv, **kw):
        if calls is not None:
            calls.append(argv)
        if argv[0].endswith("pgrep"):
            return subprocess.CompletedProcess(argv, 0 if running else 1, "4242\n" if running else "", "")
        if argv[0].endswith("/ps"):
            return subprocess.CompletedProcess(argv, 0, "", "")
        return subprocess.CompletedProcess(argv, code, out, "")
    return fake


def _osas(calls):
    """As chamadas do osascript. argv: osascript -l JavaScript -e <script> <pid> <modo> <prefixo> <destino>."""
    return [c for c in calls if c[0].endswith("osascript")]


class TabPrefixTest(unittest.TestCase):
    def test_only_the_local_bridge_and_files_are_reused(self):
        self.assertEqual(util._tab_prefix("http://127.0.0.1:8787/#t=x"), "http://127.0.0.1:8787/")
        self.assertEqual(util._tab_prefix("http://127.0.0.1:8791/onboarding#t=x"), "http://127.0.0.1:8791/")
        self.assertEqual(util._tab_prefix("file:///v/FRESH/dashboard/index.html#home"), "file:///v/FRESH/dashboard/index.html")
        self.assertIsNone(util._tab_prefix("https://claude.ai/settings/connectors"))
        self.assertIsNone(util._tab_prefix("http://localhost:8787/"))


class FocusOpenTabTest(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(util.sys, "platform", "darwin"),
                  mock.patch.object(util, "_default_browser", return_value=("Safari", "safari"))):
            p.start()
            self.addCleanup(p.stop)

    def test_found_tab_is_focused(self):
        calls: list = []
        with mock.patch("subprocess.run", _run(calls=calls)):
            self.assertTrue(util.focus_open_tab(LIVE))
        osa = _osas(calls)[0]
        self.assertEqual(osa[1:4], ["-l", "JavaScript", "-e"])
        self.assertEqual(osa[4], util._FIND_TAB["safari"])
        self.assertEqual(osa[5], "4242")                  # o processo que o pgrep achou — nunca o nome do app
        self.assertEqual(osa[-3], "set")
        self.assertEqual(osa[-2], "http://127.0.0.1:8787/")
        self.assertRegex(osa[-1], r"^http://127\.0\.0\.1:8787/\?n=[0-9a-f]+$")
        self.assertFalse(any("t=" in str(part) or "novo-token" in str(part) for part in osa))

    def test_no_tab_found_falls_back(self):
        with mock.patch("subprocess.run", _run(out="")):
            self.assertFalse(util.focus_open_tab(LIVE))

    def test_closed_browser_is_never_launched(self):
        calls: list = []
        with mock.patch("subprocess.run", _run(running=False, calls=calls)):
            self.assertFalse(util.focus_open_tab(LIVE))
        self.assertFalse(any(c[0].endswith("osascript") for c in calls), "osascript abriria o navegador fechado")

    def test_denied_permission_or_timeout_falls_back(self):
        with mock.patch("subprocess.run", _run(code=1, out="")):
            self.assertFalse(util.focus_open_tab(LIVE))
        with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired("osascript", 10)):
            self.assertFalse(util.focus_open_tab(LIVE))

    def test_tab_in_non_default_browser_is_found(self):
        """A razão da varredura: a aba do Brain mora num navegador que NÃO é o padrão.
        Padrão (Safari) sem a aba → a varredura continua e acha no Chrome."""
        calls: list = []

        pids = {"Safari": "101", "Google Chrome": "202"}                  # os dois abertos

        def fake(argv, **kw):
            calls.append(argv)
            if argv[0].endswith("pgrep"):
                pid = pids.get(argv[2])
                return subprocess.CompletedProcess(argv, 0 if pid else 1, f"{pid}\n" if pid else "", "")
            if argv[0].endswith("/ps"):
                return subprocess.CompletedProcess(argv, 0, "", "")
            # osascript: só o Chrome tem a aba do Brain
            found = argv[5] == "202"
            return subprocess.CompletedProcess(argv, 0, "ok" if found else "", "")

        with mock.patch.object(util, "_default_browser", return_value=("Safari", "safari")), \
                mock.patch("subprocess.run", fake):
            self.assertTrue(util.focus_open_tab(LIVE))
        chromes = [c for c in _osas(calls) if c[5] == "202"]
        self.assertTrue(chromes, "a varredura precisa ter chegado no Chrome")
        self.assertEqual(chromes[0][4], util._FIND_TAB["chromium"])

    def test_default_browser_is_swept_first(self):
        calls: list = []
        with mock.patch.object(util, "_default_browser", return_value=("Google Chrome", "chromium")), \
                mock.patch("subprocess.run", _run(calls=calls)):
            self.assertTrue(util.focus_open_tab(LIVE))
        first_pgrep = next(c for c in calls if c[0].endswith("pgrep"))
        self.assertEqual(first_pgrep[-1], "Google Chrome")                 # o padrão vem antes dos demais
        self.assertEqual(_osas(calls)[0][4], util._FIND_TAB["chromium"])

    def test_every_instance_of_the_browser_is_searched_by_pid(self):
        """O defeito: o Chrome do dono e um Chrome de automação abertos ao mesmo tempo. O AppleScript por nome
        (`tell application "Google Chrome"`) falava com o de automação, não achava a aba e abria outra a cada clique.
        Por pid, a instância que tem a aba é achada, mesmo não sendo a primeira."""
        calls: list = []

        def fake(argv, **kw):
            calls.append(argv)
            if argv[0].endswith("pgrep"):
                found = argv[2] == "Google Chrome"
                return subprocess.CompletedProcess(argv, 0 if found else 1, "111\n222\n" if found else "", "")
            if argv[0].endswith("/ps"):
                return subprocess.CompletedProcess(argv, 0, "  111 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome\n"
                                                            "  222 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome\n", "")
            return subprocess.CompletedProcess(argv, 0, "ok" if argv[5] == "222" else "", "")

        with mock.patch.object(util, "_default_browser", return_value=("Google Chrome", "chromium")), \
                mock.patch("subprocess.run", fake):
            self.assertTrue(util.focus_open_tab(LIVE, focus_only=True))
        self.assertEqual([c[5] for c in _osas(calls)], ["111", "222"])
        for c in _osas(calls):
            self.assertFalse(any("Chrome" in p or "Safari" in p for p in c[4:]), "o alvo é o processo, não o nome")

    def test_headless_instance_is_never_searched(self):
        """Um Chrome headless (o navegador de um agente) não tem janela na tela: focar uma aba ali não mostraria
        nada. Ele fica de fora mesmo se tiver a aba do Brain; sem outra instância, quem chama abre a aba normal."""
        ps_out = ("  111 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome --headless=new --user-data-dir=/x\n"
                  "  222 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome\n")

        def fake_for(pgrep_out, calls):
            def fake(argv, **kw):
                calls.append(argv)
                if argv[0].endswith("pgrep"):
                    found = argv[2] == "Google Chrome"
                    return subprocess.CompletedProcess(argv, 0 if found else 1, pgrep_out if found else "", "")
                if argv[0].endswith("/ps"):
                    return subprocess.CompletedProcess(argv, 0, ps_out, "")
                return subprocess.CompletedProcess(argv, 0, "ok", "")
            return fake

        with mock.patch.object(util, "_default_browser", return_value=("Google Chrome", "chromium")):
            calls: list = []
            with mock.patch("subprocess.run", fake_for("111\n222\n", calls)):
                self.assertTrue(util.focus_open_tab(LIVE, focus_only=True))
            self.assertEqual([c[5] for c in _osas(calls)], ["222"])
            calls = []
            with mock.patch("subprocess.run", fake_for("111\n", calls)):
                self.assertFalse(util.focus_open_tab(LIVE, focus_only=True))
            self.assertEqual(_osas(calls), [])

    def test_keep_route_reads_and_writes_the_same_instance(self):
        calls: list = []

        def fake(argv, **kw):
            calls.append(argv)
            if argv[0].endswith("pgrep"):
                found = argv[2] == "Google Chrome"
                return subprocess.CompletedProcess(argv, 0 if found else 1, "111\n222\n" if found else "", "")
            if argv[0].endswith("/ps"):
                return subprocess.CompletedProcess(argv, 0, "", "")
            pid, mode = argv[5], argv[6]
            if mode == "read":
                return subprocess.CompletedProcess(argv, 0, "http://127.0.0.1:8787/#todo" if pid == "222" else "", "")
            return subprocess.CompletedProcess(argv, 0, "ok" if pid == "222" else "", "")

        with mock.patch.object(util, "_default_browser", return_value=("Google Chrome", "chromium")), \
                mock.patch("subprocess.run", fake):
            self.assertTrue(util.focus_open_tab(LIVE, keep_route=True))
        sets = [c for c in _osas(calls) if c[6] == "set"]
        self.assertEqual(len(sets), 1)
        self.assertEqual(sets[0][5], "222")
        self.assertRegex(sets[0][-1], r"^http://127\.0\.0\.1:8787/\?n=[0-9a-f]+#todo$")

    def test_unknown_default_browser_or_foreign_url_is_left_alone(self):
        # padrão desconhecido: varre os navegadores controláveis que existirem (a aba do Brain pode
        # morar num navegador que não é o padrão — ruling "manage the user's browser"), mas nunca
        # ABRE nada: sem navegador rodando, é False na primeira consulta e sem osascript.
        calls: list = []
        with mock.patch.object(util, "_default_browser", return_value=None), \
                mock.patch("subprocess.run", _run(running=False, calls=calls)):
            self.assertFalse(util.focus_open_tab(LIVE))
            self.assertFalse(any(c[0].endswith("osascript") for c in calls))
        with mock.patch("subprocess.run", side_effect=AssertionError("não deveria consultar nada")):
            self.assertFalse(util.focus_open_tab("https://example.com/"))

    def test_chromium_family_uses_its_own_script(self):
        calls: list = []
        with mock.patch.object(util, "_default_browser", return_value=("Google Chrome", "chromium")), \
                mock.patch("subprocess.run", _run(calls=calls)):
            self.assertTrue(util.focus_open_tab(LIVE))
        osa = _osas(calls)[0]
        self.assertIn('"activeTabIndex"', osa[4])
        self.assertIn('"currentTab"', util._FIND_TAB["safari"])


class MacOpenTest(unittest.TestCase):
    def test_reused_tab_skips_the_new_window(self):
        b = util._MacOpen("/usr/bin/open")
        with mock.patch.object(util, "focus_open_tab", return_value=True), \
                mock.patch.object(webbrowser.BackgroundBrowser, "open", return_value=True) as opened:
            self.assertTrue(b.open(LIVE))
        opened.assert_not_called()

    def test_without_a_tab_it_opens_as_before(self):
        b = util._MacOpen("/usr/bin/open")
        with mock.patch.object(util, "focus_open_tab", return_value=False), \
                mock.patch.object(webbrowser.BackgroundBrowser, "open", return_value=True) as opened:
            self.assertTrue(b.open(LIVE))
        opened.assert_called_once()

    def test_intercepted_webbrowser_never_touches_real_tabs(self):
        with mock.patch.object(util, "focus_open_tab", side_effect=AssertionError("tocou nas abas")), \
                mock.patch("webbrowser.open", return_value=True):
            self.assertTrue(util.open_url(LIVE))


class FindTabScriptTest(unittest.TestCase):
    def test_one_script_per_family_with_no_placeholder_left(self):
        for family in ("safari", "chromium"):
            script = util._FIND_TAB[family]
            self.assertNotIn("__", script, family)
            self.assertIn("applicationWithProcessIdentifier", script)   # por pid: nunca `tell application "<nome>"`
            self.assertNotIn("tell application", script)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("osacompile"), "só no macOS")
    def test_scripts_compile(self):
        for family in ("safari", "chromium"):
            with tempfile.TemporaryDirectory() as td:
                src = Path(td) / "a.js"
                src.write_text(util._FIND_TAB[family], encoding="utf-8")
                r = subprocess.run(["osacompile", "-l", "JavaScript", "-o", str(Path(td) / "a.scpt"), str(src)],
                                   capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)


class PageTokenHandoffTest(unittest.TestCase):
    def test_page_accepts_token_only_on_boot_not_hashchange(self):
        """#t= é consumido só no boot (carregamento completo); hashchange com t= não guarda token nem recarrega."""
        js = (ROOT / "brainlib/assets/src/extra.js").read_text(encoding="utf-8")
        self.assertIn("consumeBootToken()", js)
        self.assertIn('window.addEventListener("hashchange"', js)
        self.assertNotIn("if (tok !== TOK) location.reload();", js)


if __name__ == "__main__":
    unittest.main()
