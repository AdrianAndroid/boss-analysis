#!/usr/bin/env python3
"""检查阿里巴巴四渠道采集进度。全部 complete 退出 0；风控停止退出 2；否则 1。"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHANNELS = [
    ("social", "alibaba-social", "社招"),
    ("campus-graduate", "alibaba-campus-graduate", "2027应届"),
    ("intern-daily", "alibaba-intern-daily", "日常实习"),
    ("intern-research", "alibaba-intern-research", "研究型实习"),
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
        parts.append(f"{label}:风控停止 第{failure.get('pageIndex', '?')}页")
    elif cov.get("complete"):
        parts.append(f"{label}:{n}/{total} 完成")
    else:
        all_done = False
        nxt = (cp.get("next") or {}).get("pageIndex", "?")
        parts.append(f"{label}:{n}/{total} 第{nxt}页")

print(" ".join(parts))
if risk_stop:
    sys.exit(2)
sys.exit(0 if all_done else 1)
