#!/usr/bin/env python3
"""阿里快照二次修复：
1) 校招三个渠道重建 url = {origin}/campus/position/<id>?deptCodes=（接口不返回 positionUrl）。
2) 校验社招总数缺口并列出缺失 id（补充采集走 ego 单页脚本）。"""
import json
import sys

ROOT = "/Users/zhaojian/Desktop/boss-analysis"
CAMPUS = {
    "alibaba-campus-graduate": "https://campus-talent.alibaba.com",
    "alibaba-intern-daily": "https://campus-talent.alibaba.com",
    "alibaba-intern-research": "https://campus-talent.alibaba.com",
}

fixed = 0
for d, origin in CAMPUS.items():
    path = f"{ROOT}/data/{d}/checkpoint.json"
    with open(path, encoding="utf-8") as f:
        cp = json.load(f)
    for r in cp["records"]:
        expected = f"{origin}/campus/position/{r['postId']}"
        if r.get("url") != expected:
            r["url"] = expected
            fixed += 1
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cp, f, ensure_ascii=False, indent=2)
        f.write("\n")
print(f"重建校招 url {fixed} 条")

path = f"{ROOT}/data/alibaba-social/checkpoint.json"
with open(path, encoding="utf-8") as f:
    cp = json.load(f)
ids = {r["postId"] for r in cp["records"]}
print(f"社招 {len(ids)}/{cp['coverage']['total_declared']}，缺失需 ego 补第 {cp['coverage']['pages_processed']} 页")
