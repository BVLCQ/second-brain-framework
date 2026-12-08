"""Dobra (fold) do livro-razão: eventos em ordem → estado atual de cada entidade.

Nada aqui escreve. O estado é sempre reconstruível a partir do ledger.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from . import ids, schema, util

# Execuções por mês de cada recorrência (sob-demanda/por-evento usam `per_month` do processo).
RUNS_PER_MONTH = {"diaria": 21, "semanal": 4.33, "quinzenal": 2.17, "mensal": 1, "trimestral": 1 / 3}
# Prefixo do ID → nome da coleção em State (o ID é PREFIXO-####, de qualquer tamanho de prefixo).
PREFIX_COLL = {ids.prefix("action"): "actions", ids.prefix("decision"): "decisions", ids.prefix("delivery"): "deliveries",
               ids.prefix("proposal"): "proposals", ids.prefix("message"): "messages", ids.prefix("share"): "shares",
               ids.prefix("focus"): "focus_plans", ids.prefix("process"): "processes",
               ids.prefix("opportunity"): "opportunities", ids.prefix("question"): "questions",
               ids.prefix("feedback"): "feedbacks"}
LIST_LABEL = {"mine": "minhas", "waiting": "aguardando", "watching": "observando"}
_new_list = list  # Action tem um campo chamado `list`, que sombreia o builtin no corpo da classe


@dataclass
class Person:
    id: str
    name: str
    aliases: list[str] = field(default_factory=list)
    role: str = ""
    relation: str = ""
    email: str = ""
    added: str = ""
    demo: bool = False          # identidade fictícia declarada: o portão público não trata o nome como vazamento

    def names(self) -> list[str]:
        return [self.name, self.id, *self.aliases] + ([self.email] if self.email else [])


@dataclass
class Action:
    id: str
    title: str
    owner: str
    list: str = "mine"
    status: str = "aberta"           # aberta | fazendo | aguardando | fechada | descartada
    due: date | None = None
    due_suggested: bool = False      # prazo sugerido pelo agente; qualquer data do dono (ou confirmação) zera
    due_reason: str = ""             # por que o agente sugeriu essa data
    effort_min: int | None = None
    project: str | None = None
    deliverable: str | None = None
    blocked_by: _new_list[str] = field(default_factory=_new_list)
    unblocks: _new_list[str] = field(default_factory=_new_list)
    people: _new_list[str] = field(default_factory=_new_list)
    priority: str = "normal"
    parked: bool = False             # "depois": o dono adiou de propósito (só o dono marca); sai do foco e da vista da semana, não atrasa
    link: str = ""
    origin: str = ""
    source: str = ""
    prov: str = ""
    opened: date | None = None
    closed: date | None = None
    how: str = ""
    outcome: str = ""
    not_dup: _new_list[str] = field(default_factory=_new_list)   # ações que o agente julgou NÃO serem a mesma
    duplicate_of: str = ""           # descartada/unificada como duplicada desta
    last_activity: date | None = None
    history: _new_list[dict] = field(default_factory=_new_list)

    @property
    def open(self) -> bool:
        return self.status not in ("fechada", "descartada")


@dataclass
class Decision:
    id: str
    title: str
    decided_by: list[str]
    date: date | None
    project: str | None = None
    context: str = ""
    rationale: str = ""
    supersedes: str | None = None
    superseded_by: str | None = None
    status: str = "ativa"            # ativa | substituida
    source: str = ""
    prov: str = ""
    history: list[dict] = field(default_factory=list)


@dataclass
class Delivery:
    id: str
    title: str
    date: date | None
    ref: str | None = None
    result: str = ""
    evidence: str = ""
    impact: str = ""
    source: str = ""
    prov: str = ""


@dataclass
class Artifact:
    id: str                          # caminho relativo ao vault
    kind: str
    title: str
    date: date | None
    raw: str = ""
    people: list[str] = field(default_factory=list)
    projects: list[str] = field(default_factory=list)
    summary: str = ""
    prov: str = ""
    link: str = ""                   # PROC-####/OPP-#### a que o artefato pertence (ex.: leitura de um playbook)
    deliverable: str = ""            # PROJ-#.# que o artefato sustenta (opcional; sem ele, fica no nível do projeto)


@dataclass
class Proposal:
    id: str
    kind: str
    summary: str
    target: str = ""
    evidence: str = ""
    status: str = "aberta"           # aberta | aceita | rejeitada | obsoleta (superseded antigo, sem desfecho)
    date: date | None = None
    quote: str = ""                  # fala do dono; se o sistema encerrou (superseded), o motivo que ele registrou
    seq: int = 0                     # seq do proposal.opened (eventos do dono depois dele podem torná-la obsoleta)
    into: str = ""                   # descartar-acao/unificar-acao: a ação que fica
    issue_title: str = ""            # framework: o texto PÚBLICO que vira issue no GitHub se o dono aceitar
    issue_body: str = ""
    feedback: str = ""               # framework aceita: o FB-#### (issue) que ela gerou


@dataclass
class Message:
    id: str
    to: str
    text: str
    channel: str = "slack"
    ref: str = ""
    why: str = ""
    status: str = "rascunho"         # rascunho | aprovada | enviada | falhou | cancelada
    text_sha: str = ""
    quote: str = ""
    link: str = ""
    drafted: date | None = None
    sent: date | None = None
    history: list[dict] = field(default_factory=list)


@dataclass
class Share:
    id: str
    report: str
    destination: str
    content_sha: str
    status: str = "solicitada"       # solicitada | aprovada | publicada | cancelada
    quote: str = ""
    link: str = ""
    date: date | None = None


@dataclass
class FocusPlan:
    id: str
    plan_file: str
    sha: str
    blocks: list[dict]
    status: str = "proposto"         # proposto | aprovado | aplicado | substituido
    quote: str = ""
    mode: str = ""
    applied: list[dict] = field(default_factory=list)   # [{action,start,end,event_id}]
    created: date | None = None


@dataclass
class Connector:
    key: str
    last_ok: str = ""
    last_fail: str = ""
    last_error: str = ""
    last_changed: str = ""
    last_snapshot: str = ""
    consecutive_failures: int = 0
    pulls: int = 0


@dataclass
class Area:
    id: str
    name: str
    aliases: list[str] = field(default_factory=list)
    note: str = ""
    added: str = ""


@dataclass
class DocLink:
    ref: str                         # URL, id do Drive ou caminho RAW/PROCESSED
    kind: str
    title: str = ""
    date: date | None = None
    watch: bool = False
    read: date | None = None         # última leitura registrada pelo /dump (artefato com data.link)
    suggestions: list = field(default_factory=list)   # [{date, what}] — sugestões que o agente deixou no Docs (porta oppdrive)
    synced: dict = field(default_factory=dict)        # {campo: texto} — o Resumo que o cérebro escreveu por último (porta oppdrive)
    synced_on: date | None = None
    close_approved: str = ""        # porta oppdrive, fecho: ação que o dono aprovou (rename | trash)
    closed: str = ""                # ação feita no Drive (rename | trash)


@dataclass
class Process:
    id: str
    title: str
    area: str
    owner: str = ""
    executors: list[str] = field(default_factory=list)
    recurrence: str = ""
    per_month: float | None = None
    duration_min: int | None = None
    tools: list[str] = field(default_factory=list)
    io: str = ""                     # "entradas → saídas"
    pains: list[str] = field(default_factory=list)
    maturity: int | None = None
    notes: list[str] = field(default_factory=list)
    docs: list[DocLink] = field(default_factory=list)
    status: str = "ativo"            # ativo | aposentado
    retired_reason: str = ""
    source: str = ""
    prov: str = ""
    by: str = ""
    added: date | None = None
    last_activity: date | None = None

    @property
    def runs_month(self) -> float | None:
        if self.recurrence in RUNS_PER_MONTH:
            return RUNS_PER_MONTH[self.recurrence]
        return self.per_month

    @property
    def hours_month(self) -> float | None:
        """execuções/mês × duração (h) × nº de executores (mín. 1). None se faltar recorrência ou duração."""
        runs = self.runs_month
        if not runs or not self.duration_min:
            return None
        return round(runs * self.duration_min / 60 * max(1, len(self.executors)), 2)

    @property
    def playbook(self) -> DocLink | None:
        return next((d for d in self.docs if d.kind == "playbook"), None)


@dataclass
class Opportunity:
    id: str
    title: str
    area: str
    process: str | None = None
    kind: str = "melhoria-de-processo"
    problem: str = ""
    suggestion: str = ""
    gain: str = ""
    hours_saved: float | None = None
    docs: list[DocLink] = field(default_factory=list)
    status: str = "ideia"
    impact: int | None = None
    confidence: int | None = None
    ease: int | None = None
    ice_suggested: bool = False      # ICE sugerido pelo agente; o dono confirma ou muda
    ice_reason: str = ""
    goal: str | None = None
    project: str | None = None
    deliverable: str | None = None
    promoted: str = ""               # nível da promoção: goal | project | deliverable ("" = nunca promovida)
    people: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)   # fontes (artefatos/RAW) que reforçam a oportunidade
    evidence_count: int = 0
    status_history: list[dict] = field(default_factory=list)   # {date, from, to, reason}
    # marcos da solução, na ordem do ledger: {date, kind: mapeada|reformulada|status|promovida|nota, ...} — a
    # "Evolução da solução" do one-pager (como a oportunidade foi vista ao ser mapeada e como a análise a mudou)
    timeline: list[dict] = field(default_factory=list)
    source: str = ""
    prov: str = ""
    by: str = ""
    added: date | None = None
    last_activity: date | None = None

    @property
    def score(self) -> int | None:
        if self.impact and self.confidence and self.ease:
            return self.impact * self.confidence * self.ease
        return None


@dataclass
class Question:
    id: str
    text: str
    options: list[str] = field(default_factory=list)
    context: list[str] = field(default_factory=list)      # refs: IDs (TASK-…, PROJ-…), pessoa, caminho do RAW
    run: str = ""                                          # id da rodada do agente que perguntou
    kind: str = "outro"
    status: str = "aberta"                                 # aberta | respondida | aplicada | descartada
    answer: str = ""
    free: bool = False                                     # a resposta não é uma das opções
    how: str = ""                                          # o que o agente fez com a resposta
    reason: str = ""                                       # motivo do descarte
    source: str = ""
    prov: str = ""
    asked: date | None = None
    answered: date | None = None

    @property
    def key(self) -> tuple:
        return schema.question_key(self.text, self.context)


@dataclass
class Feedback:
    id: str
    kind: str                      # sugestao | bug
    title: str
    body: str = ""
    status: str = "pendente"       # pendente | criado | falhou | retirado | retratado
    number: int | None = None      # nº do issue no GitHub
    url: str = ""
    issue_state: str = ""          # '' nunca sincronizado | open | closed (última leitura do GitHub)
    issue_reason: str = ""         # completed | not_planned | '' (por que fechou)
    issue_diverged: bool = False   # o corpo no GitHub não é o texto que o Brain enviou
    error: str = ""                # última tentativa de push/retract que não subiu
    source: str = ""
    prov: str = ""
    by: str = ""
    added_by: str = ""
    pushed_by: str = ""
    reason: str = ""
    comment_url: str = ""
    retract_mode: str = ""
    evidence: str = ""
    added: date | None = None
    pushed: date | None = None
    synced: date | None = None
    proposal: str = ""             # PROP-#### framework que o dono aceitou e originou este FB (só local)
    text_sha: str = ""             # hash do texto exato que subiria, no último add/revise
    history: list[dict] = field(default_factory=list)


@dataclass
class State:
    events: list[dict] = field(default_factory=list)
    people: dict[str, Person] = field(default_factory=dict)
    merged_people: dict[str, str] = field(default_factory=dict)   # id aposentado → id que o absorveu
    actions: dict[str, Action] = field(default_factory=dict)
    decisions: dict[str, Decision] = field(default_factory=dict)
    deliveries: dict[str, Delivery] = field(default_factory=dict)
    artifacts: dict[str, Artifact] = field(default_factory=dict)
    raw_index: dict[str, str] = field(default_factory=dict)
    proposals: dict[str, Proposal] = field(default_factory=dict)
    messages: dict[str, Message] = field(default_factory=dict)
    shares: dict[str, Share] = field(default_factory=dict)
    focus_plans: dict[str, FocusPlan] = field(default_factory=dict)
    connectors: dict[str, Connector] = field(default_factory=dict)
    runs: dict[str, dict] = field(default_factory=dict)
    deliverable_events: dict[str, list[dict]] = field(default_factory=dict)
    progress: dict[str, list[dict]] = field(default_factory=dict)
    plan_changes: list[dict] = field(default_factory=list)
    areas: dict[str, Area] = field(default_factory=dict)
    processes: dict[str, Process] = field(default_factory=dict)
    opportunities: dict[str, Opportunity] = field(default_factory=dict)
    questions: dict[str, Question] = field(default_factory=dict)
    feedbacks: dict[str, Feedback] = field(default_factory=dict)

    def max_seq(self) -> int:
        return self.events[-1]["seq"] if self.events else 0

    def collection(self, entity: str) -> dict:
        return {"person": self.people, "action": self.actions, "decision": self.decisions,
                "delivery": self.deliveries, "artifact": self.artifacts,
                "proposal": self.proposals, "message": self.messages, "share": self.shares,
                "focus": self.focus_plans, "area": self.areas, "process": self.processes,
                "opportunity": self.opportunities, "question": self.questions,
                "feedback": self.feedbacks}[entity]

    def next_id(self, prefix: str) -> str:
        coll = getattr(self, PREFIX_COLL[prefix])
        nums = [int(k.split("-")[1]) for k in coll]
        return f"{prefix}-{(max(nums) + 1 if nums else 1):04d}"

    def person_name(self, pid: str | None) -> str:
        if not pid:
            return "—"
        p = self.people.get(pid)
        return p.name if p else pid

    def blocked(self, a: Action) -> list[str]:
        """Bloqueios ativos: ações referenciadas em blocked_by que ainda estão abertas."""
        out = []
        for ref in a.blocked_by:
            other = self.actions.get(ref)
            if other is not None and other.open:
                out.append(ref)
        return out

    def effective_status(self, a: Action) -> str:
        if a.open and self.blocked(a):
            return "bloqueada"
        return a.status


def _d(value) -> date | None:
    try:
        return util.parse_date(value)
    except util.BrainError:
        return None


def _merge_person(st: State, old_id: str, into: str) -> None:
    """Aposenta `old_id`: nomes, aliases e e-mail viram aliases de `into`; referências são redirecionadas."""
    old, new = st.people.pop(old_id), st.people[into]
    for alias in [old.id, old.name, old.email, *old.aliases]:
        if alias and alias not in new.names():
            new.aliases.append(alias)
    for f in ("role", "relation", "email"):
        if not getattr(new, f) and getattr(old, f):
            setattr(new, f, getattr(old, f))
    st.merged_people[old_id] = into

    def swap(ids: list[str]) -> None:
        for i, v in enumerate(ids):
            if v == old_id:
                ids[i] = into
        ids[:] = list(dict.fromkeys(ids))

    for a in st.actions.values():
        if a.owner == old_id:
            a.owner = into
        swap(a.people)
    for d in st.decisions.values():
        swap(d.decided_by)
    for art in st.artifacts.values():
        swap(art.people)
    for m in st.messages.values():
        if m.to == old_id:
            m.to = into
    for pr in st.processes.values():
        if pr.owner == old_id:
            pr.owner = into
        swap(pr.executors)
    for o in st.opportunities.values():
        swap(o.people)


def apply(st: State, ev: dict) -> None:
    schema.normalize_event(ev)                 # ledger ainda com nomes antigos continua legível (sem reescrever o arquivo)
    t, eid, data = ev["type"], ev.get("id"), ev.get("data", {})
    when = _d(ev.get("date")) or _d(ev.get("ts"))
    st.events.append(ev)

    if t == "person.added":
        st.people[eid] = Person(eid, data["name"], list(data.get("aliases", [])), data.get("role", ""),
                                data.get("relation", ""), data.get("email", ""), ev.get("date", ""),
                                bool(data.get("demo")))
    elif t == "person.updated":
        p = st.people[eid]
        for a in data.get("aliases_add", []):
            if a not in p.aliases:
                p.aliases.append(a)
        for f in ("name", "role", "relation", "email"):
            if data.get(f):
                setattr(p, f, data[f])
        if "demo" in data:
            p.demo = bool(data["demo"])
    elif t == "person.merged":
        _merge_person(st, eid, data["into"])

    elif t.startswith("action."):
        if t == "action.opened":
            st.actions[eid] = Action(
                id=eid, title=data["title"], owner=data["owner"], list=data.get("list", "mine"),
                due=_d(data.get("due")), effort_min=data.get("effort_min"),
                due_suggested=bool(data.get("due_suggested")) and bool(data.get("due")),
                due_reason=data.get("due_reason", "") if data.get("due_suggested") else "",
                project=data.get("project"), deliverable=data.get("deliverable"),
                blocked_by=list(data.get("blocked_by", [])), unblocks=list(data.get("unblocks", [])),
                people=list(data.get("people", [])),
                priority=data.get("priority", "normal"), link=data.get("link", ""),
                origin=data.get("origin", ""), source=ev.get("source", ""), prov=ev.get("prov", ""),
                not_dup=list(data.get("not_dup", [])), opened=when)
        a = st.actions[eid]
        if t == "action.updated":
            for f in ("title", "owner", "list", "status", "priority", "link", "project", "deliverable"):
                if data.get(f):
                    setattr(a, f, data[f])
            if "due" in data:
                # data nova sem due_suggested = o dono decidiu (a sugestão deixa de valer)
                a.due = _d(data["due"])
                a.due_suggested = bool(data.get("due_suggested")) and a.due is not None
                a.due_reason = data.get("due_reason", "") if a.due_suggested else ""
            if data.get("due_confirmed"):
                a.due_suggested, a.due_reason = False, ""
            if "parked" in data:
                a.parked = bool(data["parked"])
            for f in data.get("clear", []):
                if f in ("due", "effort_min", "project", "deliverable"):
                    setattr(a, f, None)
                if f == "due":
                    a.due_suggested, a.due_reason = False, ""
            if data.get("effort_min"):
                a.effort_min = data["effort_min"]
            if "blocked_by" in data:
                a.blocked_by = list(data["blocked_by"])
            if "unblocks" in data:
                a.unblocks = list(data["unblocks"])
            for p in data.get("people_add", []):
                if p not in a.people:
                    a.people.append(p)
            for o in data.get("not_dup_add", []):
                if o not in a.not_dup:
                    a.not_dup.append(o)
        elif t == "action.closed":
            a.status, a.closed, a.how = "fechada", when, data["how"]
            a.outcome = data.get("outcome", "")
        elif t == "action.dropped":
            a.status, a.closed, a.how = "descartada", when, data["reason"]
            a.duplicate_of = data.get("duplicate_of", "")
        elif t == "action.reopened":
            a.status, a.closed, a.how, a.outcome, a.duplicate_of = "aberta", None, "", "", ""
        a.last_activity = when
        a.history.append(ev)

    elif t == "decision.made":
        st.decisions[eid] = Decision(eid, data["title"], list(data["decided_by"]), when,
                                     data.get("project"), data.get("context", ""),
                                     data.get("rationale", ""), data.get("supersedes"),
                                     source=ev.get("source", ""), prov=ev.get("prov", ""), history=[ev])
        old = data.get("supersedes")
        if old and old in st.decisions:
            st.decisions[old].status, st.decisions[old].superseded_by = "substituida", eid
    elif t == "decision.superseded":
        d = st.decisions[eid]
        d.status = "substituida"
        d.superseded_by = data.get("by") or d.superseded_by
        d.history.append(ev)

    elif t == "delivery.recorded":
        st.deliveries[eid] = Delivery(eid, data["title"], when, data.get("ref"), data.get("result", ""),
                                      data.get("evidence", ""), data.get("impact", ""),
                                      ev.get("source", ""), ev.get("prov", ""))
    elif t == "deliverable.updated":
        st.deliverable_events.setdefault(eid, []).append(ev)

    elif t == "artifact.added":
        st.artifacts[eid] = Artifact(eid, data["kind"], data["title"], when, data.get("raw", ""),
                                     list(data.get("people", [])), list(data.get("projects", [])),
                                     data.get("summary", ""), ev.get("prov", ""), data.get("link", ""),
                                     ids.normalize(data.get("deliverable") or ""))
        if data.get("raw"):
            st.raw_index[data["raw"]] = eid
        tgt = st.processes.get(data.get("link", "")) or st.opportunities.get(data.get("link", ""))
        if tgt is not None:
            for d in tgt.docs:
                if d.kind in ("playbook", "one-pager"):
                    d.read = when

    elif t == "proposal.opened":
        st.proposals[eid] = Proposal(eid, data["kind"], data["summary"], data.get("target", ""),
                                     data.get("evidence", ""), date=when, seq=ev.get("seq", 0), into=data.get("into", ""),
                                     issue_title=data.get("issue_title", ""), issue_body=data.get("issue_body", ""))
    elif t in ("proposal.accepted", "proposal.rejected"):
        p = st.proposals[eid]
        p.status = "aceita" if t.endswith("accepted") else "rejeitada"
        p.quote = data["quote"]
    elif t == "proposal.superseded":
        p = st.proposals[eid]
        p.status, p.quote = data.get("outcome") or "obsoleta", data["reason"]

    elif t == "progress.declared":
        st.progress.setdefault(eid, []).append({"pct": data["pct"], "note": data.get("note", ""),
                                                "date": when})
    elif t == "plan.changed":
        st.plan_changes.append({**data, "date": when, "seq": ev["seq"]})

    elif t.startswith("message."):
        if t == "message.drafted":
            st.messages[eid] = Message(eid, data["to"], data["text"], data.get("channel", "slack"),
                                       data.get("ref", ""), data.get("why", ""),
                                       text_sha=util.sha(data["text"]), drafted=when)
        m = st.messages[eid]
        if t == "message.approved":
            m.status, m.quote = "aprovada", data["quote"]
        elif t == "message.sent":
            m.status, m.link, m.sent = "enviada", data.get("link", ""), when
        elif t == "message.failed":
            m.status = "falhou"
        elif t == "message.cancelled":
            m.status = "cancelada"
        m.history.append(ev)

    elif t.startswith("share."):
        if t == "share.requested":
            st.shares[eid] = Share(eid, data["report"], data["destination"], data["content_sha"], date=when)
        s = st.shares[eid]
        if t == "share.approved":
            s.status, s.quote = "aprovada", data["quote"]
        elif t == "share.published":
            s.status, s.link = "publicada", data.get("link", "")
        elif t == "share.cancelled":
            s.status = "cancelada"

    elif t.startswith("focus."):
        if t == "focus.planned":
            for other in st.focus_plans.values():
                if other.status in ("proposto", "aprovado"):
                    other.status = "substituido"
            st.focus_plans[eid] = FocusPlan(eid, data["plan_file"], data["sha"], data["blocks"],
                                            created=when)
        f = st.focus_plans[eid]
        if t == "focus.approved":
            f.status, f.quote = "aprovado", data["quote"]
        elif t == "focus.applied":
            f.status, f.mode = "aplicado", data["mode"]
            f.applied.extend(data["created"])
        elif t == "focus.removed":
            gone = {r.get("event_id") or r.get("uid") for r in data["removed"]}
            f.applied = [b for b in f.applied if (b.get("event_id") or b.get("uid")) not in gone]

    elif t == "connector.forgotten":
        if eid:
            st.connectors.pop(eid, None)
    elif t.startswith("connector."):
        c = st.connectors.setdefault(eid, Connector(eid))
        if t == "connector.pulled":
            # uma leitura saudável limpa o erro também: sem isto o texto do último erro fica ao lado da fonte já boa
            c.last_ok, c.consecutive_failures, c.pulls, c.last_error = ev["ts"], 0, c.pulls + 1, ""
            if data.get("changed"):
                c.last_changed, c.last_snapshot = ev["ts"], data.get("snapshot", "")
        else:
            c.last_fail, c.last_error = ev["ts"], data["error"]
            c.consecutive_failures += 1

    elif t.startswith("question."):
        if t == "question.asked":
            st.questions[eid] = Question(eid, data["text"], list(data.get("options", [])), list(data.get("context", [])),
                                         data.get("run", ""), data.get("kind", "outro"), source=ev.get("source", ""),
                                         prov=ev.get("prov", ""), asked=when)
        q = st.questions[eid]
        if t == "question.answered":
            q.status, q.answer, q.free, q.answered = "respondida", data["answer"], bool(data.get("free")) or not q.options, when
        elif t == "question.applied":
            q.status, q.how = "aplicada", data["how"]
        elif t == "question.dropped":
            q.status, q.reason = "descartada", data["reason"]

    elif t.startswith("feedback."):
        if t == "feedback.added":
            st.feedbacks[eid] = Feedback(eid, data["kind"], data["title"], data.get("body", ""),
                                         source=ev.get("source", ""),
                                         prov=ev.get("prov", ""), by=ev.get("by", ""),
                                         added_by=ev.get("by", ""), added=when,
                                         proposal=data.get("proposal", ""),
                                         text_sha=data.get("text_sha", ""))
            if data.get("proposal") in st.proposals:
                st.proposals[data["proposal"]].feedback = eid
        f = st.feedbacks[eid]
        if t == "feedback.revised":
            f.title, f.body = data.get("title", f.title), data.get("body", f.body)
            if "text_sha" in data:
                f.text_sha = data["text_sha"]
            if data.get("proposal"):
                f.proposal = data["proposal"]
                st.proposals[f.proposal].feedback = eid
        if t == "feedback.pushed":
            f.status, f.number, f.url, f.pushed = "criado", data["number"], data["url"], when
            f.pushed_by, f.error = ev.get("by", ""), ""
        elif t == "feedback.synced":
            f.issue_state, f.issue_reason, f.synced = data["state"], data.get("reason", ""), when
            f.issue_diverged = bool(data.get("diverged", False))
        elif t == "feedback.failed":
            f.error = data["error"]
            if data.get("op") != "retract":
                f.status = "falhou"
        elif t == "feedback.withdrawn":
            f.status, f.reason, f.error = "retirado", data["reason"], ""
        elif t == "feedback.retracted":
            f.status = "retratado"
            f.retract_mode = data["mode"]
            f.reason = data["reason"]
            f.comment_url = data.get("comment_url", "")
            f.evidence = data.get("evidence", "")
            f.error = ""
            if data.get("body"):
                f.body = data["body"]
        f.history.append(ev)

    elif t.startswith(("area.", "process.", "opportunity.", "doc.")):
        _apply_portfolio(st, ev, t, eid, data, when)

    elif t == "run.completed":
        st.runs[eid] = {"ts": ev["ts"], "ok": data["ok"], "steps": data.get("steps", {})}


def _apply_portfolio(st: State, ev: dict, t: str, eid: str, data: dict, when: date | None) -> None:
    if t == "area.added":
        st.areas[eid] = Area(eid, data["name"], list(data.get("aliases", [])), data.get("note", ""),
                             ev.get("date", ""))
    elif t == "area.updated":
        a = st.areas[eid]
        for al in data.get("aliases_add", []):
            if al not in a.aliases:
                a.aliases.append(al)
        for f in ("name", "note"):
            if data.get(f):
                setattr(a, f, data[f])

    elif t.startswith("process."):
        if t == "process.added":
            st.processes[eid] = Process(
                id=eid, title=data["title"], area=data["area"], source=ev.get("source", ""),
                prov=ev.get("prov", ""), by=ev.get("by", ""), added=when)
        p = st.processes[eid]
        if t in ("process.added", "process.updated"):
            for f in ("title", "area", "owner", "recurrence", "io"):
                if data.get(f):
                    setattr(p, f, data[f])
            for f in ("per_month", "duration_min", "maturity"):
                if data.get(f) is not None:
                    setattr(p, f, data[f])
            for f, attr in (("executors", "executors"), ("tools", "tools"), ("pains", "pains")):
                if f in data:
                    setattr(p, attr, list(data[f]))
            for f, attr in (("executors_add", "executors"), ("tools_add", "tools"), ("pains_add", "pains")):
                for v in data.get(f, []):
                    if v not in getattr(p, attr):
                        getattr(p, attr).append(v)
            if data.get("note"):
                p.notes.append(data["note"])
        elif t == "process.retired":
            p.status, p.retired_reason = "aposentado", data["reason"]
        p.last_activity = when

    elif t.startswith("opportunity."):
        if t == "opportunity.added":
            st.opportunities[eid] = Opportunity(
                id=eid, title=data["title"], area=data["area"], source=ev.get("source", ""),
                prov=ev.get("prov", ""), by=ev.get("by", ""), added=when,
                status=data.get("status", "ideia"))
        o = st.opportunities[eid]
        if t == "opportunity.added":
            o.timeline.append({"date": when, "kind": "mapeada", "title": data["title"], "source": ev.get("source", "")})
        elif t == "opportunity.updated" and data.get("title") and data["title"] != o.title:
            o.timeline.append({"date": when, "kind": "reformulada", "title": data["title"], "from": o.title})
        if t == "opportunity.updated" and data.get("note") and ev.get("by") == "owner":
            o.timeline.append({"date": when, "kind": "nota", "text": data["note"]})
        if t in ("opportunity.added", "opportunity.updated"):
            for f in ("title", "area", "process", "kind", "problem", "suggestion", "gain", "goal", "project"):
                if data.get(f):
                    setattr(o, f, data[f])
            if data.get("hours_saved") is not None:
                o.hours_saved = data["hours_saved"]
            for pid in data.get("people", []) + data.get("people_add", []):
                if pid not in o.people:
                    o.people.append(pid)
            if data.get("note"):
                o.notes.append(data["note"])
            if t == "opportunity.added" and data.get("impact"):
                _score(o, data, ev)
        elif t == "opportunity.status":
            o.status_history.append({"date": when, "from": o.status, "to": data["status"],
                                     "reason": data.get("reason", "")})
            o.timeline.append({"date": when, "kind": "status", "from": o.status, "to": data["status"],
                               "reason": data.get("reason", "")})
            o.status = data["status"]
            for d in o.docs:                 # o ok do fecho serve para o status em que foi dado: mudou, pede de novo
                if not d.closed:
                    d.close_approved = ""
        elif t == "opportunity.scored":
            _score(o, data, ev)
        elif t == "opportunity.evidence":
            o.evidence_count += 1
            if data["source"] not in o.evidence:
                o.evidence.append(data["source"])
        elif t == "opportunity.promoted":
            o.goal = data.get("goal") or o.goal
            o.project = data.get("project")
            o.deliverable = data.get("deliverable")
            o.promoted = "deliverable" if o.deliverable else ("project" if o.project else "goal")
            o.timeline.append({"date": when, "kind": "promovida", "goal": o.goal, "project": o.project,
                               "deliverable": o.deliverable})
        o.last_activity = when

    elif t.startswith("doc."):
        tgt = st.processes.get(data["target"]) or st.opportunities[data["target"]]
        if t == "doc.suggested":
            for d in tgt.docs:
                if d.ref == data["ref"]:
                    d.suggestions.append({"date": when, "what": data["what"]})
        elif t == "doc.synced":
            for d in tgt.docs:
                if d.ref == data["ref"]:
                    d.synced, d.synced_on = dict(data["fields"]), when
        elif t in ("doc.close_approved", "doc.closed"):
            for d in tgt.docs:
                if d.ref == data["ref"]:
                    if t == "doc.close_approved":
                        d.close_approved = data["action"]
                    else:
                        d.closed = data["action"]
                        d.title = data.get("name") or d.title
        elif t == "doc.linked":
            old = next((d for d in tgt.docs if d.ref == data["ref"]), None)
            tgt.docs = [d for d in tgt.docs if d.ref != data["ref"]]
            renamed = old is not None and "renamed_from" in data      # `oppdrive renamed`: o mesmo doc, nome novo
            tgt.docs.append(DocLink(data["ref"], data["kind"], data.get("title", ""), old.date if renamed else when,
                                    bool(data.get("watch")), read=old.read if old else None,
                                    suggestions=old.suggestions if old else [],
                                    synced=old.synced if old else {}, synced_on=old.synced_on if old else None,
                                    close_approved=old.close_approved if old else "", closed=old.closed if old else ""))
        else:
            tgt.docs = [d for d in tgt.docs if d.ref != data["ref"]]
        tgt.last_activity = when


def _score(o: Opportunity, data: dict, ev: dict) -> None:
    o.impact, o.confidence, o.ease = data["impact"], data["confidence"], data["ease"]
    o.ice_suggested = bool(data.get("ice_suggested")) and ev.get("by") == "agent"
    o.ice_reason = data.get("reason", "") if o.ice_suggested else ""


def _event_id_ok(ev: dict) -> bool:
    """Id prefixado tem de ser ids.ANY_ID. Aspas e tags não entram no modelo."""
    eid = ev.get("id")
    if eid is None:
        return True
    if not isinstance(eid, str):
        return False
    bad = "<>" + "'" + "`" + '"'
    if any(ch in eid for ch in bad):
        return False
    head = eid.split("-", 1)[0]
    if head in ids.LONG_PREFIXES or head in ("GOAL", "PROJ"):
        return ids.is_id(ids.normalize(eid))
    return True


def build(events: list[dict]) -> State:
    st = State()
    for ev in events:
        if isinstance(ev, dict) and not _event_id_ok(ev):
            continue
        try:
            apply(st, ev)
        except (KeyError, TypeError) as e:
            seq = ev.get("seq", "?") if isinstance(ev, dict) else "?"
            typ = ev.get("type", "?") if isinstance(ev, dict) else "?"
            eid = ev.get("id", "?") if isinstance(ev, dict) else "?"
            raise util.BrainError(
                f"referência quebrada/evento inválido no ledger (seq {seq}, tipo {typ}, id {eid}): {e} — rode ./brain validate",
                code=5,
            ) from e
    return st
