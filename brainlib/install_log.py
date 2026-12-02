"""Registro da instalação e o diagnóstico que a pessoa pode copiar.

O install.sh grava o log e o last-install.txt. Este módulo lê os dois e
monta um texto sem pasta pessoal, sem nome de usuário e sem chave.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

_SECRET = re.compile(
    r"(?im)^.*(?:api[_-]?key|token|secret|password|authorization|bearer)\s*[:=].*$"
)
_ASSIGN = re.compile(r"(?im)^[A-Z][A-Z0-9_]{2,}\s*=\s*\S+.*$")


def log_dir(home: Path | None = None, *, system: str | None = None,
            xdg_state: str | None = None) -> Path:
    """macOS: ~/Library/Logs/Brain. Linux e WSL: $XDG_STATE_HOME/brain ou ~/.local/state/brain."""
    home = Path(home or Path.home())
    sysname = system if system is not None else os.uname().sysname
    if sysname == "Darwin":
        return home / "Library" / "Logs" / "Brain"
    if xdg_state is None:
        xdg_state = os.environ.get("XDG_STATE_HOME")
    root = Path(xdg_state) if xdg_state else home / ".local" / "state"
    return root / "brain"


def failure_line(step: str, message: str, log_path: str) -> str:
    msg = (message or "sem saída").replace("\n", " ").strip() or "sem saída"
    return (f"A instalação parou no passo «{step}». Mensagem: {msg}. "
            f"O registro completo está em {log_path}. Para tentar de novo: sh install.sh")


def read_last(directory: Path) -> dict | None:
    path = Path(directory) / "last-install.txt"
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return None
    out: dict[str, str] = {}
    for line in raw.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip()] = value.strip()
    return out or None


def detail(status: dict) -> str:
    when = status.get("when") or "sem data"
    log = status.get("log") or ""
    where = f" — registro em {log}" if log else ""
    if status.get("result") == "ok":
        return f"terminou em {when}{where}"
    step = status.get("step") or "desconhecido"
    return f"parou no passo «{step}» em {when}{where}"


def _strip_secrets(text: str) -> str:
    kept = []
    for line in (text or "").splitlines():
        if _SECRET.search(line) or _ASSIGN.search(line):
            continue
        kept.append(line)
    return "\n".join(kept)


def diagnostic(status: dict, *, home: str, user: str, version: str, system: str,
               arch: str, log_text: str = "") -> str:
    """Texto para colar no suporte. Troca a pasta e o usuário e omite chaves."""
    lines = [
        f"versão: {version}",
        f"sistema: {system}",
        f"arquitetura: {arch}",
        f"resultado: {status.get('result', '')}",
        f"passo: {status.get('step', '')}",
        f"quando: {status.get('when', '')}",
        f"mensagem: {status.get('message', '')}",
    ]
    steps = status.get("steps") or []
    if steps:
        lines.append("passos:")
        for step in steps:
            if not isinstance(step, dict):
                continue
            lines.append(f"- {step.get('name', '')}: {step.get('state', '')} ({step.get('seconds', '?')}s)")
    body = "\n".join(lines)
    if log_text:
        body += "\n" + _strip_secrets(log_text)
    if home:
        body = body.replace(home, "~")
    if user and len(user) >= 2:
        body = body.replace(user, "pessoa")
    return body
