"""Topic Radar — keyword CRUD, news/YouTube parsers, collect, API and privacy."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import radar  # noqa: E402

NEWS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>"에이전트" - Google 뉴스</title>
<item>
  <title>에이전트가 회의록을 대신 쓴다 - 샘플일보</title>
  <link>https://news.google.com/rss/articles/AAAA1</link>
  <pubDate>Thu, 10 Dec 2026 23:10:00 GMT</pubDate>
  <description>&lt;a href="https://news.google.com/rss/articles/AAAA1"&gt;에이전트가 회의록을 대신 쓴다&lt;/a&gt;&amp;nbsp;&amp;nbsp;샘플일보</description>
  <source url="https://sample.example.com">샘플일보</source>
</item>
<item>
  <title>자동화 도구 비교</title>
  <link>https://news.google.com/rss/articles/AAAA2</link>
  <pubDate>Wed, 09 Dec 2026 12:00:00 GMT</pubDate>
  <description>요약 &lt;b&gt;두 번째&lt;/b&gt;</description>
  <source url="https://sample.example.com">샘플테크</source>
</item>
<item>
  <title></title>
  <link>https://news.google.com/rss/articles/EMPTY</link>
</item>
</channel></rss>
"""

YT_DATA = {
    "contents": {
        "twoColumnSearchResultsRenderer": {
            "primaryContents": {
                "sectionListRenderer": {
                    "contents": [
                        {
                            "itemSectionRenderer": {
                                "contents": [
                                    {
                                        "videoRenderer": {
                                            "videoId": "vid00000001",
                                            "title": {"runs": [{"text": "에이전트에게 맡긴 일주일"}]},
                                            "longBylineText": {"runs": [{
                                                "text": "채널 하나",
                                                "navigationEndpoint": {"browseEndpoint": {"browseId": "UC111"}},
                                            }]},
                                            "publishedTimeText": {"simpleText": "3일 전"},
                                            "lengthText": {"simpleText": "12:16"},
                                            "viewCountText": {"simpleText": "조회수 1,234회"},
                                        }
                                    },
                                    {
                                        "videoRenderer": {
                                            "videoId": "vid00000002",
                                            "title": {"runs": [{"text": "자동 기록 루틴"}]},
                                            "longBylineText": {"runs": [{"text": "채널 둘"}]},
                                            "publishedTimeText": {"simpleText": "2주 전"},
                                            "lengthText": {"simpleText": "8:02"},
                                            "viewCountText": {"simpleText": "조회수 없음"},
                                        }
                                    },
                                ]
                            }
                        }
                    ]
                }
            }
        }
    }
}
YT_HTML = (
    "<!DOCTYPE html><html><head><title>검색</title></head><body><script>var ytInitialData = "
    + json.dumps(YT_DATA, ensure_ascii=False)
    + ";</script></body></html>"
)


def _news_fetcher(payload=NEWS_XML, calls=None):
    def fn(keyword, limit=radar.DEFAULT_LIMIT, timeout=radar.DEFAULT_TIMEOUT, **kwargs):
        if calls is not None:
            calls.append(("news", keyword, timeout))
        return radar.parse_news_rss(payload, keyword, limit)

    return fn


def _yt_fetcher(payload=YT_HTML, calls=None):
    def fn(keyword, limit=radar.DEFAULT_LIMIT, timeout=radar.DEFAULT_TIMEOUT, **kwargs):
        if calls is not None:
            calls.append(("youtube", keyword, timeout))
        return radar.parse_youtube_search(payload, keyword, limit)

    return fn


# ---------------------------------------------------------------- keywords
def test_keyword_crud(tmp_path):
    store = radar.RadarStore(tmp_path)
    assert radar.state(store)["keywords"] == []

    doc = radar.add_keyword(store, "  AI   에이전트 ")
    assert [k["q"] for k in doc["keywords"]] == ["AI 에이전트"]
    assert store.path.is_file(), "키워드는 data/radar.json 에 저장되어야 한다"

    radar.add_keyword(store, "ai 에이전트")  # 대소문자만 다른 중복
    assert len(radar.state(store)["keywords"]) == 1

    doc = radar.add_keyword(store, "재테크 자동화")
    assert [k["q"] for k in doc["keywords"]] == ["AI 에이전트", "재테크 자동화"]

    doc = radar.remove_keyword(store, "AI 에이전트")
    assert [k["q"] for k in doc["keywords"]] == ["재테크 자동화"]

    doc = radar.update_keywords(store, {"action": "save", "keywords": ["1인 사업", "유튜브", "1인 사업"]})
    assert [k["q"] for k in doc["keywords"]] == ["1인 사업", "유튜브"]

    saved = json.loads(store.path.read_text(encoding="utf-8"))
    assert [k["q"] for k in saved["keywords"]] == ["1인 사업", "유튜브"]


def test_keyword_validation(tmp_path):
    store = radar.RadarStore(tmp_path)
    with pytest.raises(radar.RadarError):
        radar.add_keyword(store, "   ")
    with pytest.raises(radar.RadarError):
        radar.add_keyword(store, "가" * (radar.KEYWORD_MAX + 1))
    with pytest.raises(radar.RadarError):
        radar.add_keyword(store, "***")
    with pytest.raises(radar.RadarError):
        radar.save_keywords(store, [f"키워드{i}" for i in range(radar.MAX_KEYWORDS + 1)])
    with pytest.raises(radar.RadarError):
        radar.update_keywords(store, {"action": "nope"})


# ----------------------------------------------------------------- parsers
def test_news_rss_parser():
    items = radar.parse_news_rss(NEWS_XML.encode("utf-8"), "AI 에이전트", limit=5)
    assert len(items) == 2, "제목·링크가 빈 항목은 버린다"
    first = items[0]
    assert first["title"] == "에이전트가 회의록을 대신 쓴다", "끝의 ' - 언론사'는 떼어 낸다"
    assert first["publisher"] == "샘플일보"
    assert first["source"] == "news" and first["keyword"] == "AI 에이전트"
    assert first["published"] == "2026-12-10T23:10:00Z"
    assert "<" not in first["summary"] and "에이전트가" in first["summary"]
    assert first["id"] and first["id"] != items[1]["id"]
    assert len(radar.parse_news_rss(NEWS_XML, "k", limit=1)) == 1
    assert radar.parse_news_rss("<rss", "k") == []


def test_youtube_search_parser():
    items = radar.parse_youtube_search(YT_HTML, "AI 에이전트", limit=5)
    assert [i["video_id"] for i in items] == ["vid00000001", "vid00000002"]
    first = items[0]
    assert first["title"] == "에이전트에게 맡긴 일주일"
    assert first["channel"] == "채널 하나" and first["channel_id"] == "UC111"
    assert first["views"] == 1234 and first["duration"] == 12 * 60 + 16
    assert first["published_text"] == "3일 전"
    assert first["url"] == "https://www.youtube.com/watch?v=vid00000001"
    assert first["thumb"] == "https://i.ytimg.com/vi/vid00000001/mqdefault.jpg"
    assert items[1]["views"] is None
    assert radar.parse_youtube_search("<html></html>", "k") == []
    assert radar.parse_youtube_search("ytInitialData = {oops};</script>", "k") == []


def test_youtube_api_enrichment():
    calls = []

    def fetch_json(url, timeout):
        calls.append(url)
        if "/search?" in url:
            return {"items": [{"id": {"videoId": "abc"}, "snippet": {
                "title": "제목", "channelTitle": "채널", "channelId": "UC9",
                "publishedAt": "2026-12-09T01:00:00Z", "thumbnails": {"medium": {"url": "https://i.example/t.jpg"}}}}]}
        if "/videos?" in url:
            return {"items": [{"id": "abc", "statistics": {"viewCount": "51234", "likeCount": "900"},
                               "contentDetails": {"duration": "PT9M30S"}}]}
        return {"items": [{"id": "UC9", "statistics": {"subscriberCount": "12000"}}]}

    items = radar.fetch_youtube("k", limit=3, timeout=2, fetch_json=fetch_json, api_key="key")
    assert len(items) == 1
    assert items[0]["views"] == 51234 and items[0]["likes"] == 900
    assert items[0]["subs"] == 12000 and items[0]["duration"] == 570
    assert items[0]["published"] == "2026-12-09T01:00:00Z"
    assert len(calls) == 3, "검색·영상·채널 세 번만 부른다"


# ---------------------------------------------------------------- collect
def test_collect_saves_items_and_caches(tmp_path):
    store = radar.RadarStore(tmp_path)
    radar.save_keywords(store, ["AI 에이전트", "재테크"])
    calls = []
    fetchers = {"news": _news_fetcher(calls=calls), "youtube": _yt_fetcher(calls=calls)}

    doc = radar.collect(store, fetchers=fetchers)
    assert doc["collected"]["keywords"] == 2
    assert doc["collected"]["news"] == 4 and doc["collected"]["youtube"] == 4, "받은 건수(키워드 × 출처)"
    assert doc["collected"]["new"] == 4, "같은 링크·같은 영상은 한 번만 남긴다"
    assert doc["errors"] == []
    assert doc["summary"]["items"] == 4
    assert len(calls) == 4, "키워드 × 두 출처"

    # 같은 파일에서 다시 읽힌다
    again = radar.state(radar.RadarStore(tmp_path))
    assert again["summary"]["items"] == 4
    assert again["keywords"][0]["q"] == "AI 에이전트"

    # TTL 안에서는 캐시를 쓴다 (네트워크를 다시 부르지 않음)
    doc2 = radar.collect(store, fetchers=fetchers)
    assert len(calls) == 4, "TTL(300초) 안이면 요청하지 않는다"
    assert doc2["collected"]["cached"] == 8
    assert doc2["collected"]["new"] == 0

    # refresh 는 캐시를 건너뛴다
    radar.collect(store, fetchers=fetchers, refresh=True)
    assert len(calls) == 8


def test_collect_reports_failures_and_keeps_other_source(tmp_path):
    store = radar.RadarStore(tmp_path)
    radar.add_keyword(store, "AI")

    def boom(keyword, **kwargs):
        raise TimeoutError("timed out")

    doc = radar.collect(store, fetchers={"news": boom, "youtube": _yt_fetcher()})
    assert doc["collected"]["youtube"] == 2 and doc["collected"]["news"] == 0
    assert doc["errors"] and doc["errors"][0]["source"] == "news"
    assert "TimeoutError" in doc["errors"][0]["error"]
    assert doc["summary"]["items"] == 2


def test_collect_needs_keywords(tmp_path):
    with pytest.raises(radar.RadarError):
        radar.collect(radar.RadarStore(tmp_path))


def test_item_cap_and_pick(tmp_path):
    store = radar.RadarStore(tmp_path)
    radar.add_keyword(store, "AI")
    doc = radar.collect(store, fetchers={"news": _news_fetcher(), "youtube": _yt_fetcher()})
    item_id = doc["items"][0]["id"]

    doc = radar.mark_picked(store, item_id, True)
    assert doc["summary"]["picked"] == 1
    assert doc["item"]["picked"] is True
    assert radar.state(store)["summary"]["picked"] == 1

    with pytest.raises(radar.RadarError):
        radar.mark_picked(store, "no-such-id")


# --------------------------------------------------------------------- api
def test_radar_api_keywords_and_state(client):
    res = client.get("/api/radar")
    assert res.status_code == 200
    doc = res.get_json()
    assert doc["ok"] is True and doc["keywords"] == [] and doc["suggested"]

    res = client.post("/api/radar/keywords", json={"action": "add", "keyword": "AI 에이전트"})
    assert res.status_code == 200, res.get_data()
    assert [k["q"] for k in res.get_json()["keywords"]] == ["AI 에이전트"]

    res = client.post("/api/radar/keywords", json={"action": "save", "keywords": ["AI 에이전트", "유튜브"]})
    assert [k["q"] for k in res.get_json()["keywords"]] == ["AI 에이전트", "유튜브"]

    res = client.post("/api/radar/keywords", json={"action": "remove", "keyword": "유튜브"})
    assert [k["q"] for k in res.get_json()["keywords"]] == ["AI 에이전트"]

    assert client.post("/api/radar/keywords", json={"action": "add", "keyword": ""}).status_code == 400
    assert client.post("/api/radar/keywords", json={"action": "??"}).status_code == 400


def test_radar_api_collect_reflects_on_board(client, monkeypatch):
    monkeypatch.setattr(radar, "fetch_news", _news_fetcher())
    monkeypatch.setattr(radar, "fetch_youtube", _yt_fetcher())

    client.post("/api/radar/keywords", json={"action": "add", "keyword": "AI 에이전트"})
    res = client.post("/api/radar/collect", json={})
    assert res.status_code == 200, res.get_data()
    doc = res.get_json()
    assert doc["collected"] == {"keywords": 1, "news": 2, "youtube": 2, "cached": 0, "fetched": 4, "new": 4}
    assert len(doc["items"]) == 4

    board = client.get("/api/data").get_json()
    assert "radar_live" in board
    assert board["radar_live"]["summary"]["items"] == 4
    assert board["radar_live"]["sample"] is False, "실제 수집이 있으면 샘플로 덮지 않는다"
    assert board["radar_live"]["items"][0]["title"]

    picked = client.post("/api/radar/pick", json={"id": doc["items"][0]["id"]})
    assert picked.status_code == 200
    assert picked.get_json()["summary"]["picked"] == 1
    assert client.post("/api/radar/pick", json={"id": "nope"}).status_code == 400


def test_radar_board_falls_back_to_sample(client):
    board = client.get("/api/data").get_json()
    assert board["radar_live"]["sample"] is True
    assert len(board["radar_live"]["items"]) >= 4, "공유 페이지에서도 볼 샘플이 있어야 한다"
    assert board["radar_live"]["keywords"]


def test_radar_collect_without_keywords(client):
    assert client.post("/api/radar/collect", json={}).status_code == 400


# --------------------------------------------------------------- live net
def test_live_news_fetch_or_skip():
    """실제 구글 뉴스 RSS — 네트워크가 없으면 건너뛴다(폴백 경로는 위 테스트가 덮는다)."""
    try:
        items = radar.fetch_news("AI 에이전트", limit=3, timeout=12)
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"network unavailable: {exc}")
    assert items, "실제 RSS 에서 항목을 하나도 못 받았다"
    assert all(i["source"] == "news" and i["url"].startswith("http") for i in items)
    assert all(i["title"] for i in items)


# ----------------------------------------------------------------- privacy
def test_no_personal_data():
    res = subprocess.run([sys.executable, "scripts/check_pii.py"], cwd=str(ROOT), capture_output=True, text=True)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "no leaks" in res.stdout
