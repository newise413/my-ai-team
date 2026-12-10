# bridge — 요청·답·보고

사람끼리의 대화를 git 으로 주고받는 곳입니다. 파일 하나가 요청 하나입니다.

- `inbox/owner/` — 리드가 오너에게 (결정이 필요)
- `inbox/lead/` — 오너가 리드에게 (실행 부탁)
- `reports/` — 완료 보고

작업대 화면에서 "보내기"를 누르면 이 폴더의 `## answer` 가 채워지고 `status` 가 바뀝니다.
형식은 [`docs/BRIDGE.md`](../docs/BRIDGE.md) 를 보세요.

새 요청은 화면의 "새 요청" 또는 아래처럼 파일을 추가해도 됩니다.

````markdown
---
id: T261211-1
title: 이번 주 발행 문구 확인
from: lead
to: owner
created: 2026-12-11
status: open
kind: approve
project: EP2
---
## 요청
아래 문구로 발행해도 될까요?
## 확인
```confirm
{"why":"발행 전 마지막 확인","questions":[{"id":"ok","type":"approve","ask":"문구 괜찮으세요?","show":"제목: …"}]}
```
````
