#!/usr/bin/env python3
"""Fail if anything that identifies a person, company or account leaks in.

The blocklist is intentionally **not** stored in this public repository.
Put private names in ``config/pii_blocklist.local.txt`` (gitignored) or in the
``PII_BLOCKLIST`` environment variable (comma separated). Generic patterns
(emails, phone numbers, tokens, home paths) always run.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", ".venv", "data", "_site", "__pycache__", ".pytest_cache", "node_modules", "tool-results"}
SKIP_FILES = {"check_pii.py", "pii_blocklist.local.txt"}

PATTERNS = [
    (re.compile(r"\b[\w.+-]+@(?!example\.com|example\.org|github\.com|users\.noreply\.github\.com)[\w-]+\.[a-z]{2,}\b", re.I), "email address"),
    (re.compile(r"\b01[016789][-\s]?\d{3,4}[-\s]?\d{4}\b"), "mobile number"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"), "GitHub token"),
    (re.compile(r"\bsk-[A-Za-z0-9]{20,}"), "API key"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"), "Slack token"),
    (re.compile(r"/Users/[A-Za-z0-9._-]+"), "absolute home path"),
]
TEXT_SUFFIXES = {".py", ".md", ".html", ".js", ".json", ".yml", ".yaml", ".sh", ".ps1", ".txt", ".example", ""}


def blocklist() -> list[str]:
    words = [w.strip() for w in os.environ.get("PII_BLOCKLIST", "").split(",") if w.strip()]
    local = ROOT / "config" / "pii_blocklist.local.txt"
    if local.is_file():
        for line in local.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                words.append(line)
    return words


def iter_files():
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name in SKIP_FILES:
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES and path.name not in (".env.example", ".gitignore"):
            continue
        yield path


def scan() -> list[tuple[str, int, str]]:
    words = blocklist()
    problems = []
    for path in iter_files():
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        low = text.lower()
        for word in words:
            needle = word.lower()
            start = 0
            while True:
                idx = low.find(needle, start)
                if idx < 0:
                    break
                start = idx + len(needle)
                problems.append((str(path.relative_to(ROOT)), text.count("\n", 0, idx) + 1, f"blocked word ({len(word)} chars)"))
        for pattern, label in PATTERNS:
            for match in pattern.finditer(text):
                problems.append((str(path.relative_to(ROOT)), text.count("\n", 0, match.start()) + 1, label))
    seen, unique = set(), []
    for item in problems:
        if item in seen:
            continue
        seen.add(item)
        unique.append(item)
    return unique


def main() -> int:
    problems = scan()
    for path, line, label in problems[:80]:
        print(f"{path}:{line}: {label}")
    if problems:
        print(f"\n{len(problems)} problem(s). Rename or remove them before publishing.")
        return 1
    words = blocklist()
    print(f"OK · {len(list(iter_files()))} files · {len(words)} blocked words · no leaks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
