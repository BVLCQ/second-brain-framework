"""O agente headless (ações ⚡ e noturno) tem tudo o que o pipeline precisa: escreve em todo o vault/ (menos o
livro-razão) e lê em shell o que o Read não alcança. Sem isso o /dump e o /update rodavam, não gravavam nada e
terminavam com uma pergunta ("a ferramenta Write está desativada")."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainlib import config, perms, runner  # noqa: E402
from brainlib.core import Brain  # noqa: E402
from brainlib.tui import bridge  # noqa: E402


def _cfg(**r_over) -> dict:
    return {**config.DEFAULTS, "runner": {**config.DEFAULTS["runner"], "agent": "claude", **r_over},
            "tui": {**config.DEFAULTS["tui"]}}


def _split(argv: list[str]) -> tuple[list[str], list[str]]:
    dis = argv[argv.index("--disallowedTools") + 1:argv.index("--allowedTools")]
    return dis, argv[argv.index("--allowedTools") + 1:]


def _inst(td: Path) -> config.Instance:
    for d in ("config", "vault/PLANNING", "vault/PROFILE", "vault/RAW/inbox", "vault/PROCESSED", "vault/FRESH"):
        (td / d).mkdir(parents=True, exist_ok=True)
    (td / "config" / "brain.toml").write_text('[owner]\nid = "eu"\nname = "Marina-demo"\n\n[runner]\nagent = "claude"\n',
                                              encoding="utf-8")
    (td / "vault" / "PLANNING" / "goals.md").write_text("# PLANNING\n", encoding="utf-8")
    return config.load(td)


class VaultWriteTests(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp())
        self.vault = self.td / "vault"
        self.vault.mkdir()
        self.v = self.vault.resolve().as_posix()

    def _built(self) -> list[list[str]]:
        cfg = _cfg()
        with mock.patch("shutil.which", return_value="/usr/bin/claude"):
            return [
                bridge.agent_argv(cfg, "/dump", run_id="run-1", vault=self.vault),           # ação ⚡ (TUI e painel)
                bridge.resume_argv(cfg, "sess-1", "segue", run_id="run-2", vault=self.vault),  # retomada da TUI
                runner.preset_argv("claude", cfg, "/update", night=True, vault=self.vault),  # noturno
                runner.agent_candidates(cfg, vault=self.vault)[0][1],
            ]

    def test_every_headless_path_writes_the_whole_vault_but_not_the_ledger(self):
        for argv in self._built():
            dis, allowed = _split(argv)
            self.assertIn(f"Write(/{self.v}/**)", allowed)
            self.assertIn(f"Edit(/{self.v}/**)", allowed)
            self.assertIn(f"Write(/{self.v}/PROCESSED/_ledger/**)", dis)
            self.assertIn(f"Edit(/{self.v}/PROCESSED/_ledger/**)", dis)
            # Edit/Write soltos no deny venceriam o allow do vault (deny vence allow)
            for tool in ("Edit", "Write", "Bash"):
                self.assertNotIn(tool, dis)
                self.assertNotIn(tool, allowed)
            self.assertIn("dontAsk", argv)              # fora do vault, o que não foi liberado é recusado
            # nenhuma escrita fora do vault
            writes = [t for t in allowed if t.startswith(("Edit(", "Write("))]
            inside = tuple(f"/{d}/" for d in runner._vault_dirs(self.vault))   # o caminho dado e o resolvido
            self.assertTrue(writes and all(t.split("(", 1)[1].startswith(inside) for t in writes), writes)

    def test_rules_are_absolute(self):
        for rule in runner.vault_write_rules(self.vault) + runner.ledger_write_denies(self.vault):
            self.assertRegex(rule, r"^(Edit|Write)\(//")

    def test_symlinked_vault_gets_both_spellings(self):
        real = self.td / "real-vault"
        real.mkdir()
        link = self.td / "link-vault"
        link.symlink_to(real, target_is_directory=True)
        rules = runner.vault_write_rules(link)
        self.assertIn(f"Write(/{link.absolute().as_posix()}/**)", rules)
        self.assertIn(f"Write(/{real.resolve().as_posix()}/**)", rules)
        denies = runner.ledger_write_denies(link)
        self.assertEqual(len(denies), 4)

    def test_without_vault_nothing_is_writable(self):
        self.assertEqual(runner.vault_write_rules(None), [])
        cfg = _cfg()
        with mock.patch("shutil.which", return_value="/usr/bin/claude"):
            argv = bridge.agent_argv(cfg, "/dump")
        _, allowed = _split(argv)
        self.assertFalse([t for t in allowed if t.startswith(("Edit", "Write"))])


class ShellReadTests(unittest.TestCase):
    def test_head_is_allowed_and_no_broad_deny_beats_it(self):
        """O dono já liberou `head`/`cat`; a negação ampla `Bash(*head *)` vencia a liberação sem aviso."""
        cfg = _cfg()
        with mock.patch("shutil.which", return_value="/usr/bin/claude"):
            argv = bridge.agent_argv(cfg, "/dump", vault=Path("/x/vault"))
        dis, allowed = _split(argv)
        for rule in ("Bash(head *)", "Bash(tail *)", "Bash(cat *)", "Bash(fold *)", "Bash(cut *)", "Bash(wc *)"):
            self.assertIn(rule, allowed)
        self.assertNotIn("Bash(*head *)", dis)
        self.assertIn("Bash(*python*)", dis)             # interpretador segue negado

    def test_secret_reads_stay_denied_for_every_new_reader(self):
        cfg = _cfg()
        dis = runner.disallowed_tools(cfg, vault=Path("/x/vault"))
        for reader in ("cat", "head", "tail", "fold", "cut"):
            self.assertIn(f"Bash(*{reader} *.env*)", dis)
            self.assertIn(f"Bash(*{reader} ~/.ssh/*)", dis)
        self.assertIn("Read(/config/.env)", dis)

    def test_project_settings_do_not_deny_head(self):
        """O `.claude/settings.json` do projeto também é lido pela rodada ⚡ e pelo noturno: uma negação ampla de
        `head` ali vence o allow do headless (a sonda real negou `head -c 50 AGENTS.md`)."""
        committed = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        deny = committed["permissions"]["deny"]
        self.assertFalse([r for r in deny if r.startswith("Bash(*head ") and "/" not in r and ".env" not in r], deny)
        self.assertIn("Bash(*head *.env*)", deny)           # segredo segue negado por caminho
        self.assertIn("Bash(*less *)", deny)                # o resto das negações amplas fica


class NightlySettingsTests(unittest.TestCase):
    def test_settings_file_allows_vault_and_anchors_framework_denies(self):
        with tempfile.TemporaryDirectory() as td:
            b = Brain(_inst(Path(td)))
            seen: list[list[str]] = []

            def fake_run(cmd, **kw):
                seen.append(list(cmd))
                return subprocess.CompletedProcess(cmd, 0, "ok", "")

            with mock.patch.object(runner.shutil, "which", side_effect={"claude": "/bin/claude"}.get):
                self.assertEqual(runner.run_agent(b, run=fake_run), "claude ok")
            cmd = seen[0]
            v = b.inst.vault.resolve().as_posix()
            r = b.inst.root.resolve().as_posix()
            dis, allowed = _split(cmd)
            self.assertIn(f"Write(/{v}/**)", allowed)
            self.assertIn(f"Write(/{v}/PROCESSED/_ledger/**)", dis)
            data = json.loads(Path(cmd[cmd.index("--settings") + 1]).read_text(encoding="utf-8"))
            self.assertIn(f"Write(/{v}/**)", data["permissions"]["allow"])
            self.assertIn("Bash(head *)", data["permissions"]["allow"])
            deny = data["permissions"]["deny"]
            self.assertIn(f"Edit(/{v}/PROCESSED/_ledger/**)", deny)
            for g in ("config/**", ".claude/**", "services/**", "brain"):
                self.assertIn(f"Write(/{r}/{g})", deny)
            self.assertNotIn("Bash(*head *)", deny)


class SkillContractTests(unittest.TestCase):
    """As skills que o agente headless roda não podem pedir escrita fora do que o preset libera."""

    def test_dump_and_update_point_their_scratch_files_inside_the_vault(self):
        for name in ("dump", "update", "drive"):
            text = (ROOT / "commands" / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertNotIn("scratch do agente", text, name)
            for m in re.finditer(r"ferramenta \**Write\**", text):
                window = text[m.start():m.start() + 260]
                self.assertIn("vault", window, f"{name}: Write sem dizer que o arquivo mora no vault")

    def test_launching_callers_pass_the_vault(self):
        """Toda ponta que SOBE uma rodada passa o vault; as que só checam o binário (model, doctor) ficam de fora."""
        launchers = {
            "brainlib/tui/app.py": "bridge.agent_argv(",
            "brainlib/serve.py": "bridge.agent_argv(",
            "brainlib/onboard.py": "bridge.agent_argv(",
            "brainlib/tui/ask_keys.py": "bridge.resume_argv(",
        }
        for path, call in launchers.items():
            text = (ROOT / path).read_text(encoding="utf-8")
            for m in re.finditer(re.escape(call), text):
                stmt = text[m.start():text.find(")", text.find("\n", m.start())) + 1]
                self.assertIn("vault=", text[m.start():m.start() + 200], f"{path}: {stmt[:80]}")
        run_agent = (ROOT / "brainlib" / "runner.py").read_text(encoding="utf-8")
        self.assertIn("agent_candidates(brain.inst.cfg, vault=brain.inst.vault)", run_agent)


if __name__ == "__main__":
    unittest.main()
