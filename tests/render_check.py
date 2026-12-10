"""Render every workbench view in QuickJS with a minimal DOM shim.

This is the closest we can get to a browser here (no node/chromium), and it
catches the failures that matter: a missing DATA field, a typo in a template,
a function that only breaks for one view.
"""
import json
import re
import sys
from pathlib import Path

import quickjs

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "workbench" / "index.html"

SHIM = r"""
var __els = {};
function __el(id) { if (!__els[id]) __els[id] = { id: id, innerHTML: "", textContent: "", hidden: false, dataset: {}, style: {}, value: "", checked: false,
  classList: { contains: function(){return false;}, add: function(){}, remove: function(){} },
  setAttribute: function(k,v){ this[k]=v; }, getAttribute: function(k){ return this[k]; },
  querySelector: function(){ return null; }, querySelectorAll: function(){ return []; },
  addEventListener: function(){}, appendChild: function(){}, closest: function(){ return null; }, focus: function(){}, scrollIntoView: function(){} }; return __els[id]; }
var document = {
  getElementById: function(id){ return __el(id); },
  querySelector: function(){ return null; },
  querySelectorAll: function(){ return []; },
  createElement: function(){ return __el("__new" + Math.random()); },
  addEventListener: function(){},
  body: { appendChild: function(){} },
  documentElement: { setAttribute: function(k,v){ this[k]=v; }, dataset: {} }
};
var window = {
  addEventListener: function(){}, matchMedia: function(){ return { matches: false }; },
  location: { hash: "", hostname: "127.0.0.1" },
  scrollY: 0, scrollTo: function(){}, setTimeout: function(f){ return 1; }, clearTimeout: function(){}
};
var localStorage = { getItem: function(){ return null; }, setItem: function(){}, removeItem: function(){} };
var navigator = { clipboard: null };
var location = window.location;
function fetch(){ return Promise.reject(new Error("offline")); }
function getSelection(){ return { removeAllRanges: function(){}, addRange: function(){} }; }
function alert(){} function confirm(){ return false; } function prompt(){ return ""; }
"""


def extract_script(page: str) -> str:
    body = page.split("<script>", 1)[1]
    return body.rsplit("</script>", 1)[0]


def render_all(data: dict) -> dict:
    ctx = quickjs.Context()
    script = extract_script(PAGE.read_text(encoding="utf-8"))
    test = (
        "\n;DATA = " + json.dumps(data, ensure_ascii=False) + ";\n"
        "var __out = {};\n"
        "for (var __k in RENDER) { try { var __h = RENDER[__k](); __out[__k] = { ok: true, len: __h.length, text: __h }; }"
        " catch (e) { __out[__k] = { ok: false, err: String(e && e.stack || e) }; } }\n"
        "JSON.stringify(__out);\n"
    )
    ctx.eval(SHIM + "\n" + script + test)
    return json.loads(ctx.eval("__out && JSON.stringify(__out)"))


def boot_shell(data: dict, modules: dict | None = None) -> dict:
    """Run boot() with the DOM shim: nav, wizard and the first screen."""
    import copy

    doc = copy.deepcopy(data)
    if modules is not None:
        doc.setdefault("config", {})["modules"] = modules
    ctx = quickjs.Context()
    script = extract_script(PAGE.read_text(encoding="utf-8"))
    code = (
        "\n;DATA = " + json.dumps(doc, ensure_ascii=False) + ";\n"
        "boot();\n"
        "JSON.stringify({ nav: __els['nav'] ? __els['nav'].innerHTML : '',"
        " title: __els['vtitle'] ? __els['vtitle'].textContent : '',"
        " wizardHidden: __els['wiz'] ? __els['wiz'].hidden : null,"
        " today: __els['v-today'] ? __els['v-today'].innerHTML.length : 0,"
        " errors: window.__errs || [] });"
    )
    ctx.eval(SHIM + "\n" + script + code)
    return json.loads(ctx.eval("JSON.stringify({ nav: __els['nav'] ? __els['nav'].innerHTML : '',"
                               " title: __els['vtitle'] ? __els['vtitle'].textContent : '',"
                               " wizardHidden: __els['wiz'] ? __els['wiz'].hidden : null,"
                               " today: __els['v-today'] ? __els['v-today'].innerHTML.length : 0,"
                               " errors: window.__errs || [] })"))


def main() -> int:
    data = json.loads((ROOT / "workbench" / "data.json").read_text(encoding="utf-8"))
    out = render_all(data)
    bad = {k: v for k, v in out.items() if not v["ok"]}
    for key, value in out.items():
        print(f"{key:10} {'OK ' if value['ok'] else 'ERR'} {value.get('len', 0):>7}  {value.get('err', '')[:120]}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
