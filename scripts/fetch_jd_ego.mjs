// 京东招聘断点采集器（ego-browser 内置 Node 运行时）。
//
// 运行（由驱动注入平台前缀，ego node 不透传环境变量）：
//   globalThis.ATS_PLATFORM="jd"; < scripts/fetch_jd_ego.mjs | ego-browser nodejs
// 或直接：ego-browser nodejs < scripts/fetch_jd_ego.mjs（默认 jd）
//
// 可选控制文件 data/jd-collect-config.json：
//   { "boards": ["jd-social"], "maxPagesPerRun": 4, "maxRunMs": 520000 }
//
// 两个不同源接口（详见 config/jd_boards.json）：
//   社招  POST https://zhaopin.jd.com/web/job/job_list   form-urlencoded，pageSize≤100，响应纯数组
//   校招  POST https://campus.jd.com/api/wx/position/page?type=<present|talent|internship>
//         JSON body 必须含 parameter 包裹层，pageSize≤40，响应 {success, body:{totalNumber, items[]}}
//
// 2026-12-26 实测：社招约 1079 条（11 页）；校招 present 91 / talent 117 / internship 102。
// 越界页社招返回末页而非空（按返回条数 < pageSize 判断结束）；campus 越界返回 items 空数组。

(async () => {
  const fs = await import("node:fs/promises");
  const path = await import("node:path");

  const ROOT = process.env.BOSS_ROOT || "/Users/zhaojian/code/boss-analysis";
  const DELAY_MIN_MS = 3000;
  const DELAY_MAX_MS = 6000;
  const DEFAULT_RUN_BUDGET_MS = 520_000;
  const WAIT_CAP_SECONDS = 25;

  const RISK_RE = /验证码|滑块|人机|captcha|forbidden|访问受限|access denied|请求过于频繁|NotLogin|no-auth|illegal|安全验证|请先登录|登录已过期/i;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const j = (v) => JSON.stringify(v);

  async function readJson(file, fallback) {
    try { return JSON.parse(await fs.readFile(file, "utf8")); } catch { return fallback; }
  }

  const config = await readJson(path.join(ROOT, "config", "jd_boards.json"), null);
  if (!config || !Array.isArray(config.boards)) {
    console.error("缺少 config/jd_boards.json 或 boards 配置");
    process.exit(4);
  }
  const control = await readJson(path.join(ROOT, "data", "jd-collect-config.json"), {});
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
      type: "jd-jd-checkpoint",
      platform: "jd",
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

  function fmtDate(ms) {
    if (!ms) return "";
    const d = new Date(Number(ms) + 8 * 3600 * 1000);
    return d.toISOString().slice(0, 10);
  }

  function normalizeSocial(board, item, pageNum, row) {
    return {
      platform: "jd",
      board: board.key,
      scope: board.label,
      page: pageNum,
      row,
      id: String(item.positionId || item.id || ""),
      postId: String(item.positionId || item.id || ""),
      code: item.reqNumber || item.positionCode || "",
      title: item.positionName || item.positionNameOpen || "",
      url: (board.detail_url_template || "").replace("{positionId}", item.positionId || item.id) || "",
      cities: item.workCity ? [item.workCity] : [],
      department: item.positionDeptName || "",
      category: item.jobType || "",
      commitment: "社招",
      priority: !!item.isHot,
      tags: item.isHot ? ["热门"] : [],
      description: item.workContent || "",
      requirements: item.qualification || "",
      publishTime: item.formatPublishTime || fmtDate(item.publishTime),
      fields: {
        positionNameOpen: item.positionNameOpen || "",
        positionCode: item.positionCode || "",
        jobTypeCode: item.jobTypeCode || "",
        lvlName: item.lvlName || "",
        isHot: !!item.isHot,
        publishTime: item.publishTime || null,
      },
      fetchedAt: new Date().toISOString(),
    };
  }

  function normalizeCampus(board, item, pageNum, row) {
    const typeLabel = board.key.includes("talent") ? "TGT专项"
      : board.key.includes("internship") ? "实习" : "应届生";
    return {
      platform: "jd",
      board: board.key,
      scope: board.label,
      page: pageNum,
      row,
      id: String(item.publishId || item.reqId || ""),
      postId: String(item.publishId || item.reqId || ""),
      code: item.reqId ? String(item.reqId) : "",
      title: item.positionName || item.positionNameOpen || "",
      url: (board.detail_url_template || "").replace("{publishId}", item.publishId || item.reqId) || "",
      cities: item.workCity ? [item.workCity] : [],
      department: item.positionDept || "",
      category: item.jobDirection || item.positionTypeName || "",
      commitment: typeLabel,
      priority: !!item.isHot,
      tags: item.isHot ? ["热门"] : [],
      description: item.workContent || "",
      requirements: item.qualification || "",
      publishTime: fmtDate(item.publishTime),
      fields: {
        education: item.education || "",
        workYears: item.workYears || "",
        planName: item.planName || "",
        positionTypeName: item.positionTypeName || "",
        jobDirection: item.jobDirection || "",
        isHot: !!item.isHot,
        publishTime: item.publishTime || null,
        firstChoiceTags: item.firstChoiceTagList || [],
        reqTags: item.reqTagList || [],
      },
      fetchedAt: new Date().toISOString(),
    };
  }

  function extractPayload(board, raw) {
    if (board.response_shape === "array") {
      if (!Array.isArray(raw)) return null;
      return { list: raw, total: null }; // 社招无 total，按页数判断
    }
    if (raw && raw.success && raw.body && Array.isArray(raw.body.items)) {
      return { list: raw.body.items, total: Number(raw.body.totalNumber) || 0 };
    }
    return null;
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

    const spaceName = `jd-${board.key}-collect`;
    const existing = spaces.find((s) => s.name === spaceName);
    let task;
    if (!existing) task = await createTaskSpace(spaceName);
    else if (existing.ownership === "user") task = await claimTaskSpace(spaceName);
    else task = await useTaskSpace(spaceName);
    const page = task.page("p1");

    // 导航到正确的源（社招/校招不同域）
    let current = "";
    try { current = await page.url(); } catch { current = ""; }
    if (!current.startsWith(board.origin)) {
      try {
        await page.goto(board.entry_url, { timeout: 45_000 });
        await sleep(Number(config.timing?.page_load_wait_seconds || 8) * 1000);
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

      const body = board.body_template.replace("{page}", String(pageNum));

      let raw = null;
      let lastErr = null;
      for (let attempt = 1; attempt <= 3; attempt++) {
        try {
          const r = await page.evaluate(async ({ url, method, contentType, body }) => {
            const resp = await fetch(url, {
              method,
              headers: { "content-type": contentType },
              body,
            });
            const txt = await resp.text();
            return { status: resp.status, txt };
          }, { url: board.api_path, method: board.method, contentType: board.content_type, body });

          if (r.status >= 400) {
            const err = new Error(`HTTP ${r.status}：${r.txt.slice(0, 200)}`);
            if ([401, 403, 412, 429].includes(r.status) || RISK_RE.test(r.txt)) {
              err.risk = true; err.fatal = true;
            }
            throw err;
          }
          if (r.txt.startsWith("<")) {
            const err = new Error(`返回 HTML 而非 JSON：${r.txt.slice(0, 150)}`);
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
          ? `RISK_STOP ${board.key} page=${pageNum} ${cp.failure.error} —— 已停止，不自动重试`
          : `BOARD_FAILED ${board.key} page=${pageNum} ${cp.failure.error}`);
        summary[board.key] = { status: cp.coverage.status, page: pageNum, unique: cp.records.length, error: cp.failure.error };
        stopReason = risk ? "risk" : "failed";
        break;
      }

      const payload = extractPayload(board, raw);
      if (!payload) {
        cp.failure = { at: new Date().toISOString(), page: pageNum, risk: false, error: `响应格式异常：${JSON.stringify(raw).slice(0, 200)}` };
        cp.coverage.status = "failed";
        await saveCheckpoint(cp, board);
        console.log(`BOARD_FAILED ${board.key} page=${pageNum} 响应格式异常`);
        stopReason = "failed";
        break;
      }

      const { list, total } = payload;
      const pageSize = board.page_size;
      if (total) {
        cp.coverage.total_declared = total;
        cp.coverage.page_total = Math.max(1, Math.ceil(total / pageSize));
      }
      cp.failure = null;

      let pageNew = 0;
      list.forEach((item) => {
        const id = String(
          board.response_shape === "array"
            ? (item.positionId || item.id || "")
            : (item.publishId || item.reqId || "")
        );
        if (!id || seen.has(id)) {
          cp.coverage.duplicate_rows = (cp.coverage.duplicate_rows || 0) + 1;
          return;
        }
        seen.add(id);
        cp.records.push(board.response_shape === "array"
          ? normalizeSocial(board, item, pageNum, cp.records.length + 1)
          : normalizeCampus(board, item, pageNum, cp.records.length + 1));
        pageNew += 1;
      });

      cp.coverage.pages_processed = pageNum;
      cp.coverage.rows_visited = (cp.coverage.rows_visited || 0) + list.length;
      cp.coverage.unique_jds = cp.records.length;
      cp.coverage.last_page_rows = list.length;

      // 结束判断：空页 或 返回条数 < pageSize（社招越界返回末页）或已达到 total
      const reachedEnd = list.length === 0
        || list.length < pageSize
        || (total > 0 && cp.records.length >= total);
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
      console.log(`PAGE_OK ${board.key} page=${pageNum} got=${list.length} new=${pageNew} unique=${cp.records.length}${total ? "/" + total : ""}`);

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
