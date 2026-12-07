"""Edição segura do config/watch.toml — o universo observável do /update e do noturno.

Fonte não listada ali NÃO é puxada. O arquivo é do dono (config/, fora do git), então este módulo só mexe
nos blocos `[[source]]`: o resto (comentários, exemplos comentados, outras tabelas) fica intacto. Toda
mudança é validada relendo o TOML inteiro antes de gravar; se não parsear, nada é escrito.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from . import util

KEY_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
HEADER = ("# Universo observável do /update e do noturno.\n"
          "# Fonte não listada aqui NÃO é puxada — sem exceção.\n"
          "# Leituras passam pelos MCPs do agente; o resultado cai na inbox via:\n"
          "#   ./brain snapshot --key <key> --prefix <kind>\n"
          "# Hash idêntico ao último pull da mesma key = silêncio (nada escrito).\n")
FIELD_ORDER = ["key", "kind", "enabled", "window", "channel", "jql", "doc", "link", "exclude", "note"]
DRIVE_DOC = "drive-doc"             # playbook de um processo: relido só quando o modifiedTime muda
DRIVE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,}$")
DRIVE_URL_RE = re.compile(r"/(?:d|folders)/([A-Za-z0-9_-]{10,})|[?&]id=([A-Za-z0-9_-]{10,})")
SOURCE_RE = re.compile(r"^\[\[source\]\]\s*(#.*)?$")
TABLE_RE = re.compile(r"^\s*\[")
ASSIGN_RE = re.compile(r"^(\s*)([A-Za-z0-9_.-]+)(\s*=\s*)(.*)$")
WINDOW_RE = re.compile(r"^(\d{1,3})([hdw])$")
WINDOW_UNITS = {"h": "hours", "d": "days", "w": "weeks"}
AUTO_FIRST = timedelta(days=7)       # fonte nunca puxada
AUTO_MAX = timedelta(days=14)        # teto: Mac parado semanas não vira uma leitura gigante
AUTO_OVERLAP = timedelta(hours=2)    # o pull só é registrado depois da leitura — sobrepõe para não perder o que chegou no meio


def path(inst) -> Path:
    return inst.config_dir / "watch.toml"


def _read(inst) -> str:
    p = path(inst)
    return p.read_text(encoding="utf-8") if p.exists() else ""


@dataclass
class Block:
    start: int          # índice da linha `[[source]]`
    end: int            # exclusivo; sem as linhas em branco finais
    data: dict


def _blocks(lines: list[str]) -> list[Block]:
    heads = [i for i, ln in enumerate(lines) if SOURCE_RE.match(ln)]
    out = []
    for n, h in enumerate(heads):
        stop = len(lines)
        for j in range(h + 1, len(lines)):
            if TABLE_RE.match(lines[j]) and not lines[j].lstrip().startswith("#"):
                stop = j
                break
        while stop > h + 1 and not lines[stop - 1].strip():
            stop -= 1
        try:
            data = tomllib.loads("\n".join(lines[h:stop])).get("source", [{}])[0]
        except tomllib.TOMLDecodeError as e:
            raise util.BrainError(f"watch.toml: bloco da linha {h + 1} inválido: {e}", code=4) from e
        out.append(Block(h, stop, data))
    return out


def list_sources(inst) -> list[dict]:
    text = _read(inst)
    if not text.strip():
        return []
    try:
        return [dict(s) for s in tomllib.loads(text).get("source", [])]
    except tomllib.TOMLDecodeError as e:
        raise util.BrainError(f"watch.toml inválido: {e}", code=4) from e


# Ligada: as grafias que o writer já aceitava, mais as óbvias. Desligada: o resto que a pessoa
# escreve à mão (`no`, `off`, `disabled`). String não reconhecida fica DESLIGADA (#247) — `bool("no")` é True.
_ENABLED_ON = frozenset({"true", "1", "sim", "yes", "on", "y", "ativa", "ativo"})
_ENABLED_OFF = frozenset({"false", "0", "nao", "não", "no", "off", "n", "disabled", "desligada", "desligado"})


def is_enabled(src: dict) -> bool:
    """Fonte sem `enabled` é ativa por padrão; bool TOML vale como está.

    String desconhecida (`talvez`, lixo) desliga a fonte. Antes caía em ``bool(val)`` e ``"no"`` ficava ligada (#247)."""
    if "enabled" not in src or src["enabled"] is None:
        return True
    val = src["enabled"]
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        s = val.strip().lower()
        if s in _ENABLED_OFF:
            return False
        if s in _ENABLED_ON:
            return True
        return False
    if isinstance(val, int) and not isinstance(val, bool):
        if val == 0:
            return False
        if val == 1:
            return True
        return False
    return False


# U+0085/U+2028/U+2029 são quebra de linha para `str.splitlines`, mas o JSON (ensure_ascii=False) deixa crus.
# Numa string básica do TOML eles partem a linha e travam todo `watch add/edit/remove` (#226).
_LINE_SEPS = {"\u0085": "\\u0085", "\u2028": "\\u2028", "\u2029": "\\u2029"}

def _q(value: str) -> str:
    s = json.dumps(str(value), ensure_ascii=False)      # string básica TOML: mesmas regras de escape do JSON
    for ch, esc in _LINE_SEPS.items():
        s = s.replace(ch, esc)
    return s


def _lines(text: str) -> list[str]:
    """Parte só em ``\\n``. ``splitlines`` também quebra em U+0085, U+2028 e U+2029 (#226)."""
    if not text:
        return []
    if text.endswith("\n"):
        text = text[:-1]
    return text.split("\n")


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_q(x) for x in value) + "]"
    return _q(value)


def _clean(fields: dict) -> dict:
    out = {}
    for k, v in fields.items():
        if v is None or (not isinstance(v, (bool, list, tuple)) and str(v).strip() == ""):
            continue
        if not FIELD_RE.match(k):
            raise util.BrainError(f"campo inválido: {k!r} (minúsculas, números e _)", code=4)
        if k == "enabled":
            if isinstance(v, bool):
                out[k] = v
            else:
                s = str(v).strip().lower()
                if s in ("true", "1", "sim"):
                    out[k] = True
                elif s in ("false", "0", "nao", "não"):
                    out[k] = False
                else:
                    raise util.BrainError(f"enabled inválido: {v!r} (use true ou false)", code=4)
            continue
        if k == "exclude":
            raw = v if isinstance(v, (list, tuple)) else str(v).split(",")
            items = [str(x).strip() for x in raw if str(x).strip()]
            if items:
                out[k] = items
            continue
        out[k] = str(v).strip()
        if k == "window":
            parse_window(out[k])
        if k in ("folder", "doc"):                          # aceita a URL colada do Drive; grava só o id
            out[k] = drive_doc_id(out[k]) or _bad_drive(k, out[k])
    return out


def _bad_drive(field: str, value: str) -> str:
    raise util.BrainError(f"{field}: cole a URL ou o id do Drive (recebi {value!r})", code=4)


def parse_window(value: str) -> timedelta | None:
    """'auto' → None (desde o último pull); '1d' · '12h' · '2w' → o intervalo fixo."""
    v = str(value).strip().lower()
    if v == "auto":
        return None
    m = WINDOW_RE.match(v)
    if not m or int(m.group(1)) == 0:
        raise util.BrainError(f"window inválida: {value!r} (use auto, 12h, 1d, 2w…)", code=4)
    return timedelta(**{WINDOW_UNITS[m.group(2)]: int(m.group(1))})


def since(brain, key: str) -> dict:
    """Início da janela de leitura de uma fonte — o LLM não calcula datas, pergunta aqui.

    window = "auto": desde o último pull bem-sucedido (menos a sobreposição), com teto; falhas seguidas
    alargam a janela sozinhas porque só um pull ok move o `last_ok`. Janela fixa: agora − janela.
    """
    src = next((s for s in list_sources(brain.inst) if s.get("key") == key), None)
    if src is None:
        raise util.BrainError(f"fonte '{key}' não está no watch.toml", code=3)
    if not is_enabled(src):
        raise util.BrainError(f"fonte '{key}' está desligada no watch.toml", code=3)
    spec = str(src.get("window") or "1d")
    delta, now = parse_window(spec), util.now()
    if delta is not None:
        start, why = now - delta, f"janela fixa {spec}"
    else:
        c = brain.state.connectors.get(key)
        if c and c.last_ok:
            start = max(util.parse_dt(c.last_ok) - AUTO_OVERLAP, now - AUTO_MAX)
            why = f"desde o último pull ({c.last_ok[:16].replace('T', ' ')}), com {int(AUTO_OVERLAP.total_seconds() // 3600)}h de sobreposição"
        else:
            start, why = now - AUTO_FIRST, f"primeiro pull — {AUTO_FIRST.days}d para trás"
    return {"key": key, "window": spec, "since": start.isoformat(timespec="seconds"), "epoch": int(start.timestamp()),
            "jql": start.strftime("%Y/%m/%d %H:%M"), "hours": round((now - start).total_seconds() / 3600, 1), "why": why}


NAME_TS = [
    (re.compile(r"(\d{4})[/-](\d{2})[/-](\d{2})(?:[ T_]+(\d{1,2})[:h.](\d{2}))?"), ("y", "m", "d", "H", "M")),
    (re.compile(r"(\d{2})[/-](\d{2})[/-](\d{4})(?:[ T_]+(\d{1,2})[:h.](\d{2}))?"), ("d", "m", "y", "H", "M")),
]
FOLDER_MARGIN = "3d"   # a nota do Meet pode sair/ser editada dias depois da call


def name_timestamp(name: str):
    """Data/hora da call escrita no nome ('Retro MOps - 2026/10/16 14:00'), no fuso local. None = não achou."""
    from datetime import datetime
    for rx, order in NAME_TS:
        m = rx.search(name or "")
        if not m:
            continue
        f = dict(zip(order, m.groups()))
        try:
            return datetime(int(f["y"]), int(f["m"]), int(f["d"]), int(f["H"] or 0), int(f["M"] or 0),
                            tzinfo=util.tz())
        except ValueError:
            continue
    return None


def plan_folders(brain, key: str, folders: list[dict], margin: str = FOLDER_MARGIN, full: bool = False) -> dict:
    """Quais subpastas de uma fonte `folder` vale descer — decidido pelo carimbo do último pull, sem LLM.

    Uma subpasta é PULADA só quando a call dela (data no nome) é anterior a `since − margem` e a própria pasta
    não foi modificada desde `since`. Sem data legível no nome → desce (não dá para provar que é antiga).
    `full` desce em todas (varredura completa, p.ex. semanal ou depois de falhas).
    """
    st = since(brain, key)
    start = util.parse_dt(st["since"])
    delta = parse_window(margin)
    if delta is None:
        raise util.BrainError("margem inválida (use 12h, 3d, 1w…)", code=4)
    cutoff = start - delta
    warnings: list[str] = []
    rows = []
    for f in folders:
        name = str(f.get("name") or f.get("title") or "")
        at, mod = name_timestamp(name), f.get("modifiedTime")
        if full:
            go, why = True, "varredura completa"
        elif at is None:
            go, why = True, "sem data no nome"
        elif at >= cutoff:
            go, why = True, "call dentro da janela"
        elif mod is None:
            go, why = False, "call anterior à janela"
        else:
            try:
                if not isinstance(mod, str) or not mod.strip():
                    raise ValueError("modifiedTime não é string não-vazia")
                if util.parse_dt(mod.strip()) >= start:
                    go, why = True, "pasta modificada desde o último pull"
                else:
                    go, why = False, "call anterior à janela"
            except (ValueError, TypeError, AttributeError):
                go, why = True, "modifiedTime inválido — descendo por segurança"
                warnings.append(f"{f.get('id') or name or '(sem id)'}: modifiedTime inválido ({mod!r})")
        rows.append({"id": f.get("id", ""), "name": name, "call_at": at.isoformat(timespec="minutes") if at else None,
                     "descend": go, "why": why})
    return {"key": key, "since": st["since"], "margin": margin, "cutoff": cutoff.isoformat(timespec="minutes"),
            "full": full, "descend": sum(r["descend"] for r in rows), "skip": sum(not r["descend"] for r in rows),
            "warnings": warnings, "folders": rows}


def parse_revs(data) -> dict[str, str]:
    """A busca de metadados do Drive → {id do doc: modifiedTime}. Aceita `{id: rev}`, uma lista de
    `{id, modifiedTime}` (ou `{files: [...]}`/`{results: [...]}`) — o formato que o MCP devolver."""
    if isinstance(data, dict) and isinstance(data.get("files", data.get("results")), list):
        data = data.get("files", data.get("results"))
    if isinstance(data, dict):
        return {str(k): str(v) for k, v in data.items() if isinstance(v, (str, int))}
    if isinstance(data, list):
        out = {}
        for x in data:
            if isinstance(x, dict) and x.get("id") and (x.get("modifiedTime") or x.get("modified_time")):
                out[str(x["id"])] = str(x.get("modifiedTime") or x.get("modified_time"))
        return out
    raise util.BrainError("esperava {id: modifiedTime} ou uma lista [{id, modifiedTime}]", code=2)


def docs(brain, revs: dict[str, str] | None = None) -> dict:
    """Todas as fontes `drive-doc` de uma vez, para o /update checar em LOTE em vez de uma a uma.

    Sem `revs`: lista cada fonte com o doc e a última revisão lida (o agente faz UMA busca de metadados
    no Drive com esses ids). Com `revs` ({id: modifiedTime}): decide por fonte — `mudou`/`nunca-lido`
    entram em `read` (exportar), `inalterado` não gasta leitura, `sem-metadado` (o Drive não devolveu o
    id: removido, sem permissão) vai em `missing`, nunca vira falha silenciosa. A regra de revisão é a
    de `snapshot --check`; nada é gravado aqui."""
    state = util.read_json(brain.inst.state_file, {})
    rows: list[dict] = []
    for s in list_sources(brain.inst):
        if s.get("kind") != DRIVE_DOC or not is_enabled(s):
            continue
        doc = drive_doc_id(str(s.get("doc") or ""))
        prev = state.get(f"snapshot:{s.get('key')}#{doc}") if doc else None
        prev = prev if isinstance(prev, dict) else {}
        row = {"key": s.get("key"), "doc": doc, "link": s.get("link") or "", "last_rev": prev.get("rev") or "",
               "last_read": prev.get("at") or ""}
        if not doc:
            row["status"] = "doc-invalido"
        elif revs is None:
            row["status"] = "sem-checagem"
        else:
            rev = revs.get(doc)
            row["rev"] = rev or ""
            row["status"] = ("sem-metadado" if not rev else "inalterado" if rev == row["last_rev"]
                             else "nunca-lido" if not prev else "mudou")
        rows.append(row)
    pick = lambda *st: [r["key"] for r in rows if r["status"] in st]   # noqa: E731
    return {"total": len(rows), "ids": [r["doc"] for r in rows if r["doc"]], "checked": revs is not None,
            "read": pick("mudou", "nunca-lido"), "unchanged": len(pick("inalterado")),
            "missing": pick("sem-metadado"), "invalid": pick("doc-invalido"), "sources": rows}


def _split_value(rhs: str) -> tuple[str, str]:
    """('"valor" # nota' · 'true # nota' · '["a"] # nota') → (valor, comentário)."""
    rhs = rhs.rstrip()
    if rhs.startswith('"'):
        i = 1
        while i < len(rhs):
            if rhs[i] == "\\":
                i += 2
                continue
            if rhs[i] == '"':
                return rhs[: i + 1], rhs[i + 1:]
            i += 1
    if rhs.startswith("["):
        i, in_str = 1, False
        while i < len(rhs):
            ch = rhs[i]
            if in_str:
                if ch == "\\":
                    i += 2
                    continue
                if ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "]":
                    return rhs[: i + 1], rhs[i + 1:]
            i += 1
    m = re.match(r"^(true|false)(?=$|[\s#])(.*)$", rhs)
    if m:
        return m.group(1), m.group(2)
    return rhs, ""


def _commit(inst, lines: list[str]) -> None:
    text = "\n".join(lines).rstrip("\n") + "\n"
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise util.BrainError(f"a mudança deixaria o watch.toml inválido ({e}); nada foi gravado", code=4) from e
    keys = [s.get("key") for s in doc.get("source", [])]
    if any(not k for k in keys):
        raise util.BrainError("toda fonte precisa de `key`", code=4)
    dup = {k for k in keys if keys.count(k) > 1}
    if dup:
        raise util.BrainError(f"key duplicada no watch.toml: {', '.join(sorted(dup))}", code=4)
    p = path(inst)
    mode = p.stat().st_mode & 0o777 if p.exists() else 0o644
    util.atomic_write(p, text)
    os.chmod(p, mode)


def _find(blocks: list[Block], key: str) -> Block:
    for b in blocks:
        if b.data.get("key") == key:
            return b
    raise util.BrainError(f"fonte '{key}' não está no watch.toml", code=3)


def _format_block(fields: dict) -> list[str]:
    ordered = [k for k in FIELD_ORDER if k in fields] + sorted(k for k in fields if k not in FIELD_ORDER)
    return ["[[source]]"] + [f"{k} = {_toml_value(fields[k])}" for k in ordered]


def _forbid_nightly(op: str) -> None:
    """O universo observável é do dono presente — agente (BRAIN_AGENT) e noturno recusam (#224)."""
    from . import gates
    gates.require_owner_present(f"watch {op}")


def _actor() -> str:
    """Quem este processo é, para o ledger. Agente e noturno não carimbam `by: owner`."""
    if util.is_agent() or util.is_nightly():
        return "agent"
    return "owner"


def github_roots(inst) -> list[Path]:
    """Pastas extras do dono (`[watch].github_roots`). Lista vazia = sem esse limite.

    O padrão continua o modelo do produto: `~/Github` fora da instância. `~`, a raiz do disco e os pais
    da instância nunca entram, mesmo se alguém os listar (#237)."""
    roots: list[Path] = []
    raw = (getattr(inst, "cfg", {}) or {}).get("watch", {}).get("github_roots") or []
    if isinstance(raw, str):
        raw = [raw]
    for item in raw:
        s = str(item).strip()
        if not s:
            continue
        try:
            resolved = Path(os.path.expanduser(s)).resolve()
        except (OSError, RuntimeError, ValueError):
            continue
        if _github_forbidden(inst, resolved) or resolved in roots:
            continue
        roots.append(resolved)
    return roots


def _github_resolved(raw: str) -> Path:
    return Path(os.path.expanduser(str(raw).strip())).resolve()


def _github_forbidden(inst, resolved: Path) -> str | None:
    home = Path.home().resolve()
    if resolved == home:
        return "a pasta pessoal"
    if resolved == Path(resolved.anchor):
        return "a raiz do sistema de arquivos"
    inst_root = Path(inst.root).resolve()
    if resolved in inst_root.parents:
        return "um diretório pai da instância"
    return None


def github_block_reason(inst, raw: str) -> str | None:
    """Por que este `path` de fonte github não pode ser gravado nem virar pasta extra do agente.

    None = não é `~`, `/` nem pai da instância. Se o dono listou `[watch].github_roots`, o caminho tem de
    cair numa delas. Existir e ser um work tree (ou pasta de clones) é conferido em `_guard_github_path` (#237)."""
    text = str(raw or "").strip()
    if text in {"~", "~/", "/", "//"}:
        return "a pasta pessoal" if text.startswith("~") else "a raiz do sistema de arquivos"
    try:
        resolved = _github_resolved(text)
    except (OSError, RuntimeError, ValueError):
        return "caminho inválido"
    why = _github_forbidden(inst, resolved)
    if why:
        return why
    roots = github_roots(inst)
    if roots and not any(resolved == r or r in resolved.parents for r in roots):
        return "fora das pastas em [watch].github_roots"
    return None


def _has_git_checkout(root: Path) -> bool:
    """Work tree, ou pasta de clones até dois níveis (`~/Github/<repo>` ou `<org>/<repo>`)."""
    if (root / ".git").exists():
        return True
    try:
        kids = [p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")]
    except OSError:
        return False
    for kid in kids:
        if (kid / ".git").exists():
            return True
        try:
            grands = [g for g in kid.iterdir() if g.is_dir() and not g.name.startswith(".")]
        except OSError:
            continue
        if any((g / ".git").exists() for g in grands):
            return True
    return False


def _guard_github_path(inst, raw: str) -> None:
    why = github_block_reason(inst, raw)
    if why:
        raise util.BrainError(
            f"path de github recusado ({why}): {raw!r} — use um clone dentro de uma pasta sua, "
            "não a pasta pessoal, a raiz do disco nem um pai da instância",
            code=4)
    try:
        resolved = _github_resolved(raw)
    except (OSError, RuntimeError, ValueError) as e:
        raise util.BrainError(f"path de github recusado: {raw!r}", code=4) from e
    if not resolved.is_dir() or not _has_git_checkout(resolved):
        raise util.BrainError(
            f"path de github recusado: {raw!r} precisa existir e ser um repositório git "
            "(ou uma pasta que já tenha clones)",
            code=4)


def github_scope_path(inst, raw: str) -> Path | None:
    """Caminho que pode entrar em `additionalDirectories`.

    Só um work tree git dentro da instância ou de `[watch].github_roots`. Pasta de clones, `~`, raiz,
    pai da instância e clone fora dessas raízes devolvem None — `perms.extra_directories` ignora (#237)."""
    if github_block_reason(inst, raw):
        return None
    try:
        resolved = _github_resolved(raw)
    except (OSError, RuntimeError, ValueError):
        return None
    if not (resolved / ".git").exists():
        return None
    allowed = [Path(inst.root).resolve(), *github_roots(inst)]
    if not any(resolved == r or r in resolved.parents for r in allowed):
        return None
    return resolved


def add(inst, key: str, fields: dict, *, _door: bool = False) -> dict:
    if not _door:                       # `_door`: só `door_source` (porta 6, já aprovada pelo dono), nunca a CLI `watch`
        _forbid_nightly("add")
    if not KEY_RE.match(key or ""):
        raise util.BrainError(f"key inválida: {key!r} (minúsculas, números, '.', '_' e '-'; ex.: slack-time-dados)", code=4)
    f = _clean(fields)
    if "kind" not in f:
        raise util.BrainError("a fonte precisa de `kind` (gmail, slack, gcal, drive, jira…)", code=4)
    if f.get("kind") == "github" and f.get("path"):
        _guard_github_path(inst, f["path"])
    if key in {s.get("key") for s in list_sources(inst)}:
        raise util.BrainError(f"já existe uma fonte com a key '{key}'", code=4)
    text = _read(inst)
    lines = _lines(text) if text.strip() else _lines(HEADER)
    while lines and not lines[-1].strip():
        lines.pop()
    lines += ["", *_format_block({"key": key, **f})]
    _commit(inst, lines)
    return {"key": key, **f}


def edit(inst, key: str, set_: dict | None = None, unset: list[str] | None = None, rename: str | None = None,
         *, _door: bool = False) -> dict:
    if not _door:
        _forbid_nightly("edit")
    lines = _lines(_read(inst))
    blk = _find(_blocks(lines), key)
    changes = _clean(set_ or {})
    drop = [u for u in (unset or []) if u]
    if rename:
        if not KEY_RE.match(rename):
            raise util.BrainError(f"key inválida: {rename!r}", code=4)
        if rename != key and rename in {s.get("key") for s in list_sources(inst)}:
            raise util.BrainError(f"já existe uma fonte com a key '{rename}'", code=4)
        changes["key"] = rename
    if "kind" in drop or "key" in drop:
        raise util.BrainError("`key` e `kind` são obrigatórios e não podem ser removidos", code=4)
    kind = changes.get("kind", blk.data.get("kind"))
    path = changes.get("path", blk.data.get("path"))
    if kind == "github" and path and ("path" in changes or changes.get("kind") == "github"):
        _guard_github_path(inst, path)
    body = lines[blk.start + 1: blk.end]
    seen: set[str] = set()
    new_body: list[str] = []
    for ln in body:
        m = ASSIGN_RE.match(ln)
        name = m.group(2) if m and not ln.lstrip().startswith("#") else None
        if name in drop:
            continue
        if name in changes:
            _, trail = _split_value(m.group(4))
            ln = f"{m.group(1)}{name}{m.group(3)}{_toml_value(changes[name])}{trail}"
            seen.add(name)
        new_body.append(ln)
    extra = [f"{k} = {_toml_value(v)}" for k, v in changes.items() if k not in seen]
    insert_at = len(new_body)
    while insert_at > 0 and not new_body[insert_at - 1].strip():
        insert_at -= 1
    new_body[insert_at:insert_at] = extra
    _commit(inst, lines[: blk.start + 1] + new_body + lines[blk.end:])
    return next(s for s in list_sources(inst) if s["key"] == (rename or key))


def remove(inst, key: str) -> None:
    _forbid_nightly("remove")
    lines = _lines(_read(inst))
    blk = _find(_blocks(lines), key)
    end = blk.end
    while end < len(lines) and not lines[end].strip():       # leva junto a linha em branco que separava
        end += 1
    start = blk.start
    new = lines[:start] + lines[end:]
    _commit(inst, new)


def forget(brain, key: str) -> bool:
    """Tira da lista o registro de pulls da fonte (o que a aba Fontes mostra como avulsa, com chip de erro).

    O ledger é append-only: o registro sai por um evento `connector.forgotten`, não por apagar linha.
    Snapshots já gravados e os eventos antigos ficam. Devolve False se não havia registro."""
    _forbid_nightly("remove")
    if key not in brain.state.connectors:
        return False
    brain.record_one({"type": "connector.forgotten", "id": key, "by": _actor(), "data": {}})
    return True


def remove_source(brain, key: str) -> str:
    """`watch remove`: tira do watch.toml (se está lá) e esquece o registro de pulls. 'watch' | 'avulsa'.

    Sem esquecer o registro, a fonte removida voltava à aba Fontes como avulsa, e a lista só crescia."""
    in_watch = any(s.get("key") == key for s in list_sources(brain.inst))
    if in_watch:
        remove(brain.inst, key)
    elif key not in brain.state.connectors:
        raise util.BrainError(f"fonte '{key}' não está no watch.toml nem no registro de pulls", code=3)   # 3 = não existe, como o `remove` sempre deu
    forget(brain, key)
    return "watch" if in_watch else "avulsa"


def drive_doc_id(ref: str) -> str | None:
    """Id do Drive a partir de uma URL (`/d/<id>`, `?id=<id>`) ou do próprio id. None = não parece do Drive."""
    ref = (ref or "").strip()
    m = DRIVE_URL_RE.search(ref)
    if m:
        return m.group(1) or m.group(2)
    return ref if DRIVE_ID_RE.match(ref) else None


KINDS = [("gmail", "gmail · e-mails"), ("gcal", "gcal · agenda"), ("slack", "slack · canal ou DM"),
         ("slack-dm", "slack-dm · DMs e grupos do Slack"),
         ("drive", "drive · pasta"), (DRIVE_DOC, "drive-doc · doc, planilha ou slides"), ("jira", "jira · épico, board, projeto…"),
         ("github", "github · clones git locais"), ("granola", "granola · reuniões e transcrições")]
NO_WINDOW = {DRIVE_DOC, "github"}    # relidos por modifiedTime / pelas pontas do git, não por janela


def source_status(src: dict, conn, now=None) -> dict:
    """Estado operacional de uma fonte para ordenação/destaque no TUI e no painel HTML."""
    enabled = is_enabled(src)
    if not enabled:
        return {"enabled": False, "problem": False, "problem_reason": "desligada", "sort_bucket": 2}
    if conn and conn.consecutive_failures > 0:
        return {"enabled": True, "problem": True, "problem_reason": f"{conn.consecutive_failures} falha(s)", "sort_bucket": 0}
    if not conn or not conn.last_ok:
        return {"enabled": True, "problem": True, "problem_reason": "nunca puxada", "sort_bucket": 0}
    if src.get("kind") not in NO_WINDOW:
        try:
            delta = parse_window(src.get("window") or "1d")
        except util.BrainError:
            delta = None
        if delta is not None:
            cur_now = (now.replace(tzinfo=util.tz()) if now.tzinfo is None else now) if now is not None else util.now()
            if cur_now - util.parse_dt(conn.last_ok) > max(delta * 1.5, delta + timedelta(hours=6)):
                return {"enabled": True, "problem": True, "problem_reason": "atrasada", "sort_bucket": 0}
    return {"enabled": True, "problem": False, "problem_reason": "", "sort_bucket": 1}
JIRA_SCOPES = [("mine", "meus cards (atribuído, reporter ou observador)"), ("epic", "épico (os filhos dele)"),
               ("project", "projeto"), ("board", "board (o projeto do board)"), ("filter", "filtro salvo"), ("jql", "JQL livre")]
JIRA_MINE = "(assignee = currentUser() OR reporter = currentUser() OR watcher = currentUser())"
JIRA_ISSUE_RE = re.compile(r"\b([A-Z][A-Z0-9_]+-\d+)\b")
JIRA_PROJECT_RE = re.compile(r"/projects/([A-Z][A-Z0-9_]+)\b|/browse/([A-Z][A-Z0-9_]+)(?:[/?#]|$)")
JIRA_FILTER_RE = re.compile(r"[?&]filter=(\d+)|/filters/(\d+)")
JIRA_HOST_RE = re.compile(r"^https?://([a-z0-9-]+\.atlassian\.net)", re.I)


def jira_cloud(ref: str) -> str | None:
    """Site Atlassian de uma URL colada (`https://<site>.atlassian.net/...`) — vira o `cloud` da fonte."""
    m = JIRA_HOST_RE.match((ref or "").strip())
    return m.group(1).lower() if m else None


def jira_base(scope: str, ref: str) -> str:
    """O universo de uma fonte Jira em JQL, a partir do escopo e de uma chave, id ou URL colada."""
    ref = (ref or "").strip()
    if scope == "mine":
        return JIRA_MINE
    if scope == "jql":
        if not ref:
            raise util.BrainError("escreva a JQL", code=4)
        return ref
    if not ref:
        raise util.BrainError("cole a chave ou a URL", code=4)
    if scope == "epic":
        m = JIRA_ISSUE_RE.search(ref.upper() if "://" not in ref else ref)
        if not m:
            raise util.BrainError(f"épico: não achei uma chave como OPS-123 em {ref!r}", code=4)
        return f"parent = {m.group(1)}"
    if scope == "filter":
        m = JIRA_FILTER_RE.search(ref)
        fid = (m.group(1) or m.group(2)) if m else (ref if ref.isdigit() else None)
        if not fid:
            raise util.BrainError(f"filtro: cole a URL do filtro ou o id numérico (recebi {ref!r})", code=4)
        return f"filter = {fid}"
    if scope in ("project", "board"):
        m = JIRA_PROJECT_RE.search(ref)
        key = (m.group(1) or m.group(2)) if m else (ref.upper() if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]+", ref) else None)
        if not key:
            hint = "cole a URL do board (…/projects/OPS/boards/12) — o id sozinho não diz o projeto" if scope == "board" \
                else "cole a chave (OPS) ou a URL do projeto"
            raise util.BrainError(f"{scope}: {hint}", code=4)
        return f"project = {key}"
    raise util.BrainError(f"escopo do jira desconhecido: {scope!r}", code=4)


def jira_jql(scope: str, ref: str, mode: str = "") -> str:
    """JQL final: janela ganha `updated >= -1d` (o /update troca pelo `watch since`); estado ganha só o aberto, por key.
    JQL livre vai como está."""
    base = jira_base(scope, ref)
    if scope == "jql":
        return base
    if mode == "state":
        return f"{base} AND statusCategory != Done ORDER BY key"
    return f"{base} AND updated >= -1d"


def playbook_key(target: str, kind: str = "playbook") -> str:
    return f"{kind}-{target.lower()}"


def check_fields(brain, fields: dict) -> None:
    """Regras das fontes `drive-doc`: `doc` (id do Drive) e, se houver, `link` (PROC-…/OPP-… que existe no ledger)."""
    if fields.get("kind") != DRIVE_DOC:
        return
    if not fields.get("doc"):
        raise util.BrainError("fonte drive-doc precisa de `doc` (id do doc no Drive)", code=4)
    if not drive_doc_id(str(fields["doc"])):
        raise util.BrainError(f"doc inválido: {fields['doc']!r} (id do Drive)", code=4)
    link = fields.get("link")                               # opcional: doc avulso não precisa de dono no portfólio
    if link and link not in brain.state.processes and link not in brain.state.opportunities:
        raise util.BrainError(f"link: {link!r} não existe no ledger (PROC-… ou OPP-…)", code=4)


def broken_links(brain) -> list[str]:
    """Fontes drive-doc cujo `link` não existe (mais) no ledger — para o doctor."""
    out = []
    for s in list_sources(brain.inst):
        if s.get("kind") == DRIVE_DOC:
            try:
                check_fields(brain, s)
            except util.BrainError as e:
                out.append(f"{s.get('key')}: {e}")
    return out


def link_playbook(brain, target: str, ref: str, kind: str = "playbook") -> dict:
    """`doc link --kind playbook|one-pager --watch`: cria (ou atualiza) a fonte drive-doc estável do alvo."""
    doc = drive_doc_id(ref)
    if not doc:
        raise util.BrainError(f"--watch pede um doc do Drive (URL ou id); recebi {ref!r}", code=4)
    key = playbook_key(target, kind)
    fields = {"kind": DRIVE_DOC, "doc": doc, "link": target, "note": f"{kind} de {target}"}
    check_fields(brain, fields)
    if key in {s.get("key") for s in list_sources(brain.inst)}:
        return edit(brain.inst, key, {"doc": doc, "link": target})
    return add(brain.inst, key, fields)


def unlink_playbook(brain, target: str, ref: str) -> bool:
    doc, keys = drive_doc_id(ref), {playbook_key(target, k) for k in ("playbook", "one-pager")}
    src = next((s for s in list_sources(brain.inst) if s.get("key") in keys and s.get("doc") == doc), None)
    if src is None or doc is None:
        return False
    remove(brain.inst, src["key"])
    forget(brain, src["key"])
    return True


DOOR_ROOT_KEY = "oppdrive"
_DOOR_ONEPAGER = re.compile(r"one-pager-(opp-\d{1,5})")


def door_fields(brain, key: str, doc: str | None = None) -> dict:
    """Campos de uma fonte que a porta 6 (oppdrive, aprovada pelo dono uma vez) mantém sozinha — inclusive no agente
    e no noturno. Só duas: `oppdrive` (a raiz, de `[oppdrive].root`) e `one-pager-opp-####` (drive-doc do one-pager
    registrado da própria OPP). Os campos saem do config e do ledger, nunca de quem chama: `doc` só serve para a checagem
    antes do `record` (o doc ainda não está no ledger) e, se a OPP já tem one-pager, precisa ser ele."""
    cfg = brain.inst.cfg.get("oppdrive") or {}
    if not cfg.get("enabled"):
        raise util.BrainError("porta oppdrive desligada: o agente não mexe no watch.toml", code=4)
    if key == DOOR_ROOT_KEY:
        rid = drive_doc_id(cfg.get("root", ""))
        if not rid:
            raise util.BrainError("[oppdrive].root vazio ou inválido", code=4)
        return {"kind": "drive", "folder": rid, "note": "pastas de oportunidade (porta 6)"}
    m = _DOOR_ONEPAGER.fullmatch(key or "")
    if not m:
        raise util.BrainError(f"{key!r} não é fonte da porta 6 — mudar o watch.toml é do dono (`./brain watch …`)", code=4)
    oid = m.group(1).upper()
    o = brain.state.opportunities.get(oid)
    if o is None:
        raise util.BrainError(f"oportunidade {oid} não existe", code=3)
    linked = [d.ref for d in o.docs if d.kind == "one-pager" and drive_doc_id(d.ref)]
    want = drive_doc_id(doc or "") if doc else (linked[0] if linked else None)
    if not want or (linked and want not in linked):
        raise util.BrainError(f"{key}: só o one-pager registrado da {oid} ({linked[0] if linked else 'nenhum'}) — "
                              "nada gravado no watch.toml", code=4)
    fields = {"kind": DRIVE_DOC, "doc": want, "link": oid, "note": f"one-pager de {oid}"}
    check_fields(brain, fields)
    return fields


def door_command(fields: dict, key: str) -> str:
    """A linha `./brain watch add …` que o dono roda se a porta não conseguiu gravar a fonte."""
    rest = " ".join(f"--set {k}={v}" for k, v in fields.items() if k not in ("kind", "note"))
    return f"./brain watch add {key} --kind {fields['kind']} {rest} --note \"{fields['note']}\""


def door_source(brain, key: str, *, doc: str | None = None, check_only: bool = False) -> dict | None:
    """Cria ou alinha a fonte da porta 6 (`door_fields`) sem o portão de dono presente do `watch add/edit`.
    `check_only`: confere antes de o `record` gravar o evento (watch.toml legível, gravável, fonte cabível) — assim
    o ledger nunca fica com o one-pager e sem a vigia. Devolve a fonte gravada, ou None se já estava certa."""
    fields = door_fields(brain, key, doc)
    have = next((s for s in list_sources(brain.inst) if s.get("key") == key), None)   # watch.toml inválido: recusa aqui
    diff = {k: v for k, v in fields.items() if k != "note" and have.get(k) != v} if have else fields
    if have and diff and (util.is_agent() or util.is_nightly()):   # headless cria; re-apontar ou trocar kind é do dono
        if key != DOOR_ROOT_KEY or set(diff) - {"folder"}:
            raise util.BrainError(f"{key}: a fonte já existe com outro {', '.join(sorted(diff))} — re-apontar é do dono "
                                  f"(`./brain watch edit {key} …`); nada gravado", code=4)
    if check_only:
        p = path(brain.inst)
        d = p.parent                                    # o atomic_write troca o arquivo: quem manda é a pasta
        while not d.exists() and d != d.parent:
            d = d.parent
        if diff and not os.access(d, os.W_OK | os.X_OK):
            raise util.BrainError(f"{util.relpath(p, brain.inst.root)} sem permissão de escrita — nada gravado; "
                                  f"o dono roda: {door_command(fields, key)}", code=4)
        return None
    if have is None:
        return add(brain.inst, key, fields, _door=True)
    return edit(brain.inst, key, diff, _door=True) if diff else None


def parse_pairs(items: list[str] | None) -> dict:
    out = {}
    for it in items or []:
        k, sep, v = it.partition("=")
        if not sep:
            raise util.BrainError(f"use campo=valor (recebi {it!r})", code=1)
        out[k.strip()] = v
    return out


def cli(args, brain) -> None:
    inst, c = brain.inst, args.wcmd
    if c == "list":
        rows = list_sources(inst)
        if args.json:
            print(json.dumps([{**s, "enabled": is_enabled(s)} for s in rows], ensure_ascii=False, indent=2))
            return
        if not rows:
            print(f"nenhuma fonte em {util.relpath(path(inst), inst.root)} — `brain watch add KEY --kind gmail`")
        for s in rows:
            tag = [] if is_enabled(s) else ["desligada"]
            rest = " · ".join(tag + [f"{k}={v}" for k, v in s.items() if k not in ("key", "kind", "enabled")])
            print(f"{s['key']}\t{s.get('kind', '?')}\t{rest}")
    elif c == "since":
        r = since(brain, args.key)
        if args.json:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        else:
            print(f"since={r['since']} · epoch={r['epoch']} · jql=\"{r['jql']}\" · {r['hours']}h · {r['why']}")
    elif c == "docs":
        revs = None
        if args.revs:
            raw = sys.stdin.read() if args.revs == "-" else Path(args.revs).read_text(encoding="utf-8")
            try:
                revs = parse_revs(json.loads(raw))
            except json.JSONDecodeError as e:
                raise util.BrainError(f"entrada não é JSON ({e})", code=2)
        r = docs(brain, revs)
        if args.json:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        elif not r["checked"]:
            print(f"{r['total']} fonte(s) drive-doc — passe os ids ao Drive (uma busca de metadados) e rode "
                  "`brain watch docs --revs <json>`")
            for x in r["sources"]:
                print(f"{x['key']}\t{x['doc'] or '—'}\t{x['last_rev'] or 'nunca lido'}")
        else:
            print(f"{r['total']} fonte(s) drive-doc · ler {len(r['read'])} · inalteradas {r['unchanged']}"
                  f" · sem metadado {len(r['missing'])} · doc inválido {len(r['invalid'])}")
            for x in r["sources"]:
                if x["status"] != "inalterado":
                    print(f"{x['status']}\t{x['key']}\t{x['doc'] or '—'}\t{x.get('rev', '') or '—'}")
    elif c == "folders":
        raw = Path(args.file).read_text(encoding="utf-8") if args.file else sys.stdin.read()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            raise util.BrainError(f"entrada não é JSON ({e})", code=2)
        items = data.get("folders", data.get("files")) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise util.BrainError("esperava uma lista JSON de subpastas [{id, name, modifiedTime?}]", code=2)
        r = plan_folders(brain, args.key, items, args.margin, args.full)
        if args.json:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        else:
            print(f"{r['key']} · desde {r['since'][:16].replace('T', ' ')} (corte {r['cutoff'].replace('T', ' ')}, "
                  f"margem {r['margin']}) · descer {r['descend']} · pular {r['skip']}")
            for x in r["folders"]:
                print(f"{'descer' if x['descend'] else 'pular '}\t{x['id']}\t{x['call_at'] or '—'}\t{x['name']}\t({x['why']})")
    elif c == "add":
        f = {"kind": args.kind, "window": args.window, "note": args.note, **parse_pairs(args.set)}
        check_fields(brain, {k: str(v).strip() for k, v in f.items() if v})
        add(inst, args.key, f)
        print(f"✓ fonte {args.key} adicionada ao watch.toml — o /update passa a puxá-la")
    elif c == "edit":
        f = {"kind": args.kind, "window": args.window, "note": args.note, **parse_pairs(args.set)}
        cur = next((s for s in list_sources(inst) if s.get("key") == args.key), None)
        if cur:
            merged = {**cur, **{k: str(v).strip() for k, v in f.items() if v}}
            for u in args.unset or []:
                merged.pop(u, None)
            check_fields(brain, merged)
        edit(inst, args.key, f, args.unset, args.rename)
        extra = (" · o histórico de pulls fica na key antiga" if args.rename and args.rename != args.key else "")
        print(f"✓ fonte {args.rename or args.key} atualizada{extra}")
    elif c == "remove":
        if remove_source(brain, args.key) == "watch":
            print(f"✓ fonte {args.key} removida do watch.toml — o /update deixa de puxá-la "
                  "(snapshots e ledger ficam; o registro de pulls sai da lista)")
        else:
            print(f"✓ fonte avulsa {args.key} tirada da lista (snapshots e ledger ficam; "
                  "um novo pull a traz de volta)")
