"""Flask app and CLI for AI Workbench.

    python -m server serve            # http://127.0.0.1:8787
    python -m server worker --once    # execute everything queued
    python -m server routine --once   # turn due routines into jobs
    python -m server board --json     # print the board

The HTTP API is small and intentionally boring; the same data shapes feed the
web board, so a static GitHub Pages build can ship ``board.json`` instead.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from flask import Flask, jsonify, request, send_from_directory

from .board import BoardService
from .config import ConfigError, WorkbenchConfig
from .github import GitHub, GitHubError
from .jobs import JobError, JobRunner, JobStore, RoutineRunner
from . import radar
from .workbench import build_data, load_campaigns, toggle_campaign, ops_snapshot

VERSION = "1.0.0"
START = time.time()


def create_app(config: Optional[WorkbenchConfig] = None, github: Optional[GitHub] = None) -> Flask:
    config = config or WorkbenchConfig.load()
    store = JobStore(config.data_dir, config)
    if github is None:
        github = GitHub(token=config.github_token)
    service = BoardService(config, store, github)
    radar_store = radar.RadarStore(config.data_dir)
    if service.mode == "demo":
        service.seed_demo()
        _seed_demo_jobs(store, github_available=github.available)

    app = Flask(__name__, static_folder=None)
    app.config["JSON_SORT_KEYS"] = False
    app.config["MAX_CONTENT_LENGTH"] = 512 * 1024
    app.config["WB"] = {"config": config, "store": store, "github": github, "service": service, "radar": radar_store}

    # ------------------------------------------------------------- static UI
    @app.get("/")
    def index():
        return send_from_directory(str(_ui_dir()), "index.html")

    @app.get("/<path:filename>")
    def assets(filename: str):
        target = _ui_dir() / filename
        if target.is_file():
            return send_from_directory(str(_ui_dir()), filename)
        return jsonify(ok=False, error="not found"), 404

    # ------------------------------------------------------------- meta
    @app.get("/api/health")
    def health():
        return jsonify(
            ok=True,
            version=VERSION,
            mode=service.mode,
            uptimeSec=round(time.time() - START, 1),
            now=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

    @app.get("/api/config")
    def get_config():
        doc = config.public()
        doc["mode"] = service.mode
        doc["version"] = VERSION
        return jsonify(doc)

    @app.route("/api/config", methods=["PUT", "POST"])
    def put_config():
        payload = request.get_json(silent=True) or {}
        try:
            updated = config.update(payload)
        except ConfigError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        updated["mode"] = service.mode
        return jsonify(updated)

    @app.get("/api/data")
    def data():
        return jsonify(build_data(config, service, store, radar_store))

    @app.get("/api/status")
    def status():
        return jsonify(ok=True, **ops_snapshot(config, service, store))

    @app.get("/api/campaigns")
    def campaigns():
        return jsonify(ok=True, campaigns=load_campaigns(config))

    @app.post("/api/campaigns/<campaign_id>/toggle")
    def campaign_toggle(campaign_id: str):
        payload = request.get_json(silent=True) or {}
        try:
            index = int(payload.get("index", -1))
            return jsonify(toggle_campaign(config, campaign_id, index))
        except (ValueError, TypeError) as exc:
            return jsonify(ok=False, error=str(exc)), 400

    # -------------------------------------------------------- topic radar
    @app.get("/api/radar")
    def radar_view():
        return jsonify(radar.state(radar_store))

    @app.post("/api/radar/keywords")
    def radar_keywords():
        payload = request.get_json(silent=True) or {}
        try:
            return jsonify(radar.update_keywords(radar_store, payload))
        except radar.RadarError as exc:
            return jsonify(ok=False, error=str(exc)), 400

    @app.post("/api/radar/collect")
    def radar_collect():
        payload = request.get_json(silent=True) or {}
        words = payload.get("keywords")
        if isinstance(words, str):
            words = [w for w in words.split(",") if w.strip()]
        try:
            return jsonify(
                radar.collect(
                    radar_store,
                    keywords=words if isinstance(words, list) else None,
                    limit=payload.get("limit") or radar.DEFAULT_LIMIT,
                    refresh=bool(payload.get("refresh")),
                )
            )
        except radar.RadarError as exc:
            return jsonify(ok=False, error=str(exc)), 400

    @app.post("/api/radar/pick")
    def radar_pick():
        payload = request.get_json(silent=True) or {}
        try:
            return jsonify(radar.mark_picked(radar_store, str(payload.get("id") or ""), bool(payload.get("plan", True))))
        except radar.RadarError as exc:
            return jsonify(ok=False, error=str(exc)), 400

    @app.get("/api/presets")
    def presets():
        out = []
        for key, preset in config.presets.items():
            out.append(
                {
                    "key": key,
                    "label": preset.get("label") or key,
                    "hint": preset.get("hint") or "",
                    "roles": preset.get("roles") or {},
                    "stages": preset.get("stages") or [],
                    "gates": preset.get("gates") or [],
                    "sampleRequests": len(preset.get("requests") or []),
                }
            )
        return jsonify(ok=True, presets=out, current=config.preset_key)

    # ------------------------------------------------------------- board
    @app.get("/api/board")
    def board():
        refresh = request.args.get("refresh") in ("1", "true", "yes")
        doc = service.board(refresh=refresh)
        doc["config"] = {
            "brand": config.public()["brand"],
            "roles": config.roles,
            "labels": config.public()["labels"],
            "preset": config.preset_key,
        }
        return jsonify(doc)

    @app.post("/api/answer")
    def answer():
        payload = request.get_json(silent=True) or {}
        try:
            return jsonify(service.answer(payload))
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        except GitHubError as exc:
            return jsonify(ok=False, error=f"GitHub 쓰기 실패: {exc}"), 502

    @app.post("/api/requests")
    def create_request():
        payload = request.get_json(silent=True) or {}
        try:
            return jsonify(service.create_request(payload))
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        except GitHubError as exc:
            return jsonify(ok=False, error=f"GitHub 쓰기 실패: {exc}"), 502

    # ------------------------------------------------------------- github
    @app.get("/api/github")
    def github_view():
        refresh = request.args.get("refresh") in ("1", "true", "yes")
        if not config.repo_slug:
            return jsonify(ok=False, mode=service.mode, error="저장소를 먼저 연결하세요.", repos=[])
        if not github.available:
            return jsonify(
                ok=False,
                mode=service.mode,
                error="GitHub 토큰이나 gh 로그인이 필요합니다.",
                repos=[],
            )
        try:
            snap = github.snapshot(config.watch_repos, config.branch, refresh)
        except GitHubError as exc:
            return jsonify(ok=False, error=str(exc), repos=[]), 502
        return jsonify(ok=True, mode=service.mode, branch=config.branch, **snap)

    # ------------------------------------------------------------- engines
    @app.get("/api/engines")
    def engines():
        return jsonify(
            ok=True,
            default=config.default_engine,
            engines=[e.to_public() for e in config.engines.values()],
        )

    @app.get("/api/agents")
    def agents():
        return jsonify(
            ok=True,
            agents=config.agents(),
            machines=config.machines(),
            workflows=config.workflows(),
        )

    # ------------------------------------------------------------- jobs
    @app.get("/api/jobs")
    def jobs():
        return jsonify(ok=True, jobs=store.list(limit=40), open=store.count_open())

    @app.post("/api/jobs")
    def create_job():
        payload = request.get_json(silent=True) or {}
        try:
            job = store.create(
                title=payload.get("title") or "",
                prompt=payload.get("prompt") or "",
                engine=payload.get("engine") or "",
                repo=payload.get("repo") or "",
                paths=payload.get("paths") or [],
                agent=payload.get("agent") or "",
                machine=payload.get("machine") or "",
                source="board",
            )
        except (JobError, ConfigError) as exc:
            return jsonify(ok=False, error=str(exc)), 400
        return jsonify(ok=True, job=job)

    @app.post("/api/jobs/<job_id>/cancel")
    def cancel_job(job_id: str):
        try:
            return jsonify(ok=True, job=store.cancel(job_id))
        except JobError as exc:
            return jsonify(ok=False, error=str(exc)), 400

    @app.post("/api/jobs/<job_id>/run")
    def run_job_now(job_id: str):
        runner = JobRunner(store, config)
        job = store.raw(job_id)
        if not job:
            return jsonify(ok=False, error="없는 작업입니다."), 404
        if job["state"] != "queued":
            return jsonify(ok=False, error="대기 중인 작업만 바로 실행할 수 있습니다."), 400
        done = runner.run_once()
        return jsonify(ok=True, job=done)

    # ------------------------------------------------------------- workflows
    @app.post("/api/workflows/<workflow_id>/run")
    def run_workflow(workflow_id: str):
        wf = config.workflow(workflow_id)
        if not wf:
            return jsonify(ok=False, error="없는 워크플로우입니다."), 404
        payload = request.get_json(silent=True) or {}
        base = str(payload.get("note") or wf.get("note") or wf["name"]).strip()
        try:
            job = store.create(
                title=f"{wf['name']} 실행",
                prompt=base,
                engine=config.default_engine,
                kind="workflow",
                workflow=wf["id"],
                steps=wf["steps"],
                source="board",
            )
        except (JobError, ConfigError) as exc:
            return jsonify(ok=False, error=str(exc)), 400
        return jsonify(ok=True, job=job)

    # ------------------------------------------------------------- routines
    @app.get("/api/routines")
    def routines():
        runner = RoutineRunner(store, config)
        return jsonify(ok=True, routines=runner.describe())

    @app.post("/api/routines/<routine_id>/toggle")
    def toggle_routine(routine_id: str):
        payload = request.get_json(silent=True) or {}
        routines = config.data.get("routines") or []
        found = None
        for item in routines:
            if item.get("id") == routine_id:
                found = item
        if not found:
            return jsonify(ok=False, error="없는 루틴입니다."), 404
        found["enabled"] = bool(payload.get("enabled"))
        try:
            config.update({"routines": routines})
        except ConfigError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        return jsonify(ok=True, routines=RoutineRunner(store, config).describe())

    @app.post("/api/routines/<routine_id>/run")
    def run_routine(routine_id: str):
        routine = next((r for r in config.routines() if r["id"] == routine_id), None)
        if not routine:
            return jsonify(ok=False, error="없는 루틴입니다."), 404
        wf = config.workflow(routine.get("workflow") or "")
        if not wf:
            return jsonify(ok=False, error="루틴에 워크플로우가 없습니다."), 400
        try:
            job = store.create(
                title=f"{routine['name']} 수동 실행",
                prompt=f"루틴 수동 실행: {routine['name']}",
                engine=config.default_engine,
                kind="workflow",
                workflow=wf["id"],
                steps=wf["steps"],
                source="routine",
                routine=routine["id"],
            )
        except (JobError, ConfigError) as exc:
            return jsonify(ok=False, error=str(exc)), 400
        return jsonify(ok=True, job=job)

    @app.errorhandler(404)
    def not_found(_exc):
        return jsonify(ok=False, error="not found"), 404

    @app.errorhandler(413)
    def too_large(_exc):
        return jsonify(ok=False, error="요청이 너무 큽니다."), 413

    return app


def _ui_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "workbench"


def _seed_demo_jobs(store: JobStore, github_available: bool = False) -> None:
    """Two realistic entries so the jobs view is not empty on first open."""
    if store.list(limit=1):
        return
    now = datetime.now(timezone.utc)
    done = {
        "id": "J" + (now.strftime("%y%m%d")) + "-a1b2",
        "kind": "task",
        "title": "초안 문장 다듬기",
        "prompt": "초안의 첫 문단을 3문장으로 줄이고 근거 링크를 붙인다",
        "engine": "claude",
        "agent": "builder",
        "workflow": "",
        "repo": "",
        "branch": "main",
        "paths": [],
        "source": "demo",
        "routine": "",
        "state": "done",
        "createdAt": (now.isoformat(timespec="seconds")),
        "startedAt": (now.isoformat(timespec="seconds")),
        "finishedAt": (now.isoformat(timespec="seconds")),
        "result": {
            "ok": True,
            "summary": "3문장으로 정리하고 링크 2개를 붙였습니다.",
            "log": "demo run · no subprocess",
            "durationMs": 1240,
        },
    }
    failed = {
        "id": "J" + (now.strftime("%y%m%d")) + "-c3d4",
        "kind": "workflow",
        "title": "병렬 점검 실행",
        "prompt": "열린 요청의 위험 요소와 관련 사례를 동시에 모은다",
        "engine": "claude",
        "agent": "",
        "workflow": "parallel-audit",
        "repo": "",
        "branch": "main",
        "paths": [],
        "source": "demo",
        "routine": "",
        "state": "failed",
        "createdAt": (now.isoformat(timespec="seconds")),
        "startedAt": (now.isoformat(timespec="seconds")),
        "finishedAt": (now.isoformat(timespec="seconds")),
        "result": {
            "ok": False,
            "summary": "antigravity 실행 파일을 찾지 못했습니다.",
            "log": "",
            "durationMs": 320,
            "steps": [
                {"agent": "reviewer", "agentName": "검토", "engine": "claude", "ok": True, "summary": "위험 2건"},
                {
                    "agent": "researcher",
                    "agentName": "리서치",
                    "engine": "antigravity",
                    "ok": False,
                    "summary": "실행 파일 없음",
                },
            ],
        },
    }
    store._write(done)
    store._write(failed)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _build(args: argparse.Namespace) -> tuple[Flask, WorkbenchConfig]:
    config = WorkbenchConfig.load(data_dir=args.data_dir)
    app = create_app(config)
    return app, config


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(prog="ai-workbench")
    parser.add_argument("command", nargs="?", default="serve",
                        choices=["serve", "worker", "routine", "board", "init", "demo"])
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=3.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "demo":
        os.environ.setdefault("WB_DEMO", "1")
        args.command = "serve"

    if args.command == "serve":
        app, config = _build(args)
        host = args.host or config.host
        port = args.port or config.port
        print(f"My AI Team · http://{host}:{port} · mode={BoardService(config, JobStore(config.data_dir, config), GitHub(token=config.github_token)).mode}")
        app.run(host=host, port=port, debug=False, use_reloader=False)
        return 0

    if args.command in ("worker", "routine"):
        config = WorkbenchConfig.load(data_dir=args.data_dir)
        store = JobStore(config.data_dir, config)
        routines = RoutineRunner(store, config)
        runner = JobRunner(store, config)
        if args.command == "routine":
            created = routines.run_due()
            print(json.dumps([c["id"] for c in created]))
            return 0
        if args.once:
            for job in routines.run_due():
                print(f"routine → {job['id']}")
            while True:
                done = runner.run_once()
                if not done:
                    break
                print(f"{done['state']} {done['id']} {done['title']}")
            return 0
        print("worker 시작 — Ctrl+C 로 멈춤")
        beat_file = Path(config.data_dir) / "worker.json"
        try:
            while True:
                try:
                    beat_file.parent.mkdir(parents=True, exist_ok=True)
                    beat_file.write_text(datetime.now().astimezone().isoformat(timespec="seconds"), encoding="utf-8")
                except OSError:
                    pass
                for job in routines.run_due():
                    print(f"routine → {job['id']}")
                while runner.run_once():
                    pass
                time.sleep(max(1.0, args.interval))
        except KeyboardInterrupt:
            return 0

    if args.command == "board":
        config = WorkbenchConfig.load(data_dir=args.data_dir)
        store = JobStore(config.data_dir, config)
        service = BoardService(config, store, GitHub(token=config.github_token))
        doc = service.board()
        if args.json:
            print(json.dumps(doc, ensure_ascii=False, indent=2))
        else:
            stats = doc["stats"]
            print(f"mode={doc['mode']} 대기 {stats['waitingOwner']} · 진행 {stats['openToLead']} · 완료 {stats['answered']}")
            for task in doc["requests"][:20]:
                print(f"[{task['status']:8}] {task['id']} {task['title']}")
        return 0

    if args.command == "init":
        config = WorkbenchConfig.load(data_dir=args.data_dir)
        config.data_dir.mkdir(parents=True, exist_ok=True)
        print(json.dumps(config.public(), ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
