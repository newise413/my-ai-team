#!/usr/bin/env python3
"""Build the static site for GitHub Pages.

Outputs ``_site/index.html`` + ``_site/data.json`` + ``_site/config.json``.
The page is read-only there: it can show the board and bridge but answers need
the local server (no token ever goes to the browser).
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server.board import BoardService  # noqa: E402
from server.config import WorkbenchConfig  # noqa: E402
from server.github import GitHub  # noqa: E402
from server.jobs import JobStore  # noqa: E402
from server.workbench import build_data  # noqa: E402


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_site"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)

    config = WorkbenchConfig.load()
    # Build in a throwaway data dir so the demo bridge is deterministic.
    build_dir = out / "_build"
    build_dir.mkdir(parents=True, exist_ok=True)
    build_config = WorkbenchConfig.load(data_dir=build_dir, env=dict(config.env))
    store = JobStore(build_dir, build_config)
    service = BoardService(build_config, store, GitHub(token="", use_gh=False))
    if service.mode == "demo":
        service.seed_demo()
        from server.app import _seed_demo_jobs

        _seed_demo_jobs(store)
    data = build_data(build_config, service, store)
    public = build_config.public()
    # never ship tokens or local absolute paths
    public.pop("features", None)

    shutil.copy2(ROOT / "workbench" / "index.html", out / "index.html")
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "config.json").write_text(json.dumps(public, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    shutil.rmtree(build_dir, ignore_errors=True)
    print(f"built {out} · mode={data.get('mode')} · bridge={len(data['bridge']['items'])} · campaigns={len(data['campaigns'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
