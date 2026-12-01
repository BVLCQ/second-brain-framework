"""Onboarding no navegador (brainlib/onboard.py + rotas /api/onboard/* da ponte)."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import tomllib
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from brainlib import config, onboard, serve, util       # noqa: E402
from brainlib.core import Brain                         # noqa: E402

TEMPLATE_PROFILE = "# PROFILE\n\n## Papel\n\n(a preencher no /init)\n"


def _inst(tmp: Path) -> config.Instance:
    for d in ("config", "vault/PLANNING", "vault/PROFILE", "vault/RAW/inbox", "vault/PROCESSED", "vault/FRESH",
              "vault/reports"):
        (tmp / d).mkdir(parents=True, exist_ok=True)
    (tmp / "config" / "brain.toml").write_text(
        '[owner]\nid = "eu"\nname = "Dono do cérebro"\n\n[work]\nstart = "09:00"\nend = "18:00"\n', encoding="utf-8")
    (tmp / "vault" / "PLANNING" / "goals.md").write_text("# PLANNING\n", encoding="utf-8")
    (tmp / "vault" / "PROFILE" / "profile.md").write_text(TEMPLATE_PROFILE, encoding="utf-8")
    return config.load(tmp)


class StepTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.b = Brain(_inst(self.tmp))

    def tearDown(self):
        self._td.cleanup()

    def test_fresh_instance_needs_onboarding_and_finish_closes_it(self):
        self.assertTrue(onboard.needed(self.b))
        onboard._save_progress(self.b.inst, finished="2026-01-01")
        self.assertFalse(onboard.needed(self.b))

    def test_configured_instance_without_progress_does_not_need_it(self):
        onboard.save_about(self.b, {"name": "Marina Demo"})
        (self.tmp / "vault/PROFILE/profile.md").write_text("# PROFILE\n\n## Papel\n\nPadeira.\n", encoding="utf-8")
        onboard._progress_file(self.b.inst).unlink()
        self.assertFalse(onboard.needed(self.b))

    def test_about_generates_the_id_from_the_name(self):
        r = onboard.save_about(self.b, {"name": "Marina Demo", "nickname": "Mari", "role": "Padeira",
                                        "email": "contato@example.com"})
        self.assertEqual(r["id"], "marina-demo")
        cfg = tomllib.loads((self.tmp / "config/brain.toml").read_text(encoding="utf-8"))
        self.assertEqual(cfg["owner"]["id"], "marina-demo")
        p = self.b.state.people["marina-demo"]
        self.assertEqual((p.name, p.aliases, p.role, p.email), ("Marina Demo", ["Mari"], "Padeira", "contato@example.com"))
        ev = [e for e in self.b.read_events() if e["type"] == "person.added"][0]
        self.assertEqual((ev["by"], ev["prov"]), ("owner", "declarado"))

    def test_about_again_keeps_the_id_and_adds_the_alias(self):
        onboard.save_about(self.b, {"name": "Marina Demo"})
        onboard.save_about(self.b, {"name": "Marina D. Demo", "nickname": "Mari"})
        self.assertEqual(self.b.owner, "marina-demo")
        self.assertEqual(self.b.state.people["marina-demo"].name, "Marina D. Demo")
        self.assertIn("Mari", self.b.state.people["marina-demo"].aliases)

    def test_about_validates(self):
        with self.assertRaises(util.BrainError):
            onboard.save_about(self.b, {"name": "  "})
        with self.assertRaises(util.BrainError):
            onboard.save_about(self.b, {"name": "Marina", "email": "sem-arroba"})

    def test_profile_preview_then_save_and_no_silent_overwrite(self):
        onboard.save_about(self.b, {"name": "Marina Demo", "nickname": "Mari", "role": "Padeira"})
        md = onboard.profile_markdown(self.b, {"about": "Cuido da produção.", "focus": "Abrir a 2ª loja."})
        self.assertIn("Marina Demo (Mari) — Padeira.", md)
        self.assertIn("## Sobre mim\n\nCuido da produção.", md)
        onboard.save_profile(self.b, {"markdown": md})
        self.assertFalse(onboard.profile_is_template(self.b.inst))
        with self.assertRaises(util.BrainError):                    # já escrito: só com confirmação explícita
            onboard.save_profile(self.b, {"markdown": md})
        onboard.save_profile(self.b, {"markdown": md, "overwrite": True})
        with self.assertRaises(util.BrainError):
            onboard.save_profile(self.b, {"markdown": "lixo", "overwrite": True})

    def test_routine_validates_and_saves(self):
        onboard.save_routine(self.b, {"timezone": "America/Sao_Paulo", "start": "08:30", "end": "17:30",
                                      "lunch": "12:00-13:00"})
        self.assertEqual(self.b.inst.cfg["work"]["start"], "08:30")
        for bad in ({"timezone": "Marte/Olympus"}, {"start": "18:00", "end": "09:00"}, {"lunch": "meio-dia"}):
            data = {"timezone": "UTC", "start": "09:00", "end": "18:00", "lunch": "", **bad}
            with self.assertRaises(util.BrainError):
                onboard.save_routine(self.b, data)

    def test_connectors_enable_only_read_tools_and_simple_sources(self):
        from brainlib import watch
        from unittest import mock
        with mock.patch("shutil.which", side_effect=lambda k: "/usr/local/bin/claude" if k == "claude" else None):
            onboard.enable_connectors(self.b, {"connectors": ["slack", "gmail", "inexistente"],
                                               "slack_channels": "#time-demo, compras, #ruim;rm"})
            allow = self.b.inst.cfg["runner"]["allow"]
            self.assertIn("mcp__claude_ai_Slack__slack_read_channel", allow)
            self.assertIn("mcp__claude_ai_Gmail__search_threads", allow)
            self.assertFalse([r for r in allow if config.is_external_write(r)], "nenhuma ferramenta de escrita")
            self.assertFalse([r for r in allow if "send" in r or "create" in r])
            onboard.enable_connectors(self.b, {"connectors": ["slack", "gmail"], "slack_channels": "#time-demo"})
            self.assertEqual(len(self.b.inst.cfg["runner"]["allow"]), len(allow))          # idempotente
        keys = {s["key"] for s in watch.list_sources(self.b.inst)}
        self.assertEqual(keys, {"gmail-hoje", "slack-time-demo", "slack-compras"})

    def test_connectors_enable_without_claude_still_creates_sources(self):
        """Máquina sem Claude Code (Hermes/Cursor/Codex): sem allow-rules, com fontes — e 'ligado' vale."""
        from unittest import mock
        with mock.patch("shutil.which", return_value=None):
            r = onboard.enable_connectors(self.b, {"connectors": ["gmail"]})
            self.assertEqual(r["allow_rules"], "puladas — permissões de ferramenta são do seu agente (Hermes/Cursor/Codex)")
        self.assertEqual(self.b.inst.cfg["runner"]["allow"], [])
        self.assertIn("gmail-hoje", {s["key"] for s in onboard.state(self.b)["sources"]})
        st = {c["key"]: c["enabled"] for c in onboard.state(self.b)["connectors"]}
        self.assertTrue(st["gmail"])                                        # a FONTE vale como ligado

    def test_parse_mcp_list(self):
        out = onboard.parse_mcp_list("Checking…\n\nclaude.ai Slack: https://x/mcp - ✔ Connected\n"
                                     "claude.ai Gmail: https://y - ! Needs authentication\n"
                                     "claude.ai Outro: https://z - ✘ Failed to connect\n")
        self.assertEqual(out, {"claude.ai Slack": "connected", "claude.ai Gmail": "auth", "claude.ai Outro": "error"})
        st = {c["key"]: c["status"] for c in onboard.connector_status(out, self.b.inst.cfg)}
        self.assertEqual((st["slack"], st["gmail"], st["drive"]), ("connected", "auth", "missing"))

    def test_keys_accept_only_known_names_and_never_echo_values(self):
        r = onboard.save_keys(self.b, {"GITHUB_TOKEN": "github_pat_FAKE", "PATH": "/tmp/x"})
        self.assertEqual(r["keys"]["GITHUB_TOKEN"], True)
        self.assertEqual(r["keys"]["GOOGLE_CLIENT_ID"], False)   # nomes google aparecem como não-definidos
        env = config.load_env(self.b.inst)
        self.assertEqual(env.get("GITHUB_TOKEN"), "github_pat_FAKE")
        self.assertNotIn("PATH=/tmp/x", (self.tmp / "config/.env").read_text(encoding="utf-8"))
        self.assertNotIn("github_pat_FAKE", json.dumps(onboard.state(self.b)))
        with self.assertRaises(util.BrainError):
            onboard.save_keys(self.b, {"GITHUB_TOKEN": "com espaço"})

    def test_setup_status_comes_from_real_state_not_from_skipped_steps(self):
        """A Visão geral de Configurações: pular um passo o marca como visto, mas ele segue "depois"."""
        for step in ("sobre", "conectores", "memoria", "chaves"):
            onboard.run_action(self.b, "skip", {"step": step})
        st = onboard.state(self.b)["setup"]
        self.assertEqual({k: st[k] for k in ("perfil", "conectores", "memoria", "integracoes")},
                         {"perfil": False, "conectores": False, "memoria": False, "integracoes": False})
        onboard.save_about(self.b, {"name": "Marina Demo"})
        (self.tmp / "vault/PROFILE/profile.md").write_text("# PROFILE\n\n## Papel\n\nPadeira.\n", encoding="utf-8")
        onboard.enable_connectors(self.b, {"connectors": ["gmail"]})
        onboard.save_keys(self.b, {"GITHUB_TOKEN": "github_pat_FAKE"})
        st = onboard.state(self.b)["setup"]
        self.assertTrue(st["perfil"] and st["conectores"] and st["integracoes"] and st["rotina"])
        self.assertFalse(st["memoria"])                                   # nenhuma memória = depois, não erro

    def test_panel_hosts_the_setup_steps_in_configuracoes(self):
        """Os passos moram em Configurações. A face cai na primeira página de verdade, não num rótulo."""
        from brainlib import render
        html = render.ASSET.read_text(encoding="utf-8")
        self.assertNotIn('id="onboard"', html)
        tabs = html.split("const TABS_CFG = [", 1)[1].split("];", 1)[0]
        for step in ("cfg/perfil", "cfg/rotina", "cfg/conectores", "cfg/memoria", "cfg/integracoes", "cfg/inicio", "cfg/saude"):
            self.assertIn(f'"{step}"', tabs)
        self.assertLess(tabs.index('"cfg/inicio"'), tabs.index('"cfg/perfil"'))   # a Visão geral abre a face
        self.assertIn('t[3] !== "badge"', html)
        self.assertIn('"cfg/" + (seg[1] || "inicio")', html)               # #cfg sem passo cai na Visão geral
        for step in ("inicio", "perfil", "rotina", "conectores", "integracoes"):
            self.assertIn(f'V["cfg/{step}"]', html)

    def test_memory_later_and_full_needs_consent(self):
        onboard.save_about(self.b, {"name": "Marina Demo"})   # #78: a tarefa "fazer depois" precisa do dono registrado
        r = onboard.apply_memory(self.b, {"mode": "full", "later": True})
        self.assertTrue(r["later"])
        self.assertEqual(r["mode"], "full")
        self.assertTrue(r["id"])
        self.assertEqual(onboard.progress(self.b.inst)["memory_later"], "full")
        with self.assertRaises(util.BrainError):
            onboard.apply_memory(self.b, {"mode": "full", "key": "sk-x"})
        with self.assertRaises(util.BrainError):
            onboard.apply_memory(self.b, {"mode": "turbo"})

    def test_memory_full_accepts_local_embeddings_with_a_cloud_default_and_openai_default_model(self):
        # a exigência de nuvem do full vale só para o LLM: embeddings local passa pela validação do painel…
        from brainlib import setup as _setup
        v = _setup.validate_memory_setup({"mode": "full", "consent": True, "key": "sk-x",
                                          "provider": "anthropic", "embeddings": "local"})
        self.assertEqual((v["mode"], v["emb"]), ("full", "local"))
        # …mas um payload que não nomeia embeddings no full segue caindo no default de nuvem
        v = _setup.validate_memory_setup({"mode": "full", "consent": True, "key": "sk-x", "provider": "anthropic"})
        self.assertEqual(v["emb"], "fireworks")
        # e o painel descreve o cardápio do full com o recomendado de nuvem (o `local` não é o padrão)
        emb = {x["key"]: x for x in onboard.state(self.b)["memory"]["providers"]["embeddings"]}
        self.assertTrue(emb["fireworks"]["recommended_cloud"])
        self.assertFalse(emb["local"].get("recommended_cloud"))
        # provedor fora do registro segue recusado antes do job
        with self.assertRaises(util.BrainError):
            onboard.apply_memory(self.b, {"mode": "full", "consent": True, "key": "sk-x",
                                          "provider": "anthropic", "embeddings": "turbo"})
        # openai sem modelo é caminho válido (2.32.1): vazio = default do servidor pinado,
        # gravado explícito no set_slot — a validação de porta não recusa mais
        from brainlib import setup as _setup
        v = _setup.validate_memory_setup({"mode": "full", "consent": True, "key": "sk-x", "provider": "openai"})
        self.assertEqual(v["provider"], "openai")
        self.assertEqual(v["model"], "gpt-6-luna")
        # embed aceita local ou nuvem — nada além disso
        with self.assertRaises(util.BrainError):
            onboard.apply_memory(self.b, {"mode": "embed", "embeddings": "turbo"})
        # reranker fora do registro é recusado
        with self.assertRaises(util.BrainError):
            onboard.apply_memory(self.b, {"mode": "full", "consent": True, "key": "sk-x",
                                          "provider": "anthropic", "reranker": "nope"})

    def test_upload_lands_in_the_inbox_with_a_safe_name(self):
        r = onboard.save_upload(self.b, "../../../etc/Planejamento 2027 (v2).PDF", b"%PDF-1.4 teste")
        self.assertEqual(r["name"], "planejamento-2027-v2.pdf")
        self.assertTrue((self.tmp / "vault/RAW/inbox/planejamento-2027-v2.pdf").exists())
        self.assertEqual(onboard.save_upload(self.b, "Planejamento 2027 (v2).pdf", b"x")["name"],
                         "planejamento-2027-v2-2.pdf")                       # colisão: sufixo, nunca sobrescreve
        for name, body in (("virus.exe", b"x"), ("vazio.pdf", b""), ("grande.pdf", b"x" * (onboard.UPLOAD_MAX + 1))):
            with self.assertRaises(util.BrainError):
                onboard.save_upload(self.b, name, body)
        self.assertEqual(sorted(onboard.progress(self.b.inst)["planning_sources"]),
                         ["RAW/inbox/planejamento-2027-v2-2.pdf", "RAW/inbox/planejamento-2027-v2.pdf"])

    def test_proposal_parsing_cleans_what_the_agent_returns(self):
        text = 'Pronto:\n```json\n{"goals": [{"title": "Abrir a 2ª loja", "horizon": "março", "why": "não consta",' \
               ' "projects": [{"title": "Ponto", "deliverables": [{"title": "Escolher", "due": "2026-12-15"},' \
               ' {"title": "", "due": ""}]}]}, {"title": ""}], "summary": "Você quer abrir a 2ª loja."}\n```'
        p = onboard._parse_proposal(text)
        self.assertEqual(p["goals"], [{"title": "Abrir a 2ª loja", "horizon": "", "why": "",
                                       "projects": [{"title": "Ponto",
                                                     "deliverables": [{"title": "Escolher", "due": "2026-12-15"}]}]}])
        with self.assertRaises(util.BrainError):
            onboard._parse_proposal("não entendi")

    def test_planning_apply_goes_through_the_gate(self):
        onboard.save_about(self.b, {"name": "Marina Demo"})
        proposal = {"goals": [{"title": "Abrir a 2ª loja", "horizon": "2027-03-31", "why": "crescer",
                               "projects": [{"title": "Ponto", "deliverables": [{"title": "Escolher", "due": ""}]}]}]}
        with self.assertRaises(util.BrainError):                     # sem a confirmação, nada nasce
            onboard.apply_planning(self.b, {"proposal": proposal})
        self.assertEqual(self.b.plan.goals, {})
        r = onboard.apply_planning(self.b, {"proposal": proposal, "approved": True})
        self.assertEqual(r["created"], ["GOAL-1", "PROJ-1", "PROJ-1.1"])
        changed = [e for e in self.b.read_events() if e["type"] == "plan.changed"]
        self.assertEqual(len(changed), 2)
        self.assertTrue(all(e["data"]["approval"] for e in changed))
        self.assertIn("aprovado:", (self.tmp / "vault/PLANNING/log.md").read_text(encoding="utf-8"))


class MoreStepTests(unittest.TestCase):
    setUp, tearDown = StepTests.setUp, StepTests.tearDown

    def test_unchecking_a_connector_revokes_its_rules_and_default_source(self):
        from unittest import mock
        from brainlib import watch
        with mock.patch("shutil.which", side_effect=lambda k: "/usr/local/bin/claude" if k == "claude" else None):
            onboard.enable_connectors(self.b, {"connectors": ["slack", "gmail"]})
            r = onboard.enable_connectors(self.b, {"connectors": ["slack"]})
            allow = self.b.inst.cfg["runner"]["allow"]
            self.assertFalse([x for x in allow if "Gmail" in x])
            self.assertTrue([x for x in allow if "Slack" in x])
        self.assertEqual(r["removed"], ["gmail-hoje"])
        self.assertNotIn("gmail-hoje", {s["key"] for s in watch.list_sources(self.b.inst)})

    def test_returning_user_is_not_trapped_in_onboarding(self):
        onboard.save_about(self.b, {"name": "Marina Demo"})
        (self.tmp / "vault/PROFILE/profile.md").write_text("# PROFILE\n\n## Papel\n\nPadeira.\n", encoding="utf-8")
        onboard._progress_file(self.b.inst).unlink()
        onboard.run_action(self.b, "routine", {"timezone": "UTC", "start": "09:00", "end": "18:00", "lunch": ""})
        self.assertFalse(onboard.progress(self.b.inst)["started_unconfigured"])
        self.assertFalse(onboard.needed(self.b))                  # reabriu, salvou um passo, saiu: não volta preso

    def test_new_user_who_stops_midway_resumes(self):
        onboard.run_action(self.b, "about", {"name": "Marina Demo"})
        (self.tmp / "vault/PROFILE/profile.md").write_text("# PROFILE\n\n## Papel\n\nPadeira.\n", encoding="utf-8")
        self.assertTrue(onboard.progress(self.b.inst)["started_unconfigured"])
        self.assertTrue(onboard.needed(self.b))

    def test_planning_apply_is_idempotent_and_logs_deliverables(self):
        onboard.save_about(self.b, {"name": "Marina Demo"})
        proposal = {"goals": [{"title": "Abrir a 2ª loja", "projects": [
            {"title": "Ponto", "deliverables": [{"title": "Escolher"}, {"title": "Assinar"}]}]}]}
        onboard.apply_planning(self.b, {"proposal": proposal, "approved": True})
        proposal["goals"][0]["projects"][0]["deliverables"].append({"title": "Reformar"})
        r = onboard.apply_planning(self.b, {"proposal": proposal, "approved": True})   # repetir não duplica
        self.assertEqual(r["created"], ["PROJ-1.3"])
        self.assertEqual(len(self.b.plan.goals), 1)
        log = (self.tmp / "vault/PLANNING/log.md").read_text(encoding="utf-8")
        self.assertIn("PROJ-1.3 entregável criado sob PROJ-1: Reformar", log)

    def test_memory_full_goes_through_the_wizard_gate_with_the_key(self):
        from unittest import mock
        from brainlib import memory, setup
        calls = {}
        with mock.patch.object(setup, "docker_available", return_value=True), \
                mock.patch.object(setup, "hindsight_health", return_value={"status": "ok"}), \
                mock.patch.object(setup, "compose_up", return_value=True), \
                mock.patch.object(setup, "wait_hindsight", return_value=True), \
                mock.patch.object(setup, "lmstudio_up", return_value=True), \
                mock.patch.object(memory, "setup", side_effect=lambda b: calls.setdefault("setup", True) and ["brain"]):
            r = onboard.apply_memory(self.b, {"mode": "full", "provider": "anthropic", "key": "sk-ant-FAKE",
                                              "emb_key": "fw-FAKE", "consent": True})
            for _ in range(200):
                j = onboard.job(r["job"])
                if j["status"] != "running":
                    break
                import time
                time.sleep(0.05)
        self.assertEqual(j["status"], "done", j["log"])
        self.assertEqual(j["result"], {"mode": "full"})
        self.assertTrue(calls.get("setup"))
        env = config.load_env(config.reload(self.b.inst))
        self.assertEqual(env.get("HINDSIGHT_API_LLM_API_KEY"), "sk-ant-FAKE")
        self.assertEqual(env.get("HINDSIGHT_API_EMBEDDINGS_OPENAI_API_KEY"), "fw-FAKE")   # fireworks, chave própria
        self.assertNotIn("sk-ant-FAKE", json.dumps(j))
        self.assertNotIn("fw-FAKE", json.dumps(j))

    def test_memory_payload_leva_lmstudio_state(self):
        from unittest import mock
        from brainlib import setup
        onboard._PREREQ.update(at=0.0, value=None)      # cache de 60 s vazaria o estado REAL da máquina
        with mock.patch.object(setup, "docker_available", return_value=False), \
                mock.patch.object(setup, "docker_state", return_value="installed"), \
                mock.patch.object(setup, "lmstudio_up", return_value=False), \
                mock.patch.object(setup, "lmstudio_state", return_value="installed"):
            st = onboard.state(self.b)
        self.assertEqual(st["memory"]["docker_state"], "installed")
        self.assertFalse(st["memory"]["docker"])
        self.assertEqual(st["memory"]["lmstudio_state"], "installed")
        self.assertFalse(st["memory"]["lmstudio"])     # booleanos seguem (compat), o estado diz o resto


@contextlib.contextmanager
def _live_bridge(token: str = "x"):
    """Ponte viva de mentira: só `/api/ping` com o token responde — o único sinal que `live_panel_url` aceita (#112)."""
    import http.server

    class _H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            ok = self.path == "/api/ping" and self.headers.get("X-Brain-Token") == token
            body = json.dumps({"ok": ok}).encode("utf-8")
            self.send_response(200 if ok else 401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield httpd, httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()


class OpenTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.b = Brain(_inst(Path(self._td.name)))

    def tearDown(self):
        self._td.cleanup()

    def _open(self, setup=False):
        import argparse
        from brainlib import cli
        cli.cmd_open(argparse.Namespace(panel="execucao", setup=setup), self.b)

    def test_needed_opens_the_onboarding_url_with_the_token(self):
        from unittest import mock
        from brainlib import render
        opened = []
        with mock.patch.object(render, "ensure_bridge", return_value="http://127.0.0.1:8787/#t=abc"), \
                mock.patch.object(util, "open_url", side_effect=opened.append), \
                contextlib.redirect_stdout(io.StringIO()):
            self._open()
        self.assertEqual(len(opened), 1)
        self.assertIn("#onboarding", opened[0])
        self.assertNotIn("t=", opened[0])          # o token longo não vai na URL que o navegador recebe
        self.assertNotIn("abc", opened[0])

    def test_configured_instance_opens_the_panel(self):
        from unittest import mock
        from brainlib import render
        onboard._save_progress(self.b.inst, finished="2026-01-01")
        with mock.patch.object(render, "render_all", return_value={}) as ra, \
                mock.patch.object(render, "summary", return_value="ok"), \
                mock.patch.object(render, "open_dashboard") as od, \
                contextlib.redirect_stdout(io.StringIO()):
            self._open()
        ra.assert_called_once()
        od.assert_called_once_with(self.b, "execucao")

    def test_no_bridge_fails_visibly_instead_of_opening_the_panel(self):
        from unittest import mock
        from brainlib import render
        with mock.patch.object(render, "ensure_bridge", return_value=None), \
                mock.patch.object(render, "open_dashboard") as od, \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(util.BrainError):
                self._open()
        od.assert_not_called()

    def test_same_version_bridge_is_not_stopped(self):
        f = serve.live_url_file(self.b.inst)
        f.parent.mkdir(parents=True, exist_ok=True)
        from brainlib import __version__
        f.write_text(json.dumps({"url": "http://127.0.0.1:1/#t=x", "port": 1, "pid": 999999,
                                 "version": __version__}), encoding="utf-8")
        self.assertFalse(serve.stop_stale(self.b.inst))
        f.write_text(json.dumps({"url": "http://127.0.0.1:1/#t=x", "port": 1, "pid": 999999}), encoding="utf-8")
        self.assertFalse(serve.stop_stale(self.b.inst))           # versão antiga, mas morta: nada a encerrar

    def test_second_bridge_never_orphans_the_first(self):
        """Uma segunda ponte (outra porta, teste) não sobrescreve nem apaga o registro da que está no ar —
        senão a principal fica viva ocupando a porta, invisível para o app, e o app cai no retrato."""
        f = serve.live_url_file(self.b.inst)
        f.parent.mkdir(parents=True, exist_ok=True)
        with _live_bridge() as (_httpd, port):
            # pid vivo e ≠ deste processo: é o que faz o register() enxergar "outra ponte" (veja serve.register)
            first = {"url": f"http://127.0.0.1:{port}/#t=x", "port": port, "pid": os.getppid()}
            f.write_text(json.dumps(first), encoding="utf-8")
            self.assertFalse(serve.register(self.b.inst, "http://127.0.0.1:2/#t=y", 2))
            serve.unregister(self.b.inst)                              # a segunda encerra: o registro da primeira fica
            self.assertEqual(json.loads(f.read_text(encoding="utf-8")), first)
        self.assertTrue(serve.register(self.b.inst, "http://127.0.0.1:2/#t=y", 2))   # a primeira morreu: a próxima ponte assume
        self.assertEqual(f.stat().st_mode & 0o777, 0o600)
        serve.unregister(self.b.inst)                                  # o registro é dela: sai com ela
        self.assertFalse(f.exists())

    def test_live_panel_url_ignores_proxy_environment(self):
        """Loopback não passa por proxy: com `http_proxy` no ar, o token da ponte não pode ir parar no proxy."""
        f = serve.live_url_file(self.b.inst)
        f.parent.mkdir(parents=True, exist_ok=True)
        with _live_bridge() as (_httpd, port):
            f.write_text(json.dumps({"url": f"http://127.0.0.1:{port}/#t=x", "port": port, "pid": os.getppid()}),
                         encoding="utf-8")
            proxies = {"http_proxy": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9", "no_proxy": "", "NO_PROXY": ""}
            with mock.patch.dict(os.environ, proxies):
                url = serve.live_panel_url(self.b.inst)
        self.assertEqual(url, f"http://127.0.0.1:{port}/#t=x")
        self.assertTrue(f.exists(), "ponte viva: o registro fica")
        f.unlink(missing_ok=True)

    def test_pid_alive_probe_never_signals_on_windows(self):
        """`util.pid_alive` não usa os.kill no Windows (lá `os.kill(pid, 0)` encerra o processo)."""
        import sys
        from unittest import mock
        with mock.patch.object(sys, "platform", "win32"), mock.patch("os.kill") as kill:
            self.assertTrue(util.pid_alive(os.getppid()))
        kill.assert_not_called()
        self.assertTrue(util.pid_alive(os.getppid()))        # POSIX de verdade: o processo pai existe
        self.assertFalse(util.pid_alive(999_999_999))         # fora do range de pid do sistema

class BridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory()
        cls.inst = _inst(Path(cls.td.name))
        cls.token = "tok-onboard"
        serve._Handler.state = serve._State(cls.inst, cls.token)
        from http.server import ThreadingHTTPServer
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve._Handler)
        cls.httpd.daemon_threads = True
        cls.port = cls.httpd.server_address[1]
        serve._Handler.state.port = cls.port
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.td.cleanup()

    def _req(self, path, body=None, token=True, raw=None, headers=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data,
                                   method="POST" if data is not None else "GET")
        if token:
            r.add_header("X-Brain-Token", self.token)
        for k, v in (headers or {}).items():
            r.add_header(k, v)
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8")

    def test_page_boots_without_token_but_api_requires_it(self):
        code, html = self._req("/onboarding", token=False)      # F8: 302 → o painel em modo wizard
        self.assertEqual(code, 200)                             # urllib segue o redirect: cai na shell do painel
        self.assertIn("enterOnboarding", html)                  # o wizard é um MODO do painel (hash `onboarding`)
        for icon in ("/brain.svg", "/brain-mark.svg", "/brain-hero.svg"):    # ícone do app, marca ≤32 px, arte detalhada (rota mantida)
            self.assertEqual(self._req(icon, token=False)[0], 200)
        self.assertEqual(self._req("/api/onboard/state", token=False)[0], 401)
        self.assertEqual(self._req("/api/onboard/about", {"name": "X"}, token=False)[0], 401)

    def test_state_and_about_through_the_bridge(self):
        code, body = self._req("/api/onboard/state")
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)["state"]["needed"])
        code, body = self._req("/api/onboard/acao-que-nao-existe", {})
        self.assertEqual(code, 400)

    def test_secret_never_reaches_the_log(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code, body = self._req("/api/onboard/keys", {"GITHUB_TOKEN": "github_pat_NAOVAZA"})
        self.assertEqual(code, 200)
        self.assertNotIn("NAOVAZA", buf.getvalue())
        self.assertNotIn("NAOVAZA", body)

    def test_upload_route(self):
        code, body = self._req("/api/onboard/upload", raw=b"# metas\n", headers={"X-File-Name": "metas%202027.md"})
        self.assertEqual(code, 200, body)
        self.assertEqual(json.loads(body)["name"], "metas-2027.md")
        code, _ = self._req("/api/onboard/upload", raw=b"MZ", headers={"X-File-Name": "x.exe"})
        self.assertEqual(code, 400)


class RegistryTests(unittest.TestCase):
    """Registro único de passos (plano onboarding-unification F2)."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.b = Brain(_inst(self.tmp))

    def tearDown(self):
        self._td.cleanup()

    def test_web_steps_is_the_single_source(self):
        from brainlib import setup as _s
        self.assertEqual(onboard.STEPS, tuple(s[0] for s in _s.WEB_STEPS))
        self.assertIn("maquina", onboard.STEPS)
        self.assertIn("agente", onboard.STEPS)
        self.assertNotIn("permissoes", onboard.STEPS)
        self.assertTrue(all(g for _, _, g in _s.WEB_STEPS))          # grupos preenchidos

    def test_old_progress_marks_are_harmless(self):
        pg = onboard._save_progress(self.b.inst, done=["voce", "rotina", "permissoes"])
        self.assertIn("rotina", pg["done"])
        self.assertTrue(onboard.needed(self.b))


def _wait_job(job_id: str, timeout: float = 15.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        j = onboard.job(job_id)
        if j and j["status"] != "running":
            return j
        time.sleep(0.05)
    raise AssertionError("job não terminou")


class MaquinaTests(unittest.TestCase):
    """Passo "A máquina": noturno · comando · TUI · foco ics · framework — dirigido por job."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        (self.tmp / "bin").mkdir()
        # HOME e PATH isolados: o symlink `brain` e os detectores de harness nunca tocam a máquina real
        self._env = {"HOME": str(self.tmp), "PATH": str(self.tmp / "bin")}
        self._old = {k: os.environ.get(k) for k in self._env}
        os.environ.update(self._env)
        self.b = Brain(_inst(self.tmp))

    def tearDown(self):
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._td.cleanup()

    def test_maquina_marks_the_step_and_leaves_focus_alone(self):
        r = onboard.apply_maquina(self.b, {"comando": False, "tui": False, "framework": False,
                                           "noturno": "", "foco": "google", "icon": False})   # icon: nunca mexe no Dock da máquina real
        j = _wait_job(r["job"])
        self.assertEqual(j["status"], "done", j["log"])
        cfg = config.load(self.b.inst.root).cfg
        self.assertEqual(cfg["focus"]["mode"], "ics")                  # default intacto: quem muda é a conexão Google
        self.assertIn("maquina", onboard.progress(self.b.inst).get("done", []))

    def test_maquina_installs_the_command_under_isolated_home(self):
        r = onboard.apply_maquina(self.b, {"comando": True, "tui": False, "framework": False,
                                           "noturno": "", "foco": "ics", "icon": False})   # icon: nunca mexe no Dock da máquina real
        j = _wait_job(r["job"])
        self.assertEqual(j["status"], "done", j["log"])
        self.assertIn("comando", j["result"]["done"])
        link = self.tmp / "bin" / "brain"
        self.assertTrue(link.is_symlink(), j["log"])

    def test_maquina_icon_branch_is_mocked_and_reports(self):
        from unittest import mock
        from brainlib import launcher
        with mock.patch.object(launcher, "pin_shortcut", return_value="✓ Brain pregado no Dock") as pin:
            r = onboard.apply_maquina(self.b, {"comando": False, "tui": False, "framework": False,
                                               "noturno": "", "icon": True})
            j = _wait_job(r["job"])
        pin.assert_called_once()
        self.assertEqual(j["status"], "done", j["log"])
        self.assertIn("icon", j["result"]["done"])
        self.assertTrue(any("pregado no Dock" in ln for ln in j["log"]))

    def test_maquina_icon_failure_never_kills_the_job(self):
        from unittest import mock
        from brainlib import launcher
        with mock.patch.object(launcher, "pin_shortcut", side_effect=OSError("desktop read-only")):
            r = onboard.apply_maquina(self.b, {"comando": False, "tui": False, "framework": False,
                                               "noturno": "", "icon": True})
            j = _wait_job(r["job"])
        self.assertEqual(j["status"], "done", j["log"])             # cosmético: o job segue
        self.assertTrue(any("ícone" in ln for ln in j["log"]))

    def test_maquina_validates_before_starting_anything(self):
        before = set(onboard._JOBS)
        with self.assertRaises(util.BrainError):
            onboard.apply_maquina(self.b, {"noturno": "25:99"})
        self.assertEqual(set(onboard._JOBS), before)                # nada rodou (foco nem é campo daqui)


class AgentStepTests(unittest.TestCase):
    """Passo "Seu agente" (plano F3): detecta, conecta runner+MCP+permissões, depois vira TASK."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        (self.tmp / "bin").mkdir()
        self._env = {"HOME": str(self.tmp), "PATH": str(self.tmp / "bin")}
        self._old = {k: os.environ.get(k) for k in self._env}
        os.environ.update(self._env)
        self.b = Brain(_inst(self.tmp))

    def tearDown(self):
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._td.cleanup()

    def test_agents_state_detects_home_dirs(self):
        (self.tmp / ".cursor").mkdir()
        for a in onboard.agents_state(self.b):
            if a["key"] == "cursor-cli":
                self.assertTrue(a["detected"])
                self.assertFalse(a["mcp"])
                self.assertEqual(a["runner"], "cursor")
                self.assertEqual(a["label"], "Cursor CLI")
            if a["key"] == "codex":
                self.assertFalse(a["detected"])

    def test_agent_connect_cursor_writes_mcp_json_and_runner(self):
        (self.tmp / ".cursor").mkdir()
        r = onboard.connect_agent(self.b, {"agent": "cursor-cli"})
        j = _wait_job(r["job"])
        self.assertEqual(j["status"], "done", j["log"])
        self.assertTrue(j["result"]["mcp"], j["log"])
        cfg = tomllib.loads((self.tmp / "config" / "brain.toml").read_text(encoding="utf-8"))
        self.assertEqual(cfg["runner"]["agent"], "cursor")
        mcp = json.loads((self.tmp / ".cursor" / "mcp.json").read_text(encoding="utf-8"))
        self.assertIn("brain", mcp["mcpServers"])
        self.assertIn("agente", onboard.progress(self.b.inst).get("done", []))

    def test_agent_connect_claude_without_cli_returns_manual_hint(self):
        (self.tmp / ".claude").mkdir()                       # detectado pelo diretório, sem binário
        r = onboard.connect_agent(self.b, {"agent": "claude-code"})
        j = _wait_job(r["job"])
        self.assertEqual(j["status"], "done", j["log"])
        self.assertFalse(j["result"]["mcp"])
        self.assertTrue(any("MCP não registrado" in ln for ln in j["log"]), j["log"])

    def test_agent_connect_validates(self):
        with self.assertRaises(util.BrainError):
            onboard.connect_agent(self.b, {"agent": "gemini"})
        r = onboard.connect_agent(self.b, {"agent": "codex"})          # não detectado não bloqueia mais
        j = _wait_job(r["job"])
        self.assertEqual(j["status"], "done", j["log"])
        self.assertIn("how", j["result"])
        self.assertIn("hint", j["result"])
        self.assertTrue(j["result"]["mcp"], j["log"])

    def test_agent_later_creates_a_real_task(self):
        onboard.save_about(self.b, {"name": "Marina Demo"})          # passo Você: dono registrado
        r = onboard.agent_later(self.b, {"agent": "hermes"})
        self.assertTrue(r["id"].startswith("TASK-"))
        a = self.b.state.actions[r["id"]]
        self.assertTrue(a.open)
        self.assertIn("Hermes", a.title)
        self.assertIn("agente", onboard.progress(self.b.inst).get("done", []))

    def test_agent_later_without_choice_is_generic_never_detected(self):
        onboard.save_about(self.b, {"name": "Marina Demo"})
        r = onboard.agent_later(self.b, {})                         # ninguém clicou em card
        a = self.b.state.actions[r["id"]]
        self.assertEqual(a.title, "Conectar o seu agente de IA ao Brain (MCP somente-leitura + permissões)")
        self.assertNotIn("Hermes", a.title)                         # detecção no PATH não decide

    def test_agent_later_without_registered_owner_refuses(self):
        with self.assertRaises(util.BrainError):
            onboard.agent_later(self.b, {"agent": "hermes"})


class SourcesEditorTests(unittest.TestCase):
    """Editor de fontes (plano F4): o watch.toml na tela, com validação na hora."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.b = Brain(_inst(self.tmp))

    def tearDown(self):
        self._td.cleanup()

    def test_source_add_and_remove_roundtrip(self):
        r = onboard.source_add(self.b, {"key": "slack-design", "kind": "slack", "channel": "#design", "window": "1d"})
        self.assertEqual(r["source"]["key"], "slack-design")
        from brainlib import watch
        self.assertIn("slack-design", {s["key"] for s in watch.list_sources(self.b.inst)})
        r2 = onboard.source_remove(self.b, {"key": "slack-design"})
        self.assertEqual(r2, {"removed": "slack-design"})
        self.assertNotIn("slack-design", {s["key"] for s in watch.list_sources(self.b.inst)})

    def test_source_add_validates(self):
        with self.assertRaises(util.BrainError):
            onboard.source_add(self.b, {"key": "x", "kind": "twitter"})          # tipo fora do registro
        with self.assertRaises(util.BrainError):
            onboard.source_add(self.b, {"kind": "slack"})                        # sem key
        onboard.source_add(self.b, {"key": "dup", "kind": "slack"})
        with self.assertRaises(util.BrainError):                                  # key duplicada
            onboard.source_add(self.b, {"key": "dup", "kind": "slack"})
        with self.assertRaises(util.BrainError):                                  # janela inválida (watch._clean)
            onboard.source_add(self.b, {"key": "w", "kind": "slack", "window": "ontem"})

    def test_source_remove_missing_key_refuses(self):
        with self.assertRaises(util.BrainError):
            onboard.source_remove(self.b, {"key": "nao-existe"})

    def test_state_carries_sources_and_kinds(self):
        onboard.source_add(self.b, {"key": "gmail-hoje", "kind": "gmail", "window": "1d"})
        st = onboard.state(self.b)
        self.assertIn("gmail-hoje", {s["key"] for s in st["sources"]})
        self.assertTrue(all(len(k) == 2 for k in st["watch_kinds"]))
        self.assertIn("gmail", {k[0] for k in st["watch_kinds"]})


class MemoryProvidersStateTests(unittest.TestCase):
    """Payload do registro completo de provedores de memória no state() (plano F5)."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.b = Brain(_inst(self.tmp))

    def tearDown(self):
        self._td.cleanup()

    def test_state_exposes_full_provider_registry_and_stack(self):
        st = onboard.state(self.b)
        mem = st["memory"]
        llm_by_key = {p["key"]: p for p in mem["providers"]["llm"]}
        self.assertIn("anthropic", llm_by_key)
        self.assertTrue(llm_by_key["anthropic"]["recommended"])
        self.assertTrue(llm_by_key["anthropic"]["cloud"])
        self.assertIn("zai", llm_by_key)
        rer_by_key = {p["key"]: p for p in mem["providers"]["reranker"]}
        self.assertIn("off", rer_by_key)
        self.assertFalse(rer_by_key["off"]["cloud"])
        dec_by_key = {p["key"]: p for p in mem["providers"]["decision"]}
        # painel: desligado, local e os três de nuvem do servidor pinado (decisão do dono de 2026-11-27)
        self.assertEqual(set(dec_by_key), {"off", "local", "hindsight", "openai", "typesafe"})
        self.assertTrue(all(dec_by_key[k]["recall"] for k in ("hindsight", "openai", "typesafe")))
        self.assertFalse(dec_by_key["local"]["recall"])
        self.assertTrue(dec_by_key["off"]["recommended"])
        self.assertFalse(dec_by_key["off"]["cloud"])
        self.assertIsInstance(mem["stack"], dict)
        self.assertEqual(set(mem["stack"].keys()), {"llm", "embeddings", "reranker", "decision"})
        self.assertEqual(mem["dec_provider"], "off")


class FinishAskTests(unittest.TestCase):
    """Fechamento do onboarding (F6/F7): evento no ledger + ASK da entrevista — o /init retoma por ela."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.b = Brain(_inst(self.tmp))

    def tearDown(self):
        self._td.cleanup()

    def test_finish_records_event_and_leaves_the_interview_ask(self):
        r = onboard.finish(self.b)
        self.assertTrue(r["ok"])
        self.assertTrue(r["ask"].startswith("ASK-"))
        kinds = [e["type"] for e in self.b.read_events()]
        self.assertIn("onboarding.finished", kinds)
        q = self.b.state.questions[r["ask"]]
        self.assertEqual(q.status, "aberta")
        self.assertEqual(q.source, "onboarding")
        self.assertIn("pessoas recorrentes", q.text)
        self.assertFalse(onboard.needed(self.b))                       # progresso finished gravado

    def test_finish_twice_does_not_duplicate_the_ask(self):
        onboard.finish(self.b)
        r = onboard.finish(self.b)
        ids2 = [q for q in self.b.state.questions.values()
                if q.source == "onboarding" and q.status == "aberta"]
        self.assertEqual(len(ids2), 1)
        self.assertEqual(r["ask"], ids2[0].id)

    def test_finish_never_runs_in_the_nightly(self):
        old = os.environ.get("BRAIN_NIGHTLY")
        os.environ["BRAIN_NIGHTLY"] = "1"
        try:
            with self.assertRaises(util.BrainError):
                onboard.finish(self.b)
            self.assertEqual([e for e in self.b.read_events() if e["type"] == "onboarding.finished"], [])
        finally:
            if old is None:
                os.environ.pop("BRAIN_NIGHTLY", None)
            else:
                os.environ["BRAIN_NIGHTLY"] = old


    def test_connectors_hint_follows_the_chosen_agent(self):
        """A dica sem Claude nomeia o agente ESCOLHIDO no passo anterior, não o primeiro binário do PATH."""
        from unittest import mock
        (self.tmp / ".hermes").mkdir()                      # hermes detectado pelo diretório (HOME isolado)
        with mock.patch("shutil.which", return_value=None), \
                mock.patch.dict(os.environ, {"HOME": str(self.tmp)}):
            st = onboard.state(self.b)
            self.assertIn("Hermes", st["connectors_hint"])   # sem seleção: primeiro detectado
            config.set_keys(self.b.inst, "runner", {"agent": "claude"})
            self.b.inst = config.reload(self.b.inst)
            st = onboard.state(self.b)
            # claude selecionado mas SEM binário: sem scan, e a dica segue a ESCOLHA (label do passo anterior)
            self.assertIn("Claude Code", st["connectors_hint"])
            self.assertNotIn("Hermes", st["connectors_hint"])


class FocoGoogleTests(unittest.TestCase):
    """Conectar Google AGORA (ruling do dono): OAuth de escopo mínimo como job visível."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.b = Brain(_inst(self.tmp))

    def tearDown(self):
        self._td.cleanup()

    def test_foco_google_runs_the_oauth_flow_and_sets_the_mode(self):
        from unittest import mock
        with mock.patch.object(onboard.setup, "google_refresh_token", return_value="rt-1") as grt:
            r = onboard.apply_foco_google(self.b, {"client_id": "cid.apps.googleusercontent.com",
                                                   "client_secret": "GOCSPX-1"})
            j = _wait_job(r["job"])
        self.assertEqual(j["status"], "done", j["log"])
        grt.assert_called_once()
        env = config.load_env(self.b.inst)
        self.assertEqual(env.get("GOOGLE_REFRESH_TOKEN"), "rt-1")
        self.assertEqual(env.get("GOOGLE_CLIENT_ID"), "cid.apps.googleusercontent.com")
        cfg = tomllib.loads((self.tmp / "config/brain.toml").read_text(encoding="utf-8"))
        self.assertEqual(cfg["focus"]["mode"], "google")
        self.assertIn("chaves", onboard.progress(self.b.inst).get("done", []))

    def test_foco_google_requires_credentials(self):
        with self.assertRaises(util.BrainError):
            onboard.apply_foco_google(self.b, {})

    def test_keys_state_carries_the_google_names(self):
        st = onboard.state(self.b)["keys"]
        for name in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN"):
            self.assertIn(name, st)
            self.assertIs(st[name]["set"], False)


class EntrevistaTests(unittest.TestCase):
    """A conversa acontece no wizard (ruling): responder aplica; pular vira TASK no TODO."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.b = Brain(_inst(self.tmp))

    def tearDown(self):
        self._td.cleanup()

    def _finish(self):
        return onboard.finish(self.b)

    def test_people_answer_becomes_records_and_closes_the_ask(self):
        onboard.apply_entrevista(self.b, {"people": "Marina-demo — Mari-demo, marina@exemplo.com\nHeitor-demo"})
        r = self._finish()
        self.assertEqual(r["people_added"], ["marina-demo", "heitor-demo"])
        self.assertIn("marina-demo", self.b.state.people)
        p = self.b.state.people["marina-demo"]
        self.assertEqual(p.email, "marina@exemplo.com")
        self.assertIn("Mari-demo", p.aliases)
        q = self.b.state.questions[r["ask"]]
        self.assertEqual(q.status, "aplicada")

    def test_sources_answer_goes_to_the_ask_reserve_queue(self):
        onboard.apply_entrevista(self.b, {"sources": "#time-dados, pasta do Drive"})
        r = self._finish()
        self.assertEqual(r["people_added"], [])
        q = self.b.state.questions[r["ask"]]
        self.assertEqual(q.status, "respondida")
        self.assertIn("#time-dados", q.answer)

    def test_skip_creates_a_task_and_keeps_the_ask_open(self):
        self.b.record_one({"type": "person.added", "id": self.b.owner, "by": "owner", "prov": "declarado",
                           "source": "onboarding", "data": {"name": "Você (teste)", "aliases": [],
                                                            "email": "", "relation": "dono do cérebro"}})
        onboard.apply_entrevista(self.b, {"people": "", "sources": ""})
        r = self._finish()
        q = self.b.state.questions[r["ask"]]
        self.assertEqual(q.status, "aberta")
        tasks = [a for a in self.b.state.actions.values()
                 if a.status == "aberta" and "entrevista" in a.title.lower()]
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0].list, "mine")

    def test_existing_person_is_not_duplicated(self):
        onboard.apply_entrevista(self.b, {"people": "Marina-demo"})
        onboard.finish(self.b)
        self.b.reload()
        onboard._apply_people(self.b, "Marina-demo — Mari")
        ids = [p for p in self.b.state.people]
        self.assertEqual(ids.count("marina-demo"), 1)

    def test_nightly_refuses(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"BRAIN_NIGHTLY": "1"}):
            with self.assertRaises(util.BrainError):
                onboard.apply_entrevista(self.b, {"people": "x"})


if __name__ == "__main__":
    unittest.main()
