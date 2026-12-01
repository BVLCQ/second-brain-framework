"""Painel em português: cartão, brief, atividade, saúde, token do GitHub (#256 #249 #255 #254 #253 #240 #225)."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainlib import activity, doctor, mcp_server  # noqa: E402
from brainlib.core import Brain  # noqa: E402

SRC = ROOT / "brainlib" / "assets" / "src"
ASSETS = ROOT / "brainlib" / "assets"
FORBIDDEN = (
    "só abre e lê issues",
    "o risco é mínimo",
    "No expiration",
    "sem validade",
    "Copiar comando",
    "comando copiado",
    "rode no terminal",
    "brain doctor --online",
)
UI_FILES = (
    SRC / "extra.js",
    SRC / "core.js",
    SRC / "shell.html",
    ASSETS / "onboarding.html",
    ASSETS / "dashboard.html",
    ASSETS / "portfolio.html",
)


class CardTitleCssTests(unittest.TestCase):
    def test_so_o_cabecalho_direto_da_coluna_fica_em_maiusculas(self):
        css = (SRC / "dashboard.css").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\.col\s+h[23]", css), "`.col h2/h3` sem `>` ainda alcança o título do cartão")
        self.assertIn(".col > h2", css)
        self.assertIn(".col > h3", css)
        self.assertIn(".card-title{font-weight:600;", css)
        self.assertIn("font-size:14px", css.split(".card-title{", 1)[1].split("}", 1)[0])
        self.assertIn("color:var(--ink)", css.split(".card-title{", 1)[1].split("}", 1)[0])


class BriefCodeTests(unittest.TestCase):
    def test_code_span_com_id_que_nao_comeca_por_letra_nao_quebra_o_brief(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node ausente")
        script = r"""
const fs = require("fs");
const model = {counts:{}, questions:[], proposals:[], outbox:[], health:[], deliveries:[], feedback:[],
  actions:[], shares:[], people:[], projects:[], goals:[], decisions:[], owner:{name:"Marina"},
  portfolio:{areas:[], processes:[], opportunities:[], gaps:{}}, today:"2026-10-09", notes:[],
  agenda:[], deliverables_done:[], focus:null, freshness:{}, daily_brief:{}};
const el = () => ({innerHTML:"", textContent:"", dataset:{}, hidden:false, classList:{add(){},remove(){},toggle(){},contains(){return false}},
  addEventListener(){}, querySelector(){return null}, querySelectorAll(){return []}, appendChild(){}, style:{}});
global.document = {getElementById: id => id === "data" ? {textContent: JSON.stringify(model)} : el(),
  querySelector: () => el(), querySelectorAll: () => [], addEventListener(){}, documentElement:{dataset:{}}};
global.addEventListener = () => {};
global.window = global; global.scrollTo = () => {}; global.localStorage = {getItem:()=>null, setItem(){}};
global.matchMedia = () => ({matches:false}); global.location = {hash:"#home", protocol:"file:"};
eval(fs.readFileSync("brainlib/assets/src/core.js", "utf8"));
const samples = ["veja `(TASK-0001)` agora", "veja `#TASK-0001` agora", "veja `✓ TASK-0007` agora"];
for (const s of samples) {
  let html;
  try { html = window.BRAIN.briefHtml(s); }
  catch (e) { console.error("THROW", s, e); process.exit(1); }
  if (!html.includes("bd-code")) { console.error("SEM CODE", s, html); process.exit(1); }
  if (html.includes("<script")) { console.error("XSS", html); process.exit(1); }
}
if (window.BRAIN.bdEnt("(TASK-0001)") !== null) { console.error("bdEnt devia ser null"); process.exit(1); }
if (window.BRAIN.bdEnt("#TASK-0001") !== null) process.exit(1);
const html = window.BRAIN.briefHtml("veja `(TASK-0001)` agora");
if (!html.includes("(TASK-0001)") && !html.includes("&#40;TASK-0001&#41;")) {
  console.error("span nao escapado", html); process.exit(1);
}
console.log("ok");
"""
        proc = subprocess.run([node, "-e", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("ok", proc.stdout)


class PlainLanguageTests(unittest.TestCase):
    def test_textos_mostrados_nao_mandam_ao_terminal(self):
        for path in UI_FILES:
            text = path.read_text(encoding="utf-8")
            for phrase in FORBIDDEN:
                self.assertNotIn(phrase, text, f"{path.name} ainda diz {phrase!r}")

    def test_guia_do_token_recomenda_fine_grained_e_aviso_do_classico(self):
        guide = (ROOT / "guides" / "user-guide.md").read_text(encoding="utf-8")
        token = guide.split("#### `/feedback`", 1)[1].split("#### `/backup`", 1)[0]
        for phrase in ("só abre e lê issues", "o risco é mínimo", "No expiration", "sem validade"):
            self.assertNotIn(phrase, token)
        self.assertIn("90 dias", token)
        self.assertIn("fine-grained", token)
        self.assertIn("escrever código", token)

    def test_frases_de_atividade_nao_tem_comando(self):
        said = activity.sentence_for_argv(["action", "close", "TASK-0001", "--how", "feito"])
        self.assertTrue(said.startswith("Fechei"))
        self.assertNotIn("--", said)
        self.assertFalse(said.lower().startswith("brain "))
        self.assertNotIn("docker ", said.lower())

    def test_causa_da_saude_e_frase(self):
        cause = doctor.plain_cause({"title": "noturno", "detail": "nunca rodou — `brain setup --only noturno`"})
        self.assertIn("agendada", cause)
        self.assertNotIn("--", cause)
        self.assertNotIn("brain ", cause)
        self.assertNotIn("docker ", cause.lower())


class HealthMcpTests(unittest.TestCase):
    def test_brain_health_casa_com_o_doctor(self):
        from datetime import timedelta

        from brainlib import config, util
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            for zone in ("PROFILE", "PLANNING", "RAW/inbox", "PROCESSED", "FRESH", "reports", "logs"):
                (tmp / "vault" / zone).mkdir(parents=True, exist_ok=True)
            (tmp / "config").mkdir(parents=True, exist_ok=True)
            today = util.today().isoformat()
            horizon = (util.today() + timedelta(days=30)).isoformat()
            (tmp / "config" / "brain.toml").write_text(
                '[owner]\nid = "marina-demo"\nname = "Marina Demo"\n\n[memory]\nengine = "none"\n',
                encoding="utf-8")
            (tmp / "vault" / "PLANNING" / "goals.md").write_text(
                f"## GOAL-1 — Fornada\n- status: ativo\n- horizonte: {horizon}\n- por quê: demo\n\n"
                f"### PROJ-1 — Forno\n- status: ativo\n- dono: marina-demo\n"
                f"- [ ] PROJ-1.1 Conferir · prazo: {today} · peso: 1\n",
                encoding="utf-8")
            (tmp / "vault" / "PROCESSED" / "_ledger").mkdir(parents=True, exist_ok=True)
            (tmp / "vault" / "PROCESSED" / "_ledger" / "events.jsonl").write_text("", encoding="utf-8")
            brain = Brain(config.load(tmp))
            rows = doctor.health_rows(brain)
            checks = doctor.checks(brain)
            self.assertEqual([(r["level"], r["title"]) for r in rows], [(c["level"], c["title"]) for c in checks])
            for row in rows:
                self.assertIn("cause", row)
                self.assertIn("fixable", row)
                self.assertNotIn("--", row["cause"])
                self.assertFalse(row["cause"].lower().startswith("brain "))
                self.assertNotIn("docker ", row["cause"].lower())
            import os
            os.environ["BRAIN_HOME"] = str(tmp)
            try:
                via = mcp_server.call_tool("brain_health", {})
            finally:
                os.environ.pop("BRAIN_HOME", None)
            self.assertEqual([(r["level"], r["title"]) for r in via], [(c["level"], c["title"]) for c in checks])


class CockpitSourceTests(unittest.TestCase):
    def test_inicio_e_fora_do_plano_estao_no_painel(self):
        core = (SRC / "core.js").read_text(encoding="utf-8")
        self.assertIn('class="cockpit"', core)
        self.assertIn("Me devem", core)
        self.assertIn("Fora do plano", core)
        self.assertIn("decida se entra num projeto ou sai da lista", core)
        self.assertIn("data-need-full", core)
        self.assertNotIn("q.text.slice(0, 100)", core)
        self.assertNotIn("m.text.slice(0, 90)", core)
        shell = (SRC / "shell.html").read_text(encoding="utf-8")
        self.assertIn("Atividade", shell)
        self.assertIn(">atividade<", shell)
        self.assertNotIn(">CLI<", shell)


if __name__ == "__main__":
    unittest.main()
