"""Texto que entra em widget do TUI: sem byte de controle de terminal.

C0 e C1 saem, menos tab e quebra de linha. ESC, DEL e C1 não chegam no log, no leitor nem nas linhas.
"""
from __future__ import annotations

import re

# C0 (exceto TAB e LF), DEL e C1.
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u0080-\u009f]")


def strip_terminal_controls(text: str) -> str:
    """Tira ESC e o resto dos controles. Mantém tab, quebra de linha e texto (ação, ç)."""
    if not text:
        return text or ""
    return _CTRL.sub("", text)


def scrub_terminal(text):
    """O mesmo filtro num `Text` já montado, sem perder o estilo."""
    from rich.text import Text
    plain = text.plain
    if not plain or _CTRL.search(plain) is None:
        return text
    n = len(plain)
    styles = [text.style] * n
    for span in text.spans:
        for i in range(max(0, span.start), min(n, span.end)):
            styles[i] = span.style
    kwargs = {}
    if text.no_wrap:
        kwargs["no_wrap"] = True
    if text.overflow:
        kwargs["overflow"] = text.overflow
    if text.justify:
        kwargs["justify"] = text.justify
    out = Text(**kwargs)
    buf: list[str] = []
    cur = None
    for ch, st in zip(plain, styles):
        if _CTRL.search(ch):
            continue
        if buf and st != cur:
            out.append("".join(buf), cur)
            buf = []
        cur = st
        buf.append(ch)
    if buf:
        out.append("".join(buf), cur)
    return out
