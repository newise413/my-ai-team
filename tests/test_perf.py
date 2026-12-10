import time

import pytest


def test_data_latency(client):
    client.get("/api/data")  # warm
    start = time.perf_counter()
    for _ in range(10):
        assert client.get("/api/data").status_code == 200
    avg = (time.perf_counter() - start) / 10
    assert avg < 0.20, f"/api/data 평균 {avg*1000:.0f}ms"


def test_board_latency(client):
    client.get("/api/board")
    start = time.perf_counter()
    for _ in range(10):
        client.get("/api/board")
    avg = (time.perf_counter() - start) / 10
    assert avg < 0.15, f"/api/board 평균 {avg*1000:.0f}ms"


def test_page_size_and_startup(client):
    page = client.get("/")
    assert len(page.data) < 400_000
    start = time.perf_counter()
    client.get("/api/health")
    assert time.perf_counter() - start < 0.5


def test_many_requests_stay_fast(client):
    start = time.perf_counter()
    for _ in range(60):
        client.get("/api/data")
    total = time.perf_counter() - start
    assert total < 12, f"60회 {total:.1f}s"


def test_large_bridge_is_bounded(config, tmp_path):
    """200 requests should still shape quickly (read cap is 60 files)."""
    from server.board import BoardService
    from server.github import GitHub
    from server.jobs import JobStore

    files = {}
    for i in range(200):
        files[f"bridge/inbox/owner/T2612{i%28+1:02d}-{i%9+1}_x{i}.md"] = f"""---
id: T2612{i%28+1:02d}-{i%9+1}
title: 요청 {i}
from: lead
to: owner
created: 2026-12-11
status: open
kind: question
---
## 요청
내용 {i}
"""
    config.update({"repo": {"slug": "octocat/my-ai-team"}})

    class Many:
        available = True

        def list_files(self, slug, path, ref="main", refresh=False):
            prefix = path + "/"
            return [{"path": k, "name": k.split("/")[-1], "type": "file"} for k in files if k.startswith(prefix)]

        def read_file(self, slug, path, ref="main", refresh=False):
            return files.get(path)

        def file_sha(self, *a, **k):
            return "sha"

        def put_file(self, *a, **k):
            return {}

    service = BoardService(config, JobStore(config.data_dir, config), Many())
    start = time.perf_counter()
    tasks = service.tasks()
    took = time.perf_counter() - start
    assert len(tasks) <= 60
    assert took < 2.0, f"{took:.2f}s"
