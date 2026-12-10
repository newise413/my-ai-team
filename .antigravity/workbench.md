# Antigravity — 작업대 가이드

Antigravity 는 GUI 에이전트 IDE 입니다. 이 저장소에서는 **에이전트가 작업대 규칙을 읽고
같은 발주 형식으로 일하는 것**이 핵심입니다.

## 시작

1. 이 폴더를 Antigravity 워크스페이스로 엽니다.
2. 에이전트 지침으로 `AGENTS.md` 를 읽게 합니다(이 폴더 기준).
3. 처음이면 3가지 인터뷰(목적 · AI 툴 · 혼자/팀) → `.env` 세팅.
4. 작업대는 `./run.sh`, 발주 실행은 `python3 -m server worker`.

## 이 저장소에서 Antigravity 에이전트가 하는 일

- `data/prompts/<job>.md` 의 지시를 읽고, `paths` 범위 안에서 파일을 고칩니다.
- 결과는 `data/jobs/<job>.json` 의 `result` 로 돌아가고, 화면 `AI 팀` 탭에 보입니다.
- 승인·최종 확인은 사람이 `bridge/` 에 남깁니다. 에이전트는 대신 결정하지 않습니다.

## 엔진 등록

`config/engines.json` 의 `antigravity` 항목이 `antigravity --prompt "{prompt}"` 로 실행합니다.
CLI 가 없는 환경에서는 `AI 팀` 화면에서 `claude`/`codex` 로 바꾸거나,
`WB_CUSTOM_ENGINE_CMD` 로 IDE 실행 명령을 지정하세요.

```json
{ "key": "custom", "label": "Antigravity (custom)", "bin": "", "args": [], "mode": "manual", "skills": "AGENTS.md" }
```

```bash
WB_CUSTOM_ENGINE_CMD='antigravity run {prompt}'
```

## 흐름

```
작업대(AI 팀) ──발주──▶ data/jobs/*.json ──워커──▶ Antigravity 에이전트
      ▲                                              │
      └──────────── result · 로그 · 단계별 결과 ◀────┘
```
