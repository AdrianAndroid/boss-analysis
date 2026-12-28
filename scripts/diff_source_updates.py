#!/usr/bin/env python3
"""对比最新采集 checkpoint 与已发布的旧 JD 索引，找出这几天「新增的岗位」并归类类型。

旧基线：reports/<日期>/*-jd/data/index.json（已提交，含上次快照的全部职位标题/ID）。
新数据：data/<source>-*/checkpoint.json（ego 采集器产出，schema 跨采集器略有差异，本脚本做通用适配）。

输出：
  --json <path>   结构化结果（供 HTML 报告使用）
  默认打印 Markdown 摘要。

用法：python3 scripts/diff_source_updates.py --json reports/2026-12-28/update-diff.json
"""

import argparse
import glob
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_source_distribution_pies import classify_title  # noqa: E402

# key → (展示名, 旧索引相对路径, 新 checkpoint glob 列表)
REGISTRY = [
    ("bytedance", "字节跳动", "reports/2026-12-22/bytedance-jd/data/index.json",
     ["tmp/bytedance-social/api/[0-9]*.json"]),
    ("kuaishou", "快手", "reports/2026-12-22/kuaishou-jd/data/index.json",
     ["data/kuaishou-social/checkpoint.json", "data/kuaishou-campus/checkpoint.json"]),
    ("alibaba", "阿里巴巴", "reports/2026-12-25/alibaba-jd/data/index.json",
     ["data/alibaba-social/checkpoint.json", "data/alibaba-campus-graduate/checkpoint.json",
      "data/alibaba-intern-daily/checkpoint.json", "data/alibaba-intern-research/checkpoint.json"]),
    ("baidu", "百度", "reports/2026-12-25/baidu-jd/data/index.json",
     ["data/baidu-social/checkpoint.json", "data/baidu-campus/checkpoint.json",
      "data/baidu-intern/checkpoint.json"]),
    ("xiaomi", "小米", "reports/2026-12-26/xiaomi-jd/data/index.json",
     ["data/xiaomi-social/checkpoint.json", "data/xiaomi-campus/checkpoint.json",
      "data/xiaomi-intern/checkpoint.json", "data/xiaomi-top-talent/checkpoint.json"]),
    ("tencent", "腾讯", "reports/2026-12-26/tencent-jd/data/index.json",
     ["data/cn-public-tencent/checkpoint.json"]),
    ("netease", "网易", "reports/2026-12-26/netease-jd/data/index.json",
     ["data/cn-public-netease/checkpoint.json"]),
    ("meituan", "美团", "reports/2026-12-26/meituan-jd/data/index.json",
     ["data/cn-public-meituan/checkpoint.json"]),
    ("jd", "京东", "reports/2026-12-26/jd-jd/data/index.json",
     ["data/jd-social/checkpoint.json", "data/jd-campus-present/checkpoint.json",
      "data/jd-campus-talent/checkpoint.json", "data/jd-campus-internship/checkpoint.json"]),
    ("moonshot", "月之暗面", "reports/2026-12-26/moonshot-jd/data/index.json",
     ["data/moka-moonshot/checkpoint.json"]),
    ("minimax", "MiniMax", "reports/2026-12-26/minimax-jd/data/index.json",
     ["data/feishu-minimax-campus/checkpoint.json", "data/feishu-minimax-social/checkpoint.json"]),
    ("pdd", "拼多多", "reports/2026-12-26/pdd-jd/data/index.json",
     ["data/pdd-campus/checkpoint.json"]),
]

KEEP = re.compile(r"[0-9a-z一-鿿]+")
DATE_RE = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})")


def norm_title(value):
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return "".join(KEEP.findall(text))


def load_old(rel):
    path = ROOT / rel
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data.get("rows", [])
    titles = {norm_title(r[1]) for r in rows if len(r) > 1 and r[1]}
    id_blob = " ".join(str(x) for r in rows for x in (r[0] if len(r) > 0 else "",
                                                       r[8] if len(r) > 8 else ""))
    return {"count": data.get("count", len(rows)), "titles": titles, "id_blob": id_blob}


def rec_id(r):
    fields = r.get("fields") if isinstance(r.get("fields"), dict) else {}
    return str(r.get("postId") or r.get("id") or fields.get("postId") or "")


def rec_title(r):
    return str(r.get("title") or "").strip()


def rec_date(r):
    for key in ("publishTime", "publishDate", "date"):
        value = r.get(key)
        if isinstance(value, str) and DATE_RE.search(value):
            return value[:10]
    fields = r.get("fields") if isinstance(r.get("fields"), dict) else {}
    for key in ("publishDate", "updateDate"):
        value = fields.get(key)
        if isinstance(value, str) and DATE_RE.search(value):
            return value[:10]
    return ""


def rec_category(r):
    if r.get("category"):
        return str(r["category"]).strip()
    fields = r.get("fields") if isinstance(r.get("fields"), dict) else {}
    cats = fields.get("categories")
    if isinstance(cats, list) and cats:
        return str(cats[0]).strip()
    return "官网未分类"


def rec_cities(r):
    cities = r.get("cities")
    if isinstance(cities, list) and cities:
        return [str(c) for c in cities if c]
    fields = r.get("fields") if isinstance(r.get("fields"), dict) else {}
    cities = fields.get("cityZhNames") or fields.get("workLocations")
    if isinstance(cities, list):
        return [str(c) for c in cities if c]
    if isinstance(cities, str) and cities:
        return [cities]
    return []


def load_fresh(patterns):
    records = []
    for pattern in patterns:
        for path in sorted(glob.glob(str(ROOT / pattern))):
            try:
                data = json.loads(Path(path).read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            if isinstance(data, dict) and isinstance(data.get("records"), list):
                batch = data["records"]
            elif isinstance(data, dict) and isinstance(data.get("jobs"), list):
                # 字节分页快照：{"page":n,"count":total,"jobs":[原始职位...]}
                batch = data["jobs"]
            else:
                batch = []
            for r in batch:
                if isinstance(r, dict) and rec_title(r):
                    records.append(r)
    return records


def diff_source(key, name, old_rel, fresh_patterns):
    old = load_old(old_rel)
    fresh = load_fresh(fresh_patterns)
    if old is None:
        return {"key": key, "name": name, "available": False,
                "reason": "缺少旧索引", "fresh_count": len(fresh)}

    new_items = []
    seen_new_titles = set()
    for r in fresh:
        title = rec_title(r)
        # 与各专题发布口径一致：排除官网明确标记的测试职位。
        if re.search(r"测试职位|勿投", title):
            continue
        nt = norm_title(title)
        if not nt or nt in old["titles"] or nt in seen_new_titles:
            continue
        rid = rec_id(r)
        # 标题已不同；若内部 ID 确实出现在旧索引里（个别改名岗），仍以标题变化计入新类型观察，
        # 但打一个 renamed 标记，便于解读。
        renamed = bool(rid) and rid in old["id_blob"]
        seen_new_titles.add(nt)
        date = rec_date(r)
        new_items.append({
            "title": title,
            "direction": classify_title(title),
            "category": rec_category(r),
            "date": date,
            "recent": bool(date and date >= "2026-12-26"),
            "cities": rec_cities(r),
            "url": str(r.get("url") or ""),
            "renamed": renamed,
        })

    by_direction = Counter(i["direction"] for i in new_items)
    by_category = Counter(i["category"] for i in new_items)
    recent = sum(1 for i in new_items if i["recent"])
    return {
        "key": key, "name": name, "available": True,
        "old_count": old["count"], "fresh_count": len(fresh),
        "new_count": len(new_items), "recent_count": recent,
        "new_by_direction": by_direction.most_common(),
        "new_by_category": by_category.most_common(10),
        "new_items": new_items,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", dest="json_path", default="")
    args = parser.parse_args()

    sources = []
    totals_direction = Counter()
    total_new = total_fresh = total_recent = 0
    for key, name, old_rel, patterns in REGISTRY:
        result = diff_source(key, name, old_rel, patterns)
        sources.append(result)
        if result.get("available"):
            total_new += result["new_count"]
            total_fresh += result["fresh_count"]
            total_recent += result["recent_count"]
            totals_direction.update(dict(result["new_by_direction"]))

    payload = {
        "generated": "2026-12-28",
        "baseline": "已发布快照 reports/2026-12-22（字节/快手）、2026-12-25（百度/阿里）、2026-12-26（其余 8 家）",
        "totals": {
            "fresh_records": total_fresh,
            "new_jobs": total_new,
            "recent_new_jobs": total_recent,
            "new_by_direction": totals_direction.most_common(),
        },
        "sources": sources,
    }

    if args.json_path:
        out = ROOT / args.json_path
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"JSON → {out.relative_to(ROOT)}")

    print(f"# 招聘数据更新 · 新增岗位类型（{payload['generated']}）\n")
    print(f"新鲜记录 {total_fresh:,} 条；相对旧快照标题级新增 **{total_new}** 条；其中日期≥2026-12-26 的 {total_recent} 条。\n")
    print("## 新增岗位的方向分布（全来源合并）\n")
    for direction, n in totals_direction.most_common():
        print(f"- {direction}: {n}")
    print("\n## 各来源\n")
    print("| 来源 | 旧快照 | 新采集 | 新增 | 近3天日期 | 新增第一大方向 |")
    print("|---|---:|---:|---:|---:|---|")
    for s in sources:
        if not s.get("available"):
            print(f"| {s['name']} | - | {s.get('fresh_count', 0)} | 旧索引缺失 | - | - |")
            continue
        top_dir = s["new_by_direction"][0] if s["new_by_direction"] else ("-", 0)
        print(f"| {s['name']} | {s['old_count']} | {s['fresh_count']} | **{s['new_count']}** "
              f"| {s['recent_count']} | {top_dir[0]}（{top_dir[1]}） |")


if __name__ == "__main__":
    main()
