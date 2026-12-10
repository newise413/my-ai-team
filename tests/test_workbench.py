import json

from server.board import BoardService
from server.github import GitHub
from server.jobs import JobStore
from server.workbench import build_data, load_campaigns, sample_data, toggle_campaign


def test_sample_data_shape():
    doc = sample_data("creator")
    assert doc["episodes"]["active"] == "EP2"
    assert len(doc["episodes"]["episodes"]) == 3
    assert doc["config"]["engines"]["list"]
    assert "campaigns" in doc


def test_preset_reshape():
    product = sample_data("product")
    assert product["stages"][0]["name"] == "스펙"
    assert product["episodes"]["episodes"][0]["title"] == "v1.4 설정 화면"
    consulting = sample_data("consulting")
    assert consulting["stages"][0]["name"] == "진단"


def test_build_data_merges_bridge(config, sample):
    store = JobStore(config.data_dir, config)
    service = BoardService(config, store, GitHub(use_gh=False))
    doc = build_data(config, service, store)
    ids = [item["id"] for item in doc["bridge"]["items"]]
    assert ids, "demo bridge should be seeded"
    assert all("box" in item for item in doc["bridge"]["items"])
    assert doc["config"]["brand"]["name"] == "My AI Team"
    assert doc["ops"]["mode"] == "demo"
    assert len(doc["campaigns"]) == 2


def test_live_bridge_items(config, fake_github):
    config.update({"repo": {"slug": "octocat/my-ai-team", "branch": "main"}})
    fake_github.files["bridge/inbox/owner/T261211-1_check.md"] = """---
id: T261211-1
title: 확인 부탁
from: lead
to: owner
created: 2026-12-11
status: open
kind: question
---
## 요청
이대로 갈까요?

## 확인
```confirm
{"why":"마지막 확인","questions":[{"id":"ok","type":"ack","ask":"확인"}]}
```
"""
    store = JobStore(config.data_dir, config)
    service = BoardService(config, store, fake_github)
    assert service.mode == "live"
    doc = build_data(config, service, store)
    item = doc["bridge"]["items"][0]
    assert item["id"] == "T261211-1"
    assert item["box"] == "owner"
    assert item["confirm"]["why"] == "마지막 확인"
    assert item["title"] == "확인 부탁"


def test_campaign_toggle_persists(config):
    camps = load_campaigns(config)
    camp = camps[0]
    idx = next(i for i, item in enumerate(camp["checklist"]) if not item["done"])
    out = toggle_campaign(config, camp["id"], idx)
    assert out["done"] >= 1
    again = load_campaigns(config)
    assert again[0]["checklist"][idx]["done"] is True
    # stage completion follows its items
    stage = next(s for s in again[0]["stages"] if s["name"] == again[0]["checklist"][idx]["group"])
    members = [it for it in again[0]["checklist"] if it["group"] == stage["name"]]
    assert stage["done"] == all(it["done"] for it in members)


def test_ops_snapshot(config):
    from server.workbench import ops_snapshot

    store = JobStore(config.data_dir, config)
    service = BoardService(config, store, GitHub(use_gh=False))
    store.create(title="x", prompt="y")
    snap = ops_snapshot(config, service, store)
    assert snap["jobs"]["queued"] == 1
    assert snap["bridge"]["mode"] == "demo"
    assert snap["agents"][0]["installed"] in (True, False)
