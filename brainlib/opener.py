"""Abre um arquivo do vault no programa certo da máquina do dono (Cursor para .md, VLC para vídeo, …).

O mapa vive em `[open]` do brain.toml (sinônimo antigo: `[tui.open]`): extensão sem ponto → nome do aplicativo (`md = "Cursor"`).
Extensão fora do mapa: o programa padrão do sistema (`open` no macOS, `xdg-open` no Linux).
Só abre arquivo que está dentro do vault; nunca escreve nada.
"""
from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path

from . import util

# Nomes de editor que podem virar programa (argv[0] no Linux). No macOS o programa
# é sempre `open`; o nome do app entra só em `-a`, e só se estiver nesta lista ou
# for um .app direto em /Applications (um componente, sem sair da pasta).
EDITORS = frozenset({"cursor", "code", "zed"})
# argv[0] que argv_for pode devolver: o abridor do sistema ou um editor da lista.
ARGV0_OK = frozenset({"open", "xdg-open", *EDITORS})
APPLICATIONS = Path("/Applications")


def app_allowed(name: str) -> bool:
    """True se `name` pode abrir um arquivo do vault.

    Recusa separador de caminho, hífen na frente e qualquer coisa que não seja
    cursor/code/zed nem um aplicativo cujo .app resolva direto em /Applications.
    """
    name = (name or "").strip()
    if not name or name.startswith("-") or "/" in name or "\\" in name or "\x00" in name:
        return False
    if name in {".", ".."} or Path(name).name != name:
        return False
    if name.lower() in EDITORS:
        return True
    root = APPLICATIONS
    try:
        root_resolved = root.resolve()
        bundle = (root / f"{name}.app").resolve()
    except OSError:
        return False
    return bundle.is_dir() and bundle.parent == root_resolved


def app_for(cfg: dict, path: str | Path) -> str:
    """Aplicativo configurado para a extensão do arquivo; vazio = padrão do sistema.

    `[open]` vence. `[tui.open]` continua aceito. `mode` e `ide` não são extensões.
    """
    ext = Path(path).suffix.lstrip(".").lower()
    opened = cfg.get("open")
    section = opened if isinstance(opened, dict) else {}
    raw = (cfg.get("tui") or {}).get("open") if isinstance(cfg.get("tui"), dict) else {}
    legacy = raw if isinstance(raw, dict) else {}
    mapping = {k: v for k, v in {**legacy, **section}.items() if k not in ("mode", "ide")}
    mapped = str(mapping.get(ext) or "")
    if mapped:
        return mapped
    return str(section.get("ide") or "")


def _reject_open_value(label: str, value: str) -> None:
    if value and not app_allowed(value):
        raise util.BrainError(
            f"{label}: aplicativo não permitido — use cursor, code, zed "
            "ou um app em /Applications",
            code=4,
        )


def set_prefs(inst, mode: str, ide: str | None = None) -> list[str]:
    """Grava `[open]` (mode e, se vier, ide). Devolve as chaves que mudaram.

    `ide` e o mapa por extensão já gravado são conferidos aqui; `argv_for`
    confere de novo na hora de abrir.
    """
    from . import config
    mode = (mode or "").strip()
    if mode not in ("auto", "ide", "brain"):
        raise util.BrainError("mode é auto, ide ou brain", code=4)
    updates: dict = {"mode": mode}
    if ide is not None:
        ide = ide.strip()
        _reject_open_value("editor", ide)
        updates["ide"] = ide
    section = inst.cfg.get("open") if isinstance(inst.cfg.get("open"), dict) else {}
    legacy = (inst.cfg.get("tui") or {}).get("open") if isinstance(inst.cfg.get("tui"), dict) else {}
    for src in (legacy, section):
        if not isinstance(src, dict):
            continue
        for key, val in src.items():
            if key in ("mode", "ide") or not isinstance(val, str):
                continue
            _reject_open_value(f".{key}", val)
    return config.set_keys(inst, "open", updates)


def prefer_reader(cfg: dict, which=None) -> bool:
    """True quando o clique deve abrir o leitor do Brain, não o editor."""
    import shutil
    raw = cfg.get("open") if isinstance(cfg.get("open"), dict) else None
    section = raw if isinstance(raw, dict) else {}
    mode = str(section.get("mode") or "auto")
    if mode == "brain":
        return True
    if mode == "ide":
        return False
    if str(section.get("ide") or ""):
        return False
    which = which or shutil.which
    return not any(which(n) for n in ("cursor", "code", "zed"))


def read_text(inst, rel: str, limit: int = 200_000) -> str:
    """Texto de um arquivo do vault. Recusa o que sai do vault."""
    path = resolve(inst, rel)
    if path.stat().st_size > limit:
        raise util.BrainError(f"{rel}: arquivo grande demais para o leitor", code=4)
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        raise util.BrainError(f"{rel}: não é texto", code=4) from e


def resolve(inst, rel: str) -> Path:
    """Caminho absoluto de um arquivo do vault; recusa o que sai do vault ou não existe.

    Mesma regra do coletor e do /api/file: tira fragmento (`#L12`) e acha RAW já arquivado.
    """
    from . import linked
    found = linked.vault_file(inst, rel)
    if found is None:
        raise util.BrainError(f"{rel}: arquivo fora do vault ou não encontrado", code=4)
    return found


def argv_for(cfg: dict, path: Path, platform: str | None = None) -> list[str]:
    """Argumentos para abrir `path` no macOS/Linux. No Windows não há argv seguro (tudo passa por cmd.exe): [].

    argv[0] só pode ser `open`, `xdg-open` ou cursor/code/zed. Um ide fora da lista
    levanta BrainError — nunca vira o programa que recebe o arquivo.
    """
    platform = platform or sys.platform
    app = app_for(cfg, path)
    if app and not app_allowed(app):
        raise util.BrainError(f"aplicativo não permitido: {app}", code=4)
    if platform == "darwin":
        return ["open", "-a", app, str(path)] if app else ["open", str(path)]
    if platform.startswith("win"):
        return []
    if not app:
        return ["xdg-open", str(path)]
    binary = app.lower()
    if binary not in EDITORS:
        raise util.BrainError(f"aplicativo não permitido: {app}", code=4)
    return [binary, str(path)]


def _shellexecute(path: Path, app: str = "", shell32=None) -> None:
    """Windows: abre pelo ShellExecuteW — sem cmd.exe, então `&`, `|` e `^` no nome do arquivo não viram comando (#130)."""
    if shell32 is None:
        import ctypes
        shell32 = getattr(ctypes, "windll").shell32      # só existe no Windows
    rc = shell32.ShellExecuteW(None, "open", app or str(path), f'"{path}"' if app else None, None, 1)
    if rc <= 32:
        raise OSError(f"ShellExecuteW retornou {rc}")


def _spawn(argv: list[str], popen=None) -> subprocess.Popen:
    """Dispara processo em POSIX e colhe o filho em thread daemon para não acumular zumbis."""
    proc = (subprocess.Popen if popen is None else popen)(
        argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, start_new_session=True,
    )
    threading.Thread(target=proc.wait, daemon=True, name="brain-opener-reap").start()   # colhe o filho; nunca bloqueia
    return proc


def open_file(inst, rel: str) -> str:
    """Abre `rel` (relativo ao vault) sem bloquear; devolve o aplicativo usado ('padrão do sistema' se não houver mapa)."""
    import shutil
    path = resolve(inst, rel)
    app = app_for(inst.cfg, path)
    if app and not app_allowed(app):
        raise util.BrainError(f"aplicativo não permitido: {app}", code=4)
    try:
        if util.in_wsl():
            if app and shutil.which(app):
                _spawn([app, str(path)])
                return app
            if util._open_via_wsl(str(path)):
                return "wslview" if shutil.which("wslview") else "xdg-open"
            raise util.BrainError(f"não consegui abrir {path.name}. {util.wsl_open_hint()}", code=4)
        if sys.platform.startswith("win"):
            _shellexecute(path, app)
        else:
            _spawn(argv_for(inst.cfg, path))
    except OSError as e:
        raise util.BrainError(f"não consegui abrir {path.name}: {e}", code=4) from e
    return app or "padrão do sistema"
