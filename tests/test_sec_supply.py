"""Regressões das issues #229, #230, #233, #235, #236 e #242. Sem PoC de exploração.

Dados fictícios da padaria (`marina-demo`, `contato@example.com`). Nada sai da máquina.
"""
from __future__ import annotations

import contextlib
import io
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainlib import backup, config, decider, feedback, publicguard, review, upstream, util
from brainlib.core import Brain

PY = sys.executable


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)


def _brain(tmp: Path) -> Brain:
    (tmp / "config").mkdir(parents=True, exist_ok=True)
    for sub in ("PLANNING", "RAW/inbox", "PROCESSED", "FRESH", "PROFILE"):
        (tmp / "vault" / sub).mkdir(parents=True, exist_ok=True)
    (tmp / "config" / "brain.toml").write_text('[owner]\nid = "eu"\nname = "Dona"\n', encoding="utf-8")
    (tmp / "vault" / "PLANNING" / "goals.md").write_text("# PLANNING\n", encoding="utf-8")
    b = Brain(config.load(tmp))
    b.record_one({"type": "person.added", "id": "eu", "by": "owner", "data": {"name": "Dona", "relation": "dono"}})
    return b


class LeakNormalizeTests(unittest.TestCase):
    def test_nome_real_com_sufixo_demo_e_achado_e_marina_demo_passa(self):
        nome = upstream._term_regex("Maria Souza", "pessoa")
        self.assertTrue(upstream._scan_line("contato: Maria Souza-demo", [("pessoa", nome)], ""))
        marina = upstream._term_regex("marina", "pessoa")
        self.assertFalse(upstream._scan_line("falei com a Marina-demo ontem, id marina-demo", [("pessoa", marina)], ""))
        heitor = upstream._term_regex("heitor", "pessoa")
        self.assertFalse(upstream._scan_line("heitor-demo", [("pessoa", heitor)], ""))
        mail = upstream._term_regex("maria@empresa.com.br", "e-mail")
        self.assertTrue(upstream._scan_line("maria@empresa.com.br-demo", [("e-mail", mail)], ""))

    def test_zero_width_hifen_suave_e_largura_cheia_ainda_casam(self):
        nome = upstream._term_regex("Maria Souza", "pessoa")
        for texto in ("Mar\u200bia Souza", "Maria\u00adSouza", "\uff2daria Souza", "\u041caria Souza"):
            with self.subTest(texto=texto):
                self.assertTrue(upstream._scan_line(texto, [("pessoa", nome)], ""))

    def test_caminho_so_isenta_identidade_declarada(self):
        limpo = upstream._scan_line("python3 /Users/marina-demo/Apps/brain", [], "")
        self.assertFalse(any(k == "caminho da máquina" for k, _ in limpo))
        who = "maria" + ".souza-demo"
        sujo = upstream._scan_line("python3 " + "/Users/" + who + "/Apps/brain", [], "")
        self.assertTrue(any(k == "caminho da máquina" for k, _ in sujo))


    def test_parte_de_nome_ja_listada_casa_com_piso_3(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        inst_root = Path(td.name) / "inst"
        (inst_root / "config").mkdir(parents=True)
        for sub in ("PLANNING", "RAW/inbox", "PROCESSED", "FRESH"):
            (inst_root / "vault" / sub).mkdir(parents=True)
        (inst_root / "config" / "brain.toml").write_text('[owner]\nid = "eu"\nname = "Dona"\n', encoding="utf-8")
        (inst_root / "vault" / "PLANNING" / "goals.md").write_text("# PLANNING\n", encoding="utf-8")
        from brainlib.core import Brain
        b = Brain(config.load(inst_root))
        b.record_one({"type": "person.added", "id": "eu", "by": "owner", "data": {"name": "Dona", "relation": "dono"}})
        b.record_one({"type": "person.added", "id": "ana-costa", "by": "owner",
                      "data": {"name": "Ana Costa", "relation": "colega"}})
        terms = dict(upstream._leak_terms(b.inst))
        self.assertEqual(terms.get("ana"), "pessoa")
        self.assertEqual(terms.get("costa"), "pessoa")
        self.assertNotIn("demo", terms)
        rx = upstream._term_regex("Ana", "pessoa")
        self.assertTrue(upstream._scan_line("a Ana pediu farinha", [("pessoa", rx)], ""))


class HookFailClosedTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name) / "repo"
        self.root.mkdir()
        _git(self.root, "init", "-q", "-b", "main")
        (self.root / "config").mkdir()
        (self.root / "config" / "brain.toml").write_text('[owner]\nid = "eu"\nname = "Dona"\n', encoding="utf-8")
        (self.root / "vault" / "PLANNING").mkdir(parents=True)
        (self.root / "vault" / "PLANNING" / "goals.md").write_text("# PLANNING\n", encoding="utf-8")
        self.inst = config.load(self.root)
        self.assertEqual(upstream.hook(self.inst, "install"), "instalado")
        self.hook = self.root / ".git" / "hooks" / "pre-push"
        self.assertEqual(self.hook.read_text(encoding="utf-8"), upstream.hook_body())
        self.assertIn("BRAIN_PRE_PUSH", self.hook.read_text(encoding="utf-8"))

    def _run(self, env_path: str | None = None) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env["PATH"] = env_path or "/usr/bin:/bin"
        env.pop("BRAIN_PRE_PUSH", None)
        return subprocess.run(["sh", str(self.hook), "origin"], cwd=self.root, capture_output=True, text=True, env=env)

    def test_sem_brain_avisa_e_libera(self):
        brain = self.root / "brain"
        if brain.exists():
            brain.unlink()
        r = self._run()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ausente", r.stderr)
        self.assertIn("aviso", r.stderr)

    def test_brain_nao_executavel_bloqueia(self):
        brain = self.root / "brain"
        brain.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        brain.chmod(0o644)
        r = self._run()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("não é executável", r.stderr)
        self.assertNotIn("push liberado", r.stderr)

    def test_interpretador_gravado_ausente_bloqueia(self):
        brain = self.root / "brain"
        brain.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        brain.chmod(0o755)
        body = upstream.hook_body(python="/no/such/brain-python")
        self.hook.write_text(body, encoding="utf-8")
        r = self._run("/usr/bin:/bin")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("interpretador", r.stderr)
        self.assertNotIn("push liberado", r.stderr)

    def test_path_sem_python3_usa_o_interpretador_gravado(self):
        marker = self.root / "usou-py"
        py = self.root / "py-gravado"
        py.write_text(f"#!/bin/sh\ntouch {marker}\nexit 3\n", encoding="utf-8")
        py.chmod(0o755)
        brain = self.root / "brain"
        brain.write_text("#!/usr/bin/env python3\nimport sys\nsys.exit(0)\n", encoding="utf-8")
        brain.chmod(0o755)
        self.hook.write_text(upstream.hook_body(python=str(py)), encoding="utf-8")
        r = self._run("/usr/bin:/bin")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertTrue(marker.exists(), "o interpretador gravado não rodou")
        self.assertIn("código 3", r.stderr)
        self.assertNotIn("push liberado", r.stderr)


class BackupLocalGateTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.root = Path(self.td.name)
        self.b = _brain(self.root / "inst")

    def test_agente_nao_cria_backup_local(self):
        dest = self.root / "fora" / "zips"
        for env in ({"BRAIN_AGENT": "1"}, {"BRAIN_NIGHTLY": "1"}):
            with self.subTest(env=env), mock.patch.dict(os.environ, env, clear=False):
                with self.assertRaises(util.BrainError) as cm:
                    backup.run(self.b, str(dest))
                self.assertEqual(cm.exception.code, 4)
                self.assertFalse(dest.exists())
                self.assertFalse(dest.parent.exists())

    def test_cli_agente_sai_4_e_nao_cria_pasta(self):
        dest = self.root / "cli-fora"
        env = {**os.environ, "BRAIN_AGENT": "1", "BRAIN_HOME": str(self.b.inst.root)}
        r = subprocess.run([PY, str(ROOT / "brain"), "backup", "--local", str(dest)],
                           cwd=self.b.inst.root, capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertFalse(dest.exists())

    def test_local_dir_restringe_e_sem_chave_o_dono_escolhe(self):
        livre = self.root / "qualquer"
        msg = backup.run(self.b, str(livre))
        self.assertTrue(any(livre.glob("brain-backup-*.zip")))
        self.assertIn("brain-backup", msg)
        permitido = self.root / "permitido"
        permitido.mkdir()
        self.b.inst.cfg["backup"]["local_dir"] = str(permitido)
        fora = self.root / "outro"
        with self.assertRaises(util.BrainError):
            backup.run(self.b, str(fora))
        self.assertFalse(fora.exists())
        dentro = backup.run(self.b, str(permitido))
        self.assertIn("brain-backup", dentro)


class FrameworkProposalBindTests(unittest.TestCase):
    TITLE = "Checagem em lote das fontes"
    BODY = ("### Resumo\nChecar docs.\n\n### Contexto\nA Padaria Pão Quente.\n\n"
            "### Proposta\nUm comando lista.\n\n### Critérios de aceite\n- só o alterado")

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.b = _brain(Path(self.td.name))
        self.pushed = []
        self._orig = feedback.push
        feedback.push = lambda *a, **k: self.pushed.append(1) or {"id": "x"}
        self.addCleanup(lambda: setattr(feedback, "push", self._orig))

    def _open(self) -> str:
        return self.b.record_one({"type": "proposal.opened", "by": "agent", "prov": "observado", "source": "chat",
                                  "data": {"kind": "framework", "summary": "resumo interno",
                                           "issue_title": self.TITLE, "issue_body": self.BODY}})["id"]

    def test_fila_marca_porta_e_mostra_o_corpo(self):
        pid = self._open()
        review.clear_cache()
        q = review.queue(self.b)
        item = next(it for it in q["items"] if it["id"] == pid)
        self.assertFalse(item["batch_acceptable"])
        self.assertTrue(item["is_port"])
        self.assertIn(self.BODY, item["diff"])
        self.assertEqual(item["text_sha"], feedback.proposal_text_sha(self.TITLE, self.BODY))
        self.assertEqual(q["batch_acceptable"], 0)
        self.assertEqual(q["ports"], 1)

    def test_lote_recusa_porta_e_nao_publica(self):
        pid = self._open()
        res = review.accept_batch(self.b, [pid], quote="ok")
        self.assertEqual(res["failed"][0]["status"], "rejected_port")
        self.assertEqual(self.pushed, [])
        self.assertEqual(self.b.state.proposals[pid].status, "aberta")
        self.assertEqual(self.b.state.feedbacks, {})

    def test_hash_ausente_ou_velho_nao_publica_e_o_certo_segue(self):
        pid = self._open()
        self.b.record_one({"type": "proposal.accepted", "id": pid, "by": "owner", "data": {"quote": "ok"}})
        fid, warn = feedback.from_proposal(self.b, pid, text_sha="")
        self.assertIsNone(fid)
        self.assertIn("hash", warn)
        self.assertEqual(self.pushed, [])
        fid, warn = feedback.from_proposal(self.b, pid, text_sha="0" * 16)
        self.assertIsNone(fid)
        self.assertEqual(self.pushed, [])
        feedback.push = self._orig
        (self.b.inst.config_dir / ".env").write_text("GITHUB_TOKEN=fake-token-teste\n", encoding="utf-8")
        calls = []
        orig = feedback.create_issue
        feedback.create_issue = lambda *a, **k: calls.append(1) or {"number": 3, "url": "https://github.com/BVLCQ/second-brain-framework/issues/3"}
        try:
            sha = feedback.proposal_text_sha(self.TITLE, self.BODY)
            fid, warn = feedback.from_proposal(self.b, pid, text_sha=sha)
        finally:
            feedback.create_issue = orig
        self.assertEqual((fid, warn, calls), ("FB-0001", "", [1]))
        self.assertEqual(self.b.state.feedbacks["FB-0001"].status, "criado")

    def test_modelo_traz_titulo_e_corpo(self):
        from brainlib import model
        self._open()
        vm = model.build(self.b)
        row = vm["proposals"][0]
        self.assertEqual(row["issue_title"], self.TITLE)
        self.assertEqual(row["issue_body"], self.BODY)
        self.assertEqual(row["text_sha"], feedback.proposal_text_sha(self.TITLE, self.BODY))


class DeciderPinTests(unittest.TestCase):
    def test_hf_download_tem_revisao_e_nenhum_url_solto(self):
        self.assertRegex(decider.HF_REVISION, r"^[0-9a-f]{40}$")
        for kind in ("mlx", "vllm"):
            cmds = decider.install_commands(Path("/tmp/decider-pin"), kind, "python3")
            hf = [c for c in cmds if "download" in c]
            self.assertEqual(len(hf), 1, cmds)
            cmd = hf[0]
            self.assertIn("--revision", cmd)
            rev = cmd[cmd.index("--revision") + 1]
            self.assertEqual(rev, decider.HF_REVISION)
            for arg in cmd:
                self.assertFalse(str(arg).startswith(("http://", "https://", "git+")), arg)
            for other in cmds:
                for arg in other:
                    self.assertFalse(str(arg).startswith(("http://", "https://", "git+")), arg)


def _repo_pair(tmp: Path):
    remote, a, b = tmp / "remote.git", tmp / "a", tmp / "b"
    _git(tmp, "init", "-q", "--bare", "-b", "main", str(remote))
    _git(tmp, "clone", "-q", str(remote), str(a))
    (a / "brainlib").mkdir()
    (a / "brainlib" / "__init__.py").write_text('__version__ = "1.0.0"\n', encoding="utf-8")
    (a / "brain").write_text("print('doctor ok')\n", encoding="utf-8")
    (a / ".gitignore").write_text("/vault/\nconfig/\n", encoding="utf-8")
    _git(a, "add", "-A")
    _git(a, "commit", "-q", "-m", "base")
    _git(a, "push", "-q", "origin", "HEAD:main")
    _git(tmp, "clone", "-q", str(remote), str(b))
    (b / "config").mkdir()
    (b / "config" / "brain.toml").write_text('[owner]\nid = "dona"\nname = "Fulana Quiteria"\n', encoding="utf-8")
    (b / "vault" / "PROFILE").mkdir(parents=True)
    return a, b


class UpdateSignatureTests(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
                                           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org",
                                           "BRAIN_NIGHTLY": "", "BRAIN_AGENT": ""})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("BRAIN_NIGHTLY", None)
        os.environ.pop("BRAIN_AGENT", None)
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.a, self.b = _repo_pair(Path(self.td.name))
        self.inst = config.load(self.b)

    def _release(self, msg: str = "assinatura ausente") -> None:
        (self.a / "brainlib" / "__init__.py").write_text('__version__ = "1.1.0"\n', encoding="utf-8")
        _git(self.a, "add", "-A")
        _git(self.a, "commit", "-q", "-m", msg)
        _git(self.a, "push", "-q", "origin", "HEAD:main")

    def test_assinatura_obrigatoria_recusa_e_nao_roda_doctor(self):
        self._release()
        head = _git(self.b, "rev-parse", "HEAD").stdout.strip()
        self.inst.cfg["update"]["require_signature"] = True
        calls: list[list[str]] = []

        def fake_run(argv, **_kw):
            calls.append(list(argv))
            return subprocess.CompletedProcess(argv, 0, "ok\n", "")

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(util.BrainError) as cm:
                upstream.update(self.inst, run=fake_run)
        self.assertEqual(cm.exception.code, 4)
        self.assertIn("assinatura", str(cm.exception).lower())
        self.assertEqual(_git(self.b, "rev-parse", "HEAD").stdout.strip(), head)
        self.assertEqual(calls, [])
        self.assertIn("assinatura ausente", buf.getvalue())

    def test_update_troca_o_hook_antigo_pelo_corpo_novo(self):
        self._release("hook novo")
        hook = self.b / ".git" / "hooks" / "pre-push"
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text("# brain-upstream-scan\nif [ \"$rc\" -eq 126 ]; then\n  exit 0\nfi\n", encoding="utf-8")

        def fake_run(argv, **_kw):
            return subprocess.CompletedProcess(argv, 0, "ok\n", "")

        with contextlib.redirect_stdout(io.StringIO()):
            res = upstream.update(self.inst, run=fake_run)
        self.assertTrue(res["updated"])
        body = hook.read_text(encoding="utf-8")
        self.assertEqual(body, upstream.hook_body())
        self.assertNotIn("eq 126", body)
        self.assertIn("BRAIN_PRE_PUSH", body)

    def test_update_instala_o_hook_da_arvore_nova_sem_reescrever(self):
        self._release("arvore nova")
        script = (
            "import pathlib, sys\n"
            "if 'hook' in sys.argv:\n"
            "    p = pathlib.Path('.git/hooks/pre-push')\n"
            "    p.parent.mkdir(parents=True, exist_ok=True)\n"
            "    p.write_text('HOOK-NOVO-ARVORE\\n')\n"
            "    print('✓ hook pre-push instalado')\n"
            "else:\n"
            "    print('doctor ok')\n"
        )
        (self.b / "brain").write_text(script, encoding="utf-8")
        (self.b / "brain").chmod(0o755)
        hook = self.b / ".git" / "hooks" / "pre-push"
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text("# brain-upstream-scan\nvelho\n", encoding="utf-8")

        def old_hook(*_a, **_k):
            hook.write_text("CORPO-VELHO\n", encoding="utf-8")
            return "instalado"

        with mock.patch.object(upstream, "hook", old_hook), contextlib.redirect_stdout(io.StringIO()):
            upstream.update(self.inst)
        self.assertEqual(hook.read_text(encoding="utf-8"), "HOOK-NOVO-ARVORE\n")


class TokenGuidanceTests(unittest.TestCase):
    """#225: o texto do token não recomenda validade infinita nem esconde o alcance de public_repo."""

    PHRASES = ("só abre e lê issues", "o risco é mínimo", "No expiration", "sem validade")
    FILES = (
        "brainlib/assets/src/extra.js",
        "brainlib/assets/onboarding.html",
        "brainlib/assets/dashboard.html",
        "brainlib/assets/portfolio.html",
        "guides/user-guide.md",
    )

    def test_o_wizard_nao_vende_token_classico_sem_prazo(self):
        for rel in self.FILES:
            body = (ROOT / rel).read_text(encoding="utf-8")
            for phrase in self.PHRASES:
                self.assertNotIn(phrase, body, f"{rel} ainda diz {phrase!r}")
            self.assertIn("fine-grained", body, rel)
            self.assertIn("Issues: Read and write", body, rel)
            self.assertIn("90 dias", body, rel)
            self.assertIn("public_repo", body, rel)
            self.assertTrue("escrever código" in body or "escreve código" in body, rel)


if __name__ == "__main__":
    unittest.main()
