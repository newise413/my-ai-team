# CLAUDE.md — My AI Team 작업 규칙 (Claude Code)

이 저장소는 **1인 기업·팀의 AI 작업대**입니다. 화면(작업대)은 `workbench/`, 서버는 `server/`,
요청·답은 `bridge/` 마크다운, 발주는 `data/jobs/` JSON 으로 흐릅니다.

## 처음 실행하면 — 30초 인터뷰부터

사용자가 이 저장소를 처음 열었거나 "시작하자 / 세팅해줘"라고 하면, **바로 파일을 고치지 말고**
아래 3가지를 짧게 물어보세요. 한 번에 다 물어도 되고, 답이 이미 있으면 건너뜁니다.

1. **어디에 쓰시나요?**
   - 유튜브·콘텐츠 채널 운영 → `WB_PRESET=creator`
   - 나만의 AI 에이전트 팀 만들기 → `WB_PRESET=creator` + 모듈 `bridge,agents,workflows,status`
   - 1인 기업·비즈니스 운영 → `WB_PRESET=consulting` + 모듈 `bridge,agents,launch`
   - 개발·프로덕트 팀 협업 → `WB_PRESET=product` + 모듈 `bridge,agents,workflows`
2. **주로 쓰는 AI 툴은?** Claude Code / Codex / Antigravity / 여러 개
   → `WB_DEFAULT_ENGINE=claude|codex|antigravity` (여러 개면 `claude` 로 두고 에이전트별로 나눔)
3. **혼자 / 팀원·리드와 함께?**
   → 함께면 `bridge/inbox/` 로 확인 카드를 주고받고, 혼자면 본인이 오너이자 리드입니다.

답을 받으면 **바로 세팅**하세요.

```bash
# 1) .env 채우기 (없는 키만)
#    WB_PRESET, WB_DEFAULT_ENGINE, WB_MODULES, WB_REPO, WB_BRANCH
# 2) 의존성
python3 -m pip install -r requirements.txt
# 3) 데모 브리지 + 확인
python3 -m server board
```

그리고 사용자에게 **한 줄 세팅 요약**과 **다음 명령**을 알려 주세요.

```
./run.sh                              # http://127.0.0.1:8787
python3 -m server worker              # 발주 실행
```

## 저장소 지도

| 경로 | 무엇 |
| --- | --- |
| `workbench/index.html` | 화면 (원본 작업대 UI 1:1 이식, 데이터는 `/api/data`) |
| `workbench/data.json` | 샘플 데이터 (에피소드·기획·레퍼런스·레이더·캠페인) |
| `workbench/campaigns.json` | 런칭·캠페인 체크리스트 |
| `server/config.py` | env > `data/config.json` > `config.example.json` 병합 |
| `server/bridge.py` | 브리지 마크다운 파싱·답변 기록 |
| `server/board.py` | 요청·프로젝트·발주를 보드로 |
| `server/jobs.py` | 발주 큐·워커·워크플로우·루틴 |
| `server/github.py` | 토큰/gh 로 GitHub 읽기·쓰기 (토큰은 서버에만) |
| `server/workbench.py` | 화면이 먹는 DATA 조립 |
| `config/presets.json` | 프리셋 3종 (라벨·단계·게이트·샘플) |
| `config/engines.json` | 엔진 정의 (bin·args·skills) |
| `bridge/` | 요청·답·보고 (git) |

## 명령

```bash
python3 -m server serve            # 작업대 (127.0.0.1:8787)
python3 -m server worker --once    # 대기 발주 전부 실행
python3 -m server worker           # 계속 실행 (+루틴)
python3 -m server board --json     # 현재 보드
python3 -m pytest -q               # 테스트
python3 scripts/check_pii.py       # 개인정보 0건 검사
python3 scripts/build_site.py      # Pages 용 _site/
```

## 규칙 (사람이 정한 경계)

1. **승인은 사람만.** `## answer` 를 채우는 것은 사람의 결정입니다. AI 가 스스로 `status: answered` 로 바꾸지 마세요.
2. **범위 밖 수정 금지.** 발주에 `paths` 가 있으면 그 안만 고칩니다.
3. **원문에 없는 인용·숫자 금지.** 확인되지 않으면 "확인 필요"로 남깁니다.
4. **토큰·비밀은 `.env` 에만.** 코드·커밋·화면·로그에 쓰지 않습니다.
5. **개인정보 0건.** 이름·회사·채널·계정을 코드/샘플에 넣지 않습니다. `scripts/check_pii.py` 가 막습니다.
6. **화면은 원본 작업대의 디자인을 유지.** 새 기능은 `AI 팀`·`런칭` 탭이나 설정 안에, 같은 `.sheet/.pill/.btn` 스타일로.

## 브리지 규격 (요약)

```markdown
---
id: T261211-1
from: lead
to: owner
created: 2026-12-11
status: open          # open → answered | done
kind: question        # question | task | info
project: EP2
title: 썸네일 A/B 중 하나를 골라 주세요
---
## 요청
...
## 선택지
- A · ...
- B · ...
## 확인
```confirm
{"why":"...","due":"2026-12-12","questions":[{"id":"pick","type":"choice","ask":"...","options":[{"key":"A","label":"..."}]}]}
```
## answer
```

- `## 확인` 의 `type`: `choice` · `approve` · `task` · `ack` · `text`.
- 답을 쓸 때는 `status` 를 `answered`(작업이면 `done`)로, `answered_by`/`answered_at` 을 남깁니다.
- 전체 규격: `docs/BRIDGE.md`.

## 발주 규격

`data/jobs/J…json` 한 건이 발주 하나입니다. 워커가 `queued` 를 집어 `running` → `done|failed` 로 바꿉니다.

```json
{"kind":"task","title":"초안 다듬기","prompt":"...","engine":"claude","agent":"builder","repo":"owner/repo","paths":["docs/"]}
```

워크플로우는 `steps` 와 `mode: serial|parallel` 을 가집니다. 루틴은 `routines.json` 상태로 다음 실행을 계산합니다.

## 에이전트를 붙이기 전

새 에이전트나 발주 루틴을 붙이기 전에 `docs/AGENT_SCORECARD.md` 의 방어선과 트래킹 표를 먼저 채웁니다.
판정은 통과와 실패 두 값만 쓰고, 결제와 계약, 대외 발신, 개인정보는 사람이 마지막에 누릅니다.

## 새 기능을 넣을 때

1. 데이터가 필요하면 `server/workbench.py` 의 `build_data()` 에 키를 추가하고 `workbench/data.json` 에 샘플을 넣습니다.
2. 화면은 `workbench/index.html` 의 `VIEWS`/`RENDER` 에 뷰를 추가합니다(원본 구조 유지).
3. API 는 `server/app.py` 에 라우트를 추가하고 `tests/` 에 테스트를 씁니다.
4. `python3 -m pytest -q` 와 `scripts/check_pii.py` 를 통과해야 끝입니다.
