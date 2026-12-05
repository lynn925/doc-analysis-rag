#!/usr/bin/env bash
# 单独启动后端（前端已由 npm run dev 启动时使用）
set -euo pipefail
cd "$(dirname "$0")"
exec .venv/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8010
