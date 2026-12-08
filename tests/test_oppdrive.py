"""`brain oppdrive` — porta das pastas de oportunidade no Drive (só contabilidade; quem escreve no Drive é o agente)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from brainlib import onepager, runner           # noqa: E402
from test_brain import _brain                   # noqa: E402

RAIZ, PASTA, DOC, OUTRA = "1RaizRaizRaizRaiz", "1PastaPastaPasta", "1DocDocDocDocDoc", "1OutraOutraOutra"
TOOLS = ["mcp__drive__create_file", "mcp__docs__update_doc"]


def _brain_of(td):
    """Lê o ledger que o CLI gravou em `td` (sem tocar nele)."""
    from brainlib import config
    from brainlib.core import Brain
    return Brain(config.load(Path(td)))


class OppDriveTests(unittest.TestCase):
    def _run(self, td, *a):
        env = {**os.environ, "BRAIN_HOME": td}
        env.pop("BRAIN_NIGHTLY", None)
        return subprocess.run([sys.executable, str(ROOT / "brain"), *a], capture_output=True, text=True, env=env)

    def _run_env(self, td, env_extra, *a):
        env = {**os.environ, "BRAIN_HOME": td, **env_extra}
        return subprocess.run([sys.executable, str(ROOT / "brain"), *a], capture_output=True, text=True, env=env)

    def _ok(self, td, *a):
        r = self._run(td, *a)
        self.assertEqual(r.returncode, 0, f"{a}: {r.stderr}")
        return r.stdout

    def _setup(self, td, enabled=True):
        _brain(Path(td))
        cfg = Path(td) / "config" / "brain.toml"
        cfg.write_text(cfg.read_text() + f'\n[oppdrive]\nenabled = {"true" if enabled else "false"}\n'
                       f'root = "https://drive.google.com/drive/u/0/folders/{RAIZ}"\ntools = {json.dumps(TOOLS)}\n')
        self._ok(td, "area", "add", "operacoes", "--by", "owner")
        self._ok(td, "opportunity", "add", "Roteamento de tickets", "--area", "operacoes",
                 "--problem", "triagem manual", "--by", "owner")

    def _status(self, td):
        return json.loads(self._ok(td, "oppdrive", "status", "--json"))["opportunities"][0]

    def test_disabled_door_refuses(self):
        with tempfile.TemporaryDirectory() as td:
            self._setup(td, enabled=False)
            self.assertEqual(self._run(td, "oppdrive", "status").returncode, 4)

    def test_folder_onepager_and_suggestion_flow(self):
        with tempfile.TemporaryDirectory() as td:
            self._setup(td)
            st = self._status(td)
            self.assertEqual((st["todo"], st["folder_title"]), (["pasta", "one-pager"], "OPP-0001: Roteamento de tickets"))
            md = self._ok(td, "oppdrive", "onepager", "OPP-0001")
            self.assertIn("# OPP-0001: Roteamento de tickets", md)
            self.assertIn("triagem manual", md)
            self.assertIn("| **Arquivos relacionados** |", md)
            self.assertIn("## Detalhamento", md)
            # pasta fora da raiz: recusada, nada gravado
            self.assertEqual(self._run(td, "oppdrive", "record", "OPP-0001", "--folder", PASTA, "--parent", OUTRA).returncode, 4)
            # one-pager antes da pasta: recusado
            self.assertEqual(self._run(td, "oppdrive", "record", "OPP-0001", "--onepager", DOC, "--parent", PASTA).returncode, 4)
            self.assertIn("fonte oppdrive", self._ok(td, "oppdrive", "record", "OPP-0001", "--folder", PASTA, "--parent", RAIZ))
            self.assertEqual(self._run(td, "oppdrive", "record", "OPP-0001", "--onepager", DOC, "--parent", OUTRA).returncode, 4)
            out = self._ok(td, "oppdrive", "record", "OPP-0001", "--onepager",
                           f"https://docs.google.com/document/d/{DOC}/edit", "--parent", PASTA)
            self.assertIn("one-pager-opp-0001", out)                        # vigiado pelo watch
            watch = json.loads(self._ok(td, "watch", "list", "--json"))
            self.assertIn({"key": "oppdrive", "doc": None}, [{"key": w["key"], "doc": w.get("doc")} for w in watch])
            self.assertIn({"key": "one-pager-opp-0001", "doc": DOC}, [{"key": w["key"], "doc": w.get("doc")} for w in watch])
            # cria uma vez só
            self.assertEqual(self._run(td, "oppdrive", "record", "OPP-0001", "--onepager", OUTRA, "--parent", PASTA).returncode, 4)
            self.assertEqual(self._status(td)["todo"], [])
            # arquivo de outra pessoa ligado → pendente até virar sugestão no one-pager
            url = "https://docs.google.com/spreadsheets/d/1PlanilhaPlanilha/edit"
            self._ok(td, "doc", "link", "OPP-0001", "--kind", "planilha", "--ref", url, "--title", "Base de tickets",
                     "--prov", "observado", "--source", "RAW/inbox/x.md")
            self.assertIn("OPP-0001", self._ok(td, "oppdrive", "status", "--pending"))
            self.assertEqual(self._run(td, "oppdrive", "suggested", "OPP-0001", "--doc", OUTRA, "--what", "x").returncode, 4)
            self._ok(td, "oppdrive", "suggested", "OPP-0001", "--doc", DOC, "--what", f"Arquivos relacionados: {url}")
            self.assertTrue(self._status(td)["related"][0]["in_onepager"])
            self.assertIn("nada pendente", self._ok(td, "oppdrive", "status", "--pending"))
            self.assertIn("✓", self._ok(td, "validate"))

    def _linked(self, td):
        self._ok(td, "oppdrive", "record", "OPP-0001", "--folder", PASTA, "--parent", RAIZ)
        self._ok(td, "oppdrive", "record", "OPP-0001", "--onepager", DOC, "--parent", PASTA)

    def test_build_sync_and_divergence(self):
        with tempfile.TemporaryDirectory() as td:
            self._setup(td)
            self._linked(td)
            self.assertEqual(self._status(td)["template"], "antigo")
            detail, plan = Path(td) / "d.md", Path(td) / "plan.json"
            detail.write_text("### Proposta\n1. **Fila única** de triagem\n2. Regras por [tipo](https://example.com/x)\n", "utf-8")
            sync = json.loads(self._ok(td, "oppdrive", "sync", "OPP-0001", "--json"))
            self.assertEqual(sync["state"], "template-antigo")
            self._ok(td, "oppdrive", "build", "OPP-0001", "--detail", str(detail), "--end", "300", "--out", str(plan))
            p = json.loads(plan.read_text())
            self.assertEqual((p["documentId"], p["writeControl"]), (DOC, {"writeMode": "EDIT"}))
            self.assertEqual(p["requests"][0], {"deleteContentRange": {"range": {"startIndex": 1, "endIndex": 299}}})
            names = {r["createNamedRange"]["name"] for r in p["requests"] if "createNamedRange" in r}
            self.assertEqual(names, {f"brain:{k}" for k in onepager.KEYS + ["carimbo"]})
            self.assertEqual(p["fields"]["problema"], "triagem manual")
            self._ok(td, "oppdrive", "synced", "OPP-0001", "--plan", str(plan))
            self.assertEqual(self._status(td)["template"], "novo")
            # o template novo não é reescrito inteiro: o Detalhamento é de quem edita
            self.assertEqual(self._run(td, "oppdrive", "build", "OPP-0001", "--detail", str(detail), "--end", "2",
                                       "--out", str(plan)).returncode, 4)
            self.assertIn("· ok ·", self._ok(td, "oppdrive", "sync", "OPP-0001"))
            # Brain mudou → só o campo que mudou (e o carimbo), por intervalo nomeado
            self._ok(td, "opportunity", "update", "OPP-0001", "--gain", "menos retrabalho", "--by", "owner")
            out = Path(td) / "sync.json"
            self.assertIn("desatualizado", self._ok(td, "oppdrive", "sync", "OPP-0001", "--out", str(out)))
            reqs = json.loads(out.read_text())["requests"]
            self.assertEqual([r["replaceNamedRangeContent"]["namedRangeName"] for r in reqs], ["brain:ganho", "brain:carimbo"])
            self._ok(td, "oppdrive", "synced", "OPP-0001", "--plan", str(out))
            # alguém editou o Resumo no doc (export com cabeçalho vazio e escapes, como o Drive devolve)
            snap = Path(td) / "snap.md"
            snap.write_text("|  |  |  |\n| :-: | :-: | :-: |\n| \\*\\*Área\\*\\* | \\*\\*Tipo\\*\\* | \\*\\*Status\\*\\* |\n"
                            "| operacoes | melhoria-de-processo | ideia |\n\n|  |  |\n| :-: | :-: |\n"
                            "| **Problema** | triagem manual e lenta |\n| **Ganho esperado** | menos   retrabalho |\n", "utf-8")
            parsed = onepager.parse_markdown(snap.read_text())
            self.assertEqual((parsed["problema"], parsed["status"]), ("triagem manual e lenta", "ideia"))
            div = json.loads(self._ok(td, "oppdrive", "sync", "OPP-0001", "--snapshot", str(snap), "--json"))
            self.assertEqual((div["state"], div["divergent"], div["n_requests"]), ("divergente", ["problema"], 0))
            asks = json.loads(self._ok(td, "ask", "list", "--open", "--json"))
            self.assertEqual(asks[0]["id"], div["ask"])
            self.assertIn("triagem manual e lenta", asks[0]["text"])
            # mesma divergência de novo: mesma pergunta, não outra
            again = json.loads(self._ok(td, "oppdrive", "sync", "OPP-0001", "--snapshot", str(snap), "--json"))
            self.assertEqual(again["ask"], div["ask"])
            # resposta "o Brain vale" → --force reescreve tudo
            self.assertIn("--force", self._ok(td, "oppdrive", "sync", "OPP-0001", "--force", "--out", str(out)))
            self.assertIn("✓", self._ok(td, "validate"))

    def test_ids_links_stamp_and_fontes(self):
        with tempfile.TemporaryDirectory() as td:
            self._setup(td)
            self._linked(td)
            raw = Path(td) / "vault" / "RAW" / "2026" / "10"
            for kind, name, text in (("meetings", "reuniao.md", "transcricao secreta"), ("documents", "playbook.md", "# Playbook")):
                (raw / kind).mkdir(parents=True, exist_ok=True)
                (raw / kind / name).write_text(text, "utf-8")
            self._ok(td, "person", "add", "Ana Souza", "--id", "ana", "--alias", "ana", "--by", "owner")
            self._ok(td, "artifact", "PROCESSED/2026/10/reuniao.md", "--kind", "reuniao", "--title", "Alinhamento — 23/10/2026",
                     "--raw", "RAW/2026/10/meetings/reuniao.md", "--people", "ana", "--by", "agent", "--prov", "observado",
                     "--source", "RAW/2026/10/meetings/reuniao.md", "--date", "2026-10-23")
            self._ok(td, "artifact", "PROCESSED/2026/10/playbook.md", "--kind", "documento", "--title", "Playbook de triagem",
                     "--raw", "RAW/2026/10/documents/playbook.md", "--by", "agent", "--prov", "observado",
                     "--source", "RAW/2026/10/documents/playbook.md", "--date", "2026-10-20")
            for src in ("PROCESSED/2026/10/reuniao.md", "PROCESSED/2026/10/playbook.md"):
                self._ok(td, "opportunity", "evidence", "OPP-0001", "--source", src, "--by", "owner")
            self._ok(td, "opportunity", "add", "Outra ideia", "--area", "operacoes", "--by", "owner",
                     "--problem", "ligada à OPP-0001 e ao PROJ-9", "--force")
            _, f = onepager.fields(_brain_of(td), "OPP-0002")
            self.assertIn("OPP-0001: Roteamento de tickets", f["problema"])       # ID sempre com título
            self.assertIn("PROJ-9", f["problema"])                                 # PROJ-# pode ser do Jira: não se mexe
            self.assertRegex(onepager.stamp(), r"^Resumo atualizado em \d{2}/\d{2}/\d{4} \d{2}:\d{2}$")
            md = self._ok(td, "oppdrive", "onepager", "OPP-0001")
            self.assertIn("Reunião Alinhamento — 23/10/2026 · participantes: Ana Souza", md)
            self.assertNotIn("transcricao secreta", md)
            # Fontes: só documento sobe; reunião é menção
            st = self._status(td)
            self.assertEqual(st["todo"], ["fontes"])
            self.assertEqual([x["name"] for x in st["upload"]], ["playbook.md"])
            self.assertEqual(len(st["mention"]), 1)
            FONTES, ARQ = "1FontesFontesFontes", "1ArquivoArquivoArq"
            self.assertEqual(self._run(td, "oppdrive", "record", "OPP-0001", "--sources-folder", FONTES, "--parent", OUTRA).returncode, 4)
            self._ok(td, "oppdrive", "record", "OPP-0001", "--sources-folder", FONTES, "--parent", PASTA)
            self.assertEqual(self._run(td, "oppdrive", "record", "OPP-0001", "--sources-folder", FONTES, "--parent", PASTA).returncode, 4)
            self.assertEqual(self._run(td, "oppdrive", "record", "OPP-0001", "--source-file", ARQ, "--raw", "reuniao.md",
                                       "--parent", FONTES).returncode, 4)     # transcrição nunca sobe
            self._ok(td, "oppdrive", "record", "OPP-0001", "--source-file", ARQ, "--raw", "playbook.md", "--parent", FONTES)
            st = self._status(td)
            self.assertEqual((st["todo"], st["upload"], st["related"]), ([], [], []))
            # links: a OPP citada com one-pager vira link; o documento enviado também
            self._ok(td, "oppdrive", "record", "OPP-0002", "--folder", OUTRA, "--parent", RAIZ)
            self._ok(td, "oppdrive", "record", "OPP-0002", "--onepager", "1Doc2Doc2Doc2Doc2", "--parent", OUTRA)
            _, f2 = onepager.fields(_brain_of(td), "OPP-0002")
            lk = onepager.links(_brain_of(td), "OPP-0002", f2)
            self.assertEqual(lk, {"OPP-0001: Roteamento de tickets": onepager.DOC_URL.format(DOC)})
            lk1 = onepager.links(_brain_of(td), "OPP-0001", onepager.fields(_brain_of(td), "OPP-0001")[1])
            self.assertEqual(list(lk1.values()), [onepager.FILE_URL.format(ARQ)])
            # Detalhamento: ID solto vira `ID: Título` e, com one-pager, link
            d = onepager.expand_detail(_brain_of(td), "- ver OPP-0001 e [OPP-0001: x](https://e.com) e OPP-0002: Outra ideia")
            self.assertIn(f"[OPP-0001: Roteamento de tickets]({onepager.DOC_URL.format(DOC)})", d)
            self.assertIn("[OPP-0001: x](https://e.com)", d)
            self.assertIn("[OPP-0002: Outra ideia](https://docs.google.com/document/d/1Doc2Doc2Doc2Doc2/edit)", d)
            # sync detecta link novo sem campo mudado: o plano vem sem pedidos de campo, e `links` casa com o doc
            plan = Path(td) / "p.json"
            self._ok(td, "oppdrive", "build", "OPP-0002", "--detail", str(self._write(td, "d.md", "### Timeline\n- OPP-0001")),
                     "--end", "2", "--out", str(plan))
            reqs = json.loads(plan.read_text())["requests"]
            links_in_table = [r for r in reqs if "updateTextStyle" in r and "link" in r["updateTextStyle"]["textStyle"]]
            self.assertTrue(any(r["updateTextStyle"]["textStyle"]["link"]["url"] == onepager.DOC_URL.format(DOC)
                                for r in links_in_table))
            self.assertIn("✓", self._ok(td, "validate"))

    def _write(self, td, name, text):
        p = Path(td) / name
        p.write_text(text, "utf-8")
        return p

    def test_link_requests_on_written_doc(self):
        def doc(runs):
            els, at = [], 10
            for text, link in runs:
                els.append({"startIndex": at, "endIndex": at + len(text), "textRun": {
                    "content": text, "textStyle": {"link": {"url": link}} if link else {}}})
                at += len(text)
            row = {"tableCells": [{"content": [{"paragraph": {"elements": els}}]}]}
            return {"body": {"content": [{"table": {"tableRows": [row]}}]}}
        url, lab = "https://docs.google.com/document/d/X/edit", "OPP-0001: Roteamento"
        reqs = onepager.link_requests(doc([(f"ver {lab}\n", None)]), {lab: url})
        self.assertEqual(reqs[0]["updateTextStyle"]["range"], {"startIndex": 14, "endIndex": 14 + len(lab)})
        self.assertEqual(onepager.link_requests(doc([("ver ", None), (lab, url), ("\n", None)]), {lab: url}), [])
        stale = onepager.link_requests(doc([(f"ver {lab}\n", url)]), {lab: url})      # texto novo herdou o link
        self.assertEqual(len(stale), 2)
        self.assertNotIn("link", stale[0]["updateTextStyle"]["textStyle"])

    def test_table_cell_indices(self):
        pl = onepager._Plan()
        pl.table([[("a", None, True), ("b", "x", False), ("c", None, False)],
                  [("d", None, False), ("e", None, False), ("f", "y", False)]], [(0, 0)])
        at = [r["insertText"]["location"]["index"] for r in pl.reqs if "insertText" in r][1:]
        self.assertEqual(at, [16, 14, 12, 9, 7, 5])          # tabela em 2: células de trás para frente
        # padrão de tabela: rótulo na cor da marca, texto branco; valor preto; mesmas posições que o doc terá
        heads = [r["updateTableCellStyle"]["tableCellStyle"]["backgroundColor"] for r in pl.reqs
                 if "tableRange" in r.get("updateTableCellStyle", {})]
        self.assertEqual(heads, [onepager.HEAD_BG])
        texts = [(r["updateTextStyle"]["range"]["startIndex"], r["updateTextStyle"]["range"]["endIndex"],
                  r["updateTextStyle"]["textStyle"]["foregroundColor"] == onepager.WHITE)
                 for r in pl.reqs if "foregroundColor" in r.get("updateTextStyle", {}).get("textStyle", {})]
        self.assertEqual(texts, [(5, 22, False), (5, 6, True)])       # tabela toda preta, depois o rótulo em branco
        doc = {"content": {"documentId": DOC, "tabs": [{"documentTab": {"body": {"content": [
            {"startIndex": 2, "endIndex": 12, "table": {"rows": 1, "columns": 3, "tableRows": [{"tableCells": [
                {"endIndex": 7, "content": [{"startIndex": 5}]}, {"endIndex": 9, "content": [{"startIndex": 7}]},
                {"endIndex": 11, "content": [{"startIndex": 9}]}]}]}},
            {"startIndex": 13, "endIndex": 20, "table": {"rows": 1, "columns": 2, "tableRows": [{"tableCells": [
                {"endIndex": 17, "content": [{"startIndex": 16}]}, {"endIndex": 19, "content": [{"startIndex": 18}]}]}]}}]}}}]}}
        rs = onepager.restyle_requests(doc)
        self.assertTrue(any("updateTableColumnProperties" in r for r in rs))   # coluna de rótulo com largura fixa
        self.assertEqual(sum("tableRange" in r.get("updateTableCellStyle", {}) for r in rs), 2)   # uma faixa por tabela
        self.assertEqual(onepager.u16("é𝄞"), 3)

    def test_google_export_separator_row_is_not_data(self):
        """Export do Google Docs: cabeçalho, depois `| :-: | :-: |` — a linha separadora não é valor de campo."""
        with tempfile.TemporaryDirectory() as td:
            self._setup(td)
            self._linked(td)
            detail, plan = self._write(td, "d.md", "### Proposta\n- fila única\n"), Path(td) / "plan.json"
            self._ok(td, "oppdrive", "build", "OPP-0001", "--detail", str(detail), "--end", "2", "--out", str(plan))
            self._ok(td, "oppdrive", "synced", "OPP-0001", "--plan", str(plan))
            f = json.loads(plan.read_text())["fields"]
            for sep in (":-:", ":--", "--:", " --- ", ":-"):
                snap = (f"| Área | Tipo | Status |\n| {sep} | {sep} | {sep} |\n| {f['area']} | {f['tipo']} | {f['status']} |\n\n"
                        f"| Problema | {f['problema']} |\n| {sep} | {sep} |\n| Ganho esperado | {f['ganho']} |\n")
                parsed = onepager.parse_markdown(snap)
                self.assertEqual((parsed["area"], parsed["status"], parsed["problema"]),
                                 (f["area"], f["status"], "triagem manual"), sep)
                out = json.loads(self._ok(td, "oppdrive", "sync", "OPP-0001", "--snapshot",
                                          str(self._write(td, "snap.md", snap)), "--json"))
                self.assertEqual((out["state"], out["divergent"], out.get("ask")), ("ok", [], None), sep)
            self.assertEqual(json.loads(self._ok(td, "ask", "list", "--open", "--json")), [])   # nenhuma pergunta falsa

    def test_record_in_headless_agent_keeps_watch_source(self):
        """Noturno/⚡ (BRAIN_AGENT + BRAIN_NIGHTLY): `record` grava a fonte da própria porta; o resto do watch segue do dono."""
        for flags in ({"BRAIN_AGENT": "1"}, {"BRAIN_AGENT": "1", "BRAIN_NIGHTLY": "1"}):
            with self.subTest(**flags), tempfile.TemporaryDirectory() as td:
                self._setup(td)
                run = lambda *a: self._run_env(td, flags, *a)   # noqa: E731
                r = run("oppdrive", "record", "OPP-0001", "--folder", PASTA, "--parent", RAIZ)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("fonte oppdrive", r.stdout)
                r = run("oppdrive", "record", "OPP-0001", "--onepager", DOC, "--parent", PASTA)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("one-pager-opp-0001", r.stdout)
                srcs = {w["key"]: w for w in json.loads(self._ok(td, "watch", "list", "--json"))}
                self.assertEqual((srcs["oppdrive"]["folder"], srcs["one-pager-opp-0001"]["doc"],
                                  srcs["one-pager-opp-0001"]["link"]), (RAIZ, DOC, "OPP-0001"))
                # a CLI `watch` continua do dono, e a porta não abre outra fonte nem outro doc
                self.assertEqual(run("watch", "add", "outra", "--kind", "gmail").returncode, 4)
                from brainlib import util, watch
                b = _brain_of(td)
                for key, doc in (("slack-x", None), ("one-pager-opp-0001", OUTRA), ("one-pager-opp-0009", DOC)):
                    with self.assertRaises(util.BrainError):
                        watch.door_source(b, key, doc=doc)
                self.assertIn("✓", self._ok(td, "validate"))

    def test_headless_door_never_repoints_existing_source(self):
        """Headless: a porta cria a fonte, mas nunca re-aponta uma que já existe (outro doc ou outro kind)."""
        flags = {"BRAIN_AGENT": "1", "BRAIN_NIGHTLY": "1"}
        with tempfile.TemporaryDirectory() as td:
            self._setup(td)
            self._ok(td, "oppdrive", "record", "OPP-0001", "--folder", PASTA, "--parent", RAIZ)
            self._ok(td, "watch", "add", "one-pager-opp-0001", "--kind", "drive-doc", "--set", f"doc={OUTRA}",
                     "--set", "link=OPP-0001")                                    # o dono já vigia outro doc
            r = self._run_env(td, flags, "oppdrive", "record", "OPP-0001", "--onepager", DOC, "--parent", PASTA)
            self.assertEqual(r.returncode, 4, r.stdout)
            self.assertIn("re-apontar é do dono", r.stderr)
            self.assertEqual(self._status(td)["onepager"], None)                  # nada no ledger
            srcs = {w["key"]: w for w in json.loads(self._ok(td, "watch", "list", "--json"))}
            self.assertEqual(srcs["one-pager-opp-0001"]["doc"], OUTRA)            # a fonte do dono ficou como estava

    def test_only_door_source_passes_door_flag(self):
        """Guarda: `_door=` (o atalho do portão de dono no watch) só sai de `watch.door_source`."""
        import ast
        hits = set()
        for f in sorted((ROOT / "brainlib").rglob("*.py")):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for fn in ast.walk(tree):
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for n in ast.walk(fn):
                        if isinstance(n, ast.Call) and any(k.arg == "_door" for k in n.keywords):
                            hits.add((f.relative_to(ROOT).as_posix(), fn.name))
        self.assertEqual(hits, {("brainlib/watch.py", "door_source")})

    def test_record_checks_watch_before_ledger(self):
        """watch.toml que não dá para escrever: o `record` recusa antes de gravar — nunca one-pager sem vigia."""
        with tempfile.TemporaryDirectory() as td:
            self._setup(td)
            self._ok(td, "oppdrive", "record", "OPP-0001", "--folder", PASTA, "--parent", RAIZ)
            wt = Path(td) / "config" / "watch.toml"
            good = wt.read_text()
            wt.write_text(good + "\n[[source\n", "utf-8")                  # quebrado: a porta não consegue gravar
            r = self._run(td, "oppdrive", "record", "OPP-0001", "--onepager", DOC, "--parent", PASTA)
            self.assertEqual(r.returncode, 4)
            self.assertIn("nada gravado", r.stderr)
            self.assertIn("./brain watch add one-pager-opp-0001 --kind drive-doc", r.stderr)   # o que o dono roda
            self.assertEqual(self._status(td)["onepager"], None)            # nada no ledger
            wt.write_text(good, "utf-8")
            from brainlib import watch
            cmd = watch.door_command(watch.door_fields(_brain_of(td), "one-pager-opp-0001", DOC), "one-pager-opp-0001")
            self.assertEqual(cmd, f"./brain watch add one-pager-opp-0001 --kind drive-doc --set doc={DOC} "
                                  "--set link=OPP-0001 --note \"one-pager de OPP-0001\"")
            self._ok(td, "oppdrive", "record", "OPP-0001", "--onepager", DOC, "--parent", PASTA)
            self.assertEqual(self._status(td)["onepager"], DOC)

    def test_related_promoted_shows_one_id(self):
        with tempfile.TemporaryDirectory() as td:
            self._setup(td)
            self._ok(td, "opportunity", "add", "Fila única", "--area", "operacoes", "--by", "owner")
            self._ok(td, "opportunity", "promote", "OPP-0001", "--level", "deliverable", "--project", "PROJ-1", "--approval", "ok")
            self._ok(td, "opportunity", "promote", "OPP-0002", "--level", "project", "--goal", "GOAL-1", "--approval", "ok")
            b = _brain_of(td)
            deliv = onepager.fields(b, "OPP-0001")[1]["relacionado"]
            self.assertRegex(deliv, r"^Entregável — PROJ-1\.\d+: Roteamento de tickets — em PROJ-1: Projeto$")
            self.assertEqual(deliv.count("PROJ-1."), 1)                      # um ID só, sem `PROJ-1.3: PROJ-1.3 …`
            proj = onepager.fields(b, "OPP-0002")[1]["relacionado"]
            self.assertRegex(proj, r"^Projeto — PROJ-\d+: Fila única$")       # sem progresso: sem `— —` no fim

    def test_evolution_tells_how_the_analysis_changed_the_opportunity(self):
        """A "Evolução da solução" conta como a oportunidade foi mapeada e como a análise a mudou; se virou entregável
        depois que o one-pager foi escrito, avisa que o Detalhamento é a ideia de antes."""
        with tempfile.TemporaryDirectory() as td:
            self._setup(td)
            self._linked(td)
            self._ok(td, "opportunity", "update", "OPP-0001", "--title", "Roteamento ao IC certo", "--by", "owner",
                     "--note", "vai para o projeto de intake")
            self._ok(td, "opportunity", "promote", "OPP-0001", "--level", "deliverable", "--project", "PROJ-1", "--approval", "ok")
            b = _brain_of(td)
            o = b.state.opportunities["OPP-0001"]
            self.assertEqual([e["kind"] for e in o.timeline], ["mapeada", "reformulada", "nota", "promovida", "status"])
            ev = onepager.fields(b, "OPP-0001")[1]["evolucao"].splitlines()
            self.assertTrue(ev[0].startswith("Desde ") and "PROJ-1: Projeto" in ev[0], ev[0])
            self.assertIn("· Mapeada como “Roteamento de tickets”", ev[1])
            self.assertIn("· Reformulada: “Roteamento ao IC certo”", ev[2])
            self.assertIn("Nota do dono: vai para o projeto de intake", ev[3])
            self.assertRegex(ev[4], r"Agrupada na análise: virou entregável PROJ-1\.\d+: .* do projeto PROJ-1: Projeto")
            self.assertFalse(any("→ em andamento" in ln for ln in ev))         # a promoção já diz isso
            self.assertEqual(len(ev), 5)
            self.assertEqual(onepager.fields(b, "OPP-0001")[1]["titulo"], "OPP-0001: Roteamento ao IC certo")

    def test_upgrade_adds_rows_without_touching_detail(self):
        """Doc escrito no template anterior: o `sync` não tenta escrever num intervalo que não existe; o `upgrade` põe a
        linha nova abaixo de Sugestão e o intervalo do título, e registra só o que escreveu."""
        with tempfile.TemporaryDirectory() as td:
            self._setup(td)
            self._linked(td)
            detail, plan = self._write(td, "d.md", "### Proposta\n- fila única\n"), Path(td) / "plan.json"
            self._ok(td, "oppdrive", "build", "OPP-0001", "--detail", str(detail), "--end", "2", "--out", str(plan))
            p = json.loads(plan.read_text())
            for k in ("evolucao", "titulo"):                                # simula um doc do template anterior
                p["fields"].pop(k)
            plan.write_text(json.dumps(p), "utf-8")
            self._ok(td, "oppdrive", "synced", "OPP-0001", "--plan", str(plan))
            self.assertEqual(self._status(td)["upgrade"], ["titulo", "evolucao"])
            self.assertIn("Resumo sem titulo, evolucao", self._ok(td, "oppdrive", "status", "--pending"))
            self._ok(td, "opportunity", "update", "OPP-0001", "--gain", "menos retrabalho", "--by", "owner")
            out = Path(td) / "sync.json"
            self._ok(td, "oppdrive", "sync", "OPP-0001", "--out", str(out))
            names = [r["replaceNamedRangeContent"]["namedRangeName"] for r in json.loads(out.read_text())["requests"]]
            self.assertEqual(names, ["brain:ganho", "brain:carimbo"])        # nada de intervalo que o doc não tem
            snap = self._write(td, "snap.md", "# OPP-0001: Título antigo do doc\n\n| **Problema** | triagem manual |\n")
            self._ok(td, "oppdrive", "sync", "OPP-0001", "--snapshot", str(snap), "--out", str(out))
            self.assertNotEqual(json.loads(out.read_text())["state"], "divergente")   # título nunca escrito pelo Brain
            cell = lambda at, text: {"startIndex": at, "endIndex": at + len(text) + 1, "content": [{"paragraph": {   # noqa: E731
                "elements": [{"startIndex": at + 1, "endIndex": at + len(text) + 1, "textRun": {"content": text + "\n"}}]}}]}
            row = lambda at, a, b: {"startIndex": at, "endIndex": at + len(a) + len(b) + 5,                         # noqa: E731
                                    "tableCells": [cell(at + 1, a), cell(at + 2 + len(a) + 1, b)]}
            r0 = row(60, "Problema", "triagem manual")
            r1 = row(r0["endIndex"], "Sugestão", "fila")
            r2 = row(r1["endIndex"], "Ganho esperado", "x")
            doc = {"documentId": DOC, "body": {"content": [
                {"startIndex": 1, "endIndex": 30, "paragraph": {"paragraphStyle": {"namedStyleType": "HEADING_1"},
                                                               "elements": [{"textRun": {"content": "x" * 28 + "\n"}}]}},
                {"startIndex": 40, "endIndex": 55, "table": {"rows": 2, "columns": 3, "tableRows": []}},
                {"startIndex": 59, "endIndex": r2["endIndex"] + 1, "table": {"rows": 3, "columns": 2, "tableRows": [r0, r1, r2]}}]}}
            dj = Path(td) / "doc.json"
            dj.write_text(json.dumps(doc), "utf-8")
            up = Path(td) / "up.json"
            self._ok(td, "oppdrive", "upgrade", "OPP-0001", "--doc-json", str(dj), "--out", str(up))
            u = json.loads(up.read_text())
            self.assertEqual(u["writes"], ["evolucao", "titulo"])
            reqs = u["requests"]
            self.assertEqual(reqs[0]["insertTableRow"]["tableCellLocation"]["rowIndex"], 1)    # abaixo de Sugestão
            self.assertEqual(reqs[1]["insertText"]["location"]["index"], r1["endIndex"] + 4)   # célula do valor
            self.assertEqual(reqs[3]["insertText"], {"location": {"index": r1["endIndex"] + 2}, "text": "Evolução da solução"})
            self.assertEqual(reqs[-2]["createNamedRange"], {"name": "brain:titulo", "range": {"startIndex": 1, "endIndex": 29}})
            self.assertEqual(reqs[-1]["replaceNamedRangeContent"]["text"], "OPP-0001: Roteamento de tickets")
            self.assertFalse(any("deleteContentRange" in r for r in reqs))   # o Detalhamento não se toca
            self.assertEqual(u["fields"]["ganho"], p["fields"]["ganho"])     # só registra o que escreveu
            self._ok(td, "oppdrive", "synced", "OPP-0001", "--plan", str(up))
            self.assertEqual(self._status(td)["upgrade"], [])
            self.assertIn("✓", self._ok(td, "validate"))

    def test_upgrade_links_the_opportunity_its_evolution_cites(self):
        """A nota do dono cita outra OPP com one-pager: a Evolução mostra `ID: Título`, o `upgrade` põe o link e o `sync`
        seguinte fica `ok` (antes acusava `links` com zero pedidos)."""
        with tempfile.TemporaryDirectory() as td:
            self._setup(td)
            self._linked(td)
            detail, plan = self._write(td, "d.md", "### Proposta\n- fila única\n"), Path(td) / "plan.json"
            self._ok(td, "oppdrive", "build", "OPP-0001", "--detail", str(detail), "--end", "2", "--out", str(plan))
            p = json.loads(plan.read_text())
            p["fields"].pop("evolucao")
            plan.write_text(json.dumps(p), "utf-8")
            self._ok(td, "oppdrive", "synced", "OPP-0001", "--plan", str(plan))
            self._ok(td, "opportunity", "add", "Fila única", "--area", "operacoes", "--by", "owner")
            self._ok(td, "oppdrive", "record", "OPP-0002", "--folder", OUTRA, "--parent", RAIZ)
            self._ok(td, "oppdrive", "record", "OPP-0002", "--onepager", "1DocDoisDocDois", "--parent", OUTRA)
            self._ok(td, "opportunity", "update", "OPP-0001", "--note", "Dono (08/12): junta com OPP-0002", "--by", "owner")
            ev = onepager.fields(_brain_of(td), "OPP-0001")[1]["evolucao"]
            self.assertIn("junta com OPP-0002: Fila única", ev)                       # ID: Título, como no resto do Resumo
            cell = lambda at, text: {"startIndex": at, "endIndex": at + len(text) + 1, "content": [{"paragraph": {   # noqa: E731
                "elements": [{"startIndex": at + 1, "endIndex": at + len(text) + 1, "textRun": {"content": text + "\n"}}]}}]}
            row = lambda at, a, b: {"startIndex": at, "endIndex": at + len(a) + len(b) + 5,                         # noqa: E731
                                    "tableCells": [cell(at + 1, a), cell(at + 2 + len(a) + 1, b)]}
            r0 = row(60, "Problema", "triagem manual")
            r1 = row(r0["endIndex"], "Sugestão", "fila")
            doc = {"documentId": DOC, "body": {"content": [
                {"startIndex": 40, "endIndex": 55, "table": {"rows": 2, "columns": 3, "tableRows": []}},
                {"startIndex": 59, "endIndex": r1["endIndex"] + 1, "table": {"rows": 2, "columns": 2, "tableRows": [r0, r1]}}]}}
            dj, up = Path(td) / "doc.json", Path(td) / "up.json"
            dj.write_text(json.dumps(doc), "utf-8")
            self._ok(td, "oppdrive", "upgrade", "OPP-0001", "--doc-json", str(dj), "--out", str(up))
            reqs = json.loads(up.read_text())["requests"]
            self.assertTrue(any("docs.google.com/document/d/1DocDoisDocDois" in json.dumps(r) for r in reqs))
            self._ok(td, "oppdrive", "synced", "OPP-0001", "--plan", str(up))
            self.assertEqual(json.loads(self._ok(td, "oppdrive", "sync", "OPP-0001", "--json"))["state"], "ok")

    def test_rename_follows_opportunity_title(self):
        with tempfile.TemporaryDirectory() as td:
            self._setup(td)
            self._linked(td)
            self.assertEqual(self._status(td)["rename"], [])
            self._ok(td, "opportunity", "update", "OPP-0001", "--title", "Roteamento automático", "--by", "owner")
            ren = self._status(td)["rename"]
            self.assertEqual([(i["kind"], i["fileId"], i["body"]) for i in ren],
                             [("pasta", PASTA, {"name": "OPP-0001: Roteamento automático"}),
                              ("one-pager", DOC, {"name": "One-pager — OPP-0001: Roteamento automático"})])
            self.assertIn("2 a renomear", self._ok(td, "oppdrive", "status", "--pending"))
            # headless só lista; nome que não é o do Brain e arquivo de fora: recusados
            r = self._run_env(td, {"BRAIN_AGENT": "1", "BRAIN_NIGHTLY": "1"}, "oppdrive", "renamed", "OPP-0001", "--file", PASTA)
            self.assertEqual(r.returncode, 4)
            self.assertEqual(self._run(td, "oppdrive", "renamed", "OPP-0001", "--file", PASTA, "--name", "outro").returncode, 4)
            self.assertEqual(self._run(td, "oppdrive", "renamed", "OPP-0001", "--file", OUTRA).returncode, 4)
            self._ok(td, "oppdrive", "renamed", "OPP-0001", "--file", PASTA)
            self._ok(td, "oppdrive", "renamed", "OPP-0001", "--file", DOC, "--name", "One-pager — OPP-0001: Roteamento automático")
            st = self._status(td)
            self.assertEqual((st["rename"], st["folder"], st["onepager"]), ([], PASTA, DOC))
            o = _brain_of(td).state.opportunities["OPP-0001"]
            self.assertEqual({d.kind: (d.title, d.watch) for d in o.docs},
                             {"pasta": ("OPP-0001: Roteamento automático", False),
                              "one-pager": ("One-pager — OPP-0001: Roteamento automático", True)})
            # depois do fecho, o [Done] fica na frente do nome novo
            self._ok(td, "opportunity", "status", "OPP-0001", "entregue", "--by", "owner")
            self._ok(td, "oppdrive", "close", "OPP-0001", "--approval", "ok")
            for f in (PASTA, DOC):
                self._ok(td, "oppdrive", "closed", "OPP-0001", "--file", f, "--action", "rename")
            self.assertEqual(self._status(td)["rename"], [])
            self._ok(td, "opportunity", "update", "OPP-0001", "--title", "Roteador", "--by", "owner")
            self.assertEqual([i["name"] for i in self._status(td)["rename"]],
                             ["[Done] OPP-0001: Roteador", "[Done] One-pager — OPP-0001: Roteador"])
            self.assertIn("✓", self._ok(td, "validate"))

    def test_door_tools_only_when_enabled(self):
        cfg = {"runner": {"allow": []}, "oppdrive": {"enabled": True, "root": RAIZ, "tools": TOOLS}}
        self.assertEqual(runner.door_allow(cfg), TOOLS)
        self.assertEqual(runner.door_allow({**cfg, "oppdrive": {**cfg["oppdrive"], "enabled": False}}), [])
        self.assertEqual(runner.door_allow({**cfg, "oppdrive": {**cfg["oppdrive"], "root": ""}}), [])



class OppDriveCloseTests(unittest.TestCase):
    """Fecho no Drive (gate por OPP): entregue → [Done] no nome; descartada → lixeira. Nunca no noturno nem pelo agente."""
    _run, _ok, _setup, _run_env = OppDriveTests._run, OppDriveTests._ok, OppDriveTests._setup, OppDriveTests._run_env

    def _with_docs(self, td):
        self._setup(td)
        self._ok(td, "oppdrive", "record", "OPP-0001", "--folder", PASTA, "--parent", RAIZ)
        self._ok(td, "oppdrive", "record", "OPP-0001", "--onepager", DOC, "--parent", PASTA)

    def test_close_refuses_open_opportunity(self):
        with tempfile.TemporaryDirectory() as td:
            self._with_docs(td)
            r = self._run(td, "oppdrive", "close", "OPP-0001")
            self.assertEqual(r.returncode, 4)
            self.assertIn("entregue", r.stderr)
            self.assertIn("nada a fechar", self._ok(td, "oppdrive", "close"))

    def test_close_rename_flow_for_delivered(self):
        with tempfile.TemporaryDirectory() as td:
            self._with_docs(td)
            self._ok(td, "opportunity", "status", "OPP-0001", "entregue", "--by", "owner")
            listed = json.loads(self._ok(td, "oppdrive", "close", "--json"))
            self.assertEqual([(r["id"], r["action"], r["approved"]) for r in listed], [("OPP-0001", "rename", False)])
            # sem --approval: mostra o plano e para no gate, nada gravado
            r = self._run(td, "oppdrive", "close", "OPP-0001")
            self.assertEqual(r.returncode, 4)
            self.assertIn("[Done] OPP-0001: Roteamento de tickets", r.stdout)
            self.assertIn("[Done] One-pager — OPP-0001: Roteamento de tickets", r.stdout)
            # o agente não registra antes do ok do dono
            self.assertEqual(self._run(td, "oppdrive", "closed", "OPP-0001", "--file", PASTA, "--action", "rename").returncode, 4)
            # aprovação que não é o ok literal: recusada
            self.assertEqual(self._run(td, "oppdrive", "close", "OPP-0001", "--approval", "talvez").returncode, 4)
            out = self._ok(td, "oppdrive", "close", "OPP-0001", "--approval", "ok")
            self.assertIn("2 item(ns)", out)
            self.assertIn('"name": "[Done] OPP-0001: Roteamento de tickets"', out)
            o = _brain_of(td).state.opportunities["OPP-0001"]
            self.assertEqual({d.kind: d.close_approved for d in o.docs}, {"pasta": "rename", "one-pager": "rename"})
            # ação errada, arquivo de fora e nome sem o prefixo: recusados
            self.assertEqual(self._run(td, "oppdrive", "closed", "OPP-0001", "--file", PASTA, "--action", "trash").returncode, 4)
            self.assertEqual(self._run(td, "oppdrive", "closed", "OPP-0001", "--file", OUTRA, "--action", "rename").returncode, 4)
            self.assertEqual(self._run(td, "oppdrive", "closed", "OPP-0001", "--file", PASTA, "--action", "rename",
                                       "--name", "OPP-0001 pronto").returncode, 4)
            self._ok(td, "oppdrive", "closed", "OPP-0001", "--file", PASTA, "--action", "rename")
            self._ok(td, "oppdrive", "closed", "OPP-0001", "--file", f"https://docs.google.com/document/d/{DOC}/edit",
                     "--action", "rename", "--name", "[Done] One-pager — OPP-0001: Roteamento")
            o = _brain_of(td).state.opportunities["OPP-0001"]
            self.assertEqual({d.kind: (d.closed, d.title) for d in o.docs if d.kind in ("pasta", "one-pager")},
                             {"pasta": ("rename", "[Done] OPP-0001: Roteamento de tickets"),
                              "one-pager": ("rename", "[Done] One-pager — OPP-0001: Roteamento")})
            self.assertIn("nada a fechar no Drive (já feito)", self._ok(td, "oppdrive", "close", "OPP-0001"))
            self.assertEqual(self._run(td, "oppdrive", "closed", "OPP-0001", "--file", PASTA, "--action", "rename").returncode, 4)
            # renomeado continua vigiado e com o Resumo sob o cérebro
            keys = [w["key"] for w in json.loads(self._ok(td, "watch", "list", "--json"))]
            self.assertIn("one-pager-opp-0001", keys)

    def test_close_trash_flow_for_discarded(self):
        with tempfile.TemporaryDirectory() as td:
            self._with_docs(td)
            self._ok(td, "opportunity", "status", "OPP-0001", "descartada", "--reason", "duplicada", "--by", "owner")
            plan = json.loads(self._run(td, "oppdrive", "close", "OPP-0001", "--json").stdout)
            self.assertEqual([(i["kind"], i["body"]) for i in plan["items"]], [("pasta", {"trashed": True})])
            self._ok(td, "oppdrive", "close", "OPP-0001", "--approval", "aprovo")
            out = self._ok(td, "oppdrive", "closed", "OPP-0001", "--file", PASTA, "--action", "trash")
            self.assertIn("na lixeira", out)
            self.assertIn("saiu do watch.toml", out)
            keys = [w["key"] for w in json.loads(self._ok(td, "watch", "list", "--json"))]
            self.assertNotIn("one-pager-opp-0001", keys)
            self.assertIn("nada a fechar", self._ok(td, "oppdrive", "close"))

    def test_close_needs_owner_present(self):
        with tempfile.TemporaryDirectory() as td:
            self._with_docs(td)
            self._ok(td, "opportunity", "status", "OPP-0001", "entregue", "--by", "owner")
            for env in ({"BRAIN_NIGHTLY": "1"}, {"BRAIN_AGENT": "1"}):
                r = self._run_env(td, env, "oppdrive", "close", "OPP-0001", "--approval", "ok")
                self.assertEqual(r.returncode, 4, env)
            self.assertFalse(any(d.close_approved for d in _brain_of(td).state.opportunities["OPP-0001"].docs))
            # aprovado de dia, o noturno também não executa o fecho
            self._ok(td, "oppdrive", "close", "OPP-0001", "--approval", "ok")
            r = self._run_env(td, {"BRAIN_NIGHTLY": "1"}, "oppdrive", "closed", "OPP-0001", "--file", PASTA, "--action", "rename")
            self.assertEqual(r.returncode, 4)
            self.assertIn("noturno", r.stderr)

    def test_close_tool_never_reaches_headless(self):
        from brainlib import runner
        upd = "mcp__exemplo_drive__update_file"
        cfg = {"oppdrive": {"enabled": True, "root": "1RaizRaizRaiz", "tools": ["mcp__exemplo_drive__create_file", upd],
                            "close_tools": [upd]}, "runner": {}, "tui": {}}
        self.assertNotIn(upd, runner.filtered_mcp_allow(cfg, include_tui=False))   # noturno e ações ⚡
        self.assertIn(upd, runner.disallowed_tools(cfg))
        self.assertIn("mcp__exemplo_drive__create_file", runner.filtered_mcp_allow(cfg, include_tui=False))
        self.assertIn(upd, runner.filtered_mcp_allow(cfg, include_tui=True))      # sessão interativa, dono presente
        cfg["oppdrive"]["enabled"] = False
        self.assertNotIn(upd, runner.filtered_mcp_allow(cfg, include_tui=True))

    def test_reopened_opportunity_blocks_close(self):
        with tempfile.TemporaryDirectory() as td:
            self._with_docs(td)
            self._ok(td, "opportunity", "status", "OPP-0001", "entregue", "--by", "owner")
            self._ok(td, "oppdrive", "close", "OPP-0001", "--approval", "ok")
            self._ok(td, "opportunity", "status", "OPP-0001", "validando", "--by", "owner")
            r = self._run(td, "oppdrive", "closed", "OPP-0001", "--file", PASTA, "--action", "rename")
            self.assertEqual(r.returncode, 4)
            # entregue de novo: o ok antigo não serve, o fecho pede outro
            self._ok(td, "opportunity", "status", "OPP-0001", "entregue", "--by", "owner")
            r = self._run(td, "oppdrive", "closed", "OPP-0001", "--file", PASTA, "--action", "rename")
            self.assertEqual(r.returncode, 4)
            self.assertIn("não aprovou", r.stderr)


if __name__ == "__main__":
    unittest.main()
