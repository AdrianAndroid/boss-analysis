#!/bin/zsh
# 百度招聘三渠道断点续采驱动：反复调用 ego-browser 采集器，直到三个 checkpoint 全部 complete。
# 用法：zsh scripts/run_baidu_collect.sh
# 进度日志：/tmp/baidu-collect.log；详细数据：data/baidu-<channel>/checkpoint.json
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
EGO="/Users/zhaojian/.local/bin/ego-browser"
LOG="/tmp/baidu-collect.log"
MAX_ITERS="${1:-80}"

: > "$LOG"
echo "DRIVER_START $(date '+%F %T') root=$ROOT" >> "$LOG"

for i in $(seq 1 "$MAX_ITERS"); do
  echo "=== iter $i $(date '+%H:%M:%S') ===" >> "$LOG"
  "$EGO" nodejs < scripts/fetch_baidu_ego.mjs >> "$LOG" 2>&1
  python3 -I scripts/baidu_collect_status.py >> "$LOG" 2>&1
  status_code=$?
  if [ $status_code -eq 0 ]; then
    echo "DRIVER_EXIT all-complete iter=$i $(date '+%H:%M:%S')" >> "$LOG"
    exit 0
  fi
  if [ $status_code -eq 2 ]; then
    echo "DRIVER_EXIT risk-stop iter=$i $(date '+%H:%M:%S') — 等待人工处理后续采" >> "$LOG"
    exit 3
  fi
  sleep 2
done

echo "DRIVER_EXIT iteration-cap=$MAX_ITERS $(date '+%H:%M:%S')" >> "$LOG"
exit 2
