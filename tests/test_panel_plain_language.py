"""Painel em português: título do cartão, gaveta Atividade e causas sem comando (#256, #249, #255)."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "brainlib" / "assets" / "src"


def _strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


class ColumnTitleTests(unittest.TestCase):
    def test_col_h3_without_child_combinator_is_forbidden(self):
        bare = _strip_comments((SRC / "dashboard.css").read_text(encoding="utf-8"))
        naked = re.findall(r"\.col(?!\s*>)\s+h3", bare)
        self.assertEqual(naked, [])


class ActivityDrawerTests(unittest.TestCase):
    def _defaults(self) -> list[str]:
        shell = (SRC / "shell.html").read_text(encoding="utf-8")
        extra = (SRC / "extra.js").read_text(encoding="utf-8")
        out = []
        empty = re.findall(r'class="act-empty">(.*?)</p>', shell + extra)
        out.extend(empty)
        body = extra.split("function actDescribe", 1)[1].split("function actLineText", 1)[0]
        out.extend(re.findall(r'return "([^"]*)"', body))
        paint = extra.split("function actPaint", 1)[1].split("function actBump", 1)[0]
        out.extend(re.findall(r'act-empty">(.*?)</p>', paint))
        return out

    def test_default_lines_do_not_look_like_shell(self):
        """A gaveta, no estado padrão, não começa com `brain ` nem cita `docker `."""
        lines = self._defaults()
        self.assertTrue(lines, "não achei os textos padrão da gaveta")
        bad = []
        for raw in lines:
            for line in raw.splitlines():
                s = line.strip()
                if s.startswith("brain ") or "docker " in s:
                    bad.append(s)
        self.assertEqual(bad, [])

    def test_panel_does_not_ask_the_reader_to_copy_a_command(self):
        blob = "\n".join((SRC / name).read_text(encoding="utf-8") for name in ("shell.html", "core.js", "extra.js"))
        for phrase in ("Copiar comando", "comando copiado", "Comando copiado", "rode no terminal"):
            self.assertNotIn(phrase, blob, phrase)


class ActivitySentenceTests(unittest.TestCase):
    def test_sentence_and_cause_stay_plain(self):
        from brainlib.activity import sentence_for_argv
        from brainlib.doctor import plain_cause

        said = sentence_for_argv(["action", "close", "TASK-0001"])
        self.assertIn("Fechei", said)
        self.assertNotIn("docker ", said)
        self.assertFalse(said.lower().startswith("brain "))
        self.assertNotIn("--", said)

        cause = plain_cause({"title": "views", "detail": "nunca renderizado — rode `brain render`"})
        self.assertNotIn("brain ", cause.lower())
        self.assertNotIn("docker ", cause.lower())
        self.assertIn("telas", cause)

        nightly = plain_cause({"title": "noturno", "detail": "nunca rodou — schedule install"})
        self.assertIn("rotina", nightly.lower())
        self.assertNotIn("docker ", nightly.lower())


if __name__ == "__main__":
    unittest.main()
