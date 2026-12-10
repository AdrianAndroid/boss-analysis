#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取国内大厂自有招聘官网的公开职位接口（腾讯 / 网易 / 美团 / 字节）。

只读公开接口，无需登录、无验证码、无签名；串行 + 间隔 12s，单次总量约 400 条。
公司池、关键词与字段映射全部来自 config/cn_company_boards.json。

用法：
    python3 scripts/fetch_cn_boards.py [--force] [--pages 2]
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config", "cn_company_boards.json")
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                     "(KHTML, like Gecko) Chrome/139.0 Safari/537.36",
      "Accept": "application/json, text/plain, */*"}
INTERVAL = 5.0


def load_config():
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def dig(obj, path, default=None):
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return default
        if cur is None:
            return default
    return cur


def request(spec, kw, page, size):
    ts = int(time.time() * 1000)
    if spec["method"] == "get":
        url = spec["url"].replace("{ts}", str(ts)).replace("{kw}", urllib.parse.quote(kw)) \
                         .replace("{page}", str(page)).replace("{size}", str(size))
        req = urllib.request.Request(url, headers=UA)
    else:
        url = spec["url"]

        def sub(node):
            if isinstance(node, dict):
                return {k: sub(v) for k, v in node.items()}
            if isinstance(node, list):
                return [sub(v) for v in node]
            if isinstance(node, str):
                if node in ("{page}", "{size}", "{offset}"):
                    return {"{page}": page, "{size}": size, "{offset}": (page - 1) * size}[node]
                return node.replace("{kw}", kw)
            return node

        payload = sub(spec["body"])
        headers = dict(UA)
        headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, resp.read()


def flatten(value):
    if value is None:
        return ""
    if isinstance(value, list):
        parts = []
        for v in value:
            if isinstance(v, dict):
                parts.append(str(v.get("name") or v.get("cityName") or "").strip())
            else:
                parts.append(str(v).strip())
        return "、".join(p for p in parts if p)
    if isinstance(value, dict):
        return str(value.get("name") or value.get("cityName") or "").strip()
    return str(value).strip()


def parse_item(spec, item):
    f = spec["fields"]
    rec = {
        "source": spec["key"],
        "company": spec["label"],
        "title": flatten(dig(item, f["title"])).strip(),
        "location": flatten(dig(item, f["location"])),
        "unit": flatten(dig(item, f["unit"])),
        "category": flatten(dig(item, f.get("category", ""))),
        "years": flatten(dig(item, f.get("years", ""))),
        "updated": flatten(dig(item, f.get("updated", ""))),
    }
    jd = flatten(dig(item, f.get("jd", "")))
    extra = flatten(dig(item, f.get("jd_extra", "")))
    rec["jd_len"] = len(jd) + len(extra)
    rec["jd"] = (jd + "\n" + extra).strip()[:6000]
    if f.get("url_template"):
        rec["url"] = f["url_template"].format(id=dig(item, f["id"], ""))
    else:
        rec["url"] = flatten(dig(item, f["url"]))
    return rec


def collect(cfg, size, pages, out_dir):
    interval = float(cfg.get("fetch", {}).get("interval_seconds", INTERVAL))
    records, meta_sources, errors = [], [], []
    for spec in cfg["sources"]:
        started = time.time()
        got, total = 0, None
        for kw in cfg["keywords"]:
            for page in range(1, pages + 1):
                try:
                    status, blob = request(spec, kw["kw"], page, size)
                except urllib.error.HTTPError as e:
                    errors.append(f"{spec['label']}/{kw['label']}#{page}: HTTP {e.code}")
                    continue
                except Exception as e:
                    errors.append(f"{spec['label']}/{kw['label']}#{page}: {type(e).__name__} {e}")
                    continue
                if status != 200:
                    errors.append(f"{spec['label']}/{kw['label']}#{page}: status {status}")
                    continue
                try:
                    payload = json.loads(blob)
                except json.JSONDecodeError:
                    errors.append(f"{spec['label']}/{kw['label']}#{page}: JSON 解析失败")
                    continue
                items = dig(payload, spec["list_path"], []) or []
                if total is None and spec.get("total_path"):
                    total = dig(payload, spec["total_path"])
                for item in items:
                    rec = parse_item(spec, item)
                    if not rec["title"]:
                        continue
                    rec["keyword"] = kw["key"]
                    rec["keyword_label"] = kw["label"]
                    records.append(rec)
                    got += 1
                time.sleep(interval)
        meta_sources.append({"key": spec["key"], "label": spec["label"], "jobs": got,
                              "declared_total": total, "seconds": round(time.time() - started, 1)})
        print(f"[ok] {spec['label']:6s} jobs={got:4d} declared_total={total}")

    dedup = {}
    for rec in records:
        dedup.setdefault((rec["company"], rec["title"], rec["location"]), rec)
    meta = {
        "source": "cn_company_boards",
        "fetched_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "keywords": [k["label"] for k in cfg["keywords"]],
        "records": len(records),
        "unique": len(dedup),
        "sources": meta_sources,
        "errors": errors,
    }
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "jobs.json"), "w", encoding="utf-8") as f:
        json.dump(list(dedup.values()), f, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--pages", type=int, default=1)
    ap.add_argument("--size", type=int, default=None)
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
            print(f"[skip] 今日已抓取：{prev['records']} 条（去重 {prev['unique']}）")
            return 0

    fetch_cfg = cfg.get("fetch", {})
    size = args.size or fetch_cfg.get("page_size", 20)
    pages = args.pages or fetch_cfg.get("pages", 1)
    meta = collect(cfg, size, pages, raw_dir)
    print(f"\n汇总：{meta['records']} 条，去重 {meta['unique']} 条，错误 {len(meta['errors'])}")

    gate = cfg["quality_gates"]
    ok_sources = sum(1 for s in meta["sources"] if s["jobs"] >= gate["per_source_min_jobs"])
    fails = []
    if ok_sources < gate["min_sources_ok"]:
        fails.append(f"可用来源 {ok_sources} < {gate['min_sources_ok']}")
    if meta["records"] < gate["min_jobs"]:
        fails.append(f"岗位 {meta['records']} < {gate['min_jobs']}")
    if fails:
        print("[fail] " + "; ".join(fails), file=sys.stderr)
        return 1

    if os.path.isdir(latest):
        for name in os.listdir(latest):
            os.remove(os.path.join(latest, name))
    else:
        os.makedirs(latest)
    for name in ("jobs.json", "meta.json"):
        with open(os.path.join(raw_dir, name), encoding="utf-8") as f:
            data = json.load(f)
        with open(os.path.join(latest, name), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1 if name == "jobs.json" else 2)
    print("[done] 刷新 " + os.path.relpath(latest, ROOT) + "/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
