"""`brain plan remove` e o filtro por estado de Goals e projetos.

Apagar goal/projeto é mudança estrutural (gate) e só vale sem histórico: o ledger é append-only e `validate`
confere cada evento contra o goals.md. O id apagado fica numa lápide e nunca volta. O painel filtra goals e
projetos por estado (ativo · congelado · depois · finalizado) com cartões como os das Tarefas.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("BRAIN_NOW", "2026-10-09T10:00:00-03:00")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import demo_cache  # noqa: E402
from brainlib import config, forms, planning  # noqa: E402
from brainlib.core import Brain  # noqa: E402

CORE = ROOT / "brainlib" / "assets" / "src" / "core.js"
EXTRA = ROOT / "brainlib" / "assets" / "src" / "extra.js"


class PlanRemoveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "inst"
        demo_cache.build(self.root)
        self.goals = self.root / "vault" / "PLANNING" / "goals.md"

    def run_brain(self, *a, nightly=False):
        env = {**os.environ, "BRAIN_HOME": str(self.root)}
        if nightly:
            env["BRAIN_NIGHTLY"] = "1"
        return subprocess.run([sys.executable, str(ROOT / "brain"), *a], capture_output=True, text=True, env=env)

    def brain(self) -> Brain:
        return Brain(config.load(self.root))

    def scratch_goal(self) -> None:
        """Goal + projeto + entregável sem nenhum evento que os cite (o que dá para apagar)."""
        for a in (("add-goal", "Criado por engano", "--approval", "ok"),
                  ("add-project", "GOAL-4", "Projeto do engano", "--approval", "ok"),
                  ("add-deliverable", "PROJ-5", "Entregável do engano")):
            r = self.run_brain("plan", *a)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_removes_goal_with_its_children_and_keeps_the_ledger_valid(self):
        self.scratch_goal()
        r = self.run_brain("plan", "remove", "GOAL-4", "--approval", "ok", "--reason", "criado por engano")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = self.goals.read_text(encoding="utf-8")
        self.assertNotIn("GOAL-4 —", text)
        self.assertEqual([ln for ln in text.splitlines() if "PROJ-5" in ln and "removidos" not in ln], [])   # só a lápide cita
        plan = planning.parse(text)
        self.assertEqual(plan.retired, {"GOAL-4", "PROJ-5", "PROJ-5.1"})
        self.assertEqual(self.brain().validate_all(), [])
        log = (self.root / "vault" / "PLANNING" / "log.md").read_text(encoding="utf-8")
        self.assertIn("GOAL-4 goal removido", log)
        diffs = [e["data"]["diff"] for e in self.brain().read_events() if e["type"] == "plan.changed"]
        self.assertTrue(any("GOAL-4 goal removido" in d for d in diffs))

    def test_removed_ids_are_never_reused(self):
        self.scratch_goal()
        self.assertEqual(self.run_brain("plan", "remove", "GOAL-4", "--approval", "ok").returncode, 0)
        r = self.run_brain("plan", "add-goal", "Outro", "--approval", "ok")
        self.assertIn("GOAL-5", r.stdout)
        r = self.run_brain("plan", "add-project", "GOAL-5", "Outro proj", "--approval", "ok")
        self.assertIn("PROJ-6", r.stdout)             # PROJ-5 foi apagado junto
        self.assertEqual(self.brain().validate_all(), [])

    def test_tombstone_survives_a_second_removal(self):
        self.scratch_goal()
        self.assertEqual(self.run_brain("plan", "add-goal", "Segundo", "--approval", "ok").returncode, 0)   # GOAL-5
        self.assertEqual(self.run_brain("plan", "remove", "GOAL-5", "--approval", "ok").returncode, 0)
        self.assertEqual(self.run_brain("plan", "remove", "GOAL-4", "--approval", "ok").returncode, 0)
        text = self.goals.read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"removidos", text)), 1)
        self.assertEqual(planning.parse(text).retired, {"GOAL-4", "GOAL-5", "PROJ-5", "PROJ-5.1"})

    def test_removes_a_single_project_and_leaves_siblings(self):
        self.scratch_goal()
        self.assertEqual(self.run_brain("plan", "add-project", "GOAL-4", "Irmão", "--approval", "ok").returncode, 0)
        self.assertEqual(self.run_brain("plan", "remove", "PROJ-5", "--approval", "ok").returncode, 0)
        plan = planning.load(self.goals)
        self.assertEqual(list(plan.projects).count("PROJ-6"), 1)
        self.assertNotIn("PROJ-5", plan.projects)
        self.assertEqual(plan.goals["GOAL-4"].projects[0].id, "PROJ-6")

    def test_gate_needs_approval_and_leaves_the_file_alone(self):
        self.scratch_goal()
        before = self.goals.read_text(encoding="utf-8")
        r = self.run_brain("plan", "remove", "GOAL-4")
        self.assertEqual(r.returncode, 4)
        self.assertIn("apagaria GOAL-4", r.stderr)
        self.assertEqual(self.goals.read_text(encoding="utf-8"), before)

    def test_history_in_the_ledger_refuses(self):
        before = self.goals.read_text(encoding="utf-8")
        r = self.run_brain("plan", "remove", "GOAL-1", "--approval", "ok")
        self.assertEqual(r.returncode, 4)
        self.assertIn("histórico", r.stderr)
        self.assertIn("--status finalizado", r.stderr)
        self.assertEqual(self.goals.read_text(encoding="utf-8"), before)
        self.assertEqual(self.brain().validate_all(), [])

    def test_deliverable_and_unknown_node_are_refused(self):
        self.assertEqual(self.run_brain("plan", "remove", "PROJ-1.3", "--approval", "ok").returncode, 3)
        self.assertEqual(self.run_brain("plan", "remove", "GOAL-99", "--approval", "ok").returncode, 3)

    def test_nightly_refuses(self):
        self.scratch_goal()
        r = self.run_brain("plan", "remove", "GOAL-4", "--approval", "ok", nightly=True)
        self.assertEqual(r.returncode, 4)
        self.assertIn("GOAL-4 —", self.goals.read_text(encoding="utf-8"))

    def test_removal_keeps_everything_else_byte_for_byte(self):
        text = self.goals.read_text(encoding="utf-8")
        new, gone, titles = planning.remove_preview(text, "GOAL-3")
        self.assertEqual(gone[0], "GOAL-3")
        self.assertEqual(titles[0], "Parceria com produtores locais")
        kept = [ln for ln in new.splitlines() if "removidos" not in ln and ln.strip()]
        want = [ln for ln in text.splitlines() if ln.strip()]
        i = next(n for n, ln in enumerate(want) if ln.startswith("## GOAL-3"))
        self.assertEqual(kept, want[:i])               # GOAL-3 é o último: tudo antes dele continua igual

    def test_form_and_catalog_are_wired(self):
        fm = forms.FORMS["plan.remove"]
        self.assertTrue(fm.gate)
        self.assertEqual(forms.build("plan.remove", {"quote": "ok", "reason": ""}, {"id": "GOAL-4"}, {})[0][:3],
                         ["plan", "remove", "GOAL-4"])
        self.assertIn("--approval", forms.build("plan.remove", {"quote": "ok", "reason": ""}, {"id": "GOAL-4"}, {})[0])


class ColsStatusFilterTests(unittest.TestCase):
    """O filtro por estado de Goals e projetos: cartões como a visão geral das Tarefas, seleção múltipla."""

    def _run(self, selected: list[str], goals: dict, projs: dict, p: dict, c: int):
        node = shutil.which("node")
        if not node:
            self.skipTest("node ausente")
        src = CORE.read_text(encoding="utf-8")
        def grab(pattern: str, flags: int = 0) -> str:
            m = re.search(pattern, src, flags)
            assert m, pattern
            return m.group(0)
        parts = [grab(r"const COLS_STAT = .*?;\n", re.S), grab(r"const colsStatOf = .*?;\n"),
                 grab(r"function colsStatSel\(\)\{.*?\n\}\n", re.S), grab(r"function colsVis\(c, p\)\{.*?\n\}\n", re.S)]
        script = ("const COLS_STAT_KEY = 'k';\nconst localStorage = {getItem: () => JSON.stringify(" + json.dumps(selected) + ")};\n"
                  "const G = " + json.dumps(goals) + ", P = " + json.dumps(projs) + ";\n"
                  "const M = {goals: Object.values(G)};\n" + "".join(parts) +
                  "process.stdout.write(JSON.stringify(colsVis(" + str(c) + ", " + json.dumps(p) + ")));")
        res = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True)
        return json.loads(res.stdout)

    GOALS = {"GOAL-1": {"id": "GOAL-1", "status": "ativo", "projects": ["PROJ-1", "PROJ-2", "PROJ-3"]},
             "GOAL-2": {"id": "GOAL-2", "status": "congelado", "projects": []},
             "GOAL-3": {"id": "GOAL-3", "status": "finalizado", "projects": []},
             "GOAL-4": {"id": "GOAL-4", "status": "depois", "projects": []},
             "GOAL-5": {"id": "GOAL-5", "status": "fechado", "projects": []}}      # valor desconhecido conta como finalizado
    PROJS = {"PROJ-1": {"status": "ativo"}, "PROJ-2": {"status": "congelado"}, "PROJ-3": {"status": "finalizado"}}

    def test_no_selection_shows_everything(self):
        self.assertEqual(self._run([], self.GOALS, self.PROJS, {"gid": "GOAL-1", "pid": ""}, 0), list(self.GOALS))

    def test_selection_is_a_union_and_a_project_in_the_state_keeps_its_goal_as_context(self):
        got = self._run(["congelado", "finalizado"], self.GOALS, self.PROJS, {"gid": "", "pid": ""}, 0)
        self.assertEqual(got, ["GOAL-1", "GOAL-2", "GOAL-3", "GOAL-5"])        # GOAL-1 entra pelos projetos PROJ-2 e PROJ-3
        self.assertEqual(self._run(["depois"], self.GOALS, self.PROJS, {"gid": "", "pid": ""}, 0), ["GOAL-4"])

    def test_goal_in_the_state_opens_with_every_project_else_only_the_matching_ones(self):
        self.assertEqual(self._run(["ativo"], self.GOALS, self.PROJS, {"gid": "GOAL-1", "pid": ""}, 1), ["PROJ-1", "PROJ-2", "PROJ-3"])
        self.assertEqual(self._run(["congelado"], self.GOALS, self.PROJS, {"gid": "GOAL-1", "pid": ""}, 1), ["PROJ-2"])

    def test_the_open_item_never_disappears_from_its_column(self):
        got = self._run(["depois"], self.GOALS, self.PROJS, {"gid": "GOAL-2", "pid": ""}, 0)
        self.assertEqual(got, ["GOAL-2", "GOAL-4"])
        got = self._run(["finalizado"], self.GOALS, self.PROJS, {"gid": "GOAL-1", "pid": "PROJ-1"}, 1)
        self.assertEqual(got, ["PROJ-1", "PROJ-3"])

    def test_source_wires_cards_clear_and_apagar(self):
        core, extra = CORE.read_text(encoding="utf-8"), EXTRA.read_text(encoding="utf-8")
        for needle in ('data-cstat="', 'aria-pressed', 'id="cstatclear"', "setTimeout(colsStatWire)", "colsOverview() +"):
            self.assertIn(needle, core)
        self.assertGreaterEqual(core.count('colsBtn("d", "apagar", id, {gate: true})'), 2)      # goal e projeto
        self.assertIn('openForm("plan.remove"', extra)
        self.assertIn("colsApi().vis(0, p)", extra)                                              # as setas respeitam o filtro
        self.assertIn("plan_retired", core)                                                      # normalizeBrain


if __name__ == "__main__":
    unittest.main()
