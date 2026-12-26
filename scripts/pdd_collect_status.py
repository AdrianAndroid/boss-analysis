#!/usr/bin/env python3
"""检查拼多多校招采集进度。

退出码：0 完成；2 风控停止；1 进行中。
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
path = os.path.join(ROOT, "data", "pdd-campus", "checkpoint.json")
if not os.path.exists(path):
    print("pdd-campus:未开始")
    sys.exit(1)
with open(path, encoding="utf-8") as f:
    cp = json.load(f)
cov = cp.get("coverage", {})
n = len(cp.get("records", []))
total = cov.get("total_declared") or "?"
phase = cov.get("phase", "?")
detail_done = cov.get("detail_done", 0)
detail_total = cov.get("detail_total", 0)
failure = cp.get("failure") or {}
if failure.get("risk") or cov.get("status") == "risk_stopped":
    print(f"pdd-campus:风控停止 phase={phase}")
    sys.exit(2)
if cov.get("complete"):
    print(f"pdd-campus:{n}/{total} 完成 details={detail_done}/{detail_total}")
    sys.exit(0)
nxt = (cp.get("next") or {}).get("page", "?")
print(f"pdd-campus:{n}/{total} phase={phase} page={nxt} details={detail_done}/{detail_total}")
sys.exit(1)
