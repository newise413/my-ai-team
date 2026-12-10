import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "workbench" / "index.html"


class Ids(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.views = []
        self.sections = 0
        self.scripts = 0
        self.external = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag == "section" and "data-view" in attrs:
            self.views.append(attrs["data-view"])
        if tag == "script":
            self.scripts += 1
            if attrs.get("src"):
                self.external.append(attrs["src"])
        if tag == "link" and attrs.get("href", "").startswith("http"):
            self.external.append(attrs["href"])
        if tag == "img" and str(attrs.get("src", "")).startswith("http"):
            self.external.append(attrs["src"])


@pytest.fixture(scope="module")
def html():
    return PAGE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def parsed(html):
    parser = Ids()
    parser.feed(html)
    return parser


def test_page_is_single_file_and_small(html):
    assert len(html) < 400_000, "한 파일로 유지 (원본 13MB 데이터 블롭 제거)"
    assert "data:image" not in html, "base64 이미지 금지"
    assert "const DATA = {" not in html, "개인 데이터 블롭이 남아 있음"


def test_original_views_present(parsed):
    expected = {"confirm", "today", "done", "kpi", "radar", "episodes", "plans", "refs", "voice", "requests", "bridge", "harness", "handover", "launch", "ai"}
    assert expected <= set(parsed.views)


def test_no_external_assets(parsed):
    # 오프라인·Pages 어디서나 열려야 한다 (폰트 CDN 제거)
    assert parsed.external == [], parsed.external


def test_generic_hooks(html):
    for hook in ("wbLoad", "/api/data", "data-wb=", "data-view=", "wbWizard", "WB_MODULES"):
        assert hook in html, hook


def test_interview_copy(html):
    for text in ("어디에 쓰시나요", "나만의 AI 에이전트 팀", "유튜브·콘텐츠 채널 운영", "1인 기업·비즈니스 운영", "개발·프로덕트 팀 협업", "세팅 프롬프트"):
        assert text in html, text


def test_getelementbyid_targets_exist(html, parsed):
    refs = set(re.findall(r'getElementById\("([A-Za-z0-9_-]+)"\)', html))
    # ids created at runtime by views/dialogs
    dynamic_prefixes = ("cf-", "v-", "vt-", "rf-", "wiz-", "ai-", "j-", "nr-", "req-", "r-", "wb-")
    missing = sorted(r for r in refs if r not in parsed.ids and not r.startswith(dynamic_prefixes))
    assert missing == [], missing


def test_no_personal_words(html):
    import base64
    words = [base64.b64decode(x).decode() for x in ['67CV7KO87ZiE', '7LWc7Jew7ISd', 'bmV3aXNl', 'TkVXSVNF', '7Yuw7YGs67CU', '64yA7ZGc64uY', 'Y2xhdWRlLmFpL2FydGlmYWN0']]
    for word in words:
        assert word not in html, word


def test_render_every_view_with_sample_data():
    pytest.importorskip("quickjs")
    from tests.render_check import render_all

    data = __import__("json").loads((ROOT / "workbench" / "data.json").read_text(encoding="utf-8"))
    out = render_all(data)
    assert set(out) >= {"confirm", "today", "kpi", "episodes", "plans", "refs", "voice", "bridge", "launch", "ai", "harness", "handover"}
    bad = {k: v for k, v in out.items() if not v["ok"]}
    assert not bad, bad
    assert "구독자 0명" in out["today"]["text"] or "EP1" in out["today"]["text"]
    assert "D-" in out["launch"]["text"] or "체크리스트" in out["launch"]["text"]
    assert "Claude Code" in out["ai"]["text"]


def test_boot_shell_and_modules():
    pytest.importorskip("quickjs")
    import json as _json

    from tests.render_check import boot_shell

    data = _json.loads((ROOT / "workbench" / "data.json").read_text(encoding="utf-8"))
    shell = boot_shell(data)
    assert shell["title"] == "오늘"
    assert "오너 확인" in shell["nav"] and "AI 팀" in shell["nav"] and "런칭·캠페인" in shell["nav"]
    assert shell["wizardHidden"] is False, "첫 방문에는 30초 인터뷰가 떠야 한다"
    assert shell["today"] > 500

    off = boot_shell(data, {"bridge": True, "agents": True, "workflows": True, "launch": False, "status": False})
    assert "런칭·캠페인" not in off["nav"]
    assert "운영 점검" not in off["nav"]


def test_cli_and_agent_docs_interview():
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for text in ("30초 인터뷰", "WB_PRESET", "WB_DEFAULT_ENGINE", "나만의 AI 에이전트 팀"):
        assert text in claude
        assert text in agents
