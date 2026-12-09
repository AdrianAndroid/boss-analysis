#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取公司自有招聘板（Greenhouse / Ashby）公开职位接口。

与 BOSS 采集的差别：无需登录、无验证码、频率宽松，因此不受本地采集红线约束，
但仍串行 + 间隔 0.4s，且公司池与关键词全部来自 config/external_ats.json。

落盘（data/external/ats/<抓取日期>/，同时刷新 latest/）：
- jobs_index.json  全量岗位精简记录（公司/标题/地点/链接/正文长度/命中关键词）
- hits_detail.json 命中岗位的技能上下文（供报告取证）
- meta.json        每家的字节数、岗位数、耗时与闸门结果

用法：
    python3 scripts/fetch_ats_jobs.py [--force]
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config", "external_ats.json")
UA = "boss-analysis/0.1 (+local research)"
CONTEXT_CHARS = 260
TEXT_KEEP = 6000


def load_config():
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def dig(obj, path, default=None):
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, dict):
            return default
        cur = cur.get(part)
        if cur is None:
            return default
    return cur


def strip_html(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = text.replace("&lt;", " ").replace("&gt;", " ").replace("&amp;", "&").replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", text).strip()


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.status, resp.read()


def extract_text(job, spec):
    for key in spec["text_keys"]:
        raw = dig(job, key)
        if isinstance(raw, str) and raw.strip():
            return strip_html(raw)
    return ""


def collect(cfg, out_dir):
    keywords = cfg["keywords"]
    index, hits, meta_companies, errors = [], [], [], []
    total_jobs = 0
    started = time.time()

    for comp in cfg["companies"]:
        spec = cfg["endpoints"][comp["ats"]]
        url = spec["url"].format(company=comp["slug"])
        t0 = time.time()
        try:
            status, blob = fetch(url)
        except urllib.error.HTTPError as e:
            errors.append(f"{comp['name']}: HTTP {e.code}")
            meta_companies.append({**comp, "status": e.code, "jobs": 0, "bytes": 0})
            time.sleep(0.4)
            continue
        except Exception as e:
            errors.append(f"{comp['name']}: {type(e).__name__} {e}")
            meta_companies.append({**comp, "status": None, "jobs": 0, "bytes": 0})
            time.sleep(0.4)
            continue

        if status != 200 or len(blob) < spec["min_bytes"]:
            errors.append(f"{comp['name']}: status={status} bytes={len(blob)} < {spec['min_bytes']}")
            meta_companies.append({**comp, "status": status, "jobs": 0, "bytes": len(blob)})
            time.sleep(0.4)
            continue

        try:
            payload = json.loads(blob)
        except json.JSONDecodeError as e:
            errors.append(f"{comp['name']}: JSON 解析失败 {e}")
            meta_companies.append({**comp, "status": status, "jobs": 0, "bytes": len(blob)})
            time.sleep(0.4)
            continue

        jobs = payload.get(spec["jobs_path"]) or []
        for job in jobs:
            title = dig(job, spec["title_key"], "") or ""
            text = extract_text(job, spec)
            blob_text = f"{title}\n{text}"
            matched = []
            contexts = {}
            for kw in keywords:
                m = re.search(kw["pattern"], blob_text, re.I)
                if m:
                    matched.append(kw["key"])
                    start = max(0, m.start() - 110)
                    contexts[kw["key"]] = blob_text[start:m.start() + CONTEXT_CHARS].strip()
            loc = dig(job, spec["location_key"], "")
            if isinstance(loc, dict):
                loc = loc.get("name") or loc.get("address") or ""
            rec = {
                "company": comp["name"],
                "ats": comp["ats"],
                "focus": comp["focus"],
                "title": title,
                "location": loc or "",
                "url": dig(job, spec["url_key"], "") or "",
                "updated": str(dig(job, spec["updated_key"], "") or ""),
                "text_len": len(text),
                "hits": matched,
            }
            index.append(rec)
            if matched:
                hits.append({**rec, "contexts": contexts, "text": text[:TEXT_KEEP]})
        total_jobs += len(jobs)
        meta_companies.append({
            **comp,
            "status": status,
            "jobs": len(jobs),
            "bytes": len(blob),
            "hits": sum(1 for r in index[-len(jobs):] if r["hits"]) if jobs else 0,
            "seconds": round(time.time() - t0, 2),
        })
        print(f"[ok] {comp['name']:12s} jobs={len(jobs):4d} bytes={len(blob):>9d} "
              f"hits={meta_companies[-1]['hits']}")
        time.sleep(0.4)

    meta = {
        "source": "ats_public_boards",
        "fetched_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "endpoints": list(cfg["endpoints"]),
        "companies_ok": sum(1 for c in meta_companies if c.get("status") == 200),
        "companies_total": len(cfg["companies"]),
        "jobs_total": total_jobs,
        "jobs_indexed": len(index),
        "hits_total": len(hits),
        "seconds": round(time.time() - started, 1),
        "errors": errors,
        "companies": meta_companies,
    }

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "jobs_index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "hits_detail.json"), "w", encoding="utf-8") as f:
        json.dump(hits, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return meta


def check_gates(cfg, meta):
    gate = cfg["quality_gates"]
    fails = []
    if meta["companies_ok"] < gate["min_companies_ok"]:
        fails.append(f"可用公司 {meta['companies_ok']} < {gate['min_companies_ok']}")
    if meta["jobs_total"] < gate["min_total_jobs"]:
        fails.append(f"岗位总数 {meta['jobs_total']} < {gate['min_total_jobs']}")
    for c in meta["companies"]:
        if c.get("status") == 200 and c.get("jobs", 0) < gate["per_company_min_jobs"]:
            fails.append(f"{c['name']} 岗位数 {c.get('jobs')} < {gate['per_company_min_jobs']}")
    return fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    cfg = load_config()
    today = dt.date.today().isoformat()
    raw_dir = os.path.join(ROOT, cfg["outputs"]["raw_dir"], today)
    latest = os.path.join(ROOT, cfg["outputs"]["latest_dir"])

    meta_path = os.path.join(latest, "meta.json")
    if os.path.exists(meta_path) and not args.force:
        with open(meta_path, encoding="utf-8") as f:
            prev = json.load(f)
        if prev.get("fetched_at", "")[:10] == today:
            print(f"[skip] 今日已抓取 {prev['fetched_at']}："
                  f"{prev['companies_ok']}/{prev['companies_total']} 家，{prev['jobs_total']} 岗位，{prev['hits_total']} 命中")
            return 0

    meta = collect(cfg, raw_dir)
    print(f"\n汇总：{meta['companies_ok']}/{meta['companies_total']} 家可用，"
          f"{meta['jobs_total']} 岗位，{meta['hits_total']} 命中，耗时 {meta['seconds']}s")

    fails = check_gates(cfg, meta)
    if fails:
        print("[fail] 闸门未通过，未刷新 latest：", file=sys.stderr)
        for f in fails:
            print("  - " + f, file=sys.stderr)
        return 1

    if os.path.isdir(latest):
        for name in os.listdir(latest):
            os.remove(os.path.join(latest, name))
    else:
        os.makedirs(latest)
    for name in ("jobs_index.json", "hits_detail.json", "meta.json"):
        with open(os.path.join(raw_dir, name), encoding="utf-8") as src:
            data = json.load(src)
        with open(os.path.join(latest, name), "w", encoding="utf-8") as dst:
            json.dump(data, dst, ensure_ascii=False, indent=2 if name != "jobs_index.json" else 1)
    print(f"[done] 刷新 {os.path.relpath(latest, ROOT)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
