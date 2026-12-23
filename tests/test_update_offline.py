"""Falha de rede no fetch do `brain update`: tenta de novo e explica em português; e o botão da faixa de dados
desatualizados chama o /update do agente, não a atualização do framework."""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainlib import upstream, util  # noqa: E402

DNS = "fatal: unable to access 'https://example.com/framework.git/': Could not resolve host: example.com"


def _result(rc: int, err: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(["git"], rc, "", err)


class FetchRetryTests(unittest.TestCase):
    def _fetch(self, results: list, waits=(2, 4, 8)):
        """Roda `_fetch` com respostas em fila; devolve (chamadas, esperas, stderr, erro)."""
        queue, calls, slept = list(results), [], []

        def git(_root, *args, **_kw):
            calls.append(args)
            return queue.pop(0)

        err, failure = io.StringIO(), None
        with mock.patch.object(upstream.time, "sleep", slept.append), contextlib.redirect_stderr(err):
            try:
                upstream._fetch(git, Path("."), "origin", "main", waits)
            except util.BrainError as e:
                failure = e
        return calls, slept, err.getvalue(), failure

    def test_rede_que_volta_na_segunda_tentativa_nao_e_erro(self):
        calls, slept, err, failure = self._fetch([_result(128, DNS), _result(0)])
        self.assertIsNone(failure)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])
        self.assertEqual(slept, [2])
        self.assertIn("nova tentativa em 2s", err)

    def test_sem_rede_ate_o_fim_explica_em_portugues(self):
        calls, slept, _err, failure = self._fetch([_result(128, DNS)] * 4)
        self.assertEqual((len(calls), slept), (4, [2, 4, 8]))
        self.assertIn("sem conexão no momento", str(failure))
        self.assertIn("4 tentativas", str(failure))
        for cru in ("fatal", "Could not resolve", "https://"):
            self.assertNotIn(cru, str(failure))

    def test_falha_que_nao_e_de_rede_sobe_na_hora_com_a_mensagem_do_git(self):
        for msg in ("fatal: Authentication failed for 'https://example.com/'",
                    "fatal: couldn't find remote ref refs/heads/main",
                    "The requested URL returned error: 403"):
            with self.subTest(msg=msg):
                calls, slept, _err, failure = self._fetch([_result(128, msg)])
                self.assertEqual((len(calls), slept), (1, []))
                self.assertIn(msg, str(failure))

    def test_sem_esperas_falha_na_primeira(self):
        calls, slept, _err, failure = self._fetch([_result(128, DNS)], waits=())
        self.assertEqual((len(calls), slept), (1, []))
        self.assertIn("sem conexão no momento", str(failure))
        self.assertNotIn("tentativas", str(failure))

    def test_mensagens_de_rede_reconhecidas(self):
        for msg in (DNS, "ssh: Could not resolve hostname example.com: nodename nor servname provided",
                    "Failed to connect to example.com port 443 after 75000 ms: Couldn't connect to server",
                    "connect: Network is unreachable", "Recv failure: Connection reset by peer"):
            self.assertIsNotNone(upstream._network_failure(msg), msg)


@unittest.skipUnless(shutil.which("node"), "node ausente no ambiente")
class PanelTests(unittest.TestCase):
    """Executa o trecho real do extra.js (o IIFE da atualização) com a ponte simulada."""

    def _run(self, live: bool) -> dict:
        src = (ROOT / "brainlib/assets/src/extra.js").read_text(encoding="utf-8")
        block = src[src.index("// ── atualização via ponte (/api/update)"):]
        block = block[:block.index("\n})();") + len("\n})();")]
        script = r"""
const listeners = [], agent = [], toasts = [], urls = [];
const els = {newslog: {innerHTML: "", hidden: true}, newsback: {classList: {add(){}}, dataset: {}}, newsfb: {}};
const document = {getElementById: id => els[id] || null, querySelectorAll: () => [],
  addEventListener: (ev, fn) => { if (ev === "click") listeners.push(fn); }};
const window = {}, LIVE = __LIVE__, TOK = "", esc = s => String(s), toast = s => toasts.push(s);
let release; const running = new Promise(r => { release = r; });
const runAgent = (...a) => { agent.push(a); return running; };
const setTimeout = fn => { Promise.resolve().then(fn); return 1; }, clearTimeout = () => {};
const fetch = async u => { urls.push(u); return {ok: true, status: 200, json: async () => ({ok: true, job: "j1"})}; };
const api = async () => ({status: "error", lines: ["⚠ sem resposta da rede; nova tentativa em 2s", "ERRO: sem conexão no momento"]});
const btn = attr => { const el = {disabled: false, closest: sel => sel === "[" + attr + "]" ? el : null}; return el; };
const click = el => listeners.forEach(fn => fn({target: el, preventDefault(){}}));
__BLOCK__
(async () => {
  const tick = () => new Promise(r => setImmediate(r));
  const data = btn("data-agent-update");
  click(data); click(data); await tick();
  const during = data.disabled, afterData = urls.slice();
  release(); await tick();
  click(btn("data-brain-update")); await tick(); await tick();
  console.log(JSON.stringify({agent, toasts, during, after: data.disabled, afterData, urls, log: els.newslog.innerHTML}));
})();
"""
        script = script.replace("__LIVE__", "true" if live else "false").replace("__BLOCK__", block)
        with tempfile.TemporaryDirectory() as td:
            js = Path(td) / "t.js"
            js.write_text(script, encoding="utf-8")
            r = subprocess.run([shutil.which("node"), str(js)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_botao_da_faixa_roda_o_update_do_agente_uma_vez(self):
        res = self._run(live=True)
        self.assertEqual(res["agent"], [["update", "", "atualizar tudo", "/update"]])
        self.assertEqual(res["afterData"], [])            # não toca em /api/update (framework)
        self.assertTrue(res["during"])
        self.assertFalse(res["after"])

    def test_log_da_atualizacao_nao_repete_erro(self):
        res = self._run(live=True)
        self.assertEqual(res["urls"], ["/api/update"])
        self.assertIn("✗ sem conexão no momento", res["log"])
        self.assertIn("⚠ sem resposta da rede", res["log"])
        self.assertNotIn("ERRO:", res["log"])

    def test_sem_ponte_orienta_abrir_o_aplicativo(self):
        res = self._run(live=False)
        self.assertEqual(res["agent"], [])
        self.assertIn("Abra o aplicativo Brain para atualizar.", res["toasts"])


if __name__ == "__main__":
    unittest.main()
