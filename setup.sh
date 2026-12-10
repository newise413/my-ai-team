#!/usr/bin/env bash
# my-ai-team 한 번 세팅 — 환경 감지, 의존성, .env, 첫 안내.
# 여러 번 실행해도 안전합니다. 무엇을 할지만 보려면 --dry-run.
set -euo pipefail

PRESET="creator"; ENGINE="claude"; REPO=""; MODULES=""; DRY=0; NO_TOKEN=0
while [ $# -gt 0 ]; do
  case "$1" in
    --preset) PRESET="${2:-creator}"; shift 2 ;;
    --engine) ENGINE="${2:-claude}"; shift 2 ;;
    --repo) REPO="${2:-}"; shift 2 ;;
    --modules) MODULES="${2:-}"; shift 2 ;;
    --no-token) NO_TOKEN=1; shift ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
    *) echo "알 수 없는 옵션: $1"; exit 1 ;;
  esac
done

say() { printf '%s\n' "$*"; }
run() { if [ "$DRY" = "1" ]; then say "[dry] $*"; else eval "$@"; fi; }

say "── my-ai-team setup ─────────────────────────────"
cd "$(dirname "$0")"

# 1) Python
PY="$(command -v python3 || true)"
[ -n "$PY" ] || { echo "python3 가 필요합니다 (3.9+)."; exit 1; }
VER="$("$PY" -c 'import sys;print("%d.%d"%sys.version_info[:2])')"
say "• Python $VER ($PY)"

# 2) venv + deps (flask)
if [ ! -d .venv ]; then
  run "$PY -m venv .venv"
fi
if [ -x .venv/bin/python ]; then
  run ".venv/bin/python -m pip install -q --upgrade pip"
  run ".venv/bin/python -m pip install -q -r requirements.txt"
  say "• .venv 준비 완료 (Flask)"
else
  say "! venv 를 만들지 못했습니다 — 시스템 python 으로 계속합니다."
fi

# 3) GitHub 연결 감지 (토큰은 .env 에만, git 에는 올리지 않음)
GH_OK=0
if command -v gh >/dev/null 2>&1 && gh api user --jq .login >/dev/null 2>&1; then
  GH_OK=1
fi
TOKEN=""
if [ "$NO_TOKEN" = "0" ] && [ "$GH_OK" = "0" ] && [ -n "${GITHUB_TOKEN:-}" ]; then
  TOKEN="$GITHUB_TOKEN"
fi
if [ -z "$REPO" ] && git remote get-url origin >/dev/null 2>&1; then
  URL="$(git remote get-url origin)"
  REPO="$(printf '%s' "$URL" | sed -E 's#(git@github.com:|https://github.com/)##; s#\.git$##')"
fi

# 4) .env  (없는 키만 채운다)
touch .env
chmod 600 .env 2>/dev/null || true
add_env() {  # key value
  key="$1"; val="$2"
  [ -n "$val" ] || return 0
  if grep -q "^${key}=" .env 2>/dev/null; then return 0; fi
  if [ "$DRY" = "1" ]; then say "[dry] .env += ${key}=***"; else printf '%s=%s\n' "$key" "$val" >> .env; fi
}
add_env WB_PRESET "$PRESET"
add_env WB_DEFAULT_ENGINE "$ENGINE"
[ -n "$REPO" ] && add_env WB_REPO "$REPO"
[ -n "$MODULES" ] && add_env WB_MODULES "$MODULES"
[ -n "$TOKEN" ] && add_env GITHUB_TOKEN "$TOKEN"
say "• .env 확인 ($( [ "$GH_OK" = "1" ] && echo 'gh 로그인 감지 — 토큰을 저장하지 않음' || { [ -n "$TOKEN" ] && echo 'GITHUB_TOKEN 사용' || echo '토큰 없음 — 데모/로컬 브리지로 동작'; } ))"

# 5) 데모 브리지 (샘플 요청을 실제 마크다운으로)
if [ "$DRY" = "0" ]; then
  if [ -x .venv/bin/python ]; then PYBIN=.venv/bin/python; else PYBIN=python3; fi
  PYTHONPATH=. "$PYBIN" - <<'PY' || true
from server.config import WorkbenchConfig
from server.jobs import JobStore
from server.board import BoardService
from server.github import GitHub
c = WorkbenchConfig.load()
s = BoardService(c, JobStore(c.data_dir, c), GitHub(token=c.github_token))
if s.mode == "demo":
    s.seed_demo()
print("mode:", s.mode)
PY
fi

cat <<EOF

다음:
  ./run.sh                 작업대 열기 → http://127.0.0.1:8787
  .venv/bin/python -m server worker   (다른 창) AI 발주 실행

프리셋 $PRESET · 엔진 $ENGINE ${REPO:+· 저장소 $REPO}
처음 화면의 30초 인터뷰에서 목적·AI 툴·모듈을 고르면 세팅이 바로 적용됩니다.
EOF
