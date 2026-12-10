"""Minimal GitHub client used by the server and the CLI.

Backends, in order:
1. an injected ``transport`` (tests)
2. REST with a token (``GITHUB_TOKEN`` / ``GH_TOKEN`` / ``gh auth token``)
3. the ``gh`` CLI (already signed in on the operator's machine)
4. none — demo mode

Only reads are cached (60 s). Writes (answers, request files) always go out.
Tokens stay on the server; the browser never sees one.
"""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib import error as urlerror
from urllib import request as urlrequest

API = "https://api.github.com"


class GitHubError(RuntimeError):
    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


_GH_PROBE = {"at": 0.0, "ok": False}


def gh_ready() -> bool:
    """Whether `gh api` actually works here (some sandboxes set a stale GH_TOKEN)."""
    import time

    if not shutil.which("gh"):
        return False
    now = time.time()
    if now - _GH_PROBE["at"] < 60:
        return bool(_GH_PROBE["ok"])
    try:
        res = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, timeout=8)
        ok = res.returncode == 0 and bool((res.stdout or "").strip())
    except Exception:
        ok = False
    _GH_PROBE.update({"at": now, "ok": ok})
    return ok


class GitHub:
    def __init__(
        self,
        token: str = "",
        transport: Optional[Callable[[str, str, Optional[dict]], Tuple[int, dict, dict]]] = None,
        use_gh: Optional[bool] = None,
        cache_ttl: float = 60.0,
        timeout: float = 20.0,
    ) -> None:
        self._token = (token or "").strip()
        self._transport = transport
        if use_gh is None:
            use_gh = gh_ready()
        self._use_gh = bool(use_gh)
        self.cache_ttl = cache_ttl
        self.timeout = timeout
        self._cache: Dict[str, Tuple[float, Any]] = {}
        self.calls = 0

    # ------------------------------------------------------------- transport
    @property
    def available(self) -> bool:
        return bool(self._transport or self._token or self._use_gh)

    def _request(self, method: str, path: str, body: Optional[dict] = None) -> Tuple[dict, dict]:
        self.calls += 1
        if self._transport:
            status, headers, doc = self._transport(method, path, body)
            if status >= 400:
                raise GitHubError(str(doc.get("message") or path), status)
            return doc, headers or {}
        if self._use_gh:
            return self._gh(method, path, body)
        if self._token:
            return self._rest(method, path, body)
        raise GitHubError("GitHub 연결이 없습니다.", 401)

    def _rest(self, method: str, path: str, body: Optional[dict]) -> Tuple[dict, dict]:
        url = path if path.startswith("http") else API + path
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urlrequest.Request(url, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self._token}")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("User-Agent", "ai-workbench")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urlrequest.urlopen(req, timeout=self.timeout) as res:
                raw = res.read().decode("utf-8") or "{}"
                headers = {k.lower(): v for k, v in res.headers.items()}
                return json.loads(raw), headers
        except urlerror.HTTPError as exc:
            raw = exc.read().decode("utf-8", "ignore")
            try:
                doc = json.loads(raw) if raw else {}
            except ValueError:
                doc = {"message": raw[:200]}
            raise GitHubError(str(doc.get("message") or exc.reason), exc.code) from None
        except urlerror.URLError as exc:
            raise GitHubError(f"GitHub에 연결하지 못했습니다: {exc.reason}", 0) from None

    def _gh(self, method: str, path: str, body: Optional[dict]) -> Tuple[dict, dict]:
        cmd = ["gh", "api", path, "-X", method]
        payload = None
        if body is not None:
            cmd += ["--input", "-"]
            payload = json.dumps(body)
        try:
            res = subprocess.run(
                cmd, input=payload, capture_output=True, text=True, timeout=self.timeout + 10
            )
        except subprocess.TimeoutExpired:
            raise GitHubError("gh api 시간 초과", 0) from None
        if res.returncode != 0:
            tail = (res.stderr or "").strip().splitlines()
            message = tail[-1] if tail else "gh api 실패"
            status = 404 if "Not Found" in message else 0
            raise GitHubError(message, status)
        raw = res.stdout.strip() or "{}"
        try:
            return json.loads(raw), {}
        except ValueError:
            return {}, {}

    # ------------------------------------------------------------- cached GET
    def get(self, path: str, refresh: bool = False) -> Any:
        now = time.time()
        cached = self._cache.get(path)
        if cached and not refresh and now - cached[0] < self.cache_ttl:
            return cached[1]
        doc, _headers = self._request("GET", path)
        self._cache[path] = (now, doc)
        return doc

    def clear_cache(self) -> None:
        self._cache.clear()

    # ---------------------------------------------------------------- repos
    def repo(self, slug: str) -> Dict[str, Any]:
        return self.get(f"/repos/{slug}")

    def commits(self, slug: str, branch: str, limit: int = 4) -> List[Dict[str, Any]]:
        doc = self.get(f"/repos/{slug}/commits?sha={branch}&per_page={max(1, min(limit, 10))}")
        out = []
        for item in doc if isinstance(doc, list) else []:
            commit = item.get("commit") or {}
            author = commit.get("author") or {}
            out.append(
                {
                    "sha": (item.get("sha") or "")[:7],
                    "msg": (commit.get("message") or "").splitlines()[0][:120],
                    "at": author.get("date") or "",
                    "author": (author.get("name") or "")[:40],
                }
            )
        return out

    def open_pulls(self, slug: str) -> int:
        doc = self.get(f"/repos/{slug}/pulls?state=open&per_page=100")
        return len(doc) if isinstance(doc, list) else 0

    def snapshot(self, repos: List[str], branch: str = "main", refresh: bool = False) -> Dict[str, Any]:
        out = []
        for slug in repos:
            if slug.count("/") != 1:
                continue
            try:
                info = self.repo(slug)
                if refresh:
                    self.get(f"/repos/{slug}", refresh=True)
                out.append(
                    {
                        "slug": slug,
                        "name": info.get("name") or slug.split("/")[1],
                        "owner": (info.get("owner") or {}).get("login") or slug.split("/")[0],
                        "private": bool(info.get("private")),
                        "description": (info.get("description") or "").strip()[:160],
                        "pushedAt": info.get("pushed_at") or "",
                        "stars": info.get("stargazers_count") or 0,
                        "defaultBranch": info.get("default_branch") or "main",
                        "branch": branch,
                        "commits": self.commits(slug, branch),
                        "openPrs": self.open_pulls(slug),
                        "url": info.get("html_url") or f"https://github.com/{slug}",
                        "error": None,
                    }
                )
            except GitHubError as exc:
                out.append({"slug": slug, "error": str(exc), "status": exc.status, "commits": []})
        return {"repos": out, "allOk": all(not r.get("error") for r in out) if out else False}

    # ---------------------------------------------------------------- files
    def read_file(self, slug: str, path: str, ref: str = "main", refresh: bool = False) -> Optional[str]:
        doc = self.get(f"/repos/{slug}/contents/{path}?ref={ref}", refresh=refresh)
        if not isinstance(doc, dict) or doc.get("encoding") != "base64":
            return None
        try:
            return base64.b64decode(doc.get("content") or "").decode("utf-8", "replace")
        except Exception:
            return None

    def file_sha(self, slug: str, path: str, ref: str = "main") -> Optional[str]:
        try:
            doc = self.get(f"/repos/{slug}/contents/{path}?ref={ref}")
        except GitHubError as exc:
            if exc.status == 404:
                return None
            raise
        return doc.get("sha") if isinstance(doc, dict) else None

    def list_files(self, slug: str, path: str, ref: str = "main", refresh: bool = False) -> List[Dict[str, Any]]:
        try:
            doc = self.get(f"/repos/{slug}/contents/{path}?ref={ref}", refresh=refresh)
        except GitHubError as exc:
            if exc.status == 404:
                return []
            raise
        if not isinstance(doc, list):
            return []
        return [
            {"path": item.get("path"), "name": item.get("name"), "type": item.get("type"), "size": item.get("size")}
            for item in doc
        ]

    def put_file(
        self,
        slug: str,
        path: str,
        content: str,
        message: str,
        branch: str = "main",
        sha: Optional[str] = None,
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {
            "message": message[:200],
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if sha:
            body["sha"] = sha
        doc, _ = self._request("PUT", f"/repos/{slug}/contents/{path}", body)
        self.clear_cache()
        return doc

    def delete_file(self, slug: str, path: str, message: str, branch: str = "main") -> None:
        sha = self.file_sha(slug, path, branch)
        if not sha:
            return
        self._request(
            "DELETE",
            f"/repos/{slug}/contents/{path}",
            {"message": message[:200], "sha": sha, "branch": branch},
        )
        self.clear_cache()
