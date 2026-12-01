"""CSP do painel (#219): hash no script-src e ids escapados no HTML."""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from brainlib.panelcsp import executable_script, meta_policy, script_hash, script_src_of  # noqa: E402


class PanelCspTests(unittest.TestCase):
    def test_um_byte_muda_o_hash_e_o_meta_nao_tem_unsafe_inline(self):
        html = (ROOT / "brainlib/assets/dashboard.html").read_text(encoding="utf-8")
        script = executable_script(html)
        digest = script_hash(script)
        src = script_src_of(meta_policy(html))
        self.assertIn(digest, src)
        self.assertNotIn("unsafe-inline", src)
        flipped = script[:40] + ("A" if script[40] != "A" else "B") + script[41:]
        self.assertNotEqual(script_hash(flipped), digest)
        self.assertNotIn(script_hash(flipped), src)

    @unittest.skipUnless(shutil.which("node"), "node ausente")
    def test_views_escapam_id_malicioso(self):
        script = r"""
const fs = require("fs");
const vm = require("vm");
const core = fs.readFileSync(process.argv[2], "utf8");
const els = new Map();
function make(id) {
  return { id, textContent: id === "data" ? "{}" : "", value: "", hidden: false, title: "", innerHTML: "",
    classList: { add(){}, remove(){}, toggle(){}, contains(){return false;} }, dataset: {}, style: {},
    addEventListener(){}, removeEventListener(){}, querySelector(){return null;}, querySelectorAll(){return [];},
    setAttribute(){}, appendChild(c){return c;}, prepend(){}, insertBefore(n){return n;}, remove(){}, focus(){} };
}
["data","view","ownername","avatar","theme","q","verbadge","freshbadge","toast"].forEach(id => els.set(id, make(id)));
const sandbox = {
  console, Date, setTimeout(){return 1;}, clearTimeout(){},
  encodeURIComponent, decodeURIComponent, URLSearchParams,
  matchMedia(){ return { matches: false, addEventListener(){} }; },
  navigator: { platform: "Mac", userAgent: "node" },
  location: { protocol: "file:", hostname: "", pathname: "/x.html", search: "", hash: "#home", href: "" },
  history: { replaceState(){}, pushState(){} },
  localStorage: { getItem(){return null}, setItem(){}, removeItem(){} },
  sessionStorage: { getItem(){return null}, setItem(){}, removeItem(){} },
  document: {
    documentElement: { dataset: {} }, body: make("body"), activeElement: { tagName: "BODY" },
    getElementById(id){ return els.get(id) || null; },
    querySelector(sel){ return sel && sel[0]==="#" ? (els.get(sel.slice(1)) || null) : null; },
    querySelectorAll(){ return []; }, addEventListener(){}, createElement(){ return make(""); }
  },
  addEventListener(){}, scrollTo(){}
};
sandbox.window = sandbox;
vm.createContext(sandbox);
vm.runInContext(core, sandbox, { filename: "core.js" });
const evil = 'x"><img src=x onerror=alert(1)>';
const B = sandbox.BRAIN;
const action = { id: evil, title: "t", owner: "eu", owner_name: "Dona", list: "mine", open: true, status: evil,
  blocked_by: [], unblocks: [], people: [], files: [], history: [], source: "", source_label: "", prov: "declarado",
  project: "", how: "x", overdue_days: 0, parked: false, due: "", effort_min: 0, closed: null };
const decision = { id: evil, title: "t", date: "2026-10-01", decided_by: [], decided_by_names: ["Dona"],
  context: "c", rationale: "", source: "", source_label: "s", prov: "declarado", files: [], project: "", status: "ativa" };
const msg = { id: evil, status: "rascunho", to_name: "marina-demo", text: "oi", ref: "", why: "", files: [], link: "" };
const fb = { id: evil, kind: "bug", title: "t", status: "pendente", text: "", body: "", added_by: "owner" };
const model = { actions: [action], decisions: [decision], outbox: [msg], feedback: [fb],
  health: [{ level: evil, title: "saude", detail: "d" }], owner: { id: "eu", name: "Dona" }, today: "2026-10-10",
  people: [{ id: "eu", name: "Dona", aliases: [] }] };
if (!B.refresh(model)) { console.error("refresh"); process.exit(2); }
const blob = [B.aL(evil), B.dL(evil), B.V.outbox(new URLSearchParams()), B.V.feedback(new URLSearchParams()),
  B.V.health(), B.V.action(new URLSearchParams(), evil), B.V.decision(new URLSearchParams(), evil),
  B.V.search(new URLSearchParams("q=img"))].join("\n");
if (blob.includes("<img") || blob.includes("<script")) { console.error(blob.slice(0, 400)); process.exit(3); }
console.log("ok");
"""
        with tempfile.TemporaryDirectory() as td:
            js = Path(td) / "xss.js"
            js.write_text(script, encoding="utf-8")
            proc = subprocess.run(
                ["node", str(js), str(ROOT / "brainlib/assets/src/core.js")],
                capture_output=True, text=True, timeout=30,
            )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("ok", proc.stdout)


if __name__ == "__main__":
    unittest.main()
