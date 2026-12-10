# 구조

```
┌──────────── 브라우저 (workbench/index.html) ────────────┐
│ 오너 확인 · 오늘 · 회차 · 런칭 · AI 팀 · 운영 점검      │
└───────────────▲──────────────────────────┬─────────────┘
                │ /api/data · /api/answer   │ /api/jobs · /api/workflows · /api/radar/*
┌───────────────┴──────────────────────────▼─────────────┐
│ server/app.py  (Flask, 127.0.0.1)                       │
│  config.py   env > data/config.json > 예시              │
│  board.py    브리지 + 프로젝트 + 발주 → 보드            │
│  bridge.py   마크다운 파싱·답 기록                      │
│  workbench.py 화면 DATA 조립 (샘플 + 브리지 + 설정)     │
│  radar.py    주제 레이더 — 키워드·뉴스 RSS·유튜브 수집  │
│  jobs.py     큐 · 워커 · 워크플로우 · 루틴               │
│  github.py   토큰/gh (읽기 캐시 60s, 쓰기 즉시)          │
└───────┬───────────────────────┬─────────────────────────┘
        │                       │
   bridge/ (git)          data/jobs/*.json
        │                       │
   GitHub or 로컬          워커 → claude / codex / antigravity / custom
```

## 데이터 세 곳

| 곳 | 내용 | 누가 쓰나 |
| --- | --- | --- |
| `workbench/data.json` | 샘플(에피소드·기획·레퍼런스·레이더) | 템플릿 / 사용자가 채움 |
| `bridge/` | 실제 요청·답 | 사람 + 서버 |
| `data/` (gitignore) | 설정·발주·프롬프트·워커 상태·레이더 수집(`radar.json`) | 서버·워커 |

화면은 항상 `/api/data` 하나를 읽습니다. 서버가 위 셋을 합쳐 원본 작업대와 같은 모양으로 돌려줍니다.
레이더 키워드·수집 결과만은 `GET /api/radar` 로 따로 읽고 쓰며, `/api/data` 에는 `radar_live` 로
같이 실립니다(수집이 없으면 `workbench/data.json` 의 샘플이 표시됩니다).

## 모드

- **live** — `WB_REPO` + 토큰/gh. 브리지를 GitHub 에서 읽고 답을 커밋.
- **local** — `WB_BRIDGE_DIR` 만. 오프라인 체크아웃으로 동작.
- **demo** — 둘 다 없음. `workbench/data.json` 의 샘플 요청을 `data/demo-bridge/` 에 실제 파일로 만들어 클릭이 저장됨.

## 확장 지점

- 새 화면: `workbench/index.html` 의 `VIEWS` + `RENDER` + `<section class="view">`.
- 새 데이터: `server/workbench.py` `build_data()`.
- 새 수집 출처: `server/radar.py` 의 `fetch_*` 와 `collect()` 의 `fetchers`(news/youtube).
- 새 엔진: `config/engines.json` 한 항목 (`bin`, `args` 의 `{prompt}`, `skills`).
- 새 프리셋: `config/presets.json` 한 항목 (라벨·단계·게이트·샘플 요청).
- 새 모듈: `server/config.py` 의 `modules` 키 + 화면 조건.
