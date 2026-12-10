"""Board service: merges bridge requests, projects, jobs and routines.

Three sources, chosen automatically:

* ``live``  — a GitHub repo is configured and a token/gh is available
* ``local`` — ``WB_BRIDGE_DIR`` points at a checkout (offline, fast, testable)
* ``demo``  — everything else; a bundled preset is written into ``data/demo-bridge``
              so clicking around really creates and answers markdown files

The UI only ever sees ``board()['mode']`` and the shaped data.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import bridge
from .config import WorkbenchConfig
from .github import GitHub, GitHubError
from .jobs import JobStore, RoutineRunner

KST = timezone(timedelta(hours=9))
MAX_FILES = 60


class BoardService:
    def __init__(
        self,
        config: WorkbenchConfig,
        store: JobStore,
        github: Optional[GitHub] = None,
    ) -> None:
        self.config = config
        self.store = store
        self.github = github

    # ------------------------------------------------------------------- mode
    @property
    def mode(self) -> str:
        if self.config.repo_slug and self.github and self.github.available:
            return "live"
        if self.config.bridge_dir:
            return "local"
        return "demo"

    @property
    def demo_dir(self) -> Path:
        return Path(self.config.data_dir) / "demo-bridge"

    def _bridge_root(self) -> Optional[Path]:
        if self.mode == "local":
            return self.config.bridge_dir
        if self.mode == "demo":
            return self.demo_dir
        return None

    # ------------------------------------------------------------------ seed
    def _sample_bridge(self) -> List[Dict[str, Any]]:
        """Sample requests shipped in workbench/data.json (richer than presets)."""
        path = Path(__file__).resolve().parent.parent / "workbench" / "data.json"
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return ((doc.get("bridge") or {}).get("items")) or []

    def seed_demo(self, force: bool = False) -> None:
        """Write the sample requests as real markdown, once."""
        root = self.demo_dir
        marker = root / ".seeded"
        if marker.exists() and not force:
            return
        shutil.rmtree(root, ignore_errors=True)
        for item in (self._sample_bridge() or self.config.demo_requests()):
            task_id = item["id"]
            sender = item.get("from", "lead")
            recipient = item.get("to", "owner")
            confirm = item.get("confirm") or {}
            recipient = "owner" if item.get("to") == "owner" else ("lead" if item.get("to") == "lead" else recipient)
            sender = item.get("from") if item.get("from") in ("owner", "lead") else sender
            path = root / "inbox" / recipient / f"{task_id}_{bridge.slug(item.get('title') or 'task')}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            text = bridge.new_task(
                task_id=task_id,
                title=item.get("title") or task_id,
                sender=sender,
                recipient=recipient,
                kind=item.get("kind") or "question",
                project=item.get("project") or "",
                question=item.get("question") or "",
                options=item.get("options") or [],
                confirm=confirm,
                created=item.get("created") or datetime.now(KST).strftime("%Y-%m-%d"),
            )
            if item.get("status") and item["status"] != "open":
                text = bridge.set_answer(
                    text,
                    answers=[{"ask": "확인", "value": item.get("answer") or "확인함"}],
                    by="owner",
                    at=_parse_dt(item.get("answered_at")),
                    done=item.get("status") == "done",
                )
                text = text.replace("kind: info", "kind: info")
            path.write_text(text, encoding="utf-8")
        (root / ".seeded").write_text(datetime.now(KST).isoformat(), encoding="utf-8")

    # ----------------------------------------------------------------- tasks
    def _local_tasks(self, root: Path) -> List[Dict[str, Any]]:
        files = []
        for path in sorted(root.glob("inbox/*/*.md")):
            try:
                files.append((str(path.relative_to(root)), path.read_text(encoding="utf-8")))
            except OSError:
                continue
        return bridge.parse_many(files)

    def _remote_tasks(self, refresh: bool = False) -> List[Dict[str, Any]]:
        assert self.github is not None
        slug = self.config.repo_slug
        base = self.config.bridge_path
        files = []
        for side in ("owner", "lead"):
            for entry in self.github.list_files(slug, f"{base}/inbox/{side}", self.config.branch, refresh)[:MAX_FILES]:
                if entry.get("type") != "file" or not str(entry.get("name")).endswith(".md"):
                    continue
                text = self.github.read_file(slug, entry["path"], self.config.branch, refresh)
                if text is None:
                    continue
                files.append((entry["path"], text))
                if len(files) >= MAX_FILES:
                    break
        return bridge.parse_many(files)

    def tasks(self, refresh: bool = False) -> List[Dict[str, Any]]:
        if self.mode == "live":
            try:
                return self._remote_tasks(refresh)
            except GitHubError:
                # A broken bridge should not blank the whole board.
                return []
        root = self._bridge_root()
        if root is None:
            return []
        if self.mode == "demo":
            self.seed_demo()
        return self._local_tasks(root)

    # -------------------------------------------------------------- projects
    def projects(self) -> List[Dict[str, Any]]:
        if self.mode == "demo":
            return self.config.demo_projects()
        raw: Optional[str] = None
        if self.mode == "live" and self.github:
            try:
                raw = self.github.read_file(
                    self.config.repo_slug, "workbench/projects.json", self.config.branch
                )
            except GitHubError:
                raw = None
        elif self.mode == "local" and self.config.bridge_dir:
            path = self.config.bridge_dir.parent / "workbench" / "projects.json"
            if path.is_file():
                raw = path.read_text(encoding="utf-8")
        if not raw:
            return []
        try:
            doc = json.loads(raw)
        except ValueError:
            return []
        items = doc.get("projects") if isinstance(doc, dict) else doc
        return [p for p in items or [] if isinstance(p, dict)][:24]

    # ----------------------------------------------------------------- board
    def board(self, refresh: bool = False) -> Dict[str, Any]:
        tasks = self.tasks(refresh=refresh)
        projects = self.projects()
        jobs = self.store.list()
        routines = RoutineRunner(self.store, self.config).describe()
        stats = bridge.build_board(tasks, projects, jobs, owner="owner")["stats"]
        stats["routines"] = len([r for r in routines if r.get("enabled")])
        return {
            "ok": True,
            "mode": self.mode,
            "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "stats": stats,
            "requests": tasks,
            "projects": projects,
            "jobs": jobs,
            "routines": routines,
            "activity": bridge._activity(tasks, jobs),
        }

    # ---------------------------------------------------------------- answer
    def answer(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        task_id = str(payload.get("id") or "").strip()
        if not bridge.ID_RE.match(task_id):
            raise ValueError("요청 번호가 올바르지 않습니다.")
        answers = payload.get("answers") or []
        if not isinstance(answers, list):
            raise ValueError("answers 는 목록이어야 합니다.")
        note = str(payload.get("note") or "").strip()[:1000]
        by = str(payload.get("by") or "owner").strip()[:40]
        if not answers and not note:
            raise ValueError("고른 답이나 메모가 필요합니다.")
        task = next((t for t in self.tasks() if t["id"] == task_id), None)
        if not task:
            raise ValueError("해당 요청을 찾지 못했습니다.")
        if task["status"] != "open":
            raise ValueError("이미 처리된 요청입니다.")

        if self.mode == "live" and self.github:
            content = self.github.read_file(self.config.repo_slug, task["path"], self.config.branch, True)
            if content is None:
                raise ValueError("GitHub에서 요청 파일을 읽지 못했습니다.")
            updated = bridge.set_answer(content, answers, note, by)
            sha = self.github.file_sha(self.config.repo_slug, task["path"], self.config.branch)
            self.github.put_file(
                self.config.repo_slug,
                task["path"],
                updated,
                f"bridge: answer {task_id} by {by}",
                self.config.branch,
                sha,
            )
            return {
                "ok": True,
                "mode": "live",
                "path": task["path"],
                "url": f"https://github.com/{self.config.repo_slug}/blob/{self.config.branch}/{task['path']}",
            }

        root = self._bridge_root()
        if root is None:
            raise ValueError("브리지 위치를 찾지 못했습니다.")
        target = root / task["path"]
        if not target.is_file():
            raise ValueError("요청 파일이 없습니다.")
        updated = bridge.set_answer(target.read_text(encoding="utf-8"), answers, note, by)
        target.write_text(updated, encoding="utf-8")
        out = Path(self.config.data_dir) / "answers" / f"{task_id}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(updated, encoding="utf-8")
        return {
            "ok": True,
            "mode": self.mode,
            "path": task["path"],
            "content": updated,
            "prefillUrl": self.prefill_url(task["path"], updated),
        }

    def prefill_url(self, path: str, content: str) -> str:
        """GitHub's new-file page, pre-filled — works without any token."""
        if not self.config.repo_slug:
            return ""
        from urllib.parse import quote

        base = f"https://github.com/{self.config.repo_slug}/new/{self.config.branch}"
        return f"{base}?filename={quote(path)}&value={quote(content[:7000])}"

    # --------------------------------------------------------------- request
    def create_request(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        title = str(payload.get("title") or "").strip()
        if not title:
            raise ValueError("요청 제목이 필요합니다.")
        sender = "owner" if payload.get("from") == "owner" else "lead"
        recipient = "owner" if sender == "lead" else "lead"
        if payload.get("to") in ("owner", "lead"):
            recipient = str(payload["to"])
        kind = payload.get("kind") or "question"
        question = str(payload.get("question") or title)[:2000]
        options = [str(o)[:120] for o in (payload.get("options") or [])][:8]
        steps = [str(s)[:120] for s in (payload.get("steps") or [])][:8]
        confirm = payload.get("confirm") if isinstance(payload.get("confirm"), dict) else None

        existing = [t["id"] for t in self.tasks()]
        task_id = bridge.next_task_id(existing)
        rel = bridge.inbox_path(self.config.bridge_path, recipient, task_id, title)
        local_rel = rel
        prefix = self.config.bridge_path.strip("/") + "/"
        if local_rel.startswith(prefix):
            local_rel = local_rel[len(prefix):]
        text = bridge.new_task(
            task_id=task_id,
            title=title,
            sender=sender,
            recipient=recipient,
            kind=kind,
            project=str(payload.get("project") or ""),
            question=question,
            options=options,
            confirm=confirm,
            steps=steps,
        )
        if self.mode == "live" and self.github:
            self.github.put_file(
                self.config.repo_slug,
                rel,
                text,
                f"bridge: {task_id} {title[:60]}",
                self.config.branch,
            )
            url = f"https://github.com/{self.config.repo_slug}/blob/{self.config.branch}/{rel}"
        else:
            root = self._bridge_root()
            if root is None:
                raise ValueError("브리지 위치를 찾지 못했습니다.")
            target = root / local_rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            url = self.prefill_url(rel, text)
        return {"ok": True, "id": task_id, "path": rel if self.mode == "live" else local_rel, "mode": self.mode, "url": url}


def _parse_dt(raw: Optional[str]) -> datetime:
    if not raw:
        return datetime.now(KST)
    try:
        dt = datetime.fromisoformat(raw)
        return dt.astimezone(KST) if dt.tzinfo else dt.replace(tzinfo=KST)
    except ValueError:
        return datetime.now(KST)
