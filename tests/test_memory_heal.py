"""Memória à prova de erro: causas em português, conferência e reparo da etapa.

Sem Docker e sem rede. O cliente de memória é um dublê.
"""
from __future__ import annotations

import inspect
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainlib import doctor, memory_heal, setup, util  # noqa: E402
from brainlib.core import Brain  # noqa: E402
from brainlib import config  # noqa: E402


def _brain(tmp: Path) -> Brain:
    (tmp / "config").mkdir(parents=True)
    for zone in ("PLANNING", "PROFILE", "PROCESSED", "FRESH", "RAW/inbox", "reports"):
        (tmp / "vault" / zone).mkdir(parents=True, exist_ok=True)
    (tmp / "config" / "brain.toml").write_text(
        '[owner]\nid = "marina-demo"\nname = "Marina Demo"\n\n'
        '[work]\ndays = [1, 2, 3, 4, 5]\nstart = "09:00"\nend = "18:00"\nlunch = "12:00-13:00"\n',
        encoding="utf-8")
    (tmp / "vault" / "PLANNING" / "goals.md").write_text(
        "# PLANNING\n\n## GOAL-1 — Meta\n- status: ativo\n- horizonte: 2026-12-31\n- por quê: t\n",
        encoding="utf-8")
    b = Brain(config.load(tmp))
    b.record_one({"type": "person.added", "id": "marina-demo", "by": "owner",
                  "data": {"name": "Marina Demo", "aliases": ["Marina"], "relation": "dono"}})
    return b


class StubMemory:
    def __init__(self, *, fail_llm: str = ""):
        self.docs: dict[str, str] = {}
        self.fail_llm = fail_llm
        self.deleted: list[str] = []

    def health_llm(self, bank: str) -> dict:
        if self.fail_llm:
            raise util.BrainError(self.fail_llm, code=2)
        return {"ok": True}

    def retain(self, bank: str, items: list[dict], async_: bool = True) -> dict:
        for item in items:
            self.docs[item["document_id"]] = item["content"]
        return {"ok": True}

    def recall(self, bank: str, query: str) -> dict:
        return {"results": [{"document_id": i, "text": t} for i, t in self.docs.items() if query.split()[0] in t]}

    def delete_document(self, bank: str, doc_id: str) -> dict:
        self.deleted.append(doc_id)
        self.docs.pop(doc_id, None)
        return {}


class FailureCopyTest(unittest.TestCase):
    def test_known_causes_do_not_show_a_shell_command(self):
        for code in ("port_busy", "runtime_stopped", "disk_full", "download_interrupted",
                     "provider_key_rejected", "lmstudio_model_missing"):
            self.assertIn(code, memory_heal.classify({
                "port_busy": "bind: address already in use :8888",
                "runtime_stopped": "Cannot connect to the Docker daemon",
                "disk_full": "no space left on device",
                "download_interrupted": "unexpected EOF",
                "provider_key_rejected": "401 invalid api key",
                "lmstudio_model_missing": "model not found bge-m3",
            }[code]))
        for line in memory_heal.failure_lines():
            self.assertNotIn("docker ", line)
            for row in line.splitlines():
                self.assertFalse(row.startswith("brain "), row)
        for name in ("docker_ensure", "lmstudio_ensure", "compose_up", "_run_memoria", "_announce_memory_ready"):
            src = inspect.getsource(getattr(setup, name))
            for row in src.splitlines():
                stripped = row.strip()
                self.assertFalse(stripped.startswith("brain "), row)
                if stripped.startswith("ui.say") or "ui.say(" in stripped:
                    self.assertNotIn("docker ", row)


class RoundtripTest(unittest.TestCase):
    def test_embed_stores_finds_and_deletes_the_probe(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            stub = StubMemory()
            res = memory_heal.verify_roundtrip(b, hs=stub, mode="embed")
            self.assertTrue(res["ok"])
            self.assertIn("documento de teste", res["message"])
            self.assertEqual(stub.docs, {})
            self.assertEqual(stub.deleted, [memory_heal.PROBE_DOC])

    def test_full_mode_includes_the_llm_and_a_rejected_key_is_named(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            ok = memory_heal.verify_roundtrip(b, hs=StubMemory(), mode="full")
            self.assertTrue(ok["ok"])
            bad = memory_heal.verify_roundtrip(b, hs=StubMemory(fail_llm="401 invalid api key"), mode="full")
            self.assertFalse(bad["ok"])
            self.assertEqual(bad["code"], "provider_key_rejected")
            self.assertNotIn("docker ", bad["message"])


class RepairTest(unittest.TestCase):
    def test_repair_retries_only_the_failed_stage_then_verifies(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            memory_heal.save_state(b.inst, code="runtime_stopped", stage="start")
            calls: list[str] = []

            def start(brain, code):
                calls.append("start:" + code)
                return {"ok": True}

            def install(brain, code):
                calls.append("install")
                return {"ok": True}

            res = memory_heal.repair(
                b,
                stages={"start": start, "install": install},
                verify=lambda brain: {"ok": True, "code": "", "message": memory_heal.READY, "stage": "verify"},
            )
            self.assertEqual(calls, ["start:runtime_stopped"])
            self.assertTrue(res["ok"])
            self.assertTrue(res["attempted"])
            self.assertIsNone(memory_heal.load_state(b.inst))

    def test_doctor_fix_exposes_the_cause_code(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            memory_heal.save_state(b.inst, code="port_busy", stage="start")
            args = mock.Mock(fix=True, apply=False, dry_run=False, json=True, online=False)
            buf = __import__("io").StringIO()
            with mock.patch("sys.stdout", buf):
                doctor.cli(args, b)
            import json
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["memory_repair"]["code"], "port_busy")
            self.assertEqual(payload["memory_repair"]["stage"], "start")


class WslDoctorTest(unittest.TestCase):
    def test_wsl_lines_are_never_a_hard_error(self):
        class Inst:
            root = "/mnt/c/Users/heitor-demo/Apps/brain"
            vault = "/mnt/c/Users/heitor-demo/Apps/brain/vault"

        lines = doctor.wsl_lines(Inst(), {"memory": {"embeddings_base_url": "http://10.0.0.8:1234/v1"}},
                                 which=lambda name: None, systemd=False, lm_up=False)
        titles = {c["title"] for c in lines}
        self.assertEqual(titles, {"agendador", "wslview", "vault", "LM Studio"})
        self.assertTrue(all(c["level"] in ("ok", "warn") for c in lines))
        self.assertTrue(any("/mnt/" in c["detail"] for c in lines))
        self.assertTrue(any("wslu" in c["detail"] for c in lines))
        self.assertTrue(any("10.0.0.8:1234" in c["detail"] for c in lines))
        self.assertTrue(any("systemd" in c["detail"] for c in lines))

        class Home:
            root = "/home/heitor-demo/Apps/second-brain-framework"
            vault = "/home/heitor-demo/Apps/second-brain-framework/vault"

        fine = doctor.wsl_lines(Home(), {}, which=lambda name: "/usr/bin/wslview" if name == "wslview" else None,
                                systemd=True, lm_up=True)
        self.assertTrue(all(c["level"] == "ok" for c in fine))


if __name__ == "__main__":
    unittest.main()
