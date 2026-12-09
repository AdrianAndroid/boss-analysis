#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取 Indeed Hiring Lab 岗位发布指数（外部增速锚点）。

- 数据源、板块映射、增速窗口、质量闸门全部来自 config/external_trends.json。
- 落盘：data/external/indeed/<抓取日期>/<原始 CSV> + meta.json；同时刷新 data/external/indeed/latest/。
- 闸门：HTTP 200、字节数下限、行数下限、指数列可解析、数据截止日不超期；任一不满足即失败退出，不写入 latest。

用法：
    python3 scripts/fetch_indeed_trends.py [--force]
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config", "external_trends.json")
UA = "boss-analysis/0.1 (+local research; contact: repo owner)"


def load_config():
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.status, resp.read()


def inspect_csv(blob, level, index_columns):
    text = blob.decode("utf-8", errors="replace")
    rows = list(csv.DictReader(text.splitlines()))
    info = {"rows": len(rows)}
    if not rows:
        return info
    if level in ("sector", "country"):
        dates = [r.get("date") for r in rows if r.get("date")]
        bad = 0
        for r in rows:
            for col in index_columns:
                try:
                    float(r.get(col))
                except (TypeError, ValueError):
                    bad += 1
                    break
        info["data_until"] = max(dates) if dates else None
        info["data_since"] = min(dates) if dates else None
        info["days"] = len(set(dates))
        info["non_numeric_index"] = bad
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="忽略当日已有数据，强制重抓")
    args = ap.parse_args()

    cfg = load_config()
    gate = cfg["quality_gates"]
    today = dt.date.today().isoformat()
    raw_root = os.path.join(ROOT, cfg["outputs"]["raw_dir"])
    latest = os.path.join(ROOT, cfg["outputs"]["latest_dir"])
    out_dir = os.path.join(raw_root, today)

    errors = []

    for key, src in cfg["sources"].items():
        meta_path = os.path.join(latest, "meta.json")
        if os.path.exists(meta_path) and not args.force:
            with open(meta_path, encoding="utf-8") as f:
                prev = json.load(f)
            if prev.get("fetched_at", "")[:10] == today and prev.get("source") == key:
                print(f"[skip] {key}: 今日已抓取 {prev['fetched_at']}")
                return 0

        os.makedirs(out_dir, exist_ok=True)
        meta = {
            "source": key,
            "label": src["label"],
            "repo": src["repo"],
            "branch": src["branch"],
            "country": src["country"],
            "fetched_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "refresh": src["refresh"],
            "baseline": src["baseline"],
            "metric": src["metric"],
            "files": [],
        }

        for spec in src["files"]:
            url = f"{src['raw_base']}/{spec['path']}"
            try:
                status, blob = fetch(url)
            except urllib.error.HTTPError as e:
                errors.append(f"{spec['name']}: HTTP {e.code} <- {url}")
                continue
            except Exception as e:  # 网络异常统一记录，不中断其余文件
                errors.append(f"{spec['name']}: {type(e).__name__} {e}")
                continue

            if status != 200:
                errors.append(f"{spec['name']}: HTTP {status}")
                continue
            if len(blob) < spec["min_bytes"]:
                errors.append(f"{spec['name']}: 体积 {len(blob)}B < 下限 {spec['min_bytes']}B（可能是 LFS 指针或错误页）")
                continue

            info = inspect_csv(blob, spec["level"], spec.get("index_columns", ["indeed_job_postings_index"]))
            if info["rows"] < spec["min_rows"]:
                errors.append(f"{spec['name']}: 行数 {info['rows']} < 下限 {spec['min_rows']}")
                continue
            if gate["reject_non_numeric_index"] and info.get("non_numeric_index", 0) > 0:
                errors.append(f"{spec['name']}: 指数列存在 {info['non_numeric_index']} 行非数字")
                continue
            if spec["level"] in ("sector", "country"):
                until = info.get("data_until")
                if not until:
                    errors.append(f"{spec['name']}: 无有效 date 列")
                    continue
                lag = (dt.date.today() - dt.date.fromisoformat(until)).days
                if lag > gate["stale_days"]:
                    errors.append(f"{spec['name']}: 数据截止 {until}，滞后 {lag} 天 > {gate['stale_days']} 天")
                    continue
                if info.get("days", 0) < gate["min_history_days"]:
                    errors.append(f"{spec['name']}: 历史仅 {info.get('days')} 天 < {gate['min_history_days']}")
                    continue

            dst = os.path.join(out_dir, spec["name"])
            with open(dst, "wb") as f:
                f.write(blob)

            meta["files"].append({
                "name": spec["name"],
                "path": spec["path"],
                "level": spec["level"],
                "bytes": len(blob),
                "sha256": hashlib.sha256(blob).hexdigest(),
                "url": url,
                **info,
            })
            print(f"[ok] {spec['name']}: {len(blob)}B rows={info['rows']} until={info.get('data_until')}")

        if errors:
            print("[fail] 闸门未通过，未刷新 latest：", file=sys.stderr)
            for e in errors:
                print("  - " + e, file=sys.stderr)
            return 1

        with open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

        if os.path.isdir(latest):
            shutil.rmtree(latest)
        shutil.copytree(out_dir, latest)
        print(f"[done] 写入 {os.path.relpath(out_dir, ROOT)} 并刷新 latest/")

    return 0


if __name__ == "__main__":
    sys.exit(main())
