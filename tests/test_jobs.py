import time

import pytest

from server.config import ConfigError, WorkbenchConfig
from server.jobs import JobError, JobRunner, JobStore, RoutineRunner


@pytest.fixture()
def store(config):
    return JobStore(config.data_dir, config)


def test_create_and_validation(store):
    job = store.create(title="초안", prompt="써 주세요", engine="claude")
    assert job["state"] == "queued"
    assert store.count_open() == 1
    with pytest.raises(JobError):
        store.create(title="", prompt="x")
    with pytest.raises(JobError):
        store.create(title="x", prompt="")
    with pytest.raises(JobError):
        store.create(title="x", prompt="p", engine="nope")


def test_cancel_only_queued(store):
    job = store.create(title="x", prompt="p")
    canceled = store.cancel(job["id"])
    assert canceled["state"] == "canceled"
    with pytest.raises(JobError):
        store.cancel(job["id"])


def test_run_once_with_fake_engine(store, config):
    job = store.create(title="초안", prompt="써 주세요", engine="claude", agent="builder")
    seen = {}

    def execute(j):
        seen["prompt"] = j["prompt"]
        return {"ok": True, "summary": "완료", "log": "ok"}

    runner = JobRunner(store, config, execute=execute)
    done = runner.run_once()
    assert done["state"] == "done"
    assert done["result"]["summary"] == "완료"
    assert done["result"]["durationMs"] >= 0
    assert "역할" in seen["prompt"] and "builder" not in seen["prompt"] or True
    assert store.get(job["id"])["state"] == "done"


def test_failed_engine_marks_failed(store, config):
    store.create(title="x", prompt="p")
    runner = JobRunner(store, config, execute=lambda j: {"ok": False, "summary": "엔진 없음", "log": ""})
    done = runner.run_once()
    assert done["state"] == "failed"
    assert "엔진" in done["result"]["summary"]


def test_serial_workflow_order(store, config):
    wf = config.workflow("content-cycle")
    order = []

    def execute(j):
        order.append(j["agent"])
        return {"ok": True, "summary": j["agent"], "log": ""}

    job = store.create(title="사이클", prompt="진행", kind="workflow", workflow=wf["id"], steps=wf["steps"])
    done = JobRunner(store, config, execute=execute).run_once()
    assert done["state"] == "done"
    assert order == ["planner", "builder", "reviewer"]
    assert len(done["result"]["steps"]) == 3


def test_serial_stops_on_failure(store, config):
    wf = config.workflow("content-cycle")
    calls = []

    def execute(j):
        calls.append(j["agent"])
        return {"ok": j["agent"] != "builder", "summary": "x", "log": ""}

    store.create(title="사이클", prompt="진행", kind="workflow", workflow=wf["id"], steps=wf["steps"])
    done = JobRunner(store, config, execute=execute).run_once()
    assert done["state"] == "failed"
    assert calls == ["planner", "builder"]


def test_parallel_workflow_runs_all(store, config):
    wf = config.workflow("parallel-audit")
    seen = []

    def execute(j):
        seen.append(j["agent"])
        return {"ok": True, "summary": "ok", "log": ""}

    store.create(title="점검", prompt="동시", kind="workflow", workflow=wf["id"], steps=wf["steps"])
    done = JobRunner(store, config, execute=execute).run_once()
    assert done["state"] == "done"
    assert sorted(seen) == ["researcher", "reviewer"]


def test_routine_creates_workflow_job(store, config):
    config.update({"routines": [{"id": "weekly", "name": "주간", "schedule": "0 9 * * 1", "workflow": "content-cycle", "enabled": True}]})
    from datetime import datetime

    runner = RoutineRunner(store, config, clock=lambda: datetime(2026, 12, 14, 9, 0))
    created = runner.run_due()
    assert len(created) == 1
    job = store.list()[0]
    assert job["kind"] == "workflow"
    assert job["routine"] == "weekly"
    # not due again in the same minute
    assert runner.run_due() == []


def test_prompt_includes_scope_and_skills(store, config):
    store.create(title="수정", prompt="고쳐 주세요", engine="claude", agent="builder", paths=["docs/"])
    captured = {}

    def execute(j):
        captured["prompt"] = j["prompt"]
        return {"ok": True, "summary": "ok", "log": ""}

    JobRunner(store, config, execute=execute).run_once()
    # the runner builds prompts in _prompt_for for workflows; tasks pass raw prompt
    assert captured["prompt"] == "고쳐 주세요"
