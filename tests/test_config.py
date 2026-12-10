import json

import pytest

from server.config import ConfigError, WorkbenchConfig
from server.schedule import validate_cron


def test_defaults_are_generic(config):
    pub = config.public()
    assert pub["brand"]["name"] == "My AI Team"
    assert pub["preset"] == "creator"
    assert pub["repo"]["slug"] == ""
    assert "ghp_" not in json.dumps(pub)
    assert pub["modules"]["bridge"] is True


def test_env_repo_splits_owner_and_name(data_dir):
    cfg = WorkbenchConfig.load(
        data_dir=data_dir,
        env={"WB_REPO": "octocat/my-ai-team", "WB_BRANCH": "trunk", "WB_DATA_DIR": str(data_dir)},
    )
    assert cfg.repo_slug == "octocat/my-ai-team"
    assert cfg.branch == "trunk"


def test_env_bad_repo_is_ignored(data_dir):
    cfg = WorkbenchConfig.load(
        data_dir=data_dir, env={"WB_REPO": "not a repo", "WB_DATA_DIR": str(data_dir)}
    )
    assert cfg.repo_slug == ""


def test_env_modules(data_dir):
    cfg = WorkbenchConfig.load(
        data_dir=data_dir, env={"WB_MODULES": "bridge,agents", "WB_DATA_DIR": str(data_dir)}
    )
    mods = cfg.modules
    assert mods["bridge"] and mods["agents"]
    assert not mods["launch"] and not mods["status"] and not mods["workflows"]


def test_update_persists_and_reloads(config):
    config.update({"brand": {"name": "Team Alpha"}, "owner": {"name": "Ella"}, "lead": {"name": "Chris"}})
    again = WorkbenchConfig.load(data_dir=config.data_dir, env={"WB_DATA_DIR": str(config.data_dir)})
    assert again.public()["brand"]["name"] == "Team Alpha"
    assert again.roles["ownerName"] == "Ella"
    assert again.roles["leadName"] == "Chris"


def test_repo_validation(config):
    with pytest.raises(ConfigError):
        config.update({"repo": {"slug": "nope"}})
    config.update({"repo": {"slug": "octocat/my-ai-team", "branch": "main"}})
    assert config.repo_slug == "octocat/my-ai-team"


def test_engine_validation(config):
    with pytest.raises(ConfigError):
        config.update({"engines": {"default": "gpt-9"}})
    config.update({"engines": {"default": "codex"}})
    assert config.default_engine == "codex"


def test_agent_model_and_machine_validation(config):
    with pytest.raises(ConfigError):
        config.update({"agents": [{"id": "x", "name": "X", "model": "nope", "machine": "local", "skills": []}]})
    with pytest.raises(ConfigError):
        config.update({"agents": [{"id": "x", "name": "X", "model": "claude", "machine": "mars", "skills": []}]})
    config.update({"agents": [{"id": "writer", "name": "작성", "role": "문서", "model": "codex", "machine": "cloud", "skills": ["AGENTS.md"]}]})
    assert config.agents()[0]["id"] == "writer"
    assert config.agents()[0]["modelLabel"] == "Codex"


def test_workflow_and_routine_validation(config):
    with pytest.raises(ConfigError):
        config.update({"workflows": [{"id": "bad", "name": "x", "mode": "serial", "steps": [{"agent": "ghost"}]}]})
    cfg = config.update(
        {
            "workflows": [
                {"id": "chain", "name": "chain", "mode": "serial", "steps": [{"agent": "planner", "task": "t"}]}
            ],
            "routines": [],
        }
    )
    assert cfg["workflows"][0]["steps"][0]["agentName"] == "기획"
    with pytest.raises(ConfigError):
        config.update({"routines": [{"id": "r", "name": "r", "schedule": "every day", "workflow": "chain"}]})
    config.update({"routines": [{"id": "week", "name": "주간", "schedule": "0 9 * * 1", "workflow": "chain", "enabled": True}]})
    assert config.routines()[0]["enabled"] is True


def test_preset_switch_changes_roles(config):
    config.update({"preset": "product"})
    roles = config.roles
    assert roles["ownerLabel"] == "프로덕트 오너"
    assert config.presets["product"]["stages"][0]["name"] == "스펙"


def test_cron_helper():
    assert validate_cron("0 9 * * 1")
    assert not validate_cron("0 25 * * *")
    assert not validate_cron("hello")
