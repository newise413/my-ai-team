# AGENTS.md — My AI Team 작업 규칙 (Codex · Antigravity · 기타 CLI)

이 저장소는 **git 으로 주고받는 AI 작업대**입니다. 사람은 확인 카드로 결정하고,
AI 는 `bridge/` 와 `data/jobs/` 를 통해 일을 받습니다. 무거운 앱 없이
템플릿 레포 + 웹 보드 + 경량 워커로 동작합니다.

## 처음 실행 — 30초 인터뷰 (건너뛰지 말 것)

사용자가 처음 이 저장소를 열면, 파일을 고치기 전에 3가지를 물어보세요.
이미 `.env` 에 답이 있으면 확인만 하고 넘어갑니다.

| # | 질문 | 매핑 |
| --- | --- | --- |
| 1 | 어디에 쓰나요? (유튜브 채널 / 나만의 AI 에이전트 팀 / 1인 기업 운영 / 개발·프로덕트) | `WB_PRESET=creator|consulting|product` |
| 2 | 주로 쓰는 AI 툴? (Claude Code / Codex / Antigravity / 여러 개) | `WB_DEFAULT_ENGINE=claude|codex|antigravity` |
| 3 | 혼자 / 팀·리드와 함께? | 함께면 브리지 확인 카드 사용 |

목적별 기본 모듈:

- 유튜브·콘텐츠: `WB_MODULES=bridge,agents,workflows`
- AI 에이전트 팀: `WB_MODULES=bridge,agents,workflows,status`
- 1인 기업: `WB_MODULES=bridge,agents,launch`
- 개발·프로덕트: `WB_MODULES=bridge,agents,workflows`

세팅 후 다음을 실행하고 결과를 알려 주세요.

```bash
python3 -m pip install -r requirements.txt
python3 -m server board          # 현재 보드 확인
./run.sh                         # 작업대
python3 -m server worker         # 발주 실행 (다른 창)
```

## 작업 규칙

1. **사람의 승인을 대신하지 않는다.** `bridge/**.md` 의 `## answer` 는 사람 몫입니다.
2. **발주 범위(`paths`) 밖을 고치지 않는다.**
3. **확인되지 않은 인용·숫자를 쓰지 않는다.**
4. **비밀은 `.env` 에만.** 로그·코드·화면·커밋에 남기지 않는다.
5. **개인정보·회사명을 넣지 않는다.** `python3 scripts/check_pii.py` 가 실패하면 끝난 것이 아니다.
6. **화면은 원본 작업대의 레이아웃을 유지한다.** 새 탭은 `AI 팀`·`런칭` 아래, 같은 스타일로.

## 발주 받는 법 (워커가 부르는 형태)

워커는 프롬프트 파일(`data/prompts/<job>.md`)과 함께 엔진을 실행합니다.
그 파일에는 역할·머신·읽을 지침·고쳐도 되는 범위가 들어 있습니다.
먼저 `CLAUDE.md`(또는 이 파일)와 `skills/` 를 읽고, 바뀐 파일과 검증 결과만 짧게 보고하세요.

## 에이전트를 붙이기 전

새 에이전트나 발주 루틴을 붙이기 전에 `docs/AGENT_SCORECARD.md` 의 방어선과 트래킹 표를 먼저 채웁니다.
판정은 통과와 실패 두 값만 쓰고, 결제와 계약, 대외 발신, 개인정보는 사람이 마지막에 누릅니다.

## 끝내기 전 체크

```bash
python3 -m pytest -q
python3 scripts/check_pii.py
```
