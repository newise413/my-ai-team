# GEMINI.md — My AI Team (Gemini CLI)

이 저장소의 작업 규칙은 `AGENTS.md` 와 같습니다. 먼저 읽어 주세요.

요약:
1. 처음 실행이면 3가지만 인터뷰(목적 · AI 툴 · 혼자/팀) → `.env` 의 `WB_PRESET` · `WB_DEFAULT_ENGINE` · `WB_MODULES`.
2. 승인(`## answer`)은 사람만. 발주 범위(`paths`) 밖 수정 금지. 확인되지 않은 인용·숫자 금지.
3. 비밀은 `.env` 에만, 개인정보 0건(`python3 scripts/check_pii.py`).
4. 화면은 원본 작업대 레이아웃 유지. 새 기능은 `AI 팀`·`런칭` 탭에 같은 스타일로.

```bash
python3 -m pip install -r requirements.txt
python3 -m server serve      # http://127.0.0.1:8787
python3 -m server worker     # 발주 실행
```
