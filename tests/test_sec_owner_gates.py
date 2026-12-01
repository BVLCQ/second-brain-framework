"""Gates do dono presente: flag fechada, allowlist, watch, ledger e retomada (#232 #214 #227 #221 #224 #247 #226 #237)."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from brainlib import ask, config, gates, perms, util, watch  # noqa: E402
from brainlib.core import Brain  # noqa: E402
from brainlib.tui.ask_keys import denial_prompt, resume_confirm_body, resume_extra_rules, rule_for, safe_rule  # noqa: E402
from test_brain import _brain  # noqa: E402


def _run(root: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    e = {**os.environ, "BRAIN_HOME": str(root)}
    e.pop("BRAIN_AGENT", None)
    e.pop("BRAIN_NIGHTLY", None)
    if env:
        e.update(env)
    return subprocess.run([sys.executable, str(ROOT / "brain"), *args], capture_output=True, text=True, env=e)


class _Env(unittest.TestCase):
    def setUp(self):
        self._saved = {k: os.environ.get(k) for k in ("BRAIN_AGENT", "BRAIN_NIGHTLY")}
        os.environ.pop("BRAIN_AGENT", None)
        os.environ.pop("BRAIN_NIGHTLY", None)

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class FlagFailClosedTest(_Env):
    def test_unrecognised_values_make_owner_gate_raise(self):
        for name, value in (("BRAIN_AGENT", "y"), ("BRAIN_AGENT", "enabled"), ("BRAIN_NIGHTLY", "2"),
                            ("BRAIN_AGENT", "sim"), ("BRAIN_NIGHTLY", "ligado")):
            with self.subTest(name=name, value=value):
                os.environ.pop("BRAIN_AGENT", None)
                os.environ.pop("BRAIN_NIGHTLY", None)
                os.environ[name] = value
                with self.assertRaises(util.BrainError) as cm:
                    gates.require_owner_present("teste")
                self.assertEqual(cm.exception.code, 4)

    def test_explicit_falsy_keeps_the_owner_path(self):
        for value in (None, "", "0", "false", "no", "off"):
            with self.subTest(value=value):
                os.environ.pop("BRAIN_AGENT", None)
                if value is None:
                    os.environ.pop("BRAIN_AGENT", None)
                else:
                    os.environ["BRAIN_AGENT"] = value
                gates.require_owner_present("teste")
                self.assertFalse(util.is_agent())


class AllowRuleTest(_Env):
    def test_launchers_and_bare_write_tools_are_refused(self):
        for bad in ("Bash(bash:*)", "Bash(sh -c:*)", "Bash(python3:*)", "Bash(/usr/bin/env:*)",
                    "WebFetch", "Write", "Edit", "NotebookEdit", "WebSearch", "Task"):
            with self.subTest(bad=bad), self.assertRaises(util.BrainError) as cm:
                config.check_allow_rule(bad)
            self.assertEqual(cm.exception.code, 4)
        self.assertEqual(config.check_allow_rule("Bash(./brain note:*)"), "Bash(./brain note:*)")
        self.assertEqual(config.check_allow_rule("mcp__x__read_doc"), "mcp__x__read_doc")
        self.assertEqual(safe_rule("Bash(bash:*)"), "")
        self.assertEqual(safe_rule("Bash(python3:*)"), "")
        self.assertEqual(safe_rule("Bash(/usr/bin/env:*)"), "")
        self.assertEqual(safe_rule("Bash(./brain note:*)"), "Bash(./brain note:*)")

    def test_rule_for_keeps_the_exact_command(self):
        denied = rule_for({"tool_name": "Bash", "tool_input": {"command": "python3 -c 'x'"}})
        self.assertNotIn("*", denied)
        self.assertEqual(denied, "Bash(python3 -c 'x')")
        self.assertEqual(
            rule_for({"tool_name": "Bash", "tool_input": {"command": './brain note add --text "linha 1\nlinha 2"'}}),
            "Bash(./brain note:*)")
        text, _, _ = denial_prompt({"tool_name": "Bash", "tool_input": {"command": "python3 -c 'x'"}})
        self.assertIn("Bash(python3 -c 'x')", text)

    def test_agent_allow_does_not_touch_brain_toml(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "config").mkdir()
            (root / "vault").mkdir()
            path = root / "config" / "brain.toml"
            path.write_text('[owner]\nid = "eu"\nname = "Dona"\n', encoding="utf-8")
            before = path.read_bytes()
            r = _run(root, "agent", "allow", "Bash(bash:*)", env={"BRAIN_AGENT": "1"})
            self.assertEqual(r.returncode, 4, r.stderr)
            self.assertEqual(path.read_bytes(), before)
            narrow = _run(root, "agent", "allow", "Bash(./brain note:*)", env={"BRAIN_AGENT": "1"})
            self.assertEqual(narrow.returncode, 4, narrow.stderr)
            self.assertEqual(path.read_bytes(), before)
            ok = _run(root, "agent", "allow", "Bash(./brain note:*)")
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertIn("Bash(./brain note:*)", path.read_text(encoding="utf-8"))


class ResumeAllowTest(_Env):
    def test_outro_liberar_sempre_adds_no_rule_and_confirm_lists_real_ones(self):
        outro = SimpleNamespace(id="ASK-0007", kind="outro", source="chat", answer="liberar sempre",
                                options=["liberar sempre"], context=["allow:Bash(python3:*)"])
        self.assertEqual(resume_extra_rules([outro]), [])
        self.assertNotIn("python3", resume_confirm_body([outro]))
        a = SimpleNamespace(id="ASK-0001", kind="permissao", source="logs/agent-runs.jsonl#run-9",
                            answer="liberar sempre", context=["allow:Bash(./brain note:*)"])
        b = SimpleNamespace(id="ASK-0002", kind="permissao", source="logs/agent-runs.jsonl#run-9",
                            answer="liberar sempre", context=["allow:mcp__x__read_doc"])
        rules = resume_extra_rules([outro, a, b])
        self.assertEqual(rules, ["Bash(./brain note:*)", "mcp__x__read_doc"])
        body = resume_confirm_body([outro, a, b])
        self.assertIn("regra extra: Bash(./brain note:*)", body)
        self.assertIn("regra extra: mcp__x__read_doc", body)

    def test_agent_ask_add_neutralises_allow_context(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            os.environ["BRAIN_AGENT"] = "1"
            try:
                ev, qid, created = ask.add(
                    b, "Posso continuar a análise da marina-demo?",
                    ["liberar sempre", "parar"], ["allow:Bash(python3:*)"], "outro", "run-1")
            finally:
                os.environ.pop("BRAIN_AGENT", None)
            self.assertTrue(created)
            q = b.state.questions[qid]
            self.assertFalse(any(str(c).startswith("allow:") for c in q.context))
            self.assertNotIn("liberar sempre", q.options)
            self.assertIsNotNone(ev)


class OwnerActTest(_Env):
    def test_agent_cannot_reject_or_drop_or_declare_progress(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            b = _brain(root)
            b.record_one({"type": "proposal.opened", "by": "agent", "prov": "observado", "source": "chat",
                          "data": {"kind": "outro", "summary": "nota da marina-demo"}})
            b.record_one({"type": "question.asked", "by": "agent", "prov": "observado", "source": "chat",
                          "data": {"text": "Segue?", "options": ["sim"]}})
            ledger = b.ledger_path.read_bytes()
            env = {"BRAIN_AGENT": "1"}
            rej = _run(root, "proposal", "reject", "PROP-0001", "--quote", "x", env=env)
            self.assertEqual(rej.returncode, 4, rej.stderr)
            drop = _run(root, "ask", "drop", "ASK-0001", "--reason", "não", env=env)
            self.assertEqual(drop.returncode, 4, drop.stderr)
            prog = _run(root, "progress", "GOAL-1", "40", env=env)
            self.assertEqual(prog.returncode, 4, prog.stderr)
            self.assertEqual(b.ledger_path.read_bytes(), ledger)

    def test_record_refuses_owner_attribution_from_an_agent(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            os.environ["BRAIN_AGENT"] = "1"
            try:
                with self.assertRaises(util.BrainError) as cm:
                    b.record_one({"type": "person.added", "id": "marina-demo-2", "by": "owner",
                                  "data": {"name": "Marina-demo"}})
            finally:
                os.environ.pop("BRAIN_AGENT", None)
            self.assertEqual(cm.exception.code, 4)
            self.assertNotIn("marina-demo-2", b.ledger_path.read_text(encoding="utf-8"))

    def test_agent_score_is_recorded_as_agent(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _brain(root)
            area = _run(root, "area", "add", "ops", "--name", "Operacoes")
            self.assertEqual(area.returncode, 0, area.stderr)
            add = _run(root, "opportunity", "add", "Ideia da marina-demo", "--area", "ops",
                       "--by", "agent", "--prov", "observado", "--source", "chat")
            self.assertEqual(add.returncode, 0, add.stderr)
            scored = _run(root, "opportunity", "score", "OPP-0001", "--impact", "5", "--confidence", "5",
                          "--ease", "5", env={"BRAIN_AGENT": "1"})
            self.assertEqual(scored.returncode, 0, scored.stderr)
            b = Brain(config.load(root))
            ev = next(e for e in reversed(b.read_events()) if e["type"] == "opportunity.scored")
            self.assertEqual(ev["by"], "agent")
            self.assertTrue(ev["data"].get("ice_suggested"))


class WatchOwnerAndParserTest(_Env):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.brain = _brain(self.root / "inst")
        self.inst = self.brain.inst
        self.file = watch.path(self.inst)

    def test_agent_cannot_rewrite_watch_toml(self):
        watch.add(self.inst, "slack-dados", {"kind": "slack", "window": "1d", "channel": "#time"})
        self.brain.record_one({"type": "connector.pulled", "id": "slack-dados", "by": "system",
                               "data": {"changed": False}})
        before = self.file.read_bytes()
        os.environ["BRAIN_AGENT"] = "1"
        os.environ.pop("BRAIN_NIGHTLY", None)
        try:
            for call in (
                lambda: watch.add(self.inst, "nova", {"kind": "gmail", "window": "1d"}),
                lambda: watch.edit(self.inst, "slack-dados", {"window": "7d"}),
                lambda: watch.remove(self.inst, "slack-dados"),
                lambda: watch.forget(self.brain, "slack-dados"),
            ):
                with self.assertRaises(util.BrainError) as cm:
                    call()
                self.assertEqual(cm.exception.code, 4)
        finally:
            os.environ.pop("BRAIN_AGENT", None)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertIn("slack-dados", self.brain.state.connectors)
        watch.edit(self.inst, "slack-dados", {"window": "2d"})
        self.assertTrue(watch.forget(self.brain, "slack-dados"))
        gone = next(e for e in reversed(self.brain.read_events()) if e["type"] == "connector.forgotten")
        self.assertEqual(gone["by"], "owner")

    def test_enabled_off_words_disable_the_source(self):
        for word in ("no", "off", "disabled", False):
            self.assertFalse(watch.is_enabled({"enabled": word}))
        self.assertFalse(watch.is_enabled({"enabled": "talvez"}))
        self.file.write_text('[[source]]\nkey = "slack-dados"\nkind = "slack"\nwindow = "1d"\nenabled = "off"\n',
                             encoding="utf-8")
        with self.assertRaises(util.BrainError) as cm:
            watch.since(self.brain, "slack-dados")
        self.assertEqual(cm.exception.code, 3)

    def test_unicode_line_separators_do_not_lock_edits(self):
        note = "antes" + "\u2028" + "depois"
        watch.add(self.inst, "slack-a", {"kind": "slack", "window": "1d", "note": note})
        self.assertEqual(next(s for s in watch.list_sources(self.inst) if s["key"] == "slack-a")["note"], note)
        watch.add(self.inst, "slack-b", {"kind": "slack", "window": "1d"})
        watch.edit(self.inst, "slack-a", {"window": "2d"})
        self.assertEqual(next(s for s in watch.list_sources(self.inst) if s["key"] == "slack-a")["note"], note)
        watch.remove(self.inst, "slack-a")
        self.assertEqual([s["key"] for s in watch.list_sources(self.inst)], ["slack-b"])
        comment = "# nota \u0085 da marina-demo\n[[source]]\nkey = \"slack-b\"\nkind = \"slack\"\nwindow = \"1d\"\n"
        self.file.write_text(comment, encoding="utf-8")
        watch.add(self.inst, "slack-c", {"kind": "slack", "window": "1d"})
        for ch in ("\u0085", "\u2028", "\u2029"):
            quoted = watch._q("a" + ch + "b")
            self.assertEqual(len(quoted.splitlines()), 1, quoted)

    def test_github_path_is_a_checkout_and_not_home(self):
        before = self.file.read_bytes() if self.file.exists() else None
        with self.assertRaises(util.BrainError) as cm:
            watch.add(self.inst, "gh-home", {"kind": "github", "path": "~"})
        self.assertEqual(cm.exception.code, 4)
        self.assertEqual(self.file.read_bytes() if self.file.exists() else None, before)
        plain = self.root / "plain"
        plain.mkdir()
        with self.assertRaises(util.BrainError):
            watch.add(self.inst, "gh-plain", {"kind": "github", "path": str(plain)})
        folder = self.root / "Github"
        (folder / "app" / ".git").mkdir(parents=True)
        watch.add(self.inst, "gh-clones", {"kind": "github", "path": str(folder)})
        allowed = self.root / "permitido"
        work = allowed / "app"
        (work / ".git").mkdir(parents=True)
        outside = self.root / "fora"
        (outside / ".git").mkdir(parents=True)
        config.set_keys(self.inst, "watch", {"github_roots": [str(allowed)]})
        self.inst = config.reload(self.inst)
        parent = self.inst.root.parent
        self.file.write_text(
            "[[source]]\nkey = \"gh-plain\"\nkind = \"github\"\npath = " + watch._q(str(plain)) + "\n\n"
            "[[source]]\nkey = \"gh-home\"\nkind = \"github\"\npath = \"~\"\n\n"
            "[[source]]\nkey = \"gh-work\"\nkind = \"github\"\npath = " + watch._q(str(work)) + "\n\n"
            "[[source]]\nkey = \"gh-parent\"\nkind = \"github\"\npath = " + watch._q(str(parent)) + "\n\n"
            "[[source]]\nkey = \"gh-out\"\nkind = \"github\"\npath = " + watch._q(str(outside)) + "\n\n"
            "[[source]]\nkey = \"gh-clones\"\nkind = \"github\"\npath = " + watch._q(str(folder)) + "\n",
            encoding="utf-8")
        dirs = perms.extra_directories(self.inst)
        self.assertIn(str(work.resolve()), dirs)
        self.assertNotIn(str(plain.resolve()), dirs)
        self.assertNotIn(str(Path.home().resolve()), dirs)
        self.assertNotIn(str(parent.resolve()), dirs)
        self.assertNotIn(str(folder.resolve()), dirs)
        self.assertNotIn(str(outside.resolve()), dirs)



class FeedbackActorTest(_Env):
    def test_agent_cannot_forge_push_retract_or_batch(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            b = _brain(root)
            from brainlib import feedback
            feedback.add(b, "bug", "Falha na marina-demo", "corpo", by="owner")
            b.record_one({"type": "feedback.pushed", "id": "FB-0001", "by": "owner",
                          "data": {"number": 7, "url": "https://github.com/BVLCQ/second-brain-framework/issues/7"}})
            (root / "config" / ".env").write_text("GITHUB_TOKEN=fake-token-teste\n", encoding="utf-8")
            ledger = b.ledger_path.read_bytes()
            env = {"BRAIN_AGENT": "1"}
            pushed = _run(root, "feedback", "pushed", "FB-0001", "--number", "1", "--url", "https://example.com/x", env=env)
            self.assertEqual(pushed.returncode, 4, pushed.stderr)
            batch = root / "lote.json"
            batch.write_text(
                '{"type":"feedback.pushed","id":"FB-0001","by":"owner","data":{"number":1,"url":"https://github.com/BVLCQ/second-brain-framework/issues/1"}}',
                encoding="utf-8")
            added = _run(root, "add", "--file", str(batch), env=env)
            self.assertEqual(added.returncode, 4, added.stderr)
            calls = []

            def boom(*a, **k):
                calls.append(1)
                raise AssertionError("urlopen")

            import urllib.request
            orig = urllib.request.urlopen
            urllib.request.urlopen = boom
            try:
                for by in ("system", "owner"):
                    r = _run(root, "feedback", "retract", "FB-0001", "--withdraw", "--by", by, "--reason", "r", env=env)
                    self.assertEqual(r.returncode, 4, r.stderr)
            finally:
                urllib.request.urlopen = orig
            self.assertEqual(calls, [])
            self.assertEqual(b.ledger_path.read_bytes(), ledger)

    def test_schema_rejects_url_outside_the_issue(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            from brainlib import feedback, schema
            feedback.add(b, "bug", "Falha na marina-demo", "corpo", by="owner")
            with self.assertRaises(util.BrainError) as cm:
                b.record_one({"type": "feedback.pushed", "id": "FB-0001", "by": "owner",
                              "data": {"number": 1, "url": "https://example.com/x"}})
            self.assertEqual(cm.exception.code, 4)
            with self.assertRaises(util.BrainError):
                schema.check_issue_url("https://github.com/evil/other/issues/1", 1, "BVLCQ/second-brain-framework")

    def test_headless_denies_watch_mutations(self):
        from brainlib import runner
        blob = "\n".join(runner.disallowed_tools({"runner": {}, "oppdrive": {}}))
        for needle in ("watch add", "watch edit", "watch remove", "watch.toml"):
            self.assertIn(needle, blob, needle)



if __name__ == "__main__":
    unittest.main()
