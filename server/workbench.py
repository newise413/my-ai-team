"""Assemble the DATA object the ported workbench page expects.

The page is the original workbench UI with its embedded data removed. This
module gives it the same shape from three places:

* ``workbench/data.json`` — fictional sample (episodes, plans, refs, radar)
* the bridge (GitHub or a local checkout) — live requests and answers
* the config — brand, roles, engines, agents, workflows, routines

The page never sees a token; it only gets shaped data.
"""

from __future__ import annotations

import copy
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .board import BoardService
from .config import WorkbenchConfig
from .jobs import JobStore, RoutineRunner
from .radar import RadarStore, state as radar_state

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_FILE = ROOT / "workbench" / "data.json"
CAMPAIGN_FILE = ROOT / "workbench" / "campaigns.json"


def _read(path: Path) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_kst() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sample_data(preset: str) -> Dict[str, Any]:
    base = _read(SAMPLE_FILE)
    if not base:
        base = {"episodes": {"active": "EP1", "episodes": []}, "plans": {}, "refs": {}, "voice": {}, "bridge": {"items": []}}
    if preset in ("product", "consulting"):
        base = _reshape_for_preset(copy.deepcopy(base), preset)
    return base


def _reshape_for_preset(doc: Dict[str, Any], preset: str) -> Dict[str, Any]:
    """Light rename so the sample reads like the chosen job, not a channel."""
    if preset == "product":
        stages = [
            {"key": "plan", "name": "스펙", "who": "●"},
            {"key": "shoot", "name": "구현", "who": "○"},
            {"key": "log", "name": "테스트", "who": "○"},
            {"key": "structure", "name": "리뷰", "who": "●"},
            {"key": "roughcut", "name": "QA", "who": "○"},
            {"key": "visual", "name": "문서", "who": "○"},
            {"key": "qa", "name": "릴리스 준비", "who": "○"},
            {"key": "review", "name": "오너 최종", "who": "●"},
            {"key": "upload", "name": "릴리스", "who": "●"},
            {"key": "measure", "name": "측정", "who": "●"},
        ]
        names = ["v1.4 설정 화면", "온보딩 지표 수집", "검색 개선 실험"]
    elif preset == "consulting":
        stages = [
            {"key": "plan", "name": "진단", "who": "●"},
            {"key": "shoot", "name": "인터뷰", "who": "●"},
            {"key": "log", "name": "정리", "who": "○"},
            {"key": "structure", "name": "제안", "who": "○"},
            {"key": "roughcut", "name": "초안", "who": "●"},
            {"key": "visual", "name": "산출물", "who": "○"},
            {"key": "qa", "name": "검토", "who": "○"},
            {"key": "review", "name": "오너 최종", "who": "●"},
            {"key": "upload", "name": "전달", "who": "●"},
            {"key": "measure", "name": "회고", "who": "●"},
        ]
        names = ["A사 자동화 진단", "B사 리포트", "C사 파일럿 제안"]
    else:
        return doc
    doc["stages"] = stages
    for ep, name in zip(doc.get("episodes", {}).get("episodes", []), names):
        ep["title"] = name
    return doc


def _bridge_item(task: Dict[str, Any]) -> Dict[str, Any]:
    answer = (task.get("answer") or "").strip()
    body = task.get("question") or ""
    if task.get("options"):
        body += "\n\n## 선택지\n" + "\n".join(f"- {o}" for o in task["options"])
    return {
        "id": task["id"],
        "box": "owner" if task.get("to") == "owner" else "lead",
        "from": task.get("from") or "lead",
        "to": task.get("to") or "owner",
        "kind": task.get("kind") or "question",
        "ep": task.get("project") or "-",
        "status": task.get("status") or "open",
        "title": task.get("title") or task["id"],
        "sent": task.get("created") or "",
        "done": (task.get("answeredAt") or "")[:10],
        "result": answer.splitlines()[0][:200] if answer else "",
        "path": task.get("path") or "",
        "body": body,
        "confirm": task.get("confirm") or {},
        "links": task.get("links") or [],
    }


def load_campaigns(config: WorkbenchConfig) -> List[Dict[str, Any]]:
    """Campaigns live in the repo; check state is kept in the data dir."""
    shipped = _read(CAMPAIGN_FILE).get("campaigns") or []
    stored_path = Path(config.data_dir) / "campaigns.json"
    stored = _read(stored_path).get("campaigns")
    if isinstance(stored, list) and stored:
        return stored
    if shipped:
        stored_path.parent.mkdir(parents=True, exist_ok=True)
        stored_path.write_text(json.dumps({"campaigns": shipped}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return shipped


def save_campaigns(config: WorkbenchConfig, campaigns: List[Dict[str, Any]]) -> None:
    path = Path(config.data_dir) / "campaigns.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"campaigns": campaigns}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def toggle_campaign(config: WorkbenchConfig, campaign_id: str, index: int) -> Dict[str, Any]:
    campaigns = load_campaigns(config)
    for camp in campaigns:
        if camp.get("id") != campaign_id:
            continue
        items = camp.get("checklist") or []
        if index < 0 or index >= len(items):
            raise ValueError("없는 항목입니다.")
        items[index]["done"] = not items[index].get("done")
        done = sum(1 for it in items if it.get("done"))
        for stage in camp.get("stages") or []:
            group = stage.get("name")
            members = [it for it in items if it.get("group") == group]
            if members:
                stage["done"] = all(it.get("done") for it in members)
        save_campaigns(config, campaigns)
        return {"ok": True, "campaign": camp, "done": done, "total": len(items)}
    raise ValueError("없는 캠페인입니다.")


def ops_snapshot(config: WorkbenchConfig, service: BoardService, store: JobStore) -> Dict[str, Any]:
    jobs = store.list(limit=60)
    counts = {
        "queued": len([j for j in jobs if j["state"] == "queued"]),
        "running": len([j for j in jobs if j["state"] == "running"]),
        "done": len([j for j in jobs if j["state"] == "done"]),
        "failed": len([j for j in jobs if j["state"] == "failed"]),
    }
    beat = None
    try:
        beat = (Path(config.data_dir) / "worker.json").read_text(encoding="utf-8").strip()
    except OSError:
        beat = None
    agents = []
    for agent in config.agents():
        engine = config.engines.get(agent["model"])
        agents.append({**agent, "installed": bool(engine and engine.available())})
    open_tasks = [t for t in service.tasks() if t["status"] == "open"]
    return {
        "mode": service.mode,
        "worker": {"lastBeat": beat},
        "jobs": counts,
        "recent": jobs[:8],
        "agents": agents,
        "bridge": {
            "mode": service.mode,
            "repo": config.repo_slug,
            "open": len(open_tasks),
        },
    }


def radar_live(config: WorkbenchConfig, sample: Optional[Dict[str, Any]] = None, store: Optional[RadarStore] = None) -> Dict[str, Any]:
    """Live radar keywords/items for the board, or the shipped sample on a fresh install."""
    try:
        doc = radar_state(store or RadarStore(config.data_dir))
    except Exception:  # noqa: BLE001 - a broken store must not break the whole board
        doc = {}
    if doc.get("keywords") or doc.get("items"):
        return doc
    if sample:
        out = dict(sample)
        out.setdefault("ok", True)
        out["sample"] = True
        out.setdefault("summary", {})
        out.setdefault("keywords", [])
        out.setdefault("items", [])
        out.setdefault("updated", None)
        return out
    return doc or {"ok": True, "keywords": [], "items": [], "summary": {}, "sample": True}


def build_data(config: WorkbenchConfig, service: BoardService, store: JobStore, radar_store: Optional[RadarStore] = None) -> Dict[str, Any]:
    doc = sample_data(config.preset_key)
    public = config.public()
    tasks = service.tasks()
    items = [_bridge_item(t) for t in tasks]
    # keep demo items when there is no bridge yet, so the first paint is alive
    if not items and service.mode == "demo":
        items = (doc.get("bridge") or {}).get("items") or []
    doc["bridge"] = {"items": items, "patched": _iso_kst()}
    doc["confirm"] = []
    doc["brand"] = public["brand"]
    doc["roles"] = public["roles"]
    doc["mode"] = service.mode
    doc["built"] = _iso_kst()
    doc["config"] = public
    doc["routines"] = RoutineRunner(store, config).describe()
    doc["ops"] = ops_snapshot(config, service, store)
    doc["campaigns"] = load_campaigns(config)
    doc["radar_live"] = radar_live(config, doc.get("radar_live") or {}, radar_store)
    doc["projects"] = public.get("projects") or doc.get("projects") or []
    return doc
