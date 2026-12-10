"""Configuration for AI Workbench.

Resolution order (later wins):

1. ``config/config.example.json`` — shipped defaults
2. ``config/presets.json`` — role labels, stages, gates, demo projects per preset
3. ``<data_dir>/config.json`` — what the setup wizard / settings panel save
4. environment variables (``WB_*``, ``GITHUB_TOKEN``) — deployment overrides

The browser never receives a token. ``public()`` is the only shape served to the UI.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .schedule import validate_cron

ROOT = Path(__file__).resolve().parent.parent
ENGINES_FILE = ROOT / "config" / "engines.json"
PRESETS_FILE = ROOT / "config" / "presets.json"
DEFAULT_CONFIG_FILE = ROOT / "config" / "config.example.json"

PRESET_KEYS = ("creator", "product", "consulting")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]{1,80}$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}$")
MAX_TEXT = 120
MAX_PROMPT = 4000


class ConfigError(ValueError):
    """Raised when a settings payload cannot be accepted."""


def load_dotenv(path: Path) -> Dict[str, str]:
    values: Dict[str, str] = {}
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key or key.startswith("export "):
            key = key[7:].strip() if key.startswith("export ") else key
        value = value.strip().strip('"').strip("'")
        if key:
            values[key] = value
    return values


def deep_merge(base: Any, extra: Any) -> Any:
    """Merge ``extra`` into a copy of ``base`` (dicts recurse, lists replace)."""
    if isinstance(base, dict) and isinstance(extra, dict):
        out = dict(base)
        for key, value in extra.items():
            out[key] = deep_merge(base[key], value) if key in base else copy.deepcopy(value)
        return out
    return copy.deepcopy(extra)


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _clean(text: Any, limit: int = MAX_TEXT) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:limit]


@dataclass
class Engine:
    key: str
    label: str
    bin: str
    args: List[str]
    mode: str
    skills: str
    docs: str
    note: str

    def available(self) -> bool:
        if self.key == "custom":
            return bool(os.environ.get("WB_CUSTOM_ENGINE_CMD", "").strip())
        return bool(self.bin) and shutil.which(self.bin) is not None

    def command(self, prompt: str, custom_cmd: str = "") -> List[str]:
        """Build argv for this engine. The prompt is always a single argument."""
        if self.key == "custom":
            template = (custom_cmd or os.environ.get("WB_CUSTOM_ENGINE_CMD", "")).strip()
            if not template:
                raise ConfigError("custom 엔진에는 WB_CUSTOM_ENGINE_CMD 가 필요합니다.")
            import shlex

            parts = shlex.split(template)
            if not any("{prompt}" in p for p in parts):
                parts.append(prompt)
                return parts
            return [p.replace("{prompt}", prompt) for p in parts]
        return [self.bin] + [a.replace("{prompt}", prompt) for a in self.args]

    def to_public(self) -> Dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "mode": self.mode,
            "skills": self.skills,
            "docs": self.docs,
            "note": self.note,
            "installed": self.available(),
        }


def load_engines() -> Dict[str, Engine]:
    doc = _read_json(ENGINES_FILE)
    engines: Dict[str, Engine] = {}
    for item in doc.get("engines") or []:
        try:
            engine = Engine(
                key=str(item["key"]),
                label=str(item.get("label") or item["key"]),
                bin=str(item.get("bin") or ""),
                args=[str(a) for a in item.get("args") or []],
                mode=str(item.get("mode") or "auto"),
                skills=str(item.get("skills") or "AGENTS.md"),
                docs=str(item.get("docs") or ""),
                note=str(item.get("note") or ""),
            )
        except (KeyError, TypeError):
            continue
        engines[engine.key] = engine
    return engines


def load_presets() -> Dict[str, Dict[str, Any]]:
    doc = _read_json(PRESETS_FILE)
    out: Dict[str, Dict[str, Any]] = {}
    for preset in doc.get("presets") or []:
        key = str(preset.get("key") or "")
        if key:
            out[key] = preset
    return out


def _get(doc: Dict[str, Any], path: str, default: Any = None) -> Any:
    node: Any = doc
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def _set(doc: Dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    node = doc
    for part in parts[:-1]:
        nxt = node.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            node[part] = nxt
        node = nxt
    node[parts[-1]] = value


ENV_MAP = {
    "WB_PRESET": "preset",
    "WB_BRAND": "brand.name",
    "WB_TAGLINE": "brand.tagline",
    "WB_OWNER_NAME": "owner.name",
    "WB_OWNER_HANDLE": "owner.handle",
    "WB_OWNER_TITLE": "owner.title",
    "WB_LEAD_NAME": "lead.name",
    "WB_LEAD_HANDLE": "lead.handle",
    "WB_LEAD_TITLE": "lead.title",
    "WB_REPO": "repo.owner",
    "WB_BRANCH": "repo.branch",
    "WB_BRIDGE_PATH": "repo.bridgePath",
    "WB_DEFAULT_ENGINE": "engines.default",
    "WB_HOST": "runtime.host",
    "WB_PORT": "runtime.port",
}


class WorkbenchConfig:
    """Merged configuration plus small accessors used by the server."""

    def __init__(
        self,
        data: Dict[str, Any],
        data_dir: Path,
        env: Dict[str, str],
        engines: Dict[str, Engine],
        presets: Dict[str, Dict[str, Any]],
    ) -> None:
        self._data = data
        self.data_dir = Path(data_dir)
        self.env = env
        self.engines = engines
        self.presets = presets

    # ------------------------------------------------------------------ load
    @classmethod
    def load(
        cls,
        data_dir: Optional[Path | str] = None,
        env: Optional[Dict[str, str]] = None,
        root: Path = ROOT,
    ) -> "WorkbenchConfig":
        env_map = dict(os.environ)
        env_map.update(load_dotenv(Path(root) / ".env"))
        if env:
            env_map.update({k: v for k, v in env.items() if v is not None})

        data_dir = Path(data_dir or env_map.get("WB_DATA_DIR") or (Path(root) / "data"))
        base = _read_json(DEFAULT_CONFIG_FILE)
        base.setdefault("version", 1)
        saved = _read_json(data_dir / "config.json")
        data = deep_merge(base, saved)

        for env_key, path in ENV_MAP.items():
            value = env_map.get(env_key)
            if value is None or value == "":
                continue
            if path == "repo.owner":
                # WB_REPO is "owner/name" — split into the two repo fields.
                if REPO_RE.match(str(value)):
                    owner, name = str(value).split("/", 1)
                    _set(data, "repo.owner", owner)
                    _set(data, "repo.name", name)
                continue
            if path == "runtime.port":
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    continue
            _set(data, path, value)

        watch = env_map.get("WB_WATCH")
        if watch:
            data.setdefault("repo", {})["watch"] = [
                w.strip() for w in watch.split(",") if w.strip()
            ]

        cfg = cls(data, data_dir, env_map, load_engines(), load_presets())
        cfg._normalize()
        return cfg

    def _normalize(self) -> None:
        if not self._data.get("preset") or self._data["preset"] not in self.presets:
            self._data["preset"] = "creator"
        if not self._data.get("engines", {}).get("default") in self.engines:
            self._data.setdefault("engines", {})["default"] = "claude"
        repo = self._data.setdefault("repo", {})
        repo["branch"] = _clean(repo.get("branch") or "main", 80) or "main"
        repo["bridgePath"] = (repo.get("bridgePath") or "bridge").strip("/ ") or "bridge"

    # ------------------------------------------------------------- accessors
    @property
    def data(self) -> Dict[str, Any]:
        return self._data

    @property
    def preset_key(self) -> str:
        return str(self._data.get("preset") or "creator")

    @property
    def preset(self) -> Dict[str, Any]:
        return self.presets.get(self.preset_key) or {}

    @property
    def roles(self) -> Dict[str, str]:
        preset_roles = self.preset.get("roles") or {}
        out = {
            "ownerLabel": _clean(preset_roles.get("ownerLabel") or "오너", 30),
            "ownerTitle": _clean(preset_roles.get("ownerTitle") or "의사결정자", 40),
            "leadLabel": _clean(preset_roles.get("leadLabel") or "리드", 30),
            "leadTitle": _clean(preset_roles.get("leadTitle") or "실행 담당", 40),
            "agentLabel": _clean(preset_roles.get("agentLabel") or "AI 에이전트", 30),
        }
        # Explicit owner/lead names win over preset labels in the UI headline.
        out["ownerName"] = _clean(_get(self._data, "owner.name") or out["ownerLabel"], 40)
        out["leadName"] = _clean(_get(self._data, "lead.name") or out["leadLabel"], 40)
        return out

    @property
    def repo_slug(self) -> str:
        owner = _clean(_get(self._data, "repo.owner"), 60)
        name = _clean(_get(self._data, "repo.name"), 80)
        return f"{owner}/{name}" if owner and name else ""

    @property
    def branch(self) -> str:
        return str(_get(self._data, "repo.branch") or "main")

    @property
    def bridge_path(self) -> str:
        return str(_get(self._data, "repo.bridgePath") or "bridge").strip("/ ")

    @property
    def bridge_dir(self) -> Optional[Path]:
        """Local bridge checkout, when the operator points us at one."""
        raw = self.env.get("WB_BRIDGE_DIR")
        if not raw:
            return None
        path = Path(raw).expanduser()
        return path if path.is_dir() else None

    @property
    def github_token(self) -> str:
        return (self.env.get("GITHUB_TOKEN") or self.env.get("GH_TOKEN") or "").strip()

    @property
    def modules(self) -> Dict[str, bool]:
        raw = self._data.get("modules") or {}
        keys = ("bridge", "agents", "workflows", "launch", "status")
        out = {key: bool(raw.get(key, True)) for key in keys}
        env = self.env.get("WB_MODULES", "")
        if env:
            chosen = {p.strip() for p in env.split(",") if p.strip()}
            if chosen:
                out = {key: (key in chosen) for key in keys}
                out["bridge"] = out["bridge"] or "bridge" in chosen
        return out

    @property
    def default_engine(self) -> str:
        return str(_get(self._data, "engines.default") or "claude")

    @property
    def custom_engine_cmd(self) -> str:
        return self.env.get("WB_CUSTOM_ENGINE_CMD", "").strip()

    @property
    def host(self) -> str:
        return str(_get(self._data, "runtime.host") or "127.0.0.1")

    @property
    def port(self) -> int:
        try:
            return int(_get(self._data, "runtime.port") or 8787)
        except (TypeError, ValueError):
            return 8787

    @property
    def watch_repos(self) -> List[str]:
        repos = []
        if self.repo_slug:
            repos.append(self.repo_slug)
        for item in _get(self._data, "repo.watch") or []:
            item = str(item).strip()
            if REPO_RE.match(item) and item not in repos:
                repos.append(item)
        return repos[:8]

    def engine(self, key: Optional[str] = None) -> Engine:
        key = (key or self.default_engine).strip()
        engine = self.engines.get(key)
        if not engine:
            raise ConfigError(f"알 수 없는 엔진입니다: {key}")
        return engine

    def agents(self) -> List[Dict[str, Any]]:
        out = []
        for agent in self._data.get("agents") or []:
            if not isinstance(agent, dict) or not agent.get("id"):
                continue
            out.append(self._agent_dict(agent))
        return out

    def _agent_dict(self, agent: Dict[str, Any]) -> Dict[str, Any]:
        model = str(agent.get("model") or self.default_engine)
        engine = self.engines.get(model)
        machine = str(agent.get("machine") or "local")
        return {
            "id": str(agent.get("id")),
            "name": _clean(agent.get("name") or agent.get("id"), 40),
            "role": _clean(agent.get("role"), 80),
            "model": model,
            "modelLabel": engine.label if engine else model,
            "machine": machine,
            "skills": [str(s) for s in agent.get("skills") or []],
        }

    def agent(self, agent_id: str) -> Optional[Dict[str, Any]]:
        for agent in self.agents():
            if agent["id"] == agent_id:
                return agent
        return None

    def workflows(self) -> List[Dict[str, Any]]:
        out = []
        for wf in self._data.get("workflows") or []:
            if not isinstance(wf, dict) or not wf.get("id"):
                continue
            steps = []
            for step in wf.get("steps") or []:
                if not isinstance(step, dict):
                    continue
                agent = self.agent(str(step.get("agent") or ""))
                steps.append(
                    {
                        "agent": agent["id"] if agent else str(step.get("agent") or ""),
                        "agentName": agent["name"] if agent else str(step.get("agent") or "?"),
                        "model": agent["model"] if agent else self.default_engine,
                        "machine": agent["machine"] if agent else "local",
                        "task": _clean(step.get("task"), 300),
                    }
                )
            out.append(
                {
                    "id": str(wf["id"]),
                    "name": _clean(wf.get("name") or wf["id"], 60),
                    "mode": "parallel" if wf.get("mode") == "parallel" else "serial",
                    "note": _clean(wf.get("note"), 200),
                    "steps": steps,
                }
            )
        return out

    def workflow(self, workflow_id: str) -> Optional[Dict[str, Any]]:
        for wf in self.workflows():
            if wf["id"] == workflow_id:
                return wf
        return None

    def routines(self) -> List[Dict[str, Any]]:
        out = []
        for routine in self._data.get("routines") or []:
            if not isinstance(routine, dict) or not routine.get("id"):
                continue
            out.append(
                {
                    "id": str(routine["id"]),
                    "name": _clean(routine.get("name") or routine["id"], 60),
                    "schedule": str(routine.get("schedule") or ""),
                    "workflow": str(routine.get("workflow") or ""),
                    "enabled": bool(routine.get("enabled")),
                    "note": _clean(routine.get("note"), 200),
                }
            )
        return out

    def machines(self) -> List[Dict[str, Any]]:
        return [
            {
                "id": str(m.get("id")),
                "name": _clean(m.get("name") or m.get("id"), 40),
                "kind": str(m.get("kind") or "local"),
                "note": _clean(m.get("note"), 120),
            }
            for m in self._data.get("machines") or []
            if isinstance(m, dict) and m.get("id")
        ]

    # ---------------------------------------------------------------- public
    def public(self) -> Dict[str, Any]:
        preset = self.preset
        labels = dict(preset.get("labels") or {})
        return {
            "ok": True,
            "version": str(self._data.get("version") or 1),
            "preset": self.preset_key,
            "presets": [
                {
                    "key": key,
                    "label": p.get("label") or key,
                    "hint": p.get("hint") or "",
                }
                for key, p in self.presets.items()
            ],
            "brand": {
                "name": _clean(_get(self._data, "brand.name") or "AI Workbench", 60),
                "tagline": _clean(_get(self._data, "brand.tagline"), 100),
            },
            "roles": self.roles,
            "labels": {
                "board": labels.get("board") or "프로젝트 보드",
                "requests": labels.get("requests") or "확인 요청",
                "jobs": labels.get("jobs") or "작업 발주",
            },
            "stages": preset.get("stages") or [],
            "gates": preset.get("gates") or [],
            "kpi": preset.get("kpi") or [],
            "repo": {
                "slug": self.repo_slug,
                "owner": _get(self._data, "repo.owner") or "",
                "name": _get(self._data, "repo.name") or "",
                "branch": self.branch,
                "bridgePath": self.bridge_path,
                "watch": self.watch_repos,
            },
            "engines": {
                "default": self.default_engine,
                "list": [e.to_public() for e in self.engines.values()],
            },
            "modules": self.modules,
            "agents": self.agents(),
            "workflows": self.workflows(),
            "routines": self.routines(),
            "machines": self.machines(),
            "features": {
                "github": bool(self.repo_slug),
                "token": bool(self.github_token or _gh_token_present()),
                "bridgeDir": bool(self.bridge_dir),
                "worker": True,
            },
        }

    # ---------------------------------------------------------------- update
    def update(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Validate a settings payload and persist it to ``<data_dir>/config.json``."""
        if not isinstance(payload, dict):
            raise ConfigError("설정은 JSON 객체여야 합니다.")
        merged = copy.deepcopy(self._data)
        self._apply_payload(merged, payload)

        candidate = WorkbenchConfig(
            merged, self.data_dir, self.env, self.engines, self.presets
        )
        candidate._normalize()
        candidate._validate_all()

        self.data_dir.mkdir(parents=True, exist_ok=True)
        target = self.data_dir / "config.json"
        tmp = target.with_suffix(".json.tmp")
        saved = {
            "version": merged.get("version") or 1,
            "preset": candidate.preset_key,
            "brand": merged.get("brand"),
            "owner": merged.get("owner"),
            "lead": merged.get("lead"),
            "repo": merged.get("repo"),
            "engines": merged.get("engines"),
            "machines": merged.get("machines"),
            "modules": merged.get("modules"),
            "agents": merged.get("agents"),
            "workflows": merged.get("workflows"),
            "routines": merged.get("routines"),
            "runtime": merged.get("runtime"),
        }
        tmp.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, target)
        self._data = candidate._data
        return self.public()

    def _apply_payload(self, target: Dict[str, Any], payload: Dict[str, Any]) -> None:
        if "preset" in payload:
            preset = str(payload["preset"])
            if preset not in self.presets:
                raise ConfigError(f"프리셋은 {', '.join(self.presets)} 중 하나여야 합니다.")
            target["preset"] = preset

        for key in ("brand", "owner", "lead"):
            block = payload.get(key)
            if block is None:
                continue
            if not isinstance(block, dict):
                raise ConfigError(f"{key} 항목이 올바르지 않습니다.")
            for field in ("name", "tagline", "handle", "title"):
                if field in block:
                    value = _clean(block[field], MAX_TEXT)
                    target.setdefault(key, {})[field] = value

        if "repo" in payload:
            repo = payload["repo"]
            if not isinstance(repo, dict):
                raise ConfigError("repo 항목이 올바르지 않습니다.")
            slug = _clean(repo.get("slug"), 140)
            if slug:
                if not REPO_RE.match(slug):
                    raise ConfigError("저장소는 owner/name 형식이어야 합니다.")
                owner, name = slug.split("/", 1)
                target.setdefault("repo", {})["owner"] = owner
                target["repo"]["name"] = name
            elif "owner" in repo or "name" in repo:
                target.setdefault("repo", {})["owner"] = _clean(repo.get("owner"), 60)
                target["repo"]["name"] = _clean(repo.get("name"), 80)
            if "branch" in repo:
                branch = _clean(repo.get("branch"), 80)
                if not BRANCH_RE.match(branch):
                    raise ConfigError("브랜치 이름이 올바르지 않습니다.")
                target.setdefault("repo", {})["branch"] = branch
            if "bridgePath" in repo:
                path = _clean(repo.get("bridgePath"), 80).strip("/ ")
                if not path or ".." in path:
                    raise ConfigError("브리지 경로가 올바르지 않습니다.")
                target.setdefault("repo", {})["bridgePath"] = path

        if "engines" in payload:
            engines = payload["engines"]
            if not isinstance(engines, dict):
                raise ConfigError("engines 항목이 올바르지 않습니다.")
            if "default" in engines:
                key = str(engines["default"])
                if key not in self.engines:
                    raise ConfigError(f"엔진은 {', '.join(self.engines)} 중 하나여야 합니다.")
                target.setdefault("engines", {})["default"] = key

        if "machines" in payload:
            target["machines"] = self._normalize_machines(payload["machines"])
        if "modules" in payload:
            target["modules"] = self._normalize_modules(payload["modules"])
        if "agents" in payload:
            target["agents"] = self._normalize_agents(payload["agents"], target)
        if "workflows" in payload:
            target["workflows"] = self._normalize_workflows(payload["workflows"], target)
        if "routines" in payload:
            target["routines"] = self._normalize_routines(payload["routines"], target)

    def _normalize_modules(self, raw: Any) -> Dict[str, bool]:
        if not isinstance(raw, dict):
            raise ConfigError("modules 는 객체여야 합니다.")
        allowed = ("bridge", "agents", "workflows", "launch", "status")
        current = self._data.get("modules") or {}
        out = {key: bool(current.get(key, True)) for key in allowed}
        for key in allowed:
            if key in raw:
                out[key] = bool(raw[key])
        return out

    def _normalize_machines(self, items: Any) -> List[Dict[str, Any]]:
        if not isinstance(items, list) or len(items) > 12:
            raise ConfigError("머신은 최대 12개까지 등록할 수 있습니다.")
        out = []
        for item in items:
            if not isinstance(item, dict):
                raise ConfigError("머신 항목이 올바르지 않습니다.")
            mid = _clean(item.get("id"), 32).lower()
            if not SLUG_RE.match(mid or ""):
                raise ConfigError("머신 id는 영문 소문자·숫자·하이픈 2~32자입니다.")
            out.append(
                {
                    "id": mid,
                    "name": _clean(item.get("name") or mid, 40),
                    "kind": "cloud" if item.get("kind") == "cloud" else "local",
                    "note": _clean(item.get("note"), 120),
                }
            )
        return out

    def _normalize_agents(self, items: Any, target: Dict[str, Any]) -> List[Dict[str, Any]]:
        if not isinstance(items, list) or len(items) > 24:
            raise ConfigError("에이전트는 최대 24개까지 등록할 수 있습니다.")
        machines = {m["id"] for m in (target.get("machines") or self._data.get("machines") or [])}
        out = []
        seen = set()
        for item in items:
            if not isinstance(item, dict):
                raise ConfigError("에이전트 항목이 올바르지 않습니다.")
            aid = _clean(item.get("id"), 32).lower()
            if not SLUG_RE.match(aid or ""):
                raise ConfigError("에이전트 id는 영문 소문자·숫자·하이픈 2~32자입니다.")
            if aid in seen:
                raise ConfigError(f"에이전트 id가 중복됩니다: {aid}")
            seen.add(aid)
            model = str(item.get("model") or self.default_engine)
            if model not in self.engines:
                raise ConfigError(f"에이전트 {aid}의 모델이 올바르지 않습니다: {model}")
            machine = _clean(item.get("machine"), 32).lower() or "local"
            if machines and machine not in machines:
                raise ConfigError(f"에이전트 {aid}의 머신이 올바르지 않습니다: {machine}")
            skills = item.get("skills") or []
            if not isinstance(skills, list):
                raise ConfigError(f"에이전트 {aid}의 스킬 목록이 올바르지 않습니다.")
            out.append(
                {
                    "id": aid,
                    "name": _clean(item.get("name") or aid, 40),
                    "role": _clean(item.get("role"), 80),
                    "model": model,
                    "machine": machine,
                    "skills": [_clean(s, 80) for s in skills[:8] if _clean(s, 80)],
                }
            )
        return out

    def _normalize_workflows(self, items: Any, target: Dict[str, Any]) -> List[Dict[str, Any]]:
        if not isinstance(items, list) or len(items) > 24:
            raise ConfigError("워크플로우는 최대 24개까지 등록할 수 있습니다.")
        agents = {a["id"] for a in (target.get("agents") or self._data.get("agents") or [])}
        out = []
        seen = set()
        for item in items:
            if not isinstance(item, dict):
                raise ConfigError("워크플로우 항목이 올바르지 않습니다.")
            wid = _clean(item.get("id"), 32).lower()
            if not SLUG_RE.match(wid or ""):
                raise ConfigError("워크플로우 id는 영문 소문자·숫자·하이픈 2~32자입니다.")
            if wid in seen:
                raise ConfigError(f"워크플로우 id가 중복됩니다: {wid}")
            seen.add(wid)
            steps = item.get("steps") or []
            if not isinstance(steps, list) or not steps or len(steps) > 12:
                raise ConfigError(f"워크플로우 {wid}에는 1~12개의 단계가 필요합니다.")
            norm_steps = []
            for step in steps:
                if not isinstance(step, dict):
                    raise ConfigError("워크플로우 단계가 올바르지 않습니다.")
                agent = _clean(step.get("agent"), 32).lower()
                if agents and agent not in agents:
                    raise ConfigError(f"워크플로우 {wid}의 에이전트가 없습니다: {agent}")
                norm_steps.append(
                    {"agent": agent, "task": _clean(step.get("task"), 300)}
                )
            out.append(
                {
                    "id": wid,
                    "name": _clean(item.get("name") or wid, 60),
                    "mode": "parallel" if item.get("mode") == "parallel" else "serial",
                    "note": _clean(item.get("note"), 200),
                    "steps": norm_steps,
                }
            )
        return out

    def _normalize_routines(self, items: Any, target: Dict[str, Any]) -> List[Dict[str, Any]]:
        if not isinstance(items, list) or len(items) > 24:
            raise ConfigError("루틴은 최대 24개까지 등록할 수 있습니다.")
        workflows = {w["id"] for w in (target.get("workflows") or self._data.get("workflows") or [])}
        out = []
        seen = set()
        for item in items:
            if not isinstance(item, dict):
                raise ConfigError("루틴 항목이 올바르지 않습니다.")
            rid = _clean(item.get("id"), 32).lower()
            if not SLUG_RE.match(rid or ""):
                raise ConfigError("루틴 id는 영문 소문자·숫자·하이픈 2~32자입니다.")
            if rid in seen:
                raise ConfigError(f"루틴 id가 중복됩니다: {rid}")
            seen.add(rid)
            schedule = _clean(item.get("schedule"), 40)
            if not validate_cron(schedule):
                raise ConfigError(f"루틴 {rid}의 스케줄이 올바르지 않습니다(예: 0 9 * * 1).")
            workflow = _clean(item.get("workflow"), 32).lower()
            if workflows and workflow not in workflows:
                raise ConfigError(f"루틴 {rid}의 워크플로우가 없습니다: {workflow}")
            out.append(
                {
                    "id": rid,
                    "name": _clean(item.get("name") or rid, 60),
                    "schedule": schedule,
                    "workflow": workflow,
                    "enabled": bool(item.get("enabled")),
                    "note": _clean(item.get("note"), 200),
                }
            )
        return out

    def _validate_all(self) -> None:
        if self._data.get("agents") is not None and not isinstance(self._data["agents"], list):
            raise ConfigError("agents 는 목록이어야 합니다.")
        for wf in self.workflows():
            if not wf["steps"]:
                raise ConfigError(f"워크플로우 {wf['id']}에 단계가 없습니다.")
        for routine in self.routines():
            if routine["workflow"] and not self.workflow(routine["workflow"]):
                raise ConfigError(f"루틴 {routine['id']}의 워크플로우가 없습니다.")
            if routine["schedule"] and not validate_cron(routine["schedule"]):
                raise ConfigError(f"루틴 {routine['id']}의 스케줄이 올바르지 않습니다.")

    # -------------------------------------------------------------- demo data
    def demo_projects(self) -> List[Dict[str, Any]]:
        return copy.deepcopy(self.preset.get("projects") or [])

    def demo_requests(self) -> List[Dict[str, Any]]:
        return copy.deepcopy(self.preset.get("requests") or [])


_GH_TOKEN_CACHE: Dict[str, Any] = {"at": 0.0, "value": ""}


def _gh_token_present() -> bool:
    """Whether the local ``gh`` CLI can reach GitHub (cached for a minute)."""
    import subprocess
    import time

    now = time.time()
    if now - float(_GH_TOKEN_CACHE["at"]) < 60:
        return bool(_GH_TOKEN_CACHE["value"])
    ok = False
    if shutil.which("gh"):
        try:
            res = subprocess.run(
                ["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, timeout=8
            )
            ok = res.returncode == 0 and bool((res.stdout or "").strip())
        except Exception:
            ok = False
    _GH_TOKEN_CACHE.update({"at": now, "value": "1" if ok else ""})
    return ok


def gh_cli_token() -> str:
    """Return the ``gh`` CLI token, or an empty string. Never logged or served."""
    import subprocess

    if not shutil.which("gh"):
        return ""
    try:
        res = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=5)
    except Exception:
        return ""
    return (res.stdout or "").strip() if res.returncode == 0 else ""
