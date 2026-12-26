#!/bin/zsh
# 国内 ATS（Moka / 飞书招聘门户）断点续采驱动：反复调用 ego-browser 采集器，直到该平台所有板 complete。
# 用法：zsh scripts/run_cn_ats_collect.sh <moka|feishu> [最大轮次，默认 80]
# 进度日志：/tmp/cn-ats-<platform>-collect.log；数据：data/<platform>-<board>/checkpoint.json
set -u

PLATFORM="${1:-}"
if [[ "$PLATFORM" != "moka" && "$PLATFORM" != "feishu" ]]; then
  echo "用法：zsh scripts/run_cn_ats_collect.sh <moka|feishu> [轮次]" >&2
  exit 4
fi

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
EGO="/Users/zhaojian/.local/bin/ego-browser"
LOG="/tmp/cn-ats-${PLATFORM}-collect.log"
MAX_ITERS="${2:-80}"

: > "$LOG"
echo "DRIVER_START platform=$PLATFORM $(date '+%F %T') root=$ROOT" >> "$LOG"

for i in $(seq 1 "$MAX_ITERS"); do
  echo "=== iter $i $(date '+%H:%M:%S') ===" >> "$LOG"
  # ego node 不透传环境变量/脚本参数：把平台选择作为全局变量前缀拼到采集器源码前。
  { printf 'globalThis.ATS_PLATFORM="%s";\n' "$PLATFORM"; cat scripts/fetch_cn_ats_ego.mjs; } \
    | "$EGO" nodejs >> "$LOG" 2>&1
  python3 -I scripts/cn_ats_collect_status.py "$PLATFORM" >> "$LOG" 2>&1
  code=$?
  if [ $code -eq 0 ]; then
    echo "DRIVER_EXIT all-complete platform=$PLATFORM iter=$i $(date '+%H:%M:%S')" >> "$LOG"
    exit 0
  fi
  if [ $code -eq 2 ]; then
    echo "DRIVER_EXIT risk-stop platform=$PLATFORM iter=$i $(date '+%H:%M:%S') — 等待人工处理后续采" >> "$LOG"
    exit 3
  fi
  sleep 2
done

echo "DRIVER_EXIT iteration-cap platform=$PLATFORM $MAX_ITERS $(date '+%H:%M:%S')" >> "$LOG"
exit 2
