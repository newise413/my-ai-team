# GitHub Actions 워크플로 (설치용)

이 폴더의 파일 3개를 `.github/workflows/` 로 옮기면 GitHub Actions 가 켜집니다.
(Pickle 처럼 `workflows` 쓰기 권한이 없는 자동화로 푸시할 때는 이렇게 템플릿으로 두고,
사람이 GitHub 웹에서 한 번 옮겨 주면 됩니다.)

| 파일 | 하는 일 | 켜는 법 |
| --- | --- | --- |
| `ci.yml` | 테스트 + 개인정보 검사 + 정적 빌드 | PR·push 마다 자동 |
| `deploy-pages.yml` | `workbench/` 를 GitHub Pages 로 | Settings → Pages → Source: GitHub Actions |
| `sync-upstream.yml` | 업스트림 작업대 개선을 PR 로 | Variables `UPSTREAM_REPO`, Secret `UPSTREAM_TOKEN` (선택) |

## 웹에서 1분 설치

1. 저장소 → **Add file → Create new file**
2. 파일 이름에 `.github/workflows/ci.yml` 입력
3. 이 폴더의 `ci.yml` 내용을 붙여 넣고 **Commit**
4. `deploy-pages.yml`, `sync-upstream.yml` 도 같은 방법으로
5. Pages: **Settings → Pages → Build and deployment → Source: GitHub Actions**

또는 로컬에서:

```bash
mkdir -p .github/workflows
cp workflows-templates/*.yml .github/workflows/
git add .github/workflows && git commit -m "ci: enable workflows" && git push
```

> `workflows` 쓰기 권한이 있는 토큰/앱이면 이 단계 없이 바로 `.github/workflows/` 에 둘 수 있습니다.
