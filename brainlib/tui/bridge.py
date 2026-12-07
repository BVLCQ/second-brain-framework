"""Ponte do TUI com o resto do brain.

Toda ESCRITA passa por `./brain` como subprocesso — a mesma linha que o dono veria no terminal.
O TUI nunca toca no ledger nem no FRESH. Agente (⚡) roda headless com o runner configurado.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .. import forms, runner, util

FRAMEWORK = Path(__file__).resolve().parents[2]      # onde mora o script `brain` (≠ BRAIN_HOME em instâncias de demo)


@dataclass
class Result:
    args: list[str]
    rc: int
    out: str
    err: str

    @property
    def ok(self) -> bool:
        return self.rc == 0


MAX_ARG = 300
_PARSER = None


def _parser():
    global _PARSER
    if _PARSER is None:
        from .. import cli
        _PARSER = cli.build_parser()
    return _PARSER


# Nota de manutenção (#81): _subcommands e safe_args inspecionam estruturas privadas do argparse
# (_actions, _SubParsersAction, _option_string_actions) porque a stdlib não expõe introspecção
# pública de subcomandos/opções. Aceitável: qualquer quebra em Python futuro cai no try/except
# de safe_args e degrada silenciosamente para os argumentos originais (coberto em test_sec_bridge_hardening.py).
def _subcommands(p) -> dict:
    return next((a.choices for a in p._actions if isinstance(a, argparse._SubParsersAction)), {})


def safe_args(args: list[str]) -> list[str]:
    """Texto digitado que começa com '-' ("-urgente", "--no") o argparse lê como opção e o comando falha. Valor de opção
    vira `--opt=valor`; argumento posicional com '-' vai para depois de `--`, com as opções antes. Mesmo comando, só blindado."""
    try:
        p = _parser()
    except Exception:  # noqa: BLE001 — sem o parser, segue a linha como veio
        return list(args)
    i, head = 0, []
    while i < len(args) and args[i] in _subcommands(p):
        head.append(args[i])
        p = _subcommands(p)[args[i]]
        i += 1
    opts: list[str] = []
    pos: list[tuple[int, str]] = []                  # (posição em opts, valor): a ordem original se não precisar de `--`
    while i < len(args):
        a = args[i]
        act = p._option_string_actions.get(a)
        if act is None:
            pos.append((len(opts), a))
            i += 1
        elif act.nargs == 0 or i + 1 == len(args):
            opts.append(a)
            i += 1
        else:
            v = args[i + 1]
            opts += [f"{a}={v}"] if v.startswith("-") else [a, v]
            i += 2
    if any(v.startswith("-") and v != "-" for _, v in pos):
        return head + opts + ["--"] + [v for _, v in pos]
    out = list(opts)
    for n, (at, v) in enumerate(pos):
        out.insert(at + n, v)
    return head + out


def redact_args(args: list[str], secret_flags: set[str] | frozenset[str] | None = None) -> list[str]:
    """Substitui o valor de opções secretas (`--key <v>`, `--key=<v>`) por `***` antes de exibir ou logar."""
    return forms.redact_args(args, secret_flags)


def display(args: list[str]) -> str:
    """A linha que o dono veria no terminal (a que roda, blindada e sem segredos). Argumento enorme (texto de nota) é encurtado só na exibição."""
    redacted = redact_args(safe_args(args))
    shown = [a if len(a) <= MAX_ARG else f"{a[:MAX_ARG - 30]}…(+{len(a) - MAX_ARG + 30} caracteres)" for a in redacted]
    return "brain " + shlex.join(shown)


def _env(inst) -> dict:
    env = {**os.environ, "BRAIN_HOME": str(inst.root)}
    env.pop("BRAIN_NIGHTLY", None)
    return env


def _agent_env(inst) -> dict:
    return runner.agent_env(inst.cfg, {**_env(inst), "BRAIN_AGENT": "1"})


_SECRET_TO_ENV = {"--key": "BRAIN_KEY", "--emb-key": "BRAIN_EMB_KEY", "--reranker-key": "BRAIN_RERANKER_KEY"}


def split_secret_args(args: list[str]) -> tuple[list[str], dict[str, str]]:
    """Tira --key/--emb-key/--reranker-key do argv e devolve o valor para o ambiente do filho."""
    out: list[str] = []
    env: dict[str, str] = {}
    i = 0
    while i < len(args):
        a = args[i]
        flag, sep, inline = a.partition("=")
        name = _SECRET_TO_ENV.get(flag if sep else "")
        if sep and name:
            if inline and inline != "***":
                env[name] = inline
            i += 1
            continue
        if a in _SECRET_TO_ENV:
            nxt = args[i + 1] if i + 1 < len(args) else ""
            if nxt and nxt != "***":
                env[_SECRET_TO_ENV[a]] = nxt
            i += 2 if i + 1 < len(args) else 1
            continue
        out.append(a)
        i += 1
    return out, env


def run_brain(inst, args: list[str], timeout: int = 300, env_extra: dict | None = None) -> Result:
    """Chama `./brain <args>` (lista de argumentos, sem shell). Chave de provedor vai no ambiente, não no argv."""
    clean, lifted = split_secret_args(safe_args(args))
    env = _env(inst)
    for k, v in lifted.items():
        if v and v != "***":
            env[k] = v
    for k, v in (env_extra or {}).items():
        if v:
            env[k] = v
    argv = [sys.executable, str(FRAMEWORK / "brain"), *clean]
    try:
        p = subprocess.run(argv, cwd=inst.root, env=env, capture_output=True, text=True,
                           timeout=timeout, check=False, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return Result(args, 124, "", f"tempo esgotado ({timeout}s)")
    except OSError as e:                     # brain sumiu, permissão, fd esgotado: vira erro visível, não exceção no TUI
        return Result(args, 127, "", f"não consegui rodar {argv[1]}: {e}")
    return Result(args, p.returncode, p.stdout.strip(), p.stderr.strip())


# ── agente ⚡ ───────────────────────────────────────────────────────────────
OWNER_PREFIX = "O dono está presente (sessão do TUI) e pediu esta tarefa. "
STREAM_FLAGS = ["--output-format", "stream-json", "--verbose"]


def new_run_id() -> str:
    return "run-" + util.now().strftime("%Y%m%d-%H%M%S")


def run_prefix(run_id: str | None) -> str:
    if not run_id:
        return OWNER_PREFIX
    return (OWNER_PREFIX + f"Id desta rodada: {run_id}. Dúvida que precisa do dono vira pergunta: "
            f"`./brain ask add \"…\" --run {run_id} --source …` (não deixe só no relatório). ")


def _claude_flags(cfg: dict) -> list[str]:
    tui = cfg.get("tui", {})
    flags = [x for opt, key in (("--model", "model"), ("--effort", "effort")) if tui.get(key) for x in (opt, str(tui[key]))]
    return flags + STREAM_FLAGS


def _agent_name(cfg: dict) -> str | None:
    """Nome do preset que rodaria (None = nenhum agente, ou comando próprio)."""
    r = cfg["runner"]
    if r.get("command"):
        return None
    import shutil
    names = runner.AUTO_ORDER if r["agent"] == "auto" else [r["agent"]]
    for name in names:
        if name == "none":
            return None
        preset = runner.PRESETS.get(name)
        if preset and shutil.which(preset[0]):
            return name
    return None


def agent_argv(cfg: dict, prompt: str, run_id: str | None = None, extra_allow: list[str] | None = None,
               *, allow_bypass: bool = False, vault=None) -> list[str] | None:
    """Comando headless do agente configurado ([runner] em brain.toml), com o prompt dado. `run_id` entra no prompt.

    Painel e TUI chamam sem `allow_bypass` (padrão OFF): `--force`, `--full-auto`, `--dangerously-skip-permissions`
    e `--yolo` não sobem. Um terminal interativo com o dono presente passa `allow_bypass=True` se quiser o bypass.
    """
    r = cfg["runner"]
    full = run_prefix(run_id) + prompt
    if r.get("command"):
        argv = [part.replace("{prompt}", full) for part in shlex.split(r["command"])]
        return runner.strip_bypass(argv, allow_bypass=allow_bypass)
    name = _agent_name(cfg)
    if name is None:
        return None
    argv = runner.strip_bypass([p.replace("{prompt}", full) for p in runner.PRESETS[name]], allow_bypass=allow_bypass)
    if name == "claude":
        disallowed = runner.disallowed_tools(cfg, vault=vault)
        flags = _claude_flags(cfg) + (["--disallowedTools", *disallowed] if disallowed else [])
        argv[3:3] = flags                  # antes de --allowedTools (variádico): as opções não viram nome de ferramenta
        argv += runner.filtered_mcp_allow(cfg, include_tui=True, extra=extra_allow)
        argv += runner.vault_write_rules(vault)   # escreve em todo o vault (menos o ledger): artefato, lote, snapshot
    return argv


def resume_argv(cfg: dict, session_id: str, prompt: str, extra_allow: list[str] | None = None, run_id: str | None = None,
                *, vault=None) -> list[str] | None:
    """Retoma a MESMA sessão do agente (`claude -p --resume <id>`) com o prompt e o allowlist atualizado.
    Agente sem resume conhecido (outros presets, comando próprio) → None: a fila de reserva (ASK respondida) assume."""
    if not session_id or _agent_name(cfg) != "claude":
        return None
    argv = agent_argv(cfg, prompt, run_id, extra_allow, vault=vault)
    return None if argv is None else [*argv[:3], "--resume", session_id, *argv[3:]]


@dataclass
class RunInfo:
    """O que a TUI guarda de uma rodada: sessão (para retomar), resultado final e o que o agente não pôde fazer."""
    id: str = ""
    session_id: str = ""
    result: str = ""
    rc: int = 0
    denials: list[dict] = field(default_factory=list)      # [{tool_name, tool_input}]
    asks: list[str] = field(default_factory=list)          # ASK-#### abertos nesta rodada
    resumed_from: str = ""
    structured: bool = False


class StreamParser:
    """Lê as linhas do `claude -p --output-format stream-json`. Cada linha devolve o que vai ao log; sessão, resultado e
    negações de permissão ficam em `info`. Linha que não é JSON passa como texto (os outros agentes continuam valendo)."""

    def __init__(self, info: RunInfo):
        self.info = info

    def feed(self, raw: str) -> list[str]:
        line = raw.strip()
        if not line.startswith("{"):
            return [raw] if raw.strip() else []
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            return [raw]
        if not isinstance(ev, dict) or "type" not in ev:
            return [raw]
        self.info.structured = True
        if ev.get("session_id"):
            self.info.session_id = ev["session_id"]
        kind = ev.get("type")
        if kind == "assistant":
            out = []
            for blk in (ev.get("message") or {}).get("content") or []:
                if isinstance(blk, dict) and blk.get("type") == "text":
                    out += [ln for ln in blk.get("text", "").splitlines() if ln.strip()]
            return out
        if kind == "result":
            self.info.result = ev.get("result") or ""
            self.info.denials = [{"tool_name": d.get("tool_name", ""), "tool_input": d.get("tool_input", {})}
                                 for d in ev.get("permission_denials") or [] if isinstance(d, dict)]
            if ev.get("is_error"):
                return [f"erro do agente: {self.info.result or ev.get('subtype', '')}"]
        return []


async def run_agent(inst, argv: list[str], on_line: Callable[[str], None], info: RunInfo | None = None,
                    *, run=None) -> int:
    """Roda o agente e entrega a saída linha a linha. Devolve o código de saída; `info` (opcional) recebe a sessão, o resultado e
    as negações quando o agente fala stream-json."""
    timeout = inst.cfg["runner"]["timeout_min"] * 60
    info = info if info is not None else RunInfo()
    parser = StreamParser(info)
    spawn = run or asyncio.create_subprocess_exec
    try:
        proc = await spawn(
            *argv, cwd=str(inst.root), env=_agent_env(inst), stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, limit=16 * 1024 * 1024)
    except OSError as e:                     # agente desinstalado depois do which(): erro no log, TUI segue
        on_line(f"não consegui rodar {argv[0]}: {e}")
        return 127

    deadline = time.monotonic() + timeout

    async def pump() -> None:
        assert proc.stdout is not None
        async for raw in proc.stdout:
            for ln in parser.feed(raw.decode("utf-8", "replace").rstrip()):
                on_line(ln)

    try:
        await asyncio.wait_for(pump(), timeout=timeout)
        rem = max(1.0, deadline - time.monotonic())
        info.rc = await asyncio.wait_for(proc.wait(), timeout=rem)
    except asyncio.TimeoutError:
        on_line(f"tempo esgotado ({timeout // 60} min)")
        info.rc = 124
    finally:
        if proc.returncode is None:       # tempo esgotado, ou o dono saiu do TUI no meio: o agente não fica rodando sozinho
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await asyncio.shield(proc.wait())
    return info.rc


def record_run(inst, info: RunInfo, argv: list[str], prompt: str) -> None:
    """Uma linha por rodada em vault/logs/agent-runs.jsonl: id, argv SEM o prompt, sessão, código, negações e ASKs abertos.

    Exceção deliberada à regra "o TUI só escreve chamando ./brain": é um log de observabilidade da própria
    ponte (zona logs/, sem dado de entidade) — não há o que registrar pelo ledger."""
    try:
        from ..core import Brain
        info.asks = [q.id for q in Brain(inst).state.questions.values() if info.id and q.run == info.id]
    except Exception:  # noqa: BLE001 — registro de rodada nunca derruba o TUI
        pass
    # comando próprio ([runner].command) pode repartir o prompt em vários argv (shlex): além do argumento
    # inteiro, token longo do prompt também é redigido — num log, redigir a mais é seguro; a menos, não
    toks = {t for t in prompt.split() if len(t) > 4} if prompt else set()
    shown = ["<prompt>" if (prompt and prompt in a) or a in toks else a for a in argv]
    inst.logs.mkdir(parents=True, exist_ok=True)
    row = {"id": info.id, "ts": util.iso_now(), "argv": shown, "session_id": info.session_id, "rc": info.rc,
           "denials": info.denials, "asks": info.asks, "resumed_from": info.resumed_from or None}
    with open(inst.logs / "agent-runs.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
