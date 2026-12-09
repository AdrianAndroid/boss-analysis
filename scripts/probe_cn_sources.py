#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探测国内招聘来源可用性（只读、串行、每家一次）。

存在意义：国内招聘网站反爬形态差异极大（公开 JSON API / 需签名 / 需登录 / SPA 需渲染 / WAF），
接入前必须先确认形态。本脚本把候选清单与判定结果落盘，供 docs/SOURCES.md 引用。

用法：
    python3 scripts/probe_cn_sources.py            # 探测全部候选
    python3 scripts/probe_cn_sources.py --only 腾讯  # 只探某几家（按名称子串）

结果落盘：data/external/probe/latest/probe.json（原始响应片段截断，不含凭据）。
"""
import argparse
import datetime as dt
import json
import os
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "data", "external", "probe", "latest")
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/139.0 Safari/537.36")
INTERVAL = 1.2

CANDIDATES = [
    {"name": "腾讯", "kind": "company", "verdict": "api",
     "url": "https://careers.tencent.com/tencentcareer/api/post/Query?timestamp=1&countryId=&cityId=&bgIds="
            "&productId=&categoryId=&parentCategoryId=&attrId=&keyword=Java&pageIndex=1&pageSize=10"
            "&language=zh-cn&area=cn"},
    {"name": "网易", "kind": "company", "verdict": "api",
     "url": "https://hr.163.com/api/hr163/position/queryPage", "body": {"pageNum": 1, "pageSize": 10, "keyword": ""}},
    {"name": "美团", "kind": "company", "verdict": "api",
     "url": "https://zhaopin.meituan.com/api/official/job/getJobList",
     "body": {"keyword": "", "cityList": [], "pageNo": 1, "pageSize": 10}},
    {"name": "字节跳动", "kind": "company", "verdict": "api",
     "url": "https://jobs.bytedance.com/api/v1/search/job/posts",
     "body": {"keyword": "", "limit": 10, "offset": 0, "job_category_id_list": [], "tag_id_list": [],
              "location_code_list": [], "subject_id_list": [], "recruitment_id_list": [], "portal_type": 6,
              "job_function_id_list": [], "storefront_id_list": []}},
    {"name": "百度", "kind": "company", "verdict": "signature",
     "url": "https://talent.baidu.com/httservice/getPostListNew",
     "body": {"recruitType": "SOCIAL", "pageSize": 10, "keyWord": "", "curPage": 1, "projectType": ""}},
    {"name": "阿里巴巴", "kind": "company", "verdict": "signature",
     "url": "https://talent.alibaba.com/position/search",
     "body": {"channel": "group_official_site", "language": "zh", "batchId": "", "key": "", "pageIndex": 1, "pageSize": 10}},
    {"name": "拼多多", "kind": "company", "verdict": "signature",
     "url": "https://careers.pinduoduo.com/api/careers/api/position/list?page=1&pageSize=10"},
    {"name": "京东", "kind": "company", "verdict": "login",
     "url": "https://zhaopin.jd.com/api/job/list?pageNo=1&pageSize=10"},
    {"name": "快手", "kind": "company", "verdict": "unknown",
     "url": "https://zhaopin.kuaishou.cn/recruit/e/api/v1/job/list?pageNum=1&pageSize=10"},
    {"name": "小米", "kind": "company", "verdict": "spa", "url": "https://hr.xiaomi.com/api/careers/position/list?page=1&pageSize=10"},
    {"name": "月之暗面", "kind": "company", "verdict": "spa", "url": "https://www.moonshot.cn/api/job/list"},
    {"name": "MiniMax", "kind": "company", "verdict": "spa", "url": "https://www.minimaxi.com/api/careers/jobs?page=1"},
    {"name": "实习僧", "kind": "platform", "verdict": "ssr",
     "url": "https://www.shixiseng.com/interns?page=1&type=intern"},
    {"name": "V2EX", "kind": "community", "verdict": "api", "url": "https://www.v2ex.com/api/topics/latest.json"},
    {"name": "电鸭", "kind": "community", "verdict": "api", "url": "https://svc.eleduck.com/api/v1/posts?page=1"},
    {"name": "拉勾", "kind": "platform", "verdict": "waf",
     "url": "https://www.lagou.com/jobs/positionAjax.json?needAddtionalResult=false&city=%E5%8C%97%E4%BA%AC&pn=1&kd=RAG"},
    {"name": "猎聘", "kind": "platform", "verdict": "spa", "url": "https://www.liepin.com/zhaopin/?key=RAG&curPage=1"},
    {"name": "智联招聘", "kind": "platform", "verdict": "spa", "url": "https://sou.zhaopin.com/?kw=RAG&p=1"},
    {"name": "前程无忧", "kind": "platform", "verdict": "waf",
     "url": "https://search.51job.com/list/010000,000000,0000,00,9,99,RAG,2,1.html"},
    {"name": "牛客", "kind": "community", "verdict": "spa", "url": "https://www.nowcoder.com/api/job/search?query=RAG&page=1"},
    {"name": "脉脉", "kind": "platform", "verdict": "spa", "url": "https://maimai.cn/api/job/search?query=RAG&page=1"},
]


def probe(item):
    headers = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
    body = None
    if item.get("body") is not None:
        body = json.dumps(item["body"]).encode()
        headers["Content-Type"] = "application/json"
    started = time.time()
    try:
        resp = urllib.request.urlopen(urllib.request.Request(item["url"], data=body, headers=headers), timeout=20)
        raw = resp.read()
        text = raw[:400].decode("utf-8", "replace")
        sniff = text.lstrip()[:1]
        shape = "json" if sniff in "[{" else "html"
        rejected = [k for k in ("no-auth", "illegal-visit", "NotLogin", "Forbidden", "error_code")
                    if k.lower() in text.lower()]
        try:
            payload = json.loads(raw)
            jobs = size = None
            data = payload.get("data") or payload.get("Data") or payload
            for key in ("Posts", "list", "job_post_list", "posts", "items", "rows"):
                if isinstance(data, dict) and isinstance(data.get(key), list):
                    jobs = len(data[key])
                    break
            if isinstance(payload, list):
                jobs = len(payload)
            if isinstance(data, dict):
                size = data.get("total") or data.get("Count") or data.get("pages")
        except Exception:
            jobs = size = None
        if not raw:
            verdict = "empty"
        elif rejected:
            verdict = "api_rejected"
        elif shape == "json":
            verdict = "ok"
        else:
            verdict = "html"
        return {
            "name": item["name"], "kind": item["kind"], "expected": item["verdict"],
            "status": resp.status, "bytes": len(raw), "shape": shape,
            "jobs_in_page": jobs, "declared_total": size, "rejected_by": rejected,
            "snippet": text[:160].replace("\n", " "), "seconds": round(time.time() - started, 2),
            "verdict": verdict,
        }
    except urllib.error.HTTPError as e:
        detail = e.read()[:120].decode("utf-8", "replace").replace("\n", " ")
        return {"name": item["name"], "kind": item["kind"], "expected": item["verdict"],
                "status": e.code, "bytes": 0, "shape": None, "verdict": f"http_{e.code}", "snippet": detail}
    except Exception as e:
        return {"name": item["name"], "kind": item["kind"], "expected": item["verdict"],
                "status": None, "bytes": 0, "shape": None, "verdict": type(e).__name__, "snippet": str(e)[:120]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    args = ap.parse_args()

    items = [c for c in CANDIDATES if not args.only or args.only in c["name"]]
    results = []
    for item in items:
        r = probe(item)
        results.append(r)
        print(f"{r['name']:8s} {str(r['status']):>5s} {r['verdict']:>10s} "
              f"jobs={r.get('jobs_in_page')} total={r.get('declared_total')} 预期={r['expected']}")
        time.sleep(INTERVAL)

    os.makedirs(OUT_DIR, exist_ok=True)
    report = {
        "probed_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "note": "只读探测，每家一次，响应片段截断 160 字符；判定用于选择接入形态，不代表抓取许可。",
        "results": results,
    }
    path = os.path.join(OUT_DIR, "probe.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    ok = [r["name"] for r in results if r["verdict"] == "ok"]
    print(f"\n可直接取 JSON：{', '.join(ok) if ok else '无'}")
    print("落盘：" + os.path.relpath(path, ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
