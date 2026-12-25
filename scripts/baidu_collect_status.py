#!/usr/bin/env python3
"""检查百度三渠道采集进度。全部 complete 时退出码 0，否则退出码 1。"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHANNELS = [
    ("social", "baidu-social", "社招"),
    ("campus", "baidu-campus", "校招"),
    ("intern", "baidu-intern", "实习"),
]

all_done = True
risk_stop = False
parts = []
for key, dirname, label in CHANNELS:
    path = os.path.join(ROOT, "data", dirname, "checkpoint.json")
    if not os.path.exists(path):
        all_done = False
        parts.append(f"{label}:未开始")
        continue
    with open(path, encoding="utf-8") as f:
        cp = json.load(f)
    cov = cp.get("coverage", {})
    n = len(cp.get("records", []))
    total = cov.get("total_declared") or "?"
    failure = cp.get("failure") or {}
    if failure.get("risk") or cov.get("status") == "risk_stopped":
        risk_stop = True
        all_done = False
        parts.append(f"{label}:风控停止 第{failure.get('curPage', '?')}页")
    elif cov.get("complete"):
        parts.append(f"{label}:{n}/{total} 完成")
    else:
        all_done = False
        nxt = (cp.get("next") or {}).get("curPage", "?")
        parts.append(f"{label}:{n}/{total} 第{nxt}页")

print(" ".join(parts))
if risk_stop:
    sys.exit(2)
sys.exit(0 if all_done else 1)
