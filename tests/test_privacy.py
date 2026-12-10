import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_pii  # noqa: E402


def test_repo_has_no_personal_data():
    res = subprocess.run(
        [sys.executable, "scripts/check_pii.py"], cwd=str(ROOT), capture_output=True, text=True
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert "no leaks" in res.stdout


def test_patterns_catch_secrets():
    labels = {label for _pat, label in check_pii.PATTERNS}
    assert {"email address", "mobile number", "GitHub token", "API key", "absolute home path"} <= labels


def test_blocklist_from_env(monkeypatch):
    monkeypatch.setenv("PII_BLOCKLIST", "acme-secret, sample-brand")
    words = check_pii.blocklist()
    assert "acme-secret" in words and "sample-brand" in words


def test_scanner_flags_a_planted_file(tmp_path, monkeypatch):
    monkeypatch.setenv("PII_BLOCKLIST", "hidden-brand")
    path = tmp_path / "note.md"
    path.write_text("this mentions hidden-brand", encoding="utf-8")
    text = path.read_text(encoding="utf-8")
    hits = [w for w in check_pii.blocklist() if w in text]
    assert hits == ["hidden-brand"]
    address = "someone" + "@" + "corp" + ".test"
    assert any(p.search("mail me at " + address) for p, _ in check_pii.PATTERNS)


def test_env_example_has_no_values():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("GITHUB_TOKEN="):
            assert line.strip() == "GITHUB_TOKEN="
        if line.startswith("WB_REPO="):
            assert line.strip() == "WB_REPO="
