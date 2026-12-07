"""Tipos de evento do livro-razão e suas regras de validação.

Cada linha do ledger é um evento: {seq, ts, type, id, date, actor, by, source, prov, data}.
`ts` = quando foi registrado; `date` = quando aconteceu no mundo; `actor` = quem fez.
"""
from __future__ import annotations

import re

from . import ids, util
from .util import BrainError, parse_date

PROV = {"doc", "observado", "declarado", "sem-fonte", "sistema"}
BY = {"owner", "agent", "system"}

ACTION_LISTS = {"mine", "waiting", "watching"}
ACTION_STATUS = {"aberta", "fazendo", "aguardando"}
PRIORITIES = {"alta", "normal", "baixa"}
DELIVERABLE_STATUS = {"nao-iniciado", "em-andamento", "feito", "cancelado"}
ARTIFACT_KINDS = {"reuniao", "documento", "nota", "conector"}
QUESTION_KINDS = {"identidade", "classificacao", "permissao", "confirmacao", "outro"}
FEEDBACK_KINDS = {"sugestao", "bug"}
PROPOSAL_KINDS = {"fechar-acao", "atualizar-acao", "descartar-acao", "unificar-acao", "mudar-plano", "reestimar", "framework", "outro"}
RECURRENCE = {"diaria", "semanal", "quinzenal", "mensal", "trimestral", "sob-demanda", "por-evento"}
RECURRENCE_NEEDS_COUNT = {"sob-demanda", "por-evento"}     # exigem per_month (execuções/mês)
OPP_STATUS = {"ideia", "triagem", "em-espera", "descartada", "priorizada", "em-andamento", "piloto",
              "validando", "entregue"}
OPP_REASON_STATUS = {"em-espera", "descartada"}            # laterais: exigem motivo
OPP_KINDS = {"melhoria-de-processo", "novo-processo", "estruturante"}
OPP_KIND_LABELS = {"melhoria-de-processo": "Melhoria de processo",
                   "novo-processo": "Novo processo",
                   "estruturante": "Estruturante"}


def opp_kind_label(kind: str) -> str:
    """Rótulo humano do tipo de oportunidade (#99) — o slug segue como valor no CLI/ledger."""
    return OPP_KIND_LABELS.get(kind, kind)
DOC_KINDS = {"playbook", "one-pager", "planilha", "artefato", "apresentacao", "pasta", "fontes", "fonte", "outro"}
WATCH_KINDS = {"playbook", "one-pager"}       # doc do Drive que o /update relê quando o modifiedTime muda

ACTION_ID, PLAN_NODE = ids.ACTION_ID, ids.PLAN_NODE
PROC_ID = re.compile(r"^PROC-\d{4,}$")
OPP_ID = re.compile(r"^OPP-\d{4,}$")
AREA_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

# entity: a qual coleção o id pertence · new: o evento cria a entidade ·
# prefix: o CLI atribui o próximo ID sequencial · req: campos obrigatórios em data
TYPES: dict[str, dict] = {
    "person.added": {"entity": "person", "new": True, "req": ["name"]},
    "person.updated": {"entity": "person", "req": []},
    "person.merged": {"entity": "person", "req": ["into"]},
    "action.opened": {"entity": "action", "new": True, "prefix": ids.prefix("action"), "req": ["title", "owner"]},
    "action.updated": {"entity": "action", "req": []},
    "action.closed": {"entity": "action", "req": ["how"]},
    "action.dropped": {"entity": "action", "req": ["reason"]},
    "action.reopened": {"entity": "action", "req": ["reason"]},
    "decision.made": {"entity": "decision", "new": True, "prefix": ids.prefix("decision"), "req": ["title", "decided_by"]},
    "decision.superseded": {"entity": "decision", "req": ["reason"]},
    "delivery.recorded": {"entity": "delivery", "new": True, "prefix": ids.prefix("delivery"), "req": ["title"]},
    "deliverable.updated": {"entity": "deliverable", "req": ["status"]},
    "artifact.added": {"entity": "artifact", "new": True, "req": ["kind", "title"]},
    "proposal.opened": {"entity": "proposal", "new": True, "prefix": ids.prefix("proposal"), "req": ["kind", "summary"]},
    "proposal.accepted": {"entity": "proposal", "req": ["quote"]},
    "proposal.rejected": {"entity": "proposal", "req": ["quote"]},
    "proposal.superseded": {"entity": "proposal", "req": ["reason"]},
    "progress.declared": {"entity": "plannode", "req": ["pct"]},
    "plan.changed": {"entity": None, "req": ["diff", "reason", "approval"]},
    "onboarding.finished": {"entity": None, "req": []},
    "message.drafted": {"entity": "message", "new": True, "prefix": ids.prefix("message"), "req": ["to", "text"]},
    "message.approved": {"entity": "message", "req": ["quote", "text_sha"]},
    "message.sent": {"entity": "message", "req": ["text_sha"]},
    "message.failed": {"entity": "message", "req": ["error"]},
    "message.cancelled": {"entity": "message", "req": []},
    "share.requested": {"entity": "share", "new": True, "prefix": ids.prefix("share"),
                        "req": ["report", "destination", "content_sha"]},
    "share.approved": {"entity": "share", "req": ["quote", "content_sha"]},
    "share.published": {"entity": "share", "req": []},
    "share.cancelled": {"entity": "share", "req": []},
    "focus.planned": {"entity": "focus", "new": True, "prefix": ids.prefix("focus"), "req": ["plan_file", "sha", "blocks"]},
    "focus.approved": {"entity": "focus", "req": ["quote", "sha"]},
    "focus.applied": {"entity": "focus", "req": ["mode", "created"]},
    "focus.removed": {"entity": "focus", "req": ["removed"]},
    "connector.pulled": {"entity": "connector", "req": ["changed"]},
    "connector.failed": {"entity": "connector", "req": ["error"]},
    "connector.forgotten": {"entity": "connector", "req": []},     # o dono tirou a fonte da lista: o registro de pulls sai
    "run.completed": {"entity": "run", "req": ["ok"]},
    "question.asked": {"entity": "question", "new": True, "prefix": ids.prefix("question"), "req": ["text"]},
    "question.answered": {"entity": "question", "req": ["answer"]},
    "question.applied": {"entity": "question", "req": ["how"]},
    "question.dropped": {"entity": "question", "req": ["reason"]},
    "feedback.added": {"entity": "feedback", "new": True, "prefix": ids.prefix("feedback"), "req": ["kind", "title"]},
    "feedback.revised": {"entity": "feedback", "req": []},          # corrige texto/origem enquanto não virou issue
    "feedback.approved": {"entity": "feedback", "req": ["quote", "text_sha"]},
    "feedback.pushed": {"entity": "feedback", "req": ["number", "url"]},
    "feedback.synced": {"entity": "feedback", "req": ["state"]},
    "feedback.failed": {"entity": "feedback", "req": ["error"]},
    "feedback.withdrawn": {"entity": "feedback", "req": ["reason"]},
    "feedback.retracted": {"entity": "feedback", "req": ["mode", "reason", "number", "url"]},
    "ids.migrated": {"entity": None, "req": ["map", "backup_sha"]},     # `brain migrate ids`: o mapa antigo → novo
    "area.added": {"entity": "area", "new": True, "req": ["name"]},
    "area.updated": {"entity": "area", "req": []},
    "process.added": {"entity": "process", "new": True, "prefix": ids.prefix("process"), "req": ["title", "area"]},
    "process.updated": {"entity": "process", "req": []},
    "process.retired": {"entity": "process", "req": ["reason"]},
    "opportunity.added": {"entity": "opportunity", "new": True, "prefix": ids.prefix("opportunity"), "req": ["title", "area"]},
    "opportunity.updated": {"entity": "opportunity", "req": []},
    "opportunity.status": {"entity": "opportunity", "req": ["status"]},
    "opportunity.scored": {"entity": "opportunity", "req": ["impact", "confidence", "ease"]},
    "opportunity.evidence": {"entity": "opportunity", "req": ["source"]},
    "opportunity.promoted": {"entity": "opportunity", "req": ["goal"]},
    "doc.linked": {"entity": "doclink", "req": ["target", "kind", "ref"]},
    "doc.unlinked": {"entity": "doclink", "req": ["target", "ref"]},
    "doc.suggested": {"entity": "doclink", "req": ["target", "ref", "what"]},   # porta oppdrive: sugestão no Detalhamento
    "doc.synced": {"entity": "doclink", "req": ["target", "ref", "fields"]},     # porta oppdrive: o Resumo que o cérebro escreveu
    # porta oppdrive, fecho: o dono aprova por item renomear com [Done] (entregue) ou mandar para a lixeira (descartada);
    # o agente registra depois de fazer no Drive
    "doc.close_approved": {"entity": "doclink", "req": ["target", "ref", "action"]},
    "doc.closed": {"entity": "doclink", "req": ["target", "ref", "action"]},
}


# campos de `data` que, quando presentes, são listas (texto solto quebraria a dobra: `"ana" + []`, `list("ana")`)
LIST_FIELDS = ("blocked_by", "unblocks", "people", "people_add", "decided_by", "projects", "aliases", "aliases_add", "clear",
               "executors", "executors_add", "tools", "tools_add", "pains", "pains_add", "options",
               "blocks", "created", "removed", "not_dup", "not_dup_add")
# aprovações e gates: a fala é do dono — só by=owner grava (o noturno recusa owner; ver core.NIGHT_FORBIDDEN)
OWNER_ONLY = {"proposal.accepted", "proposal.rejected", "message.approved", "focus.approved",
              "plan.changed", "opportunity.promoted", "feedback.approved", "doc.close_approved"}
# atos que nunca são do agente. `feedback.pushed` nasce do dono desde o gate de aprovação (`feedback.push`);
# `system` segue válido como HISTÓRICO — instâncias com eventos anteriores à regra não podem ficar inválidas
# no `brain validate`/`doctor` (o ledger é append-only, nada é reescrito).
NEVER_AGENT = {"feedback.pushed": {"owner", "system"}, "feedback.approved": {"owner"}}

# campos de `data` que guardam IDs (um, ou uma lista); valores que não são ID (URL, texto) passam intactos
REF_FIELDS = ("project", "deliverable", "goal", "ref", "link", "target", "blocked_by", "unblocks", "supersedes", "by",
              "process", "projects", "context", "not_dup", "not_dup_add", "duplicate_of")
ID_ENTITIES = {"action", "decision", "delivery", "proposal", "message", "share", "focus", "process", "opportunity",
               "question", "plannode", "deliverable", "doclink", "feedback"}


def normalize_event(ev: dict) -> dict:
    """Nomes antigos (`A-0146`, `G1`, `P3.2`…) → novos, no `id` e nos campos que referenciam IDs. Edita `ev` no lugar.

    É a ponte de entrada: `brain add`, a CLI e a leitura de um ledger ainda não migrado passam por aqui."""
    spec = TYPES.get(ev.get("type"))
    if spec is not None and spec["entity"] in ID_ENTITIES and ev.get("id"):
        ev["id"] = ids.normalize(ev["id"])
    data = ev.get("data")
    if isinstance(data, dict):
        for f in REF_FIELDS:
            if f in data:
                data[f] = ids.normalize(data[f])
    return ev



# porta oppdrive, fecho (renomear com [Done] / lixeira): a ação segue o status da OPP
CLOSE_ACTIONS = {"entregue": "rename", "descartada": "trash"}
DONE_PREFIX = "[Done] "


def _validate_doc_close(state, t: str, tgt: str, data: dict) -> None:
    _need(tgt in state.opportunities, f"{t}: só oportunidade (OPP-…) fecha no Drive")
    o = state.opportunities[tgt]
    act = data["action"]
    _need(act in CLOSE_ACTIONS.values(), f"{t}: action é rename ou trash (recebi {act!r})")
    _need(CLOSE_ACTIONS.get(o.status) == act,
          f"{t}: {tgt} está {o.status} — rename só para entregue, trash só para descartada")
    d = next((d for d in o.docs if d.ref == data["ref"]), None)
    _need(d is not None and d.kind in ("pasta", "one-pager"), f"{t}: {data['ref']!r} não é pasta nem one-pager de {tgt}")
    _need(not d.closed, f"{t}: {data['ref']!r} já foi fechado ({d.closed})")
    if t == "doc.closed":
        _need(d.close_approved == act, f"doc.closed: o dono não aprovou {act} para {data['ref']!r} (`oppdrive close --approval`)")
        if act == "rename":
            _need(str(data.get("name") or "").startswith(DONE_PREFIX), f"doc.closed: name precisa começar com {DONE_PREFIX!r}")

def _need(cond: bool, msg: str) -> None:
    if not cond:
        raise BrainError(msg, code=4)


_ISSUE_URL_RE = re.compile(r"^https://github\.com/([^/]+)/([^/]+)/issues/(\d+)$")


def check_issue_url(url: str, number: int, repo: str | None = None) -> str:
    """URL de issue no formato https://github.com/<dono>/<repo>/issues/<number>.

    Sem repo, só a forma e o número. Com repo, a URL tem de ser a desse repositório."""
    if not isinstance(number, int) or isinstance(number, bool) or number <= 0:
        raise BrainError("number deve ser inteiro positivo (o número do issue no GitHub)", code=4)
    m = _ISSUE_URL_RE.fullmatch(url or "")
    if not m or int(m.group(3)) != number:
        raise BrainError(
            f"url de issue inválida: precisa ser https://github.com/<repo>/issues/{number}",
            code=4)
    if repo and f"{m.group(1)}/{m.group(2)}" != repo:
        raise BrainError(f"url de issue fora do repo configurado ({repo})", code=4)
    return url


def _person(state, pid: str, field: str) -> None:
    _need(pid in state.people, f"{field}: pessoa '{pid}' não registrada — resolva com "
          f"`brain person resolve` ou registre com `brain person add` antes")


def _plan_node(plan, node: str, field: str) -> None:
    _need(plan.has(node), f"{field}: '{node}' não existe no PLANNING/goals.md "
          f"(criar goal/projeto/entregável passa pelo gate)")


def _action_or_node(state, plan, ref: str, field: str) -> None:
    # blocked_by/unblocks aceitam TASK-#### ou nó do PLANNING (GOAL-#/PROJ-#.#): nó é referência declarativa —
    # o cálculo de bloqueio (state.blocked, kanban, foco) só considera AÇÃO aberta; a view mostra o resto
    if ACTION_ID.match(ref):
        _need(ref in state.actions, f"{field}: ação {ref} não existe")
    else:
        _plan_node(plan, ref, field)


def require_due_decision(ev: dict) -> None:
    """Só na gravação (não na revalidação do ledger antigo): ação nova do agente decide o prazo.

    `mine`/`waiting` sem `due` exige `due_none_reason` ("sem base: …") — o agente não pode simplesmente esquecer
    de sugerir. `watching` não leva prazo."""
    data = ev.get("data") or {}
    if ev.get("type") != "action.opened" or ev.get("by") != "agent":
        return
    if data.get("list", "mine") == "watching" or data.get("due"):
        return
    _need(data.get("due_none_reason"),
          "action.opened: ação nova sem prazo — sugira um (due + due_suggested + due_reason, método em "
          "commands/todo/SKILL.md) ou, sem nenhuma base de contexto, diga por quê em due_none_reason "
          "(CLI: --due-none-reason \"…\")")


def validate(ev: dict, state, plan) -> None:
    """Valida um evento já com id atribuído contra o estado atual. Levanta BrainError(code=4)."""
    t = ev.get("type")
    spec = TYPES.get(t)
    _need(spec is not None, f"tipo de evento desconhecido: {t!r}")
    data = ev.setdefault("data", {})
    for f in spec["req"]:
        _need(f in data and data[f] not in (None, ""), f"{t}: campo obrigatório ausente: data.{f}")
    _need(isinstance(ev.get("by"), str) and ev["by"] in BY, f"{t}: by inválido ({ev.get('by')!r}) — use owner|agent|system")
    _need(isinstance(ev.get("prov"), str) and ev["prov"] in PROV, f"{t}: prov inválida ({ev.get('prov')!r}) — use {sorted(PROV)}")
    _need(ev.get("id") is None or isinstance(ev["id"], str), f"{t}: id deve ser texto ({ev.get('id')!r})")
    parse_date(ev.get("date"))
    for f in LIST_FIELDS:
        _need(f not in data or isinstance(data[f], list), f"{t}: data.{f} deve ser lista")
    if t in OWNER_ONLY:
        _need(ev.get("by") == "owner", f"{t}: aprovação/gate é do dono (by=owner), com a fala literal dele")
    if t in NEVER_AGENT:
        _need(ev.get("by") in NEVER_AGENT[t], f"{t}: não é ato do agente (by=owner)")
    if ev.get("actor"):
        _person(state, ev["actor"], "actor")

    ent = spec["entity"]
    eid = ev.get("id")
    if not spec.get("new") and ent in {"person", "action", "decision", "proposal", "message",
                                       "share", "focus", "area", "process", "opportunity", "question", "feedback"}:
        _need(eid in state.collection(ent), f"{t}: {ent} {eid!r} não existe")

    if t == "person.added":
        _need(eid not in state.people, f"pessoa '{eid}' já existe — use person.updated (alias)")
    elif t == "person.merged":
        _person(state, data["into"], "into")
        _need(data["into"] != eid, f"pessoa '{eid}' não pode ser fundida nela mesma")
    elif t == "action.opened":
        _person(state, data["owner"], "owner")
        _need(data.get("list", "mine") in ACTION_LISTS, f"list inválida: {data.get('list')!r}")
    if t.startswith("action.") and t != "action.closed":
        if data.get("owner"):
            _person(state, data["owner"], "owner")
        if data.get("list"):
            _need(data["list"] in ACTION_LISTS, f"list inválida: {data['list']!r}")
        if data.get("status"):
            _need(data["status"] in ACTION_STATUS,
                  f"status inválido: {data['status']!r} — fechar/descartar têm comandos próprios")
        if data.get("priority"):
            _need(data["priority"] in PRIORITIES, f"priority inválida: {data['priority']!r}")
        if data.get("due"):
            parse_date(data["due"])
        if data.get("due_suggested"):
            _need(data.get("due"), f"{t}: due_suggested exige data.due")
            _need(ev.get("by") == "agent", f"{t}: só o agente sugere prazo (by=agent); "
                  "prazo do dono é declaração, sem due_suggested")
        if "parked" in data:
            _need(t == "action.updated" and ev.get("by") == "owner" and isinstance(data["parked"], bool),
                  f"{t}: parked (true/false) é só do dono (by=owner) em action.updated — adiar de propósito é decisão dele")
        if data.get("due_confirmed"):
            _need(t == "action.updated" and ev.get("by") == "owner" and state.actions[eid].due_suggested,
                  f"{t}: due_confirmed é só do dono (by=owner) e só vale com prazo sugerido pendente")
        if data.get("project"):
            _plan_node(plan, data["project"], "project")
        if data.get("deliverable"):
            _plan_node(plan, data["deliverable"], "deliverable")
        for ref in data.get("blocked_by", []) + data.get("unblocks", []):
            _action_or_node(state, plan, ref, "blocked_by/unblocks")
        for p in data.get("people", []) + data.get("people_add", []):
            _person(state, p, "people")
        if data.get("effort_min") is not None:
            _need(isinstance(data["effort_min"], int) and not isinstance(data["effort_min"], bool) and data["effort_min"] > 0,
                  "effort_min deve ser inteiro positivo (minutos)")
        for o in data.get("not_dup", []) + data.get("not_dup_add", []):
            _need(o in state.actions and o != eid, f"not_dup: ação {o} não existe")
    if t == "action.dropped" and data.get("duplicate_of"):
        dup = data["duplicate_of"]
        _need(dup in state.actions and dup != eid, f"duplicate_of: ação {dup} não existe")
    if t == "action.closed":
        _need(state.actions[eid].open, f"{eid} já está fechada/descartada — use action.reopened")
    if t == "action.reopened":
        _need(not state.actions[eid].open, f"{eid} já está aberta")
    if t == "decision.made":
        _need(isinstance(data["decided_by"], list) and data["decided_by"],
              "decided_by deve ser lista não vazia de pessoas")
        for p in data["decided_by"]:
            _person(state, p, "decided_by")
        if data.get("project"):
            _plan_node(plan, data["project"], "project")
        if data.get("supersedes"):
            _need(data["supersedes"] in state.decisions, f"supersedes: {data['supersedes']} não existe")
    if t == "decision.superseded" and data.get("by"):
        _need(data["by"] in state.decisions, f"by: {data['by']} não existe")
    if t == "delivery.recorded" and data.get("ref"):
        _action_or_node(state, plan, data["ref"], "ref")
    if t == "deliverable.updated":
        _plan_node(plan, eid or "", "deliverable")
        _need(data["status"] in DELIVERABLE_STATUS, f"status de entregável inválido: {data['status']!r}")
    if t == "artifact.added":
        _need(data["kind"] in ARTIFACT_KINDS, f"kind inválido: {data['kind']!r} — {sorted(ARTIFACT_KINDS)}")
        _need(eid not in state.artifacts, f"artefato já registrado: {eid} (idempotência — pulado)")
        raw = data.get("raw")
        _need(not raw or raw not in state.raw_index,
              f"fonte já processada: {raw} → {state.raw_index.get(raw)} (idempotência — pulado)")
        for p in data.get("people", []):
            _person(state, p, "people")
        for p in data.get("projects", []):
            _plan_node(plan, p, "projects")
        if data.get("link"):
            _need(data["link"] in state.processes or data["link"] in state.opportunities,
                  f"link: {data['link']!r} não existe (PROC-… ou OPP-…)")
        if data.get("deliverable"):
            dv = data["deliverable"]
            _need(isinstance(dv, str) and dv in plan.deliverables,
                  f"deliverable: {dv!r} não é entregável do PLANNING/goals.md (PROJ-#.#)")
            _need(plan.deliverables[dv].project_id in data.get("projects", []),
                  f"deliverable: {dv} é do {plan.deliverables[dv].project_id}, que precisa estar em projects")
    if t == "proposal.opened":
        _need(data["kind"] in PROPOSAL_KINDS, f"kind de proposta inválido: {data['kind']!r}")
        if data["kind"] == "framework":
            for k in ("issue_title", "issue_body"):
                _need(isinstance(data.get(k), str) and data[k].strip(),
                      f"framework: {k} obrigatório — o texto público (sem dado do dono) que vira a issue se o dono aceitar")
        if data["kind"] in {"descartar-acao", "unificar-acao"}:
            tgt, into = data.get("target") or "", data.get("into") or ""
            _need(tgt in state.actions and into in state.actions and tgt != into,
                  f"{data['kind']}: --target (a duplicada) e --into (a que fica) precisam ser duas ações existentes")
            _need(state.actions[tgt].open and state.actions[into].open, f"{data['kind']}: {tgt} e {into} precisam estar abertas")
            dup = next((p.id for p in state.proposals.values() if p.status == "aberta" and p.kind in {"descartar-acao", "unificar-acao"}
                        and {p.target, p.into} == {tgt, into}), None)
            _need(dup is None, f"{data['kind']}: já há proposta aberta sobre {tgt}/{into} ({dup})")
    if t in {"proposal.accepted", "proposal.rejected", "proposal.superseded"}:
        _need(state.proposals[eid].status == "aberta", f"proposta {eid} não está aberta")
    if t == "proposal.superseded":
        _need(ev.get("by") == "system", "proposal.superseded: só o sistema grava")
        _need(data.get("outcome") in (None, "aceita", "rejeitada"), f"outcome inválido: {data.get('outcome')!r}")
    if t == "ids.migrated":
        _need(ev.get("by") == "system" and isinstance(data["map"], dict), "ids.migrated: só o sistema grava, com o mapa")
    if t == "progress.declared":
        _plan_node(plan, eid or "", "progress")
        _need(isinstance(data["pct"], int) and not isinstance(data["pct"], bool) and 0 <= data["pct"] <= 100,
              "pct deve ser inteiro 0–100")
    if ent == "question":
        _validate_question(t, ev, data, state)
    if ent == "feedback":
        _validate_feedback(t, ev, data, state)
    if ent in {"area", "process", "opportunity", "doclink"}:
        _validate_portfolio(t, ev, data, state, plan)


def question_key(text: str, context) -> tuple:
    """Chave de dedupe de uma pergunta: texto normalizado + contexto (sem ordem)."""
    return (" ".join(util.fold(text).split()), tuple(sorted(str(c) for c in (context or []))))


def _validate_question(t: str, ev: dict, data: dict, state) -> None:
    by, eid = ev.get("by"), ev.get("id")
    if t == "question.asked":
        _need(by in {"agent", "system"}, "question.asked: só o agente pergunta (by=agent)")
        _need(by != "agent" or ev.get("source"), "question.asked por agente exige --source")
        if data.get("kind"):
            _need(data["kind"] in QUESTION_KINDS, f"kind de pergunta inválido: {data['kind']!r} — {sorted(QUESTION_KINDS)}")
        opts = data.get("options", [])
        _need(isinstance(opts, list) and all(isinstance(o, str) and o.strip() for o in opts), "options deve ser lista de textos")
        _need(isinstance(data.get("context", []), list), "context deve ser lista de referências")
        key = question_key(data["text"], data.get("context"))
        dup = next((q.id for q in state.questions.values() if q.status == "aberta" and q.key == key), None)
        _need(dup is None, f"pergunta igual já aberta: {dup}")
        return
    q = state.questions[eid]
    if t == "question.answered":
        _need(by == "owner", "question.answered: só o dono responde (by=owner)")
        _need(q.status == "aberta", f"{eid} está '{q.status}' — só pergunta aberta recebe resposta")
        _need(not q.options or data["answer"] in q.options or data.get("free"),
              f"{eid}: a resposta não é uma das opções ({', '.join(q.options)}) — marque free para texto livre")
    elif t == "question.applied":
        _need(by in {"agent", "system"}, "question.applied: quem registra o efeito é o agente")
        _need(q.status == "respondida", f"{eid} está '{q.status}' — só pergunta respondida pode ser aplicada")
    elif t == "question.dropped":
        _need(q.status in {"aberta", "respondida"}, f"{eid} já está '{q.status}'")


def _validate_feedback(t: str, ev: dict, data: dict, state) -> None:
    eid = ev.get("id")
    if t == "feedback.added":
        _need(data["kind"] in FEEDBACK_KINDS, f"kind de feedback inválido: {data['kind']!r} — {sorted(FEEDBACK_KINDS)}")
        _need(isinstance(data.get("context", []), list), "context deve ser lista de referências")
        if data.get("proposal"):
            _need(data["proposal"] in state.proposals, f"proposal: {data['proposal']!r} não existe")
        return
    f = state.feedbacks[eid]
    if t == "feedback.revised":
        _need(f.status in ("pendente", "falhou"), f"{eid} está '{f.status}' — a issue já existe; não se edita por aqui")
        _need(any(k in data for k in ("title", "body", "proposal")), "feedback.revised: nada para mudar (title, body ou proposal)")
        for k in ("title", "body"):
            _need(k not in data or (isinstance(data[k], str) and (data[k].strip() or k == "body")), f"{k} deve ser texto")
        if data.get("proposal"):
            pr = state.proposals.get(data["proposal"])
            _need(pr is not None and pr.status == "aceita",
                  f"proposal: {data['proposal']!r} precisa ser uma proposta já aceita pelo dono "
                  "(a que mudou o código; as antigas, de antes do tipo framework, eram `outro`)")
            _need(not pr.feedback or pr.feedback == eid, f"{data['proposal']} já gerou {pr.feedback}")
    if t == "feedback.pushed":
        _need(isinstance(data["number"], int) and not isinstance(data["number"], bool) and data["number"] > 0,
              "number deve ser inteiro positivo (o número do issue no GitHub)")
        check_issue_url(str(data.get("url") or ""), data["number"])
        _need(f.status in ("pendente", "falhou"), f"{eid} está '{f.status}' — issue já criada")
    elif t == "feedback.approved":
        _need(f.status in ("pendente", "falhou"), f"{eid} está '{f.status}' — só rascunho pode ser aprovado")
        _need(isinstance(data["quote"], str) and bool(data["quote"].strip()), "feedback.approved: quote obrigatório")
        _need(isinstance(data["text_sha"], str) and bool(data["text_sha"]), "feedback.approved: text_sha obrigatório")
    elif t == "feedback.synced":
        _need(data["state"] in ("open", "closed", "gone"),
              f"state deve ser open|closed|gone (recebido {data['state']!r})")
        _need(data.get("reason", "") in ("", "completed", "not_planned", "reopened"),
              f"reason inválido: {data.get('reason')!r}")
        _need(f.status in ("criado", "retratado") and bool(f.number), f"{eid} está '{f.status}' — sem issue para sincronizar")
    elif t == "feedback.failed":
        if data.get("op") == "retract":
            _need(f.status == "criado", f"{eid} está '{f.status}'")
        else:
            _need(f.status in ("pendente", "falhou"), f"{eid} está '{f.status}'")
    elif t == "feedback.withdrawn":
        _need(not f.number, f"{eid}: issue #{f.number} já existe — use `brain feedback retract`")
        _need(f.status in ("pendente", "falhou"), f"{eid} está '{f.status}' — só rascunho pendente/falhou pode ser retirado")
        _need(isinstance(data["reason"], str) and bool(data["reason"].strip()), "feedback.withdrawn: reason obrigatório")
        if ev.get("by") == "agent":
            _need(f.added_by == "agent", f"{eid}: agente só pode retirar rascunho criado por agente")
    elif t == "feedback.retracted":
        _need(bool(f.number), f"{eid}: sem issue publicada — use `brain feedback withdraw`")
        _need(f.status not in ("retirado", "retratado"), f"{eid} já está '{f.status}'")
        _need(data["mode"] in ("withdraw", "correct"),
              f"mode inválido: {data['mode']!r} — use withdraw|correct")
        _need(isinstance(data["reason"], str) and bool(data["reason"].strip()), "feedback.retracted: reason obrigatório")
        _need(isinstance(data["number"], int) and not isinstance(data["number"], bool) and data["number"] > 0,
              "number deve ser inteiro positivo")
        check_issue_url(str(data.get("url") or ""), data["number"])
        if data["mode"] == "correct":
            _need(ev.get("by") == "owner", f"{eid}: retract --correct exige o dono (by=owner)")
        elif ev.get("by") == "agent":
            _need(f.added_by == "agent" or f.pushed_by == "agent",
                  f"{eid}: agente só pode retratar issue criada ou publicada por ele")
            _need(bool((data.get("evidence") or "").strip()),
                  f"{eid}: retract por agente exige evidence")


def _int15(data: dict, field: str, hint: str = "") -> None:
    if field in data:
        v = data[field]
        _need(isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 5,
              f"{field} deve ser inteiro 1–5 (recebido {v!r}){hint}")


def _people_fields(data: dict, state) -> None:
    for f in ("owner",):
        if data.get(f):
            _person(state, data[f], f)
    for f in ("executors", "executors_add", "people", "people_add"):
        for p in data.get(f, []):
            _person(state, p, f)


def _validate_portfolio(t: str, ev: dict, data: dict, state, plan) -> None:
    eid = ev.get("id")
    by = ev.get("by")
    if t == "area.added":
        _need(bool(AREA_ID.match(eid or "")), f"area: id inválido {eid!r} (slug minúsculo-com-hífens)")
        _need(eid not in state.areas, f"área '{eid}' já existe — use area.updated")
    if t.startswith("process.") or t.startswith("opportunity."):
        _people_fields(data, state)
        if data.get("area"):
            _need(data["area"] in state.areas, f"area: '{data['area']}' não cadastrada — `brain area add`")
    if t.startswith("process."):
        if "recurrence" in data:
            _need(data["recurrence"] in RECURRENCE, f"recurrence inválida: {data['recurrence']!r} — {sorted(RECURRENCE)}")
        if "per_month" in data:
            v = data["per_month"]
            _need(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0,
                  "per_month deve ser número > 0")
        if "duration" in data:                       # aceita '1h30m'/'45m'/minutos; guarda em minutos
            mins = util.parse_duration(data.pop("duration"))
            _need(bool(mins) and mins > 0, "duration deve ser > 0")
            data["duration_min"] = mins
        if "duration_min" in data:
            v = data["duration_min"]
            _need(isinstance(v, int) and not isinstance(v, bool) and v > 0, "duration_min deve ser inteiro positivo (minutos)")
        if t in {"process.added", "process.updated"} and data.get("recurrence") in RECURRENCE_NEEDS_COUNT:
            _need(data.get("per_month") or (eid in state.processes and state.processes[eid].per_month),
                  f"recurrence '{data['recurrence']}' exige per_month (execuções por mês)")
        _int15(data, "maturity")
        if t == "process.added":
            _need(by != "agent" or ev.get("source"), "process.added por agente exige --source")
        if t in {"process.updated", "process.retired"}:
            _need(state.processes[eid].status == "ativo", f"processo {eid} já foi aposentado")
    if t.startswith("opportunity."):
        if data.get("process"):
            _need(data["process"] in state.processes, f"process: {data['process']} não existe")
        if data.get("kind"):
            _need(data["kind"] in OPP_KINDS, f"kind inválido: {data['kind']!r} — {sorted(OPP_KINDS)}")
        if "hours_saved" in data:
            v = data["hours_saved"]
            _need(isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0, "hours_saved deve ser número ≥ 0")
        if data.get("goal"):
            _need(data["goal"] in plan.goals, f"goal: '{data['goal']}' não existe no PLANNING/goals.md")
        if data.get("project"):
            _need(data["project"] in plan.projects, f"project: '{data['project']}' não existe no PLANNING/goals.md")
        for f in ("impact", "confidence", "ease"):
            _int15(data, f, hint=" — o que cada nota significa: brain opportunity rubric")
        if data.get("ice_suggested"):
            _need(by == "agent", f"{t}: só o agente sugere ICE (by=agent); ICE do dono é declaração, sem ice_suggested")
        if t in {"opportunity.added", "opportunity.updated"}:
            # projeto/entregável só nascem da promoção (gate); goal aqui é só o alvo pretendido
            _need("project" not in data and "deliverable" not in data,
                  f"{t}: project/deliverable só via `brain opportunity promote` (gate do dono)")
        if t == "opportunity.added":
            _need(by != "agent" or ev.get("source"), "opportunity.added por agente exige --source")
            _need(by == "owner" or data.get("status", "ideia") == "ideia",
                  "agente só cria oportunidade em status 'ideia'")
            ice = [f for f in ("impact", "confidence", "ease") if f in data]
            _need(not ice or len(ice) == 3, "ICE no cadastro exige impact, confidence e ease juntos")
            _need(not ice or by == "owner" or data.get("ice_suggested"),
                  "agente só grava ICE como sugestão (ice_suggested)")
            if data.get("status"):
                _need(data["status"] in OPP_STATUS, f"status inválido: {data['status']!r}")
        if t == "opportunity.status":
            st = data["status"]
            _need(st in OPP_STATUS, f"status inválido: {st!r} — {sorted(OPP_STATUS)}")
            _need(by == "owner" or st == "ideia",
                  "agente só pode gravar status 'ideia' — mover oportunidade é do dono")
            if st in OPP_REASON_STATUS:
                _need(data.get("reason"), f"status '{st}' exige reason (motivo)")
            if st == "em-andamento":
                _need(state.opportunities[eid].promoted,
                      f"{eid}: 'em-andamento' só depois de promover (`brain opportunity promote`, "
                      "qualquer nível) — use o gate")
        if t == "opportunity.scored" and by != "owner":
            _need(data.get("ice_suggested"), "agente só grava ICE como sugestão (ice_suggested)")
        if t == "opportunity.promoted":
            _need(by == "owner", "promover oportunidade é do dono (gate)")
            _need(data.get("goal") in plan.goals, "promoted: goal não existe no PLANNING/goals.md")
            if data.get("project"):
                proj = plan.projects.get(data["project"])
                _need(proj is not None, "promoted: projeto não existe no PLANNING/goals.md")
                _need(proj.goal_id == data["goal"],
                      f"promoted: projeto {data['project']} não pertence a {data['goal']}")
            if data.get("deliverable"):
                _need("project" in data, "promoted: deliverable exige o projeto pai")
                d = plan.deliverables.get(data["deliverable"])
                _need(d is not None, "promoted: entregável não existe no PLANNING/goals.md")
                _need(d.project_id == data["project"],
                      f"promoted: entregável {data['deliverable']} não pertence a {data['project']}")
            _need(not state.opportunities[eid].promoted, f"{eid} já foi promovida")
    if t.startswith("doc."):
        tgt = data["target"]
        _need(tgt in state.processes or tgt in state.opportunities, f"doc: alvo {tgt!r} não existe (PROC-… ou OPP-…)")
        _need(ev.get("id") == tgt, "doc: id do evento deve ser o alvo")
        if t == "doc.linked":
            _need(data["kind"] in DOC_KINDS, f"kind de documento inválido: {data['kind']!r} — {sorted(DOC_KINDS)}")
        else:                            # unlinked / suggested: o doc precisa estar ligado ao alvo
            coll = state.processes if tgt in state.processes else state.opportunities
            _need(any(d.ref == data["ref"] for d in coll[tgt].docs), f"doc: {data['ref']!r} não está ligado a {tgt}")
        if t == "doc.synced":
            _need(isinstance(data["fields"], dict) and all(isinstance(v, str) for v in data["fields"].values()),
                  "doc.synced: fields é {campo: texto}")
        if t in ("doc.close_approved", "doc.closed"):
            _validate_doc_close(state, t, tgt, data)
