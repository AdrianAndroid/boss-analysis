// 百度招聘全量断点采集（在 ego-browser 内置 Node 运行时中执行，不是系统 Node）。
//
// 运行：
//   ego-browser nodejs --session baidu --timeout-ms 600000 < scripts/fetch_baidu_ego.mjs
//
// 可选控制文件 data/baidu-collect-config.json：
//   { "channels": ["social","campus","intern"], "maxPagesPerChannel": 1, "maxRunMs": 480000 }
//   - channels：本次只跑指定渠道（默认按 social → campus → intern 顺序，一个完成再跑下一个）
//   - maxPagesPerChannel：每个渠道本次最多翻多少页（冒烟用；不设=跑到完成或预算用尽）
//   - maxRunMs：本轮运行时间预算，默认 480000（给 --timeout-ms 600000 留余量）
//
// 断点：data/baidu-<channel>/checkpoint.json，每页落盘；重复 postId 去重。

(async () => {
  const fs = await import("node:fs/promises");
  const path = await import("node:path");

  const ROOT = "/Users/zhaojian/Desktop/boss-analysis";
  const SPACE = "baidu-collect";
  const API_PATH = "/httservice/getPostListNew";
  const LOGIN_PATH = "/userCheckLoginNew";
  const PAGE_SIZE = 20; // 实测上限 20，50 报 Illegal argument : pageSize
  const DELAY_MIN_MS = 3000;
  const DELAY_MAX_MS = 6000;
  const DEFAULT_RUN_BUDGET_MS = 480_000;

  const CHANNELS = [
    { key: "social", dir: "baidu-social", recruitType: "SOCIAL", scope: "百度社会招聘" },
    { key: "campus", dir: "baidu-campus", recruitType: "GRADUATE", scope: "百度校园招聘（应届）" },
    { key: "intern", dir: "baidu-intern", recruitType: "INTERN", scope: "百度实习招聘" },
  ];

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const j = (v) => JSON.stringify(v);

  async function readConfig() {
    try {
      const raw = await fs.readFile(path.join(ROOT, "data/baidu-collect-config.json"), "utf8");
      return JSON.parse(raw);
    } catch {
      return {};
    }
  }

  function checkpointPath(ch) {
    return path.join(ROOT, "data", ch.dir, "checkpoint.json");
  }

  async function loadCheckpoint(ch) {
    const file = checkpointPath(ch);
    try {
      const cp = JSON.parse(await fs.readFile(file, "utf8"));
      if (!Array.isArray(cp.records)) cp.records = [];
      if (!cp.coverage) cp.coverage = {};
      return cp;
    } catch {
      return {
        type: "baidu-jd-checkpoint",
        scope: ch.scope,
        channel: ch.key,
        recruitType: ch.recruitType,
        keyword: "",
        pageSize: PAGE_SIZE,
        records: [],
        next: { curPage: 1, pageSize: PAGE_SIZE },
        failure: null,
        coverage: {
          status: "in_progress",
          complete: false,
          pages_processed: 0,
          rows_visited: 0,
          unique_jds: 0,
          duplicate_rows: 0,
          total_declared: null,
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

  function normalize(ch, item, page, row) {
    const metadata = [];
    const add = (label, value) => {
      if (value !== undefined && value !== null && String(value).trim() !== "") {
        metadata.push(label, String(value).trim());
      }
    };
    add("职位类别：", item.postType);
    add("所属部门：", item.orgName || item.bgShortName);
    add("工作地点：", item.workPlace);
    add("工作年限：", item.workYears);
    add("学历要求：", item.education);
    add("招聘人数：", item.recruitNum);
    add("发布时间：", item.publishDate);
    add("更新时间：", item.updateDate);
    return {
      channel: ch.key,
      recruitType: ch.recruitType,
      page,
      row,
      title: item.name || "",
      postId: item.postId || "",
      jobId: item.jobId || "",
      url: `https://talent.baidu.com/jobs/detail/${ch.recruitType}/${item.postId}`,
      metadata,
      description: item.workContent || "",
      requirements: item.serviceCondition || "",
      fields: {
        postType: item.postType || "",
        orgName: item.orgName || "",
        bgShortName: item.bgShortName || "",
        workPlace: item.workPlace || "",
        workYears: item.workYears || "",
        education: item.education || "",
        recruitNum: item.recruitNum || "",
        publishDate: item.publishDate || "",
        updateDate: item.updateDate || "",
        projectType: item.projectType || "",
        projectTypeCode: item.projectTypeCode || "",
        hotFlag: item.hotFlag || false,
      },
      fetchedAt: new Date().toISOString(),
    };
  }

  const RISK_RE = /no-auth|not.?auth|安全验证|验证码|滑块|人机验证|captcha|verify|risk|forbidden|访问受限|access denied|请求过于频繁/i;

  async function fetchPage(page, ch, curPage) {
    const body = new URLSearchParams({
      recruitType: ch.recruitType,
      pageSize: String(PAGE_SIZE),
      keyWord: "",
      curPage: String(curPage),
      projectType: "",
    }).toString();

    let lastErr = null;
    for (let attempt = 1; attempt <= 3; attempt++) {
      try {
        const r = await page.fetch(API_PATH, {
          method: "POST",
          headers: { "content-type": "application/x-www-form-urlencoded" },
          body,
          timeout: 25_000,
        });
        const httpStatus = r.status || 0;
        const rawHead = String(r.body || "").slice(0, 240);
        let parsed = null;
        try {
          parsed = JSON.parse(r.body);
        } catch {
          parsed = null;
        }
        if (parsed && parsed.status === "ok" && parsed.data && Array.isArray(parsed.data.list)) {
          return parsed.data;
        }
        const msg = String((parsed && (parsed.message || parsed.status)) || rawHead || `HTTP ${httpStatus}`);
        const err = new Error(`API 异常（HTTP ${httpStatus}）：${msg.slice(0, 200)}`);
        // 风控/登录态类响应：不重试，立即整轮停止并交人工。
        if ([401, 403, 412, 429].includes(httpStatus) || RISK_RE.test(msg) || RISK_RE.test(rawHead)) {
          err.risk = true;
          err.fatal = true;
        } else if (/Illegal argument/i.test(msg)) {
          err.fatal = true; // 参数错误重试无意义
        }
        throw err;
      } catch (e) {
        lastErr = e;
        if (e.fatal || e.risk) break;
      }
      console.log(`RETRY ${ch.key} cur=${curPage} attempt=${attempt} err=${String(lastErr).slice(0, 160)}`);
      await sleep(8000 * attempt);
    }
    throw lastErr;
  }

  const cfg = await readConfig();
  const runBudgetMs = Number(cfg.maxRunMs) || DEFAULT_RUN_BUDGET_MS;
  const startedAt = Date.now();
  const summary = {};

  // 连接（或创建）专用任务空间，整个采集复用同一个百度同源页面发 fetch。
  const spaces = await listTaskSpaces();
  const existing = spaces.find((s) => s.name === SPACE);
  let task;
  if (!existing) {
    task = await createTaskSpace(SPACE);
  } else if (existing.ownership === "user") {
    task = await claimTaskSpace(SPACE);
  } else {
    task = await useTaskSpace(SPACE);
  }
  const page = task.page("p1");
  try {
    await page.goto("https://talent.baidu.com/jobs/social", { timeout: 30_000 });
  } catch (e) {
    console.log("GOTO_WARN " + String(e).slice(0, 160));
  }
  await sleep(2500);

  let login = null;
  try {
    const lr = await page.fetch(LOGIN_PATH, { method: "GET", timeout: 10_000 });
    login = JSON.parse(lr.body);
  } catch (e) {
    console.log("LOGIN_CHECK_ERR " + String(e).slice(0, 160));
  }
  console.log("LOGIN " + j(login));
  if (!login || login.status !== "ok") {
    await task.handOff();
    console.log("NEED_LOGIN：百度登录态失效，已把浏览器交给用户登录，登录后重新运行本脚本续采。");
    return;
  }

  const wanted = Array.isArray(cfg.channels) && cfg.channels.length ? cfg.channels : CHANNELS.map((c) => c.key);

  for (const ch of CHANNELS) {
    if (!wanted.includes(ch.key)) continue;
    const cp = await loadCheckpoint(ch);
    if (cp.coverage.status === "complete" && cp.coverage.complete) {
      console.log(`SKIP_COMPLETE ${ch.key} unique=${cp.records.length}`);
      summary[ch.key] = { status: "complete", unique: cp.records.length };
      continue;
    }

    const seen = new Set(cp.records.map((r) => r.postId).filter(Boolean));
    let curPage = cp.next && cp.next.curPage ? cp.next.curPage : (cp.coverage.pages_processed || 0) + 1;
    const startPage = curPage;
    let stopReason = "complete";

    while (true) {
      if (cfg.maxPagesPerChannel && curPage - startPage >= Number(cfg.maxPagesPerChannel)) {
        stopReason = "smoke_page_limit";
        break;
      }
      if (Date.now() - startedAt > runBudgetMs) {
        stopReason = "run_budget";
        break;
      }

      let data;
      try {
        data = await fetchPage(page, ch, curPage);
      } catch (e) {
        const risk = !!e.risk;
        cp.failure = { at: new Date().toISOString(), curPage, risk, error: String(e && e.message || e).slice(0, 500) };
        cp.coverage.status = risk ? "risk_stopped" : "failed";
        await saveCheckpoint(cp, ch);
        if (risk) {
          console.log(`RISK_STOP ${ch.key} cur=${curPage} ${cp.failure.error}`);
          console.log("RISK_STOP 已立即停止，不自动重试；请在 ego 浏览器中人工确认百度页面/登录态后再续跑。");
        } else {
          console.log(`CHANNEL_FAILED ${ch.key} cur=${curPage} ${cp.failure.error}`);
        }
        summary[ch.key] = { status: cp.coverage.status, curPage, unique: cp.records.length, error: cp.failure.error };
        stopReason = risk ? "risk" : "failed";
        break;
      }

      const list = Array.isArray(data.list) ? data.list : [];
      const total = Number(data.total) || cp.coverage.total_declared || 0;
      cp.coverage.total_declared = total;
      cp.failure = null;

      let pageNew = 0;
      for (const item of list) {
        if (!item.postId || seen.has(item.postId)) {
          cp.coverage.duplicate_rows = (cp.coverage.duplicate_rows || 0) + 1;
          continue;
        }
        seen.add(item.postId);
        cp.records.push(normalize(ch, item, curPage, cp.records.length + 1));
        pageNew += 1;
      }

      cp.coverage.pages_processed = curPage;
      cp.coverage.rows_visited = (cp.coverage.rows_visited || 0) + list.length;
      cp.coverage.unique_jds = cp.records.length;
      cp.coverage.last_page_rows = list.length;

      const reachedEnd = list.length === 0 || (total > 0 && curPage * PAGE_SIZE >= total) || cp.records.length >= total;
      if (reachedEnd) {
        cp.coverage.status = "complete";
        cp.coverage.complete = true;
        cp.coverage.next_button_disabled = true;
        cp.next = null;
      } else {
        cp.coverage.status = "in_progress";
        cp.coverage.complete = false;
        cp.next = { curPage: curPage + 1, pageSize: PAGE_SIZE };
      }
      await saveCheckpoint(cp, ch);
      console.log(`PAGE_OK ${ch.key} cur=${curPage} got=${list.length} new=${pageNew} unique=${cp.records.length}/${total}`);

      if (reachedEnd) break;
      curPage += 1;
      await sleep(DELAY_MIN_MS + Math.random() * (DELAY_MAX_MS - DELAY_MIN_MS));
    }

    if (stopReason !== "failed") {
      const cp2 = await loadCheckpoint(ch);
      summary[ch.key] = {
        status: cp2.coverage.complete ? "complete" : "paused",
        reason: stopReason,
        nextPage: cp2.next && cp2.next.curPage,
        unique: cp2.records.length,
        total: cp2.coverage.total_declared,
      };
      console.log(`CHANNEL_ROUND_END ${ch.key} ${j(summary[ch.key])}`);
    }

    // 一个渠道彻底完成后才进入下一个渠道；否则本轮也先结束，等下条命令续跑。
    const cpNow = await loadCheckpoint(ch);
    if (!cpNow.coverage.complete) {
      console.log(`STOP_ORDERLY ${ch.key} 未完成，先续完该渠道再跑后续渠道`);
      break;
    }
  }

  console.log("ROUND_SUMMARY " + j(summary));
})();
