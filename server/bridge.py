"""The git bridge: markdown request files that two people (and their AI) share.

Layout (all under ``repo.bridgePath``, default ``bridge/``)::

    bridge/
      inbox/owner/T261211-1_thumbnail.md   # lead -> owner (needs a decision)
      inbox/lead/T261211-2_qa.md           # owner -> lead (needs work)
      reports/T261211-2_report.md          # completed work
      STATUS.md                            # optional human summary

A task file is YAML-ish front matter plus ``##`` sections. Everything is plain
text so it diffs, reviews and merges like code, and any AI CLI can edit it.

    ---
    id: T261211-1
    from: lead
    to: owner
    created: 2026-12-11
    status: open          # open -> answered | done
    kind: question        # question | task | info
    project: C-101
    title: 썸네일 A/B 중 하나를 골라 주세요
    ---
    ## 요청
    ...
    ## 선택지
    - A · 큰 글씨
    - B · 인물 중심
    ## 확인
    ```confirm
    {"why": "...", "questions": [{"id": "pick", "type": "choice", "ask": "...", "options": [...]}]}
    ```
    ## answer
    """

from __future__ import annotations

import json
import re
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

KST = timezone(timedelta(hours=9))
ID_RE = re.compile(r"^T\d{6}-\d{1,3}$")
STATUSES = ("open", "answered", "done", "closed")
KINDS = ("question", "task", "info", "choice", "approve", "ack", "text")
SECTION_ALIASES = {
    "요청": "request",
    "질문": "request",
    "request": "request",
    "선택지": "options",
    "options": "options",
    "근거": "evidence",
    "evidence": "evidence",
    "자료": "links",
    "links": "links",
    "하는 법": "steps",
    "steps": "steps",
    "확인": "confirm",
    "confirm": "confirm",
    "answer": "answer",
    "답": "answer",
}
ANSWER_HEADINGS = ("## answer", "## Answer", "## 답")


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
def split_frontmatter(text: str) -> Tuple[Dict[str, str], str]:
    text = (text or "").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text
    block = text[4:end]
    rest = text[end + 4 :]
    if rest.startswith("\n"):
        rest = rest[1:]
    meta: Dict[str, str] = {}
    for line in block.split("\n"):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.split(" #", 1)[0].strip().strip('"').strip("'")
        if key:
            meta[key] = value
    return meta, rest


def _sections(body: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    current: Optional[str] = None
    buf: List[str] = []
    for line in body.split("\n"):
        match = re.match(r"^##\s+(.+?)\s*$", line)
        if match:
            if current is not None:
                out[current] = "\n".join(buf).strip()
            heading = match.group(1).strip().lower()
            current = SECTION_ALIASES.get(heading, heading)
            buf = []
            continue
        if current is not None:
            buf.append(line)
    if current is not None:
        out[current] = "\n".join(buf).strip()
    return out


def parse_confirm(section: str) -> Dict[str, Any]:
    if not section:
        return {}
    fenced = re.search(r"```(?:confirm|json)?\s*(\{.*?\})\s*```", section, re.S)
    raw = fenced.group(1) if fenced else section.strip()
    if not raw.startswith("{"):
        start, end = section.find("{"), section.rfind("}")
        raw = section[start : end + 1] if start >= 0 and end > start else ""
    if not raw:
        return {}
    try:
        doc = json.loads(raw)
    except ValueError:
        return {}
    return doc if isinstance(doc, dict) else {}


def _bullets(section: str) -> List[str]:
    out = []
    for line in section.split("\n"):
        match = re.match(r"^\s*[-*]\s+(.+?)\s*$", line)
        if match:
            out.append(match.group(1).strip())
    return out


def _links(section: str) -> List[Dict[str, str]]:
    out = []
    for item in _bullets(section):
        md = re.match(r"\[(.+?)\]\((.+?)\)", item)
        if md:
            out.append({"label": md.group(1), "url": md.group(2)})
            continue
        if ":" in item:
            label, url = item.split(":", 1)
            out.append({"label": label.strip(), "url": url.strip()})
    return out


def parse_task(text: str, path: str = "") -> Optional[Dict[str, Any]]:
    meta, body = split_frontmatter(text)
    task_id = (meta.get("id") or "").strip()
    if not task_id:
        match = re.search(r"(T\d{6}-\d{1,3})", path)
        task_id = match.group(1) if match else ""
    if not task_id:
        return None
    sections = _sections(body)
    confirm = parse_confirm(sections.get("confirm", ""))
    options = _bullets(sections.get("options", "")) or [
        str(o) for o in (confirm.get("options") or []) if isinstance(o, (str, int))
    ]
    answer = sections.get("answer", "").strip()
    badge = ""
    questions = confirm.get("questions") or []
    if isinstance(questions, list):
        for q in questions:
            if isinstance(q, dict) and q.get("type") == "approve" and q.get("show"):
                badge = str(q.get("show"))
                break
    steps = _bullets(sections.get("steps", ""))
    if not steps and isinstance(questions, list):
        for q in questions:
            if isinstance(q, dict) and q.get("type") == "task":
                steps = [str(s) for s in q.get("steps") or []]
                break
    status = (meta.get("status") or "open").lower()
    if status not in STATUSES:
        status = "open"
    kind = (meta.get("kind") or "question").lower()
    if kind not in KINDS:
        kind = "question"
    title = (
        meta.get("title")
        or (sections.get("request", "").split("\n")[0][:80] if sections.get("request") else "")
        or task_id
    )
    return {
        "id": task_id,
        "title": title.strip(),
        "from": (meta.get("from") or "lead").strip(),
        "to": (meta.get("to") or "owner").strip(),
        "status": status,
        "kind": kind,
        "project": (meta.get("project") or "").strip(),
        "created": (meta.get("created") or "").strip(),
        "answeredAt": (meta.get("answered_at") or "").strip(),
        "answeredBy": (meta.get("answered_by") or "").strip(),
        "path": path,
        "question": sections.get("request", "").strip(),
        "options": options[:8],
        "confirm": confirm,
        "links": _links(sections.get("links", "")),
        "steps": steps[:8],
        "show": badge,
        "answer": answer,
        "evidence": sections.get("evidence", "").strip(),
    }


def parse_many(files: Iterable[Tuple[str, str]]) -> List[Dict[str, Any]]:
    tasks = []
    for path, text in files:
        if not path.endswith(".md") or path.endswith("STATUS.md") or path.endswith("README.md"):
            continue
        if "/inbox/" not in ("/" + path.replace("\\", "/")):
            continue
        task = parse_task(text, path)
        if task:
            tasks.append(task)
    tasks.sort(key=lambda t: (t.get("created") or "", t.get("id") or ""), reverse=True)
    return tasks


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------
def _format_frontmatter(meta: Dict[str, str]) -> str:
    lines = ["---"]
    for key, value in meta.items():
        lines.append(f"{key}: {value}")
    lines.append("---")
    return "\n".join(lines)


def set_answer(
    text: str,
    answers: List[Dict[str, Any]],
    note: str = "",
    by: str = "owner",
    at: Optional[datetime] = None,
    done: Optional[bool] = None,
) -> str:
    """Fill ``## answer`` and update front-matter, preserving everything else."""
    at = at or datetime.now(KST)
    stamp = at.isoformat(timespec="seconds")
    meta, _body = split_frontmatter(text)
    task = parse_task(text) or {}
    lines: List[str] = []
    for item in answers:
        if not isinstance(item, dict):
            continue
        ask = str(item.get("ask") or item.get("qid") or "").strip()
        value = str(item.get("value") or "").strip()
        if not value:
            continue
        label = str(item.get("label") or "").strip()
        prefix = f"- {ask}: " if ask else "- "
        if label and label != value:
            prefix = f"- {ask} → {label}: " if ask else f"- {label}: "
        lines.append(prefix + value)
        extra = str(item.get("note") or "").strip()
        if extra:
            lines.append(f"  - 덧붙임: {extra}")
    if note.strip():
        lines.append(f"> {note.strip()}")
    if not lines:
        lines.append("- 확인함")

    kind = task.get("kind") or meta.get("kind") or "question"
    status = "done" if (done if done is not None else kind == "task") else "answered"
    meta["status"] = status
    meta["answered_by"] = by
    meta["answered_at"] = stamp
    if not meta.get("id") and task.get("id"):
        meta["id"] = task["id"]

    body = _remove_answer_section(_body_from(text))
    body = body.rstrip() + "\n\n## answer\n" + "\n".join(lines) + "\n"
    return _format_frontmatter(meta) + "\n\n" + body.lstrip("\n")


def _body_from(text: str) -> str:
    _meta, body = split_frontmatter(text)
    return body


def _remove_answer_section(body: str) -> str:
    lines = body.split("\n")
    out: List[str] = []
    skipping = False
    for line in lines:
        if re.match(r"^##\s+(answer|답)\s*$", line, re.I):
            skipping = True
            continue
        if skipping and re.match(r"^##\s+", line):
            skipping = False
        if not skipping:
            out.append(line)
    return "\n".join(out).rstrip() + "\n"


def new_task(
    task_id: str,
    title: str,
    sender: str,
    recipient: str,
    kind: str = "question",
    project: str = "",
    question: str = "",
    options: Optional[List[str]] = None,
    confirm: Optional[Dict[str, Any]] = None,
    links: Optional[List[Dict[str, str]]] = None,
    steps: Optional[List[str]] = None,
    created: Optional[str] = None,
) -> str:
    created = created or datetime.now(KST).strftime("%Y-%m-%d")
    meta = {
        "id": task_id,
        "title": re.sub(r"\s+", " ", title).strip()[:90],
        "from": sender,
        "to": recipient,
        "created": created,
        "status": "open",
        "kind": kind if kind in KINDS else "question",
    }
    if project:
        meta["project"] = project
    parts = [_format_frontmatter(meta), ""]
    parts += ["## 요청", question.strip() or title.strip(), ""]
    if options:
        parts.append("## 선택지")
        parts += [f"- {o}" for o in options[:8]]
        parts.append("")
    if steps:
        parts.append("## 하는 법")
        parts += [f"- {s}" for s in steps[:8]]
        parts.append("")
    if links:
        parts.append("## 자료")
        parts += [f"- [{l.get('label') or '링크'}]({l.get('url')})" for l in links[:8]]
        parts.append("")
    if confirm:
        parts.append("## 확인")
        parts.append("```confirm")
        parts.append(json.dumps(confirm, ensure_ascii=False, indent=1))
        parts.append("```")
        parts.append("")
    parts += ["## answer", "", ""]
    return "\n".join(parts).rstrip() + "\n"


def next_task_id(existing: Iterable[str], when: Optional[datetime] = None) -> str:
    when = when or datetime.now(KST)
    prefix = when.strftime("T%y%m%d")
    used = set()
    for item in existing:
        match = re.search(r"(T\d{6})-(\d{1,3})", item)
        if match and match.group(1) == prefix:
            used.add(int(match.group(2)))
    n = 1
    while n in used:
        n += 1
    return f"{prefix}-{n}"


def slug(text: str, fallback: str = "task") -> str:
    ascii_part = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    ascii_part = re.sub(r"-{2,}", "-", ascii_part)[:40]
    return ascii_part or fallback


def inbox_path(bridge_path: str, recipient: str, task_id: str, slug_text: str) -> str:
    return f"{bridge_path.strip('/')}/inbox/{recipient}/{task_id}_{slug(slug_text)}.md"


# ---------------------------------------------------------------------------
# Board
# ---------------------------------------------------------------------------
def build_board(
    tasks: List[Dict[str, Any]],
    projects: List[Dict[str, Any]],
    jobs: List[Dict[str, Any]],
    owner: str = "owner",
) -> Dict[str, Any]:
    waiting = [t for t in tasks if t["status"] == "open" and t["to"] == owner]
    open_to_lead = [t for t in tasks if t["status"] == "open" and t["to"] != owner]
    answered = [t for t in tasks if t["status"] in ("answered", "done")]
    running = [j for j in jobs if j.get("state") in ("queued", "running")]
    return {
        "stats": {
            "waitingOwner": len(waiting),
            "openToLead": len(open_to_lead),
            "answered": len(answered),
            "running": len(running),
            "projects": len(projects),
            "jobs": len(jobs),
        },
        "requests": tasks,
        "projects": projects,
        "jobs": jobs,
        "activity": _activity(tasks, jobs),
    }


def _activity(tasks: List[Dict[str, Any]], jobs: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    events: List[Dict[str, str]] = []
    for task in tasks:
        events.append(
            {
                "at": task.get("answeredAt") or task.get("created") or "",
                "kind": "request",
                "text": f"{task['id']} · {task['title']} ({task['status']})",
            }
        )
    for job in jobs:
        events.append(
            {
                "at": job.get("finishedAt") or job.get("createdAt") or "",
                "kind": "job",
                "text": f"{job.get('id')} · {job.get('title')} ({job.get('state')})",
            }
        )
    events.sort(key=lambda e: e["at"], reverse=True)
    return events[:20]
