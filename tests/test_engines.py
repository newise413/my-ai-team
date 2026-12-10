import pytest

from server.config import ConfigError, load_engines


def test_engine_definitions():
    engines = load_engines()
    assert {"claude", "codex", "antigravity", "gemini", "custom"} <= set(engines)
    assert engines["claude"].skills == "CLAUDE.md"
    assert engines["codex"].skills == "AGENTS.md"
    assert engines["antigravity"].mode == "semi"


def test_engine_command_injects_prompt():
    engines = load_engines()
    argv = engines["claude"].command("do the thing")
    assert argv[0] == "claude"
    assert "do the thing" in argv
    assert all("{prompt}" not in a for a in argv)


def test_custom_engine_requires_command():
    engines = load_engines()
    with pytest.raises(ConfigError):
        engines["custom"].command("x", "")
    argv = engines["custom"].command("hello", "my-agent run {prompt}")
    assert argv == ["my-agent", "run", "hello"]
    argv2 = engines["custom"].command("hello", "my-agent run")
    assert argv2[-1] == "hello"


def test_availability_does_not_crash():
    engines = load_engines()
    assert all(isinstance(e.available(), bool) for e in engines.values())
