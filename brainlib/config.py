"""Configuração da instância (config/brain.toml) + caminhos do vault."""
from __future__ import annotations

import copy
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import util

DEFAULTS: dict = {
    "owner": {"id": "eu", "name": "Dono do cérebro"},
    "timezone": "America/Sao_Paulo",
    "work": {
        "days": [1, 2, 3, 4, 5],          # ISO: 1=seg … 7=dom
        "start": "09:00",
        "end": "18:00",
        "lunch": "12:00-13:00",            # "" desliga
    },
    "vacations": [],                       # [{start="2026-10-21", end="2026-10-30"}]
    "focus": {
        "mode": "ics",                     # "google" (porta do calendário) | "ics" (sem escrita)
        "calendar": "primary",
        "horizon_days": 7,
        "block_min": 30,
        "block_max": 120,
        "daily_max_min": 180,
        "buffer_min": 10,
        "default_effort_min": 60,
        "title_prefix": "Foco",
        "decline_message": "Em bloco de foco planejado.",
    },
    "outbound": {"allow": [], "daily_max": 10},
    "publish": {"destinations": []},       # ["slack:#seu-canal", "drive:<folder-id>"]
    "oppdrive": {"enabled": False,         # porta das pastas de oportunidade (AGENTS.md, porta 6)
                 "root": "",               # id/URL da pasta-raiz no Drive: o agente só cria DENTRO dela
                 "tools": [],              # ferramentas MCP da porta liberadas ao agente headless (criar arquivo, sugerir no Docs)
                 "close_tools": []},       # fecho ([Done]/lixeira): só na sessão interativa, nunca no noturno nem nas ações ⚡
    "feedback": {"repo": "BVLCQ/second-brain-framework", "allow_hosts": []},   # porta 7: sugestões/bugs viram issues aqui (token GITHUB_TOKEN em config/.env)
    "memory": {
        "engine": "none",                  # "hindsight" quando o servidor estiver no ar
        "url": "http://localhost:8888",
        "bank": "brain",                   # banco único nos dois modos (decisão 8 do dono)
        "mem_bank": "brain-mem",           # legado dos dois bancos antigos — rebuild apaga do servidor
        "raw_bank": "brain-raw",           # legado — idem
        "recall_hook": False,              # hook de recall no Claude Code (true quando `brain harness connect claude-code` roda)
        "max_file_mb": 25,
        "timeout_s": 120,
        "recall_half_life_days": 45,       # meia-vida (dias) do decaimento temporal no recall (0 = desliga)
        # modos (guides/memory.md): embed = banco único de chunks, zero LLM, zero egress.
        # full = banco único com extração de fatos, observações e mental models.
        "extract": False,                  # full: extração de fatos do RAW com contexto do ledger
        "cloud_llm": False,                # true = o dono ativou o envio à própria API (chave no .env)
        "mental_models": False,            # true = liga os mental models (só full; brain memory models)
        "raw_awaiting_dump": "degraded",   # embed: "degraded" · full: "hold" (nada nasce sem identidade)
        "degraded_after_days": 7,          # embed: RAW sem /dump entra degradado após N dias (0 = envia já)
        "exclude_types": ["connectors", "github"],   # tipos do RAW que não vão ao banco (§3.2 do plano)
        "entity_types": {"pessoa": "PERSON", "projeto": "PROJECT", "area": "ORG"},
        # provedores (plano memory-providers.md): a ESCOLHA mora aqui; a chave mora no config/.env
        "llm_provider": "",                    # "" = ainda não escolhido · anthropic|openai|fireworks|zai|lmstudio|custom (só full)
        "llm_key_provider": "",                # provedor dono da chave do LLM (troca sem chave nova apaga)
        "llm_key_base_url": "",                # endereço a que essa chave pertence
        "llm_models": "",                      # "retain=…,consolidation=…" por operação (vazio = recomendados do provedor)
        "llm_pinned": "",                      # operações com modelo FIXADO pelo dono; as outras seguem o mais novo da linha
        "llm_follow_v": 0,                     # 1 = llm_pinned vale (0 = instância anterior: o Brain deduz quem segue)
        "llm_effort": "",                      # esforço dito pelo dono: "high" ou "default=high,retain=low" (vazio = padrão)
        "embeddings_provider": "local",        # local (LM Studio, zero egress) | fireworks | openai | cohere | custom
        "embeddings_key_provider": "",
        "embeddings_key_base_url": "",
        "embeddings_model": "text-embedding-bge-m3",
        "embeddings_base_url": "",
        "embeddings_dimensions": 0,            # 0 = não força (fireworks MRL usa 1536)
        "cloud_embeddings": False,             # true = embeddings fora da máquina (registro de egresso)
        "reranker_provider": "off",            # off = fusão RRF (veredito 2026-11-07) | fireworks | cohere | zeroentropy | openrouter | custom
        "reranker_key_provider": "",
        "reranker_key_base_url": "",
        "reranker_model": "",
        "reranker_base_url": "",
        "reranker_max_candidates": 0,
        "cloud_reranker": False,               # true = pergunta+candidatos vão a uma API externa
        "decision_provider": "off",            # off (padrão) | hindsight · openai · typesafe (nuvem) | local (/v1/systemone)
        "decision_model": "",
        "decision_base_url": "",
        "decision_recall": False,              # true = decisor julga candidatos no recall (só full + hindsight)
        "decision_max_candidates": 0,          # teto explícito de candidatos quando decision_recall = true
        "decision_recall_saved_reranker_cap": "",  # cap do reranker guardado enquanto o recall usa o decisor
        "cloud_decision": False,               # true = trechos de memória vão à nuvem do Hindsight para julgamento
    },
    "runner": {"agent": "auto", "command": "", "prompt": "/update", "timeout_min": 45, "fallback": True,
               "schedule": "09:00",           # horário padrão da rotina diária ("HH:MM" | "off" | "nao-agendar")
               "model": "claude-haiku-5-5",   # modelo do claude no noturno ("" = padrão do claude); só vale no preset claude
               "claude_config_dir": "",       # pasta de configuração (login) do claude só do cérebro ("" = conta padrão)
               "allow": []},              # ferramentas MCP de LEITURA do agente headless (noturno e TUI)
    "tui": {"agent_allow": [],             # ferramentas extras do agente nas ações ⚡ do TUI (ex.: MCP de escrita)
            "model": "claude-haiku-5-5", "effort": "",   # modelo e esforço do claude nas ações ⚡ ("" = padrão do claude)
            "open": {}},                  # sinônimo antigo de [open]; extensão → aplicativo
    "open": {"mode": "auto", "ide": ""},  # auto = IDE se houver, senão leitor; ide = aplicativo padrão
    "backup": {"enabled": False, "max_file_mb": 50, "keep": 8, "weekday": 7, "local_dir": ""},
    # require_signature fica false: os commits deste repo não são assinados. Ligar (ou apontar
    # allowed_signers/trusted_key) recusa ponta sem assinatura e não move o HEAD.
    "update": {"require_signature": False, "allowed_signers": "", "trusted_key": ""},
    "views": {"wins_weeks": 8, "timeline_back_days": 90, "timeline_ahead_days": 45,
              "stale_project_days": 14, "aging_warn_days": 7},
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


@dataclass
class Instance:
    root: Path
    vault: Path
    config_dir: Path
    cfg: dict

    @property
    def owner_id(self) -> str:
        return self.cfg["owner"]["id"]

    @property
    def inbox(self) -> Path:
        return self.vault / "RAW" / "inbox"

    @property
    def processed(self) -> Path:
        return self.vault / "PROCESSED"

    @property
    def fresh(self) -> Path:
        return self.vault / "FRESH"

    @property
    def planning_file(self) -> Path:
        return self.vault / "PLANNING" / "goals.md"

    @property
    def planning_log(self) -> Path:
        return self.vault / "PLANNING" / "log.md"

    @property
    def reports(self) -> Path:
        return self.vault / "reports"

    @property
    def logs(self) -> Path:
        return self.vault / "logs"

    @property
    def state_file(self) -> Path:
        return self.config_dir / ".state.json"

    @property
    def env_file(self) -> Path:
        return self.config_dir / ".env"

    def rel(self, path: Path) -> str:
        return util.relpath(path, self.vault)


def _find_home() -> Path:
    """BRAIN_HOME vence; senão, sobe do cwd até achar config/brain.toml; senão, o repo."""
    env = os.environ.get("BRAIN_HOME")
    if env:
        return Path(env)
    here = Path.cwd().resolve()
    for cand in (here, *here.parents):
        if (cand / "config" / "brain.toml").exists() or (cand / "vault" / "PLANNING" / "goals.md").exists():
            return cand
    return Path(__file__).resolve().parent.parent


def load(root: Path | None = None) -> Instance:
    """Raiz explícita vence o ambiente; sem ela, BRAIN_HOME / cwd / repo."""
    if root is not None:
        root = Path(root)
        vault, config_dir = root / "vault", root / "config"
    else:
        root = _find_home()
        vault = Path(os.environ.get("BRAIN_VAULT") or root / "vault")
        config_dir = Path(os.environ.get("BRAIN_CONFIG") or root / "config")
    return Instance(root=root, vault=vault, config_dir=config_dir, cfg=_read_cfg(config_dir))


def reload(inst: Instance) -> Instance:
    """Relê o brain.toml da MESMA instância (mesmo vault e pasta de config, inclusive os de BRAIN_VAULT/BRAIN_CONFIG)."""
    return Instance(root=inst.root, vault=inst.vault, config_dir=inst.config_dir, cfg=_read_cfg(inst.config_dir))


def _read_cfg(config_dir: Path) -> dict:
    cfg_file = config_dir / "brain.toml"
    user: dict = {}
    if cfg_file.exists():
        try:
            user = tomllib.loads(cfg_file.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise util.BrainError(f"config/brain.toml inválido: {e}") from e
    cfg = _merge(DEFAULTS, user)
    try:
        util.set_timezone(cfg["timezone"])
    except (KeyError, ValueError, TypeError) as e:     # ZoneInfoNotFoundError é KeyError: BrainError em vez de traceback
        raise util.BrainError(f"config/brain.toml: timezone inválido {cfg['timezone']!r}", code=5) from e
    rh = cfg["memory"].get("recall_hook", False)
    if rh == "auto":
        cfg["memory"]["recall_hook"] = False
        rh = False
    if not (rh is True or rh is False):
        raise util.BrainError(f"config/brain.toml: [memory].recall_hook inválido {rh!r} — use true ou false", code=5)
    return cfg


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        ks = k.strip()
        if ks and not ks.startswith("#"):
            values[ks] = v.strip().strip('"').strip("'")
    return values


def load_env(inst: Instance) -> dict[str, str]:
    """Lê config/.env e, se existir, config/hindsight.env.

    Com o arquivo da memória presente, HINDSIGHT_API_* vêm só dele — a chave apagada na troca
    de provedor não volta do config/.env. GOOGLE_* e GITHUB_TOKEN continuam no config/.env.
    Ambiente do processo tem precedência. Nunca imprime valores.
    """
    values = _parse_env_file(inst.env_file)
    hs = inst.config_dir / "hindsight.env"
    if hs.exists():
        for k in [k for k in values if k.startswith("HINDSIGHT_API_")]:
            values.pop(k, None)
        values.update(_parse_env_file(hs))
    for k in list(values):
        if os.environ.get(k):
            values[k] = os.environ[k]
    return values


# ── permissões do agente (brain agent allow) ─────────────────────────────────
# Verbos que, no nome de uma ferramenta MCP, indicam ESCRITA no mundo exterior: nunca são liberados por `brain agent allow`.
# Enviar, postar ou mover algo de verdade passa pelas portas (/outbox, /publish, /focus), cada uma com o seu gate.
WRITE_VERBS = {"send", "post", "create", "update", "delete", "remove", "move", "schedule", "add", "upload", "share", "transition",
               "edit", "reply", "forward", "trash", "untrash", "publish", "write", "patch", "put", "respond", "invite",
               "archive", "label", "unlabel", "complete", "reopen", "resolve", "save", "append", "copy", "insert", "assign",
               "merge", "approve", "reject", "cancel", "import", "submit"}
# nomes de ferramenta que não trazem verbo de escrita óbvio, mas escrevem (lista explícita; some conforme os MCPs que você usa)
EXTERNAL_WRITE_TOOLS: set[str] = {"mcp__slack__slack_send_message", "mcp__slack__slack_send_message_draft"}
PLAIN_TOOLS = {"Read", "Edit", "Write", "Glob", "Grep", "NotebookEdit", "WebFetch", "WebSearch", "Task"}
# O preset headless deixa estes de fora de propósito: escrita arbitrária e saída para a web.
# `agent allow` e "liberar sempre" não os recolocam (#214, #227).
DENIED_PLAIN_TOOLS = frozenset({"Edit", "Write", "NotebookEdit", "WebFetch", "WebSearch", "Task"})
SAFE_PLAIN_TOOLS = PLAIN_TOOLS - DENIED_PLAIN_TOOLS
ALLOW_SCOPES = {"tui": ("tui", "agent_allow"), "runner": ("runner", "allow")}
# Primeira palavra de um Bash que, com ou sem `:*`, vira shell, interpretador ou saída da máquina.
# `python*` casa python, python3, python3.12. Vale também com caminho absoluto (`/usr/bin/env`).
_LAUNCHERS = frozenset({
    "bash", "sh", "zsh", "dash",
    "node", "perl", "ruby", "php",
    "env", "xargs", "find", "awk", "sed",
    "curl", "wget", "ssh", "scp",
    "git", "gh", "osascript", "open", "sudo",
})


def _words(name: str) -> set[str]:
    import re
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return {w.lower() for w in re.split(r"[_\-.*\s]+", spaced) if w}


def is_external_write(rule: str) -> bool:
    """Regra de ferramenta MCP que escreve fora (heurística por verbo no nome + lista explícita)."""
    if rule in EXTERNAL_WRITE_TOOLS:
        return True
    if not rule.startswith("mcp__"):
        return False
    tool = rule.split("__")[-1] if rule.count("__") >= 2 else ""
    if not tool or "*" in tool:          # `mcp__slack`, `mcp__slack__*`: o servidor inteiro, envio incluso — não dá para provar leitura
        return True
    return bool(_words(tool) & WRITE_VERBS)


def bash_program(body: str) -> str:
    """Primeira palavra de um corpo ``Bash(...)``. O sufixo ``:*`` do prefixo não entra na palavra."""
    import shlex
    core = (body or "").strip()
    if core.endswith(":*"):
        core = core[:-2].strip()
    if not core:
        return ""
    try:
        words = shlex.split(core, posix=True)
    except ValueError:
        words = core.split()
    return words[0] if words else ""


def is_launcher(program: str) -> bool:
    """Shell, interpretador ou lançador — inclusive com caminho absoluto (`/usr/bin/env`, `python3.12`)."""
    from pathlib import Path
    name = Path(program or "").name.lower()
    return name in _LAUNCHERS or name.startswith("python")


def check_allow_rule(rule: str) -> str:
    """Valida o formato da regra. Devolve a regra normalizada; levanta BrainError(code=4) se for inválida ou de escrita externa.

    Recusa shell/interpretador/lançador (`Bash(bash:*)`, `Bash(/usr/bin/env:*)`) e as ferramentas que o
    headless deixa de fora (Write, Edit, WebFetch, WebSearch, Task). ``Bash(./brain note:*)`` e MCP de leitura passam."""
    import re
    rule = (rule or "").strip()
    if not rule or "\n" in rule or len(rule) > 300:
        raise util.BrainError("regra de permissão vazia, com quebra de linha ou grande demais", code=4)
    bare = rule.split("(", 1)[0]
    if bare in DENIED_PLAIN_TOOLS:
        raise util.BrainError(
            f"{bare} não é liberada por aqui — escrita de arquivo, web e Task ficam fora do agente headless",
            code=4)
    m = re.fullmatch(r"Bash\((.+)\)", rule)
    if m:
        body = m.group(1).strip()
        if not body or ("*" in body and not re.fullmatch(r"[A-Za-z0-9_./-][A-Za-z0-9_./ -]*:\*", body)):
            raise util.BrainError("Bash(*) ou curinga amplo liberaria qualquer comando — escreva o prefixo literal, ex.: Bash(./brain:*)", code=4)
        prog = bash_program(body)
        if is_launcher(prog):
            raise util.BrainError(
                f"Bash({prog}…) é shell, interpretador ou lançador — não liberaria um comando, liberaria a máquina",
                code=4)
        return rule
    if re.fullmatch(r"mcp__[A-Za-z0-9_.-]+(__[A-Za-z0-9_.*-]+)?", rule):
        if is_external_write(rule):
            raise util.BrainError(f"{rule} escreve no mundo exterior (enviar, postar, criar, mover…): não é liberada por aqui — "
                                  "isso passa pelas portas (/outbox, /publish, /focus), cada uma com o seu gate", code=4)
        return rule
    if re.fullmatch(r"(%s)(\(.+\))?" % "|".join(sorted(SAFE_PLAIN_TOOLS)), rule):
        return rule
    raise util.BrainError(f"regra inválida: {rule!r} — use Bash(prefixo:*), mcp__servidor__ferramenta ou uma ferramenta "
                          f"({', '.join(sorted(SAFE_PLAIN_TOOLS))})", code=4)


def _array_span(text: str, start: int) -> int:
    """Índice logo depois do `]` que fecha o array que abre em `start` (respeita strings e comentários de linha)."""
    depth, i, in_str, esc = 0, start, False, False
    while i < len(text):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "#":
            i = text.find("\n", i)
            if i == -1:
                break
        elif c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise util.BrainError("config/brain.toml: array de permissões sem fechamento", code=5)


def _toml_value(v) -> str:
    """Serializa um valor escalar/lista/dict raso como TOML válido."""
    import json
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, dict):
        return json.dumps(v, ensure_ascii=False)          # TOML inline table — JSON é válido aqui
    return json.dumps(str(v), ensure_ascii=False)


def set_keys(inst, section: str, updates: dict, path_name: str = "brain.toml") -> list[str]:
    """Upsert de chaves escalares em `[section]` (brain.toml por padrão), preservando
    comentários e o resto do arquivo. Valida o TOML inteiro antes de gravar.
    Devolve as chaves efetivamente mudadas (valor novo ≠ atual)."""
    import re
    path = inst.config_dir / path_name
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    cur = tomllib.loads(text) if text.strip() else {}
    changed: list[str] = []
    for key, val in updates.items():
        if (cur.get(section) or {}).get(key) == val:
            continue
        changed.append(key)
        line = f"{key} = {_toml_value(val)}"
        head = re.search(rf"^\[{re.escape(section)}\]\s*(#.*)?$", text, re.M)
        if head is None:
            add = (f"\n\n[{section}]\n" if text.strip() else f"[{section}]\n") + line + "\n"
            text = text.rstrip("\n") + add
            continue
        nxt = re.search(r"^\[", text[head.end():], re.M)
        end = head.end() + nxt.start() if nxt else len(text)
        body = text[head.end():end]
        km = re.search(rf"^{re.escape(key)}\s*=", body, re.M)
        if km is None:
            text = text[:head.end()] + f"\n{line}" + text[head.end():]
        else:
            at = head.end() + km.end()
            if text[at:].lstrip().startswith("[") and not text[at:].lstrip().startswith("[["):
                close = _array_span(text, text.index("[", at))       # valor lista (mesmo multilinha): troca inteira
                text = text[:head.end() + km.start()] + line + text[close:]
            else:
                tail = text[at:]
                if "\n" in tail:
                    text = text[:head.end() + km.start()] + line + tail[tail.index("\n"):]
                else:
                    text = text[:head.end() + km.start()] + line + "\n"
    if not changed:
        return changed
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise util.BrainError(f"a mudança deixaria o {path_name} inválido ({e}); nada foi gravado", code=5) from e
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    util.atomic_write(path, text if text.endswith("\n") else text + "\n")
    os.chmod(path, mode)
    return changed


def add_allow(inst, rule: str, scope: str = "tui") -> tuple[str, bool]:
    """Grava `rule` em [tui].agent_allow (scope tui) ou [runner].allow (scope runner) preservando comentários e o resto do arquivo.
    Valida o TOML inteiro antes de gravar. Devolve (regra, já_existia).

    Liberar ferramenta é ato do dono presente: o agente (BRAIN_AGENT) e o noturno não gravam (#214)."""
    import json
    import re
    from . import gates
    gates.require_owner_present("agent allow")
    if scope not in ALLOW_SCOPES:
        raise util.BrainError(f"scope inválido: {scope!r} — use tui ou runner", code=4)
    rule = check_allow_rule(rule)
    table, key = ALLOW_SCOPES[scope]
    path = inst.config_dir / "brain.toml"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    cur = tomllib.loads(text) if text.strip() else {}
    have = list((cur.get(table) or {}).get(key, []))
    if rule in have:
        return rule, True
    new_list = json.dumps(have + [rule], ensure_ascii=False)
    head = re.search(rf"^\[{table}\]\s*(#.*)?$", text, re.M)
    if head is None:
        text = text.rstrip("\n") + (f"\n\n[{table}]\n" if text.strip() else f"[{table}]\n") + f"{key} = {new_list}\n"
    else:
        nxt = re.search(r"^\[", text[head.end():], re.M)
        end = head.end() + nxt.start() if nxt else len(text)
        body = text[head.end():end]
        km = re.search(rf"^{key}\s*=\s*\[", body, re.M)
        if km is None:
            text = text[:head.end()] + f"\n{key} = {new_list}" + text[head.end():]
        else:
            open_at = head.end() + km.end() - 1
            close = _array_span(text, open_at)
            text = text[:head.end() + km.start()] + f"{key} = {new_list}" + text[close:]
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise util.BrainError(f"a mudança deixaria o brain.toml inválido ({e}); nada foi gravado", code=5) from e
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    util.atomic_write(path, text if text.endswith("\n") else text + "\n")
    os.chmod(path, mode)
    return rule, False
