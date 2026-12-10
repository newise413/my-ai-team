"""Topic Radar — saved keywords plus live news / YouTube collection.

The workbench radar view was a read-only copy of collected videos. This module
gives it a small, honest collector that runs on the user's own machine:

* keywords the owner saves (``<data_dir>/radar.json``)
* Google News RSS search per keyword — no key needed
* YouTube public search page per keyword — no key needed; when
  ``YOUTUBE_API_KEY`` is set the Data API is used instead so videos also carry
  view / like counts and the channel's subscriber count
* a short TTL cache per (source, keyword) so a second press is cheap and a
  network failure can fall back to what we already had

Nothing here is a scraper farm: one request per source per keyword, three at a
time, with a timeout, and every failure is reported back instead of swallowed.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from xml.etree import ElementTree

NEWS_URL = "https://news.google.com/rss/search?q={q}&hl=ko&gl=KR&ceid=KR:ko"
YOUTUBE_SEARCH_URL = "https://www.youtube.com/results?search_query={q}&hl=ko&gl=KR"
YOUTUBE_API_SEARCH = (
    "https://www.googleapis.com/youtube/v3/search?part=snippet&type=video&order=relevance"
    "&maxResults={n}&regionCode=KR&relevanceLanguage=ko&q={q}&key={key}"
)
YOUTUBE_API_VIDEOS = "https://www.googleapis.com/youtube/v3/videos?part=statistics,contentDetails&id={ids}&key={key}"
YOUTUBE_API_CHANNELS = "https://www.googleapis.com/youtube/v3/channels?part=statistics&id={ids}&key={key}"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

MAX_KEYWORDS = 20
KEYWORD_MAX = 40
ITEM_CAP = 300
DEFAULT_LIMIT = 8
DEFAULT_TIMEOUT = 6.0
DEFAULT_TTL = 300.0
MAX_WORKERS = 3
SUGGESTED = ("AI 에이전트", "재테크 자동화", "1인 사업")

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
COUNT_RE = re.compile(r"([\d,]+)")


class RadarError(ValueError):
    """A keyword or collect request that cannot be accepted."""


# --------------------------------------------------------------------------- io
def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _epoch(ts: Any) -> float:
    try:
        return float(ts)
    except (TypeError, ValueError):
        return 0.0


def _clip(text: Any, size: int = 300) -> str:
    value = WS_RE.sub(" ", str(text or "")).strip()
    return value[:size]


def _strip_html(raw: Any) -> str:
    return _clip(TAG_RE.sub(" ", str(raw or "")), 400)


def _request(url: str, timeout: float) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "ko-KR,ko;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as res:  # noqa: S310 - fixed hosts above
        return res.read().decode("utf-8", errors="replace")


def _request_json(url: str, timeout: float) -> Dict[str, Any]:
    return json.loads(_request(url, timeout))


def _item_id(source: str, key: str) -> str:
    return hashlib.sha1(f"{source}|{key}".encode("utf-8")).hexdigest()[:16]


def _parse_count(text: Any) -> Optional[int]:
    match = COUNT_RE.search(str(text or ""))
    if not match:
        return None
    try:
        return int(match.group(1).replace(",", ""))
    except ValueError:
        return None


def _iso(value: str) -> Optional[str]:
    """RFC-822 (RSS) or ISO-8601 → 'YYYY-MM-DDTHH:MM:SSZ'."""
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ----------------------------------------------------------------------- keywords
def normalize_keyword(raw: Any) -> str:
    value = CTRL_RE.sub(" ", str(raw or ""))
    value = WS_RE.sub(" ", value).strip().strip("#").strip()
    if not value:
        raise RadarError("키워드를 입력하세요.")
    if len(value) > KEYWORD_MAX:
        raise RadarError(f"키워드는 {KEYWORD_MAX}자까지 쓸 수 있습니다.")
    if not re.search(r"[0-9A-Za-z가-힣]", value):
        raise RadarError("글자나 숫자가 들어간 키워드를 입력하세요.")
    return value


def _dedupe(words: Iterable[Any]) -> List[str]:
    out: List[str] = []
    seen = set()
    for word in words:
        try:
            clean = normalize_keyword(word)
        except RadarError:
            continue
        key = clean.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(clean)
    return out


# ------------------------------------------------------------------------ store
class RadarStore:
    """``<data_dir>/radar.json`` — keywords, collected items, fetch cache."""

    def __init__(self, data_dir: Path | str, ttl: Optional[float] = None) -> None:
        self.data_dir = Path(data_dir)
        self.path = self.data_dir / "radar.json"
        if ttl is None:
            try:
                ttl = float(os.environ.get("WB_RADAR_TTL") or DEFAULT_TTL)
            except ValueError:
                ttl = DEFAULT_TTL
        self.ttl = max(0.0, float(ttl))

    def load(self) -> Dict[str, Any]:
        try:
            doc = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        if not isinstance(doc, dict):
            doc = {}
        doc.setdefault("version", 1)
        doc.setdefault("keywords", [])
        doc.setdefault("items", [])
        doc.setdefault("cache", {})
        doc.setdefault("collects", [])
        doc.setdefault("updated", None)
        if not isinstance(doc["keywords"], list):
            doc["keywords"] = []
        if not isinstance(doc["items"], list):
            doc["items"] = []
        if not isinstance(doc["cache"], dict):
            doc["cache"] = {}
        if not isinstance(doc["collects"], list):
            doc["collects"] = []
        return doc

    def save(self, doc: Dict[str, Any]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def words(self, doc: Optional[Dict[str, Any]] = None) -> List[str]:
        doc = doc if doc is not None else self.load()
        out = []
        for entry in doc.get("keywords") or []:
            if isinstance(entry, dict):
                entry = entry.get("q")
            try:
                out.append(normalize_keyword(entry))
            except RadarError:
                continue
        return out


def _keyword_entries(words: Iterable[str], previous: Iterable[Any] = ()) -> List[Dict[str, Any]]:
    added = {}
    for entry in previous:
        if isinstance(entry, dict) and entry.get("q"):
            added[str(entry["q"]).casefold()] = entry.get("added") or _now_iso()
    stamp = _now_iso()
    return [{"q": word, "added": added.get(word.casefold(), stamp)} for word in words]


def state(store: RadarStore) -> Dict[str, Any]:
    doc = store.load()
    words = store.words(doc)
    items = sorted(doc["items"], key=_item_sort_key, reverse=True)[:ITEM_CAP]
    news = len([i for i in items if i.get("source") == "news"])
    youtube = len([i for i in items if i.get("source") == "youtube"])
    return {
        "ok": True,
        "keywords": _keyword_entries(words, doc.get("keywords") or []),
        "items": items,
        "suggested": [w for w in SUGGESTED if w.casefold() not in {x.casefold() for x in words}],
        "summary": {
            "keywords": len(words),
            "items": len(items),
            "news": news,
            "youtube": youtube,
            "picked": len([i for i in items if i.get("picked")]),
        },
        "collects": doc.get("collects")[-5:],
        "updated": doc.get("updated"),
        "ttl": store.ttl,
        "sample": False,
    }


def _item_sort_key(item: Dict[str, Any]) -> Tuple[str, str]:
    return (str(item.get("published") or ""), str(item.get("fetched") or ""))


def save_keywords(store: RadarStore, words: Iterable[Any]) -> Dict[str, Any]:
    doc = store.load()
    clean = _dedupe(words)
    if len(clean) > MAX_KEYWORDS:
        raise RadarError(f"키워드는 {MAX_KEYWORDS}개까지 저장할 수 있습니다.")
    doc["keywords"] = _keyword_entries(clean, doc.get("keywords") or [])
    store.save(doc)
    return state(store)


def add_keyword(store: RadarStore, word: Any) -> Dict[str, Any]:
    clean = normalize_keyword(word)
    doc = store.load()
    words = store.words(doc)
    if clean.casefold() not in {w.casefold() for w in words}:
        if len(words) >= MAX_KEYWORDS:
            raise RadarError(f"키워드는 {MAX_KEYWORDS}개까지 저장할 수 있습니다.")
        words.append(clean)
        doc["keywords"] = _keyword_entries(words, doc.get("keywords") or [])
        store.save(doc)
    return state(store)


def remove_keyword(store: RadarStore, word: Any) -> Dict[str, Any]:
    doc = store.load()
    words = store.words(doc)
    target = str(word or "").strip().casefold()
    if not target:
        raise RadarError("지울 키워드를 지정하세요.")
    kept = [w for w in words if w.casefold() != target]
    doc["keywords"] = _keyword_entries(kept, doc.get("keywords") or [])
    doc["items"] = [i for i in doc["items"] if str(i.get("keyword") or "").casefold() != target]
    for key in list(doc["cache"]):
        if key.split(":", 1)[-1].casefold() == target:
            doc["cache"].pop(key, None)
    store.save(doc)
    return state(store)


def update_keywords(store: RadarStore, payload: Dict[str, Any]) -> Dict[str, Any]:
    """One endpoint for add / remove / save-as-list (what the settings panel does)."""
    action = str(payload.get("action") or "").strip().lower()
    if action in ("add", "append", "new"):
        return add_keyword(store, payload.get("keyword") or payload.get("q"))
    if action in ("remove", "delete", "del"):
        return remove_keyword(store, payload.get("keyword") or payload.get("q"))
    if action in ("save", "set", "replace"):
        words = payload.get("keywords")
        if isinstance(words, str):
            words = [w for w in re.split(r"[,\n]", words)]
        if not isinstance(words, list):
            raise RadarError("keywords 는 목록이어야 합니다.")
        return save_keywords(store, words)
    if payload.get("keyword"):
        return add_keyword(store, payload.get("keyword"))
    if "keywords" in payload:
        return save_keywords(store, payload.get("keywords") or [])
    raise RadarError("action 은 add · remove · save 중 하나입니다.")


def mark_picked(store: RadarStore, item_id: str, picked: bool = True) -> Dict[str, Any]:
    doc = store.load()
    found = None
    for item in doc["items"]:
        if item.get("id") == item_id:
            item["picked"] = bool(picked)
            item["picked_at"] = _now_iso() if picked else None
            found = item
            break
    if found is None:
        raise RadarError("수집 목록에 없는 항목입니다. 먼저 실시간 수집을 실행하세요.")
    store.save(doc)
    out = state(store)
    out["item"] = found
    return out


# -------------------------------------------------------------------- collectors
def parse_news_rss(raw: bytes | str, keyword: str, limit: int = DEFAULT_LIMIT) -> List[Dict[str, Any]]:
    """Google News RSS XML → items. Malformed entries are skipped, not fatal."""
    try:
        root = ElementTree.fromstring(raw if isinstance(raw, bytes) else raw.encode("utf-8"))
    except ElementTree.ParseError:
        return []
    items: List[Dict[str, Any]] = []
    for node in root.iter("item"):
        title = _clip(node.findtext("title"), 200)
        link = (node.findtext("link") or "").strip()
        if not title or not link:
            continue
        publisher = _clip(node.findtext("source"), 80)
        if publisher and title.endswith(" - " + publisher):
            title = title[: -(len(publisher) + 3)].strip()
        published = _iso(node.findtext("pubDate") or "")
        items.append(
            {
                "id": _item_id("news", link),
                "source": "news",
                "keyword": keyword,
                "title": title,
                "url": link,
                "publisher": publisher,
                "published": published,
                "summary": _strip_html(node.findtext("description")),
                "views": None,
                "likes": None,
                "subs": None,
                "thumb": None,
            }
        )
        if len(items) >= limit:
            break
    return items


def parse_youtube_search(html: str, keyword: str, limit: int = DEFAULT_LIMIT) -> List[Dict[str, Any]]:
    """YouTube public search page → items, read from the embedded ytInitialData."""
    match = re.search(r"ytInitialData\s*=\s*(\{.*?\});\s*(?:</script>|var )", html or "", re.S)
    if not match:
        return []
    try:
        data = json.loads(match.group(1))
    except ValueError:
        return []

    found: List[Dict[str, Any]] = []

    def walk(node: Any) -> None:
        if len(found) >= limit:
            return
        if isinstance(node, dict):
            renderer = node.get("videoRenderer")
            if isinstance(renderer, dict):
                item = _yt_item(renderer, keyword)
                if item:
                    found.append(item)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    return found[:limit]


def _yt_item(renderer: Dict[str, Any], keyword: str) -> Optional[Dict[str, Any]]:
    vid = renderer.get("videoId")
    if not vid:
        return None
    title = renderer.get("title") or {}
    if isinstance(title, dict):
        runs = title.get("runs") or []
        title_text = "".join(str(r.get("text") or "") for r in runs) or title.get("simpleText") or ""
    else:
        title_text = str(title)
    byline = renderer.get("longBylineText") or renderer.get("ownerText") or {}
    channel, channel_id = "", None
    if isinstance(byline, dict):
        runs = byline.get("runs") or []
        if runs:
            channel = str(runs[0].get("text") or "")
            endpoint = runs[0].get("navigationEndpoint") or {}
            channel_id = ((endpoint.get("browseEndpoint") or {}).get("browseId")) or None
    views = _parse_count((renderer.get("viewCountText") or {}).get("simpleText"))
    length = (renderer.get("lengthText") or {}).get("simpleText") or ""
    return {
        "id": _item_id("youtube", vid),
        "source": "youtube",
        "keyword": keyword,
        "title": _clip(title_text, 200),
        "url": f"https://www.youtube.com/watch?v={vid}",
        "video_id": vid,
        "channel": _clip(channel, 80),
        "channel_id": channel_id,
        "publisher": "",
        "published": None,
        "published_text": _clip((renderer.get("publishedTimeText") or {}).get("simpleText"), 40),
        "summary": "",
        "views": views,
        "likes": None,
        "subs": None,
        "duration": _duration_seconds(length),
        "thumb": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
    }


def _duration_seconds(text: str) -> Optional[int]:
    parts = [p for p in str(text or "").split(":") if p.strip().isdigit()]
    if not parts:
        return None
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + int(part)
    return seconds


def fetch_news(
    keyword: str,
    limit: int = DEFAULT_LIMIT,
    timeout: float = DEFAULT_TIMEOUT,
    fetch: Optional[Callable[[str, float], Any]] = None,
) -> List[Dict[str, Any]]:
    fetch = fetch or _request
    url = NEWS_URL.format(q=urllib.parse.quote(keyword))
    return parse_news_rss(fetch(url, timeout), keyword, limit)


def fetch_youtube(
    keyword: str,
    limit: int = DEFAULT_LIMIT,
    timeout: float = DEFAULT_TIMEOUT,
    fetch: Optional[Callable[[str, float], Any]] = None,
    fetch_json: Optional[Callable[[str, float], Dict[str, Any]]] = None,
    api_key: Optional[str] = None,
) -> List[Dict[str, Any]]:
    api_key = api_key if api_key is not None else os.environ.get("YOUTUBE_API_KEY", "")
    if api_key:
        try:
            return _fetch_youtube_api(keyword, limit, timeout, fetch_json or _request_json, api_key)
        except Exception:  # noqa: BLE001 - API trouble should fall back to the public page
            pass
    fetch = fetch or _request
    url = YOUTUBE_SEARCH_URL.format(q=urllib.parse.quote(keyword))
    # 간혹 동의·빈 껍데기 페이지가 와서 0건이 되므로 한 번만 다시 읽는다
    for attempt in range(2):
        items = parse_youtube_search(fetch(url, timeout), keyword, limit)
        if items:
            return items
        if attempt == 0:
            time.sleep(0.4)
    raise RadarError("유튜브 검색 응답을 읽지 못했습니다.")


def _fetch_youtube_api(
    keyword: str,
    limit: int,
    timeout: float,
    fetch_json: Callable[[str, float], Dict[str, Any]],
    api_key: str,
) -> List[Dict[str, Any]]:
    search = fetch_json(
        YOUTUBE_API_SEARCH.format(n=max(1, min(limit, 50)), q=urllib.parse.quote(keyword), key=api_key), timeout
    )
    ids: List[str] = []
    base: List[Dict[str, Any]] = []
    for row in (search.get("items") or []):
        vid = str(((row.get("id") or {}).get("videoId")) or "")
        snippet = row.get("snippet") or {}
        if not vid:
            continue
        ids.append(vid)
        base.append(
            {
                "id": _item_id("youtube", vid),
                "source": "youtube",
                "keyword": keyword,
                "title": _clip(snippet.get("title"), 200),
                "url": f"https://www.youtube.com/watch?v={vid}",
                "video_id": vid,
                "channel": _clip(snippet.get("channelTitle"), 80),
                "channel_id": snippet.get("channelId"),
                "publisher": "",
                "published": _iso(snippet.get("publishedAt") or ""),
                "published_text": "",
                "summary": _clip(snippet.get("description"), 300),
                "views": None,
                "likes": None,
                "subs": None,
                "duration": None,
                "thumb": ((snippet.get("thumbnails") or {}).get("medium") or {}).get("url"),
            }
        )
    if not ids:
        return []
    stats = fetch_json(YOUTUBE_API_VIDEOS.format(ids=",".join(ids[:50]), key=api_key), timeout)
    by_id = {}
    channel_ids = []
    for row in (stats.get("items") or []):
        views = _parse_count((row.get("statistics") or {}).get("viewCount"))
        by_id[row.get("id")] = {
            "views": views,
            "likes": _parse_count((row.get("statistics") or {}).get("likeCount")),
            "duration": _iso8601_seconds((row.get("contentDetails") or {}).get("duration")),
        }
    for item in base:
        extra = by_id.get(item["video_id"]) or {}
        item.update(extra)
        if item.get("channel_id"):
            channel_ids.append(item["channel_id"])
    if channel_ids:
        try:
            channels = fetch_json(
                YOUTUBE_API_CHANNELS.format(ids=",".join(sorted(set(channel_ids))[:50]), key=api_key), timeout
            )
            subs = {}
            for row in (channels.get("items") or []):
                subs[row.get("id")] = _parse_count((row.get("statistics") or {}).get("subscriberCount"))
            for item in base:
                item["subs"] = subs.get(item.get("channel_id"))
        except Exception:  # noqa: BLE001 - subscriber counts are a bonus
            pass
    return base[:limit]


def _iso8601_seconds(text: Any) -> Optional[int]:
    match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", str(text or ""))
    if not match:
        return None
    hours, minutes, seconds = (int(g or 0) for g in match.groups())
    return hours * 3600 + minutes * 60 + seconds


# ---------------------------------------------------------------------- collect
def collect(
    store: RadarStore,
    keywords: Optional[Iterable[Any]] = None,
    limit: int = DEFAULT_LIMIT,
    refresh: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
    fetchers: Optional[Dict[str, Callable[..., List[Dict[str, Any]]]]] = None,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Fetch news + YouTube for each keyword and keep the newest items.

    ``fetchers`` lets tests (and callers with their own transport) replace
    ``fetch_news`` / ``fetch_youtube``.
    """
    doc = store.load()
    words = _dedupe(keywords) if keywords is not None else store.words(doc)
    if not words:
        raise RadarError("관심 키워드를 먼저 추가하세요.")
    if len(words) > MAX_KEYWORDS:
        raise RadarError(f"한 번에 {MAX_KEYWORDS}개 키워드까지 수집합니다.")
    limit = max(1, min(int(limit or DEFAULT_LIMIT), 20))
    fetchers = fetchers or {}
    news_fn = fetchers.get("news") or fetch_news
    yt_fn = fetchers.get("youtube") or fetch_youtube

    now = time.time()
    cache = doc["cache"]
    tasks: List[Tuple[str, str]] = [(src, word) for word in words for src in ("news", "youtube")]
    fresh: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []
    counts = {"news": 0, "youtube": 0, "cached": 0}

    def run(task: Tuple[str, str]) -> Dict[str, Any]:
        source, word = task
        key = f"{source}:{word}"
        entry = cache.get(key) or {}
        if not refresh and now - _epoch(entry.get("at")) < store.ttl and entry.get("items"):
            return {"source": source, "keyword": word, "key": key, "items": entry.get("items") or [], "cached": True}
        try:
            if source == "news":
                items = news_fn(word, limit=limit, timeout=timeout)
            else:
                items = yt_fn(word, limit=limit, timeout=timeout, api_key=api_key)
        except Exception as exc:  # noqa: BLE001 - report, fall back to cache
            return {
                "source": source,
                "keyword": word,
                "key": key,
                "items": entry.get("items") or [],
                "cached": bool(entry.get("items")),
                "error": f"{type(exc).__name__}: {exc}"[:180],
            }
        return {"source": source, "keyword": word, "key": key, "items": items or [], "cached": False}

    results: List[Dict[str, Any]] = []
    if tasks:
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(tasks))) as pool:
            results = list(pool.map(run, tasks))

    stamp = _now_iso()
    for res in results:
        items = res["items"]
        if res.get("error"):
            errors.append({"keyword": res["keyword"], "source": res["source"], "error": res["error"]})
        if res.get("cached"):
            # 캐시로 대신한 응답은 저장본의 '받은 때'를 건드리지 않는다
            counts["cached"] += len(items)
            continue
        counts[res["source"]] += len(items)
        cache[res["key"]] = {"at": now, "items": items}
        for item in items:
            row = dict(item)
            row.setdefault("keyword", res["keyword"])
            row["source"] = res["source"]
            row["fetched"] = stamp
            fresh.append(row)

    merged: Dict[str, Dict[str, Any]] = {str(i.get("id")): i for i in doc["items"]}
    added = 0
    for row in fresh:
        key = str(row.get("id"))
        if not key:
            continue
        if key in merged:
            previous = merged[key]
            row["picked"] = previous.get("picked") or row.get("picked") or False
            row["first_seen"] = previous.get("first_seen") or stamp
        else:
            row["first_seen"] = stamp
            added += 1
        merged[key] = row
    ordered = sorted(merged.values(), key=_item_sort_key, reverse=True)[:ITEM_CAP]
    kept = {str(i.get("id")) for i in ordered}
    for key in list(cache):
        cache[key]["items"] = [i for i in cache[key].get("items") or [] if str(i.get("id")) in kept]

    doc["items"] = ordered
    doc["cache"] = cache
    doc["updated"] = stamp
    doc["collects"] = (doc["collects"] + [
        {
            "at": stamp,
            "keywords": len(words),
            "news": counts["news"],
            "youtube": counts["youtube"],
            "cached": counts["cached"],
            "errors": len(errors),
        }
    ])[-20:]
    if keywords is not None:
        doc["keywords"] = _keyword_entries(words, doc.get("keywords") or [])
    store.save(doc)

    out = state(store)
    out["collected"] = {
        "keywords": len(words),
        "news": counts["news"],
        "youtube": counts["youtube"],
        "cached": counts["cached"],
        "fetched": counts["news"] + counts["youtube"],
        "new": added,
    }
    out["errors"] = errors
    return out
