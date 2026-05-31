#!/usr/bin/env bash
# post-task.sh — Chạy sau mỗi task
# Usage: bash hooks/post-task.sh "<task_slug>" "<status: success|failed>"

set -euo pipefail
TASK="${1:-unknown}"; STATUS="${2:-success}"
TS=$(date '+%Y%m%d-%H%M%S')
LOG=".antigravity/logs/agent.log"
MEM=".antigravity/memory/decisions.log.md"

echo "[${TS}] [POST-TASK] $TASK => $STATUS" >> "$LOG"

# Cập nhật decisions log
cat >> "$MEM" <<MD

## [$TS] $TASK
- Status: $STATUS
- Ghi chú: (điền tự động hoặc thủ công)
MD

echo "✅ Post-task hook complete. Log updated."
