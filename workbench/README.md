# workbench — 화면

`index.html` 은 **원본 작업대 UI 를 1:1 로 이식한 단일 파일**입니다.
원본에 박혀 있던 개인 데이터(썸네일 425장·에피소드·채널 리서치)를 걷어내고,
같은 모양의 데이터를 `/api/data` (없으면 `data.json`)에서 받습니다.

## 데이터 계약

화면은 아래 키를 읽습니다. 서버(`server/workbench.py`)가 샘플 + 브리지 + 설정을 합쳐 돌려줍니다.

| 키 | 쓰는 곳 |
| --- | --- |
| `episodes` · `stages` · `gates` | 오늘 · 회차 파이프라인 |
| `bridge.items` | 오너 확인 · 오너께 보낸 요청 |
| `plans` · `refs` · `voice` | 기획 검수 · 레퍼런스 · 시청자 반응 |
| `kpi` · `targets` · `radar` | 성과 · 주제 레이더 |
| `campaigns` | 런칭·캠페인 |
| `config` (brand·roles·engines·agents·workflows·modules) | AI 팀 · 위자드 |
| `ops` | 운영 점검 |

## 고치기

- 문구·레이아웃은 원본 구조를 유지한 채 `index.html` 안에서 고칩니다.
- 새 화면은 `VIEWS` · `RENDER` · `<section class="view">` 세 곳에 추가합니다.
- `data.json` 은 샘플입니다. 실제 운영 데이터는 `bridge/`(요청)와 `data/`(발주·설정)로 들어옵니다.

## 정적 배포

`scripts/build_site.py` 가 `_site/index.html` · `data.json` · `config.json` 을 만듭니다.
GitHub Pages 에서는 읽기 전용으로 열리고, 답 저장·발주 실행은 서버에서만 됩니다.
