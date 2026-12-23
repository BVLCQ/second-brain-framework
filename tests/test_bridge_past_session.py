"""Ponte que sobrou de uma sessão anterior do Mac: abrir o painel troca por uma nova, mesmo na mesma versão."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainlib import __version__, serve  # noqa: E402

LOGIN = "/System/Library/CoreServices/loginwindow.app/Contents/MacOS/loginwindow"
UID, PID = 501, 4242


def _ps(bridge: str, session: str, uid: int = UID) -> str:
    return f"    0     1 20-00:00:00 /sbin/launchd\n{uid:5d}    77 {session} {LOGIN}\n  501  {PID} {bridge} /usr/bin/python3\n"


class PastSessionTests(unittest.TestCase):
    def _check(self, out: str = "", platform: str = "darwin", **run) -> bool:
        done = subprocess.CompletedProcess(["ps"], 0, out, "")
        with mock.patch.object(serve.sys, "platform", platform), \
                mock.patch.object(serve.os, "getuid", return_value=UID, create=True), \
                mock.patch.object(serve.subprocess, "run", **(run or {"return_value": done})):
            return serve._from_past_session(PID)

    def test_duracao_do_ps(self):
        for text, want in (("00:07", 7), ("03:05", 185), ("01:00:00", 3600), ("14-00:52:42", 1212762)):
            self.assertEqual(serve._etime_s(text), want, text)

    def test_ponte_mais_velha_que_o_login_e_de_sessao_anterior(self):
        self.assertTrue(self._check(_ps("14-00:52:42", "02-11:20:46")))

    def test_ponte_da_sessao_atual_fica(self):
        self.assertFalse(self._check(_ps("01-03:00:00", "02-11:20:46")))

    def test_na_duvida_nao_troca(self):
        self.assertFalse(self._check(_ps("14-00:52:42", "02-11:20:46", uid=502)))      # sessão de outro usuário
        self.assertFalse(self._check(""))
        self.assertFalse(self._check(_ps("estranho", "02-11:20:46")))
        self.assertFalse(self._check(side_effect=OSError("sem ps")))
        self.assertFalse(self._check(_ps("14-00:52:42", "02-11:20:46"), platform="linux"))


class StopStaleTests(unittest.TestCase):
    def _stop(self, past: bool, cmd: str = "python3 /opt/brain/brain serve --port 8787") -> tuple[bool, list]:
        killed = []
        with tempfile.TemporaryDirectory() as td:
            inst = types.SimpleNamespace(logs=Path(td))
            serve.live_url_file(inst).write_text(json.dumps(
                {"url": "http://127.0.0.1:1/#t=x", "port": 1, "pid": PID, "version": __version__}), encoding="utf-8")
            with mock.patch.object(serve, "_from_past_session", return_value=past), \
                    mock.patch.object(serve, "live_panel_url", side_effect=lambda _i: None if killed else "url"), \
                    mock.patch.object(serve.subprocess, "run",
                                      return_value=subprocess.CompletedProcess(["ps"], 0, cmd, "")), \
                    mock.patch.object(serve.os, "kill", side_effect=lambda pid, _sig: killed.append(pid)):
                return serve.stop_stale(inst), killed

    def test_mesma_versao_de_sessao_anterior_e_encerrada(self):
        self.assertEqual(self._stop(past=True), (True, [PID]))

    def test_mesma_versao_da_sessao_atual_fica(self):
        self.assertEqual(self._stop(past=False), (False, []))

    def test_pid_reaproveitado_por_outro_processo_nao_e_encerrado(self):
        self.assertEqual(self._stop(past=True, cmd="/usr/bin/vim notas.md"), (False, []))


if __name__ == "__main__":
    unittest.main()
