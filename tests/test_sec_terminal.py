"""Controles de terminal não chegam no log, no leitor nem nas linhas do vault."""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BRAIN_NOW", "2026-10-09T10:00:00-03:00")

from brainlib import config  # noqa: E402

HAVE_TEXTUAL = importlib.util.find_spec("textual") is not None
HAVE_RICH = importlib.util.find_spec("rich") is not None


def _inst(tmp: Path) -> config.Instance:
    (tmp / "config").mkdir(parents=True)
    for sub in ("PLANNING", "PROFILE", "RAW/inbox", "PROCESSED", "FRESH", "reports"):
        (tmp / "vault" / sub).mkdir(parents=True)
    (tmp / "config" / "brain.toml").write_text(
        '[owner]\nid = "eu"\nname = "Marina-demo"\n', encoding="utf-8")
    (tmp / "vault" / "PLANNING" / "goals.md").write_text(
        "# PLANNING\n\n## GOAL-1 — Meta\n- status: ativo\n- horizonte: 2026-12-31\n- por quê: teste\n",
        encoding="utf-8")
    return config.load(tmp)


@unittest.skipUnless(HAVE_RICH, "rich ausente")
class TerminalTextTests(unittest.TestCase):
    def test_rows_drop_esc_and_keep_tab_and_portuguese(self):
        from brainlib.tui import rows

        class It:
            kind = "action"
            data = {
                "status": "aberta", "id": "TASK-0001", "priority": "",
                "title": "ação\tforno\x1b[2J",
                "open": True, "due": None,
            }

        plain = rows.row(None, It(), 80).plain
        self.assertNotIn("\x1b", plain)
        self.assertIn("ação", plain)
        self.assertIn("\t", plain)
        self.assertIn("forno", plain)

    def test_strip_keeps_newline_and_tab(self):
        from brainlib.tui.sanitize import strip_terminal_controls
        out = strip_terminal_controls("ação\tlinha\nseguinte\x1b[2J\x7f")
        self.assertEqual(out, "ação\tlinha\nseguinte[2J")
        self.assertNotIn("\x1b", out)
        self.assertNotIn("\x7f", out)


@unittest.skipUnless(HAVE_TEXTUAL, "textual não instalado")
class TerminalWidgetTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.inst = _inst(Path(self.tmp.name))

    async def test_log_line_renders_without_esc(self):
        from rich.console import Console
        from textual.widgets import RichLog
        from brainlib.tui.app import BrainApp
        app = BrainApp(self.inst)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.3)
            written = []
            with mock.patch.object(RichLog, "write", side_effect=lambda content, *a, **k: written.append(content)):
                app.log_line("\x1b]52;c;QQ==\x1b\\")
            self.assertEqual(len(written), 1)
            console = Console(width=120, force_terminal=True, color_system="standard")
            rendered = "".join(seg.text for seg in written[0].render(console))
            self.assertNotIn("\x1b", written[0].plain)
            self.assertNotIn("\x1b", rendered)

    async def test_read_file_hides_clear_screen(self):
        from brainlib.tui.app import BrainApp
        rel = "RAW/inbox/nota-esc.md"
        path = self.inst.vault / rel
        path.write_text("antes\x1b[2Jação\tdepois\n", encoding="utf-8")
        app = BrainApp(self.inst)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause(0.3)
            app.action_read_file(rel)
            await pilot.pause(0.2)
            plain = app.screen.body.plain
            self.assertNotIn("\x1b", plain)
            self.assertIn("antes", plain)
            self.assertIn("ação", plain)
            self.assertIn("depois", plain)
            self.assertIn("\t", plain)


if __name__ == "__main__":
    unittest.main()
