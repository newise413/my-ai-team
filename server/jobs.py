"""Job queue and worker.

A job is one prompt for one engine, or one workflow (several steps, serial or
parallel). Jobs are JSON files under ``<data_dir>/jobs/`` so a crash leaves a
readable record, and the board can list them without a database.

The worker is deliberately dumb: it builds argv from the engine definition,
runs it in the target checkout, captures the tail of the output and writes the
result back. Anything an engine needs to know lives in the repo (CLAUDE.md,
AGENTS.md, skills/) — that is what makes the same board work with any CLI.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

KST = timezone(timedelta(hours=9))
JOB_ID_RE = re.compile(r"^J\d{6}-[0-9a-z]{4}$")
MAX_JOBS = 200
MAX_PROMPT = 4000
LOG_TAIL = 4000
STATES = ("queued", "running", "done", "failed", "canceled")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean(text: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:limit]


class JobError(ValueError):
    pass


class JobStore:
    def __init__(self, data_dir: Path, config: Any) -> None:
        self.dir = Path(data_dir) / "jobs"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.config = config

    # ------------------------------------------------------------------ files
    def _path(self, job_id: str) -> Path:
        return self.dir / f"{job_id}.json"

    def _read(self, path: Path) -> Optional[Dict[str, Any]]:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return doc if isinstance(doc, dict) and doc.get("id") else None

    def _write(self, job: Dict[str, Any]) -> None:
        target = self._path(job["id"])
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(job, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, target)

    # ------------------------------------------------------------------- CRUD
    def create(
        self,
        title: str,
        prompt: str = "",
        engine: Optional[str] = None,
        repo: str = "",
        paths: Optional[List[str]] = None,
        agent: str = "",
        kind: str = "task",
        workflow: str = "",
        steps: Optional[List[Dict[str, Any]]] = None,
        source: str = "board",
        routine: str = "",
        timeout: int = 0,
        machine: str = "local",
    ) -> Dict[str, Any]:
        title = _clean(title, 90)
        if not title:
            raise JobError("작업 제목이 필요합니다.")
        prompt = (prompt or "").strip()[:MAX_PROMPT]
        engine = (engine or self.config.default_engine).strip()
        if engine not in self.config.engines:
            raise JobError(f"알 수 없는 엔진입니다: {engine}")
        if kind == "task" and not prompt:
            raise JobError("작업 내용(prompt)이 필요합니다.")
        if kind == "workflow" and not (workflow or steps):
            raise JobError("워크플로우가 필요합니다.")
        if self.count_open() >= 20:
            raise JobError("아직 끝나지 않은 작업이 너무 많습니다. 잠시 뒤 다시 시도하세요.")
        repo = _clean(repo, 120) or self.config.repo_slug
        job = {
            "id": f"J{datetime.now(KST).strftime('%y%m%d')}-{secrets.token_hex(2)}",
            "kind": kind,
            "title": title,
            "prompt": prompt,
            "engine": engine,
            "agent": _clean(agent, 32),
            "machine": _clean(machine, 32) or "local",
            "workflow": _clean(workflow, 32),
            "repo": repo,
            "branch": self.config.branch,
            "paths": [str(p)[:120] for p in (paths or [])][:8],
            "source": source,
            "routine": _clean(routine, 32),
            "state": "queued",
            "createdAt": _now(),
            "startedAt": None,
            "finishedAt": None,
            "timeout": max(30, min(int(timeout or 0), 3600)) or None,
            "steps": steps or None,
            "result": None,
        }
        self._write(job)
        return self.public(job)

    def get(self, job_id: str) -> Optional[Dict[str, Any]]:
        if not JOB_ID_RE.match(job_id or ""):
            return None
        job = self._read(self._path(job_id))
        return self.public(job) if job else None

    def raw(self, job_id: str) -> Optional[Dict[str, Any]]:
        return self._read(self._path(job_id)) if JOB_ID_RE.match(job_id or "") else None

    def list(self, limit: int = 40) -> List[Dict[str, Any]]:
        jobs = []
        for path in sorted(self.dir.glob("*.json")):
            job = self._read(path)
            if job:
                jobs.append(job)
        jobs.sort(key=lambda j: j.get("createdAt") or "", reverse=True)
        return [self.public(j) for j in jobs[:limit]]

    def count_open(self) -> int:
        n = 0
        for path in self.dir.glob("*.json"):
            job = self._read(path)
            if job and job.get("state") in ("queued", "running"):
                n += 1
        return n

    def cancel(self, job_id: str) -> Dict[str, Any]:
        job = self.raw(job_id)
        if not job:
            raise JobError("없는 작업입니다.")
        if job["state"] != "queued":
            raise JobError("이미 시작했거나 끝난 작업은 취소할 수 없습니다.")
        job["state"] = "canceled"
        job["finishedAt"] = _now()
        self._write(job)
        return self.public(job)

    def prune(self) -> int:
        jobs = sorted(self.dir.glob("*.json"))
        removed = 0
        for path in jobs[:-MAX_JOBS]:
            job = self._read(path)
            if job and job.get("state") in ("queued", "running"):
                continue
            try:
                path.unlink()
                removed += 1
            except OSError:
                pass
        return removed

    # ----------------------------------------------------------------- output
    @staticmethod
    def public(job: Dict[str, Any]) -> Dict[str, Any]:
        result = job.get("result") or {}
        return {
            "id": job.get("id"),
            "kind": job.get("kind"),
            "title": job.get("title"),
            "prompt": job.get("prompt") or "",
            "engine": job.get("engine"),
            "agent": job.get("agent") or "",
            "machine": job.get("machine") or "local",
            "workflow": job.get("workflow") or "",
            "repo": job.get("repo") or "",
            "paths": job.get("paths") or [],
            "source": job.get("source") or "board",
            "routine": job.get("routine") or "",
            "state": job.get("state"),
            "createdAt": job.get("createdAt"),
            "startedAt": job.get("startedAt"),
            "finishedAt": job.get("finishedAt"),
            "result": {
                "ok": bool(result.get("ok")),
                "summary": result.get("summary") or "",
                "log": result.get("log") or "",
                "durationMs": result.get("durationMs") or 0,
                "steps": result.get("steps") or [],
            }
            if result
            else None,
        }


class JobRunner:
    """Executes one queued job. Injected ``execute`` lets tests skip subprocesses."""

    def __init__(
        self,
        store: JobStore,
        config: Any,
        execute: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
        workdir: Optional[Path] = None,
        timeout: int = 900,
    ) -> None:
        self.store = store
        self.config = config
        self._execute = execute or self._subprocess
        self.workdir = Path(workdir) if workdir else Path(config.data_dir) / "workspace"
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout

    # ------------------------------------------------------------------ claim
    def claim(self) -> Optional[Dict[str, Any]]:
        candidates = []
        for path in self.store.dir.glob("*.json"):
            job = self.store._read(path)
            if job and job.get("state") == "queued":
                candidates.append((job.get("createdAt") or "", job))
        if not candidates:
            return None
        candidates.sort(key=lambda pair: pair[0])
        job = candidates[0][1]
        job["state"] = "running"
        job["startedAt"] = _now()
        self.store._write(job)
        return job

    # ------------------------------------------------------------------- run
    def run_once(self) -> Optional[Dict[str, Any]]:
        job = self.claim()
        if not job:
            return None
        started = time.time()
        try:
            if job.get("kind") == "workflow":
                result = self._run_workflow(job)
            else:
                result = self._run_task(job)
        except Exception as exc:  # a broken engine must not kill the worker
            result = {"ok": False, "summary": f"실행 중 예외: {exc}", "log": "", "steps": []}
        result["durationMs"] = int((time.time() - started) * 1000)
        job["result"] = result
        job["state"] = "done" if result.get("ok") else "failed"
        job["finishedAt"] = _now()
        job["steps"] = None
        self.store._write(job)
        return self.store.public(job)

    def _run_task(self, job: Dict[str, Any]) -> Dict[str, Any]:
        return self._execute(job)

    def _run_workflow(self, job: Dict[str, Any]) -> Dict[str, Any]:
        steps = job.get("steps") or []
        if not steps and job.get("workflow"):
            wf = self.config.workflow(job["workflow"])
            steps = (wf or {}).get("steps") or []
        if not steps:
            return {"ok": False, "summary": "워크플로우 단계가 없습니다.", "log": "", "steps": []}

        def run_step(index_step):
            index, step = index_step
            agent = self.config.agent(step.get("agent") or "") or {}
            engine = agent.get("model") or self.config.default_engine
            prompt = self._prompt_for(step.get("task") or job["prompt"], agent, job, step)
            sub = dict(job)
            sub.update(
                {
                    "engine": engine,
                    "agent": agent.get("id") or "",
                    "prompt": prompt,
                    "title": f"{job['title']} · {index + 1}/{len(steps)} {agent.get('name') or ''}".strip(),
                }
            )
            try:
                out = self._execute(sub)
            except Exception as exc:
                out = {"ok": False, "summary": str(exc), "log": ""}
            out["agent"] = agent.get("id") or step.get("agent") or ""
            out["agentName"] = agent.get("name") or ""
            out["engine"] = engine
            out["task"] = step.get("task") or ""
            return index, out

        results: List[Dict[str, Any]] = []
        if (job.get("mode") or "serial") == "parallel":
            with ThreadPoolExecutor(max_workers=min(4, len(steps))) as pool:
                for _index, out in pool.map(run_step, list(enumerate(steps))):
                    results.append(out)
        else:
            for item in list(enumerate(steps)):
                _index, out = run_step(item)
                results.append(out)
                if not out.get("ok"):
                    break
        ok = bool(results) and all(r.get("ok") for r in results)
        summary = " / ".join(
            f"{r.get('agentName') or r.get('agent')}: {r.get('summary') or ('성공' if r.get('ok') else '실패')}"
            for r in results
        )[:500]
        return {
            "ok": ok,
            "summary": summary or "워크플로우 실행 완료",
            "log": "\n\n".join(str(r.get("log") or "") for r in results)[-LOG_TAIL:],
            "steps": results,
        }

    # --------------------------------------------------------------- engines
    def _prompt_for(
        self,
        task: str,
        agent: Dict[str, Any],
        job: Dict[str, Any],
        step: Optional[Dict[str, Any]] = None,
    ) -> str:
        skills = agent.get("skills") or []
        header = [
            f"# 작업: {job.get('title')}",
            f"역할: {agent.get('name') or 'agent'} — {agent.get('role') or ''}".strip(),
            f"엔진: {agent.get('model') or job.get('engine')} · 머신: {agent.get('machine') or 'local'}",
        ]
        if skills:
            header.append("먼저 읽을 것: " + ", ".join(skills))
        if job.get("paths"):
            header.append("고쳐도 되는 범위: " + ", ".join(job["paths"]))
        if job.get("repo"):
            header.append(f"저장소: {job['repo']} ({job.get('branch') or 'main'})")
        header.append("")
        header.append(task.strip())
        if job.get("prompt") and task.strip() != job["prompt"].strip():
            header.append("")
            header.append("## 요청 원문")
            header.append(job["prompt"].strip())
        header.append("")
        header.append("규칙: 결과는 바뀐 파일과 검증 결과 중심으로 짧게 보고한다. 확인이 필요한 결정은 만들지 말고 남긴다.")
        return "\n".join(header)[:MAX_PROMPT]

    def _subprocess(self, job: Dict[str, Any]) -> Dict[str, Any]:
        engine = self.config.engine(job.get("engine"))
        if not engine.available():
            return {
                "ok": False,
                "summary": f"{engine.label} 실행 파일을 찾지 못했습니다. 설치하거나 설정에서 엔진을 바꾸세요.",
                "log": "",
            }
        prompt = self._prompt_for(
            job.get("prompt") or "",
            self.config.agent(job.get("agent") or "") or {"model": job.get("engine")},
            job,
        )
        prompt_file = Path(self.config.data_dir) / "prompts" / f"{job['id']}.md"
        prompt_file.parent.mkdir(parents=True, exist_ok=True)
        prompt_file.write_text(prompt, encoding="utf-8")

        cwd = self._checkout(job)
        try:
            argv = engine.command(prompt, self.config.custom_engine_cmd)
        except Exception as exc:
            return {"ok": False, "summary": str(exc), "log": ""}
        timeout = job.get("timeout") or self.timeout
        try:
            res = subprocess.run(
                argv, cwd=str(cwd), capture_output=True, text=True, timeout=timeout
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "summary": f"{timeout}초 안에 끝나지 않았습니다.", "log": ""}
        except FileNotFoundError:
            return {"ok": False, "summary": f"{argv[0]} 를 실행할 수 없습니다.", "log": ""}
        log = ((res.stdout or "") + ("\n" + res.stderr if res.stderr else "")).strip()
        first = next((line.strip() for line in log.splitlines() if line.strip()), "")
        ok = res.returncode == 0
        return {
            "ok": ok,
            "summary": (first or ("완료" if ok else f"종료 코드 {res.returncode}"))[:300],
            "log": log[-LOG_TAIL:],
        }

    def _checkout(self, job: Dict[str, Any]) -> Path:
        root = self.config.env.get("WB_WORKSPACE_DIR")
        candidates = []
        if root:
            base = Path(root).expanduser()
            if job.get("repo"):
                candidates.append(base / job["repo"].split("/")[-1])
            candidates.append(base)
        for path in candidates:
            if path.is_dir():
                return path
        target = self.workdir / job["id"]
        target.mkdir(parents=True, exist_ok=True)
        return target


class RoutineRunner:
    """Turns due routines into workflow jobs. State lives in routines.json."""

    def __init__(self, store: JobStore, config: Any, clock: Optional[Callable[[], datetime]] = None) -> None:
        self.store = store
        self.config = config
        self.clock = clock or (lambda: datetime.now())
        self.state_file = Path(config.data_dir) / "routines.json"

    def _state(self) -> Dict[str, Any]:
        try:
            doc = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return doc if isinstance(doc, dict) else {}

    def _save(self, state: Dict[str, Any]) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")

    def run_due(self, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
        from .schedule import due, next_run

        now = now or self.clock()
        state = self._state()
        created = []
        for routine in self.config.routines():
            if not routine.get("enabled") or not routine.get("workflow"):
                continue
            last_raw = (state.get(routine["id"]) or {}).get("lastRun")
            last = None
            if last_raw:
                try:
                    last = datetime.fromisoformat(last_raw)
                except ValueError:
                    last = None
            if not due(routine["schedule"], last, now):
                continue
            wf = self.config.workflow(routine["workflow"])
            if not wf:
                continue
            engine = self.config.default_engine
            try:
                job = self.store.create(
                    title=f"{routine['name']} ({wf['name']})",
                    prompt=f"루틴 실행: {routine['name']}",
                    engine=engine,
                    kind="workflow",
                    workflow=wf["id"],
                    steps=wf["steps"],
                    source="routine",
                    routine=routine["id"],
                )
            except JobError:
                continue
            state[routine["id"]] = {
                "lastRun": now.isoformat(timespec="seconds"),
                "lastJob": job["id"],
                "nextRun": (next_run(routine["schedule"], now) or now).isoformat(timespec="seconds"),
            }
            created.append(job)
        if created:
            self._save(state)
        return created

    def describe(self) -> List[Dict[str, Any]]:
        from .schedule import describe, next_run

        now = self.clock()
        state = self._state()
        out = []
        for routine in self.config.routines():
            nxt = next_run(routine["schedule"], now) if routine["schedule"] else None
            out.append(
                {
                    **routine,
                    "human": describe(routine["schedule"]),
                    "nextRun": nxt.isoformat(timespec="seconds") if nxt else None,
                    "lastRun": (state.get(routine["id"]) or {}).get("lastRun"),
                    "lastJob": (state.get(routine["id"]) or {}).get("lastJob"),
                }
            )
        return out
