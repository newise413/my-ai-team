# 브리지 규격

브리지는 **사람끼리의 대화를 git 으로** 하는 곳입니다. 파일 하나가 요청 하나입니다.

```
bridge/
  inbox/owner/   리드 → 오너  (결정이 필요)
  inbox/lead/    오너 → 리드  (실행 부탁)
  reports/       완료 보고 (T…_report.md)
  STATUS.md      사람이 읽는 현황 (선택)
```

## 파일 이름

`inbox/<받는 사람>/T<yymmdd>-<n>_<슬러그>.md` — 예: `inbox/owner/T261211-1_thumbnail.md`.
번호는 같은 날짜 안에서 1부터 증가합니다. 서버가 자동으로 겹치지 않게 만듭니다.

## 머리말

```yaml
---
id: T261211-1
title: 썸네일 A/B 중 하나를 골라 주세요
from: lead
to: owner
created: 2026-12-11
status: open        # open | answered | done | closed
kind: question      # question | task | info
project: EP2        # 선택
---
```

## 본문 섹션

- `## 요청` (또는 `## 질문`) — 무엇을 정하면 되는지.
- `## 선택지` — `- ` 목록. 화면에서 고르기 버튼의 기본이 됩니다.
- `## 근거` — 링크·문서 경로.
- `## 확인` — 화면 카드 모양(JSON). 아래 참고.
- `## answer` — 사람이 채우는 답. 서버가 보내기를 누르면 자동으로 채웁니다.

### `## 확인` JSON

```json
{
  "why": "왜 지금 필요한지 한 줄",
  "due": "2026-12-12",
  "questions": [
    { "id": "pick", "type": "choice", "ask": "썸네일 한 장",
      "options": [
        { "key": "A", "label": "큰 글씨", "points": ["모바일 가독성"], "rec": true },
        { "key": "B", "label": "인물 중심", "points": ["신뢰"] }
      ] },
    { "id": "copy", "type": "approve", "ask": "문구 괜찮으세요?", "show": "제목: …\n고정 댓글: …" },
    { "id": "job", "type": "task", "ask": "해 주실 일", "steps": ["1단계", "2단계"] },
    { "id": "note", "type": "text", "ask": "한 줄 메모" }
  ],
  "links": [ { "label": "기획서", "url": "https://…" } ]
}
```

`type`: `choice` · `approve` · `task` · `ack` · `text`.
`approve` 는 `show` 로 원문을 보여 주고 좋아요/고쳐 주세요를 받습니다.

## 답을 기록하면

`status` 가 `answered`(작업이면 `done`)로 바뀌고 `answered_by` · `answered_at` 이 붙습니다.
본문의 `## answer` 에는 고른 값과 메모가 한 줄씩 남습니다. 나머지 내용은 그대로 보존됩니다.

## 왜 git 인가

- 누가·언제·무엇을 결정했는지 커밋으로 남습니다.
- AI 에게는 "읽을 수 있는 근거"가 됩니다(지어낸 답을 줄입니다).
- 도구가 바뀌어도 파일은 그대로입니다.
