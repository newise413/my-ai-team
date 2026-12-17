# My AI Team — git으로 주고받는 AI 작업대

**GitHub 템플릿 하나로 끝내는 1인 기업 작업대.** 확인 카드로 결정하고, AI 팀에 발주하고,
직렬·병렬 워크플로우와 루틴으로 굴립니다. 무거운 전용 앱을 깔지 않고
**템플릿 레포 + 웹 보드 + 경량 CLI 워커**만으로 같은 경험을 냅니다.

- 화면: 브리지 확인 카드 · 오늘 할 일 · 회차 파이프라인 · 성과 · 주제 레이더 · 기획 검수 · 레퍼런스 · 시청자 반응 · 런칭/캠페인 · AI 팀
- AI: **Claude Code / Codex / Antigravity / 커스텀 CLI** 를 역할(에이전트)마다 골라 씁니다
- 실행: 내 컴퓨터 · 클라우드 러너 중 어디서 돌릴지 지정 (Model × Machine × Skill)
- 협업: 사람끼리는 `bridge/` 폴더의 마크다운으로, AI 에는 같은 폴더를 근거로 일을 맡깁니다

```
브라우저(작업대)  ──  확인 카드 · 발주 · 워크플로우
        │                    │
        ├── /api/*  ← 경량 서버 (Flask, 토큰은 서버에만)
        │        ├── bridge/ (git)  요청·답·보고
        │        └── data/jobs/     발주 큐
        │
        └── 워커: claude -p … / codex exec … / antigravity …
```

## 1분 만에 내 작업대 띄우기

```bash
# 1) 이 템플릿을 내 계정으로 (GitHub 화면의 Use this template)
git clone https://github.com/<내계정>/my-ai-team && cd my-ai-team

# 2) 한 번만: 환경 감지 + 의존성 + .env
bash setup.sh            # Windows: powershell -ExecutionPolicy Bypass -File setup.ps1

# 3) 작업대
./run.sh                 # → http://127.0.0.1:8787
```

처음 열면 **30초 인터뷰**가 뜹니다.

1. 어디에 쓰시나요 — 유튜브 채널 / 강의·제품 런칭 / 소프트웨어 팀 / 컨설팅 / 기타
2. 어떤 AI 로 돌리나요 — Claude Code / Codex / Antigravity / 여러 개
3. 혼자 / 팀·리드와 함께

고른 목적에 맞춰 **프리셋·에이전트·체크리스트가 바로 적용**되고, 내 AI 툴에 그대로 붙여 넣을
**세팅 프롬프트**가 함께 나옵니다. GitHub 연결을 비워 두면 **데모 데이터**로 전체 화면을 먼저
둘러볼 수 있습니다.

### 연결만 직접 하면 되는 것 (1회)

| 무엇 | 어떻게 | 왜 사람이 하나 |
| --- | --- | --- |
| GitHub 쓰기 | `gh auth login` 또는 `GITHUB_TOKEN` 을 `.env` 에 | 내 저장소에 커밋하는 권한 |
| AI 엔진 설치 | `claude` / `codex` / `antigravity` 중 쓰는 것 | 계정·요금 |
| 답을 저장할 곳 | 기본은 로컬 `data/`, 연결하면 저장소의 `bridge/` | 어디에 남길지 |

`setup.sh` 는 `gh` 로그인이 되어 있으면 그대로 쓰고(토큰을 파일에 저장하지 않음), 없으면 데모로 뜹니다.
토큰은 **서버에서만** 쓰고 브라우저로 보내지 않습니다.

## 화면에서 바로 되는 일

| 화면 | 하는 일 |
| --- | --- |
| **오너 확인** | 브리지의 열린 요청을 카드로. 고르기·승인·할 일·확인·한 줄 답 + 메모 → 보내면 `bridge/` 파일에 기록 |
| **오늘** | 컨펌 카드, 오늘 제안 3개, 회차 진행 막대, 오너께 보낸 요청, 주제 레이더 |
| **회차 파이프라인** | 단계·관문(썸네일·인트로·구성안·최종) · 사람이 하는 단계와 AI 단계 구분 |
| **런칭·캠페인** | D-Day, 단계별 체크리스트, 진행률. 막힌 항목은 **AI 팀에 그대로 발주** |
| **AI 팀** | Model × Machine × Skill, 엔진 상태, 워크플로우(직렬/병렬), 루틴, 저장소·역할 설정 |
| **운영 점검** | 워커 생존, 발주 큐, 브리지 상태, 규칙 |
| **수정 요청** | 화면에서 바로 브리지로 피드백 (`bridge/inbox/lead`) |

## 주제 레이더 — 실시간 수집

`주제 레이더` 화면 맨 위에서 **관심 키워드**를 저장하고 `[실시간 수집]` 을 누르면, 서버가
키워드마다 **구글 뉴스 RSS**(키 불필요)와 **유튜브 공개 검색**(키 없이 동작, `YOUTUBE_API_KEY`
가 있으면 조회수·좋아요·구독자까지 보강)에서 지금 올라온 항목을 가져와 `data/radar.json` 에 남깁니다.

- 수집 결과는 화면과 `/api/data` 의 `radar_live` 로 같이 나옵니다. 항목마다 **기획**(회차 기획 후보로 담고 AI 팀에 기획 발주) · **발주**(자료 조사)로 바로 넘깁니다.
- 요청은 키워드당 출처별 1회, 3개씩 병렬 · 타임아웃 6초 · 결과는 300초 캐시(`WB_RADAR_TTL`). 실패는 숨기지 않고 응답의 `errors` 에 남기며, 캐시가 있으면 그걸로 대신합니다.
- GitHub Pages(서버 없음)에서는 **보기 전용** 안내와 함께 `workbench/data.json` 의 샘플을 보여 줍니다.

```
GET  /api/radar                 키워드 · 최근 항목 · 요약
POST /api/radar/keywords        {action: add|remove|save, keyword|keywords[]}
POST /api/radar/collect         {keywords?: [], limit?: 8, refresh?: false}
POST /api/radar/pick            {id, plan: true}   기획 후보로 담기
```

## AI 엔진 고르기

`config/engines.json` 에 정의되어 있고, 설치 여부를 자동 감지합니다.

| 키 | CLI | 읽는 지침 |
| --- | --- | --- |
| `claude` | `claude -p "<prompt>"` | `CLAUDE.md` |
| `codex` | `codex exec "<prompt>"` | `AGENTS.md` |
| `antigravity` | `antigravity --prompt "<prompt>"` | `AGENTS.md` + `.antigravity/` |
| `gemini` | `gemini -p "<prompt>"` | `GEMINI.md` |
| `custom` | `WB_CUSTOM_ENGINE_CMD` (예: `my-agent run {prompt}`) | `AGENTS.md` |

에이전트마다 엔진과 머신을 다르게 둘 수 있습니다.

```json
{ "id": "builder", "name": "구현", "role": "실행·제작",
  "model": "codex", "machine": "local",
  "skills": ["AGENTS.md", "skills/build.md"] }
```

## 발주가 흐르는 길

```
AI 팀/런칭 화면에서 발주
        ↓  data/jobs/J…json   (queued)
python3 -m server worker       (내 컴퓨터)
        ↓  엔진 CLI 실행 (프롬프트 파일: data/prompts/)
data/jobs/J…json               (done / failed, 로그·단계별 결과)
```

- 워크플로우는 **직렬**(앞 단계 결과를 이어서) 또는 **병렬**(동시에)로 돕니다.
- 루틴은 cron 5필드(`0 9 * * 1`)로 같은 워크플로우를 주기 실행합니다. 워커가 도는 동안만 동작.
- 발주는 `paths` 로 **고쳐도 되는 범위**를 정할 수 있습니다. 범위 밖 수정은 규칙 위반입니다.

## 에이전트 채점표: 만들기 전에 먼저

에이전트를 붙이기 전에 무엇이 맞고 틀린지, 어디까지 사람이 맡는지, 어디서 멈추는지를 먼저 정합니다.
기준이 없으면 자동화는 일이 아니라 실수를 빠르게 만듭니다.

- 방어선: 통과와 실패 두 값으로 채점하는 표, 사람이 마지막에 하는 네 가지(결제, 계약, 발신, 개인정보), 밖으로 내보내지 않는 것
- 트래킹: 비용, 의도 일치, 성과 세 지표
- 도입 순서: 결정권자, 선도자 1~2명, 인센티브와 승진 경로, 확산
- 가드레일: 권한 분리, 정지 지점, 허용 목록, 기록, 자동 중지

빈 표와 주간 점검표는 [`docs/AGENT_SCORECARD.md`](docs/AGENT_SCORECARD.md) 에 있습니다. 복사해서 `SCORECARD.md` 로 채우세요.

## 브리지 — 사람끼리의 대화는 git 으로

```
bridge/
  inbox/owner/T261211-1_thumbnail.md   리드 → 오너 (결정 필요)
  inbox/lead/T261211-2_qa.md           오너 → 리드 (실행 부탁)
  reports/                             완료 보고
  STATUS.md                            사람이 읽는 현황
```

파일 하나가 요청 하나입니다. 머리말(`id/from/to/status/kind/project`)과 `##` 섹션,
그리고 고르기·승인을 화면으로 만들고 싶으면 `## 확인` + ```` ```confirm ```` JSON 을 씁니다.
자세한 규격은 [`docs/BRIDGE.md`](docs/BRIDGE.md).

## GitHub Pages 로 배포 (선택)

`workflows-templates/deploy-pages.yml` 이 `workbench/` 를 정적 사이트로 올립니다.
`data.json` · `config.json` 이 함께 배포되어 **읽기 전용 데모**가 바로 열립니다.
답 저장·발주 실행은 서버(`./run.sh`)에서만 됩니다.

워크플로 파일은 `workflows-templates/` 에 있습니다. 토큰/앱에 `workflows` 쓰기 권한이 없으면
`.github/workflows/` 로 바로 푸시할 수 없어서, 템플릿으로 두고 **한 번만** 옮겨 주세요.

```bash
mkdir -p .github/workflows && cp workflows-templates/*.yml .github/workflows/
git add .github/workflows && git commit -m "ci: enable workflows" && git push
```

그다음 **Settings → Pages → Source: GitHub Actions**. 자세한 안내는
[`workflows-templates/README.md`](workflows-templates/README.md).

## 자동 업데이트 (업스트림 동기화)

이 저장소는 **범용 코드의 기준점**입니다. 원본 작업대(개인용)에서 성능·기능 개선이 생기면
범용분만 골라 PR 로 가져오는 파이프라인이 있습니다.

```bash
python3 scripts/sync_from_upstream.py --from /path/to/upstream --check   # 무엇이 바뀌는지
python3 scripts/sync_from_upstream.py --from /path/to/upstream --apply   # 적용 + 개인정보 검사
```

- 개인정보·사업 정보가 한 줄이라도 남으면 **적용을 거부**합니다(`scripts/check_pii.py`).
- GitHub Actions(`workflows-templates/sync-upstream.yml`)는 주 1회 확인하고, 안전할 때만 PR 을 엽니다.
- 반대 방향(이 저장소 → 개인 작업대)은 `scripts/sync_to_downstream.sh` 를 씁니다.

## 구조

```
my-ai-team/
├── workbench/          화면 (원본 작업대 UI 1:1 이식) · data.json 샘플 · campaigns.json
├── server/             config · bridge · github · jobs(worker) · board · app
├── config/             presets.json · engines.json · config.example.json
├── bridge/             요청·답·보고 (git)
├── docs/               구조 · 브리지 규격 · 에이전트 채점표
├── scripts/            setup 보조 · build_site · check_pii · sync
├── tests/              pytest (API·브리지·발주·워커·렌더·성가·개인정보)
├── CLAUDE.md           Claude Code 용 작업 규칙 (+ 첫 실행 인터뷰)
├── AGENTS.md           Codex/Antigravity 용 작업 규칙 (+ 첫 실행 인터뷰)
├── GEMINI.md           Gemini CLI 용
└── .antigravity/       Antigravity 워크플로 가이드
```

## 보안

- 서버는 기본 `127.0.0.1` 에만 바인딩합니다. 외부 공개는 직접 리버스 프록시를 두세요.
- 토큰은 `.env`/환경 변수에만. `.env` 는 `.gitignore` 에 포함.
- 브리지 답변은 **지정된 경로 안의 파일**만 수정합니다(경로 탈출 거부).
- 정적 배포(Pages)에서는 쓰기 기능이 꺼집니다.

## 라이선스

MIT. 회사·채널 이름을 넣지 않은 범용 템플릿입니다.
