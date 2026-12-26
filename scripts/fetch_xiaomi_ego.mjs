// 小米招聘全量断点采集（ego-browser 内置 Node 运行时，不是系统 Node）。
//
// 运行：
//   ego-browser nodejs < scripts/fetch_xiaomi_ego.mjs
// 可选控制文件 data/xiaomi-collect-config.json：
//   { "channels": ["social","campus","intern","top-talent"], "maxPagesPerChannel": 5, "maxRunMs": 520000 }
//
// 接口（2026-12-26 实测，详见 config/xiaomi_boards.json）：
//   GET https://hr.xiaomi.com/website/api/agent/searchJobPage
//       ?keyword=&cityZhNames=&pageSize=100&pageNum=1&type=<1社招|2校招|3实习|4顶尖人才>
//   pageSize 上限 100；返回 code===0 / data.{list,total,pageTotal,pageNum,pageSize}；
//   每条 list item 已含 description + requirement 全文与飞书详情 URL，无需再开详情页。
//   不带 type 的 total=3631 = type1 1995 + type2 1060 + type3 576；type4（177）是校招子集。
//   越界页返回 code=50000000 "Error occurred while calling elasticsearch"，严格按 pageTotal 翻页。
//
// 风控：MiWAF 对裸 curl 直接 403；必须在 ego-browser 真实页面上下文内同源 fetch。
// 命中 401/403/412/429、拦截 HTML 或风控文案立即 risk 停止，不重试、不绕过。

(async () => {
  const fs = await import("node:fs/promises");
  const path = await import("node:path");

  const ROOT = process.env.BOSS_ROOT || "/Users/zhaojian/code/boss-analysis";
  const SPACE = "xiaomi-collect";
  const ORIGIN = "https://hr.xiaomi.com";
  const LIST_URL = "https://hr.xiaomi.com/website/opportunities.html";
  const API_PATH = "/website/api/agent/searchJobPage";
  const PAGE_SIZE = 100;
  const DELAY_MIN_MS = 3000;
  const DELAY_MAX_MS = 6000;
  const DEFAULT_RUN_BUDGET_MS = 520_000;

  // 顺序即采集顺序：顶尖人才是校招子集，放最后；任一主渠道未完成则停下续完。
  const CHANNELS = [
    { key: "social", dir: "xiaomi-social", label: "社招", type: 1 },
    { key: "campus", dir: "xiaomi-campus", label: "校招", type: 2 },
    { key: "intern", dir: "xiaomi-intern", label: "实习", type: 3 },
    { key: "top-talent", dir: "xiaomi-top-talent", label: "顶尖人才", type: 4, subsetOf: "campus" },
  ];

  const RISK_RE = /miwaf|安全威胁|请求已被阻断|安全验证|验证码|滑块|人机|captcha|forbidden|访问受限|access denied|请求过于频繁|no-auth|not.?auth|illegal[- ]?visit|wappass|passRefreshTk|登录已过期|unauthorized/i;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const j = (v) => JSON.stringify(v);

  async function readConfig() {
    try {
      return JSON.parse(await fs.readFile(path.join(ROOT, "data/xiaomi-collect-config.json"), "utf8"));
    } catch {
      return {};
    }
  }

  const checkpointPath = (ch) => path.join(ROOT, "data", ch.dir, "checkpoint.json");

  async function loadCheckpoint(ch) {
    try {
      const cp = JSON.parse(await fs.readFile(checkpointPath(ch), "utf8"));
      if (!Array.isArray(cp.records)) cp.records = [];
      if (!cp.coverage) cp.coverage = {};
      return cp;
    } catch {
      return {
        type: "xiaomi-jd-checkpoint",
        scope: `小米${ch.label}`,
        channel: ch.key,
        projectType: ch.type,
        subsetOf: ch.subsetOf || null,
        host: ORIGIN,
        endpoint: API_PATH,
        keyword: "",
        city: "",
        pageSize: PAGE_SIZE,
        records: [],
        next: { pageNum: 1, pageSize: PAGE_SIZE },
        failure: null,
        coverage: {
          status: "in_progress", complete: false, pages_processed: 0, rows_visited: 0,
          unique_jds: 0, duplicate_rows: 0, total_declared: null, page_total: null,
          last_page_rows: 0,
        },
      };
    }
  }

  async function saveCheckpoint(cp, ch) {
    const file = checkpointPath(ch);
    await fs.mkdir(path.dirname(file), { recursive: true });
    const tmp = file + ".tmp";
    await fs.writeFile(tmp, JSON.stringify(cp, null, 2) + "\n", "utf8");
    await fs.rename(tmp, file);
  }

  function normalize(ch, item, pageNum, row) {
    const cities = Array.isArray(item.cityZhNames) ? item.cityZhNames.filter(Boolean) : [];
    const detailUrl = item.url
      || `https://xiaomi.jobs.f.mioffice.cn/index/position/${item.jobPostId || item.id}/detail`;
    return {
      channel: ch.key,
      scope: `小米${ch.label}`,
      projectTypeParam: ch.type,
      page: pageNum,
      row,
      id: String(item.id || ""),
      postId: String(item.jobPostId || item.id || ""),
      jobId: String(item.jobId || ""),
      code: item.larkJobCode || "",
      title: item.title || "",
      url: detailUrl,
      cities,
      department: item.levelOneDeptName || "",
      description: item.description || "",
      requirements: item.requirement || "",
      recordType: item.type ?? null,
      publishTime: item.publishTime || "",
      jobLevel: item.expectedJobLevel || item.jobLevelRange || "",
      fields: {
        levelOneDeptName: item.levelOneDeptName || "",
        cityZhNames: cities,
        larkJobCode: item.larkJobCode || "",
        type: item.type ?? null,
        jobLevelMin: item.jobLevelMin ?? null,
        jobLevelMax: item.jobLevelMax ?? null,
        expectedJobLevel: item.expectedJobLevel ?? null,
      },
      fetchedAt: new Date().toISOString(),
    };
  }

  async function ensureListPage(page) {
    let current = "";
    try { current = await page.url(); } catch { current = ""; }
    if (!current.startsWith(ORIGIN)) {
      await page.goto(LIST_URL, { timeout: 45_000 });
      // 等官网自身首屏请求发出并完成基础渲染；不依赖具体选择器。
      await sleep(4000);
    }
  }

  async function fetchPage(page, ch, pageNum) {
    const qs = new URLSearchParams({
      keyword: "",
      cityZhNames: "",
      pageSize: String(PAGE_SIZE),
      pageNum: String(pageNum),
      type: String(ch.type),
    });
    let lastErr = null;
    for (let attempt = 1; attempt <= 3; attempt++) {
      try {
        const r = await page.fetch(`${API_PATH}?${qs.toString()}`, {
          method: "GET",
          headers: { accept: "application/json" },
          timeout: 25_000,
        });
        const raw = String(r.body || "");
        const head = raw.slice(0, 300);
        let parsed = null;
        try { parsed = JSON.parse(raw); } catch { parsed = null; }

        if (parsed && parsed.code === 0 && parsed.data && Array.isArray(parsed.data.list)) {
          return parsed.data;
        }

        const msg = String((parsed && (parsed.message || parsed.code)) || head || `HTTP ${r.status}`);
        const err = new Error(`API 异常（HTTP ${r.status} code=${parsed && parsed.code}）：${msg.slice(0, 220)}`);
        const looksRisk = [401, 403, 412, 429].includes(r.status)
          || RISK_RE.test(msg) || RISK_RE.test(head)
          || /<html|<!doctype/i.test(head); // 被 MiWAF 拦截时返回 HTML
        if (looksRisk) { err.risk = true; err.fatal = true; }
        throw err;
      } catch (e) {
        lastErr = e;
        if (e && (e.fatal || e.risk)) break;
      }
      console.log(`RETRY ${ch.key} page=${pageNum} attempt=${attempt} err=${String(lastErr).slice(0, 160)}`);
      await sleep(8000 * attempt);
    }
    throw lastErr;
  }

  const cfg = await readConfig();
  const runBudgetMs = Number(cfg.maxRunMs) || DEFAULT_RUN_BUDGET_MS;
  const maxPagesPerChannel = Number(cfg.maxPagesPerChannel) || 5;
  const startedAt = Date.now();
  const summary = {};

  const spaces = await listTaskSpaces();
  const existing = spaces.find((s) => s.name === SPACE);
  let task;
  if (!existing) task = await createTaskSpace(SPACE);
  else if (existing.ownership === "user") task = await claimTaskSpace(SPACE);
  else task = await useTaskSpace(SPACE);
  const page = task.page("p1");

  const wanted = Array.isArray(cfg.channels) && cfg.channels.length ? cfg.channels : CHANNELS.map((c) => c.key);

  for (const ch of CHANNELS) {
    if (!wanted.includes(ch.key)) continue;
    const cp = await loadCheckpoint(ch);
    if (cp.coverage.status === "complete" && cp.coverage.complete) {
      console.log(`SKIP_COMPLETE ${ch.key} unique=${cp.records.length}`);
      summary[ch.key] = { status: "complete", unique: cp.records.length };
      continue;
    }

    await ensureListPage(page);

    const seen = new Set(cp.records.map((r) => r.id).filter(Boolean));
    let pageNum = cp.next && cp.next.pageNum ? cp.next.pageNum : (cp.coverage.pages_processed || 0) + 1;
    const startPage = pageNum;
    let stopReason = "complete";

    while (true) {
      if (pageNum - startPage >= maxPagesPerChannel) {
        stopReason = "round_page_limit";
        break;
      }
      if (Date.now() - startedAt > runBudgetMs) {
        stopReason = "run_budget";
        break;
      }

      let data;
      try {
        data = await fetchPage(page, ch, pageNum);
      } catch (e) {
        const risk = !!e.risk;
        cp.failure = { at: new Date().toISOString(), pageNum, risk, error: String(e && e.message || e).slice(0, 500) };
        cp.coverage.status = risk ? "risk_stopped" : "failed";
        await saveCheckpoint(cp, ch);
        console.log(risk
          ? `RISK_STOP ${ch.key} page=${pageNum} ${cp.failure.error} —— 已停止，不自动重试，请人工在 ego 确认后续跑`
          : `CHANNEL_FAILED ${ch.key} page=${pageNum} ${cp.failure.error}`);
        summary[ch.key] = { status: cp.coverage.status, pageNum, unique: cp.records.length, error: cp.failure.error };
        stopReason = risk ? "risk" : "failed";
        break;
      }

      const list = Array.isArray(data.list) ? data.list : [];
      const total = Number(data.total) || cp.coverage.total_declared || 0;
      const pageTotal = Number(data.pageTotal) || cp.coverage.page_total || 0;
      cp.coverage.total_declared = total;
      cp.coverage.page_total = pageTotal;
      cp.failure = null;

      let pageNew = 0;
      list.forEach((item, i) => {
        const id = String(item.id || "");
        if (!id || seen.has(id)) {
          cp.coverage.duplicate_rows = (cp.coverage.duplicate_rows || 0) + 1;
          return;
        }
        seen.add(id);
        cp.records.push(normalize(ch, item, pageNum, cp.records.length + 1));
        pageNew += 1;
      });

      cp.coverage.pages_processed = pageNum;
      cp.coverage.rows_visited = (cp.coverage.rows_visited || 0) + list.length;
      cp.coverage.unique_jds = cp.records.length;
      cp.coverage.last_page_rows = list.length;

      const reachedEnd = list.length === 0
        || (pageTotal > 0 && pageNum >= pageTotal)
        || (total > 0 && cp.records.length >= total);
      if (reachedEnd) {
        cp.coverage.status = "complete";
        cp.coverage.complete = true;
        cp.next = null;
      } else {
        cp.coverage.status = "in_progress";
        cp.coverage.complete = false;
        cp.next = { pageNum: pageNum + 1, pageSize: PAGE_SIZE };
      }
      await saveCheckpoint(cp, ch);
      console.log(`PAGE_OK ${ch.key} page=${pageNum}/${pageTotal || "?"} got=${list.length} new=${pageNew} unique=${cp.records.length}/${total}`);

      if (reachedEnd) break;
      pageNum += 1;
      await sleep(DELAY_MIN_MS + Math.random() * (DELAY_MAX_MS - DELAY_MIN_MS));
    }

    if (stopReason !== "failed" && stopReason !== "risk") {
      const cp2 = await loadCheckpoint(ch);
      summary[ch.key] = {
        status: cp2.coverage.complete ? "complete" : "paused",
        reason: stopReason,
        nextPage: cp2.next && cp2.next.pageNum,
        unique: cp2.records.length,
        total: cp2.coverage.total_declared,
      };
      console.log(`CHANNEL_ROUND_END ${ch.key} ${j(summary[ch.key])}`);
    }

    const cpNow = await loadCheckpoint(ch);
    if (!cpNow.coverage.complete) {
      console.log(`STOP_ORDERLY ${ch.key} 未完成，先续完该渠道再跑后续渠道`);
      break;
    }
  }

  console.log("ROUND_SUMMARY " + j(summary));
})();
