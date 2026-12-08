"""`brain oppdrive` — porta das pastas de oportunidade no Google Drive.

Quem escreve no Drive é o agente, pelas ferramentas MCP do Drive/Docs; este módulo só contabiliza: diz o que falta
(pasta, one-pager), monta o rascunho inicial a partir do ledger e grava no ledger o que o agente criou ou sugeriu.
Regras da porta (AGENTS.md): só dentro de `[oppdrive].root`; cria pasta e one-pager uma vez. O one-pager tem duas
metades (`brainlib/onepager.py`): o **Resumo** (tabelas) é do cérebro — o agente reescreve sozinho, só pelos intervalos
nomeados `brain:*`, e divergência com o que alguém escreveu ali vira pergunta; o **Detalhamento** é de quem edita no
Drive — o agente só deixa SUGESTÕES (Docs `writeMode=SUGGEST`). Dentro da pasta da OPP há ainda uma subpasta "Fontes"
com cópia dos DOCUMENTOS (RAW `documents/`) que sustentam a oportunidade — reunião, Slack, nota e conector nunca sobem
(só dia + participantes no Resumo): o CLI recusa registrar qualquer outra coisa. Nunca move nem compartilha.
Renomear e apagar só no **fecho**, com o ok do dono por oportunidade (`oppdrive close --approval`): entregue ganha
"[Done] " na frente do nome da pasta e do one-pager; descartada vai para a lixeira do Drive (pasta inteira, recuperável).
Nunca no noturno. A outra renomeação é acompanhar o título da OPP no Brain (`rename_items` → `oppdrive renamed`):
manter o que o cérebro criou, sem gate, mas só na sessão interativa (a ferramenta é a do fecho); o headless só lista.
"""
from __future__ import annotations

import fnmatch
import json
import mimetypes
from pathlib import Path

from . import ask, gates, onepager, rawsort, schema, util, watch
from .cli import _common, _fact_opts, _out
from .core import Brain

SKIP_STATUS = {"descartada"}
TITLE_MAX = 120
SOURCES_TITLE = "Fontes"            # subpasta de cada OPP com cópia dos documentos-fonte
TEXT_EXT = {".md", ".txt", ".csv", ".json", ".html", ".htm"}
MAX_UPLOAD_KB = 2048


def root(b: Brain) -> str:
    cfg = b.inst.cfg.get("oppdrive") or {}
    onepager.use_brand(cfg.get("brand"))
    if not cfg.get("enabled"):
        raise util.BrainError("porta oppdrive desligada — [oppdrive].enabled = true no config/brain.toml", code=4)
    rid = watch.drive_doc_id(cfg.get("root", ""))
    if not rid:
        raise util.BrainError("[oppdrive].root vazio ou inválido — id (ou URL) da pasta Oportunidades no Drive", code=4)
    return rid


SOURCE_KEY = watch.DOOR_ROOT_KEY


def folder_title(o) -> str:
    return f"{o.id}: {o.title}"[:TITLE_MAX]


def onepager_title(o) -> str:
    return f"One-pager — {folder_title(o)}"


def _expected_name(o, d) -> str:
    """Nome que pasta/one-pager devem ter no Drive: o título atual da OPP (com o `[Done] ` do fecho, se já aplicado)."""
    base = folder_title(o) if d.kind == "pasta" else onepager_title(o)
    done = d.closed == "rename" or (d.title or "").startswith(schema.DONE_PREFIX)
    return schema.DONE_PREFIX + base if done else base


def rename_items(o) -> list[dict]:
    """Pasta e one-pager cujo nome registrado não acompanha mais o título da OPP (`opportunity update --title`).
    Renomear para o título do próprio Brain é manter o que o cérebro criou (como o Resumo) — sem gate, mas só na sessão
    interativa: a ferramenta que renomeia é a do fecho (`[oppdrive].close_tools`); o headless só lista.
    Descartada não renomeia (a pasta vai para a lixeira no fecho)."""
    if o.status in SKIP_STATUS:
        return []
    out = []
    for kind in ("pasta", "one-pager"):
        d = next(iter(_drive_docs(o, kind)), None)
        if d is None or d.closed == "trash":
            continue
        name = _expected_name(o, d)
        if (d.title or "") != name:
            out.append({"kind": kind, "fileId": d.ref, "from": d.title or "", "name": name, "body": {"name": name}})
    return out


def _drive_docs(o, kind: str) -> list:
    return [d for d in o.docs if d.kind == kind and watch.drive_doc_id(d.ref)]


def source_files(b: Brain, o) -> dict:
    """O que sustenta a OPP (origem + evidências), separado pelo que pode subir para a pasta Fontes e o que só se menciona.
    Sobem só documentos (RAW `documents/`); reunião (dia + participantes), Slack, nota e conector ficam como menção —
    transcrição pode expor gente. O próprio one-pager relido pelo /update também não é fonte."""
    done, up, mention = onepager.uploaded(b, o), [], []
    skip = [str(x).lower() for x in (b.inst.cfg.get("oppdrive") or {}).get("sources_skip", [])]   # nomes que nunca sobem
    vault_raw = b.inst.vault / "RAW"
    for path in dict.fromkeys(p for p in [o.source, *o.evidence] if p and p != "chat"):
        a = b.state.artifacts.get(path.split("#")[0])
        local = rawsort.resolve(b.inst, a.raw) if a and a.raw else None
        parts = local.relative_to(vault_raw).parts if local and vault_raw in local.parents else ()
        eligible = (len(parts) >= 4 and parts[2] == "documents" and a.kind not in onepager.MEETING
                    and a.link != o.id and "one-pager" not in local.name.lower()
                    and not any(fnmatch.fnmatch(local.name.lower(), g) for g in skip))
        if not eligible:
            mention.append({"artifact": path, "label": onepager.source_line(b, o, path)})
            continue
        kb = round(local.stat().st_size / 1024)
        mime = mimetypes.guess_type(local.name)[0] or "application/octet-stream"
        up.append({"artifact": a.id, "raw": "RAW/" + "/".join(parts), "name": local.name, "local": str(local), "kb": kb,
                   "mime": mime, "text": local.suffix.lower() in TEXT_EXT, "uploaded": local.name in done,
                   "too_big": kb > MAX_UPLOAD_KB})
    return {"upload": up, "mention": mention}


def entry(b: Brain, o) -> dict:
    folder, onepager_ = _drive_docs(o, "pasta"), _drive_docs(o, "one-pager")
    fontes = _drive_docs(o, "fontes")
    related = [d for d in o.docs if d.kind not in onepager.NO_LINK_KINDS]
    src = source_files(b, o)
    pend = [x for x in src["upload"] if not x["uploaded"] and not x["too_big"]]
    todo = ([] if folder else ["pasta"]) + ([] if onepager_ else ["one-pager"]) \
        + (["fontes"] if pend and not fontes else [])
    return {"id": o.id, "title": o.title, "status": o.status, "folder_title": folder_title(o),
            "folder": folder[0].ref if folder else None, "onepager": onepager_[0].ref if onepager_ else None,
            "sources_folder": fontes[0].ref if fontes else None, "sources_title": SOURCES_TITLE,
            "upload": pend if folder else [], "too_big": [x for x in src["upload"] if x["too_big"] and not x["uploaded"]],
            "mention": src["mention"],
            "related": [{"ref": d.ref, "kind": d.kind, "title": d.title,
                         "in_onepager": any(d.ref in s["what"] for od in onepager_ for s in od.suggestions)
                         or any(d.ref in od.synced.get("arquivos", "") for od in onepager_)}
                        for d in related],
            "template": ("novo" if onepager_[0].synced else "antigo") if onepager_ else None,
            "upgrade": missing_keys(onepager_[0]) if onepager_ else [],
            "rename": rename_items(o), "todo": todo}


def status(b: Brain, only: str | None = None) -> list[dict]:
    opps = b.state.opportunities
    if only:
        if only not in opps:
            raise util.BrainError(f"oportunidade {only} não existe", code=3)
        return [entry(b, opps[only])]
    return [entry(b, o) for o in opps.values() if o.status not in SKIP_STATUS]


def _doc(b: Brain, oid: str):
    o = b.state.opportunities.get(oid)
    if o is None:
        raise util.BrainError(f"oportunidade {oid} não existe", code=3)
    d = next((d for d in _drive_docs(o, "one-pager")), None)
    return o, d


def onepager_md(b: Brain, oid: str, detail: str | None = None) -> str:
    """Prévia do one-pager em Markdown (tabelas GFM) — o mesmo conteúdo que o `build` escreve no Docs."""
    if oid not in b.state.opportunities:
        raise util.BrainError(f"oportunidade {oid} não existe", code=3)
    title, f = onepager.fields(b, oid)
    return onepager.markdown(title, oid, f, onepager.expand_detail(b, detail) if detail else detail,
                             onepager.links(b, oid, f))


def _read(path: str | None) -> str | None:
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        raise util.BrainError(f"{path} não existe", code=3)
    return p.read_text(encoding="utf-8")


def _write_plan(out: str, plan: dict) -> None:
    Path(out).write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")


LINKS_KEY = "_links"


def _with_links(f: dict, lk: dict) -> dict:
    """O que o cérebro registra de um Resumo escrito: os campos + os links (para saber quando um link novo aparece)."""
    return {**f, LINKS_KEY: json.dumps(lk, ensure_ascii=False, sort_keys=True)}


def build(b: Brain, oid: str, detail: str, end: int, force: bool = False) -> dict:
    o, d = _doc(b, oid)
    if d is None:
        raise util.BrainError(f"{oid} sem one-pager registrado — crie o Doc vazio na pasta e `oppdrive record --onepager`", code=4)
    if d.synced and not force:
        raise util.BrainError(f"{oid} já está no template novo: o Detalhamento é de quem edita — use `oppdrive sync` "
                              "(Resumo) ou sugestões; reescrever tudo só com --force, por pedido do dono", code=4)
    if not detail.strip():
        raise util.BrainError("Detalhamento vazio — todo one-pager criado pelo agente traz um", code=4)
    title, f = onepager.fields(b, oid)
    lk = onepager.links(b, oid, f)
    detail = onepager.expand_detail(b, detail)              # todo ID vira `ID: Título` (OPP com one-pager, link)
    return {"id": oid, "documentId": d.ref, "mode": "build", "fields": _with_links(f, lk), "links": lk,
            "writeControl": {"writeMode": "EDIT"}, "requests": onepager.build_requests(title, oid, f, detail, end, lk)}


def restyle(b: Brain, oid: str, doc_json: str) -> dict:
    o, d = _doc(b, oid)
    if d is None or not d.synced:
        raise util.BrainError(f"{oid} sem one-pager no template novo — `oppdrive build` já sai no padrão", code=4)
    doc = json.loads(doc_json)
    got = doc.get("content", doc).get("documentId")
    if got and got != d.ref:
        raise util.BrainError(f"o JSON é do doc {got}, não do one-pager da {oid} ({d.ref})", code=4)
    try:
        reqs = onepager.restyle_requests(doc)
    except ValueError as e:
        raise util.BrainError(f"{oid}: {e} — nada a aplicar", code=4)
    return {"id": oid, "documentId": d.ref, "mode": "restyle", "fields": d.synced,
            "writeControl": {"writeMode": "EDIT"}, "requests": reqs}


def missing_keys(d) -> list[str]:
    """Campos do Resumo que o template atual tem e este doc (já no template novo) ainda não: sem o intervalo nomeado,
    `replaceNamedRangeContent` falharia — quem traz o doc para o template atual é o `oppdrive upgrade`."""
    return [k for k in onepager.KEYS if k not in d.synced] if d is not None and d.synced else []


def upgrade(b: Brain, oid: str, doc_json: str) -> dict:
    o, d = _doc(b, oid)
    if d is None or not d.synced:
        raise util.BrainError(f"{oid} sem one-pager no template novo — `oppdrive build` já sai no template atual", code=4)
    doc = json.loads(doc_json)
    got = doc.get("content", doc).get("documentId")
    if got and got != d.ref:
        raise util.BrainError(f"o JSON é do doc {got}, não do one-pager da {oid} ({d.ref})", code=4)
    missing = missing_keys(d)
    _, f = onepager.fields(b, oid)
    lk = onepager.links(b, oid, f)
    try:
        reqs, done = onepager.upgrade_requests(doc, f, missing, lk)
    except ValueError as e:
        raise util.BrainError(f"{oid}: {e} — nada a aplicar", code=4)
    # registra só o que estes pedidos escrevem; o resto do Resumo segue com o que já estava (o `sync` cuida dele)
    return {"id": oid, "documentId": d.ref, "mode": "upgrade", "missing": missing, "writes": done,
            # + os links: o que estes pedidos linkam (OPP citada na linha nova) já sai escrito — sem isso o `sync` seguinte
            # acusava `links` com zero pedidos
            "fields": _with_links({**{k: v for k, v in d.synced.items() if k != LINKS_KEY}, **{k: f[k] for k in done}}, lk),
            "writeControl": {"writeMode": "EDIT"}, "requests": reqs}


def sync(b: Brain, oid: str, snapshot: str | None, force: bool = False, source: str = "") -> dict:
    o, d = _doc(b, oid)
    if d is None:
        raise util.BrainError(f"{oid} sem one-pager registrado", code=4)
    _, f = onepager.fields(b, oid)
    lk = onepager.links(b, oid, f)
    doc = onepager.parse_markdown(snapshot) if snapshot is not None else None
    cmp = onepager.compare(f, d.synced or None, doc)
    if cmp["state"] == "ok" and json.loads((d.synced or {}).get(LINKS_KEY) or "{}") != lk:
        cmp = {**cmp, "state": "desatualizado", "changed": ["links"]}     # link novo (OPP citada ganhou one-pager, fonte subiu)
    plan = {"id": oid, "documentId": d.ref, "mode": "sync", **cmp, "fields": _with_links(f, lk), "links": lk,
            "writeControl": {"writeMode": "EDIT"}}
    if cmp["state"] == "template-antigo":
        plan["requests"] = []
        plan["hint"] = "one-pager no template antigo: `oppdrive build` (confira antes que ninguém escreveu nele)"
        return plan
    if cmp["state"] in ("divergente", "resumo-ausente") and not force:
        if cmp["state"] == "divergente":
            diff = "; ".join(f"{onepager.LABEL[k]}: doc diz {onepager.norm(doc[k])!r}, Brain diz {onepager.norm(f[k])!r}"
                             for k in cmp["divergent"])
            text = f"O Resumo do one-pager da {oid} foi editado e diverge do Brain — {diff}. Qual vale?"
        else:
            text = f"O Resumo (tabelas) sumiu do one-pager da {oid}. Como seguimos?"
        opts = (["o Brain vale: reescrever o Resumo", "o doc vale: corrigir o Brain"] if cmp["state"] == "divergente"
                else ["deixar o doc sem Resumo", "reescrever o doc inteiro a partir do Brain (o Detalhamento atual se perde)"])
        _, qid, _ = ask.add(b, text, opts, [oid, d.ref], "confirmacao", source=source or f"drive:{d.ref}")
        plan.update(requests=[], ask=qid)
        return plan
    missing = missing_keys(d)
    keys = [k for k in (onepager.KEYS if force else cmp["changed"]) if k not in missing]
    plan["requests"] = onepager.sync_requests(f, keys)
    plan["changed"] = [k for k in plan["changed"] if k not in missing]
    if missing:
        plan["missing"] = missing
        plan["hint"] = f"o doc ainda não tem {', '.join(missing)}: `oppdrive upgrade {oid} --doc-json …` (read_doc)"
        if not plan["changed"] and plan["state"] == "desatualizado":
            plan["state"] = "ok"
    return plan


def links_plan(b: Brain, oid: str, doc_json: str) -> dict:
    """Pedidos de link do Resumo de um doc já escrito: roda DEPOIS do `update_doc` do build/sync, com o `read_doc` novo."""
    o, d = _doc(b, oid)
    if d is None or not d.synced:
        raise util.BrainError(f"{oid} sem one-pager no template novo", code=4)
    doc = json.loads(doc_json)
    got = doc.get("content", doc).get("documentId")
    if got and got != d.ref:
        raise util.BrainError(f"o JSON é do doc {got}, não do one-pager da {oid} ({d.ref})", code=4)
    _, f = onepager.fields(b, oid)
    lk = onepager.links(b, oid, f)
    return {"id": oid, "documentId": d.ref, "mode": "links", "fields": _with_links(f, lk), "links": lk,
            "writeControl": {"writeMode": "EDIT"}, "requests": onepager.link_requests(doc, lk)}


def _close_items(b: Brain, o) -> list[dict]:
    """O que o fecho mexe no Drive: entregue → renomeia pasta e one-pager com [Done]; descartada → pasta na lixeira (ou o
    one-pager, se não há pasta). Cada item traz o corpo do `files.update` da API do Drive (v3)."""
    action = schema.CLOSE_ACTIONS.get(o.status)
    folder, doc = next(iter(_drive_docs(o, "pasta")), None), next(iter(_drive_docs(o, "one-pager")), None)
    out = []
    if action == "rename":
        for d, name in ((folder, folder_title(o)), (doc, f"One-pager — {folder_title(o)}")):
            if d is not None:
                out.append({"kind": d.kind, "fileId": d.ref, "action": action, "approved": d.close_approved == action,
                            "done": d.closed == action, "name": schema.DONE_PREFIX + name,
                            "body": {"name": schema.DONE_PREFIX + name}})
    elif action == "trash":
        d = folder or doc
        if d is not None:
            out.append({"kind": d.kind, "fileId": d.ref, "action": action, "approved": d.close_approved == action,
                        "done": d.closed == action, "body": {"trashed": True}})
    return out


def close_plan(b: Brain, oid: str) -> dict:
    o = b.state.opportunities.get(oid)
    if o is None:
        raise util.BrainError(f"oportunidade {oid} não existe", code=3)
    action = schema.CLOSE_ACTIONS.get(o.status)
    if action is None:
        raise util.BrainError(f"{oid} está {o.status}: o fecho no Drive serve só para entregue (renomeia com "
                              f"{schema.DONE_PREFIX.strip()!r}) ou descartada (vai para a lixeira)", code=4)
    items = _close_items(b, o)
    return {"id": oid, "title": o.title, "status": o.status, "action": action,
            "items": [i for i in items if not i["done"]], "done": [i for i in items if i["done"]],
            "hint": ("renomeie pelo files.update do Drive (body.name): se o nome atual for outro, ponha o prefixo nele; "
                     if action == "rename" else "mande para a lixeira pelo files.update do Drive (body.trashed = true): "
                     "a pasta leva o one-pager e Fontes junto, recuperável por um mês; ")
                    + "depois `oppdrive closed <OPP> --file <id> --action " + action + "`"}


def close_pending(b: Brain) -> list[dict]:
    """Entregues e descartadas com algo ainda a fechar no Drive (o recibo do /update lista; quem aprova é o dono)."""
    rows = []
    for o in b.state.opportunities.values():
        if o.status in schema.CLOSE_ACTIONS:
            items = [i for i in _close_items(b, o) if not i["done"]]
            if items:
                rows.append({"id": o.id, "title": o.title, "status": o.status, "action": items[0]["action"],
                             "approved": all(i["approved"] for i in items), "files": [i["fileId"] for i in items]})
    return sorted(rows, key=lambda r: r["id"])


def cmd(args, b: Brain) -> None:
    c = args.odcmd
    if c == "status":
        rid = root(b)
        rows = status(b, args.id)
        if args.pending:
            rows = [r for r in rows if r["todo"] or r["upload"] or r["rename"] or r["upgrade"]
                    or any(not x["in_onepager"] for x in r["related"])]
        if args.json:
            print(json.dumps({"root": rid, "opportunities": rows}, ensure_ascii=False, indent=2))
            return
        print(f"raiz: {rid}")
        for r in rows:
            todo = ("falta " + " + ".join(r["todo"])) if r["todo"] else "pasta e one-pager ok"
            loose = sum(1 for x in r["related"] if not x["in_onepager"])
            print(f"{r['id']} · {todo}" + (f" · {loose} arquivo(s) a sugerir no one-pager" if loose else "")
                  + (f" · {len(r['upload'])} documento(s) a subir para Fontes" if r["upload"] else "")
                  + (f" · {len(r['rename'])} a renomear (título mudou)" if r["rename"] else "")
                  + (f" · Resumo sem {', '.join(r['upgrade'])} (`oppdrive upgrade`)" if r["upgrade"] else "")
                  + f" · {r['folder_title']}")
        if not rows:
            print("nada pendente")
    elif c == "onepager":
        text = onepager_md(b, args.id, _read(args.detail))
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
            print(f"✓ prévia em {args.out}")
        else:
            print(text, end="")
    elif c == "build":
        root(b)
        plan = build(b, args.id, _read(args.detail) or "", args.end, args.force)
        _write_plan(args.out, plan)
        print(f"✓ {args.id} · {len(plan['requests'])} pedidos em {args.out} — update_doc(documentId={plan['documentId']}, "
              "requests, writeControl EDIT); depois `oppdrive synced --plan`")
    elif c == "restyle":
        root(b)
        plan = restyle(b, args.id, _read(args.doc_json) or "{}")
        _write_plan(args.out, plan)
        print(f"✓ {args.id} · {len(plan['requests'])} pedidos de estilo em {args.out} — update_doc (EDIT); depois `oppdrive synced --plan`")
    elif c == "sync":
        root(b)
        plan = sync(b, args.id, _read(args.snapshot), args.force, args.source or "")
        _write_plan(args.out, plan) if args.out else None
        if args.json:
            print(json.dumps({k: v for k, v in plan.items() if k != "requests"} | {"n_requests": len(plan["requests"])},
                             ensure_ascii=False, indent=2))
            return
        msg = {"ok": "Resumo em dia — nada a escrever" + (f" ({plan['hint']})" if plan.get("missing") else ""),
               "desatualizado": (f"{len(plan['requests'])} pedido(s) em {args.out}: " if args.out else
                                 "rode de novo com --out para gerar os pedidos: ") + ", ".join(plan["changed"]),
               "template-antigo": plan.get("hint", ""),
               "divergente": f"diverge em {', '.join(plan['divergent'])} — nada escrito; pergunta {plan.get('ask')}",
               "resumo-ausente": f"Resumo não encontrado no doc — nada escrito; pergunta {plan.get('ask')}"}[plan["state"]]
        if args.force and plan["requests"]:
            msg = f"--force: {len(plan['requests'])} pedido(s) em {args.out}"
        print(f"{args.id} · {plan['state']} · {msg}")
    elif c == "upgrade":
        root(b)
        plan = upgrade(b, args.id, _read(args.doc_json) or "{}")
        _write_plan(args.out, plan)
        print(f"✓ {args.id} · {len(plan['requests'])} pedidos em {args.out} ({', '.join(plan['writes']) or 'nada a acrescentar'})"
              + (" — update_doc (EDIT); depois `oppdrive synced --plan`" if plan["requests"] else ""))
    elif c == "links":
        root(b)
        plan = links_plan(b, args.id, _read(args.doc_json) or "{}")
        _write_plan(args.out, plan)
        print(f"✓ {args.id} · {len(plan['requests'])} link(s) em {args.out}"
              + (" — update_doc (EDIT); depois `oppdrive synced --plan`" if plan["requests"] else " — nada a linkar"))
    elif c == "synced":
        root(b)
        plan = json.loads(_read(args.plan) or "{}")
        o, d = _doc(b, args.id)
        if d is None or plan.get("id") != args.id or plan.get("documentId") != d.ref or \
                not (plan.get("requests") or plan.get("mode") == "links"):
            raise util.BrainError(f"plano não é do one-pager da {args.id} (ou não tinha pedidos) — nada gravado", code=4)
        args.source = args.source or f"drive:{d.ref}"
        ev = b.record_one(_common({"type": "doc.synced", "data": {"target": args.id, "ref": d.ref, "fields": plan["fields"],
                                                                  "mode": plan["mode"]}}, args))
        _out(args, ev, f"✓ {args.id} · Resumo registrado ({plan['mode']}) no one-pager {d.ref}")
    elif c == "record":
        rid = root(b)
        o = b.state.opportunities.get(args.id)
        if o is None:
            raise util.BrainError(f"oportunidade {args.id} não existe", code=3)
        if args.folder:
            if watch.drive_doc_id(args.parent or "") != rid:
                raise util.BrainError(f"a pasta precisa estar direto na raiz [oppdrive].root ({rid}); --parent "
                                      f"{args.parent!r} — nada gravado", code=4)
            ref, kind, title = watch.drive_doc_id(args.folder), "pasta", folder_title(o)
        elif args.sources_folder:
            e = entry(b, o)
            if not e["folder"] or watch.drive_doc_id(args.parent or "") != e["folder"]:
                raise util.BrainError(f"a pasta {SOURCES_TITLE} precisa estar na pasta da {args.id} ({e['folder'] or 'sem pasta'}); "
                                      f"--parent {args.parent!r} — nada gravado", code=4)
            if e["sources_folder"]:
                raise util.BrainError(f"{args.id} já tem pasta {SOURCES_TITLE} ({e['sources_folder']}): a porta cria uma vez só", code=4)
            ref, kind, title = watch.drive_doc_id(args.sources_folder), "fontes", SOURCES_TITLE
        elif args.source_file:
            e = entry(b, o)
            if not e["sources_folder"] or watch.drive_doc_id(args.parent or "") != e["sources_folder"]:
                raise util.BrainError(f"o arquivo precisa estar na pasta {SOURCES_TITLE} da {args.id} "
                                      f"({e['sources_folder'] or 'sem pasta'}); --parent {args.parent!r} — nada gravado", code=4)
            cand = next((x for x in source_files(b, o)["upload"] if args.raw in (x["raw"], x["name"]) and not x["too_big"]), None)
            if cand is None:
                raise util.BrainError(f"{args.raw!r} não é um documento-fonte desta {args.id}: só sobe documento (RAW documents/) "
                                      "ligado à OPP — reunião, Slack e nota nunca sobem; nada gravado", code=4)
            if cand["uploaded"]:
                raise util.BrainError(f"{cand['name']} já foi para {SOURCES_TITLE}", code=4)
            ref, kind, title = watch.drive_doc_id(args.source_file), "fonte", cand["name"]
            args.source = args.source or cand["raw"]
        else:
            e = entry(b, o)
            if not e["folder"] or watch.drive_doc_id(args.parent or "") != e["folder"]:
                raise util.BrainError(f"o one-pager precisa estar na pasta da {args.id} ({e['folder'] or 'sem pasta'}); "
                                      f"--parent {args.parent!r} — nada gravado", code=4)
            if e["onepager"]:
                raise util.BrainError(f"{args.id} já tem one-pager ({e['onepager']}): a porta cria uma vez só; "
                                      "mudanças viram sugestão (`oppdrive suggested`)", code=4)
            ref, kind, title = watch.drive_doc_id(args.onepager), "one-pager", onepager_title(o)
        if not ref:
            raise util.BrainError("id/URL do Drive inválido", code=4)
        # a fonte do watch faz parte do record: confere ANTES de gravar o evento (nada de one-pager sem vigia)
        wkey = SOURCE_KEY if kind == "pasta" else watch.playbook_key(o.id, kind) if kind == "one-pager" else None
        wcmd = ""
        if wkey:
            wdoc = ref if kind == "one-pager" else None
            wcmd = watch.door_command(watch.door_fields(b, wkey, doc=wdoc), wkey)
            try:
                watch.door_source(b, wkey, doc=wdoc, check_only=True)
            except util.BrainError as e:
                raise util.BrainError(f"{o.id} · {kind} {ref}: nada gravado — a fonte {wkey} não cabe no watch.toml ({e}); "
                                      f"o dono corrige e roda: {wcmd} (depois, `oppdrive record` de novo)", code=4) from e
        data = {"target": o.id, "kind": kind, "ref": ref, "title": title, "watch": True if kind == "one-pager" else None}
        args.source = args.source or f"drive:{ref}"
        ev = b.record_one(_common({"type": "doc.linked", "data": data}, args))
        extra = ""
        if wkey:
            try:
                src = watch.door_source(b, wkey)
            except (util.BrainError, OSError) as e:      # raro (a checagem passou): diga ao dono como completar
                raise util.BrainError(f"{o.id} · {kind} {ref} registrado, mas a fonte {wkey} não entrou no watch.toml "
                                      f"({e}) — o dono roda: {wcmd}", code=4) from e
            if kind == "pasta" and src:
                extra = f"\n  ↳ fonte {SOURCE_KEY} no watch.toml: o /update desce nas pastas de oportunidade"
            if kind == "one-pager":
                have = next((x for x in watch.list_sources(b.inst) if x.get("key") == wkey), {})
                extra = (f"\n  ↳ fonte {wkey} no watch.toml está desligada pelo dono: o /update não relê o doc"
                         if have.get("enabled") is False else
                         f"\n  ↳ fonte {wkey} no watch.toml: o /update relê quando o doc mudar")
        _out(args, ev, f"✓ {o.id} · {kind} {ref}{extra}")
    elif c == "renamed":
        root(b)
        if util.is_nightly() or util.is_agent():
            raise util.BrainError("oppdrive renamed: renomear no Drive é da sessão interativa (a ferramenta está em "
                                  "[oppdrive].close_tools) — o headless só lista `a renomear`", code=4)
        o = b.state.opportunities.get(args.id)
        if o is None:
            raise util.BrainError(f"oportunidade {args.id} não existe", code=3)
        ref = watch.drive_doc_id(args.file)
        item = next((i for i in rename_items(o) if i["fileId"] == ref), None)
        if item is None:
            raise util.BrainError(f"{args.file!r} não é pasta nem one-pager a renomear da {args.id} "
                                  f"(`oppdrive status {args.id}`) — nada gravado", code=4)
        if args.name and args.name != item["name"]:
            raise util.BrainError(f"o nome tem de acompanhar o título da OPP no Brain: {item['name']!r} "
                                  f"(recebi {args.name!r}) — nada gravado", code=4)
        d = next(d for d in o.docs if d.ref == ref)
        args.source = args.source or f"drive:{ref}"
        data = {"target": o.id, "kind": d.kind, "ref": ref, "title": item["name"], "watch": d.watch or None,
                "renamed_from": item["from"] or "(sem nome)"}
        ev = b.record_one(_common({"type": "doc.linked", "data": data}, args))
        _out(args, ev, f"✓ {o.id} · {d.kind} {ref} renomeado para {item['name']!r}")
    elif c == "close":
        root(b)
        if not args.id:
            rows = close_pending(b)
            if args.json:
                print(json.dumps(rows, ensure_ascii=False, indent=2))
                return
            for r in rows:
                what = "renomear com [Done]" if r["action"] == "rename" else "mandar para a lixeira"
                print(f"{r['id']} · {r['status']} · {what} · {len(r['files'])} item(ns)"
                      + (" · aprovado, falta fazer no Drive" if r["approved"] else " · aguarda o ok do dono") + f" · {r['title']}")
            if not rows:
                print("nada a fechar no Drive")
            return
        plan = close_plan(b, args.id)
        if not plan["items"]:
            print(f"{args.id} · nada a fechar no Drive" + (" (já feito)" if plan["done"] else " (sem pasta nem one-pager)"))
            return
        if not (args.approval or "").strip():
            if args.json:
                print(json.dumps(plan, ensure_ascii=False, indent=2))
            else:
                print(f"Proposta ({args.id} · {plan['status']}):")
                for i in plan["items"]:
                    print(f"  {i['kind']} {i['fileId']} → " + (f"nome {i['name']!r}" if plan["action"] == "rename" else "lixeira"))
            raise util.BrainError(f"fechar {args.id} no Drive ({plan['action']}): exige --approval com a resposta literal do dono, "
                                  "por oportunidade", code=4)
        approval, _ = gates.verify_approval(args.approval, what=f"oppdrive close {args.id}")
        args.by, args.prov = "owner", args.prov or "declarado"
        args.source = args.source or "chat"
        todo = [_common({"type": "doc.close_approved", "id": args.id,
                         "data": {"target": args.id, "ref": i["fileId"], "action": plan["action"], "approval": approval}},
                        args) for i in plan["items"] if not i["approved"]]
        evs = b.record(todo) if todo else []
        plan = close_plan(b, args.id)
        if args.out:
            _write_plan(args.out, plan)
        if args.json:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return
        print(f"✓ {args.id} · {plan['action']} aprovado (\"{approval}\") · {len(evs)} item(ns) — {plan['hint']}")
        for i in plan["items"]:
            print(f"  {i['kind']} {i['fileId']} · files.update body {json.dumps(i['body'], ensure_ascii=False)}")
    elif c == "closed":
        root(b)
        plan = close_plan(b, args.id)
        ref = watch.drive_doc_id(args.file)
        item = next((i for i in plan["items"] if i["fileId"] == ref), None)
        if item is None:
            raise util.BrainError(f"{args.file!r} não é item a fechar da {args.id} (`oppdrive close {args.id}`) — nada gravado", code=4)
        if args.action != plan["action"]:
            raise util.BrainError(f"{args.id} está {plan['status']}: a ação é {plan['action']}, não {args.action}", code=4)
        data = {"target": args.id, "ref": ref, "action": args.action}
        if args.action == "rename":
            data["name"] = args.name or item["name"]
        args.source = args.source or f"drive:{ref}"
        ev = b.record_one(_common({"type": "doc.closed", "id": args.id, "data": data}, args))
        extra = ""
        if args.action == "trash":
            o = b.state.opportunities[args.id]
            for d in _drive_docs(o, "one-pager"):
                if watch.unlink_playbook(b, args.id, d.ref):
                    extra = f"\n  ↳ one-pager {d.ref} saiu do watch.toml (foi para a lixeira junto)"
        _out(args, ev, f"✓ {args.id} · {item['kind']} {ref} · " + (f"renomeado para {data['name']!r}" if args.action == "rename"
                                                                   else "na lixeira") + extra)
    elif c == "suggested":
        root(b)
        e = entry(b, b.state.opportunities[args.id]) if args.id in b.state.opportunities else None
        if e is None:
            raise util.BrainError(f"oportunidade {args.id} não existe", code=3)
        ref = watch.drive_doc_id(args.doc)
        if not ref or ref != e["onepager"]:
            raise util.BrainError(f"sugestão só no one-pager da {args.id} ({e['onepager'] or 'sem one-pager'})", code=4)
        args.source = args.source or f"drive:{ref}"
        ev = b.record_one(_common({"type": "doc.suggested", "data": {"target": args.id, "ref": ref, "what": args.what}}, args))
        _out(args, ev, f"✓ {args.id} · sugestão registrada no one-pager: {args.what}")


def add_parsers(sub) -> None:
    p = sub.add_parser("oppdrive", help="porta das pastas de oportunidade no Drive (pasta + one-pager + sugestões)")
    s = p.add_subparsers(dest="odcmd", required=True)
    x = s.add_parser("status", help="o que falta por OPP (pasta, one-pager, arquivos a sugerir)")
    x.add_argument("id", nargs="?")
    x.add_argument("--pending", action="store_true", help="só as que têm algo a fazer")
    x.add_argument("--json", action="store_true")
    x = s.add_parser("onepager", help="prévia do one-pager (Markdown: Resumo em tabelas + Detalhamento)")
    x.add_argument("id")
    x.add_argument("--detail", help="arquivo Markdown com o Detalhamento que o agente escreveu")
    x.add_argument("--out", help="grava o Markdown neste arquivo (senão, stdout)")
    x = s.add_parser("build", help="pedidos batchUpdate que escrevem o one-pager inteiro (criação ou troca do template antigo)")
    x.add_argument("id")
    x.add_argument("--detail", required=True, help="arquivo Markdown com o Detalhamento")
    x.add_argument("--end", type=int, required=True, help="endIndex do último elemento do corpo (read_doc); 2 = doc vazio")
    x.add_argument("--out", required=True, help="arquivo JSON do plano (documentId, requests, fields)")
    x.add_argument("--force", action="store_true", help="reescrever doc já no template novo (só por pedido do dono)")
    x = s.add_parser("restyle", help="padrão visual de tabela ([oppdrive.brand]) nas tabelas do Resumo de um doc já escrito")
    x.add_argument("id")
    x.add_argument("--doc-json", required=True, help="o JSON do read_doc desse one-pager (arquivo)")
    x.add_argument("--out", required=True, help="arquivo JSON do plano")
    x = s.add_parser("upgrade", help="traz um one-pager já escrito para o template atual (linhas novas do Resumo, título "
                                     "que acompanha o Brain) sem tocar no Detalhamento")
    x.add_argument("id")
    x.add_argument("--doc-json", required=True, help="o JSON do read_doc desse one-pager (arquivo)")
    x.add_argument("--out", required=True, help="arquivo JSON do plano")
    x = s.add_parser("links", help="pedidos de link (OPP com one-pager, documento em Fontes) no Resumo de um doc já escrito")
    x.add_argument("id")
    x.add_argument("--doc-json", required=True, help="o JSON do read_doc desse one-pager, lido DEPOIS do update_doc (arquivo)")
    x.add_argument("--out", required=True, help="arquivo JSON do plano")
    x = s.add_parser("sync", help="compara o Resumo do doc com o Brain: pedidos de atualização ou pergunta ao dono")
    x.add_argument("id")
    x.add_argument("--snapshot", help="export Markdown do doc (o snapshot do /update) para checar edições no Resumo")
    x.add_argument("--out", help="arquivo JSON do plano")
    x.add_argument("--force", action="store_true", help="reescreve todos os campos (resposta 'o Brain vale' a uma pergunta)")
    x.add_argument("--source", help="caminho do snapshot (vai na pergunta, se houver)")
    x.add_argument("--json", action="store_true")
    x = s.add_parser("synced", help="registra o Resumo que o agente escreveu (depois do update_doc)")
    x.add_argument("id")
    x.add_argument("--plan", required=True, help="o JSON do build/sync aplicado")
    _fact_opts(x)
    x.set_defaults(prov="observado")
    x = s.add_parser("record", help="registra pasta/one-pager que o agente criou no Drive")
    x.add_argument("id")
    g = x.add_mutually_exclusive_group(required=True)
    g.add_argument("--folder", help="id/URL da pasta criada")
    g.add_argument("--onepager", help="id/URL do Google Doc criado")
    g.add_argument("--sources-folder", help="id/URL da subpasta Fontes criada dentro da pasta da OPP")
    g.add_argument("--source-file", help="id/URL do documento-fonte enviado à pasta Fontes (use com --raw)")
    x.add_argument("--raw", help="com --source-file: o caminho RAW (ou nome) do documento enviado — só documento é aceito")
    x.add_argument("--parent", required=True, help="parentId devolvido pelo Drive (confere a raiz / a pasta da OPP / a pasta Fontes)")
    _fact_opts(x)
    x.set_defaults(prov="observado")
    x = s.add_parser("close", help="fecho no Drive (GATE por OPP): entregue → [Done] no nome; descartada → lixeira. "
                                   "Sem id lista o que falta; sem --approval só mostra o plano")
    x.add_argument("id", nargs="?")
    x.add_argument("--approval", help="resposta literal do dono (ex.: 'ok'), por oportunidade")
    x.add_argument("--out", help="grava o plano (JSON) neste arquivo")
    x.add_argument("--source", help="onde o dono aprovou (padrão: chat)")
    x.add_argument("--prov", choices=["doc", "observado", "declarado", "sem-fonte"])
    x.add_argument("--json", action="store_true")
    x = s.add_parser("closed", help="registra o fecho feito no Drive (depois do files.update), item a item")
    x.add_argument("id")
    x.add_argument("--file", required=True, help="id/URL da pasta ou do one-pager mexido")
    x.add_argument("--action", required=True, choices=["rename", "trash"])
    x.add_argument("--name", help="com rename: o nome que ficou no Drive (começa com [Done])")
    _fact_opts(x)
    x.set_defaults(prov="observado")
    x = s.add_parser("renamed", help="registra pasta/one-pager renomeado no Drive para acompanhar o título da OPP "
                                     "(só na sessão interativa; `status` lista o que falta)")
    x.add_argument("id")
    x.add_argument("--file", required=True, help="id/URL da pasta ou do one-pager renomeado")
    x.add_argument("--name", help="o nome que ficou no Drive (padrão: o esperado; outro nome é recusado)")
    _fact_opts(x)
    x.set_defaults(prov="observado")
    x = s.add_parser("suggested", help="registra uma sugestão deixada no one-pager (writeMode=SUGGEST)")
    x.add_argument("id")
    x.add_argument("--doc", required=True, help="id/URL do one-pager")
    x.add_argument("--what", required=True, help="o que foi sugerido (curto; inclua a URL ao sugerir um arquivo)")
    _fact_opts(x)
    x.set_defaults(prov="observado")
    p.set_defaults(fn=cmd)
