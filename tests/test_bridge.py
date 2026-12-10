from datetime import datetime, timezone, timedelta

import pytest

from server import bridge
from server.schedule import due, next_run, describe

KST = timezone(timedelta(hours=9))
SAMPLE = """---
id: T261211-1
title: 썸네일 A/B 중 하나를 골라 주세요
from: lead
to: owner
created: 2026-12-11
status: open
kind: choice
project: EP2
---
## 요청
큰 글씨와 인물 중심 중 어느 쪽으로 갈까요?

## 선택지
- A · 큰 글씨
- B · 인물 중심

## 근거
48번 문서

## 확인
```confirm
{"why":"발행 전 마지막 확인","due":"2026-12-12","questions":[{"id":"pick","type":"choice","ask":"썸네일","options":[{"key":"A","label":"큰 글씨"},{"key":"B","label":"인물"}]}]}
```

## answer
"""


def test_parse_task_full():
    task = bridge.parse_task(SAMPLE, "bridge/inbox/owner/T261211-1_thumb.md")
    assert task["id"] == "T261211-1"
    assert task["to"] == "owner"
    assert task["kind"] == "choice"
    assert task["project"] == "EP2"
    assert task["options"] == ["A · 큰 글씨", "B · 인물 중심"]
    assert task["confirm"]["why"] == "발행 전 마지막 확인"
    assert len(task["confirm"]["questions"]) == 1


def test_parse_task_without_frontmatter_uses_path():
    text = "## 요청\n뭔가 확인해 주세요\n"
    task = bridge.parse_task(text, "bridge/inbox/lead/T261210-2_qa.md")
    assert task["id"] == "T261210-2"
    assert task["status"] == "open"


def test_set_answer_preserves_body_and_updates_meta():
    updated = bridge.set_answer(
        SAMPLE,
        [{"qid": "pick", "ask": "썸네일", "value": "A · 큰 글씨", "note": "모바일"}],
        note="이번 주만",
        by="owner",
        at=datetime(2026, 12, 11, 12, 0, tzinfo=KST),
    )
    assert "status: answered" in updated
    assert "answered_by: owner" in updated
    assert "answered_at: 2026-12-11T12:00:00+09:00" in updated
    assert "- 썸네일: A · 큰 글씨" in updated
    assert "덧붙임: 모바일" in updated
    assert "> 이번 주만" in updated
    assert "## 선택지" in updated and "## 확인" in updated
    reparsed = bridge.parse_task(updated)
    assert reparsed["status"] == "answered"
    assert "A · 큰 글씨" in reparsed["answer"]


def test_task_answer_marks_done():
    text = bridge.new_task("T261211-9", "정리", "owner", "lead", kind="task", question="정리해 주세요", steps=["a"])
    updated = bridge.set_answer(text, [{"ask": "정리", "value": "했어요"}], by="lead")
    assert "status: done" in updated


def test_new_task_contains_confirm_block():
    text = bridge.new_task(
        "T261211-3",
        "확인",
        "lead",
        "owner",
        kind="question",
        options=["네", "아니요"],
        confirm={"why": "why", "questions": [{"id": "q", "type": "ack", "ask": "확인"}]},
        links=[{"label": "문서", "url": "https://example.com/doc"}],
    )
    task = bridge.parse_task(text)
    assert task["options"] == ["네", "아니요"]
    assert task["confirm"]["why"] == "why"
    assert task["links"][0]["url"] == "https://example.com/doc"


def test_next_task_id_increments_for_today():
    when = datetime(2026, 12, 11, tzinfo=KST)
    existing = ["T261211-1_a.md", "T261211-2_b.md", "T261210-9.md"]
    assert bridge.next_task_id(existing, when) == "T261211-3"


def test_slug_and_path():
    assert bridge.slug("Thumbnail A/B test") == "thumbnail-a-b-test"
    assert bridge.slug("썸네일") == "task"
    path = bridge.inbox_path("bridge", "owner", "T261211-1", "Thumbnail check")
    assert path == "bridge/inbox/owner/T261211-1_thumbnail-check.md"


def test_parse_many_skips_reports_and_status():
    tasks = bridge.parse_many(
        [
            ("bridge/inbox/owner/T261211-1_a.md", SAMPLE),
            ("bridge/reports/T261211-2_report.md", SAMPLE.replace("T261211-1", "T261211-2")),
            ("bridge/STATUS.md", SAMPLE),
            ("bridge/inbox/lead/notes.txt", SAMPLE),
        ]
    )
    assert [t["id"] for t in tasks] == ["T261211-1"]


def test_cron_next_and_due():
    base = datetime(2026, 12, 11, 8, 0, tzinfo=KST)  # Friday
    nxt = next_run("0 9 * * 1", base)
    assert nxt == datetime(2026, 12, 14, 9, 0, tzinfo=KST)
    assert describe("0 9 * * 1") == "매주 월 09:00"
    assert describe("30 8 * * 1-5") == "평일 08:30"
    assert due("30 8 * * 1-5", datetime(2026, 12, 10, 8, 30, tzinfo=KST), datetime(2026, 12, 11, 8, 45, tzinfo=KST))
    assert not due("30 8 * * 1-5", datetime(2026, 12, 11, 8, 30, tzinfo=KST), datetime(2026, 12, 11, 8, 45, tzinfo=KST))


def test_due_first_time_only_current_minute():
    now = datetime(2026, 12, 14, 9, 5, tzinfo=KST)
    assert not due("0 9 * * 1", None, now)
    at = datetime(2026, 12, 14, 9, 0, tzinfo=KST)
    assert due("0 9 * * 1", None, at)
