// 阿里巴巴招聘全量断点采集（ego-browser 内置 Node 运行时，不是系统 Node）。
//
// 运行：
//   ego-browser nodejs < scripts/fetch_alibaba_ego.mjs
// 可选控制文件 data/alibaba-collect-config.json：
//   { "channels": ["social","campus-graduate","intern-daily","intern-research"], "maxPagesPerChannel": 5 }
//
// 接口（2026-12-25 实测）：
//   社招 POST https://talent.alibaba.com/position/search?_csrf=<uuid>
//        body.channel="group_official_site", batchId=""
//   校招 POST https://campus-talent.alibaba.com/position/search?_csrf=<uuid>
//        body.channel="campus_official_site", batchId=<批次 id>
//   pageSize 上限 50；返回 content.totalCount / content.datas[]，每条已含 description + requirement 全文。
//   csrf 不在 cookie/meta，页面加载后出现在 performance 资源 URL（/user/getUser?_csrf=...）。

(async () => {
  const fs = await import("node:fs/promises");
  const path = await import("node:path");

  const ROOT = "/Users/zhaojian/Desktop/boss-analysis";
  const SPACE = "alibaba-collect";
  const PAGE_SIZE = 50;
  const DELAY_MIN_MS = 3000;
  const DELAY_MAX_MS = 6000;
  const DEFAULT_RUN_BUDGET_MS = 520_000;

  const CHANNELS = [
    {
      key: "social", dir: "alibaba-social", scope: "阿里巴巴社会招聘",
      origin: "https://talent.alibaba.com",
      listUrl: "https://talent.alibaba.com/off-campus/position-list?lang=zh",
      channel: "group_official_site", batchId: "",
    },
    {
      key: "campus-graduate", dir: "alibaba-campus-graduate", scope: "阿里巴巴2027届应届生",
      origin: "https://campus-talent.alibaba.com",
      listUrl: "https://campus-talent.alibaba.com/campus/position?lang=zh&batchId=100000760001",
      channel: "campus_official_site", batchId: "100000760001",
    },
    {
      key: "intern-daily", dir: "alibaba-intern-daily", scope: "阿里巴巴日常实习生",
      origin: "https://campus-talent.alibaba.com",
      listUrl: "https://campus-talent.alibaba.com/campus/position?lang=zh&batchId=100000560002",
      channel: "campus_official_site", batchId: "100000560002",
    },
    {
      key: "intern-research", dir: "alibaba-intern-research", scope: "阿里巴巴研究型实习生",
      origin: "https://campus-talent.alibaba.com",
      listUrl: "https://campus-talent.alibaba.com/campus/position?lang=zh&batchId=100000560001",
      channel: "campus_official_site", batchId: "100000560001",
    },
  ];

  const DEGREE = { bachelor: "本科", master: "硕士", doctor: "博士", associate: "大专", mba: "MBA" };
  const RISK_RE = /no-auth|not.?auth|csrf|安全验证|验证码|滑块|人机|captcha|forbidden|访问受限|access denied|请求过于频繁|login|未登录|登录已过期/i;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const j = (v) => JSON.stringify(v);

  async function readConfig() {
    try {
      return JSON.parse(await fs.readFile(path.join(ROOT, "data/alibaba-collect-config.json"), "utf8"));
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
        type: "alibaba-jd-checkpoint",
        scope: ch.scope,
        channel: ch.key,
        host: ch.origin,
        apiChannel: ch.channel,
        batchId: ch.batchId,
        keyword: "",
        pageSize: PAGE_SIZE,
        records: [],
        next: { pageIndex: 1, pageSize: PAGE_SIZE },
        failure: null,
        coverage: {
          status: "in_progress", complete: false, pages_processed: 0, rows_visited: 0,
          unique_jds: 0, duplicate_rows: 0, total_declared: null, last_page_rows: 0,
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

  function fmtDate(ms) {
    if (!ms) return "";
    // 接口时间戳为毫秒；按 UTC+8 输出 YYYY-MM-DD。
    const d = new Date(Number(ms) + 8 * 3600 * 1000);
    return d.toISOString().slice(0, 10);
  }

  function expText(exp) {
    if (!exp || typeof exp !== "object") return "";
    const { from, to } = exp;
    if (from != null && to != null) return `${from}-${to}年`;
    if (from != null) return `${from}年以上`;
    if (to != null) return `${to}年以内`;
    return "";
  }

  function normalize(ch, item, pageIndex, row) {
    const categories = Array.isArray(item.categories) ? item.categories.filter(Boolean) : [];
    const locations = Array.isArray(item.workLocations) ? item.workLocations.filter(Boolean) : [];
    const tags = Array.isArray(item.tags) ? item.tags.filter(Boolean) : [];
    const degree = DEGREE[String(item.degree || "").toLowerCase()] || item.degree || "";
    const experience = expText(item.experience);
    const publishDate = fmtDate(item.publishTime);
    const metadata = [];
    const add = (label, value) => {
      if (value !== undefined && value !== null && String(value).trim() !== "") metadata.push(label, String(value).trim());
    };
    add("职位类别：", categories.join(" / "));
    add("工作地点：", locations.join(" / "));
    add("工作经验：", experience);
    add("学历要求：", degree);
    add("发布时间：", publishDate);
    add("标签：", tags.join(" / "));
    add("业务/部门：", item.circleNames || item.department || "");
    const detailUrl = item.positionUrl ? new URL(item.positionUrl, ch.origin).href : "";
    return {
      channel: ch.key,
      scope: ch.scope,
      batchId: ch.batchId,
      page: pageIndex,
      row,
      title: item.name || "",
      postId: String(item.id || ""),
      code: item.code || "",
      url: detailUrl,
      metadata,
      description: item.description || "",
      requirements: item.requirement || "",
      fields: {
        categories,
        workLocations: locations,
        tags,
        degree,
        experience,
        publishDate,
        modifyDate: fmtDate(item.modifyTime),
        department: item.department || "",
        circleNames: item.circleNames || "",
        trackId: item.trackId || "",
      },
      fetchedAt: new Date().toISOString(),
    };
  }

  async function extractCsrf(page) {
    for (let i = 0; i < 12; i++) {
      const token = await page.evaluate(() => {
        const hit = performance.getEntriesByType("resource")
          .map((e) => e.name)
          .find((n) => n.includes("/user/getUser?_csrf=") || n.includes("/position/search?_csrf=") || n.includes("/searchCondition/list?_csrf="));
        return hit ? new URL(hit, location.origin).searchParams.get("_csrf") : null;
      });
      if (token && /^[0-9a-f-]{20,}$/i.test(token)) return token;
      await sleep(1500);
    }
    return null;
  }

  async function ensureChannelPage(page, ch) {
    let current = "";
    try { current = await page.url(); } catch { current = ""; }
    if (!current.startsWith(ch.origin)) {
      await page.goto(ch.listUrl, { timeout: 35_000 });
    } else if (!current.includes("batchId=") && ch.batchId) {
      await page.goto(ch.listUrl, { timeout: 35_000 });
    }
    await sleep(3000);
    const csrf = await extractCsrf(page);
    if (!csrf) {
      // 再导航一次列表页兜底。
      await page.goto(ch.listUrl, { timeout: 35_000 });
      await sleep(3000);
      return extractCsrf(page);
    }
    return csrf;
  }

  async function fetchPage(page, ch, csrf, pageIndex) {
    const payload = {
      channel: ch.channel,
      language: "zh",
      batchId: ch.batchId,
      categories: "",
      deptCodes: [],
      circleCodes: [],
      key: "",
      pageIndex,
      pageSize: PAGE_SIZE,
      regions: "",
      subCategories: "",
      shareType: "",
      shareId: "",
      myReferralShareCode: "",
    };
    let lastErr = null;
    for (let attempt = 1; attempt <= 3; attempt++) {
      try {
        const r = await page.fetch(`/position/search?_csrf=${encodeURIComponent(csrf)}`, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(payload),
          timeout: 25_000,
        });
        const rawHead = String(r.body || "").slice(0, 240);
        let parsed = null;
        try { parsed = JSON.parse(r.body); } catch { parsed = null; }
        if (parsed && parsed.success === true && parsed.content && Array.isArray(parsed.content.datas)) {
          return parsed.content;
        }
        const msg = String((parsed && (parsed.errorMsg || parsed.errorCode)) || rawHead || `HTTP ${r.status}`);
        const err = new Error(`API 异常（HTTP ${r.status}）：${msg.slice(0, 200)}`);
        if ([401, 403, 412, 429].includes(r.status) || RISK_RE.test(msg) || RISK_RE.test(rawHead)) {
          err.risk = true; err.fatal = true;
        } else if (/csrf/i.test(msg)) {
          err.risk = true; err.fatal = true; // csrf 失效交给人工/下轮重建页面
        }
        throw err;
      } catch (e) {
        lastErr = e;
        if (e.fatal || e.risk) break;
      }
      console.log(`RETRY ${ch.key} page=${pageIndex} attempt=${attempt} err=${String(lastErr).slice(0, 160)}`);
      await sleep(8000 * attempt);
    }
    throw lastErr;
  }

  const cfg = await readConfig();
  const runBudgetMs = Number(cfg.maxRunMs) || DEFAULT_RUN_BUDGET_MS;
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

    const csrf = await ensureChannelPage(page, ch);
    if (!csrf) {
      cp.failure = { at: new Date().toISOString(), risk: true, error: "无法从页面获取 _csrf，可能遇到登录/风控页" };
      cp.coverage.status = "risk_stopped";
      await saveCheckpoint(cp, ch);
      console.log(`RISK_STOP ${ch.key} csrf-missing：请在 ego 浏览器检查阿里招聘页面/登录态后续跑`);
      summary[ch.key] = { status: "risk_stopped", unique: cp.records.length };
      break;
    }
    console.log(`CHANNEL_READY ${ch.key} csrf=${csrf.slice(0, 8)}…`);

    const seen = new Set(cp.records.map((r) => r.postId).filter(Boolean));
    let pageIndex = cp.next && cp.next.pageIndex ? cp.next.pageIndex : (cp.coverage.pages_processed || 0) + 1;
    const startPage = pageIndex;
    let stopReason = "complete";

    while (true) {
      if (cfg.maxPagesPerChannel && pageIndex - startPage >= Number(cfg.maxPagesPerChannel)) {
        stopReason = "round_page_limit";
        break;
      }
      if (Date.now() - startedAt > runBudgetMs) {
        stopReason = "run_budget";
        break;
      }

      let data;
      try {
        data = await fetchPage(page, ch, csrf, pageIndex);
      } catch (e) {
        const risk = !!e.risk;
        cp.failure = { at: new Date().toISOString(), pageIndex, risk, error: String(e && e.message || e).slice(0, 500) };
        cp.coverage.status = risk ? "risk_stopped" : "failed";
        await saveCheckpoint(cp, ch);
        console.log(risk
          ? `RISK_STOP ${ch.key} page=${pageIndex} ${cp.failure.error} —— 已停止，不自动重试，请人工在 ego 确认后续跑`
          : `CHANNEL_FAILED ${ch.key} page=${pageIndex} ${cp.failure.error}`);
        summary[ch.key] = { status: cp.coverage.status, pageIndex, unique: cp.records.length, error: cp.failure.error };
        stopReason = risk ? "risk" : "failed";
        break;
      }

      const list = Array.isArray(data.datas) ? data.datas : [];
      const total = Number(data.totalCount) || cp.coverage.total_declared || 0;
      cp.coverage.total_declared = total;
      cp.failure = null;

      let pageNew = 0;
      list.forEach((item, i) => {
        const id = String(item.id || "");
        if (!id || seen.has(id)) {
          cp.coverage.duplicate_rows = (cp.coverage.duplicate_rows || 0) + 1;
          return;
        }
        seen.add(id);
        cp.records.push(normalize(ch, item, pageIndex, cp.records.length + 1));
        pageNew += 1;
      });

      cp.coverage.pages_processed = pageIndex;
      cp.coverage.rows_visited = (cp.coverage.rows_visited || 0) + list.length;
      cp.coverage.unique_jds = cp.records.length;
      cp.coverage.last_page_rows = list.length;

      const reachedEnd = list.length === 0 || (total > 0 && pageIndex * PAGE_SIZE >= total) || cp.records.length >= total;
      if (reachedEnd) {
        cp.coverage.status = "complete";
        cp.coverage.complete = true;
        cp.next = null;
      } else {
        cp.coverage.status = "in_progress";
        cp.coverage.complete = false;
        cp.next = { pageIndex: pageIndex + 1, pageSize: PAGE_SIZE };
      }
      await saveCheckpoint(cp, ch);
      console.log(`PAGE_OK ${ch.key} page=${pageIndex} got=${list.length} new=${pageNew} unique=${cp.records.length}/${total}`);

      if (reachedEnd) break;
      pageIndex += 1;
      await sleep(DELAY_MIN_MS + Math.random() * (DELAY_MAX_MS - DELAY_MIN_MS));
    }

    if (stopReason !== "failed" && stopReason !== "risk") {
      const cp2 = await loadCheckpoint(ch);
      summary[ch.key] = {
        status: cp2.coverage.complete ? "complete" : "paused",
        reason: stopReason,
        nextPage: cp2.next && cp2.next.pageIndex,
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
