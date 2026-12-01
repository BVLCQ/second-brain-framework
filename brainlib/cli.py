"""`brain` — a única porta de escrita do livro-razão e o motor das views.

Códigos de saída: 0 ok · 1 uso · 2 ambíguo · 3 não encontrado · 4 validação · 5 ledger corrompido.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

from . import __version__, config, dupes, gates, ids, people, planning, providers, schema, util
from .core import Brain


def _out(args, payload, human: str) -> None:
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        print(human)


def _common(ev: dict, args) -> dict:
    for f in ("by", "prov", "source", "date", "actor"):
        v = getattr(args, f, None)
        if v:
            ev[f] = v
    return ev


def _fact_opts(p: argparse.ArgumentParser) -> None:
    p.add_argument("--by", choices=["owner", "agent", "system"], default="agent",
                   help="quem registra: owner (declaração do dono) | agent (extração)")
    p.add_argument("--prov", choices=["doc", "observado", "declarado", "sem-fonte"],
                   help="proveniência (obrigatória para --by agent)")
    p.add_argument("--source", help="artefato/RAW de origem (caminho relativo ao vault) ou 'chat'")
    p.add_argument("--date", help="quando aconteceu no mundo (AAAA-MM-DD; padrão: hoje)")
    p.add_argument("--actor", help="quem fez, no mundo (id de pessoa)")
    p.add_argument("--json", action="store_true")


def _resolve_people(b: Brain, values: list[str]) -> list[str]:
    out = []
    for v in util.split_csv(values):
        if util.fold(v) == "eu":                  # "eu"/"Eu"/"EU" é o dono do Brain
            out.append(b.owner)
            continue
        if v in b.state.people:
            out.append(v)
            continue
        cands = people.resolve(b.state, v)
        if len(cands) == 1:
            out.append(cands[0])
        elif not cands:
            raise util.BrainError(f"pessoa '{v}' não encontrada — `brain person add` primeiro", code=3)
        else:
            raise util.BrainError(f"'{v}' é ambíguo: {', '.join(cands)} — pergunte ao dono", code=2)
    return out


def _effort(b: Brain, v):
    if v is None:
        return None
    return util.parse_duration(v)


# ── comandos ────────────────────────────────────────────────────────────────
def cmd_init(args, b: Brain) -> None:
    from . import upstream
    inst = b.inst
    # o ledger grava a pessoa com id em slug: o brain.toml precisa do MESMO id, senão o dono não casa com a ficha
    owner_name = (args.owner_name or "").strip()
    # id é opcional: sem --owner-id ele sai do nome (instância de uma pessoa só — não faz sentido pedir id ao dono)
    owner_id = util.slugify(args.owner_id, 32) if args.owner_id else (util.owner_slug(owner_name) if owner_name else "")
    created = upstream.seed_template(inst)
    upstream.hook(inst, "install")
    if upstream.ensure_fetch_refspec(inst) == "corrigido":
        created.append("git: regra de fetch do origin (remote.origin.fetch)")
    inst.config_dir.mkdir(parents=True, exist_ok=True)
    for name in ("brain.toml", "watch.toml", ".env"):
        dst = inst.config_dir / name
        src = inst.config_dir / f"{name}.example"
        if not src.exists():
            src = upstream.FRAMEWORK / "config" / f"{name}.example"
        if not dst.exists() and src.exists():
            text = src.read_text(encoding="utf-8")
            if name == "brain.toml" and owner_id:
                # json.dumps = string TOML válida (aspas e barras escapadas): aspas no nome quebravam o brain.toml
                text = text.replace('id = "eu"', f'id = {json.dumps(owner_id, ensure_ascii=False)}', 1)
                if owner_name:
                    text = text.replace('name = "Dono do cérebro"',
                                        f'name = {json.dumps(owner_name, ensure_ascii=False)}', 1)
            dst.write_text(text, encoding="utf-8")
            if name == ".env":
                dst.chmod(0o600)
            created.append(f"config/{name}")
    if owner_id:
        b.inst = config.load(inst.root)
        b.reload()
        if owner_id not in b.state.people:
            b.record_one({"type": "person.added", "id": owner_id, "by": "owner",
                          "data": {"name": owner_name or args.owner_id,
                                   "aliases": util.split_csv(args.alias), "email": args.email or "",
                                   "relation": "dono do cérebro"}})
            created.append(f"pessoa: {owner_id}")
    from . import perms
    perms.try_sync(config.load(inst.root))
    if not created and (not inst.planning_file.exists() or not (inst.config_dir / "brain.toml").exists()):
        print(
            f"⚠ nada semeado: arquivos essenciais ausentes "
            f"(procurado em {upstream.FRAMEWORK / 'template'} e {upstream.FRAMEWORK / 'config'})",
            file=sys.stderr,
        )
    else:
        print("✓ instância pronta" + (":\n  " + "\n  ".join(created) if created else " (nada a criar)"))


def cmd_person(args, b: Brain) -> None:
    st = b.state
    if args.pcmd == "add":
        ev = b.record_one(_common({"type": "person.added", "id": args.id, "data": {
            "name": args.name, "aliases": util.split_csv(args.alias), "role": args.role,
            "relation": args.relation, "email": args.email}}, args))
        _out(args, ev, f"✓ pessoa {ev['id']} · {args.name}")
    elif args.pcmd == "alias":
        ev = b.record_one(_common({"type": "person.updated", "id": args.id,
                                   "data": {"aliases_add": util.split_csv(args.aliases)}}, args))
        _out(args, ev, f"✓ {args.id} +aliases: {', '.join(util.split_csv(args.aliases))}")
    elif args.pcmd == "update":
        ev = b.record_one(_common({"type": "person.updated", "id": args.id, "data": {
            "name": args.name, "role": args.role, "relation": args.relation, "email": args.email}}, args))
        _out(args, ev, f"✓ {args.id} atualizado")
    elif args.pcmd == "merge":
        ev = b.record_one(_common({"type": "person.merged", "id": args.id,
                                   "data": {"into": args.into, "reason": args.reason}}, args))
        _out(args, ev, f"✓ {args.id} fundida em {args.into}")
    elif args.pcmd == "resolve":
        cands = people.resolve(st, args.text)
        payload = [{"id": c, "name": st.people[c].name, "role": st.people[c].role} for c in cands]
        if getattr(args, "json", False):
            print(json.dumps(payload, ensure_ascii=False))
        elif not cands:
            print(f"não encontrado: {args.text}")
        else:
            for c in payload:
                print(f"{c['id']}\t{c['name']}\t{c['role']}")
        if not cands:
            raise SystemExit(3)
        if len(cands) > 1:
            raise SystemExit(2)
    elif args.pcmd == "list":
        rows = [{"id": p.id, "name": p.name, "aliases": p.aliases, "role": p.role, "relation": p.relation}
                for p in st.people.values()]
        _out(args, rows, "\n".join(f"{r['id']:<22} {r['name']} · {r['role'] or '—'} · "
                                   f"aliases: {', '.join(r['aliases']) or '—'}" for r in rows) or "(ninguém)")


def _action_line(b: Brain, aid: str) -> str:
    a = b.state.actions[aid]
    bits = [a.id, b.state.effective_status(a), a.title, f"dono: {b.state.person_name(a.owner)}"]
    if a.due:
        bits.append(f"prazo {a.due.isoformat()}" + (" (sugerido)" if a.due_suggested else ""))
    if a.effort_min:
        bits.append(f"esforço {util.fmt_duration(a.effort_min)}")
    if a.parked and a.open:
        bits.append("depois (adiada)")
    if a.project:
        bits.append(a.project)
    if a.list != "mine":
        bits.append(a.list)
    return " · ".join(bits)


def cmd_action(args, b: Brain) -> None:
    c = args.acmd
    if c == "open":
        owner = _resolve_people(b, [args.owner])[0] if args.owner else b.owner
        lst = args.list or ("mine" if owner == b.owner else "waiting")
        item = _common({"type": "action.opened", "data": {
            "title": args.title, "owner": owner, "list": lst, "due": args.due,
            "due_suggested": args.due_suggested or None, "due_reason": args.due_reason,
            "due_none_reason": args.due_none_reason,
            "effort_min": _effort(b, args.effort), "project": args.project, "deliverable": args.deliverable,
            "blocked_by": util.split_csv(args.blocked_by), "unblocks": util.split_csv(args.unblocks),
            "people": _resolve_people(b, args.people or []), "priority": args.priority,
            "link": args.link, "origin": args.origin}}, args)
        schema.require_due_decision(item)
        if args.force:
            # quem criou olhou os candidatos e disse "é outra": o par fica julgado e não volta na varredura
            probe = dupes.profile_from_data(item["data"])
            item["data"]["not_dup"] = [h["id"] for h in dupes.similar(b.state, probe, threshold=dupes.STRONG)]
        else:
            dupes.require_checked(item, b.state)
            near = dupes.similar(b.state, dupes.profile_from_data(item["data"]))
            if near:
                print("↳ parecidas (confira se não é a mesma): " + " · ".join(f"{h['id']} {h['title']} ({h['score']:.2f})"
                                                                             for h in near), file=sys.stderr)
        ev = b.record_one(item)
        _out(args, ev, "✓ " + _action_line(b, ev["id"]))
    elif c == "update":
        data = {"note": args.note, "status": args.status, "due": args.due, "list": args.list,
                "effort_min": _effort(b, args.effort), "project": args.project,
                "deliverable": args.deliverable, "priority": args.priority, "title": args.title}
        if args.due_suggested:
            data["due_suggested"], data["due_reason"] = True, args.due_reason
        if args.confirm_due:
            data["due_confirmed"] = True
        if args.park or args.unpark:
            data["parked"] = bool(args.park)
        if args.owner:
            data["owner"] = _resolve_people(b, [args.owner])[0]
        if args.blocked_by is not None:
            data["blocked_by"] = util.split_csv(args.blocked_by)
        if args.unblocks is not None:
            data["unblocks"] = util.split_csv(args.unblocks)
        if args.people:
            data["people_add"] = _resolve_people(b, args.people)
        clean = {k: v for k, v in data.items() if v not in (None, "", [])}
        if args.clear_due:
            clean.pop("due", None)
            clean["clear"] = ["due"]
        ev = b.record_one(_common({"type": "action.updated", "id": args.id, "data": clean}, args))
        _out(args, ev, "✓ " + _action_line(b, args.id))
    elif c == "close":
        _close_action(args, b)
    elif c in ("drop", "reopen"):
        data = {"reason": args.reason}
        if c == "drop" and args.duplicate_of:
            data["duplicate_of"] = ids.normalize(args.duplicate_of)
        ev = b.record_one(_common({"type": f"action.{'dropped' if c == 'drop' else 'reopened'}",
                                   "id": args.id, "data": data}, args))
        _out(args, ev, "✓ " + _action_line(b, args.id))
    elif c == "dupes":
        _action_dupes(args, b)
    elif c == "not-dup":
        other = ids.normalize(args.other)
        ev = b.record_one(_common({"type": "action.updated", "id": args.id, "data": {
            "not_dup_add": [other], "note": f"não é duplicada de {other}: {args.reason}"}}, args))
        _out(args, ev, f"✓ {args.id} × {other}: par julgado como ações diferentes (não volta na varredura)")
    elif c == "merge":
        _merge_action(args, b)
    elif c == "show":
        from . import model
        m = model.ModelBuilder(b)
        a = b.state.actions.get(args.id)
        if a is None:
            raise util.BrainError(f"{args.id} não existe", code=3)
        view = m.action(a)
        if getattr(args, "json", False):
            print(json.dumps(view, ensure_ascii=False, indent=2))
        else:
            print(_action_line(b, args.id))
            for h in view["history"]:
                print(f"  {h['date']} · {h['type']} · {h['note']}")
    elif c == "list":
        from . import model
        m = model.ModelBuilder(b)
        rows = [m.action(a) for a in b.state.actions.values()]
        if args.list:
            rows = [r for r in rows if r["list"] == args.list]
        if args.project:
            rows = [r for r in rows if r["project"] == args.project]
        if args.owner:
            pid = _resolve_people(b, [args.owner])[0]
            rows = [r for r in rows if r["owner"] == pid]
        if not args.all:
            rows = [r for r in rows if r["open"]]
        if args.undated:
            rows = [r for r in rows if r["open"] and not r["due"] and r["list"] != "watching"]
        rows.sort(key=lambda r: (r["due"] or "9999", r["id"]))
        _out(args, rows, "\n".join(_action_line(b, r["id"]) for r in rows) or "(nenhuma)")


def _action_dupes(args, b: Brain) -> None:
    """Sem --title: pares de ações abertas parecidas, ainda não julgados. Com --title: candidatos para uma ação nova."""
    th = args.threshold if args.threshold is not None else dupes.CANDIDATE
    if args.title:
        probe = {"title": args.title, "link": args.link or "", "project": args.project or "",
                 "deliverable": args.deliverable or "", "people": _resolve_people(b, args.people or [])}
        hits = dupes.similar(b.state, probe, threshold=th)
        _out(args, hits, "\n".join(f"{h['id']} ({h['status']}) · {h['title']} · {h['score']:.2f} · {'; '.join(h['why'])}"
                                    for h in hits) or "(nenhuma parecida)")
        return
    rows = dupes.pairs(b.state, threshold=th)
    _out(args, rows, "\n".join(f"{r['score']:.2f} · {r['a']} {r['a_title']}\n       {r['b']} {r['b_title']}\n"
                                f"       ({'; '.join(r['why'])})" for r in rows) or "(nenhum par parecido)")


def _merge_action(args, b: Brain) -> None:
    """Unifica: a duplicada (id) é descartada e o que ela tinha de próprio passa para a que fica (--into)."""
    if args.by != "owner":
        raise util.BrainError("action merge: unificar é decisão do dono (--by owner, depois do \"ok\" dele); "
                              "o agente propõe com `brain proposal add --kind unificar-acao`", code=4)
    st = b.state
    keep_id = ids.normalize(args.into)
    dup, keep = st.actions.get(args.id), st.actions.get(keep_id)
    if dup is None or keep is None or dup.id == keep.id:
        raise util.BrainError("action merge: informe duas ações existentes e diferentes (ID --into ID)", code=3)
    if not dup.open or not keep.open:
        raise util.BrainError(f"action merge: {dup.id} e {keep.id} precisam estar abertas", code=4)
    data = {"note": f"unificada com {dup.id}: {dup.title}"}
    if args.title:
        data["title"] = args.title
    extra = [p for p in dup.people + ([dup.owner] if dup.owner != keep.owner else []) if p not in keep.people]
    if extra:
        data["people_add"] = extra
    if dup.link and not keep.link:
        data["link"] = dup.link
    if dup.due and not dup.due_suggested and (not keep.due or keep.due_suggested or dup.due < keep.due):
        data["due"] = dup.due.isoformat()
    for f in ("blocked_by", "unblocks"):
        merged = [x for x in getattr(keep, f) + getattr(dup, f) if x not in (keep.id, dup.id)]
        merged = list(dict.fromkeys(merged))
        if merged != getattr(keep, f):
            data[f] = merged
    events = [_common({"type": "action.updated", "id": keep.id, "data": data}, args)]
    for other in st.actions.values():
        if other.open and other.id not in (dup.id, keep.id) and dup.id in other.blocked_by:
            events.append({"type": "action.updated", "id": other.id, "by": "system", "date": args.date, "data": {
                "blocked_by": list(dict.fromkeys(keep.id if x == dup.id else x for x in other.blocked_by)),
                "note": f"bloqueio passou de {dup.id} para {keep.id} (unificadas)"}})
    events.append(_common({"type": "action.dropped", "id": dup.id, "data": {
        "reason": args.reason or f"unificada em {keep.id}", "duplicate_of": keep.id}}, args))
    recorded = b.record(events)
    lines = [f"✓ {dup.id} unificada em {keep.id}", "  " + _action_line(b, keep.id)]
    for ev in recorded:
        if ev["type"] == "action.updated" and ev["id"] not in (keep.id, dup.id):
            lines.append(f"  ↳ {ev['id']}: {ev['data']['note']}")
        elif ev["type"] == "proposal.superseded":
            lines.append(f"  ↳ proposta {ev['id']} {ev['data'].get('outcome', 'encerrada')}: {ev['data']['reason']}")
    _out(args, recorded, "\n".join(lines))


def _close_action(args, b: Brain) -> None:
    st = b.state
    a = st.actions.get(args.id)
    if a is None:
        raise util.BrainError(f"{args.id} não existe", code=3)
    events = [_common({"type": "action.closed", "id": args.id,
                       "data": {"how": args.how or "concluída", "outcome": args.outcome}}, args)]
    for other in st.actions.values():
        if other.open and other.id != args.id and args.id in other.blocked_by:
            others = [x for x in st.blocked(other) if x != args.id]
            events.append({"type": "action.updated", "id": other.id, "by": "system",
                           "date": args.date, "data": {"note": f"desbloqueada ({args.id} fechada)"
                                                       if not others else
                                                       f"{args.id} fechada; ainda bloqueada por {', '.join(others)}"}})
    for ref in a.unblocks:
        if ref in st.actions and st.actions[ref].open and args.id not in st.actions[ref].blocked_by:
            events.append({"type": "action.updated", "id": ref, "by": "system", "date": args.date,
                           "data": {"note": f"{args.id} (que a destravava) foi fechada"}})
    delivered = args.delivery or (args.outcome and (a.project or a.deliverable or a.unblocks))
    if delivered:
        events.append(_common({"type": "delivery.recorded", "data": {
            "title": args.delivery_title or a.title, "ref": args.id, "result": args.outcome,
            "evidence": args.evidence}}, args))
    recorded = b.record(events)
    lines = ["✓ " + _action_line(b, args.id)]
    for ev in recorded[1:]:
        if ev["type"] == "action.updated":
            lines.append(f"  ↳ {ev['id']}: {ev['data']['note']}")
        elif ev["type"] == "delivery.recorded":
            lines.append(f"  ↳ entrega {ev['id']} registrada")
        elif ev["type"] == "proposal.superseded":
            lines.append(f"  ↳ proposta {ev['id']} {ev['data'].get('outcome', 'encerrada')}: {ev['data']['reason']}")
    if b.state.focus_plans:
        lines.append("  (blocos de foco futuros desta ação saem no próximo `brain focus sync`)")
    _out(args, recorded, "\n".join(lines))


def cmd_decision(args, b: Brain) -> None:
    if args.dcmd == "add":
        ev = b.record_one(_common({"type": "decision.made", "data": {
            "title": args.title, "decided_by": _resolve_people(b, args.decided_by),
            "project": args.project, "context": args.context, "rationale": args.rationale,
            "supersedes": args.supersedes}}, args))
        names = ", ".join(b.state.person_name(p) for p in ev["data"]["decided_by"])
        _out(args, ev, f"✓ {ev['id']} · {args.title} · decidido por {names} · {ev['date']}")
    elif args.dcmd == "supersede":
        ev = b.record_one(_common({"type": "decision.superseded", "id": args.id,
                                   "data": {"by": args.by_decision, "reason": args.reason}}, args))
        _out(args, ev, f"✓ {args.id} substituída")
    elif args.dcmd == "list":
        from . import model
        m = model.ModelBuilder(b)
        rows = sorted((m.decision(d) for d in b.state.decisions.values()), key=lambda d: d["date"] or "",
                      reverse=True)
        if args.project:
            rows = [r for r in rows if r["project"] == args.project]
        _out(args, rows, "\n".join(f"{r['id']} · {r['date']} · {r['title']} · {', '.join(r['decided_by_names'])}"
                                   f" · {r['status']}" for r in rows) or "(nenhuma)")


def cmd_delivery(args, b: Brain) -> None:
    ev = b.record_one(_common({"type": "delivery.recorded", "data": {
        "title": args.title, "ref": args.ref, "result": args.result, "evidence": args.evidence,
        "impact": args.impact}}, args))
    _out(args, ev, f"✓ {ev['id']} · entrega: {args.title}")


def cmd_artifact(args, b: Brain) -> None:
    projects = [ids.normalize(p) for p in util.split_csv(args.projects)]
    deliverable = ids.normalize(args.deliverable) if args.deliverable else None
    if deliverable and deliverable in b.plan.deliverables:     # o projeto do entregável vem junto (sem pedir de novo)
        pid = b.plan.deliverables[deliverable].project_id
        if pid not in projects:
            projects.append(pid)
    ev = b.record_one(_common({"type": "artifact.added", "id": args.path, "data": {
        "kind": args.kind, "title": args.title, "raw": args.raw, "summary": args.summary,
        "people": _resolve_people(b, args.people or []), "projects": projects,
        "link": args.link, "deliverable": deliverable}}, args))
    _out(args, ev, f"✓ artefato {ev['id']} ({args.kind})" + (f" · {deliverable}" if deliverable else ""))


def cmd_proposal(args, b: Brain) -> None:
    if args.rcmd == "add":
        data = {"kind": args.kind, "summary": args.summary, "target": args.target,
                "into": ids.normalize(args.into) if args.into else None, "evidence": args.evidence}
        if args.kind == "framework":
            from . import feedback
            from . import issues
            body = Path(args.issue_body_file).read_text(encoding="utf-8") if args.issue_body_file else args.issue_body
            if not (args.issue_title and body):
                raise util.BrainError("proposta framework: --issue-title e --issue-body (ou --issue-body-file) "
                                      "obrigatórios — o texto público, no molde `brain feedback template --kind "
                                      "framework`, que vira issue no GitHub se o dono aceitar", code=2)
            issues.require("framework", body, "o corpo da issue")
            feedback.public_text_guard(b.inst, args.issue_title, body)
            data.update(issue_title=args.issue_title.strip(), issue_body=body.strip())
        elif args.issue_title or args.issue_body or args.issue_body_file:
            raise util.BrainError("--issue-title/--issue-body só valem em --kind framework", code=2)
        ev = b.record_one(_common({"type": "proposal.opened", "data": data}, args))
        _out(args, ev, f"✓ {ev['id']} · proposta ({args.kind}): {args.summary}"
             + ("\n  se aceita, vira issue no GitHub: " + args.issue_title if args.kind == "framework" else ""))
    elif args.rcmd in ("accept", "reject"):
        t = "proposal.accepted" if args.rcmd == "accept" else "proposal.rejected"
        if args.rcmd == "accept":
            quote, _ = gates.verify_approval(args.quote, what=f"proposal accept {args.id}")
        else:
            gates.require_owner_present(f"proposal reject {args.id}")
            quote = (args.quote or "").strip()
            if not quote:
                raise util.BrainError(f"proposal reject {args.id}: --quote vazio — informe o motivo", code=4)
        text_sha = (getattr(args, "text_sha", None) or "").strip()
        if args.rcmd == "accept" and b.state.proposals.get(args.id) and b.state.proposals[args.id].kind == "framework":
            from . import feedback
            prop = b.state.proposals[args.id]
            want = feedback.proposal_text_sha(prop.issue_title, prop.issue_body)
            shown = f"{prop.issue_title}\n\n{prop.issue_body}"
            print(f"texto público (hash {want}):\n{shown}")
            if not feedback.text_sha_matches(text_sha, want):
                raise util.BrainError(
                    "proposta framework: o aceite tem de amarrar o texto público mostrado acima "
                    f"(--text-sha {want}). Nada foi aceito.",
                    code=4)
        ev = b.record_one({"type": t, "id": args.id, "by": "owner", "data": {"quote": quote}})
        extra, warn = "", ""
        if args.rcmd == "accept" and b.state.proposals[args.id].kind == "framework":
            from . import feedback
            fid, warn = feedback.from_proposal(b, args.id, approval=quote, text_sha=text_sha)
            if fid:
                f = b.state.feedbacks[fid]
                extra = f" → {fid} ({f.status})" + (f" {f.url}" if f.url else "")
                ev = {**ev, "feedback": fid}
        _out(args, ev, f"✓ {args.id} {'aceita' if args.rcmd == 'accept' else 'rejeitada'} ({quote!r}){extra}")
        if warn:
            print(warn, file=sys.stderr)
    elif args.rcmd == "list":
        for ev in b.sweep_proposals():
            print(f"↳ proposta {ev['id']} {ev['data'].get('outcome', 'encerrada')}: {ev['data']['reason']}", file=sys.stderr)
        from . import feedback
        rows = []
        lines = []
        for prop in b.state.proposals.values():
            if not args.all and prop.status != "aberta":
                continue
            row = dict(prop.__dict__)
            line = f"{prop.id} · {prop.kind} · {prop.summary} · alvo {prop.target or '—'}"
            if prop.kind == "framework":
                sha = feedback.proposal_text_sha(prop.issue_title, prop.issue_body)
                row["text_sha"] = sha
                line += f"\n  issue: {prop.issue_title or '—'}\n  texto {sha}\n  {prop.issue_body or ''}"
            rows.append(row)
            lines.append(line)
        _out(args, rows, "\n".join(lines) or "(nenhuma aberta)")


def cmd_review(args, b: Brain) -> int:
    from . import review
    if args.rvcmd == "list":
        q = review.queue(b, kind=args.kind)
        if getattr(args, "json", False):
            _out(args, q, "")
            return 0
        lines = [f"Fila de revisão: {q['total']} pendente(s) "
                 f"(em lote: {q['batch_acceptable']} · portas: {q['ports']})"]
        for it in q["items"]:
            tag = "porta — individual" if it["is_port"] else ("em lote" if it["batch_acceptable"] else "individual")
            extra = f" · {it['diff']}" if it.get("diff") and it["diff"] != it["summary"] else ""
            lines.append(f"{it['id']} · [{it['kind']}] · {it['summary']}{extra} ({tag})")
        if not q["items"]:
            lines.append("(fila de revisão vazia)")
        print("\n".join(lines))
        return 0
    if args.rvcmd == "accept":
        res = review.accept_batch(b, args.ids, quote=args.quote)
        lines = [f"✓ {it['id']}: {it['effect']}" for it in res["accepted"]]
        lines.extend(f"✗ {it['id']} ({it['status']}): {it['error']}" for it in res["failed"])
        s = res["summary"]
        lines.append(f"Resumo: {s['accepted']}/{s['requested']} aceito(s), {s['failed']} falhou(aram)")
        _out(args, res, "\n".join(lines))
        return 0 if s["accepted"] > 0 and s["failed"] == 0 else 2
    return 0


def cmd_plan(args, b: Brain) -> None:
    inst = b.inst
    if args.plcmd == "show":
        from . import model
        mdl = model.build(b)
        if getattr(args, "json", False):
            print(json.dumps({"goals": mdl["goals"], "projects": mdl["projects"],
                              "warnings": b.plan.warnings}, ensure_ascii=False, indent=2))
            return
        for g in mdl["goals"]:
            print(f"{g['id']} {g['title']} · {g['status']} · {planning.format_progress(g['progress'])}"
                  f" · {g['health_label']}")
            for pid in g["projects"]:
                p = next(x for x in mdl["projects"] if x["id"] == pid)
                print(f"   {pid} {p['title']} · {planning.format_progress(p['progress'])} · {p['health']['label']}"
                      f" — {p['health']['reason']}")
        for w in b.plan.warnings:
            print(f"⚠ {w}")
    elif args.plcmd == "deliverable":
        when = util.parse_date(args.date) or util.today()
        path = inst.planning_file
        before = path.read_text(encoding="utf-8") if path.exists() else None
        changed = planning.set_deliverable(path, args.id, args.status,
                                           when if args.status == "feito" else None)
        b.reload()
        try:
            ev = b.record_one(_common({"type": "deliverable.updated", "id": args.id,
                                       "data": {"status": args.status, "evidence": args.evidence}}, args))
        except util.BrainError:
            # o ledger recusou (sem --prov/--source, --by owner no noturno…): o goals.md volta ao que era — senão a
            # próxima colheita leria o checkbox como edição do dono e gravaria `by: owner` no lugar do agente
            if changed and before is not None:
                util.atomic_write(path, before)
            raise
        _append_plan_log(inst, f"{util.today().isoformat()} · {args.id} estado → {args.status} · "
                               f"factual (sem mudança de estrutura) · evidência: {args.evidence or '—'}")
        _out(args, ev, f"✓ {args.id} → {args.status}" + ("" if changed else " (goals.md já estava assim)"))
    elif args.plcmd.startswith("add-"):
        _plan_add(args, b)
    elif args.plcmd == "edit":
        _plan_edit(args, b)
    elif args.plcmd == "remove":
        _plan_remove(args, b)
    elif args.plcmd == "log":
        approval, _ = gates.verify_approval(args.approval, what="plan log")
        ev = b.record_one({"type": "plan.changed", "by": "owner", "data": {
            "diff": args.diff, "reason": args.reason, "evidence": args.evidence, "approval": approval}})
        _append_plan_log(inst, f"{util.today().isoformat()} · {args.diff} · {args.reason} · "
                               f"evidência: {args.evidence or '—'} · aprovado: \"{approval}\"")
        _out(args, ev, "✓ mudança registrada em PLANNING/log.md e no ledger")


def _create_project(b: Brain, goal: str, title: str, owner: str, approval: str, reason: str,
                    evidence: str | None = None, why: str = "", extra=None) -> tuple[str, list[dict]]:
    """Cria projeto num goal (GATE: exige `approval`): goals.md + plan.changed (+ eventos `extra(nid)`) no
    mesmo lote do ledger + linha no PLANNING/log.md. Se o ledger recusar, o goals.md volta ao que era."""
    inst = b.inst
    if util.is_nightly():
        raise util.BrainError("plan add-project: proibido no noturno — a árvore é do dono, que precisa estar presente", code=4)
    if goal not in b.plan.goals:
        raise util.BrainError(f"goal {goal} não existe em PLANNING/goals.md", code=3)
    approval, _ = gates.verify_approval(approval, what="plan add-project")
    path, today = inst.planning_file, util.today().isoformat()
    before = path.read_text(encoding="utf-8") if path.exists() else ""
    nid = planning.add_project(path, goal, title, owner, why)
    what = f"projeto criado sob {goal}: {title}"
    reason = reason or f"novo projeto sob {goal}"
    try:
        events = b.record([{"type": "plan.changed", "by": "owner", "data": {
            "diff": f"{nid} {what}", "reason": reason, "evidence": evidence, "approval": approval}},
            *(extra(nid) if extra else [])])
        _append_plan_log(inst, f"{today} · {nid} {what} · {reason} · evidência: {evidence or '—'}"
                               f" · aprovado: \"{approval}\"")
    except util.BrainError:
        util.atomic_write(path, before)          # o ledger recusou: o goals.md volta ao que era
        raise
    b.reload()
    return nid, events


def _create_goal(b: Brain, title: str, why: str, approval: str, reason: str,
                 evidence: str | None = None, horizon: str = "", extra=None) -> tuple[str, list[dict]]:
    """Cria goal (GATE: exige `approval`): goals.md + plan.changed (+ eventos `extra(nid)`) no mesmo
    lote do ledger + linha no PLANNING/log.md. Se o ledger recusar, o goals.md volta ao que era."""
    inst = b.inst
    if util.is_nightly():
        raise util.BrainError("plan add-goal: proibido no noturno — a árvore é do dono, que precisa estar presente", code=4)
    approval, _ = gates.verify_approval(approval, what="plan add-goal")
    path, today = inst.planning_file, util.today().isoformat()
    before = path.read_text(encoding="utf-8") if path.exists() else ""
    nid = planning.add_goal(path, title, horizon, why)
    what = f"goal criado: {title}"
    try:
        events = b.record([{"type": "plan.changed", "by": "owner", "data": {
            "diff": f"{nid} {what}", "reason": reason, "evidence": evidence, "approval": approval}},
            *(extra(nid) if extra else [])])
        _append_plan_log(inst, f"{today} · {nid} {what} · {reason} · evidência: {evidence or '—'}"
                               f" · aprovado: \"{approval}\"")
    except util.BrainError:
        util.atomic_write(path, before)          # o ledger recusou: o goals.md volta ao que era
        raise
    b.reload()
    return nid, events


def _plan_add(args, b: Brain) -> None:
    """Cria goal/projeto (gate: exige --approval do dono, vira plan.changed + PLANNING/log.md) ou entregável (sem gate)."""
    inst, kind = b.inst, args.plcmd.removeprefix("add-")
    if kind == "project":
        owner = _resolve_people(b, [args.owner])[0] if args.owner else ""
        nid, events = _create_project(b, args.goal, args.title, owner, args.approval, args.reason,
                                      args.evidence)
        _out(args, {"id": nid, "event": events[0]},
             f"✓ {nid} criado em PLANNING/goals.md (aprovado, registrado em PLANNING/log.md e no ledger)")
        return
    if kind == "goal":
        nid, events = _create_goal(b, args.title, args.why or "", args.approval,
                                   args.reason or args.why or "novo goal", args.evidence,
                                   horizon=args.horizon or "")
        _out(args, {"id": nid, "event": events[0]},
             f"✓ {nid} criado em PLANNING/goals.md (aprovado, registrado em PLANNING/log.md e no ledger)")
        return
    if util.is_nightly():
        raise util.BrainError(f"plan {args.plcmd}: proibido no noturno — a árvore é do dono, que precisa estar presente", code=4)
    if args.project not in b.plan.projects:
        raise util.BrainError(f"projeto {args.project} não existe em PLANNING/goals.md", code=3)
    nid = planning.next_deliverable_id(b.plan, args.project)
    today = util.today().isoformat()
    path = inst.planning_file
    before = path.read_text(encoding="utf-8") if path.exists() else ""
    planning.add_deliverable(path, args.project, args.title, args.due or "", args.weight)
    try:
        ev = {"id": nid}
        _append_plan_log(inst, f"{today} · {nid} entregável criado sob {args.project}: {args.title} · "
                               "sem gate (não é goal nem projeto)")
    except util.BrainError:
        util.atomic_write(path, before)          # o ledger recusou: o goals.md volta ao que era
        raise
    b.reload()
    _out(args, {"id": nid, "event": ev}, f"✓ {nid} criado em PLANNING/goals.md")


def _plan_edit(args, b: Brain) -> None:
    """Edita goal/projeto (gate: exige --approval, vira plan.changed + PLANNING/log.md) ou entregável (sem gate)."""
    inst = b.inst
    if util.is_nightly():
        raise util.BrainError("plan edit: proibido no noturno — a árvore é do dono, que precisa estar presente", code=4)
    kind = planning.node_kind(b.plan, args.id)
    if kind is None:
        raise util.BrainError(f"{args.id} não existe em PLANNING/goals.md", code=3)
    fields = {"title": args.title, "status": args.status, "horizon": args.horizon, "why": args.why,
              "owner": args.owner, "due": args.due, "weight": args.weight}
    if args.owner:
        fields["owner"] = _resolve_people(b, [args.owner])[0]
    if not any(v is not None for v in fields.values()):
        raise util.BrainError("plan edit: nada para mudar (use --title, --status, --horizon, --why, --owner, --due, --weight)", code=3)
    approval = ""
    if kind != "deliverable":
        approval, _ = gates.verify_approval(args.approval, what=f"plan edit {kind}")
    path = inst.planning_file
    before = path.read_text(encoding="utf-8")
    changes = planning.edit_node(path, args.id, **fields)
    if not changes:
        _out(args, {"id": args.id, "changes": []}, f"{args.id}: nada mudou (goals.md já estava assim)")
        return
    what = "; ".join(f"{f}: {old} → {new}" for f, old, new in changes)
    today = util.today().isoformat()
    try:
        if kind != "deliverable":
            reason = args.reason or f"edição de {args.id}"
            ev = b.record_one({"type": "plan.changed", "by": "owner", "data": {
                "diff": f"{args.id} editado · {what}", "reason": reason, "evidence": args.evidence, "approval": approval}})
            _append_plan_log(inst, f"{today} · {args.id} editado · {what} · {reason} · evidência: {args.evidence or '—'}"
                                   f" · aprovado: \"{approval}\"")
        else:
            ev = None
            _append_plan_log(inst, f"{today} · {args.id} entregável editado · {what} · sem gate (não é goal nem projeto)")
    except util.BrainError:
        util.atomic_write(path, before)          # o ledger recusou: o goals.md volta ao que era
        raise
    b.reload()
    _out(args, {"id": args.id, "changes": changes, "event": ev},
         f"✓ {args.id} editado ({what})" + ("" if kind == "deliverable" else " · aprovado, registrado em PLANNING/log.md e no ledger"))


def _plan_remove(args, b: Brain) -> None:
    """Apaga goal/projeto do goals.md (gate: exige --approval; plan.changed + PLANNING/log.md). Só sem histórico: o
    ledger é append-only e `validate` confere cada evento contra o PLANNING — apagar um nó que eventos citam o
    quebraria. Com histórico, a saída é `plan edit --status finalizado`. O id apagado fica numa lápide (nunca reusa)."""
    inst = b.inst
    if util.is_nightly():
        raise util.BrainError("plan remove: proibido no noturno — a árvore é do dono, que precisa estar presente", code=4)
    node = ids.normalize(args.id)
    path = inst.planning_file
    before = path.read_text(encoding="utf-8") if path.exists() else ""
    out, gone, titles = planning.remove_preview(before, node)
    kind = planning.node_kind(b.plan, node)
    base = set(b.validate_events(b.read_events(), b.plan))
    broken = [p for p in b.validate_events(b.read_events(), planning.parse(out)) if p not in base]
    scope = f"{node} e o que está dentro ({', '.join(x for x in gone if x != node)})" if len(gone) > 1 else node
    if broken:
        kinds = Counter(m.group(1) for x in broken if (m := re.match(r"seq \d+ \((\S+)", x)))
        cited = ", ".join(f"{n} {t}" for t, n in kinds.most_common(4))
        raise util.BrainError(
            f"plan remove: {node} tem histórico no ledger ({len(broken)} evento(s) o citam: {cited}) — "
            f"apagar quebraria o livro-razão, que é append-only. Para tirá-lo de vista sem perder o histórico: "
            f"`brain plan edit {node} --status finalizado --approval ok` (ou congelado/depois)", code=4)
    try:
        approval, _ = gates.verify_approval(args.approval, what=f"plan remove {kind}")
    except util.BrainError as e:
        raise util.BrainError(f"{e}. Isto apagaria {scope} do goals.md", code=4) from e
    what = f"{kind} removido: {titles[0]}" + (f" (com {len(gone) - 1} item(ns) dentro: {', '.join(x for x in gone if x != node)})"
                                              if len(gone) > 1 else "")
    reason = args.reason or f"remoção de {node}"
    util.atomic_write(path, out)
    try:
        ev = b.record_one({"type": "plan.changed", "by": "owner", "data": {
            "diff": f"{node} {what}", "reason": reason, "evidence": args.evidence, "approval": approval}})
        _append_plan_log(inst, f"{util.today().isoformat()} · {node} {what} · {reason} · evidência: {args.evidence or '—'}"
                               f" · aprovado: \"{approval}\"")
    except util.BrainError:
        util.atomic_write(path, before)          # o ledger recusou: o goals.md volta ao que era
        raise
    b.reload()
    _out(args, {"id": node, "removed": gone, "event": ev},
         f"✓ {scope} apagado do goals.md · aprovado, registrado em PLANNING/log.md e no ledger (o id não volta)")


def _append_plan_log(inst, line: str) -> None:
    path = inst.planning_log
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def cmd_progress(args, b: Brain) -> None:
    gates.require_owner_present(f"progress {args.node}")
    ev = b.record_one({"type": "progress.declared", "id": args.node, "by": "owner",
                       "data": {"pct": args.pct, "note": args.note}})
    _out(args, ev, f"✓ {args.node} progresso declarado: {args.pct}%")


def cmd_add(args, b: Brain) -> None:
    src = args.file_opt or args.file
    try:
        raw = Path(src).read_text(encoding="utf-8") if src and src != "-" else sys.stdin.read()
    except (OSError, UnicodeDecodeError) as e:
        raise util.BrainError(f"add: não consegui ler {src}: {e}", code=1) from e
    try:
        items = json.loads(raw)
    except json.JSONDecodeError as e:
        raise util.BrainError(f"add: JSON inválido ({e}) — nada gravado", code=4) from e
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
        raise util.BrainError("add: o lote é um objeto JSON ou uma lista de objetos (um por evento) — nada gravado", code=4)
    if any(x.get("type") == "deliverable.updated" for x in items):
        # o estado do entregável mora no goals.md: evento sem o checkbox seria desfeito na próxima colheita,
        # gravado como edição do dono
        raise util.BrainError("add: deliverable.updated não entra por lote — use `brain plan deliverable` "
                              "(atualiza o goals.md e o ledger juntos); nada gravado", code=4)
    gates_hit = sorted({x.get("type") for x in items} & schema.OWNER_ONLY)
    if gates_hit:
        # aprovação/gate tem porta própria (outbox approve, focus approve, plan log, opportunity promote…), que
        # confere a fala literal do dono; pelo lote o agente forjaria um "by": "owner"
        raise util.BrainError(f"add: {', '.join(gates_hit)} não entra por lote — use o comando da porta; nada gravado",
                              code=4)
    if util.is_agent() or util.is_nightly():
        # feedback.pushed/retracted/withdrawn/failed/synced não estão em OWNER_ONLY; by=owner/system no lote
        # forjaria publicação ou retratação (#224).
        forged = sorted({x.get("type") for x in items
                         if str(x.get("type") or "").startswith("feedback.")
                         and x.get("by") in ("owner", "system")})
        if forged:
            raise util.BrainError(
                f"add: {', '.join(forged)} com by do dono ou do sistema não entra por lote neste processo — nada gravado",
                code=4)
    for it in items:
        schema.require_due_decision({"by": "agent", **{k: v for k, v in it.items() if v not in (None, "")}})
        dupes.require_checked(it, b.state)
    recorded = b.record(items)
    _out(args, recorded, "\n".join(f"✓ {e['type']} {e.get('id', '')}" for e in recorded))


def cmd_validate(args, b: Brain) -> None:
    problems = b.validate_all()
    warnings = b.plan.warnings
    for w in warnings:
        print(f"⚠ PLANNING: {w}")
    for p in problems:
        print(f"✗ {p}")
    if problems:
        raise SystemExit(4)
    for alias, ids in people.alias_collisions(b.state):
        print(f"⚠ alias ambíguo '{alias}': {', '.join(ids)}")
    print(f"✓ ledger íntegro ({len(b.state.events)} eventos)")


def cmd_status(args, b: Brain) -> None:
    from . import model
    m = model.build(b)
    c = m["counts"]
    inbox = [p for p in b.inst.inbox.glob("*") if p.is_file() and p.name != ".keep.md"]
    payload = {**c, "inbox": len(inbox), "events": len(b.state.events)}
    _out(args, payload,
         f"minhas abertas {c['mine_open']} (atrasadas {c['mine_overdue']}, 7d {c['mine_due_7d']}) · "
         f"aguardando outros {c['waiting_open']} · conquistas 30d {c['wins_30d']} · "
         f"propostas {c['proposals_open']} · rascunhos {c['outbox_pending']} · inbox {len(inbox)}")


def cmd_search(args, b: Brain) -> None:
    from . import search
    hits = search.search(b, args.query, limit=args.limit)
    text = "\n".join(f"[{h['kind']}] {h['id']} · {h['title']} · {h.get('date') or ''}" for h in hits)
    if hits and hits[0].get("match") == "parcial":
        text = "(nenhum resultado com todos os termos — mostrando os que casam com algum)\n" + text
    _out(args, hits, text or "não consta")


def cmd_query(args, b: Brain) -> None:
    from . import index
    path = index.db_path(b.inst)
    if not path.exists():
        index.update(b)                                   # primeira consulta constroi o índice
    if not path.exists():
        raise util.BrainError("índice indisponível — rode `brain index rebuild`", code=3)
    with index.connect(path, ro=True) as con:
        if args.qcmd == "actions":
            rows = index.query_actions(con, open=not args.all, overdue=args.overdue,
                                       due_within=args.due_within, person=args.person,
                                       project=args.project, blocked=args.blocked,
                                       limit=args.limit, **{"list": args.list})
        elif args.qcmd == "decisions":
            rows = index.query_decisions(con, project=args.project, person=args.person,
                                         since=args.since, active=args.active)
        elif args.qcmd == "person":
            rows = [p for p in filter(None, (index.query_person(con, ref) for ref in [args.ref]))]
        elif args.qcmd == "entity":
            rows = [r for r in filter(None, (index.query_entity(con, e) for e in [args.ref]))]
            if rows and not rows[0].get("found"):
                _out(args, rows[0], f"não consta: {args.ref}")
                return
        else:
            rows = index.query_sql(con, args.stmt)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    if not rows:
        print("não consta")
        return
    default_fields = {"actions": "id,title,owner,list,due,status", "decisions": "id,title,date,status",
                      "person": "id,name,role,actions_open,actions_overdue", "entity": None}.get(args.qcmd)
    fields = [f.strip() for f in (getattr(args, "fields", "") or "").split(",") if f.strip()]
    for r in rows:
        keys = fields or (default_fields and default_fields.split(",")) or [k for k in r if k not in ("data", "aliases", "entity", "found")]
        print(" · ".join(str(r.get(k)) if r.get(k) is not None else "-" for k in keys))


def cmd_index(args, brain) -> None:
    from . import index
    if args.icmd == "rebuild":
        st = index.rebuild(brain)
    else:
        st = index.update(brain) if args.icmd == "update" else index.status(brain)
    lvl = "✓" if st.get("ok") else "⚠"
    print(f"{lvl} índice: {st['detail']}"
          + (f" · {st['events']} eventos · last_seq {st.get('last_seq')}" if st.get("ok") else ""))


def cmd_render(args, b: Brain) -> None:
    from . import render
    report = render.render_all(b, do_harvest=not args.no_harvest)
    _out(args, report, render.summary(report))
    if args.open:
        render.open_dashboard(b, args.open)


def cmd_open(args, b: Brain) -> None:
    """O clique no app Brain: a configuração guiada enquanto a instância não está pronta; depois, o painel."""
    from . import onboard, render
    if args.setup or onboard.needed(b):
        if render.open_onboarding(b):
            return
        # o painel não substitui a configuração: sem ponte não há como gravar — falha visível (o app mostra o aviso)
        raise util.BrainError("a ponte local não subiu, então a configuração guiada não abriu — detalhe em "
                              "vault/logs/serve.log (ou rode `./brain serve` e tente de novo)", code=5)
    report = render.render_all(b)
    print(render.summary(report))
    render.open_dashboard(b, args.panel)


def cmd_files(args, b: Brain) -> None:
    from . import gates, opener
    # --ide escolhe o programa que recebe o arquivo do vault: só o dono presente.
    if args.ide is not None:
        gates.require_owner_present("escolher o programa que abre arquivos")
    changed = opener.set_prefs(b.inst, args.mode, args.ide)
    print("✓ abertura gravada: " + ", ".join(changed) if changed else "abertura já estava assim")


def cmd_sync(args, b: Brain) -> None:
    from . import harvest
    evs = harvest.run(b)
    _out(args, evs, "\n".join(f"✓ {e['type']} {e['id']} (edição do dono)" for e in evs)
         or "nenhuma edição do dono para colher")


def cmd_focus(args, b: Brain) -> None:
    from . import focus
    focus.cli(args, b)


def cmd_outbox(args, b: Brain) -> None:
    from . import outbox
    outbox.cli(args, b)


def cmd_share(args, b: Brain) -> None:
    from . import share
    share.cli_export(args, b)


def cmd_publish(args, b: Brain) -> None:
    from . import share
    share.cli_publish(args, b)


def cmd_snapshot(args, b: Brain) -> None:
    from . import snapshot
    snapshot.cli(args, b)


def cmd_repos(args, b: Brain) -> None:
    from . import repos
    repos.cli(args, b)


def cmd_note(args, b: Brain) -> None:
    from . import notes
    notes.cli(args, b)


def cmd_raw(args, b: Brain) -> None:
    from . import rawsort
    rawsort.cli(args, b)


def cmd_seed(args, b: Brain) -> None:
    from . import seed
    seed.cli(args, b)


def cmd_pdf(args, b: Brain) -> None:
    from . import pdf
    pdf.cli(args, b)


def cmd_video(args, b: Brain) -> None:
    from . import video
    video.cli(args, b)


def cmd_doctor(args, b: Brain) -> None:
    from . import doctor
    doctor.cli(args, b)


def cmd_route(args, b: Brain) -> None:
    """Roteia a pergunta (Fase 4.5): classificação + perna ledger — o /ask e o eval usam o mesmo."""
    from . import route
    c = route.classify(args.query)
    lines = route.ledger_lines(args.query) if c["route"] == "ledger" else []
    if args.json:
        print(json.dumps({**c, "lines": lines}, ensure_ascii=False, indent=2))
        return
    dest = c["route"] or ("literal" if c.get("literal") else "contexto")
    print(f"rota: {dest}" + (f" — {c['why']}" if c["why"] else ""))
    if c.get("literal"):
        print("sinal literal: trechos de origem (1–2 itens no hook)")
    for ln in lines:
        print(f"- {ln}")


def cmd_memory(args, b: Brain) -> None:
    from . import memory
    memory.cli(args, b)


def cmd_harness(args, b: Brain) -> None:
    from . import harness
    hcmd = getattr(args, "hcmd", "")
    if hcmd == "connect":
        recall = not getattr(args, "no_recall", False)
        mcp = not getattr(args, "no_mcp", False)
        results = harness.connect(b, args.agents, recall=recall, mcp=mcp)
        lines = harness.format_connect_lines(results)
        _out(args, results, "\n".join(lines))
        if results and not any(r.get("ok") for r in results):
            raise SystemExit(1)
    elif hcmd == "disconnect":
        results = harness.disconnect(b, args.agents)
        lines = []
        for r in results:
            a = r["agent"]
            m = r.get("mcp") or {}
            lines.append(
                f"✓ {a}: canal MCP desconectado"
                + (" · servidor MCP removido" if m.get("ok") else (f" · MCP: {m.get('hint')}" if m.get("hint") else ""))
                + (" · hook de recall desligado" if a == "claude-code" else "")
            )
        _out(args, results, "\n".join(lines))
    elif hcmd == "status":
        st = harness.status(b)
        lines = [
            f"{'✓' if info['mcp'] else ('○' if info['detected'] else '–')} {name}: "
            + ("detectado" if info["detected"] else "não detectado")
            + " · MCP " + ("registrado" if info["mcp"] else "ausente")
            for name, info in st.items()
        ]
        _out(args, st, "\n".join(lines))


def cmd_mcp(args, b: Brain) -> None:
    from . import mcp_server
    mcp_server.serve(b)


def cmd_nightly(args, b: Brain) -> None:
    from . import runner
    runner.nightly(b, skip_agent=args.skip_agent)


def cmd_schedule(args, b: Brain) -> None:
    from . import runner
    runner.schedule_cli(args, b)


def cmd_backup(args, b: Brain) -> None:
    from . import backup
    backup.cli(args, b)


def cmd_watch(args, b) -> None:
    from . import watch
    watch.cli(args, b)


def cmd_migrate(args, b) -> None:
    from . import migrate_ids
    migrate_ids.cli(args, b)


def cmd_agent(args, b) -> None:
    from . import config, perms
    if args.agcmd == "permissions":
        if args.check:
            st = perms.status(b.inst)
            _out(args, st, f"estático: {st['static']} · local: {st['local']}"
                 + (f" · faltam {len(st['missing'])}: {', '.join(st['missing'][:4])}" if st["missing"] else ""))
            if st["static"] != "ok" or st["local"] != "ok":
                raise SystemExit(1)
            return
        res = perms.sync(b.inst)
        _out(args, res, f"{'✓ gravado' if res['changed'] else '= já em dia'}: .claude/settings.local.json — "
             f"{res['allow']} MCP liberadas · {res['directories']} pastas (sessões novas do Claude Code leem na abertura)")
        return
    gates.require_owner_present("agent allow")
    rule, existed = config.add_allow(b.inst, args.rule, args.scope)
    perms.try_sync(config.load(b.inst.root))   # a regra vale também no chat: um "liberar sempre" só
    table = config.ALLOW_SCOPES[args.scope]
    _out(args, {"rule": rule, "scope": args.scope, "existed": existed},
         f"= {rule} já estava em [{table[0]}].{table[1]}" if existed else f"✓ {rule} liberada em [{table[0]}].{table[1]} (config/brain.toml)")


def cmd_tui(args, b) -> None:
    from . import tui
    tui.cli(args, b)


def cmd_setup(args, b) -> None:
    from . import setup
    setup.cli(args, b)


def cmd_serve(args, b) -> None:
    from . import serve
    raise SystemExit(serve.serve(b.inst, port=args.port, open_browser=args.open))


def cmd_update(args, b) -> None:
    from . import upstream
    upstream.cli_update(args, b)


def cmd_app(args, b) -> None:
    from . import launcher
    launcher.cli(args)


def cmd_upstream(args, b) -> None:
    from . import upstream
    upstream.cli_upstream(args, b)


# ── parser ──────────────────────────────────────────────────────────────────
def _flat_memory_providers(slot: str) -> list[str]:
    """Provedores do slot que as flags planas do `memory setup` (`--provider` · `--embeddings` · `--reranker`)
    conseguem expressar: o registro inteiro menos `custom`, que exige model + base_url sem flag que os leve
    (`setup.validate_memory_setup`). O formulário `memory.mode` oferece o mesmo cardápio
    (`forms.memory_provider_options`); um teste cruza os dois."""
    return [p for p in providers.PROVIDERS[slot] if p != "custom"]


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="brain", description="Segundo Cérebro v2 — livro-razão, views e portas.")
    ap.add_argument("--version", action="version", version=f"brain {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="semeia o vault a partir de template/ (nunca sobrescreve)")
    p.add_argument("--owner-name", help="seu nome (o id sai dele); sem isso, o `brain setup` pergunta")
    p.add_argument("--owner-id", help="só para forçar um id; por padrão é gerado do nome")
    p.add_argument("--alias", action="append")
    p.add_argument("--email")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("person", help="pessoas e aliases")
    ps = p.add_subparsers(dest="pcmd", required=True)
    x = ps.add_parser("add")
    x.add_argument("name")
    x.add_argument("--id")
    x.add_argument("--alias", action="append")
    x.add_argument("--role")
    x.add_argument("--relation")
    x.add_argument("--email")
    _fact_opts(x)
    x = ps.add_parser("alias")
    x.add_argument("id")
    x.add_argument("aliases", nargs="+")
    _fact_opts(x)
    x = ps.add_parser("update")
    x.add_argument("id")
    for f in ("--name", "--role", "--relation", "--email"):
        x.add_argument(f)
    _fact_opts(x)
    x = ps.add_parser("merge", help="funde uma ficha duplicada em outra (a duplicada é aposentada)")
    x.add_argument("id", help="ficha duplicada, que deixa de existir")
    x.add_argument("--into", required=True, help="ficha que fica")
    x.add_argument("--reason")
    _fact_opts(x)
    x = ps.add_parser("resolve")
    x.add_argument("text")
    x.add_argument("--json", action="store_true")
    x = ps.add_parser("list")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_person)

    p = sub.add_parser("action", help="ações TASK-####")
    acs = p.add_subparsers(dest="acmd", required=True)
    x = acs.add_parser("open")
    x.add_argument("title")
    x.add_argument("--owner", help="id/alias do dono da ação (padrão: você)")
    x.add_argument("--list", choices=["mine", "waiting", "watching"])
    x.add_argument("--due")
    x.add_argument("--due-suggested", action="store_true",
                   help="o prazo é sugestão do agente (--by agent); aparece em roxo até o dono definir/confirmar")
    x.add_argument("--due-reason", help="por que essa data (com --due-suggested)")
    x.add_argument("--due-none-reason", help="agente, sem --due: por que não há base para sugerir prazo ('não consta')")
    x.add_argument("--effort", help="90m · 2h · 1h30 · 1d")
    x.add_argument("--project")
    x.add_argument("--deliverable")
    x.add_argument("--blocked-by")
    x.add_argument("--unblocks")
    x.add_argument("--people", action="append", help="pessoas envolvidas (ids/aliases, vírgula)")
    x.add_argument("--priority", choices=["alta", "normal", "baixa"])
    x.add_argument("--link")
    x.add_argument("--origin")
    x.add_argument("--force", action="store_true",
                   help="grava mesmo parecida com outra (você conferiu: é outra ação); o par fica julgado")
    _fact_opts(x)
    x = acs.add_parser("update")
    x.add_argument("id")
    x.add_argument("--note")
    x.add_argument("--status", choices=["aberta", "fazendo", "aguardando"])
    x.add_argument("--title")
    x.add_argument("--owner")
    x.add_argument("--list", choices=["mine", "waiting", "watching"])
    x.add_argument("--due")
    x.add_argument("--due-suggested", action="store_true",
                   help="o prazo é sugestão do agente (--by agent); aparece em roxo até o dono definir/confirmar")
    x.add_argument("--due-reason", help="por que essa data (com --due-suggested)")
    x.add_argument("--confirm-due", action="store_true",
                   help="dono aceita o prazo sugerido como está (--by owner)")
    x.add_argument("--clear-due", action="store_true")
    x.add_argument("--park", action="store_true",
                   help='"depois": adia de propósito (--by owner); sai do foco e da vista "esta semana" e não conta como atrasada')
    x.add_argument("--unpark", action="store_true", help='tira de "depois" (--by owner)')
    x.add_argument("--effort")
    x.add_argument("--project")
    x.add_argument("--deliverable")
    x.add_argument("--blocked-by")
    x.add_argument("--unblocks")
    x.add_argument("--people", action="append")
    x.add_argument("--priority", choices=["alta", "normal", "baixa"])
    _fact_opts(x)
    x = acs.add_parser("close")
    x.add_argument("id")
    x.add_argument("--how")
    x.add_argument("--outcome", help="resultado observável (vira entrega se houver projeto)")
    x.add_argument("--delivery", action="store_true", help="força registro em entregas")
    x.add_argument("--delivery-title")
    x.add_argument("--evidence")
    _fact_opts(x)
    for name in ("drop", "reopen"):
        x = acs.add_parser(name)
        x.add_argument("id")
        x.add_argument("--reason", required=True)
        if name == "drop":
            x.add_argument("--duplicate-of", help="descartada por ser duplicada desta ação (TASK-####)")
        _fact_opts(x)
    x = acs.add_parser("dupes", help="ações parecidas: pares abertos ainda não julgados, ou candidatos para um título novo")
    x.add_argument("--title", help="título de uma ação que vai nascer (checa antes de criar)")
    x.add_argument("--project")
    x.add_argument("--deliverable")
    x.add_argument("--people", action="append")
    x.add_argument("--link")
    x.add_argument("--threshold", type=float, help=f"similaridade mínima (padrão {dupes.CANDIDATE})")
    x.add_argument("--json", action="store_true")
    x = acs.add_parser("not-dup", help="marca um par como ações diferentes (sai da varredura)")
    x.add_argument("id")
    x.add_argument("other")
    x.add_argument("--reason", required=True)
    _fact_opts(x)
    x = acs.add_parser("merge", help="unifica: ID é descartada e passa pessoas/link/prazo/bloqueios para --into (dono)")
    x.add_argument("id", help="a duplicada (sai)")
    x.add_argument("--into", required=True, help="a ação que fica")
    x.add_argument("--title", help="novo título para a que fica")
    x.add_argument("--reason")
    _fact_opts(x)
    x = acs.add_parser("show")
    x.add_argument("id")
    x.add_argument("--json", action="store_true")
    x = acs.add_parser("list")
    x.add_argument("--list", choices=["mine", "waiting", "watching"])
    x.add_argument("--project")
    x.add_argument("--owner")
    x.add_argument("--undated", action="store_true", help="abertas (mine/waiting) sem prazo — fila para sugerir prazo")
    x.add_argument("--all", action="store_true")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_action)

    p = sub.add_parser("decision", help="decisões DEC-####")
    ds = p.add_subparsers(dest="dcmd", required=True)
    x = ds.add_parser("add")
    x.add_argument("title")
    x.add_argument("--decided-by", action="append", required=True, help="quem decidiu (ids/aliases)")
    x.add_argument("--project")
    x.add_argument("--context")
    x.add_argument("--rationale")
    x.add_argument("--supersedes")
    _fact_opts(x)
    x = ds.add_parser("supersede")
    x.add_argument("id")
    x.add_argument("--by-decision")
    x.add_argument("--reason", required=True)
    _fact_opts(x)
    x = ds.add_parser("list")
    x.add_argument("--project")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_decision)

    p = sub.add_parser("delivery", help="entregas WIN-#### (conquistas)")
    p.add_argument("title")
    p.add_argument("--ref", help="TASK-#### / PROJ-# / PROJ-#.# / GOAL-#")
    p.add_argument("--result")
    p.add_argument("--evidence")
    p.add_argument("--impact")
    _fact_opts(p)
    p.set_defaults(fn=cmd_delivery)

    p = sub.add_parser("artifact", help="registra artefato do PROCESSED (idempotência do /dump)")
    p.add_argument("path")
    p.add_argument("--kind", required=True, choices=["reuniao", "documento", "nota", "conector"])
    p.add_argument("--title", required=True)
    p.add_argument("--raw", help="arquivo bruto no RAW (idempotência por fonte)")
    p.add_argument("--people", action="append")
    p.add_argument("--projects")
    p.add_argument("--summary")
    p.add_argument("--link", help="PROC-####/OPP-#### a que o artefato pertence (ex.: leitura de playbook)")
    p.add_argument("--deliverable", help="PROJ-#.# que o artefato sustenta; o projeto dele entra em --projects sozinho")
    _fact_opts(p)
    p.set_defaults(fn=cmd_artifact)

    p = sub.add_parser("proposal", help="propostas PROP-#### (o dono aceita/rejeita)")
    rs = p.add_subparsers(dest="rcmd", required=True)
    x = rs.add_parser("add")
    x.add_argument("--kind", required=True, choices=sorted(schema.PROPOSAL_KINDS))
    x.add_argument("--summary", required=True)
    x.add_argument("--target")
    x.add_argument("--into", help="descartar-acao/unificar-acao: a ação que fica (--target é a duplicada)")
    x.add_argument("--evidence")
    x.add_argument("--issue-title", help="framework: título PÚBLICO da issue (sem dado do dono nem IDs do vault)")
    x.add_argument("--issue-body", help="framework: corpo PÚBLICO da issue no molde (`brain feedback template --kind "
                                        "framework`) — o dono aceita vendo este texto")
    x.add_argument("--issue-body-file", help="o mesmo, de um arquivo (headless não passa heredoc)")
    _fact_opts(x)
    for name in ("accept", "reject"):
        x = rs.add_parser(name)
        x.add_argument("id")
        x.add_argument("--quote", required=True, help="a resposta literal do dono")
        if name == "accept":
            x.add_argument("--text-sha", default="",
                           help="framework: hash do texto público (título + corpo) que você viu")
        x.add_argument("--json", action="store_true")
    x = rs.add_parser("list")
    x.add_argument("--all", action="store_true")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_proposal)

    p = sub.add_parser("review", help="fila de revisão unificada (listagem derivada e aceite em lote)")
    rvs = p.add_subparsers(dest="rvcmd", required=True)
    x = rvs.add_parser("list", help="lista itens pendentes de revisão nas 6 fontes")
    x.add_argument("--kind", choices=["proposal", "outbox", "publish", "ask", "focus", "dupe"],
                   help="filtra por categoria da fila")
    x.add_argument("--json", action="store_true")
    x = rvs.add_parser("accept", help="aceita propostas PROP-#### em lote (portas e individuais são recusadas)")
    x.add_argument("ids", nargs="+", help="IDs das propostas (ex.: PROP-0001 PROP-0002)")
    x.add_argument("--quote", required=True, help="aprovação literal do dono")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_review)

    p = sub.add_parser("plan", help="PLANNING: árvore, estado factual, log do gate")
    pls = p.add_subparsers(dest="plcmd", required=True)
    x = pls.add_parser("show")
    x.add_argument("--json", action="store_true")
    x = pls.add_parser("deliverable")
    x.add_argument("id")
    x.add_argument("--status", required=True, choices=["nao-iniciado", "em-andamento", "feito", "cancelado"])
    x.add_argument("--evidence")
    _fact_opts(x)
    x = pls.add_parser("log", help="registra mudança APROVADA de goal/projeto")
    x.add_argument("--diff", required=True)
    x.add_argument("--reason", required=True)
    x.add_argument("--evidence")
    x.add_argument("--approval", required=True, help="resposta literal do dono (ex.: 'ok')")
    x.add_argument("--json", action="store_true")
    x = pls.add_parser("add-goal", help="cria goal (GATE: exige --approval)")
    x.add_argument("title")
    x.add_argument("--horizon", help="AAAA-MM-DD")
    x.add_argument("--why", help="por quê: o que isto destrava")
    x = pls.add_parser("add-project", help="cria projeto sob um goal (GATE: exige --approval)")
    x.add_argument("goal")
    x.add_argument("title")
    x.add_argument("--owner", help="id ou alias da pessoa dona")
    x = pls.add_parser("edit", help="edita goal/projeto (GATE: exige --approval) ou entregável (sem gate)")
    x.add_argument("id", help="GOAL-# · PROJ-# · PROJ-#.#")
    x.add_argument("--title")
    x.add_argument("--status", help="goal/projeto: ativo · congelado · depois · finalizado (o antigo fechado vale)")
    x.add_argument("--horizon", help="goal: AAAA-MM-DD (vazio remove)")
    x.add_argument("--why", help="goal: por quê (vazio remove)")
    x.add_argument("--owner", help="projeto: id ou alias da pessoa dona (vazio remove)")
    x.add_argument("--due", help="entregável: AAAA-MM-DD (vazio remove)")
    x.add_argument("--weight", type=int, help="entregável: inteiro a partir de 1")
    x = pls.add_parser("remove", help="apaga goal/projeto sem histórico no ledger (GATE: exige --approval)")
    x.add_argument("id", help="GOAL-# · PROJ-# (com o que mora dentro)")
    x = pls.add_parser("add-deliverable", help="cria entregável num projeto (sem gate)")
    x.add_argument("project")
    x.add_argument("title")
    x.add_argument("--due", help="AAAA-MM-DD")
    x.add_argument("--weight", type=int, default=1)
    for x in [pls.choices["add-goal"], pls.choices["add-project"], pls.choices["edit"], pls.choices["remove"]]:
        x.add_argument("--reason", help="motivo (padrão: derivado)")
        x.add_argument("--evidence")
        x.add_argument("--approval", help="resposta literal do dono (ex.: 'ok')")
    for x in [pls.choices["add-goal"], pls.choices["add-project"], pls.choices["add-deliverable"], pls.choices["edit"],
              pls.choices["remove"]]:
        x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_plan)

    from . import ask, cli_portfolio, feedback, oppdrive, services as services_cmd
    cli_portfolio.add_parsers(sub)
    ask.add_parsers(sub)
    oppdrive.add_parsers(sub)
    feedback.add_parsers(sub)
    services_cmd.add_parsers(sub)

    p = sub.add_parser("progress", help="progresso DECLARADO pelo dono (GOAL-#/PROJ-#)")
    p.add_argument("node")
    p.add_argument("pct", type=int)
    p.add_argument("--note")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_progress)

    p = sub.add_parser("add", help="lote de eventos JSON (arquivo ou stdin) — usado pelo /dump")
    p.add_argument("file", nargs="?", default="-")
    p.add_argument("--file", dest="file_opt", help="o lote num arquivo (escreva com a ferramenta Write: heredoc e pipe não passam no allowlist `Bash(./brain:*)`)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_add)

    p = sub.add_parser("validate", help="revalida o ledger inteiro + PLANNING + aliases")
    p.set_defaults(fn=cmd_validate)

    p = sub.add_parser("status", help="contagens rápidas")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("search", help="busca no ledger + artefatos (sem LLM)")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_search)

    p = sub.add_parser("query", help="consultas estruturadas pelo índice SQLite (estado: prazo, atraso, quem deve)")
    qs = p.add_subparsers(dest="qcmd", required=True)
    x = qs.add_parser("actions")
    x.add_argument("--all", action="store_true", help="inclui fechadas/descartadas")
    x.add_argument("--overdue", action="store_true")
    x.add_argument("--due-within", type=int, dest="due_within")
    x.add_argument("--person", help="id ou alias (tabela aliases)")
    x.add_argument("--project")
    x.add_argument("--list", choices=["mine", "waiting", "watching"])
    x.add_argument("--blocked", action="store_true")
    x.add_argument("--fields", help="ex.: id,title,due,owner")
    x.add_argument("--limit", type=int, default=50)
    x.add_argument("--json", action="store_true")
    x = qs.add_parser("decisions")
    x.add_argument("--project")
    x.add_argument("--person")
    x.add_argument("--since")
    x.add_argument("--active", action="store_true")
    x.add_argument("--json", action="store_true")
    x = qs.add_parser("person")
    x.add_argument("ref", help="id ou alias")
    x.add_argument("--json", action="store_true")
    x = qs.add_parser("entity")
    x.add_argument("ref", help="TASK/DEC/WIN/PROC/OPP/GOAL/PROJ (+ prefixos antigos)")
    x.add_argument("--json", action="store_true")
    x = qs.add_parser("sql", help="SELECT somente-leitura, ≤500 linhas")
    x.add_argument("stmt")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_query)

    p = sub.add_parser("index", help="projeção SQLite do ledger (FRESH/_index — derivada, rebuild a qualquer momento)")
    isub = p.add_subparsers(dest="icmd", required=True)
    isub.add_parser("rebuild")
    isub.add_parser("update")
    isub.add_parser("status")
    p.set_defaults(fn=cmd_index)

    p = sub.add_parser("open", help="abre o Brain: a configuração guiada na primeira vez, depois o painel")
    p.add_argument("panel", nargs="?", default="execucao", choices=["execucao", "portfolio"])
    p.add_argument("--setup", action="store_true", help="abre a configuração guiada mesmo com a instância pronta")
    p.set_defaults(fn=cmd_open)

    p = sub.add_parser("render", help="colhe edições do dono e regenera TODAS as views (sem LLM)")
    p.add_argument("--no-harvest", action="store_true")
    p.add_argument("--open", nargs="?", const="execucao", choices=["execucao", "portfolio"],
                   help="abre no navegador o painel da face Execução (padrão) ou o mapa de oportunidades (portfolio)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_render)

    p = sub.add_parser("files", help="como o painel abre um arquivo do vault")
    fs = p.add_subparsers(dest="fcmd", required=True)
    x = fs.add_parser("set", help="grava [open]: mode auto|ide|brain e o editor padrão")
    x.add_argument("--mode", required=True, choices=["auto", "ide", "brain"])
    x.add_argument("--ide", default=None, help="aplicativo padrão (vazio mantém o atual se omitido)")
    x.set_defaults(fn=cmd_files)

    p = sub.add_parser("sync", help="só colhe edições do dono (checkbox/status/goals.md)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_sync)

    p = sub.add_parser("focus", help="planejador de foco + porta do calendário")
    fs = p.add_subparsers(dest="fcmd", required=True)
    x = fs.add_parser("plan")
    x.add_argument("--days", type=int)
    x.add_argument("--busy-file", help="JSON de eventos (snapshot do calendário)")
    x.add_argument("--json", action="store_true")
    x = fs.add_parser("approve")
    x.add_argument("id")
    x.add_argument("--quote", required=True)
    x = fs.add_parser("apply")
    x.add_argument("id")
    x.add_argument("--mode", choices=["google", "ics"])
    x = fs.add_parser("sync")
    x.add_argument("--dry-run", action="store_true")
    x = fs.add_parser("show")
    x.add_argument("id", nargs="?")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_focus)

    p = sub.add_parser("outbox", help="mensagens MSG-#### (Slack) — rascunho → aprovação → envio")
    os_ = p.add_subparsers(dest="ocmd", required=True)
    x = os_.add_parser("draft")
    x.add_argument("--to", required=True, help="id de pessoa ou #canal (precisa estar na allowlist)")
    x.add_argument("--text", required=True)
    x.add_argument("--ref")
    x.add_argument("--why")
    x.add_argument("--channel", default="slack")
    for name in ("show", "approve", "sent", "failed", "cancel"):
        x = os_.add_parser(name)
        x.add_argument("id")
        if name == "approve":
            x.add_argument("--quote", required=True, help="resposta literal do dono (ex.: 'enviar 1')")
        if name == "sent":
            x.add_argument("--link")
        if name == "failed":
            x.add_argument("--error", required=True)
        if name == "cancel":
            x.add_argument("--reason")
        x.add_argument("--json", action="store_true")
    x = os_.add_parser("list")
    x.add_argument("--all", action="store_true")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_outbox)

    p = sub.add_parser("share", help="exporta página compartilhável (HTML/MD) em vault/reports/share/")
    p.add_argument("kind", choices=["project", "goal", "status", "period", "portfolio", "opportunity"])
    p.add_argument("target", nargs="?", help="PROJ-#/GOAL-# · AAAA-MM-DD:AAAA-MM-DD · OPP-#### (opportunity)")
    p.add_argument("--area", help="portfolio: só uma área (id, nome ou alias)")
    p.add_argument("--format", choices=["html", "md"], default="html")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_share)

    p = sub.add_parser("publish", help="porta de publicação no espaço do time (aprovação por publicação)")
    pbs = p.add_subparsers(dest="pbcmd", required=True)
    x = pbs.add_parser("request")
    x.add_argument("report")
    x.add_argument("--to", required=True, help="slack:#canal | drive:<pasta> (configurado em [publish])")
    x = pbs.add_parser("approve")
    x.add_argument("id")
    x.add_argument("--quote", required=True)
    x = pbs.add_parser("done")
    x.add_argument("id")
    x.add_argument("--link")
    x = pbs.add_parser("cancel")
    x.add_argument("id")
    x = pbs.add_parser("list")
    for sp in pbs.choices.values():
        sp.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_publish)

    p = sub.add_parser("snapshot", help="grava leitura de MCP na inbox (dedup por hash)")
    p.add_argument("--key", required=True, help="identidade estável da fonte (ex.: jira-me)")
    p.add_argument("--prefix", help="prefixo do arquivo (jira, gmail, gcal…)")
    p.add_argument("--ext", default="md", choices=["md", "json", "txt", "csv"])
    p.add_argument("--file", help="conteúdo (padrão: stdin)")
    p.add_argument("--fail", metavar="ERRO", help="registra falha do pull em vez de conteúdo")
    p.add_argument("--item", help="arquivo/subpasta de uma pasta observada (id estável, ex.: id do Drive): hash próprio por item")
    p.add_argument("--rev", help="revisão do item (ex.: modifiedTime do Drive); igual ao último pull = nada a ler")
    p.add_argument("--name", help="nome legível do item (só para o nome do arquivo na inbox)")
    p.add_argument("--check", action="store_true", help="só pergunta se --rev já foi lido (não grava, não lê conteúdo)")
    p.add_argument("--empty", action="store_true",
                   help="a leitura funcionou e a janela não tem nada novo (window=auto): registra o pull sem gravar arquivo")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_snapshot)

    p = sub.add_parser("repos", help="fonte kind=github: commits novos dos clones locais → snapshot por repo na inbox")
    rs = p.add_subparsers(dest="rcmd", required=True)
    x = rs.add_parser("pull", help="git fetch + lê cada repo da pasta `path`: 1ª vez o repo inteiro, depois só commit novo")
    x.add_argument("key", help="fonte do watch.toml (kind = \"github\")")
    x.add_argument("--fetch", action=argparse.BooleanOptionalAction, default=None,
                   help="git fetch antes de ler (padrão: sim, salvo `fetch = \"false\"` na fonte)")
    x.add_argument("--full", action="store_true", help="relê o repositório inteiro (histórico, árvore, documentos)")
    x.add_argument("--json", action="store_true")
    x = rs.add_parser("list", help="repositórios que a fonte enxerga")
    x.add_argument("key")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_repos)

    p = sub.add_parser("pdf", help="lê um PDF sem poppler: texto por página ou PNGs (pdftotext/pdftoppm → PDFKit do macOS → pypdf)")
    ps = p.add_subparsers(dest="pcmd", required=True)
    x = ps.add_parser("text", help="texto, com `=== PÁGINA n ===` entre as páginas")
    x.add_argument("file")
    x.add_argument("--pages", help="ex.: 1-3,5 (padrão: todas)")
    x = ps.add_parser("render", help="PNG de cada página, para PDF escaneado (o agente lê a imagem)")
    x.add_argument("file")
    x.add_argument("--pages", help="ex.: 1-3,5 (padrão: todas)")
    x.add_argument("--out", help="pasta de saída (padrão: temporária)")
    x.add_argument("--dpi", type=int, default=110)
    p.set_defaults(fn=cmd_pdf)

    p = sub.add_parser("video", help="analisa vídeo/áudio no dispositivo (macOS 26+): transcrição por idioma e quadros amostrados")
    vs = p.add_subparsers(dest="vcmd", required=True)
    x = vs.add_parser("transcribe", help="texto com `[hh:mm:ss]`; vários idiomas = escolhe o falado em cada minuto")
    x.add_argument("file")
    x.add_argument("--locales", default="pt-BR", help="ex.: pt-BR,es-MX (reunião bilíngue)")
    x.add_argument("--start", type=float, default=0, help="início em segundos")
    x.add_argument("--length", type=float, default=0, help="duração em segundos (padrão: até o fim)")
    x.add_argument("--out", help="grava o texto neste arquivo (padrão: stdout)")
    x = vs.add_parser("frames", help="PNG a cada N segundos (slides, tela compartilhada); o agente lê as imagens")
    x.add_argument("file")
    x.add_argument("--every", type=int, default=150)
    x.add_argument("--width", type=int, default=900)
    x.add_argument("--start", type=float, default=0)
    x.add_argument("--end", type=float, default=0)
    x.add_argument("--out", help="pasta de saída (padrão: temporária)")
    p.set_defaults(fn=cmd_video)

    p = sub.add_parser("note", help="notas avulsas na inbox, com vínculo opcional a TASK-####/GOAL-#/PROJ-#/PROJ-#.#")
    ns = p.add_subparsers(dest="ncmd", required=True)
    x = ns.add_parser("add", help="cria AAAA…-note.md na inbox (o /dump arquiva)")
    x.add_argument("--link", help="TASK-#### · GOAL-# · PROJ-# · PROJ-#.# (opcional; os nomes antigos A-/G#/P# valem)")
    x.add_argument("--text", help="texto da nota (padrão: stdin)")
    x.add_argument("--json", action="store_true")
    x = ns.add_parser("edit", help="reescreve o texto de uma nota que ainda está na inbox")
    x.add_argument("path", help="RAW/inbox/….md (relativo ao vault)")
    x.add_argument("--text", help="novo texto (padrão: stdin)")
    x.add_argument("--json", action="store_true")
    x = ns.add_parser("list", help="notas na inbox e no RAW")
    x.add_argument("--link")
    x.add_argument("--json", action="store_true")
    x = ns.add_parser("write", help="grava narrativa derivada em FRESH/notes/<slug>.md (vale no noturno)")
    x.add_argument("slug", help="nome do arquivo em FRESH/notes/ (ex.: brief, semana)")
    x.add_argument("--kind", default="brief", choices=["brief", "week", "nota"],
                   help="tipo da nota derivada (padrão: brief)")
    x.add_argument("--text", help="conteúdo da nota")
    x.add_argument("--file", help="arquivo com o texto (use - para stdin)")
    x.add_argument("--empty", action="store_true", help="marca a nota como sem novidades")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_note)

    p = sub.add_parser("raw", help="RAW organizado por tipo: RAW/<ano>/<mês>/<tipo>/ (slack, meetings, documents, …, misc)")
    rs = p.add_subparsers(dest="rcmd", required=True)
    x = rs.add_parser("archive", help="move itens da inbox para a pasta do tipo (o que o /dump faz no passo de arquivar)")
    x.add_argument("files", nargs="*", help="nomes na inbox (padrão: tudo)")
    x.add_argument("--type", choices=rawsort_categories(), help="força o tipo (padrão: classificação por nome/extensão)")
    x.add_argument("--date", help="data de captura AAAA-MM-DD (padrão: hoje)")
    x.add_argument("--json", action="store_true")
    x = rs.add_parser("sort", help="arruma o RAW antigo: arquivos soltos em <ano>/<mês>/ vão para a pasta do tipo")
    x.add_argument("--dry-run", action="store_true")
    x.add_argument("--json", action="store_true")
    x = rs.add_parser("where", help="onde está hoje um caminho RAW/… guardado no ledger")
    x.add_argument("path")
    p.set_defaults(fn=cmd_raw)

    p = sub.add_parser("seed", help="importa histórico de pastas locais para a inbox (backfill retomável)")
    ss = p.add_subparsers(dest="scmd", required=True)
    x = ss.add_parser("folder", help="importa .md, .txt, .docx e .pdf preservando a data original (mtime)")
    x.add_argument("path", help="pasta local com os arquivos")
    x.add_argument("--limit", type=int, default=30, help="máximo de arquivos novos por lote (0 = sem limite; padrão: 30)")
    x.add_argument("--kind", choices=["nota", "documento"], default="documento",
                   help="tipo no cabeçalho (padrão: documento)")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_seed)

    p = sub.add_parser("doctor", help="saúde da instância")
    p.add_argument("--json", action="store_true")
    p.add_argument("--online", action="store_true", help="testa também o servidor de memória, se estiver ligado")
    p.add_argument("--fix", action="store_true", help="corrige achados seguros (dry-run por padrão; --apply executa)")
    p.add_argument("--dry-run", action="store_true", help="com --fix, mostra o diff sem alterar nada (padrão)")
    p.add_argument("--apply", action="store_true", help="com --fix, aplica as auto-correções seguras")
    p.add_argument("--kind", choices=["orphan_bridge_pid", "fts_stale", "views_stale", "memory_unsynced"],
                   help="com --fix --apply, só essa correção da allowlist")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("memory", help="camada de memória (Hindsight), alimentada pelo vault")
    ms = p.add_subparsers(dest="mcmd", required=True)
    for name in ("setup", "sync", "rebuild", "status", "cost"):
        x = ms.add_parser(name)
        x.add_argument("--json", action="store_true")
        if name in ("sync", "rebuild"):
            x.add_argument("--limit", type=int)
            x.add_argument("--dry-run", action="store_true")
        if name == "setup":
            # Cardápio vem do registro — não espelhar à mão: lista chumbada aqui recusava, com "invalid
            # choice", o que o formulário memory.mode (derivado do registro) oferecia.
            x.add_argument("--mode", choices=["none", "embed", "full"],
                           help="grava as chaves do modo antes de criar os bancos (guides/memory.md)")
            x.add_argument("--provider", choices=_flat_memory_providers("llm"),
                           help="fluxo headless (wizard roteirizado): provedor de LLM — exige --mode full; "
                                "sem a flag, mantém o atual")
            x.add_argument("--model", help="modelo do LLM (exigido quando --provider openai)")
            x.add_argument("--embeddings", choices=_flat_memory_providers("embeddings"),
                           help="provedor de embeddings (local = bge-m3 no LM Studio, nos dois modos; no full o default segue o de nuvem); "
                                "sem a flag, mantém o atual")
            x.add_argument("--reranker", choices=_flat_memory_providers("reranker"),
                           help="reranker; sem a flag, mantém o atual (nunca configurado = off, fusão RRF)")
            x.add_argument("--key", help="chave do LLM (full) — vai ao config/.env, nunca sai em output")
            x.add_argument("--emb-key", help="chave do provedor de embeddings")
            x.add_argument("--reranker-key", help="chave do reranker (fireworks/cohere)")
            x.add_argument("--approval", help='aceite do egress do full: "ok" literal')
    x = ms.add_parser("dossier", help="página \"onde estamos com X\" montada na leitura (Fase 5) — "
                                       "ficha + DEC/WIN ligados + trechos, tudo com fonte")
    x.add_argument("ref", help="ID (PROJ-1, GOAL-1) ou nome/alias de pessoa")
    x.add_argument("--json", action="store_true")
    x = ms.add_parser("models", help="mental models (Fase 8, modo full): páginas vivas por goal/projeto/pessoa")
    msub = x.add_subparsers(dest="mmcmd", required=True)
    msub.add_parser("sync", help="cria os do catálogo (PLANNING + pessoas) e apaga os fora dele")
    xr = msub.add_parser("refresh", help="pede o refresh (sem ids = todos)")
    xr.add_argument("ids", nargs="*")
    for _n in ("list",):
        _x = msub.add_parser(_n)
        _x.add_argument("--json", action="store_true")
    xs = msub.add_parser("show")
    xs.add_argument("mid")
    xs.add_argument("--json", action="store_true")
    xp = ms.add_parser("providers", help="provedores da memória — LLM · embeddings · reranker "
                                         "(plano memory-providers.md); configurável também no wizard")
    xp.set_defaults(json=False)
    ps = xp.add_subparsers(dest="pcmd")
    pw = ps.add_parser("show", help="o stack atual (chave: presença, nunca valor)")
    pw.add_argument("--json", action="store_true")
    pv = ps.add_parser("set", help="grava a escolha (config/.env + [memory]); recrie o container para aplicar")
    pv.add_argument("slot", choices=["llm", "embeddings", "reranker", "decision"])
    pv.add_argument("--provider", required=True,
                    help="llm (assinatura): claude-code|xai-oauth|chatgpt|nous|github-copilot|cursor · "
                         "llm (chave): anthropic|openai|fireworks|zai|gemini|minimax|custom · "
                         "embeddings: local|fireworks|openai|cohere|custom · "
                         "reranker: off|fireworks|cohere|zeroentropy|openrouter|custom · "
                         "decision: off|hindsight|openai|typesafe (nuvem) · local (hs-decide-1-flash, zero egress)")
    pv.add_argument("--model", help="modelo (vazio = segue o mais novo da linha do recomendado — Claude, GPT, Grok e "
                                    "Gemini; dito = fixo). Exigido em llm custom")
    pv.add_argument("--models", help="llm por operação: retain=…,consolidation=…,mental_models=…,reflect=…,default=… "
                                     "(`auto` = segue o mais novo)")
    pv.add_argument("--effort", help="llm: esforço do padrão — none|minimal|low|medium|high|xhigh|max, conforme o "
                                     "modelo (`brain memory providers catalog` lista os níveis de cada um)")
    pv.add_argument("--efforts", help="llm: esforço por operação — retain=low,reflect=high,…")
    pv.add_argument("--base-url", help="endpoint (custom / openai-wire / decision local)")
    pv.add_argument("--dimensions", type=int, default=0,
                    help="embeddings: dimensão de saída (ex.: 1536 MRL); omitida = a do provedor ou do modelo")
    pv.add_argument("--candidates", type=int, default=0,
                    help="reranker: teto de candidatos (omitido = o do provedor ou do servidor) · "
                         "decision --recall on: top-N candidatos (obrigatório)")
    pv.add_argument("--recall", choices=["on", "off"],
                    help="decision (só full + nuvem: hindsight|openai|typesafe): usar o decisor também no recall "
                         "(on exige --candidates N)")
    pv.add_argument("--key", help="chave da API — vai ao config/.env (0600), nunca volta em output")
    xm = ps.add_parser("catalog", help="modelos do LLM: a lista viva do provedor, o mais novo de cada linha e os "
                                       "níveis de esforço de cada modelo")
    xm.add_argument("--provider", help="provedor do slot LLM (padrão: o atual)")
    xm.add_argument("--refresh", action="store_true", help="relê a lista agora (API do fornecedor ou OpenRouter)")
    xm.add_argument("--follow", action="store_true",
                    help="aplica o mais novo às operações que seguem o padrão (o que a checagem diária faz)")
    xm.add_argument("--dry-run", action="store_true", help="com --follow: só mostra o que mudaria")
    xm.add_argument("--json", action="store_true")
    xa = ms.add_parser("auth", help="autentica o provedor de assinatura do LLM (claude-code: token de longo "
                                    "prazo via `claude setup-token` · xai-oauth: código de dispositivo no servidor)")
    xa.add_argument("provider", help="provedor de assinatura: claude-code | xai-oauth (demais: caminho manual "
                                     "no `brain memory providers`)")
    x = ms.add_parser("eval", help="roda o conjunto-ouro contra as pernas do sistema (Fase 0)")
    x.add_argument("--gold", help="caminho do gold (padrão vault/eval/memory-gold.jsonl)")
    x.add_argument("--route", choices=["on", "off", "ledger"], default="on",
                   help="on = roteador+vetor · ledger = só o índice · off = só o vetor")
    x.add_argument("--k", type=int, default=5)
    x.add_argument("--json", action="store_true")
    x.add_argument("--save", help="salva o resultado em JSON neste caminho")
    for name in ("recall", "reflect"):
        x = ms.add_parser(name)
        x.add_argument("query")
        x.add_argument("--bank", choices=["mem", "raw"], default="mem",
                       help="legado: banco único desde a decisão 8 — aceito e ignorado")
        x.add_argument("--tags")
        x.add_argument("--json", action="store_true")
    x = ms.add_parser("supersede", help="marca um fato/documento antigo como supercedado por um novo")
    x.add_argument("novo", help="ID ou referência do fato/documento corretor")
    x.add_argument("antigo", help="ID ou referência do fato/documento supercedado")
    x.add_argument("--reason", default="", help="motivo da substituição")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_memory)

    p = sub.add_parser("route", help="roteia uma pergunta: classificação + perna ledger (mesma lógica do hook e do /ask)")
    p.add_argument("query")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_route)

    p = sub.add_parser("mcp", help="servidor MCP somente-leitura (stdio) para outras IAs")
    p.set_defaults(fn=cmd_mcp)

    p = sub.add_parser("harness", help="registra o canal MCP somente-leitura do cérebro no agente — nada de memória")
    hsub = p.add_subparsers(dest="hcmd", required=True)
    xc = hsub.add_parser("connect", help="registra o canal MCP somente-leitura do cérebro no agente — nada de memória")
    xc.add_argument("agents", nargs="+", choices=["claude-code", "cursor-cli", "codex", "hermes"])
    xc.add_argument("--no-recall", action="store_true",
                    help="não registra o hook de recall do cérebro no Claude Code")
    xc.add_argument("--no-mcp", action="store_true",
                    help="não registra o servidor MCP somente-leitura do cérebro no agente")
    xc.add_argument("--json", action="store_true")
    xd = hsub.add_parser("disconnect", help="remove o canal MCP somente-leitura do cérebro do agente (e desliga o hook de recall no Claude Code)")
    xd.add_argument("agents", nargs="+", choices=["claude-code", "cursor-cli", "codex", "hermes"])
    xd.add_argument("--json", action="store_true")
    xs = hsub.add_parser("status", help="estado do canal MCP somente-leitura do cérebro por agente detectado")
    xs.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_harness)

    p = sub.add_parser("nightly", help="rotina noturna: render → agente → memória → backup → render")
    p.add_argument("--skip-agent", action="store_true")
    p.set_defaults(fn=cmd_nightly)

    p = sub.add_parser("schedule", help="agenda o noturno (launchd no macOS, crontab nos demais)")
    p.add_argument("action", choices=["install", "remove", "status"])
    p.add_argument("--time", default=None, help="horário HH:MM (padrão: [runner].schedule no brain.toml, 09:00)")
    p.set_defaults(fn=cmd_schedule)

    p = sub.add_parser("backup", help="zip do vault → Drive (porta do backup)")
    p.add_argument("--status", action="store_true")
    p.add_argument("--local", help="grava o zip numa pasta local em vez do Drive")
    p.set_defaults(fn=cmd_backup)

    p = sub.add_parser("update", help="traz melhorias do framework (git pull seguro) sem tocar no vault")
    p.add_argument("--check", action="store_true", help="só mostra o que há de novo; não altera nada")
    p.add_argument("--rebase", action="store_true", help="re-aplica seus commits locais por cima do upstream")
    p.add_argument("--remote", help="padrão: origin")
    p.add_argument("--branch", help="padrão: o branch atual")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_update, no_brain=True)

    p = sub.add_parser("upstream", help="guarda o caminho de volta ao repo público: varredura de dado pessoal + hook pre-push")
    us = p.add_subparsers(dest="ucmd", required=True)
    x = us.add_parser("scan", help="varre o que ainda não foi enviado ao framework; código 4 se achar dado pessoal/segredo")
    x.add_argument("--committed", action="store_true", help="só commits (o que um git push enviaria) — usado pelo hook")
    x.add_argument("--fetch", action="store_true", help="atualiza o remoto antes (padrão: sem rede)")
    x.add_argument("--remote", help="padrão: origin")
    x.add_argument("--branch", help="padrão: o branch atual")
    x.add_argument("--json", action="store_true")
    x = us.add_parser("hook", help="instala/remove o hook pre-push que roda a varredura")
    x.add_argument("action", choices=["install", "remove", "status"])
    p.set_defaults(fn=cmd_upstream, no_brain=True)

    p = sub.add_parser("demo", help="cria uma instância fictícia para ver o painel (não toca no seu vault)")
    p.add_argument("--dir", required=True)
    p.add_argument("--open", action="store_true")
    p.set_defaults(fn=cmd_demo, no_brain=True)

    p = sub.add_parser("agent", help="permissões do agente headless (config/brain.toml): `agent allow`")
    asub = p.add_subparsers(dest="agcmd", required=True)
    x = asub.add_parser("allow", help="libera uma ferramenta para o agente (valida a regra; recusa MCP de escrita no mundo exterior)")
    x.add_argument("rule", help='Bash(./brain:*) · mcp__servidor__ferramenta_de_leitura · Read…')
    x.add_argument("--scope", choices=["tui", "runner"], default="tui",
                   help="tui = [tui].agent_allow (só as ações ⚡) · runner = [runner].allow (leitura MCP: noturno e TUI)")
    x.add_argument("--json", action="store_true")
    x = asub.add_parser("permissions", help="pré-autoriza a sessão interativa do Claude Code (MCP de leitura e pastas da instância → .claude/settings.local.json)")
    x.add_argument("--check", action="store_true", help="só confere (saída 1 se desatualizado)")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_agent)

    p = sub.add_parser("migrate", help="migrações de formato (exceção histórica ao append-only, com backup): `migrate ids`")
    ms = p.add_subparsers(dest="what", required=True)
    x = ms.add_parser("ids", help="A-0146→TASK-0146, G1→GOAL-1, P3.2→PROJ-3.2 em ledger, PLANNING, notas, PROCESSED, reports e nomes de arquivo")
    x.add_argument("--apply", action="store_true", help="aplica (sem isto é dry-run: só escreve o relatório em vault/reports/migration/)")
    x.add_argument("--include-external", action="store_true",
                   help="migra também G#/P# em RAW externo (reuniões, Slack…), onde 'P1' costuma ser outra coisa")
    p.set_defaults(fn=cmd_migrate)

    p = sub.add_parser("watch", help="fontes do config/watch.toml (o universo observável do /update): listar, adicionar, editar, remover")
    ws = p.add_subparsers(dest="wcmd", required=True)
    x = ws.add_parser("list")
    x.add_argument("--json", action="store_true")
    x = ws.add_parser("add")
    x.add_argument("key", help="identidade estável da fonte (ex.: slack-time-dados)")
    x.add_argument("--kind", required=True, help="gmail · slack · gcal · drive · jira …")
    x.add_argument("--window", help="janela de leitura: auto (desde o último pull) · 12h · 1d · 7d")
    x.add_argument("--note")
    x.add_argument("--set", action="append", metavar="CAMPO=VALOR", help="outro campo (channel, jql, …); repita a opção")
    x = ws.add_parser("edit")
    x.add_argument("key")
    x.add_argument("--rename", metavar="NOVA_KEY")
    x.add_argument("--kind")
    x.add_argument("--window")
    x.add_argument("--note")
    x.add_argument("--set", action="append", metavar="CAMPO=VALOR")
    x.add_argument("--unset", action="append", metavar="CAMPO", help="remove um campo opcional")
    x = ws.add_parser("remove")
    x.add_argument("key")
    x = ws.add_parser("since", help="início da janela de leitura da fonte (o agente não calcula datas)")
    x.add_argument("key")
    x.add_argument("--json", action="store_true")
    x = ws.add_parser("docs", help="todas as fontes drive-doc de uma vez: ids para UMA busca de metadados no Drive; "
                                   "com --revs, quais mudaram (só essas são exportadas)")
    x.add_argument("--revs", metavar="ARQUIVO", help="JSON {id: modifiedTime} ou [{id, modifiedTime}] da busca no Drive "
                                                    "('-' = stdin)")
    x.add_argument("--json", action="store_true")
    x = ws.add_parser("folders", help="de uma pasta observada, quais subpastas descer (pela data da call no nome × último pull)")
    x.add_argument("key")
    x.add_argument("--file", help="JSON com [{id, name, modifiedTime?}] (padrão: stdin)")
    x.add_argument("--margin", default="3d", help="folga antes do último pull para notas editadas depois da call (padrão 3d)")
    x.add_argument("--full", action="store_true", help="varredura completa: desce em todas")
    x.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_watch)

    p = sub.add_parser("tui", help="cockpit de terminal (Textual, extra opcional): painéis, teclas contextuais e log da CLI")
    p.add_argument("--setup", action="store_true", help="cria a venv .venv-tui com as dependências travadas por hash")
    p.set_defaults(fn=cmd_tui)

    p = sub.add_parser("setup", help="setup assistido (idempotente): instância, rotina, comando brain, "
                                     "memória none/embed/full, TUI, noturno, portas — guides/setup.md")
    p.add_argument("--only", help="re-visitar só estes passos (ids separados por vírgula)")
    p.add_argument("--yes", action="store_true", help="não-interativo com defaults (caminho das IAs)")
    p.add_argument("--mode", choices=["none", "embed", "full"], help="modo do passo memória (full exige o ok literal)")
    p.set_defaults(fn=cmd_setup)
    p = sub.add_parser("app", help="ícone clicável do painel (macOS: .app · Linux: .desktop): clique duplo = `render --open`")
    asub = p.add_subparsers(dest="acmd", required=True)
    for nm, hp in (("install", "cria (ou recria) o ícone; padrão ~/Applications no macOS"),
                   ("uninstall", "remove o ícone (só se foi criado por este comando)")):
        x = asub.add_parser(nm, help=hp)
        x.add_argument("--dest", help="pasta de destino (ex.: ~/Desktop); padrão: aplicativos do usuário")
        x.add_argument("--name", default="Brain", help="nome do app (padrão: Brain)")
    p.set_defaults(fn=cmd_app, no_brain=True)
    p = sub.add_parser("serve", help="ponte CLI do painel: 127.0.0.1 + token — o HTML executa as mesmas linhas do TUI")
    p.add_argument("--port", type=int, default=8787, help="porta local (padrão 8787)")
    p.add_argument("--open", action="store_true", help="abre o painel no navegador com o token na URL")
    p.set_defaults(fn=cmd_serve)
    return ap


def rawsort_categories() -> list[str]:
    from .rawsort import CATEGORIES
    return list(CATEGORIES)


def cmd_demo(args, b) -> None:
    from . import demo
    demo.cli(args)


# argumentos da CLI que guardam IDs: nomes antigos (A-0146, G1, P3.2…) são aceitos e traduzidos aqui, na entrada
_ID_ARGS = ("id", "goal", "project", "deliverable", "ref", "link", "target", "node", "process", "by_decision")
_ID_CSV_ARGS = ("blocked_by", "unblocks", "projects")


def normalize_ids(args: argparse.Namespace) -> argparse.Namespace:
    if getattr(args, "cmd", "") in ("person", "area"):          # `id` aqui é slug de pessoa/área, não ID de entidade
        return args
    for name in _ID_ARGS:
        if isinstance(getattr(args, name, None), str):
            setattr(args, name, ids.normalize(getattr(args, name)))
    for name in _ID_CSV_ARGS:
        if isinstance(getattr(args, name, None), str):
            setattr(args, name, ids.normalize_csv(getattr(args, name)))
    return args


def _print_completions(argv: list[str]) -> int:
    """`brain --completions [--opts] [palavras…]` → candidatos, um por linha, `nome:descrição`.
    Fonte única: o próprio argparse — o que o shell completa é exatamente o que existe.
    Com `--opts` (ou parado numa folha), devolve as opções do subcomando resolvido.
    Interceptado ANTES do parse (flag oculta: não polui --help nem as coberturas de superfície)."""
    import argparse as _ap
    want_opts = "--opts" in argv
    words = [w for w in argv if not w.startswith("-")]

    def walk(action):
        helps = {c.dest: c.help for c in getattr(action, "_choices_actions", [])}
        return action.choices, {k: (v or "") for k, v in helps.items()}

    def sub_action(parser):
        return next((a for a in parser._actions if isinstance(a, _ap._SubParsersAction)), None)

    p = build_parser()
    cur, cur_help = walk(sub_action(p))
    node = p
    for w in words:
        if w in cur:
            node = cur[w]
            sa = sub_action(node)
            cur, cur_help = walk(sa) if sa else ({}, {})
        else:
            cur, cur_help = {}, {}
    if cur and not want_opts:
        for name in sorted(cur):
            desc = (cur_help.get(name) or "").split(".")[0][:60].replace(":", " -").strip().rstrip(",(")
            if len(desc) > 48:
                desc = desc[:48].rsplit(" ", 1)[0]
            print(f"{name}:{desc}" if desc else name)
        return 0
    # folha (ou --opts pedido): opções do subcomando resolvido
    for a in node._actions:
        for opt in a.option_strings:
            if opt.startswith("--"):
                print(opt)
    return 0


def main(argv: list[str] | None = None) -> int:
    real = list(sys.argv[1:]) if argv is None else argv
    if "--completions" in real:
        return _print_completions([w for w in real if w != "--completions"])
    args = normalize_ids(build_parser().parse_args(argv))
    try:
        b = None if getattr(args, "no_brain", False) else Brain()
        rc = args.fn(args, b)
    except util.BrainError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return e.code
    except BrokenPipeError:
        return 0
    return rc if isinstance(rc, int) else 0
