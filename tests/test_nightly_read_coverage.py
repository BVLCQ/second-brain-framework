"""O passo `agente` do noturno só diz "ok" quando a rodada registrou a leitura das fontes do watch.

Sair com código 0 não prova leitura: sem conector MCP, ou com a gravação negada, o agente termina num relato e o
passo dizia "claude ok" mesmo assim.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainlib import config, runner, watch  # noqa: E402
from brainlib.core import Brain  # noqa: E402

WATCH = (
    '[[source]]\nkey = "slack-canal-demo"\nkind = "slack"\nchannel = "#canal-demo"\nwindow = "auto"\n\n'
    '[[source]]\nkey = "jira-demo"\nkind = "jira"\njql = "assignee = currentUser()"\n\n'
    '[[source]]\nkey = "repos-demo"\nkind = "github"\npath = "~/repos-demo"\n\n'
    '[[source]]\nkey = "doc-demo"\nkind = "drive-doc"\ndoc = "1abc-demo"\n\n'
    '[[source]]\nkey = "slack-desligada"\nkind = "slack"\nchannel = "#off-demo"\nenabled = false\n'
)


def _brain(tmp: Path, watch: str | None = WATCH) -> Brain:
    (tmp / "config").mkdir(parents=True)
    for d in ("PLANNING", "PROFILE", "RAW/inbox", "PROCESSED", "FRESH", "reports"):
        (tmp / "vault" / d).mkdir(parents=True)
    (tmp / "config" / "brain.toml").write_text(
        '[owner]\nid = "eu"\nname = "Marina-demo"\n\n[runner]\nagent = "claude"\n', encoding="utf-8")
    if watch is not None:
        (tmp / "config" / "watch.toml").write_text(watch, encoding="utf-8")
    (tmp / "vault" / "PLANNING" / "goals.md").write_text(
        "# PLANNING\n\n## GOAL-1 — Meta\n- status: ativo\n- horizonte: 2026-12-31\n- por quê: teste\n", encoding="utf-8")
    b = Brain(config.load(tmp))
    b.record_one({"type": "person.added", "id": "eu", "by": "owner",
                  "data": {"name": "Marina-demo", "aliases": ["Eu"], "relation": "dono"}})
    return b


def _pull(b: Brain, key: str, failed: bool = False) -> None:
    if failed:
        b.record_one({"type": "connector.failed", "id": key, "by": "system", "data": {"error": "MCP vazio"}})
    else:
        b.record_one({"type": "connector.pulled", "id": key, "by": "system", "data": {"changed": False, "empty": True}})


def _agent(b: Brain, *pulls: tuple[str, bool]):
    """Um claude falso que sai com código 0 depois de gravar só os pulls dados."""
    def fake_run(cmd, **kw):
        for key, failed in pulls:
            _pull(b, key, failed)
        return subprocess.CompletedProcess(cmd, 0)
    return fake_run


class ReadCoverageTest(unittest.TestCase):
    def _run_agent(self, b: Brain, *pulls: tuple[str, bool]) -> str:
        with mock.patch.object(runner.shutil, "which", side_effect={"claude": "/bin/claude"}.get):
            return runner.run_agent(b, run=_agent(b, *pulls))

    def test_no_read_recorded_fails_the_step(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            _pull(b, "slack-canal-demo")          # leitura de antes da rodada não conta
            with self.assertRaises(RuntimeError) as cm:
                self._run_agent(b)
            msg = str(cm.exception)
            self.assertIn("claude terminou sem registrar a leitura de nenhuma das 2 fontes do watch", msg)
            self.assertIn("vault/logs/nightly-agent.log", msg)

    def test_repos_pull_alone_does_not_prove_the_connectors_worked(self):
        # o CLI lê os repositórios sem MCP: com só eles registrados, nenhuma fonte de conector foi lida
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            with self.assertRaises(RuntimeError):
                self._run_agent(b, ("repos-demo", False), ("doc-demo", False))

    def test_partial_reads_stay_ok_and_name_what_is_missing(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            out = self._run_agent(b, ("slack-canal-demo", False))
            self.assertEqual(out, "claude ok — 1 de 2 fontes sem leitura registrada (jira-demo)")

    def test_a_recorded_failure_counts_as_a_read(self):
        # `--fail` é o agente dizendo que tentou: o doctor cuida de falha repetida, não este passo
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            self.assertEqual(self._run_agent(b, ("slack-canal-demo", True), ("jira-demo", False)), "claude ok")

    def test_long_missing_list_is_cut_after_three(self):
        watch = "".join(f'[[source]]\nkey = "slack-demo-{i}"\nkind = "slack"\nchannel = "#c{i}"\n\n' for i in range(5))
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td), watch)
            out = self._run_agent(b, ("slack-demo-0", False))
            self.assertEqual(out, "claude ok — 4 de 5 fontes sem leitura registrada "
                                  "(slack-demo-1, slack-demo-2, slack-demo-3, …)")

    def test_without_sources_to_read_the_step_is_plain_ok(self):
        for watch in (None, '[[source]]\nkey = "repos-demo"\nkind = "github"\npath = "~/repos-demo"\n'):
            with self.subTest(watch=watch), tempfile.TemporaryDirectory() as td:
                b = _brain(Path(td), watch)
                self.assertEqual(self._run_agent(b), "claude ok")

    def test_quiet_drive_folder_and_granola_stay_out_of_the_count(self):
        # pasta sem item novo e janela sem reunião nova são silêncio por protocolo: `--check` inalterado não grava
        quiet = ('[[source]]\nkey = "pasta-demo"\nkind = "drive"\nfolder = "1pasta-demo"\n\n'
                 '[[source]]\nkey = "granola-demo"\nkind = "granola"\n\n')
        slack = '[[source]]\nkey = "slack-canal-demo"\nkind = "slack"\nchannel = "#canal-demo"\n\n'
        for toml, expected, pulls in ((quiet, [], ()),
                                      (slack + quiet, ["slack-canal-demo"], (("slack-canal-demo", False),))):
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as td:
                b = _brain(Path(td), toml)
                self.assertEqual(len(watch.list_sources(b.inst)), toml.count("[[source]]"))   # o toml é válido
                self.assertEqual(runner._expected_reads(b), expected)
                self.assertEqual(self._run_agent(b, *pulls), "claude ok")

    def test_a_line_separator_inside_an_event_does_not_hide_the_read(self):
        # o JSON grava U+2028 cru: `splitlines` partiria a linha do evento e a leitura sumiria da conta
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td), '[[source]]\nkey = "slack-canal-demo"\nkind = "slack"\nchannel = "#canal-demo"\n')

            def fake_run(cmd, **kw):
                b.record_one({"type": "connector.failed", "id": "slack-canal-demo", "by": "system",
                              "data": {"error": "MCP devolveu erro:\u2028403"}})
                return subprocess.CompletedProcess(cmd, 0)
            with mock.patch.object(runner.shutil, "which", side_effect={"claude": "/bin/claude"}.get):
                out = runner.run_agent(b, run=fake_run)
            self.assertIn("\u2028", b.ledger_path.read_text(encoding="utf-8"))      # o separador está mesmo no ledger
            self.assertEqual(out, "claude ok")

    def test_a_key_repeated_in_the_watch_counts_once(self):
        toml = ('[[source]]\nkey = "slack-a-demo"\nkind = "slack"\nchannel = "#a-demo"\n\n' * 2
                + '[[source]]\nkey = "jira-b-demo"\nkind = "jira"\njql = "project = DEMO"\n')
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td), toml)
            self.assertEqual(self._run_agent(b, ("slack-a-demo", False)),
                             "claude ok — 1 de 2 fontes sem leitura registrada (jira-b-demo)")

    def test_health_screen_explains_it_and_points_to_update(self):
        from brainlib import doctor
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            with mock.patch.object(runner.shutil, "which", side_effect={"claude": "/bin/claude"}.get):
                runner.nightly(b, run=_agent(b))
            row = next(c for c in doctor.checks(b) if c["title"] == "noturno")
            self.assertEqual(row["level"], "warn")
            cause = doctor.plain_cause(row)
            self.assertIn("não trouxe nada das fontes", cause)
            for jargon in ("brain ", "--", "docker ", "mcp", "watch"):
                self.assertNotIn(jargon, cause.lower())
            # `doctor --online` só sonda o agente, que responde mesmo sem conector: a saída é atualizar agora
            self.assertEqual(doctor._suggestion_command(row), "/update")

    def test_nightly_marks_the_run_as_failed(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            with mock.patch.object(runner.shutil, "which", side_effect={"claude": "/bin/claude"}.get):
                res = runner.nightly(b, run=_agent(b))
            self.assertFalse(res["ok"])
            self.assertTrue(res["steps"]["agente"].startswith("falhou: claude terminou sem registrar"))


if __name__ == "__main__":
    unittest.main()
