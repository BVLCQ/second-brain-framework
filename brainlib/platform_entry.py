"""Guarda do Windows nativo, antes de qualquer import que use fcntl.

Este módulo importa só a biblioteca padrão. O script `brain` chama
`refuse_native_windows` antes de `brainlib.cli`, para o Windows nativo
sair com uma frase em português em vez de um traceback.
"""
from __future__ import annotations

import sys

EXIT_CODE = 2

MESSAGE = (
    "Windows nativo não é suportado. Use o WSL2.\n"
    "O passo a passo está em guides/wsl2.md.\n"
)


def refuse_native_windows(platform: str | None = None, err=None) -> int | None:
    """Se `platform` for win32, escreve a mensagem e devolve o código de saída fixo.

    Nos outros sistemas devolve None e não escreve nada.
    """
    plat = sys.platform if platform is None else platform
    if plat != "win32":
        return None
    (err if err is not None else sys.stderr).write(MESSAGE)
    return EXIT_CODE
