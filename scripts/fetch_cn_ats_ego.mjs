// 国内初创公司 ATS 通用断点采集器（Moka / 飞书招聘门户），运行于 ego-browser 内置 Node。
//
// 运行：
//   ATS_PLATFORM=moka   ego-browser nodejs < scripts/fetch_cn_ats_ego.mjs
//   ATS_PLATFORM=feishu ego-browser nodejs < scripts/fetch_cn_ats_ego.mjs
// 可选控制文件 data/<platform>-collect-config.json：
//   { "boards": ["moonshot"], "maxPagesPerRun": 4, "maxRunMs": 520000 }
//
// 为什么需要 hook：
//   - Moka 的 /api/outer/ats-apply/website/jobs/v2 响应体加密（{data: 密文}），前端解密后 JSON.parse；
//   - 飞书 /api/v1/search/job/posts 需要前端 webmssdk 生成的 _signature，复用/裸调都会回退成 HTML。
//   本脚本不破解加密、不逆向签名：通过 CDP Page.addScriptToEvaluateOnNewDocument 在页面脚本前
//   注入一次性 JSON.parse 钩子，捕获页面自身请求得到的明文，再用分页 URL 翻页。
//
// 口径见 config/moka_boards.json 与 config/feishu_boards.json、docs/SOURCES.md。

(async () => {
  const fs = await import("node:fs/promises");
  const path = await import("node:path");

  // ego node 运行时不透传自定义环境变量，也不接受脚本参数；
  // 由驱动在脚本前注入 `globalThis.ATS_PLATFORM="moka|feishu";` 前缀。
  const PLATFORM = globalThis.ATS_PLATFORM || process.env.ATS_PLATFORM;
  if (!["moka", "feishu"].includes(PLATFORM)) {
    console.error("ATS_PLATFORM 必须是 moka 或 feishu");
    process.exit(4);
  }
  const ROOT = process.env.BOSS_ROOT || "/Users/zhaojian/code/boss-analysis";
  const PAGE_SIZE_FALLBACK = PLATFORM === "moka" ? 30 : 10;
  const DELAY_MIN_MS = 3000;
  const DELAY_MAX_MS = 6000;
  const DEFAULT_RUN_BUDGET_MS = 520_000;
  const WAIT_CAP_SECONDS = 28;

  const HOOK_SOURCE = PLATFORM === "moka" ? `
    if (!window.__capHook) {
      window.__capHook = 1;
      window.__caps = [];
      var __JP = JSON.parse;
      JSON.parse = function (text) {
        var obj = __JP.apply(this, arguments);
        try {
          if (obj && obj.data && Array.isArray(obj.data.jobs) && obj.data.jobStats) {
            window.__caps.push(obj);
          }
        } catch (e) {}
        return obj;
      };
    }` : `
    if (!window.__capHook) {
      window.__capHook = 1;
      window.__caps = [];
      var __JP = JSON.parse;
      JSON.parse = function (text) {
        var obj = __JP.apply(this, arguments);
        try {
          if (obj && obj.data && Array.isArray(obj.data.job_post_list)) {
            window.__caps.push(obj);
          }
        } catch (e) {}
        return obj;
      };
    }`;

  const RISK_RE = /验证码|滑块|人机|captcha|forbidden|访问受限|access denied|请求过于频繁|no-auth|not.?auth|illegal[- ]?visit|wappass|安全验证|登录后查看|请先登录/i;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const j = (v) => JSON.stringify(v);

  async function readJson(file, fallback) {
    try { return JSON.parse(await fs.readFile(file, "utf8")); } catch { return fallback; }
  }

  const config = await readJson(path.join(ROOT, "config", `${PLATFORM}_boards.json`), null);
  if (!config || !Array.isArray(config.boards)) {
    console.error(`缺少 config/${PLATFORM}_boards.json 或 boards 配置`);
    process.exit(4);
  }
  const control = await readJson(path.join(ROOT, "data", `${PLATFORM}-collect-config.json`), {});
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
      type: `${PLATFORM}-jd-checkpoint`,
      platform: PLATFORM,
      board: board.key,
      scope: board.label,
      pageSize: board.page_size || PAGE_SIZE_FALLBACK,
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

  function mokaCity(loc) {
    const country = loc.country || "";
    if (country && country !== "中国") return country;
    const city = loc.cityName || "";
    const province = loc.provinceName || "";
    if (/市$/.test(city)) return city;
    return province || city || "";
  }

  function normalizeMoka(board, item, pageNum, row) {
    const locations = Array.isArray(item.locations) ? item.locations : [];
    const cities = [...new Set(locations.map(mokaCity).filter(Boolean))];
    const zhineng = item.zhineng || {};
    return {
      platform: "moka",
      board: board.key,
      scope: board.label,
      page: pageNum,
      row,
      id: String(item.id || ""),
      postId: String(item.id || ""),
      code: "",
      title: item.title || "",
      url: (board.detail_url_template || "").replace("{id}", item.id) || "",
      cities,
      department: zhineng.name || "",
      category: zhineng.name || "",
      commitment: item.commitment || "",
      priority: !!item.prior,
      tags: item.prior ? ["急"] : [],
      description: item.jobDescription || "",
      requirements: "",
      publishTime: (item.publishedAt || item.openedAt || item.createdAt || "").slice(0, 10),
      fields: {
        status: item.status || "",
        hireMode: item.hireMode ?? null,
        showIsCampus: !!item.showIsCampus,
        campusSites: item.campusSites || [],
        zhinengId: zhineng.id ?? null,
        createdAt: item.createdAt || "",
        updatedAt: item.updatedAt || "",
        locations,
      },
      fetchedAt: new Date().toISOString(),
    };
  }

  function normalizeFeishu(board, item, pageNum, row) {
    const info = item.job_post_info || {};
    const cities = [
      ...new Set((item.city_list || []).map((c) => (typeof c === "string" ? c : c.name || c.city_name)).filter(Boolean)),
    ];
    const recruit = item.recruit_type || info.recruitment_type || {};
    const parent = recruit.parent || {};
    const tags = (item.tag_list || []).map((t) => t.name).filter(Boolean);
    return {
      platform: "feishu",
      board: board.key,
      scope: board.label,
      page: pageNum,
      row,
      id: String(item.id || ""),
      postId: String(item.id || ""),
      code: info.code || item.job_id || "",
      title: item.title || info.title || "",
      url: (board.detail_url_template || "").replace("{id}", item.id) || "",
      cities,
      department: (info.department && info.department.name) || (item.job_function && item.job_function.name) || "",
      category: (item.job_function && item.job_function.name) || (info.job_category && info.job_category.name) || "",
      commitment: recruit.name || "",
      recruitParent: parent.name || "",
      priority: tags.includes("紧急") || tags.includes("高优"),
      tags,
      description: item.description || info.description || "",
      requirements: item.requirement || info.requirement || "",
      publishTime: fmtDate(item.publish_time || info.biz_create_time),
      fields: {
        jobId: item.job_id || info.job_id || "",
        subject: item.job_subject || info.subject || null,
        jobFunction: item.job_function || info.job_function || null,
        jobCategory: info.job_category || null,
        recruitType: recruit,
        headCount: info.head_count ?? null,
        education: info.education || info.required_degree || null,
        experience: info.experience || null,
        salary: [info.min_salary ?? null, info.max_salary ?? null, info.currency || null],
        addressList: info.address_list || [],
        jobHotFlag: info.job_hot_flag ?? null,
      },
      fetchedAt: new Date().toISOString(),
    };
  }

  function extractPayload(platform, payload) {
    if (platform === "moka") {
      return { list: payload.data.jobs || [], total: Number(payload.data.jobStats?.total) || 0 };
    }
    return { list: payload.data.job_post_list || [], total: Number(payload.data.count) || 0 };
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

    const spaceName = `${PLATFORM}-${board.key}-collect`;
    const existing = spaces.find((s) => s.name === spaceName);
    let task;
    if (!existing) task = await createTaskSpace(spaceName);
    else if (existing.ownership === "user") task = await claimTaskSpace(spaceName);
    else task = await useTaskSpace(spaceName);
    const page = task.page("p1");

    const seen = new Set(cp.records.map((r) => r.id).filter(Boolean));
    let pageNum = cp.next?.page || (cp.coverage.pages_processed || 0) + 1;
    const startPage = pageNum;
    let pagesThisRun = 0;
    let stopReason = "complete";

    while (true) {
      if (pagesThisRun >= maxPagesPerRun) { stopReason = "round_page_limit"; break; }
      if (Date.now() - startedAt > runBudgetMs) { stopReason = "run_budget"; break; }

      const targetUrl = board.page_url.replace("{page}", String(pageNum));

      // 清掉同文档残留捕获；再注册新文档预置 hook（幂等守卫防重复包装）。
      await page.evaluate(() => { try { if (window.__caps) window.__caps.length = 0; } catch {} }).catch(() => {});
      try {
        await page.cdp("Page.addScriptToEvaluateOnNewDocument", { source: HOOK_SOURCE });
        await page.goto(targetUrl, { timeout: 60_000 });
      } catch (e) {
        cp.failure = { at: new Date().toISOString(), page: pageNum, risk: false, error: `导航失败：${String(e && e.message || e).slice(0, 300)}` };
        cp.coverage.status = "failed";
        await saveCheckpoint(cp, board);
        console.log(`BOARD_FAILED ${board.key} page=${pageNum} ${cp.failure.error}`);
        stopReason = "failed";
        break;
      }

      let payload = null;
      for (let i = 0; i < WAIT_CAP_SECONDS; i++) {
        await sleep(1000);
        const count = await page.evaluate(() => (window.__caps ? window.__caps.length : 0)).catch(() => 0);
        if (count >= 1) {
          payload = await page.evaluate(() => window.__caps[window.__caps.length - 1]).catch(() => null);
          if (payload) break;
        }
      }

      if (!payload) {
        const state = await page.evaluate(() => ({
          url: location.href,
          text: (document.body && document.body.innerText || "").slice(0, 500),
        })).catch(() => ({ url: "", text: "" }));
        const risk = RISK_RE.test(state.text) || RISK_RE.test(state.url);
        cp.failure = {
          at: new Date().toISOString(), page: pageNum, risk,
          error: `未捕获 ${PLATFORM} 明文列表响应；页面片段：${state.text.replace(/\s+/g, " ").slice(0, 220)}`,
        };
        cp.coverage.status = risk ? "risk_stopped" : "failed";
        await saveCheckpoint(cp, board);
        console.log(risk
          ? `RISK_STOP ${board.key} page=${pageNum} —— 命中风控/登录文案，停止不重试，请人工在 ego 确认`
          : `BOARD_FAILED ${board.key} page=${pageNum} 未捕获列表响应（可能页面结构变化或加载慢）`);
        summary[board.key] = { status: cp.coverage.status, page: pageNum, unique: cp.records.length };
        stopReason = risk ? "risk" : "failed";
        break;
      }

      const { list, total } = extractPayload(PLATFORM, payload);
      const pageSize = board.page_size || PAGE_SIZE_FALLBACK;
      const pageTotal = Math.max(1, Math.ceil((total || cp.coverage.total_declared || 0) / pageSize));
      if (total) cp.coverage.total_declared = total;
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
        cp.records.push(PLATFORM === "moka"
          ? normalizeMoka(board, item, pageNum, cp.records.length + 1)
          : normalizeFeishu(board, item, pageNum, cp.records.length + 1));
        pageNew += 1;
      });

      cp.coverage.pages_processed = pageNum;
      cp.coverage.rows_visited = (cp.coverage.rows_visited || 0) + list.length;
      cp.coverage.unique_jds = cp.records.length;
      cp.coverage.last_page_rows = list.length;

      const reachedEnd = list.length === 0
        || pageNum >= pageTotal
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
      console.log(`PAGE_OK ${board.key} page=${pageNum}/${pageTotal} got=${list.length} new=${pageNew} unique=${cp.records.length}/${total}`);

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
  // 正常结束本轮时关闭本脚本创建/使用的空间由驱动多轮复用，不调用 finish；全部完成后由收尾轮关闭。
})();
