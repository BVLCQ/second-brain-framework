"""Memória à prova de erro: detectar, instalar, subir, conferir, reparar.

As frases que a pessoa vê estão aqui. Nenhuma traz comando de terminal.
O painel pode ligar o reparo depois pelo campo `code` (causa estável).
"""
from __future__ import annotations

import json
from pathlib import Path

from . import util

STAGES = ("detect", "install", "start", "verify", "repair")

# Causas conhecidas. `stage` é a única etapa que o reparo refaz.
CAUSES: dict[str, dict[str, str]] = {
    "port_busy": {
        "stage": "start",
        "cause": "A porta 8888 já está ocupada por outro programa.",
        "action": "O reparo sobe a memória em outra porta.",
    },
    "runtime_stopped": {
        "stage": "start",
        "cause": "O programa dos contêineres está instalado, mas parado.",
        "action": "O reparo liga esse programa e tenta de novo.",
    },
    "disk_full": {
        "stage": "install",
        "cause": "Não há espaço em disco para a imagem da memória.",
        "action": "Libere espaço no disco e use Reparar para baixar de novo.",
    },
    "download_interrupted": {
        "stage": "install",
        "cause": "O download da imagem foi interrompido.",
        "action": "O reparo baixa a imagem de novo.",
    },
    "provider_key_rejected": {
        "stage": "verify",
        "cause": "A chave do provedor foi recusada.",
        "action": "Troque a chave na tela de Memória e use Reparar.",
    },
    "lmstudio_model_missing": {
        "stage": "install",
        "cause": "O LM Studio está sem o modelo de embeddings.",
        "action": "O reparo pede o modelo de novo e confere a busca.",
    },
    "verify_miss": {
        "stage": "verify",
        "cause": "A memória subiu, mas não encontrou o documento de teste.",
        "action": "O reparo repete só a conferência.",
    },
    "verify_failed": {
        "stage": "verify",
        "cause": "A conferência da memória não terminou.",
        "action": "O reparo repete só a conferência.",
    },
}

PROBE_DOC = "brain-probe-memoria"
PROBE_TEXT = "documento de prova da padaria: o pao quente saiu do forno"
READY = "memória pronta: guardou e encontrou o documento de teste"
STATE_NAME = "memory-heal.json"


def failure_lines() -> list[str]:
    """Frases de falha, uma por causa. O teste estático olha só isto."""
    return [text(code) for code in CAUSES]


def text(code: str) -> str:
    item = CAUSES.get(code) or CAUSES["verify_failed"]
    return f"{item['cause']} {item['action']}"


def classify(raw: str) -> str | None:
    """Reconhece uma falha conhecida no texto de um erro. None se não casa."""
    t = (raw or "").lower()
    if not t:
        return None
    if ("8888" in t or "porta" in t) and any(w in t for w in (
            "address already in use", "ocupad", "eaddrinuse", "bind", "in use")):
        return "port_busy"
    if any(w in t for w in ("no space", "sem espaço", "sem espaco", "enospc", "disk quota", "disco cheio")):
        return "disk_full"
    if any(w in t for w in ("unexpected eof", "connection reset", "interromp", "interrupted", "transfer closed")):
        return "download_interrupted"
    if any(w in t for w in ("401", "403", "invalid api", "incorrect api", "chave recus", "authentication")):
        return "provider_key_rejected"
    if any(w in t for w in ("modelo de embeddings", "model not found", "bge-m3", "sem o modelo")):
        return "lmstudio_model_missing"
    if any(w in t for w in (
            "cannot connect", "daemon", "parado", "not running", "is not running", "connection refused")):
        return "runtime_stopped"
    return None


def _state_path(inst) -> Path:
    return inst.logs / STATE_NAME


def load_state(inst) -> dict | None:
    path = _state_path(inst)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("code") else None


def save_state(inst, *, code: str, stage: str | None = None, detail: str = "") -> dict:
    item = CAUSES.get(code) or CAUSES["verify_failed"]
    payload = {
        "code": code if code in CAUSES else "verify_failed",
        "stage": stage or item["stage"],
        "cause": item["cause"],
        "action": item["action"],
        "detail": (detail or "")[:300],
    }
    inst.logs.mkdir(parents=True, exist_ok=True)
    _state_path(inst).write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")
    return payload


def clear_state(inst) -> None:
    try:
        _state_path(inst).unlink(missing_ok=True)
    except OSError:
        pass


def _hit(res, doc_id: str, needle: str) -> bool:
    if not isinstance(res, dict):
        return False
    results = res.get("results")
    if not isinstance(results, list):
        return False
    needle_l = needle.lower()
    for row in results:
        if not isinstance(row, dict):
            continue
        blob = " ".join(str(row.get(k) or "") for k in ("text", "content", "document_id", "id"))
        if doc_id in blob or needle_l in blob.lower():
            return True
    return False


def verify_roundtrip(brain, *, hs=None, mode: str | None = None) -> dict:
    """Guarda um documento de teste, busca e apaga. No modo full, inclui a saúde do LLM.

    Devolve ``{ok, code, message, stage}``. Não marca a memória como pronta: quem chama é que diz.
    """
    from . import memory
    mem = brain.inst.cfg["memory"]
    bank = mem.get("bank") or "brain"
    chosen = mode or memory.mode(mem)
    client = hs if hs is not None else memory.client(brain)
    try:
        if chosen == "full":
            client.health_llm(bank)
        client.retain(bank, [{
            "content": PROBE_TEXT,
            "document_id": PROBE_DOC,
            "metadata": {"vault_path": PROBE_DOC},
        }], async_=False)
        found = client.recall(bank, "pao quente")
        # só conta o documento de prova (id ou a frase exata): um cofre com outra padaria não passa
        if not _hit(found, PROBE_DOC, PROBE_TEXT):
            return _result(False, "verify_miss")
        return {"ok": True, "code": "", "message": READY, "stage": "verify"}
    except util.BrainError as e:
        code = classify(str(e)) or "verify_failed"
        return _result(False, code, str(e))
    finally:
        try:
            client.delete_document(bank, PROBE_DOC)
        except Exception:  # noqa: BLE001 — apagar o teste não pode esconder a causa
            pass


def _result(ok: bool, code: str, detail: str = "") -> dict:
    return {
        "ok": ok,
        "code": code,
        "message": text(code),
        "stage": (CAUSES.get(code) or CAUSES["verify_failed"])["stage"],
        "detail": (detail or "")[:300],
    }



def _free_port() -> int | None:
    import socket
    for port in range(8889, 8900):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    return None


def _start_on_free_port(brain, ui) -> dict:
    """8888 ocupada: sobe o mesmo servidor numa porta livre. A porta vai para config/hindsight.env (o arquivo
    que todo `compose up`, inclusive o do watchdog, lê) e [memory].url aponta para ela."""
    from . import config, providers, setup
    port = _free_port()
    if port is None:
        return {"ok": False, "code": "port_busy"}
    mem = brain.inst.cfg["memory"]
    mode = "full" if mem.get("extract") else "embed"
    url = f"http://127.0.0.1:{port}"
    providers.write_memory_env(brain.inst, {"HINDSIGHT_API_PORT": str(port)})
    if not setup.compose_up(mode, ui, env_file=providers.compose_env_file(brain.inst)):
        # não subiu: a porta gravada não pode ficar apontando para um servidor que não existe
        providers.write_memory_env(brain.inst, {}, unset=["HINDSIGHT_API_PORT"])
        return {"ok": False, "code": "port_busy"}
    config.set_keys(brain.inst, "memory", {"url": url})
    brain.inst.cfg.setdefault("memory", {})["url"] = url
    if not setup.wait_hindsight(url, 120):
        # o contêiner já está na porta nova e a config a conhece: o reparo refaz só a partida
        return {"ok": False, "code": "runtime_stopped"}
    return {"ok": True}


def _default_stages() -> dict:
    """Etapas reais. Os testes passam as suas no lugar."""
    from . import setup

    def _install(brain, code: str) -> dict:
        from . import providers
        ui = setup._SayOnly()
        if code == "lmstudio_model_missing":
            ok = setup.lmstudio_ensure(ui, cfg=brain.inst.cfg)
        else:
            ok = setup.docker_ensure(ui)
            if ok:
                # runtime no ar: sobe o servidor (refazendo a imagem se o download falhou) e só então dá a
                # etapa por boa. A conferência depois roda com o servidor de pé, não contra um contêiner morto.
                mem = brain.inst.cfg["memory"]
                mode = "full" if mem.get("extract") else "embed"
                pull = code in ("disk_full", "download_interrupted")
                up = setup.compose_up(mode, ui, env_file=providers.compose_env_file(brain.inst), pull=pull)
                ok = up and setup.wait_hindsight(mem.get("url") or "http://localhost:8888", 120)
        return {"ok": bool(ok)}

    def _start(brain, code: str) -> dict:
        from . import providers
        ui = setup._SayOnly()
        if code == "port_busy":
            return _start_on_free_port(brain, ui)
        if not setup.docker_available():
            if not setup.docker_ensure(ui):
                return {"ok": False, "code": "runtime_stopped"}
        mem = brain.inst.cfg["memory"]
        mode = "full" if mem.get("extract") else "embed"
        up = setup.compose_up(mode, ui, env_file=providers.compose_env_file(brain.inst))
        if not up or not setup.wait_hindsight(mem.get("url") or "http://localhost:8888", 120):
            return {"ok": False, "code": code or "runtime_stopped"}
        return {"ok": True}

    def _detect(brain, code: str) -> dict:
        return {"ok": True}

    return {"detect": _detect, "install": _install, "start": _start, "verify": lambda b, c: {"ok": True},
            "repair": lambda b, c: {"ok": True}}


def repair(brain, *, stages: dict | None = None, verify=None) -> dict:
    """Refaz só a etapa gravada e, se ela passar, a conferência. Sem pendência, não mexe em nada."""
    pending = load_state(brain.inst)
    if not pending:
        return {"ok": True, "code": "", "message": "não havia etapa pendente", "stage": "", "attempted": False}
    stage = pending.get("stage") or "verify"
    if stage not in STAGES:
        stage = "verify"
    code = pending.get("code") or "verify_failed"
    table = _default_stages()
    if stages:
        table.update(stages)
    step = table.get(stage)
    outcome = step(brain, code) if step else {"ok": False}
    if not outcome.get("ok"):
        failed = outcome.get("code") or code
        save_state(brain.inst, code=failed, stage=stage, detail=outcome.get("detail") or "")
        out = _result(False, failed, outcome.get("detail") or "")
        out["attempted"] = True
        return out
    probe = (verify or verify_roundtrip)(brain)
    probe = dict(probe)
    probe["attempted"] = True
    if probe.get("ok"):
        clear_state(brain.inst)
    else:
        save_state(brain.inst, code=probe.get("code") or "verify_failed",
                   stage=probe.get("stage") or "verify", detail=probe.get("detail") or "")
    return probe
