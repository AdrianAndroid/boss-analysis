// 拼多多校招断点采集器（ego-browser 内置 Node 运行时）。
//
// 运行：ego-browser nodejs < scripts/fetch_pdd_ego.mjs
// 可选控制文件 data/pdd-collect-config.json：{ "maxPagesPerRun": 4, "maxRunMs": 520000 }
//
// 两阶段采集（2026-12-26 实测）：
//   阶段 1 列表：POST /api/careers/api/recruit/position/list  body {page, size:10}
//     响应 {success, result:{list[], total:"35"}}；size 固定回 10；列表含 jobDuty 但 serveRequirement 为空。
//   阶段 2 详情：POST /api/careers/api/recruit/position/detail  body {id, t:null}
//     响应 {success, result:{serveRequirement, jobDuty, bonus, ...}}；逐条补全任职要求。
//   共约 4 页列表 + 35 次详情 = 39 次请求，全部同源匿名 fetch。
//
// 仅校招渠道，无社招（social 端点 error_code 40003 需签名，不接）。

(async () => {
  const fs = await import("node:fs/promises");
  const path = await import("node:path");

  const ROOT = process.env.BOSS_ROOT || "/Users/zhaojian/code/boss-analysis";
  const DELAY_MIN_MS = 3000;
  const DELAY_MAX_MS = 6000;
  const DEFAULT_RUN_BUDGET_MS = 520_000;
  const PAGE_SIZE = 10;

  const RISK_RE = /40003|验证码|滑块|人机|captcha|forbidden|访问受限|access denied|请求过于频繁|登录/i;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const j = (v) => JSON.stringify(v);

  async function readJson(file, fallback) {
    try { return JSON.parse(await fs.readFile(file, "utf8")); } catch { return fallback; }
  }

  const config = await readJson(path.join(ROOT, "config", "pdd_boards.json"), null);
  if (!config || !Array.isArray(config.boards)) {
    console.error("缺少 config/pdd_boards.json");
    process.exit(4);
  }
  const control = await readJson(path.join(ROOT, "data", "pdd-collect-config.json"), {});
  const maxPagesPerRun = Number(control.maxPagesPerRun) || config.timing?.max_pages_per_run_default || 4;
  const runBudgetMs = Number(control.maxRunMs) || DEFAULT_RUN_BUDGET_MS;
  const startedAt = Date.now();
  const summary = {};

  const board = config.boards[0];
  const checkpointPath = path.join(ROOT, "data", board.dir, "checkpoint.json");

  async function loadCheckpoint() {
    const cp = await readJson(checkpointPath, null);
    if (cp && Array.isArray(cp.records)) {
      if (!cp.coverage) cp.coverage = {};
      if (!cp.detailQueue) cp.detailQueue = [];
      return cp;
    }
    return {
      type: "pdd-jd-checkpoint",
      platform: "pdd",
      board: board.key,
      scope: board.label,
      pageSize: PAGE_SIZE,
      records: [],
      detailQueue: [],
      next: { page: 1 },
      failure: null,
      coverage: {
        status: "in_progress", complete: false, phase: "list",
        pages_processed: 0, rows_visited: 0,
        unique_jds: 0, duplicate_rows: 0,
        total_declared: board.probe_total_2026_12_26 || null,
        detail_done: 0, detail_total: 0,
        last_page_rows: 0,
      },
    };
  }

  async function saveCheckpoint(cp) {
    await fs.mkdir(path.dirname(checkpointPath), { recursive: true });
    const tmp = checkpointPath + ".tmp";
    await fs.writeFile(tmp, JSON.stringify(cp, null, 2) + "\n", "utf8");
    await fs.rename(tmp, checkpointPath);
  }

  function fmtDate(ms) {
    if (!ms) return "";
    const d = new Date(Number(ms) + 8 * 3600 * 1000);
    return d.toISOString().slice(0, 10);
  }

  function normalizeList(item, pageNum, row) {
    const tags = Array.isArray(item.labelList) ? item.labelList : [];
    return {
      platform: "pdd",
      board: board.key,
      scope: board.label,
      page: pageNum,
      row,
      id: String(item.id || ""),
      postId: String(item.id || ""),
      code: item.code || "",
      title: item.name || "",
      url: item.shareUrl || `https://careers.pddglobalhr.com/campus/grad/detail?positionId=${item.id}`,
      cities: item.workLocationName ? [item.workLocationName] : [],
      department: "",
      category: item.jobName || "",
      commitment: item.recruitTypeName || "",
      batch: item.graduationYear || "",
      priority: tags.includes("紧缺") || tags.includes("急招"),
      tags,
      description: item.jobDuty || "",
      requirements: "", // 列表不含 serveRequirement，待详情补全
      publishTime: fmtDate(item.releaseTime),
      fields: {
        job: item.job || "",
        recruitType: item.recruitType || "",
        recruitTypeName: item.recruitTypeName || "",
        graduationYear: item.graduationYear || "",
        releaseTime: item.releaseTime || null,
        workLocation: item.workLocation || "",
      },
      fetchedAt: new Date().toISOString(),
    };
  }

  function mergeDetail(record, detail) {
    record.requirements = detail.serveRequirement || "";
    if (!record.description && detail.jobDuty) record.description = detail.jobDuty;
    record.bonus = detail.bonus || "";
    record.fields.shareUrl = detail.shareUrl || "";
    record.fields.batchId = detail.batchId || "";
    record.detailFetchedAt = new Date().toISOString();
    return record;
  }

  async function apiPost(url, body) {
    const r = await page.evaluate(async ({ url, body }) => {
      const resp = await fetch(url, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body),
      });
      const txt = await resp.text();
      return { status: resp.status, txt };
    }, { url, body });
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
    const parsed = JSON.parse(r.txt);
    if (parsed.error_code === 40003 || (parsed.success === false && /40003|签名|auth/i.test(parsed.errorMsg || ""))) {
      const err = new Error(`风控/签名拦截：${r.txt.slice(0, 200)}`);
      err.risk = true; err.fatal = true;
      throw err;
    }
    return parsed;
  }

  const spaces = await listTaskSpaces();
  const spaceName = `pdd-${board.key}-collect`;
  const existing = spaces.find((s) => s.name === spaceName);
  let task;
  if (!existing) task = await createTaskSpace(spaceName);
  else if (existing.ownership === "user") task = await claimTaskSpace(spaceName);
  else task = await useTaskSpace(spaceName);
  const page = task.page("p1");

  // 导航到入口页
  let current = "";
  try { current = await page.url(); } catch { current = ""; }
  if (!current.startsWith(board.origin)) {
    try {
      await page.goto(board.entry_url, { timeout: 45_000 });
      await sleep(Number(config.timing?.page_load_wait_seconds || 8) * 1000);
    } catch (e) {
      console.log(`NAV_FAILED ${String(e && e.message || e).slice(0, 200)}`);
      process.exit(3);
    }
  }

  const cp = await loadCheckpoint();
  const seen = new Set(cp.records.map((r) => r.id).filter(Boolean));

  // ===== 阶段 1：列表采集 =====
  if (cp.coverage.phase === "list") {
    let pageNum = cp.next?.page || (cp.coverage.pages_processed || 0) + 1;
    const startPage = pageNum;
    let pagesThisRun = 0;
    let stopReason = "complete";

    while (true) {
      if (pagesThisRun >= maxPagesPerRun) { stopReason = "round_page_limit"; break; }
      if (Date.now() - startedAt > runBudgetMs) { stopReason = "run_budget"; break; }

      const body = JSON.parse(board.list_body_template.replace("{page}", String(pageNum)));
      let parsed = null;
      let lastErr = null;
      for (let attempt = 1; attempt <= 3; attempt++) {
        try {
          parsed = await apiPost(board.list_path, body);
          break;
        } catch (e) {
          lastErr = e;
          if (e && (e.fatal || e.risk)) break;
        }
        console.log(`RETRY list page=${pageNum} attempt=${attempt} err=${String(lastErr).slice(0, 160)}`);
        await sleep(8000 * attempt);
      }

      if (!parsed || !parsed.success || !parsed.result) {
        const risk = !!(lastErr && lastErr.risk);
        cp.failure = { at: new Date().toISOString(), page: pageNum, risk, error: String(lastErr && lastErr.message || (parsed && parsed.errorMsg) || "unknown").slice(0, 500) };
        cp.coverage.status = risk ? "risk_stopped" : "failed";
        await saveCheckpoint(cp);
        console.log(risk ? `RISK_STOP ${cp.failure.error}` : `LIST_FAILED page=${pageNum} ${cp.failure.error}`);
        summary[board.key] = { status: cp.coverage.status, phase: "list", page: pageNum };
        stopReason = risk ? "risk" : "failed";
        break;
      }

      const list = parsed.result.list || [];
      const total = Number(parsed.result.total) || cp.coverage.total_declared || 0;
      if (total) cp.coverage.total_declared = total;
      cp.failure = null;

      let pageNew = 0;
      list.forEach((item, i) => {
        const id = String(item.id || "");
        if (!id || seen.has(id)) {
          cp.coverage.duplicate_rows = (cp.coverage.duplicate_rows || 0) + 1;
          return;
        }
        seen.add(id);
        cp.records.push(normalizeList(item, pageNum, cp.records.length + 1));
        cp.detailQueue.push(id);
        pageNew += 1;
      });

      cp.coverage.pages_processed = pageNum;
      cp.coverage.rows_visited = (cp.coverage.rows_visited || 0) + list.length;
      cp.coverage.unique_jds = cp.records.length;
      cp.coverage.last_page_rows = list.length;
      cp.coverage.detail_total = cp.detailQueue.length;

      const reachedEnd = list.length === 0 || list.length < PAGE_SIZE;
      if (reachedEnd) {
        cp.coverage.phase = "detail";
        cp.next = null;
      } else {
        cp.next = { page: pageNum + 1 };
      }
      await saveCheckpoint(cp);
      pagesThisRun += 1;
      console.log(`PAGE_OK list page=${pageNum} got=${list.length} new=${pageNew} unique=${cp.records.length}/${total}`);

      if (reachedEnd) break;
      pageNum += 1;
      await sleep(DELAY_MIN_MS + Math.random() * (DELAY_MAX_MS - DELAY_MIN_MS));
    }

    if (stopReason !== "failed" && stopReason !== "risk") {
      summary[board.key] = { status: cp.coverage.phase === "detail" ? "list_done" : "paused", reason: stopReason, unique: cp.records.length };
      console.log(`LIST_ROUND_END ${j(summary[board.key])}`);
    }
  }

  // ===== 阶段 2：详情补全 =====
  if (cp.coverage.phase === "detail") {
    let detailThisRun = 0;
    const maxDetails = maxPagesPerRun * PAGE_SIZE; // 与列表同量级
    let stopReason = "complete";

    while (cp.detailQueue.length > 0) {
      if (detailThisRun >= maxDetails) { stopReason = "round_page_limit"; break; }
      if (Date.now() - startedAt > runBudgetMs) { stopReason = "run_budget"; break; }

      const id = cp.detailQueue[0];
      const body = JSON.parse(board.detail_body_template.replace("{id}", id));

      let parsed = null;
      let lastErr = null;
      for (let attempt = 1; attempt <= 3; attempt++) {
        try {
          parsed = await apiPost(board.detail_path, body);
          break;
        } catch (e) {
          lastErr = e;
          if (e && (e.fatal || e.risk)) break;
        }
        console.log(`RETRY detail ${id.slice(0,8)} attempt=${attempt} err=${String(lastErr).slice(0, 160)}`);
        await sleep(8000 * attempt);
      }

      if (!parsed || !parsed.success || !parsed.result) {
        const risk = !!(lastErr && lastErr.risk);
        cp.failure = { at: new Date().toISOString(), id, risk, error: String(lastErr && lastErr.message || (parsed && parsed.errorMsg) || "unknown").slice(0, 500) };
        cp.coverage.status = risk ? "risk_stopped" : "failed";
        await saveCheckpoint(cp);
        console.log(risk ? `RISK_STOP detail ${id.slice(0,8)} ${cp.failure.error}` : `DETAIL_FAILED ${id.slice(0,8)} ${cp.failure.error}`);
        summary[board.key] = { status: cp.coverage.status, phase: "detail", detailDone: cp.coverage.detail_done };
        stopReason = risk ? "risk" : "failed";
        break;
      }

      const record = cp.records.find(r => r.id === id);
      if (record) mergeDetail(record, parsed.result);
      cp.detailQueue.shift();
      cp.coverage.detail_done = (cp.coverage.detail_done || 0) + 1;
      cp.failure = null;
      await saveCheckpoint(cp);
      detailThisRun += 1;
      console.log(`DETAIL_OK ${id.slice(0,8)} done=${cp.coverage.detail_done}/${cp.coverage.detail_total} reqLen=${(record && record.requirements || "").length}`);

      if (cp.detailQueue.length > 0) {
        await sleep(DELAY_MIN_MS + Math.random() * (DELAY_MAX_MS - DELAY_MIN_MS));
      }
    }

    if (cp.detailQueue.length === 0 && stopReason !== "risk" && stopReason !== "failed") {
      cp.coverage.status = "complete";
      cp.coverage.complete = true;
      await saveCheckpoint(cp);
      summary[board.key] = { status: "complete", unique: cp.records.length, detailDone: cp.coverage.detail_done };
      console.log(`BOARD_COMPLETE ${board.key} unique=${cp.records.length} details=${cp.coverage.detail_done}`);
    } else if (stopReason !== "risk" && stopReason !== "failed") {
      summary[board.key] = { status: "paused", reason: stopReason, unique: cp.records.length, detailRemaining: cp.detailQueue.length };
      console.log(`DETAIL_ROUND_END ${j(summary[board.key])}`);
    }
  }

  console.log("ROUND_SUMMARY " + j(summary));
})();
