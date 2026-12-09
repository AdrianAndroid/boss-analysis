#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发布分析报告到 GitHub Pages（规则见 docs/SOURCES.md 第六节）。

流程：Markdown -> 自包含 HTML -> 检查 index.html 入口 -> git 提交 -> 推送 -> 校验线上状态码。

用法：
    python3 scripts/publish_reports.py                    # 最新一期
    python3 scripts/publish_reports.py --date 2026-12-07  # 指定期次
    python3 scripts/publish_reports.py --no-push          # 只转换与提交
    python3 scripts/publish_reports.py --skip-verify      # 不校验线上状态码
"""
import argparse
import glob
import os
import subprocess
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://adrianandroid.github.io/boss-analysis"
SKIP_MD = {"README.md"}


def run(cmd, cwd=ROOT, check=True):
    proc = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str),
                          capture_output=True, text=True)
    if check and proc.returncode != 0:
        print(proc.stdout + proc.stderr, file=sys.stderr)
        raise SystemExit(f"命令失败: {cmd}")
    return proc


def pick_date(arg):
    if arg:
        return arg
    dates = sorted(os.path.basename(os.path.dirname(p))
                   for p in glob.glob(os.path.join(ROOT, "reports", "*", "analysis.json")))
    if not dates:
        raise SystemExit("reports/ 下没有 analysis.json，无法定位期次")
    return dates[-1]


def collect_md(report_dir):
    out = []
    for path in sorted(glob.glob(os.path.join(report_dir, "*.md"))):
        name = os.path.basename(path)
        if name in SKIP_MD:
            continue
        out.append(path)
    return out


def needs_build(md_path):
    html = md_path[:-3] + ".html"
    if not os.path.exists(html):
        return True, "html 缺失"
    return os.path.getmtime(md_path) > os.path.getmtime(html), "md 更新"


def verify(paths):
    results = []
    for rel in paths:
        url = f"{SITE}/" + urllib.parse.quote(rel)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "publish-check"})
            with urllib.request.urlopen(req, timeout=25) as resp:
                results.append((rel, resp.status))
        except Exception as e:
            results.append((rel, f"ERR {type(e).__name__}"))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--message", default=None)
    ap.add_argument("--no-push", action="store_true")
    ap.add_argument("--skip-verify", action="store_true")
    args = ap.parse_args()

    date = pick_date(args.date)
    report_dir = os.path.join(ROOT, "reports", date)
    mds = collect_md(report_dir)
    if not mds:
        raise SystemExit(f"{report_dir} 下没有可发布的 md")

    built = []
    for md in mds:
        need, why = needs_build(md)
        if need:
            run([sys.executable, "scripts/build_md_html.py", os.path.relpath(md, ROOT)])
            built.append(os.path.relpath(md, ROOT))
            print(f"[build] {os.path.basename(md)}（{why}）")
    if not built:
        print("[build] 全部 html 均为最新，跳过渲染")

    index_path = os.path.join(ROOT, "index.html")
    with open(index_path, encoding="utf-8") as f:
        index_html = f.read()
    missing = [os.path.basename(p)[:-3] for p in mds
               if f"{date}/{os.path.basename(p)[:-3]}.html" not in index_html]
    if missing:
        print("[warn] index.html 缺少入口链接：" + "、".join(missing), file=sys.stderr)

    status = run("git status --porcelain").stdout.strip()
    if not status:
        print("[git] 无变更，跳过提交")
        committed = False
    else:
        msg = args.message or f"feat(report): 发布 {date} 分析报告到 Pages"
        run(["git", "add", "-A"])
        run(["git", "commit", "-q", "-m", msg])
        print(f"[git] 已提交：{msg}")
        committed = True

    if committed and not args.no_push:
        run("git push origin main")
        print("[git] 已推送到 origin/main，Pages 约 60s 完成构建")
    elif args.no_push and committed:
        print("[git] 已跳过推送（--no-push）")

    print(f"\n站点：{SITE}/")
    for md in mds:
        rel = f"reports/{date}/{os.path.basename(md)[:-3]}.html"
        print("报告：" + f"{SITE}/{rel}")

    if not args.skip_verify and (not args.no_push or not committed):
        print("\n线上校验：")
        for rel, code in verify([f"reports/{date}/{os.path.basename(md)[:-3]}.html" for md in mds]):
            print(f"  {code}  {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
