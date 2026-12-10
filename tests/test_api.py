import json


def test_health_and_config(client):
    assert client.get("/api/health").get_json()["ok"] is True
    cfg = client.get("/api/config").get_json()
    assert cfg["brand"]["name"] == "My AI Team"
    assert cfg["mode"] in ("demo", "local", "live")


def test_data_shape(client):
    doc = client.get("/api/data").get_json()
    for key in ("episodes", "bridge", "plans", "refs", "voice", "config", "ops", "campaigns", "routines", "radar", "today"):
        assert key in doc, key
    assert doc["mode"] == "demo"
    assert any(i["confirm"] for i in doc["bridge"]["items"])
    assert doc["config"]["engines"]["list"]


def test_answer_flow(client, config):
    data = client.get("/api/data").get_json()
    card = next(i for i in data["bridge"]["items"] if i["confirm"] and i["to"] == "owner")
    payload = {"id": card["id"], "answers": [{"qid": "copy", "ask": "확인", "value": "좋아요"}], "note": "진행", "by": "owner"}
    res = client.post("/api/answer", json=payload)
    assert res.status_code == 200, res.get_data()
    body = res.get_json()
    assert body["ok"] and body["mode"] == "demo"
    after = client.get("/api/data").get_json()
    item = next(i for i in after["bridge"]["items"] if i["id"] == card["id"])
    assert item["status"] in ("answered", "done")
    assert "좋아요" in item["result"]
    # answering twice is refused
    assert client.post("/api/answer", json=payload).status_code == 400


def test_answer_validation(client):
    assert client.post("/api/answer", json={"id": "../etc/passwd", "answers": [{"value": "x"}]}).status_code == 400
    assert client.post("/api/answer", json={"id": "T261211-1", "answers": []}).status_code == 400
    assert client.post("/api/answer", json={"id": "T999999-9", "answers": [{"value": "x"}]}).status_code == 400


def test_create_request(client):
    res = client.post("/api/requests", json={"title": "새 확인", "question": "확인 부탁", "kind": "approve", "to": "lead", "from": "owner"})
    assert res.status_code == 200
    doc = res.get_json()
    assert doc["id"].startswith("T")
    data = client.get("/api/data").get_json()
    assert any(i["id"] == doc["id"] for i in data["bridge"]["items"])


def test_campaign_toggle(client):
    camps = client.get("/api/campaigns").get_json()["campaigns"]
    camp = camps[0]
    index = next(i for i, item in enumerate(camp["checklist"]) if not item["done"])
    res = client.post(f"/api/campaigns/{camp['id']}/toggle", json={"index": index})
    assert res.status_code == 200
    assert res.get_json()["campaign"]["checklist"][index]["done"] is True
    assert client.post(f"/api/campaigns/{camp['id']}/toggle", json={"index": 99}).status_code == 400


def test_jobs_api(client):
    res = client.post("/api/jobs", json={"title": "테스트 발주", "prompt": "해 주세요", "engine": "claude"})
    assert res.status_code == 200
    job = res.get_json()["job"]
    assert job["state"] == "queued"
    listed = client.get("/api/jobs").get_json()
    assert any(j["id"] == job["id"] for j in listed["jobs"])
    assert client.post("/api/jobs", json={"title": "x"}).status_code == 400
    # run without an installed engine → failed, not a crash
    run = client.post(f"/api/jobs/{job['id']}/run")
    assert run.status_code == 200
    assert run.get_json()["job"]["state"] == "failed"


def test_workflows_and_routines_api(client):
    wf = client.get("/api/data").get_json()["config"]["workflows"][0]
    res = client.post(f"/api/workflows/{wf['id']}/run", json={})
    assert res.status_code == 200
    assert res.get_json()["job"]["kind"] == "workflow"
    routines = client.get("/api/routines").get_json()["routines"]
    rid = routines[0]["id"]
    assert client.post(f"/api/routines/{rid}/toggle", json={"enabled": True}).status_code == 200
    assert client.get("/api/routines").get_json()["routines"][0]["enabled"] is True
    assert client.post(f"/api/routines/{rid}/run", json={}).status_code == 200


def test_config_put(client):
    res = client.put("/api/config", json={"brand": {"name": "Team Beta"}, "engines": {"default": "codex"}})
    assert res.status_code == 200
    assert res.get_json()["brand"]["name"] == "Team Beta"
    assert client.get("/api/data").get_json()["config"]["engines"]["default"] == "codex"
    bad = client.put("/api/config", json={"repo": {"slug": "bad slug"}})
    assert bad.status_code == 400


def test_modules_put(client):
    res = client.put("/api/config", json={"modules": {"launch": False, "status": False}})
    assert res.status_code == 200
    mods = res.get_json()["modules"]
    assert mods["launch"] is False and mods["status"] is False
    assert client.get("/api/data").get_json()["config"]["modules"]["launch"] is False


def test_engines_and_status(client):
    engines = client.get("/api/engines").get_json()
    assert {e["key"] for e in engines["engines"]} >= {"claude", "codex", "antigravity"}
    status = client.get("/api/status").get_json()
    assert status["ok"] and "jobs" in status and "bridge" in status


def test_index_served(client):
    res = client.get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "My AI Team" in html and "data-view=\"launch\"" in html


def test_github_view_with_fake_transport(config):
    from server.app import create_app
    from server.github import GitHub

    calls = []

    def transport(method, path, body):
        calls.append(path)
        if path == "/repos/octocat/my-ai-team":
            return 200, {}, {"name": "my-ai-team", "owner": {"login": "octocat"}, "private": False,
                             "description": "demo", "pushed_at": "2026-12-11T00:00:00Z",
                             "stargazers_count": 3, "default_branch": "main",
                             "html_url": "https://github.com/octocat/my-ai-team"}
        if path.startswith("/repos/octocat/my-ai-team/commits"):
            return 200, {}, [{"sha": "abcdef1234", "commit": {"message": "first", "author": {"date": "2026-12-11T00:00:00Z", "name": "me"}}}]
        if path.startswith("/repos/octocat/my-ai-team/pulls"):
            return 200, {}, [{"number": 1}]
        return 404, {}, {"message": "Not Found"}

    config.update({"repo": {"slug": "octocat/my-ai-team"}})
    app = create_app(config, github=GitHub(transport=transport))
    c = app.test_client()
    res = c.get("/api/github")
    assert res.status_code == 200, res.get_data()
    doc = res.get_json()
    assert doc["ok"] is True and doc["allOk"] is True
    assert doc["repos"][0]["commits"][0]["sha"] == "abcdef1"
    assert doc["repos"][0]["openPrs"] == 1


def test_unknown_route(client):
    assert client.get("/api/nope").status_code == 404
