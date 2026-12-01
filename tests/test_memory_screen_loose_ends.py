"""Memória: as pontas soltas da tela unificada (issue #201), mais os validadores do payload que a suíte não pisava.

1. Sair do decisor Local para o Hindsight sem colar a chave: Hindsight e Local gravam na MESMA variável
   (`HINDSIGHT_API_DECISION_MODEL_API_KEY`), que com o Local guarda a chave gerenciada (`bdk_…`). "Já salva" é por
   provedor, não por variável — a tela pede a chave `hsk_…`, e o servidor recusa se ela não vier.
2. Com o recall do decisor ligado, o teto do recall é dele: escolher o reranker pela CLI/TUI não o regrava com o padrão
   do provedor (o do reranker espera no cofre e volta quando o recall desliga).
3. Editar um slot na tela não muda o que a tela não mostra: o endpoint de um provedor de fio openai (e do reranker) é
   gravado pela CLI (`--base-url`), então a tela o mostra e o devolve ao Aplicar.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from brainlib import config, decider, providers, setup, util  # noqa: E402
from test_eng_setup_headless_slots import _brain  # noqa: E402
from test_memory_unified_screen import NODE, _apply, _menus, _node, _screen_bodies  # noqa: E402

BDK = "bdk_" + "prova"
HSK = "hsk_" + "prova"
PROXY = "https://exemplo-proxy.invalid/v1"


def _env(b) -> dict:
    return config.load_env(b.inst)


def _local_decider(b) -> None:
    prepared = {"container_url": "http://host.docker.internal:8000", "local_key": BDK}
    with mock.patch.object(decider, "prepare", return_value=prepared):
        providers.set_slot(b, "decision", "local")
    b.inst = config.load(b.inst.root)


class LeavingTheLocalDeciderAsksForTheCloudKey(unittest.TestCase):
    def test_the_managed_key_is_not_a_saved_hindsight_key(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            _local_decider(b)
            self.assertEqual(_env(b)[providers.DECISION_WIRE_KEY], BDK)        # a variável está preenchida…
            m = _menus(b)
            dec = {x["key"]: x for x in m["providers"]["decision"]}
            self.assertFalse(dec["hindsight"]["key_set"])                       # …mas não é uma chave do Hindsight
            self.assertFalse(m["dec_keys"]["hindsight"])

    def test_without_a_new_key_the_switch_is_refused_and_nothing_is_written(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            _local_decider(b)
            before = _env(b)
            with mock.patch.object(decider, "stop_service"), self.assertRaises(util.BrainError) as cm:
                providers.set_slot(b, "decision", "hindsight")
            self.assertIn("hsk_", str(cm.exception))
            self.assertEqual(_env(b), before)
            self.assertEqual(b.inst.cfg["memory"]["decision_provider"], "local")

    def test_a_stashed_cloud_key_comes_back_without_pasting(self):
        """A chave do Hindsight que o Local tirou de cena fica no cofre: voltar não pede de novo."""
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            providers.set_slot(b, "decision", "hindsight", key=HSK)
            _local_decider(b)
            self.assertTrue(_menus(b)["dec_keys"]["hindsight"])
            with mock.patch.object(decider, "stop_service"):
                providers.set_slot(b, "decision", "hindsight")
            self.assertEqual(_env(b)[providers.DECISION_WIRE_KEY], HSK)

    def test_the_apply_route_reports_the_missing_key(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            _local_decider(b)
            body = {"mode": "embed", "decision": {"provider": "hindsight"}}
            with mock.patch.object(decider, "stop_service"), self.assertRaises(util.BrainError):
                setup.configure_memory(b, {"mode": "full", "consent": True, **body})


class SavedKeyBelongsToTheProviderThatSavedIt(unittest.TestCase):
    """"Já salva" é por provedor: a chave do LLM Anthropic não é a da OpenAI, a do Fireworks nos embeddings não é a
    da OpenAI (variável compartilhada)."""

    def test_llm_key_counts_only_for_the_saved_provider(self):
        env = {"HINDSIGHT_API_LLM_API_KEY": "sk-" + "x"}
        mem = {"llm_provider": "anthropic"}
        self.assertTrue(providers.key_present("llm", "anthropic", env, mem))
        self.assertFalse(providers.key_present("llm", "openai", env, mem))
        self.assertFalse(providers.key_present("llm", "fireworks", env, mem))

    def test_embeddings_key_of_fireworks_is_not_the_openai_one(self):
        env = {"HINDSIGHT_API_EMBEDDINGS_OPENAI_API_KEY": "fw-" + "x"}
        mem = {"embeddings_provider": "fireworks"}
        self.assertTrue(providers.key_present("embeddings", "fireworks", env, mem))
        for other in ("openai", "custom"):
            self.assertFalse(providers.key_present("embeddings", other, env, mem), other)

    def test_a_key_with_no_saved_provider_has_no_owner_to_contradict(self):
        env = {"HINDSIGHT_API_LLM_API_KEY": "sk-" + "x"}
        self.assertTrue(providers.key_present("llm", "openai", env, {"llm_provider": ""}))

    def test_no_key_variable_no_key(self):
        mem = {"llm_provider": "anthropic"}
        self.assertFalse(providers.key_present("llm", "anthropic", {}, mem))
        self.assertFalse(providers.key_present("llm", "claude-code", {"HINDSIGHT_API_LLM_API_KEY": "x"}, mem))   # assinatura
        self.assertFalse(providers.key_present("decision", "local", {providers.DECISION_WIRE_KEY: BDK}, {}))     # gerenciada

    def test_the_view_model_says_so_per_provider(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            providers.set_slot(b, "llm", "anthropic", key="sk-" + "x")
            b.inst = config.load(b.inst.root)
            llm = {x["key"]: x["key_set"] for x in _menus(b)["providers"]["llm"]}
            self.assertTrue(llm["anthropic"])
            self.assertFalse(llm["openai"])


class RecallCeilingSurvivesTheRerankerChoice(unittest.TestCase):
    def _recall_on(self, b, cands=25):
        providers.set_slot(b, "decision", "hindsight", key=HSK, recall="on", candidates=cands)
        b.inst = config.load(b.inst.root)

    def test_choosing_the_reranker_does_not_overwrite_the_recall_ceiling(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            self._recall_on(b)
            providers.set_slot(b, "reranker", "fireworks", key="fw-" + "1")
            self.assertEqual(_env(b)["HINDSIGHT_API_RERANKER_MAX_CANDIDATES"], "25")       # o do recall fica…
            self.assertEqual(b.inst.cfg["memory"]["decision_max_candidates"], 25)         # …como o config e a tela dizem
            self.assertEqual(providers.stack(b)["decision"]["candidates"], 25)

    def test_an_explicit_reranker_ceiling_waits_for_the_recall_to_go_off(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            self._recall_on(b)
            providers.set_slot(b, "reranker", "fireworks", key="fw-" + "1", candidates=30)
            self.assertEqual(_env(b)["HINDSIGHT_API_RERANKER_MAX_CANDIDATES"], "25")
            b.inst = config.load(b.inst.root)
            providers.set_slot(b, "decision", "hindsight", recall="off")                   # o recall sai de cena
            self.assertEqual(_env(b)["HINDSIGHT_API_RERANKER_MAX_CANDIDATES"], "30")      # o do reranker volta
            self.assertEqual(providers.stack(b)["reranker"]["candidates"], 30)

    def test_the_provider_default_waits_too(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            self._recall_on(b)
            providers.set_slot(b, "reranker", "fireworks", key="fw-" + "1")
            b.inst = config.load(b.inst.root)
            providers.set_slot(b, "decision", "hindsight", recall="off")
            self.assertEqual(_env(b)["HINDSIGHT_API_RERANKER_MAX_CANDIDATES"], "50")      # padrão do Fireworks

    def test_a_reranker_without_ceiling_leaves_nothing_to_restore(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            self._recall_on(b)
            providers.set_slot(b, "reranker", "off")
            b.inst = config.load(b.inst.root)
            providers.set_slot(b, "decision", "hindsight", recall="off")
            self.assertNotIn("HINDSIGHT_API_RERANKER_MAX_CANDIDATES", _env(b))

    def test_without_the_recall_nothing_changed(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            providers.set_slot(b, "reranker", "fireworks", key="fw-" + "1")
            self.assertEqual(_env(b)["HINDSIGHT_API_RERANKER_MAX_CANDIDATES"], "50")


@unittest.skipUnless(NODE, "node ausente")
class TheScreenKeepsTheEndpointItDoesNotEdit(unittest.TestCase):
    FULL = {"mode": "full", "consent": True,
            "llm": {"provider": "anthropic", "key": "sk-" + "1"},
            "embeddings": {"provider": "fireworks", "key": "fw-" + "1"},
            "reranker": {"provider": "off"}, "decision": {"provider": "off"}}

    def _full(self, td):
        b = _brain(Path(td))
        _apply(b, self.FULL)
        return b

    def _screen(self, b, edits: str) -> dict:
        st, m = providers.stack(b), _menus(b)
        body = {"mode": "full", "consent": True, **_screen_bodies(st, m["providers"], edits)}
        return _apply(b, body)

    def test_registry_says_which_providers_have_an_endpoint(self):
        ed = providers.url_editable
        self.assertTrue(ed("llm", "fireworks") and ed("llm", "zai") and ed("llm", "custom"))
        self.assertFalse(ed("llm", "anthropic") or ed("llm", "gemini") or ed("llm", "claude-code"))
        self.assertTrue(ed("embeddings", "fireworks") and ed("embeddings", "openai") and ed("embeddings", "local"))
        self.assertFalse(ed("embeddings", "cohere"))
        self.assertTrue(ed("reranker", "cohere") and ed("reranker", "fireworks"))
        self.assertFalse(ed("reranker", "off"))
        self.assertFalse(ed("decision", "local") or ed("decision", "hindsight"))      # a local tem o campo avançado

    def test_view_model_carries_the_flag_and_the_default(self):
        with tempfile.TemporaryDirectory() as td:
            m = _menus(_brain(Path(td)))["providers"]
            fw = next(x for x in m["llm"] if x["key"] == "fireworks")
            self.assertTrue(fw["url_editable"])
            self.assertEqual(fw["default_url"], providers.PROVIDERS["llm"]["fireworks"]["base_url"])
            an = next(x for x in m["llm"] if x["key"] == "anthropic")
            self.assertFalse(an["url_editable"])

    def test_a_proxy_set_by_the_cli_comes_back_in_the_draft_and_in_the_body(self):
        with tempfile.TemporaryDirectory() as td:
            b = self._full(td)
            providers.set_slot(b, "llm", "fireworks", key="fw-" + "2", base_url=PROXY, approval="ok")
            b.inst = config.load(b.inst.root)
            st = providers.stack(b)
            out = _screen_bodies(st, _menus(b)["providers"], 'draft.llm.model = "outro-modelo";')
            self.assertEqual(out["llm"]["base_url"], PROXY)
            self.assertEqual(out["llm"]["model"], "outro-modelo")

    def test_editing_another_field_of_the_llm_slot_keeps_the_proxy_in_the_env(self):
        with tempfile.TemporaryDirectory() as td:
            b = self._full(td)
            providers.set_slot(b, "llm", "fireworks", key="fw-" + "2", base_url=PROXY, approval="ok")
            b.inst = config.load(b.inst.root)
            self._screen(b, 'draft.llm.ops.retain = "modelo-barato";')
            self.assertEqual(_env(b)["HINDSIGHT_API_LLM_BASE_URL"], PROXY)
            self.assertEqual(_env(b)["HINDSIGHT_API_RETAIN_LLM_MODEL"], "modelo-barato")

    def test_the_default_endpoint_is_not_prefilled_and_empty_goes_back_to_it(self):
        with tempfile.TemporaryDirectory() as td:
            b = self._full(td)
            providers.set_slot(b, "llm", "fireworks", key="fw-" + "2")
            b.inst = config.load(b.inst.root)
            default = providers.PROVIDERS["llm"]["fireworks"]["base_url"]
            st, menus = providers.stack(b), _menus(b)["providers"]
            self.assertEqual(st["llm"]["base_url"], default)
            d = _node(f"""const cur = {json.dumps(st)}, m = {json.dumps(menus)};
process.stdout.write(JSON.stringify(memDraft("llm", cur.llm, m.llm.find(x => x.key === "fireworks")).base_url))""")
            self.assertEqual(d, "")                                                    # o padrão vira placeholder
            # Trocar o host pede a chave de novo e o aceite: a chave salva não segue para outro endereço.
            body = {"mode": "full", "consent": True, "approval": "ok",
                    **_screen_bodies(st, menus, "draft.llm.base_url = " + json.dumps(PROXY) + ";")}
            body["llm"]["key"] = "fw-" + "2"
            _apply(b, body)
            self.assertEqual(_env(b)["HINDSIGHT_API_LLM_BASE_URL"], PROXY)
            b.inst = config.load(b.inst.root)
            self._screen(b, 'draft.llm.base_url = "";')                                 # apagou: volta ao padrão
            self.assertEqual(_env(b)["HINDSIGHT_API_LLM_BASE_URL"], default)

    def test_embeddings_and_reranker_endpoints_survive_an_edit_too(self):
        with tempfile.TemporaryDirectory() as td:
            b = self._full(td)
            providers.set_slot(b, "embeddings", "fireworks", key="fw-" + "1", base_url=PROXY, approval="ok")
            providers.set_slot(b, "reranker", "cohere", key="ck-" + "1", base_url=PROXY + "/rerank", approval="ok")
            b.inst = config.load(b.inst.root)
            st = self._screen(b, 'draft.embeddings.dimensions = "1024"; draft.reranker.candidates = "30";')
            self.assertEqual(st["embeddings"]["base_url"], PROXY)
            self.assertEqual(st["reranker"]["base_url"], PROXY + "/rerank")
            self.assertEqual(_env(b)["HINDSIGHT_API_EMBEDDINGS_OPENAI_BASE_URL"], PROXY)
            self.assertEqual(_env(b)["HINDSIGHT_API_RERANKER_COHERE_BASE_URL"], PROXY + "/rerank")

    def test_the_endpoint_of_the_previous_provider_does_not_follow_the_switch(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            providers.set_slot(b, "reranker", "cohere", key="ck-" + "1", base_url=PROXY, approval="ok")
            providers.set_slot(b, "reranker", "zeroentropy", key="ze-" + "1")
            self.assertEqual(providers.stack(b)["reranker"]["base_url"], "")
            providers.set_slot(b, "embeddings", "custom", key="k-" + "1", model="m", base_url=PROXY)
            providers.set_slot(b, "embeddings", "cohere", key="ck-" + "1")
            self.assertEqual(providers.stack(b)["embeddings"]["base_url"], "")

    def test_a_provider_without_endpoint_never_sends_one(self):
        with tempfile.TemporaryDirectory() as td:
            b = self._full(td)
            out = _screen_bodies(providers.stack(b), _menus(b)["providers"], 'draft.llm.model = "x";')
            self.assertNotIn("base_url", out["llm"])                                   # Anthropic não tem endpoint

    def test_the_screen_renders_the_field_for_openai_wire_providers(self):
        src = (ROOT / "brainlib" / "assets" / "src" / "extra.js").read_text(encoding="utf-8")
        self.assertIn("const urlFld = (slot, p) =>", src)
        self.assertIn("p.url_editable", src)
        self.assertIn('if (slot !== "decision" && d.base_url) out.base_url = d.base_url;', src)

    def test_applying_without_a_job_leaves_no_empty_log_strip(self):
        src = (ROOT / "brainlib" / "assets" / "src" / "extra.js").read_text(encoding="utf-8")
        self.assertIn('(memLast && memLast.log ? "" : " hidden")', src)


class PayloadValidatorsAtTheirLimits(unittest.TestCase):
    """Direto, sem passar pela tela: os limites dos validadores do payload do passo Memória."""

    def test_candidates_ceiling_is_1_to_500_and_empty_means_not_said(self):
        for v in (None, "", 0, "0"):
            self.assertEqual(setup._cands_in(v, "teto"), 0)
        self.assertEqual((setup._cands_in(1, "t"), setup._cands_in("500", "t"), setup._cands_in(" 25 ", "t")), (1, 500, 25))
        for bad in (501, "501", -1, "abc", "2.5", "1e2"):
            with self.assertRaises(util.BrainError, msg=repr(bad)):
                setup._cands_in(bad, "teto")

    def test_dimensions_are_1_to_16384_and_empty_means_the_models(self):
        for v in (None, "", 0, "0"):
            self.assertEqual(setup._dims_in(v), 0)
        self.assertEqual((setup._dims_in(1), setup._dims_in("16384")), (1, 16384))
        for bad in (16385, "16385", -3, "x"):
            with self.assertRaises(util.BrainError, msg=repr(bad)):
                setup._dims_in(bad)

    def test_names_are_one_line_without_spaces_up_to_300_chars(self):
        self.assertEqual(setup._name_ok("  modelo-x  ", "m"), "modelo-x")
        self.assertEqual(setup._name_ok(None, "m"), "")
        self.assertEqual(setup._name_ok("a" * 300, "m"), "a" * 300)
        for bad in ("a" * 301, "dois nomes", "tab\taqui", "nova\nlinha", "ctl\x01"):
            with self.assertRaises(util.BrainError, msg=repr(bad)):
                setup._name_ok(bad, "m")

    def test_models_per_operation_accept_a_dict_or_the_cli_string(self):
        self.assertEqual(setup._llm_models_in({"retain": "m1", "reflect": ""}), {"retain": "m1"})   # vazio sai
        self.assertEqual(setup._llm_models_in("retain=m1,reflect=m2"), {"retain": "m1", "reflect": "m2"})
        self.assertEqual(setup._llm_models_in(None), {})
        self.assertEqual(setup._llm_models_in({}), {})
        with self.assertRaises(util.BrainError):
            setup._llm_models_in({"inventada": "m"})
        with self.assertRaises(util.BrainError):
            setup._llm_models_in({"retain": "dois nomes"})
        with self.assertRaises(util.BrainError):
            setup._llm_models_in(["retain"])


@unittest.skipUnless(NODE, "node ausente")
class LlmSlotWipedWhole(unittest.TestCase):
    """`{provider, reconfigure: true}` num LLM já configurado: o que a tela não mostra mais sai do slot inteiro."""

    def test_reconfigure_with_nothing_else_clears_models_and_follows_the_latest(self):
        with tempfile.TemporaryDirectory() as td:
            b = _brain(Path(td))
            full = {"mode": "full", "consent": True, "embeddings": {"provider": "local"},
                    "reranker": {"provider": "off"}, "decision": {"provider": "off"}}
            _apply(b, {**full, "llm": {"provider": "anthropic", "key": "sk-" + "1", "reconfigure": True,
                                        "model": "modelo-fixo", "models": {"retain": "modelo-barato"}}})
            self.assertEqual(_env(b)["HINDSIGHT_API_RETAIN_LLM_MODEL"], "modelo-barato")
            _apply(b, {**full, "llm": {"provider": "anthropic", "reconfigure": True}})
            env, seed = _env(b), providers.PROVIDERS["llm"]["anthropic"]["models"]["retain"]
            self.assertNotEqual(env.get("HINDSIGHT_API_RETAIN_LLM_MODEL"), "modelo-barato")   # voltou ao da linha
            self.assertEqual(env.get("HINDSIGHT_API_RETAIN_LLM_MODEL"), seed)
            self.assertNotEqual(env.get("HINDSIGHT_API_LLM_MODEL"), "modelo-fixo")
            self.assertEqual(b.inst.cfg["memory"]["llm_pinned"], "")                         # nada fixado: segue o mais novo


if __name__ == "__main__":
    unittest.main()
