// 国内大厂公开 JSON API 通用断点采集器（腾讯/网易/美团），运行于 ego-browser 内置 Node。
//
// 运行：ego-browser nodejs < scripts/fetch_cn_public_ego.mjs
// 可选控制文件 data/cn-public-collect-config.json：
//   { "boards": ["tencent"], "maxPagesPerRun": 4, "maxRunMs": 520000 }
//
// 三家均为公开 JSON API（2026-12-26 实测），同源 fetch 匿名可用：
//   腾讯 GET  /tencentcareer/api/post/Query?...&pageIndex=N&pageSize=100  → Data.Posts[]
//   网易 POST /api/hr163/position/queryPage  body {pageNum,pageSize:200}   → data.list[]
//   美团 POST /api/official/job/getJobList   body {pageNo,pageSize:20}     → data.list[] + data.page
//
// 口径见 config/cn_public_boards.json、docs/SOURCES.md。

(async () => {
  const fs = await import("node:fs/promises");
  const path = await import("node:path");

  const ROOT = process.env.BOSS_ROOT || "/Users/zhaojian/code/boss-analysis";
  const DELAY_MIN_MS = 3000;
  const DELAY_MAX_MS = 6000;
  const DEFAULT_RUN_BUDGET_MS = 520_000;

  const RISK_RE = /验证码|滑块|人机|captcha|forbidden|访问受限|access denied|请求过于频繁|403|429|登录/i;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const j = (v) => JSON.stringify(v);

  async function readJson(file, fallback) {
    try { return JSON.parse(await fs.readFile(file, "utf8")); } catch { return fallback; }
  }

  const config = await readJson(path.join(ROOT, "config", "cn_public_boards.json"), null);
  if (!config || !Array.isArray(config.boards)) {
    console.error("缺少 config/cn_public_boards.json");
    process.exit(4);
  }
  const control = await readJson(path.join(ROOT, "data", "cn-public-collect-config.json"), {});
  const maxPagesPerRun = Number(control.maxPagesPerRun) || config.timing?.max_pages_per_run_default || 4;
  const runBudgetMs = Number(control.maxRunMs) || DEFAULT_RUN_BUDGET_MS;
  const wanted = Array.isArray(control.boards) && control.boards.length
    ? control.boards : config.boards.map((b) => b.key);
  const startedAt = Date.now();
  const summary = {};

  const checkpointPath = (board) => path.join(ROOT, "data", board.dir, "checkpoint.json");

  async function loadCheckpoint(board) {
    const cp = await readJson(checkpointPath(board), null);
    if (cp && Array.isArray(cp.records)) {
      if (!cp.coverage) cp.coverage = {};
      return cp;
    }
    return {
      type: "cn-public-jd-checkpoint",
      platform: "cn-public",
      board: board.key,
      scope: board.label,
      pageSize: board.page_size,
      records: [],
      next: { page: 1 },
      failure: null,
      coverage: {
        status: "in_progress", complete: false, pages_processed: 0, rows_visited: 0,
        unique_jds: 0, duplicate_rows: 0, total_declared: board.probe_total_2026_12_26 || null,
        page_total: null, last_page_rows: 0,
      },
    };
  }

  async function saveCheckpoint(cp, board) {
    const file = checkpointPath(board);
    await fs.mkdir(path.dirname(file), { recursive: true });
    const tmp = file + ".tmp";
    await fs.writeFile(tmp, JSON.stringify(cp, null, 2) + "\n", "utf8");
    await fs.rename(tmp, file);
  }

  function fmtDate(value) {
    if (!value) return "";
    if (typeof value === "number") {
      const d = new Date(value + 8 * 3600 * 1000);
      return d.toISOString().slice(0, 10);
    }
    // 腾讯 "2026年12月25日" 格式
    const m = String(value).match(/(\d{4})[年\-\/](\d{1,2})[月\-\/](\d{1,2})/);
    if (m) return `${m[1]}-${m[2].padStart(2,"0")}-${m[3].padStart(2,"0")}`;
    return String(value).slice(0, 10);
  }

  function extractList(board, raw) {
    if (board.response_shape === "data_posts") {
      if (!raw.Data || !Array.isArray(raw.Data.Posts)) return null;
      return { list: raw.Data.Posts, total: Number(raw.Data.Count) || 0, pageTotal: null };
    }
    if (board.response_shape === "data_list") {
      if (!raw.data || !Array.isArray(raw.data.list)) return null;
      return { list: raw.data.list, total: Number(raw.data.total) || 0, pageTotal: Number(raw.data.pages) || null };
    }
    if (board.response_shape === "data_list_page") {
      if (!raw.data || !Array.isArray(raw.data.list)) return null;
      const page = raw.data.page || {};
      return { list: raw.data.list, total: Number(page.totalCount) || 0, pageTotal: Number(page.totalPage) || null };
    }
    return null;
  }

  function normalize(board, item, pageNum, row) {
    const f = board.fields;
    const get = (key) => {
      if (!key) return "";
      const v = item[key];
      if (v === null || v === undefined) return "";
      if (Array.isArray(v)) return v.map(x => (typeof x === "string" ? x : (x.name || x.cityName || ""))).filter(Boolean);
      if (typeof v === "object") return v.name || "";
      return String(v);
    };
    const cities = get(f.city);
    const cityList = Array.isArray(cities) ? cities : (cities ? [cities] : []);
    const extra = {};
    for (const key of (f.extra || [])) {
      const v = item[key];
      if (v !== null && v !== undefined && v !== "") extra[key] = v;
    }
    return {
      platform: "cn-public",
      board: board.key,
      scope: board.label,
      page: pageNum,
      row,
      id: String(get(f.id) || item.id || ""),
      postId: String(get(f.id) || item.id || ""),
      code: get(f.code),
      title: get(f.title),
      url: get(f.url),
      cities: cityList,
      department: get(f.department),
      category: get(f.category),
      commitment: board.label,
      priority: false,
      tags: [],
      description: get(f.description),
      requirements: get(f.requirements),
      publishTime: fmtDate(item[f.publish_date] || item.updateTime || item.firstPostTime || item.LastUpdateTime),
      fields: extra,
      fetchedAt: new Date().toISOString(),
    };
  }

  const spaces = await listTaskSpaces();

  for (const board of config.boards) {
    if (!wanted.includes(board.key)) continue;
    const cp = await loadCheckpoint(board);
    if (cp.coverage.status === "complete" && cp.coverage.complete) {
      console.log(`SKIP_COMPLETE ${board.key} unique=${cp.records.length}`);
      summary[board.key] = { status: "complete", unique: cp.records.length };
      continue;
    }

    const spaceName = `cn-public-${board.key}-collect`;
    const existing = spaces.find((s) => s.name === spaceName);
    let task;
    if (!existing) task = await createTaskSpace(spaceName);
    else if (existing.ownership === "user") task = await claimTaskSpace(spaceName);
    else task = await useTaskSpace(spaceName);
    const page = task.page("p1");

    // 导航到正确的源
    let current = "";
    try { current = await page.url(); } catch { current = ""; }
    if (!current.startsWith(board.origin)) {
      try {
        await page.goto(board.entry_url, { timeout: 45_000 });
        await sleep(Number(config.timing?.page_load_wait_seconds || 5) * 1000);
      } catch (e) {
        cp.failure = { at: new Date().toISOString(), page: 1, risk: false, error: `导航失败：${String(e && e.message || e).slice(0, 300)}` };
        cp.coverage.status = "failed";
        await saveCheckpoint(cp, board);
        console.log(`BOARD_FAILED ${board.key} 导航失败 ${cp.failure.error}`);
        summary[board.key] = { status: "failed", error: cp.failure.error };
        break;
      }
    }

    const seen = new Set(cp.records.map((r) => r.id).filter(Boolean));
    let pageNum = cp.next?.page || (cp.coverage.pages_processed || 0) + 1;
    const startPage = pageNum;
    let pagesThisRun = 0;
    let stopReason = "complete";

    while (true) {
      if (pagesThisRun >= maxPagesPerRun) { stopReason = "round_page_limit"; break; }
      if (Date.now() - startedAt > runBudgetMs) { stopReason = "run_budget"; break; }

      const url = board.path_template.replace("{page}", String(pageNum));
      const opts = { method: board.method, headers: {} };
      if (board.method === "POST") {
        opts.headers["content-type"] = board.content_type || "application/json";
        opts.body = board.body_template.replace("{page}", String(pageNum));
      }

      let raw = null;
      let lastErr = null;
      for (let attempt = 1; attempt <= 3; attempt++) {
        try {
          const r = await page.evaluate(async ({ url, opts }) => {
            const resp = await fetch(url, opts);
            const txt = await resp.text();
            return { status: resp.status, txt };
          }, { url, opts });

          if (r.status >= 400) {
            const err = new Error(`HTTP ${r.status}：${r.txt.slice(0, 200)}`);
            if ([401, 403, 412, 429].includes(r.status) || RISK_RE.test(r.txt)) {
              err.risk = true; err.fatal = true;
            }
            throw err;
          }
          if (r.txt.startsWith("<")) {
            const err = new Error(`返回 HTML：${r.txt.slice(0, 150)}`);
            if (RISK_RE.test(r.txt)) { err.risk = true; err.fatal = true; }
            throw err;
          }
          raw = JSON.parse(r.txt);
          break;
        } catch (e) {
          lastErr = e;
          if (e && (e.fatal || e.risk)) break;
        }
        console.log(`RETRY ${board.key} page=${pageNum} attempt=${attempt} err=${String(lastErr).slice(0, 160)}`);
        await sleep(8000 * attempt);
      }

      if (!raw) {
        const risk = !!(lastErr && lastErr.risk);
        cp.failure = { at: new Date().toISOString(), page: pageNum, risk, error: String(lastErr && lastErr.message || lastErr).slice(0, 500) };
        cp.coverage.status = risk ? "risk_stopped" : "failed";
        await saveCheckpoint(cp, board);
        console.log(risk
          ? `RISK_STOP ${board.key} page=${pageNum} ${cp.failure.error}`
          : `BOARD_FAILED ${board.key} page=${pageNum} ${cp.failure.error}`);
        summary[board.key] = { status: cp.coverage.status, page: pageNum, unique: cp.records.length, error: cp.failure.error };
        stopReason = risk ? "risk" : "failed";
        break;
      }

      const payload = extractList(board, raw);
      if (!payload) {
        cp.failure = { at: new Date().toISOString(), page: pageNum, risk: false, error: `响应格式异常：${JSON.stringify(raw).slice(0, 200)}` };
        cp.coverage.status = "failed";
        await saveCheckpoint(cp, board);
        console.log(`BOARD_FAILED ${board.key} page=${pageNum} 响应格式异常`);
        stopReason = "failed";
        break;
      }

      const { list, total, pageTotal } = payload;
      const pageSize = board.page_size;
      if (total) cp.coverage.total_declared = total;
      if (pageTotal) cp.coverage.page_total = pageTotal;
      cp.failure = null;

      let pageNew = 0;
      list.forEach((item) => {
        const id = String(
          board.fields.id ? (item[board.fields.id] || "") : (item.id || "")
        );
        if (!id || seen.has(id)) {
          cp.coverage.duplicate_rows = (cp.coverage.duplicate_rows || 0) + 1;
          return;
        }
        seen.add(id);
        cp.records.push(normalize(board, item, pageNum, cp.records.length + 1));
        pageNew += 1;
      });

      cp.coverage.pages_processed = pageNum;
      cp.coverage.rows_visited = (cp.coverage.rows_visited || 0) + list.length;
      cp.coverage.unique_jds = cp.records.length;
      cp.coverage.last_page_rows = list.length;

      const reachedEnd = list.length === 0
        || list.length < pageSize
        || (total > 0 && cp.records.length >= total)
        || (pageTotal && pageNum >= pageTotal);
      if (reachedEnd) {
        cp.coverage.status = "complete";
        cp.coverage.complete = true;
        cp.next = null;
      } else {
        cp.coverage.status = "in_progress";
        cp.coverage.complete = false;
        cp.next = { page: pageNum + 1 };
      }
      await saveCheckpoint(cp, board);
      pagesThisRun += 1;
      console.log(`PAGE_OK ${board.key} page=${pageNum}${pageTotal ? "/" + pageTotal : ""} got=${list.length} new=${pageNew} unique=${cp.records.length}${total ? "/" + total : ""}`);

      if (reachedEnd) break;
      pageNum += 1;
      await sleep(DELAY_MIN_MS + Math.random() * (DELAY_MAX_MS - DELAY_MIN_MS));
    }

    if (stopReason !== "failed" && stopReason !== "risk") {
      const cp2 = await loadCheckpoint(board);
      summary[board.key] = {
        status: cp2.coverage.complete ? "complete" : "paused",
        reason: stopReason,
        nextPage: cp2.next && cp2.next.page,
        unique: cp2.records.length,
        total: cp2.coverage.total_declared,
      };
      console.log(`BOARD_ROUND_END ${board.key} ${j(summary[board.key])}`);
    }

    const cpNow = await loadCheckpoint(board);
    if (!cpNow.coverage.complete) {
      console.log(`STOP_ORDERLY ${board.key} 未完成，先续完该板再跑后续板`);
      break;
    }
  }

  console.log("ROUND_SUMMARY " + j(summary));
})();
