import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import sync_from_upstream as sync  # noqa: E402

GOOD_PAGE = """<!doctype html><html><head><title>Workbench</title></head><body>
<section class="view" data-view="today"></section>
<button data-wb="save">save</button>
<script>
let DATA = {};
async function wbLoad(){ const r = await fetch("/api/data"); DATA = await r.json(); }
wbLoad();
</script></body></html>
"""


def make(tmp_path, text, name="workbench/index.html"):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return tmp_path


def test_clean_upstream_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setenv("PII_BLOCKLIST", "hidden-brand")
    src = make(tmp_path / "up", GOOD_PAGE)
    out = sync.evaluate(src)
    assert out["ok"] is True, out
    assert out["reason"] == "ready"


def test_embedded_data_blob_is_stripped(tmp_path):
    page = GOOD_PAGE.replace("let DATA = {};", "const DATA = {\"episodes\": {\"active\": \"EP1\"}};")
    src = make(tmp_path / "up", page)
    out = sync.evaluate(src)
    assert out["ok"] is True
    assert "const DATA = {" not in out["candidate"]
    assert "let DATA = {}" in out["candidate"]
    assert out["stripped"] is True


def test_pii_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("PII_BLOCKLIST", "hidden-brand")
    src = make(tmp_path / "up", GOOD_PAGE.replace("<title>Workbench</title>", "<title>hidden-brand</title>"))
    out = sync.evaluate(src)
    assert out["ok"] is False
    assert out["reason"] == "pii"


def test_contract_missing_is_refused(tmp_path):
    page = GOOD_PAGE.replace('data-wb="save"', 'data-save="1"')
    src = make(tmp_path / "up", page)
    out = sync.evaluate(src)
    assert out["ok"] is False
    assert out["reason"] == "missing-hooks"
    assert "data-wb=" in out["missing"]


def test_missing_page(tmp_path):
    out = sync.evaluate(tmp_path / "nope")
    assert out["ok"] is False and out["reason"] == "missing-page"


def test_cli_check_mode_does_not_write(tmp_path):
    src = make(tmp_path / "up", GOOD_PAGE)
    target = ROOT / "workbench" / "index.html"
    before = target.read_text(encoding="utf-8")
    res = subprocess.run(
        [sys.executable, "scripts/sync_from_upstream.py", "--from", str(src), "--check"],
        cwd=str(ROOT), capture_output=True, text=True,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert "확인만 했습니다" in res.stdout or "바뀐 것이 없습니다" in res.stdout
    assert target.read_text(encoding="utf-8") == before
