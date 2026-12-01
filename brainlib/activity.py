"""Frases da gaveta Atividade — o que aconteceu, em português, sem linha de comando.

A mesma lista alimenta o painel (view model) e, quando cabe, o log da TUI.
Quem usa o painel lê o resultado: quem fez, quando, e se deu certo.
"""
from __future__ import annotations

import re
from datetime import datetime

from . import util

_VERBS = {
    "action.opened": ("Abri", "Não consegui abrir"),
    "action.closed": ("Fechei", "Não consegui fechar"),
    "action.updated": ("Atualizei", "Não consegui atualizar"),
    "action.dropped": ("Tirei da lista", "Não consegui tirar da lista"),
    "action.reopened": ("Reabri", "Não consegui reabrir"),
    "decision.made": ("Registrei a decisão", "Não consegui registrar a decisão"),
    "proposal.accepted": ("Aceitei a proposta", "Não consegui aceitar a proposta"),
    "proposal.rejected": ("Rejeitei a proposta", "Não consegui rejeitar a proposta"),
    "message.drafted": ("Deixei um rascunho", "Não consegui deixar o rascunho"),
    "message.approved": ("Aprovei a mensagem", "Não consegui aprovar a mensagem"),
    "message.sent": ("Enviei a mensagem", "Não consegui enviar a mensagem"),
    "message.cancelled": ("Cancelei a mensagem", "Não consegui cancelar a mensagem"),
    "focus.approved": ("Aprovei o plano de foco", "Não consegui aprovar o foco"),
    "focus.applied": ("Coloquei o foco na agenda", "Não consegui colocar o foco na agenda"),
    "artifact.added": ("Processei", "Não consegui processar"),
    "connector.failed": ("Não consegui puxar a fonte", "Não consegui puxar a fonte"),
    "connector.pulled": ("Puxei a fonte", "Não consegui puxar a fonte"),
}

_ARGV = (
    (("action", "close"), "Fechei uma ação"),
    (("action", "open"), "Abri uma ação"),
    (("action", "update"), "Atualizei uma ação"),
    (("action", "reopen"), "Reabri uma ação"),
    (("action", "drop"), "Tirei uma ação da lista"),
    (("focus", "approve"), "Aprovei o plano de foco"),
    (("focus", "apply"), "Coloquei o foco na agenda"),
    (("proposal", "accept"), "Aceitei a proposta"),
    (("proposal", "reject"), "Rejeitei a proposta"),
    (("outbox", "approve"), "Aprovei a mensagem"),
    (("outbox", "draft"), "Deixei um rascunho"),
    (("render",), "Atualizei as telas"),
    (("doctor",), "Conferi a saúde"),
    (("ask", "answer"), "Respondi uma pergunta"),
)


def _clean(text: str) -> str:
    """Tira o que parece comando. A frase mostrada não começa com `brain` nem carrega `--`."""
    s = re.sub(r"--\S*", "", str(text or ""))
    s = re.sub(r"(?i)\b(?:\./)?brain\b", "", s)
    s = re.sub(r"(?i)\bdocker\b\s+\S+", "", s)
    s = re.sub(r"\s+", " ", s).strip(" «»-—")
    return s


def _who(ev: dict) -> str:
    by = str(ev.get("by") or "")
    actor = str(ev.get("actor") or "")
    kind = str(ev.get("type") or "")
    eid = str(ev.get("id") or "")
    if kind == "run.completed" or eid == "nightly" or "nightly" in actor:
        return "a rotina diária"
    if by == "owner" or actor == "owner":
        return "você"
    if by == "agent" or actor == "agent":
        return "o agente"
    if by == "system" or actor == "system":
        return "a rotina diária"
    return "o agente"


def _when(ts: str, now: datetime) -> str:
    try:
        dt = util.parse_dt(ts)
    except (TypeError, ValueError):
        return "agora"
    if dt.tzinfo is not None and now.tzinfo is None:
        now = now.astimezone(dt.tzinfo)
    elif dt.tzinfo is None and now.tzinfo is not None:
        dt = dt.replace(tzinfo=now.tzinfo)
    delta = (now - dt).total_seconds()
    if delta < 90:
        return "agora"
    if delta < 3600:
        return f"há {max(1, int(delta // 60))} min"
    if delta < 36 * 3600:
        return dt.strftime("%H:%M")
    return dt.strftime("%d/%m")


def _quote(title: str) -> str:
    title = _clean(title)
    return f"«{title}»" if title else ""


def _lookup_title(brain, ev: dict) -> str:
    data = ev.get("data") or {}
    if isinstance(data, dict) and data.get("title"):
        return str(data["title"])
    eid = str(ev.get("id") or "")
    st = brain.state
    for name in ("actions", "decisions", "messages", "artifacts", "opportunities", "processes", "questions"):
        coll = getattr(st, name, None)
        if isinstance(coll, dict) and eid in coll:
            obj = coll[eid]
            title = getattr(obj, "title", None) or getattr(obj, "text", None) or getattr(obj, "summary", None)
            if title:
                return str(title)
    return ""


def format_event(ev: dict, brain, now: datetime | None = None) -> dict | None:
    """Uma linha da gaveta, ou None se o evento não interessa a quem usa o painel."""
    kind = str(ev.get("type") or "")
    if kind not in _VERBS and kind != "run.completed":
        return None
    now = now or util.now()
    who = _who(ev)
    when = _when(str(ev.get("ts") or ""), now)
    title = _lookup_title(brain, ev)
    quoted = _quote(title)
    ok = True
    if kind == "run.completed":
        data = ev.get("data") or {}
        ok = bool(data.get("ok", True)) if isinstance(data, dict) else True
        verb = "A rotina diária terminou" if ok else "A rotina diária não terminou"
        text = f"{verb} ({who}, {when})"
    elif kind == "connector.failed":
        ok = False
        name = _clean(str(ev.get("id") or "a fonte")) or "a fonte"
        text = f"Não consegui puxar a fonte {name}: o acesso falhou ({who}, {when})"
    elif kind == "connector.pulled":
        name = _clean(str(ev.get("id") or "a fonte")) or "a fonte"
        text = f"Puxei a fonte {name} ({who}, {when})"
    else:
        verb = _VERBS[kind][0]
        if quoted and kind not in ("focus.approved", "focus.applied", "message.approved", "message.sent",
                                    "message.cancelled", "proposal.accepted", "proposal.rejected"):
            text = f"{verb} {quoted} ({who}, {when})"
        elif quoted and kind.startswith("message."):
            text = f"{verb} {quoted} ({who}, {when})"
        else:
            text = f"{verb} {quoted} ({who}, {when})".replace("  ", " ")
    text = _clean(text)
    if text.lower().startswith("brain ") or "--" in text:
        text = re.sub(r"--\S*", "", text)
        text = re.sub(r"(?i)^brain\s+", "", text).strip()
    undo = ""
    eid = str(ev.get("id") or "")
    if kind == "action.closed" and eid:
        act = brain.state.actions.get(eid)
        if act is not None and not getattr(act, "open", True):
            undo = "reopen"
    return {
        "id": f"{ev.get('seq', '')}:{kind}:{eid}",
        "text": text,
        "who": who,
        "when": when,
        "ok": ok,
        "undo": undo,
        "target": eid if undo else "",
    }


def recent(brain, limit: int = 40, now: datetime | None = None) -> list[dict]:
    """Do mais novo para o mais antigo. Falha de leitura vira lista vazia — a gaveta não derruba o render."""
    try:
        events = list(brain.state.events)
    except Exception:  # noqa: BLE001 — a gaveta é derivada; o painel abre mesmo assim
        return []
    now = now or util.now()
    out: list[dict] = []
    for ev in reversed(events):
        try:
            row = format_event(ev, brain, now)
        except Exception:  # noqa: BLE001 — um evento estranho não esvazia a gaveta
            continue
        if row is None:
            continue
        out.append(row)
        if len(out) >= limit:
            break
    return out


def sentence_for_argv(args: list[str], *, ok: bool = True) -> str:
    """Frase para um comando que acabou de rodar (TUI e ponte). Sem a linha técnica."""
    if not args:
        return ""
    head = tuple(a for a in args[:2] if not str(a).startswith("-"))
    phrase = ""
    for key, label in _ARGV:
        if tuple(head[:len(key)]) == key:
            phrase = label
            break
    if not phrase:
        phrase = "Fiz uma alteração" if ok else "Não consegui concluir"
    elif not ok:
        phrase = "Não consegui: " + phrase[0].lower() + phrase[1:]
    text = _clean(f"{phrase} (você, agora)")
    if text.lower().startswith("brain ") or "--" in text:
        return "Fiz uma alteração (você, agora)" if ok else "Não consegui concluir (você, agora)"
    return text
