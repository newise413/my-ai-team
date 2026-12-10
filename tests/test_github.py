import base64

import pytest

from server.github import GitHub, GitHubError


def test_no_backend(monkeypatch):
    g = GitHub(use_gh=False, token="")
    assert g.available is False
    with pytest.raises(GitHubError):
        g.repo("octocat/x")


def test_transport_and_cache():
    calls = []

    def transport(method, path, body):
        calls.append((method, path))
        return 200, {}, {"name": "x", "full_name": "octocat/x"}

    g = GitHub(transport=transport, cache_ttl=60)
    assert g.available is True
    g.repo("octocat/x")
    g.repo("octocat/x")
    assert len(calls) == 1
    g.repo("octocat/x")
    g.get("/repos/octocat/x", refresh=True)
    assert len(calls) == 2


def test_read_file_decodes():
    content = base64.b64encode("hello".encode()).decode()

    def transport(method, path, body):
        return 200, {}, {"encoding": "base64", "content": content}

    g = GitHub(transport=transport)
    assert g.read_file("octocat/x", "a.md") == "hello"


def test_http_error_becomes_github_error():
    def transport(method, path, body):
        return 404, {}, {"message": "Not Found"}

    g = GitHub(transport=transport)
    with pytest.raises(GitHubError) as err:
        g.repo("octocat/missing")
    assert err.value.status == 404


def test_snapshot_shapes_commits():
    def transport(method, path, body):
        if path == "/repos/octocat/x":
            return 200, {}, {"name": "x", "owner": {"login": "octocat"}, "default_branch": "main",
                             "pushed_at": "2026-12-11T00:00:00Z", "stargazers_count": 1,
                             "html_url": "https://github.com/octocat/x"}
        if path.startswith("/repos/octocat/x/commits"):
            return 200, {}, [{"sha": "1234567890", "commit": {"message": "first line\nsecond", "author": {"date": "2026-12-11T00:00:00Z", "name": "me"}}}]
        return 200, {}, []

    snap = GitHub(transport=transport).snapshot(["octocat/x"], "main")
    assert snap["allOk"] is True
    repo = snap["repos"][0]
    assert repo["commits"][0]["sha"] == "1234567"
    assert repo["commits"][0]["msg"] == "first line"


def test_snapshot_reports_error_per_repo():
    def transport(method, path, body):
        return 500, {}, {"message": "boom"}

    snap = GitHub(transport=transport).snapshot(["octocat/x"], "main")
    assert snap["allOk"] is False
    assert snap["repos"][0]["error"] == "boom"
