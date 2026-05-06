#!/usr/bin/env bash
# Kiểm tra nhanh GET /monitor/pages — cần JWT trong biến môi trường (không commit token).
#   export E2E_PAGE_MONITOR_TOKEN="<jwt>"
#   chmod +x scripts/e2e_page_monitor_check.sh && ./scripts/e2e_page_monitor_check.sh

set -euo pipefail
BASE="${BASE_URL:-http://127.0.0.1:8001/api/v1}"

if [[ -z "${E2E_PAGE_MONITOR_TOKEN:-}" ]]; then
  echo "Set E2E_PAGE_MONITOR_TOKEN to your JWT." >&2
  exit 1
fi

curl -sS -H "Authorization: Bearer ${E2E_PAGE_MONITOR_TOKEN}" \
  -H "Content-Type: application/json" \
  "${BASE}/monitor/pages" | jq .
