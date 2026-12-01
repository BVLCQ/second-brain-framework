#!/usr/bin/env python3
"""Sobe o decisor local. A chave é lida do arquivo 0600 e não entra no argv do processo.

No vLLM a chave vai na variável VLLM_API_KEY (o servidor lê a variável; o processo não a repete
na linha de comando). No MLX a chamada é no mesmo processo: a chave fica na memória.
"""
import os
import sys
from pathlib import Path


def launch(root: Path) -> tuple[list[str], dict[str, str], str]:
    """Devolve (argv, env extra, kind). No vLLM a chave está só no env."""
    key = (root / ".decider" / "key").read_text(encoding="utf-8").strip()
    kind = (root / ".decider" / "kind").read_text(encoding="utf-8").strip()
    model = str(root / ".decider" / "model")
    if not key:
        raise SystemExit("decider: sem chave")
    base = [model, "--host", "127.0.0.1", "--port", "8000"]
    if kind == "vllm":
        bin_ = str(root / ".decider" / "venv" / "bin" / "hindsight-decision-serve")
        return [bin_, *base], {"VLLM_API_KEY": key}, kind
    return [*base, "--api-key", key], {}, kind


def main() -> None:
    root = Path(os.environ["BRAIN_DIR"])
    argv, extra, kind = launch(root)
    os.environ.update(extra)
    if kind == "vllm":
        os.execve(argv[0], argv, os.environ.copy())
    from hindsight_decision.mlx_server import main as mlx_main
    mlx_main(argv)


if __name__ == "__main__":
    main()
