#!/usr/bin/env bash
# 작업대 실행 — .venv 가 있으면 그것으로.
set -euo pipefail
cd "$(dirname "$0")"
if [ -x .venv/bin/python ]; then PYBIN=.venv/bin/python; else PYBIN=python3; fi
exec env PYTHONPATH=. "$PYBIN" -m server serve "$@"
