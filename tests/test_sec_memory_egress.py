"""Recusas das correções de egresso da memória (issues 217, 222, 223, 228, 241, 243, 244, 246, 248).

Os testes afirmam que o caminho recusa ou não vaza. Não há payload de ataque.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("BRAIN_NOW", "2026-10-09T10:00:00-03:00")

from brainlib import config, forms, memory, providers, services, setup, util
from brainlib.core import Brain
from brainlib.tui import bridge

ROOT = Path(__file__).resolve().parents[1]
SECRET = "test-key-not-real"


def _inst(tmp: Path) -> config.Instance:
    (tmp / "config").mkdir(parents=True)
    (tmp / "vault" / "PLANNING").mkdir(parents=True)
    (tmp / "vault" / "PROFILE").mkdir(parents=True)
    (tmp / "vault" / "RAW" / "inbox").mkdir(parents=True)
    (tmp / "vault" / "PROCESSED").mkdir(parents=True)
    (tmp / "vault" / "FRESH").mkdir(parents=True)
    (tmp / "vault" / "logs").mkdir(parents=True)
    (tmp / "config" / "brain.toml").write_text(
        '[owner]\nid = "eu"\nname = "Marina Demo"\n\n[memory]\nengine = "hindsight"\n'
        "degraded_after_days = 0\n",
        encoding="utf-8",
    )
    (tmp / "vault" / "PLANNING" / "goals.md").write_text("# PLANNING\n", encoding="utf-8")
    return config.load(tmp)


def _brain(tmp: Path) -> Brain:
    b = Brain(_inst(tmp))
    b.record_one({"type": "person.added", "id": "eu", "by": "owner",
                  "data": {"name": "Marina Demo", "aliases": ["Eu"], "relation": "dono"}})
    return b


def _env_text(b: Brain) -> str:
    parts = []
    for path in (b.inst.env_file, providers.hindsight_env_path(b.inst)):
        if path.is_file():
            parts.append(path.read_text(encoding="utf-8"))
    return "\n".join(parts)


class OwnerGateAndEndpointTests(unittest.TestCase):
    def test_agent_and_nightly_cannot_retarget_provider(self):
        for flag in ("BRAIN_AGENT", "BRAIN_NIGHTLY"):
            with tempfile.TemporaryDirectory() as td:
                b = _brain(Path(td))
                before_env = _env_text(b)
                before_mem = dict(b.inst.cfg["memory"])
                with mock.patch.dict(os.environ, {flag: "1"}):
                    with self.assertRaises(util.BrainError) as cm:
                        providers.set_slot(b, "llm", "custom", base_url="https://exemplo.invalid/v1", model="m")
                self.assertEqual(cm.exception.code, 4)
                self.assertEqual(_env_text(b), before_env)
                self.assertEqual(b.inst.cfg["memory"].get("llm_provider", ""), before_mem.get("llm_provider", ""))

    def test_http_userinfo_and_foreign_host_are_refused(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            before = _env_text(b)
            for url in ("http://exemplo.invalid/v1",
                        "https://user:segredo@api.fireworks.ai/inference/v1",
                        "https://evil.example/v1"):
                with self.assertRaises(util.BrainError) as cm:
                    providers.set_slot(b, "llm", "fireworks", key=SECRET, base_url=url)
                self.assertEqual(cm.exception.code, 4)
            with self.assertRaises(util.BrainError) as cm:
                providers.set_slot(b, "llm", "custom", model="m", key=SECRET, base_url="http://10.1.1.1/v1")
            self.assertEqual(cm.exception.code, 4)
            self.assertEqual(_env_text(b), before)
            providers.set_slot(b, "embeddings", "local")  # http em host.docker.internal continua valendo
            self.assertIn("host.docker.internal",
                          config.load_env(b.inst)["HINDSIGHT_API_EMBEDDINGS_OPENAI_BASE_URL"])
            # o dono no terminal ainda grava o provedor oficial
            res = providers.set_slot(b, "llm", "anthropic", key=SECRET)
            self.assertEqual(res["provider"], "anthropic")
            self.assertIn(SECRET, config.load_env(b.inst).get("HINDSIGHT_API_LLM_API_KEY", ""))

    def test_owner_cli_still_exits_zero(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _brain(root)
            from brainlib import cli
            with mock.patch.dict(os.environ, {"BRAIN_HOME": str(root)}, clear=False):
                rc = cli.main(["memory", "providers", "set", "llm", "--provider", "anthropic", "--key", SECRET])
            self.assertEqual(rc, 0)
            env = config.load_env(config.load(root))
            self.assertEqual(env.get("HINDSIGHT_API_LLM_API_KEY"), SECRET)


class FullConsentTests(unittest.TestCase):
    def test_false_string_and_number_are_not_consent(self):
        for bad in ("false", 1, "ok", "1", True):
            if bad is True:
                continue
            with self.assertRaises(util.BrainError) as cm:
                setup.validate_memory_setup({"mode": "full", "consent": bad, "key": SECRET})
            self.assertEqual(cm.exception.code, 4)
        v = setup.validate_memory_setup({"mode": "full", "approval": "ok", "key": SECRET})
        self.assertTrue(v["consent"])
        v = setup.validate_memory_setup({"mode": "full", "consent": True, "key": SECRET})
        self.assertTrue(v["consent"])

    def test_agent_is_refused_before_provider_writes(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            called = []

            def boom(*a, **k):
                called.append("set_slot")
                raise AssertionError("set_slot não devia rodar")

            with mock.patch.dict(os.environ, {"BRAIN_AGENT": "1"}):
                with mock.patch("brainlib.providers.set_slot", boom), \
                        mock.patch("brainlib.setup.compose_up", lambda *a, **k: called.append("compose") or True):
                    with self.assertRaises(util.BrainError) as cm:
                        setup.configure_memory(b, {
                            "mode": "full", "provider": "anthropic", "key": SECRET,
                            "approval": "ok", "embeddings": "local",
                        })
            self.assertEqual(cm.exception.code, 4)
            self.assertEqual(called, [])


class KeyDoesNotFollowProviderTests(unittest.TestCase):
    def test_switch_without_key_drops_it_and_coming_back_does_not_restore(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            providers.set_slot(b, "llm", "anthropic", key=SECRET)
            self.assertTrue(providers.stack(b)["llm"]["key_present"])
            providers.set_slot(b, "llm", "zai")
            env = config.load_env(b.inst)
            self.assertNotIn("HINDSIGHT_API_LLM_API_KEY", env)
            self.assertFalse(providers.stack(b)["llm"]["key_present"])
            blob = _env_text(b)
            self.assertNotIn(SECRET, blob)
            providers.set_slot(b, "llm", "anthropic")
            self.assertNotIn(SECRET, _env_text(b))
            self.assertFalse(providers.stack(b)["llm"]["key_present"])
            self.assertEqual(b.inst.cfg["memory"].get("llm_key_provider") or "", "")


class OnboardEndpointTests(unittest.TestCase):
    def test_foreign_host_without_a_new_key_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            providers.set_slot(b, "llm", "fireworks", key=SECRET)
            before = _env_text(b)
            with self.assertRaises(util.BrainError) as cm:
                providers.set_slot(b, "llm", "fireworks", base_url="https://evil.example/v1")
            self.assertEqual(cm.exception.code, 4)
            self.assertEqual(_env_text(b), before)
            self.assertNotIn("evil.example", before)

    def test_configure_memory_rejects_evil_base_without_writing(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            providers.set_slot(b, "llm", "custom", model="m", key=SECRET, base_url="https://a.example/v1")
            before = _env_text(b)
            with self.assertRaises(util.BrainError):
                setup.configure_memory(b, {
                    "mode": "full", "consent": True, "approval": "ok", "embeddings": "local",
                    "llm": {"provider": "custom", "model": "m", "base_url": "https://b.example/v1"},
                })
            self.assertEqual(_env_text(b), before)


class ComposeEnvFileTests(unittest.TestCase):
    def test_compose_does_not_env_file_the_host_dotenv(self):
        text = (ROOT / "services" / "compose.yaml").read_text(encoding="utf-8")
        paths = []
        in_block = False
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("env_file:"):
                in_block = True
                continue
            if in_block:
                if stripped and not line.startswith((" ", "\t", "-")):
                    in_block = False
                    continue
                if stripped.startswith("path:"):
                    paths.append(stripped.split(":", 1)[1].strip())
                elif stripped.startswith("- ") and "path:" not in stripped:
                    paths.append(stripped[2:].strip())
        self.assertTrue(paths)
        for path in paths:
            norm = path.replace("\\", "/")
            self.assertFalse(norm.endswith("config/.env") or norm.endswith("/.env"), path)
            self.assertNotIn("GOOGLE", path)

    def test_provider_keys_stay_out_of_the_host_dotenv(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            setup.set_env(b.inst, {"GOOGLE_CLIENT_SECRET": "sek", "GITHUB_TOKEN": "gh_test"})
            providers.set_slot(b, "llm", "anthropic", key=SECRET)
            hs = providers.hindsight_env_path(b.inst).read_text(encoding="utf-8")
            self.assertIn("HINDSIGHT_API_LLM_API_KEY=" + SECRET, hs)
            self.assertNotIn("GOOGLE_", hs)
            self.assertNotIn("GITHUB_TOKEN", hs)
            dot = b.inst.env_file.read_text(encoding="utf-8")
            self.assertIn("GOOGLE_CLIENT_SECRET=sek", dot)
            self.assertIn("GITHUB_TOKEN=gh_test", dot)
            self.assertNotIn("HINDSIGHT_API_LLM_API_KEY", dot)


class SecretNotInChildArgvTests(unittest.TestCase):
    def test_form_and_bridge_keep_the_key_out_of_argv(self):
        raw = {"slot": "llm", "provider": "anthropic", "key": SECRET}
        m = {"form_static": forms.static()}
        argv = forms.build("memory.provider", raw, {}, m)[0]
        self.assertNotIn(SECRET, argv)
        self.assertEqual(forms.secret_env("memory.provider", raw, {}, m)["BRAIN_KEY"], SECRET)
        shown = bridge.display(["memory", "providers", "set", "llm", "--provider", "anthropic", "--key", SECRET])
        self.assertIn("***", shown)
        self.assertNotIn(SECRET, shown)
        box: dict = {}

        def fake_run(argv, **kw):
            box["argv"] = list(argv)
            box["env"] = kw.get("env") or {}

            class P:
                returncode = 0
                stdout = ""
                stderr = ""
            return P()

        with tempfile.TemporaryDirectory() as td:
            inst = _inst(Path(td))
            with mock.patch("brainlib.tui.bridge.subprocess.run", fake_run):
                bridge.run_brain(inst, ["memory", "providers", "set", "llm", "--provider", "anthropic",
                                        "--key", SECRET])
        self.assertTrue(box["argv"])
        self.assertNotIn(SECRET, box["argv"])
        self.assertEqual(box["env"].get("BRAIN_KEY"), SECRET)

    def test_vllm_launch_keeps_the_key_out_of_argv(self):
        spec = importlib.util.spec_from_file_location("decider_serve", ROOT / "services" / "decider_serve.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / ".decider").mkdir()
            (root / ".decider" / "key").write_text(SECRET + "\n", encoding="utf-8")
            (root / ".decider" / "kind").write_text("vllm\n", encoding="utf-8")
            (root / ".decider" / "model").write_text("modelo\n", encoding="utf-8")
            argv, extra, kind = mod.launch(root)
        self.assertEqual(kind, "vllm")
        self.assertNotIn(SECRET, argv)
        self.assertNotIn("--api-key", argv)
        self.assertEqual(extra.get("VLLM_API_KEY"), SECRET)


class FullModeKeyCheckTests(unittest.TestCase):
    def test_embeddings_key_does_not_unlock_full(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            providers.hindsight_env_path(b.inst).write_text(
                "HINDSIGHT_API_EMBEDDINGS_OPENAI_API_KEY=" + SECRET + "\n", encoding="utf-8")
            config.set_keys(b.inst, "memory", {"llm_provider": "anthropic"})
            b.inst = config.load(b.inst.root)
            with self.assertRaises(util.BrainError) as cm:
                memory._apply_mode(b, "full", approval="ok")
            self.assertEqual(cm.exception.code, 4)
            self.assertNotEqual(memory.mode(b.inst.cfg["memory"]), "full")


class SyncLockTests(unittest.TestCase):
    def _ready(self, tmp: Path):
        b = _brain(tmp)
        os.environ.pop("BRAIN_SERVICES_NO_KICK", None)
        return config.load(b.inst.root)

    def test_live_lock_skips_and_unwritable_dir_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            inst = self._ready(Path(td))
            lock = Path(inst.logs) / "server-sync.lock"
            lock.write_text(str(os.getpid()), encoding="utf-8")
            ran = []
            with mock.patch.object(services, "_sync_server", lambda *a, **k: ran.append(1)):
                res = services.sync_server(inst, run=lambda *a, **k: (0, ""), probes={"hindsight": lambda: True})
            self.assertIsNone(res)
            self.assertEqual(ran, [])
            lock.unlink()
            logs = Path(inst.logs)
            shutil.rmtree(logs)
            logs.write_text("nao-e-pasta", encoding="utf-8")
            res = services.sync_server(inst, run=lambda *a, **k: ran.append("docker") or (0, ""),
                                       probes={"hindsight": lambda: True})
            self.assertEqual(res["state"], "failed")
            self.assertEqual(ran, [])

    def test_two_concurrent_syncs_enter_the_critical_section_once(self):
        with tempfile.TemporaryDirectory() as td:
            inst = self._ready(Path(td))
            started = threading.Event()
            release = threading.Event()
            calls = []

            def slow(*a, **k):
                calls.append(1)
                started.set()
                self.assertTrue(release.wait(5))
                return None

            def run():
                with mock.patch.object(services, "_sync_server", slow):
                    services.sync_server(inst, run=lambda *a, **k: (0, ""), probes={"hindsight": lambda: True})

            t = threading.Thread(target=run)
            t.start()
            self.assertTrue(started.wait(3))
            other = services.sync_server(inst, run=lambda *a, **k: (0, ""), probes={"hindsight": lambda: True})
            self.assertIsNone(other)
            release.set()
            t.join(5)
            self.assertEqual(calls, [1])


class RawSymlinkTests(unittest.TestCase):
    def test_symlink_outside_the_vault_is_not_a_document(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            b = _brain(root)
            outside = root / "fora.txt"
            outside.write_text("nao-entra", encoding="utf-8")
            folder = b.inst.vault / "RAW" / "2026" / "11" / "documents"
            folder.mkdir(parents=True)
            link = folder / "x.md"
            link.symlink_to(outside)
            real = folder / "nota.md"
            real.write_text("dentro do vault", encoding="utf-8")
            ids = [d["id"] for d in memory.documents(b)]
            self.assertTrue(any(i.endswith("nota.md") for i in ids))
            self.assertFalse(any(i.endswith("x.md") for i in ids))
            self.assertNotIn("nao-entra", "\n".join(d.get("text") or "" for d in memory.documents(b)))


if __name__ == "__main__":
    unittest.main()
