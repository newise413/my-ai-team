#!/usr/bin/env python3
"""Bring generic improvements from an upstream workbench into this template.

The upstream page is the same UI with a private data blob and private copy.
This script is deliberately conservative:

1. it removes the embedded ``const DATA = {...};`` line (data comes from the API)
2. it requires the generic hook contract (``wbLoad``, ``/api/data``, ``data-wb=``)
3. it refuses if any blocked word or generic personal pattern is found
4. ``--apply`` writes the file, then runs the privacy scan and the UI tests —
   and restores the previous file if either fails

Usage:
    python3 scripts/sync_from_upstream.py --from ../private-workbench --check
    python3 scripts/sync_from_upstream.py --from ../private-workbench --apply
    python3 scripts/sync_from_upstream.py --from ../private-workbench --apply --open-pr
"""
from __future__ import annotations

import argparse
import difflib
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "workbench" / "index.html"
HOOKS = ("wbLoad", "/api/data", "data-wb=", 'data-view=')


def _load_checker():
    sys.path.insert(0, str(ROOT / "scripts"))
    import check_pii  # type: ignore

    return check_pii


def find_page(source: Path) -> Path | None:
    if source.is_file():
        return source
    for candidate in (source / "workbench" / "index.html", source / "index.html"):
        if candidate.is_file():
            return candidate
    return None


def normalize(text: str) -> tuple[str, bool]:
    """Strip the embedded DATA blob; return (text, changed)."""
    lines = text.split("\n")
    changed = False
    for i, line in enumerate(lines):
        if re.match(r"^\s*(const|let)\s+DATA\s*=\s*\{", line):
            lines[i] = "let DATA = {}; // /api/data 또는 data.json 에서 채웁니다"
            changed = True
            break
    return "\n".join(lines), changed


def contract_ok(text: str) -> list[str]:
    return [hook for hook in HOOKS if hook not in text]


def pii_hits(text: str) -> list[str]:
    checker = _load_checker()
    hits = []
    low = text.lower()
    for word in checker.blocklist():
        if word.lower() in low:
            hits.append(f"blocked word ({len(word)} chars)")
    for pattern, label in checker.PATTERNS:
        if pattern.search(text):
            hits.append(label)
    return hits


def evaluate(source: Path) -> dict:
    """Check an upstream page without touching the repo (used by tests)."""
    page = find_page(source)
    if not page:
        return {"ok": False, "reason": "missing-page"}
    raw = page.read_text(encoding="utf-8", errors="ignore")
    candidate, stripped = normalize(raw)
    missing = contract_ok(candidate)
    if missing:
        return {"ok": False, "reason": "missing-hooks", "missing": missing, "candidate": candidate}
    hits = pii_hits(candidate)
    if hits:
        return {"ok": False, "reason": "pii", "hits": sorted(set(hits)), "candidate": candidate}
    return {"ok": True, "reason": "ready", "candidate": candidate, "stripped": stripped}


def summary(old: str, new: str) -> str:
    diff = list(difflib.unified_diff(old.split("\n"), new.split("\n"), lineterm="", n=0))
    added = sum(1 for line in diff if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in diff if line.startswith("-") and not line.startswith("---"))
    return f"+{added} / -{removed} lines"


def run(cmd: list[str]) -> tuple[int, str]:
    try:
        res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=300)
    except Exception as exc:  # noqa: BLE001
        return 1, str(exc)
    return res.returncode, (res.stdout or "") + (res.stderr or "")


def apply_page(candidate: str, yes: bool) -> int:
    backup = TARGET.with_suffix(".html.bak")
    shutil.copy2(TARGET, backup)
    TARGET.write_text(candidate, encoding="utf-8")
    for cmd in ([sys.executable, "scripts/check_pii.py"], [sys.executable, "-m", "pytest", "-q", "tests/test_ui.py"]):
        code, out = run(cmd)
        if code != 0:
            shutil.copy2(backup, TARGET)
            print(f"거부 — {cmd[-1]} 실패. 이전 파일로 되돌렸습니다.")
            print(out[-1500:])
            return 1
    backup.unlink(missing_ok=True)
    print("적용 완료 — 개인정보 검사와 UI 테스트를 통과했습니다.")
    if yes:
        branch = "sync/upstream-" + datetime.now().strftime("%Y%m%d")
        for cmd in (["git", "checkout", "-b", branch], ["git", "add", "workbench/index.html"],
                    ["git", "commit", "-m", "sync: upstream workbench improvements"],
                    ["git", "push", "-u", "origin", branch],
                    ["gh", "pr", "create", "--fill", "--title", "sync: upstream workbench improvements"]):
            code, out = run(cmd)
            print(f"$ {' '.join(cmd)} → {code}")
            if code != 0:
                print(out[-800:])
                return code
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="source", required=True, help="upstream repo or index.html path")
    parser.add_argument("--check", action="store_true", help="only report (default)")
    parser.add_argument("--apply", action="store_true", help="write the file after checks")
    parser.add_argument("--open-pr", action="store_true", help="commit, push and open a PR")
    args = parser.parse_args()

    source = Path(args.source).expanduser()
    page = find_page(source)
    if not page:
        print(f"업스트림에서 workbench/index.html 을 찾지 못했습니다: {source}")
        return 2

    raw = page.read_text(encoding="utf-8", errors="ignore")
    candidate, stripped = normalize(raw)
    current = TARGET.read_text(encoding="utf-8")

    print(f"upstream: {page} ({len(raw):,} bytes)")
    print(f"데이터 블롭 제거: {'예' if stripped else '아니오(이미 범용)'}")
    missing = contract_ok(candidate)
    if missing:
        print(f"거부 — 범용 훅이 없습니다: {', '.join(missing)}")
        print("이 페이지는 이 템플릿의 계약(wbLoad, /api/data, data-wb=, data-view=)을 따르지 않아")
        print("자동 병합할 수 없습니다. 범용 훅을 먼저 업스트림에 넣어 주세요.")
        return 1
    hits = pii_hits(candidate)
    if hits:
        print(f"거부 — 개인정보 의심 {len(hits)}건: {', '.join(sorted(set(hits)))}")
        print("업스트림에서 해당 내용을 지우거나, 이 템플릿 쪽에서 수동으로 반영하세요.")
        return 1
    if candidate == current:
        print("바뀐 것이 없습니다.")
        return 0

    print(f"변경: {summary(current, candidate)}")
    if not args.apply:
        print("확인만 했습니다. 적용하려면 --apply.")
        return 0
    return apply_page(candidate, args.open_pr)


if __name__ == "__main__":
    sys.exit(main())
