"""Regressões dos achados do Bugbot na PR de plataforma (reparo da memória e sondas).

- embed também lê a porta em config/hindsight.env (senão o watchdog recria na 8888);
- a conferência não aceita qualquer recall com a palavra-chave, só o documento de prova;
- o watchdog sonda o endereço configurado, não 8888 fixo.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainlib import memory_heal, services  # noqa: E402


class EmbedLeEnvDaPortaTest(unittest.TestCase):
    def test_embed_passa_hindsight_env_quando_existe(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "config").mkdir()
            services_dir = root / "services"
            services_dir.mkdir()
            (root / "config" / "hindsight.env").write_text("HINDSIGHT_API_PORT=8890\n", encoding="utf-8")
            embed = services.compose_argv(root, "embed", services_dir=services_dir)
            self.assertIn("--env-file", embed)
            self.assertIn(str(root / "config" / "hindsight.env"), embed)

    def test_embed_sem_hindsight_env_segue_sem_env_file(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "config").mkdir()
            (root / "config" / ".env").write_text("X=1\n", encoding="utf-8")
            services_dir = root / "services"
            services_dir.mkdir()
            self.assertNotIn("--env-file", services.compose_argv(root, "embed", services_dir=services_dir))


class ConferenciaSoAceitaOProvaTest(unittest.TestCase):
    def test_recall_de_outra_padaria_nao_conta(self):
        found = {"results": [{"text": "Padaria Pão Quente: o pao quente sai às 6h", "document_id": "outro"}]}
        self.assertFalse(memory_heal._hit(found, memory_heal.PROBE_DOC, memory_heal.PROBE_TEXT))

    def test_recall_do_documento_de_prova_conta(self):
        found = {"results": [{"text": memory_heal.PROBE_TEXT, "document_id": memory_heal.PROBE_DOC}]}
        self.assertTrue(memory_heal._hit(found, memory_heal.PROBE_DOC, memory_heal.PROBE_TEXT))


class WatchdogUsaEnderecoConfiguradoTest(unittest.TestCase):
    def test_hindsight_sonda_a_url_da_instancia(self):
        inst = SimpleNamespace(cfg={"memory": {"url": "http://127.0.0.1:8890"}})
        with mock.patch.object(services, "_get", return_value=True) as get:
            probes = services._default_probes(inst)
            probes["hindsight"]()
        get.assert_called_once_with("http://127.0.0.1:8890/health")


if __name__ == "__main__":
    unittest.main()
