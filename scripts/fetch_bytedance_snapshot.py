#!/usr/bin/env python3
"""Save complete public ByteDance JD payloads, one checked page at a time."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import time
from urllib.error import HTTPError, URLError

from fetch_cn_boards import load_config, request

ROOT = Path(__file__).resolve().parent.parent
BATCHES = ROOT / "tmp/bytedance-social/api"
PAGE_SIZE = 100


def save_json(path, data):
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
    pending.replace(path)



def reconcile_categories(source, delay):
    """Use the public category filters to find IDs missing from the broad response."""
    root = BATCHES.parent
    web = sorted((root / "web-wide").glob("[0-9][0-9][0-9][0-9].json"))
    expected = {job_id for f in web for job_id in json.loads(f.read_text())["ids"]}
    if not web or len(expected) != json.loads(web[0].read_text())["total"]:
        raise ValueError("官网范围清单尚未核对完整")
    seen = set()
    categories = {}
    for path in sorted(BATCHES.glob("[0-9][0-9][0-9].json")):
        for job in json.loads(path.read_text())["jobs"]:
            if job.get("description") and job.get("requirement"):
                seen.add(job["id"])
            cat = job.get("job_category") or {}
            while cat.get("parent"):
                cat = cat["parent"]
            if cat.get("id"):
                categories[cat["id"]] = cat["name"]
    batch_dir = root / "category"
    batch_dir.mkdir(exist_ok=True)
    for path in batch_dir.glob("*.json"):
        for job in json.loads(path.read_text()).get("jobs", []):
            seen.add(job["id"])
    details_dir = root / "detail-pages"
    seen.update(path.stem for path in details_dir.glob("*.json"))
    untouched = expected - seen
    for code, name in categories.items():
        if not untouched:
            break
        spec = deepcopy(source)
        spec["body"]["job_category_id_list"] = [code]
        page_size = 500
        page = 1
        count = None
        while untouched and (count is None or (page - 1) * page_size < count):
            path = batch_dir / f"{code}-{page:03d}.json"
            if path.exists():
                count = json.loads(path.read_text())["count"]
                page += 1
                continue
            try:
                status, blob = request(spec, "", page, page_size)
                result = json.loads(blob)
                data = result["data"]
                reported, rows = data["count"], data["job_post_list"]
                if status != 200 or result["code"] != 0 or not isinstance(reported, int):
                    raise ValueError("公开分类查询未返回正常结果")
                if count is not None and count != reported:
                    raise ValueError("类别职位数在采集中变化")
                count = reported
                n = min(page_size, count - (page - 1) * page_size)
                if n < 0 or len(rows) != n:
                    raise ValueError(f"类别页长不符：{len(rows)} vs {n}")
                matched = [job for job in rows if job["id"] in untouched
                           and job.get("description") and job.get("requirement")]
                save_json(path, {"category": name, "page": page, "count": count, "jobs": matched})
                untouched.difference_update(job["id"] for job in matched)
                print(f"分类补齐 {name} 第 {page} 页 · +{len(matched)} · 剩余 {len(untouched)}", flush=True)
            except (HTTPError, URLError, TimeoutError, ValueError, TypeError, KeyError) as error:
                save_json(batch_dir / "paused.json", {"category": name, "page": page, "reason": str(error)})
                raise SystemExit(f"已保留分类补采断点：{error}") from error
            page += 1
            if untouched:
                time.sleep(delay)
    save_json(root / "missing.json", sorted(untouched))
    print(f"分类查询已完成，剩余 {len(untouched)} 个官网 ID", flush=True)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--max-pages", type=int, default=None)
    args.add_argument("--reconcile-categories", action="store_true")
    options = args.parse_args()
    config = load_config()
    source = next(spec for spec in config["sources"] if spec["key"] == "bytedance")
    delay = float(config.get("fetch", {}).get("interval_seconds", 5))
    if options.reconcile_categories:
        reconcile_categories(source, delay)
        return
    BATCHES.mkdir(parents=True, exist_ok=True)
    first = BATCHES / "001.json"
    total = json.loads(first.read_text())["count"] if first.exists() else None
    page = 1
    while (total is None or (page - 1) * PAGE_SIZE < total):
        if options.max_pages is not None and page > options.max_pages:
            break
        path = BATCHES / f"{page:03d}.json"
        if path.exists():
            page += 1
            continue
        try:
            status, raw = request(source, "", page, PAGE_SIZE)
            result = json.loads(raw)
            data = result["data"]
            rows, reported_total = data["job_post_list"], data["count"]
            if status != 200 or result["code"] != 0 or not isinstance(reported_total, int):
                raise ValueError("公开查询未返回正常职位数据")
            expected = min(PAGE_SIZE, reported_total - (page - 1) * PAGE_SIZE)
            if len(rows) != expected or expected <= 0:
                raise ValueError(f"响应行数 {len(rows)} 与本页预期 {expected} 不符")
            if len({str(item["id"]) for item in rows}) != expected:
                raise ValueError("单页出现缺失或重复职位 ID")
            if total is not None and reported_total != total:
                raise ValueError(f"源总量已变化：{total} → {reported_total}")
            total = reported_total
            save_json(path, {"page": page, "count": total, "jobs": rows})
            print(f"已保存公开查询第 {page} 页 · {(page-1)*PAGE_SIZE+len(rows)}/{total}", flush=True)
        except (HTTPError, URLError, TimeoutError, ValueError, TypeError, KeyError) as error:
            save_json(BATCHES / "paused.json", {"next_page": page, "reason": str(error)})
            raise SystemExit(f"已保留断点，第 {page} 页停止：{error}") from error
        page += 1
        if (page - 1) * PAGE_SIZE < total:
            time.sleep(delay)
    save_json(BATCHES / "progress.json", {"next_page": page, "reported_total": total,
                                         "complete": total is not None and (page - 1) * PAGE_SIZE >= total})


if __name__ == "__main__":
    main()
