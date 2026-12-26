#!/usr/bin/env python3
"""检查 Moka / 飞书招聘板采集进度（配置：config/{moka,feishu}_boards.json）。

用法：
  python3 -I scripts/cn_ats_collect_status.py            # 两个平台都查
  python3 -I scripts/cn_ats_collect_status.py moka       # 只查 Moka
  python3 -I scripts/cn_ats_collect_status.py feishu     # 只查飞书

退出码：0 全部 complete；2 任一板风控停止；1 仍有板未完成。
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLATFORMS = [sys.argv[1]] if len(sys.argv) > 1 else ["moka", "feishu"]

all_done = True
risk_stop = False
parts = []

for platform in PLATFORMS:
    cfg_path = os.path.join(ROOT, "config", f"{platform}_boards.json")
    if not os.path.exists(cfg_path):
        continue
    with open(cfg_path, encoding="utf-8") as f:
        cfg = json.load(f)
    for board in cfg.get("boards", []):
        label = board.get("key")
        path = os.path.join(ROOT, "data", board["dir"], "checkpoint.json")
        if not os.path.exists(path):
            all_done = False
            parts.append(f"{platform}:{label}:未开始")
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
            parts.append(f"{platform}:{label}:风控停止 第{failure.get('page', '?')}页")
        elif cov.get("complete"):
            parts.append(f"{platform}:{label}:{n}/{total} 完成")
        else:
            all_done = False
            nxt = (cp.get("next") or {}).get("page", "?")
            parts.append(f"{platform}:{label}:{n}/{total} 第{nxt}页")

print(" ".join(parts))
if risk_stop:
    sys.exit(2)
sys.exit(0 if all_done else 1)
