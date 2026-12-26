#!/usr/bin/env python3
"""检查京东四渠道采集进度（配置：config/jd_boards.json）。

用法：
  python3 -I scripts/jd_collect_status.py            # 全部
  python3 -I scripts/jd_collect_status.py jd-social  # 单渠道

退出码：0 全部 complete；2 任一渠道风控停止；1 仍有渠道未完成。
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cfg_path = os.path.join(ROOT, "config", "jd_boards.json")
with open(cfg_path, encoding="utf-8") as f:
    cfg = json.load(f)

only = sys.argv[1] if len(sys.argv) > 1 else None
boards = [b for b in cfg.get("boards", []) if not only or b["key"] == only]

all_done = True
risk_stop = False
parts = []
for board in boards:
    label = board.get("key")
    path = os.path.join(ROOT, "data", board["dir"], "checkpoint.json")
    if not os.path.exists(path):
        all_done = False
        parts.append(f"{label}:未开始")
        continue
    with open(path, encoding="utf-8") as f:
        cp = json.load(f)
    cov = cp.get("coverage", {})
    n = len(cp.get("records", []))
    total = cov.get("total_declared") or board.get("probe_total_2026_12_26") or "?"
    failure = cp.get("failure") or {}
    if failure.get("risk") or cov.get("status") == "risk_stopped":
        risk_stop = True
        all_done = False
        parts.append(f"{label}:风控停止 第{failure.get('page', '?')}页")
    elif cov.get("complete"):
        parts.append(f"{label}:{n}/{total} 完成")
    else:
        all_done = False
        nxt = (cp.get("next") or {}).get("page", "?")
        parts.append(f"{label}:{n}/{total} 第{nxt}页")

print(" ".join(parts))
if risk_stop:
    sys.exit(2)
sys.exit(0 if all_done else 1)
