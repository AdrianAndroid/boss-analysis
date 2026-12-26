# 数据来源总表（SOURCES）

所有采集入口、口径、落盘位置与风控规则都在这里。新增来源只改本文件对应的 `config/*.json` + 一个 fetch 脚本，不要散落到别处。

## 一、一键复抓

```bash
# 1) BOSS 直聘（需登录态，见第四节；有风控，低频）
#    采集由 agent 驱动浏览器完成，产物落到 data/raw/<日期>/，随后：
python3 scripts/clean.py              # 清洗结构化 + 单批去重
python3 scripts/build_report.py       # 技能/关键词统计 -> reports/<日期>/
python3 scripts/make_charts.py        # 增速对比图 / 存量结构图
python3 scripts/make_trend_lines.py   # 跨期数量/占比折线图
python3 scripts/build_dashboard.py    # 单页看板
python3 scripts/build_md_html.py      # Markdown -> 自包含 HTML

# 2) 外部增速锚点：Indeed Hiring Lab 岗位发布指数（无登录）
python3 scripts/fetch_indeed_trends.py --force
python3 scripts/build_external_trends.py

# 3) 公司自有招聘板：Greenhouse / Ashby（无登录）
python3 scripts/fetch_ats_jobs.py --force
python3 scripts/build_ats_report.py
```

## 二、来源总表

| # | 来源 | 类型 | 需登录 | 规则文件 | 抓取脚本 | 分析脚本 | 落盘 | 频率 |
|---|---|---|---|---|---|---|---|---|
| 1 | BOSS 直聘 tab | 站内列表（推荐/鸿蒙/Android） | ✅ | `config/tabs.json` | 由 agent 驱动浏览器 | `clean.py` → `build_report.py` | `data/raw/<日期>/lists/` | 周/不定期 |
| 2 | BOSS 直聘检索组 | 关键词搜索（AI/Agent、FDE） | ✅ | `config/search_groups.json` | 同上 | 同上 | 同上 | 同上 |
| 3 | Indeed Hiring Lab | 公开指数（2020-02-01=100） | ❌ | `config/external_trends.json` | `fetch_indeed_trends.py` | `build_external_trends.py` | `data/external/indeed/latest/` | 仓库周更，日频数据 |
| 4 | Greenhouse | 公司官方招聘板 API | ❌ | `config/external_ats.json` | `fetch_ats_jobs.py` | `build_ats_report.py` | `data/external/ats/latest/` | 实时拉取 |
| 5 | Ashby | 公司官方招聘板 API | ❌ | `config/external_ats.json` | 同上 | 同上 | 同上 | 实时拉取 |
| 6 | Lever | 公司官方招聘板 API | ❌ | 未接入（接口形态已验证 200） | — | — | — | — |
| 7 | 外部公开增速（脉脉/Indeed/LinkedIn/猎聘） | 报告口径，人工摘录 | ❌ | `config/trend_growth.json` | 手工维护 | `make_charts.py` | `reports/<日期>/chart_growth.png` | 按报告发布 |
| 8 | 腾讯 / 网易 / 美团 / 字节 招聘官网 | 公开 JSON API（国内优先） | ❌ | `config/cn_company_boards.json` | `fetch_cn_boards.py` | `build_cn_boards.py` | `data/external/cn_boards/latest/` | 实时拉取（12s 间隔） |
| 9 | 实习僧 / V2EX / 电鸭 | SSR HTML + 社区 API | ❌ | 待建 | 待写 | 待写 | — | 按周 |
| 10 | 快手 / 百度 / 阿里巴巴 招聘官网全量 JD | 官网 SPA + 浏览器内同源 JSON/表单接口（复用用户登录会话，不导出凭据） | 快手：浏览器登录；百度：浏览器登录；阿里：匿名 | — | 快手：浏览器断点采集；百度/阿里：`fetch_*_ego.mjs`（ego-browser） | `build_kuaishou_report.py` / `build_baidu_report.py` / `build_alibaba_report.py` + 对应 `build_*_jd.py` | `data/kuaishou-*/`、`data/baidu-*/`、`data/alibaba-*/checkpoint.json` | 专题快照（不定期） |
| 11 | 小米招聘官网全量 JD | 官网 SPA + MiWAF；ego lite 浏览器内同源 JSON 接口（匿名） | ❌ | `config/xiaomi_boards.json` | `fetch_xiaomi_ego.mjs`（ego-browser） | `build_xiaomi_report.py` / `build_xiaomi_jd.py`（主题 `xiaomi_dashboard.py/.js`） | `data/xiaomi-<channel>/checkpoint.json` | 专题快照（2026-12-26） |
| 12 | 月之暗面 Moonshot（Kimi）招聘板 | Moka ATS（app.mokahr.com），jobs/v2 响应加密；ego lite 浏览器内 JSON.parse 钩子取解密明文 | ❌ | `config/moka_boards.json` | `fetch_cn_ats_ego.mjs moka`（驱动 `run_cn_ats_collect.sh moka`） | `build_ai_startup_reports.py moonshot` | `data/moka-moonshot/checkpoint.json` | 专题快照（2026-12-26） |
| 13 | MiniMax 招聘双门户 | 飞书招聘门户（*.jobs.feishu.cn），搜索接口需 `_signature`；ego lite 浏览器内 JSON.parse 钩子取明文，`?current=N` 翻页 | ❌ | `config/feishu_boards.json` | `fetch_cn_ats_ego.mjs feishu`（驱动 `run_cn_ats_collect.sh feishu`） | `build_ai_startup_reports.py minimax` | `data/feishu-minimax-{campus,social}/checkpoint.json` | 专题快照（2026-12-26） |
| 14 | 京东招聘全量 JD | 两个不同源：社招 zhaopin.jd.com（form-urlencoded）+ 校招/实习/TGT campus.jd.com（JSON，body 需 parameter 包裹）；ego lite 浏览器内同源 fetch，匿名 | ❌ | `config/jd_boards.json` | `fetch_jd_ego.mjs`（驱动 `run_jd_collect.sh`） | `build_jd_report.py`（主题 `ai_startup_dashboard.js`） | `data/jd-{social,campus-*}/checkpoint.json` | 专题快照（2026-12-26） |
| 15 | 拼多多校招 | careers.pddglobalhr.com（非 careers.pinduoduo.com），仅校招；列表接口含 jobDuty，serveRequirement 需逐条调 detail 补全；ego lite 浏览器内同源 fetch，匿名 | ❌ | `config/pdd_boards.json` | `fetch_pdd_ego.mjs`（驱动 `run_pdd_collect.sh`） | `build_pdd_report.py`（主题 `ai_startup_dashboard.js`） | `data/pdd-campus/checkpoint.json` | 专题快照（2026-12-26） |
| 16 | 腾讯/网易/美团 公开 JSON API | 三家均为公开 API，ego lite 浏览器内同源 fetch，匿名；腾讯 GET query、网易 POST `{currentPage,pageSize:200}`、美团 POST `page:{pageNo,pageSize}`+`keywords`（分页参数名不同，已实测修正） | ❌ | `config/cn_public_boards.json` | `fetch_cn_public_ego.mjs`（驱动 `run_cn_public_collect.sh`） | `build_cn_public_reports.py all`（主题 `ai_startup_dashboard.js`） | `data/cn-public-{tencent,netease,meituan}/checkpoint.json` | 专题快照（2026-12-26） |

关联文件：技能词典 `config/skills_dict.json`、教程映射 `curriculum/skill_map.json`。

## 二·补、国内来源候选池（优先级 P0）

国内优先。下表为 2026-12-09 实测（`python3 scripts/probe_cn_sources.py`，每家一次，只读）：

### A. 可直接取 JSON，不需要登录（待接入）

| 公司/站点 | 端点 | 形态 | 实测规模 | 备注 |
|---|---|---|---|---|
| 腾讯 | `careers.tencent.com/tencentcareer/api/post/Query?keyword=&pageIndex=1&pageSize=10&language=zh-cn&area=cn` | GET + query | 共 90（keyword=Java） | 返回 `Data.Posts`，含岗位名/城市/类目 |
| 网易 | `hr.163.com/api/hr163/position/queryPage` | POST `{pageNum,pageSize,keyword}` | 2542 | 覆盖游戏/互联网，`data.list` |
| 美团 | `zhaopin.meituan.com/api/official/job/getJobList` | POST `{keyword,cityList,pageNo,pageSize}` | 20/页 | `data.list`，字段含 jobUnionId |
| 字节跳动 | `jobs.bytedance.com/api/v1/search/job/posts` | POST | 10/页 | `data.job_post_list`，**含 JD 正文 description** |
| V2EX 酷工作 | `v2ex.com/api/topics/latest.json` | GET | 全站最新主题 | 社区小众但含远程/AI 岗 |
| 电鸭社区 | `svc.eleduck.com/api/v1/posts?page=1` | GET | 25/页 | 远程岗为主 |

### B. 存在接口但被拒（需签名 / 需登录）

| 站点 | 端点 | 实测 | 结论 |
|---|---|---|---|
| 百度 | `talent.baidu.com/httservice/getPostListNew` | 无会话 `{"status":"no-auth"}`；**ego lite 登录会话内表单 POST 正常**（2026-12-25 验证，详见第六节·补） | 改走 ego lite 浏览器内同源请求，已接入 |
| 阿里巴巴 | `talent.alibaba.com/position/search` | 403 Forbidden；**ego lite 真实浏览器匿名即可**（2026-12-25 验证，详见第六节·补） | 改走 ego lite 浏览器内同源 JSON 请求，已接入 |
| 拼多多 | `careers.pinduoduo.com/api/careers/api/position/list` | 403（error_code 40003） | 需签名，不接 |
| 京东 | `zhaopin.jd.com/api/job/list` | 404 `{"error":"NotLogin"}` | 需登录，不接 |
| 快手 | `zhaopin.kuaishou.cn/recruit/e/api/v1/job/list` | 400 `{"code":1,"message":"fail"}` | 官网 SPA 浏览器断点采集已接入（2026-12-22，详见第六节·补） |

### C. 纯 SPA，需浏览器渲染（有登录态才考虑）

小米 `hr.xiaomi.com`、月之暗面 `moonshot.cn`、MiniMax `minimaxi.com`、猎聘、智联招聘、牛客、脉脉。

### D. 第三方平台现状

| 站点 | 实测 | 结论 |
|---|---|---|
| 拉勾 | 200 但返回阿里云 WAF 挑战页 | 不可抓 |
| 前程无忧 | 200 空响应 | 不可抓 |
| 猎聘 / 智联 / 牛客 / 脉脉 | 200 返回 SPA 外壳 | 无公开 API |
| 实习僧 | 200 SSR HTML（列表内嵌数据） | 可解析 HTML，优先度低于 A 组 |

### E. 接入顺序建议

1. **P0**：字节跳动（唯一直接给 JD 正文）、网易（量最大 2542）、美团、腾讯 —— 四家覆盖一线大厂主力岗位。
2. **P1**：实习僧（校招/实习）、V2EX 与电鸭（远程与小团队，AI 方向噪声低）。
3. **P2**：小米 / 月之暗面 / MiniMax 等 SPA 站，仅在需要特定公司时用浏览器低频补采。
4. **不接**：B 组与 D 组，签名/风控成本高且违反"不绕过风控"原则。

接入时按第七节清单：config `<源名>.json` → `fetch_<源名>.py` → `build_<源名>.py` → 本表登记。

## 三、BOSS 直聘（来源 1、2）

- 入口：`https://www.zhipin.com/web/geek/job?query=<kw>&city=101010100`；列表页 `.../jobs`。
- 快照日期由环境变量 `BOSS_DATE=YYYY-MM-DD` 指定（缺省当天），所有采集/清洗/报告脚本共用 `scripts/snapshot.py`。
- 城市：北京 `101010100`（12-07 期另有六城轻量对照，存 `data/raw/<日期>/cities/`）。
- 目标 tab：`recommend`（推荐流）、`harmonyos`、`android`；限速 `request_interval_ms=1500` + 抖动 800。
- 检索组：`ai_agent`（AI/大模型/Agent/LLM/智能体/RAG/AIGC/多模态/大模型应用）、`fde`（FDE/前沿部署/前置部署/前线部署/前向部署/Forward Deployed），各自的 keep / drop 规则见 `config/search_groups.json`。
- 登录态：`data/auth/boss-chrome/`（agent-browser 持久 profile，已 gitignore，禁止入库与导出）。
- 表单元数据：`data/raw/<日期>/{list_merged.json,jobs_detail.json,companies.json}`；默认城市维度首份为北京。

### 风控红线（2026-12 实测）

| 项 | 做法 |
|---|---|
| 会话 | 单 profile、单入口 URL，禁止同一会话连点多个 URL |
| 间隔 | 页面间 ≥5s，翻页 ≥8s，带抖动 |
| 单次量 | ≤20 页、≤4 个关键词 |
| 熔断 | 出现 `_security_check` / 验证码 / 空白页立即停；24h 内 2 次则停 3 天 |
| 冷却 | 触发后至少 1 小时不访问 |
| 禁止 | 不使用 Orca 内置浏览器采集；不读取/导出 cookie、token |

## 四、Indeed Hiring Lab（来源 3）

- 仓库：`github.com/hiring-lab/job_postings_tracker`（分支 `master`，日频数据、仓库每周刷新）。
- 文件：`US/aggregate_job_postings_US.csv`（国家，指数列 `_SA`/`_NSA`）、`US/job_postings_by_sector_US.csv`（47 个职业板块）、`sector-job-title-examples.csv`（板块→职位样例）。
- 口径：`indeed_job_postings_index`，2020-02-01 = 100；同比必须算 `(100+idx_now)/(100+idx_ref)-1`，直接相减指数会失真。
- 窗口：30 / 91 / 365 天，容差 20 天。
- 闸门：体积下限、行数下限、指数列可解析、数据截止滞后 ≤30 天、历史 ≥700 天；任一不过即不刷新 `latest/`。
- 输出：`data/external/indeed/latest/sector_growth.json` + `reports/<日期>/{chart_external_sectors.png,chart_external_ranking.png,外部增速对照.md}`。

## 五、Greenhouse / Ashby（来源 4、5）

- 端点：`https://boards-api.greenhouse.io/v1/boards/{company}/jobs?content=true`、`https://api.ashbyhq.com/posting-api/job-board/{company}`。
- 公司池（18 家，改这里即可扩源）：Neo4j、Databricks、Elastic、Scale AI、Vectara、OpenAI、Cohere、LangChain、LlamaIndex、Weaviate、Pinecone、Zilliz/Milvus、Turbopuffer、Dust、Unstructured、Writer、Sierra、Harvey。
- 检索词（12 个）：GraphRAG、NaiveRAG、LLMWiki、Ontology、Knowledge Graph、RAG、Vector DB、Semantic Layer、Cypher、Neo4j、LangChain、LlamaIndex；核心词与上位词分层展示。
- 技能正则（26 条）与职能分类规则在 `config/external_ats.json`，避免 `go`/`java`/`agent` 之类宽词误命中。
- 闸门：可用公司 ≥12 家、岗位总数 ≥1500、每家 ≥1 个岗位。
- 落盘：`data/external/ats/latest/{jobs_index.json,hits_detail.json,meta.json}`；原始 JSON 体积大已 gitignore，仅 `meta.json` 入库。
- 输出：`reports/<日期>/{chart_ats_skills.png,chart_ats_companies.png,chart_ats_roles.png,GraphRAG与Ontology岗位.md}`。

## 六、国内大厂官网（来源 8）

- 已接入 4 家：腾讯、网易、美团、字节跳动；端点与字段映射在 `config/cn_company_boards.json` 的 `sources[]`，新增公司只加一条。
- 关键词 22 个，覆盖 AI 基础 / Agent / RAG / 多模态 / 具身智能 / 移动端 / 跨端 / 前后端 / 数据 / 算法 / 测试 / DevOps / 安全 / FDE。
- 每家每词取第 1 页（默认 8–10 条）：**广度优先，不追求总量**，单轮约 80 次请求、耗时 6–8 分钟。
- 串行、间隔 5s（`config/cn_company_boards.json` 的 `fetch.interval_seconds`）。
- 闸门：可用来源 ≥3、去重岗位 ≥60、每家 ≥1 条。
- 技能词表：`config/skills_learning.json`（只收可学习项，剔除 JD 套话），分析脚本 `build_learning_map.py`；`build_cn_boards.py` 仍用于「关键词 × 公司」结构视角。
- 重要限制：**四家官网接口都不返回薪资**，薪资仍以 BOSS 快照为准；本文只做岗位量、城市、技能与 JD 长度。
- 落盘 `data/external/cn_boards/latest/{jobs.json,meta.json}`（jobs.json 已 gitignore）。
- 产出：
  - 结构视角：`reports/<日期>/{chart_cn_sources.png,chart_cn_skills.png,国内大厂岗位分析.md}`
  - **学习视角**：`reports/<日期>/{chart_learn_heatmap.png,chart_learn_skills.png,chart_learn_cities.png,该学什么.md}`

## 六·补、公司官网全量快照专题（快手 / 百度）

与来源 8 的「关键词 × 广度」不同，专题快照按渠道翻完全部分页，列表接口即保留完整 JD 正文，产出独立报告页 + 双栏 JD 索引（发布规则同第七节）。

### 快手（2026-12-22 快照）

- 渠道：社招 `data/kuaishou-social/checkpoint.json`（714 条）、校招 `data/kuaishou-campus/checkpoint.json`；浏览器串行翻页 + 逐条开详情，断点字段 `next{page,row}`、`coverage`。
- 构建：`python3 scripts/build_kuaishou_report.py` → `reports/2026-12-22/快手招聘专题.html`；`python3 scripts/build_kuaishou_jd.py` → `reports/2026-12-22/kuaishou-jd/`。

### 百度（2026-12-25 快照，ego lite 浏览器）

- 背景：Orca 内置浏览器打开 `talent.baidu.com/jobs/social` 会被百度风控 SDK（`__Weirwood`、wappass `passRefreshTk`）在约 1 秒内跳成 `about:blank`；命令行无会话请求 `getPostListNew` 返回 `{"status":"no-auth"}`。用户安装的 **ego lite**（`ego-browser` v2.3.1，真实 Chromium 指纹、`navigator.webdriver=false`，复用用户已登录 profile）内页面稳定、同源 `page.fetch` 正常。
- 接口：`POST https://talent.baidu.com/httservice/getPostListNew`，**`application/x-www-form-urlencoded`**（发 JSON 报 `Illegal argument : recruitType`）。参数 `recruitType=SOCIAL|GRADUATE|INTERN`、`pageSize` 上限 **20**、`curPage` 从 1 开始、`keyWord=`（空串=全量）、`projectType=`。返回 `data.total`（字符串）与 `data.list[]`；每条已含 `workContent`（职责）、`serviceCondition`（要求）、`postId`(UUID)、`name`（含 J 编号）、`postType/workPlace/workYears/education/bgShortName/recruitNum` 等。详情页路由 `https://talent.baidu.com/jobs/detail/{SOCIAL|GRADUATE|INTERN}/{postId}`。
- 采集：`zsh scripts/run_baidu_collect.sh` 循环调用 `ego-browser nodejs < scripts/fetch_baidu_ego.mjs`；每轮每渠道 5 页（单进程 <60s），请求间隔 3–6s 随机抖动，每页原子落盘 `data/baidu-<social|campus|intern>/checkpoint.json`，按 `postId` 去重。进度 `python3 scripts/baidu_collect_status.py`（全部完成退出 0，风控停止退出 2）。本地批量参数在 `data/baidu-collect-config.json`（已 gitignore）。
- 风控处置：出现 `no-auth`、401/403/412/429、验证码/访问受限等响应时**不重试**，checkpoint 写 `failure.risk=true` 并以退出码 3 停止驱动，交用户在 ego lite 窗口人工确认登录/验证后续采（断点不丢）。不读取、不导出 cookie 或任何凭据。
- 构建：`python3 scripts/build_baidu_report.py` → `reports/2026-12-25/百度招聘专题.html`；`python3 scripts/build_baidu_jd.py` → `reports/2026-12-25/baidu-jd/`（复用 `scripts/bytedance_pages/` 双栏阅读器模板与快手图表/CSS/JS 原语）。
- 原始 checkpoint 体积大，已在 `.gitignore` 忽略；发布的 JD 分片在 `reports/2026-12-25/baidu-jd/data/`，随 Pages 仓库提交。

### 阿里巴巴（2026-12-25 快照，ego lite 浏览器）

- 背景：2026-12-09 裸请求实测 403 是风控；ego 真实浏览器（`navigator.webdriver=false`）下**匿名可采**，无需登录、不涉及凭据。
- 接口：`POST https://<host>/position/search?_csrf=<uuid>`，JSON body `{"channel","language":"zh","batchId","categories":"","deptCodes":[],"circleCodes":[],"key":"","pageIndex":1,"pageSize":50,...}`；**pageSize=50 可用**，返回 `content.totalCount` / `content.datas[]`（每条已含 `description`、`requirement` 全文、`workLocations`、`categories`、`experience`、`degree`、`publishTime`、`positionUrl`）。`_csrf` 不在 cookie/meta，页面加载后出现在 performance 资源 URL（`/user/getUser?_csrf=`）。
- 渠道：社招 `talent.alibaba.com/off-campus/position-list?lang=zh`（3,928 条，79 页）；校招子域 `campus-talent.alibaba.com/campus/position?lang=zh&batchId=...`，`channel="campus_official_site"`——**必须用校招专用 channel，照抄社招 channel 会返回异常大集合**。批次：应届 `100000760001`（440，阿里星同批次不单列）、日常实习 `100000560002`（380）、研究型实习 `100000560001`（226）。合计 **4,974 条 / 约 101 页**。
- 采集：`zsh scripts/run_alibaba_collect.sh` 循环 `ego-browser nodejs < scripts/fetch_alibaba_ego.mjs`；每轮 5 页/渠道、3–6s 抖动、逐页原子落盘 `data/alibaba-<channel>/checkpoint.json`、按 id 去重、每渠道开始前重建页面取 csrf；风控/csrf 失效立即停止（状态脚本退出码 2，驱动退出码 3），交人工确认后续采。本地控制 `data/alibaba-collect-config.json`（已 gitignore）。
- 构建：`python3 scripts/build_alibaba_report.py` → `reports/2026-12-25/阿里巴巴招聘专题.html`；`python3 scripts/build_alibaba_jd.py` → `reports/2026-12-25/alibaba-jd/`（复用双栏阅读器，阿里橙主题 `scripts/alibaba_dashboard.py/.js`）。

### 小米（2026-12-26 快照，ego lite 浏览器）

- 背景：裸 curl 访问 `hr.xiaomi.com` 被 **MiWAF** 直接 403（「您的请求可能对网站造成安全威胁…MiWAF用户支持话题群」），12-09 探测的 `/api/careers/position/list` 路径也是错的（返回 SPA HTML）；ego lite 真实浏览器（CLI 0.6.6 / usage guide v2.3.1，Chromium 160）打开 `https://hr.xiaomi.com/website/opportunities.html` 正常，无需登录。
- 接口：`GET /website/api/agent/searchJobPage?keyword=&cityZhNames=&pageSize=100&pageNum=<n>&type=<1|2|3|4>`，端点与 `PROJECT_TYPE_MAP`（社招 1 / 校招 2 / 实习 3 / 顶尖人才 4）来自官网 `assets/js/jobs.js`。`pageSize` 实测上限 **100**（传 500 也只回 100）；越界页返回 `code=50000000, message="Error occurred while calling elasticsearch"`，必须严格按响应的 `data.pageTotal` 翻页。成功形态 `code===0 && Array.isArray(data.list)`，分页字段 `data.{total,pageTotal,pageNum,pageSize}`。
- 字段：每条已含 `description`（职责全文）、`requirement`（要求全文）、`cityZhNames[]`、`levelOneDeptName`（一级部门）、`publishTime`、`larkJobCode`（A 编号）、`type`（记录自身类型 1/2/3）、`jobPostId/jobId` 与飞书招聘托管详情 URL（`xiaomi.jobs.f.mioffice.cn/index/position/<jobPostId>/detail`），**无需开详情页**；无结构化职位类别/学历/经验字段。
- 渠道规模（2026-12-26）：社招 **1,995**（20 页）、校招 **1,060**（11 页）、实习 **576**（6 页）、顶尖人才 **177**（2 页）；不带 `type` 的 total=**3,631** = 社招+校招+实习。顶尖人才是跨渠道精选子集（160 条校招 type=2 + 17 条实习 type=3），按官网 `id` 全局去重并统一归组后四组为 社招 1,995 / 校招 900 / 实习 559 / 顶尖人才 177，合计仍为 3,631。
- 采集：`zsh scripts/run_xiaomi_collect.sh` 循环 `"$HOME/.local/bin/ego-browser" nodejs < scripts/fetch_xiaomi_ego.mjs`；每轮每渠道最多 5 页、页间 3–6s 随机抖动、逐页原子落盘 `data/xiaomi-<channel>/checkpoint.json`、渠道内按 `id` 去重。进度 `python3 -I scripts/xiaomi_collect_status.py`：全完成退出 0、风控停止 2、进行中 1；驱动遇 2 以退出码 3 停止。本地控制文件 `data/xiaomi-collect-config.json`（`{channels?,maxPagesPerChannel?,maxRunMs?}`，已 gitignore）。命中 401/403/412/429、MiWAF 拦截 HTML 或风控文案时写 `failure.risk=true` 立即停止，不自动重试、不绕过，交用户在 ego 窗口人工确认后续采。
- 构建：`python3 scripts/build_xiaomi_report.py` → `reports/2026-12-26/小米招聘专题.html`（以一级部门为分类轴；学历与工作年限由任职要求正则提取，报告中已标注为文本提取口径）；`python3 scripts/build_xiaomi_jd.py` → `reports/2026-12-26/xiaomi-jd/`（**3,627** 条完整 JD、37 个分片；4 条社招 JD 的 `requirement` 为空被阅读器跳过，报告计数仍保留）。复用双栏阅读器模板，小米橙主题在 `scripts/xiaomi_dashboard.py` / `xiaomi_dashboard.js`。

### 月之暗面 / MiniMax（2026-12-26 快照，Moka 与飞书招聘门户）

两家 AI 初创官网都是 SPA，12-09 探测只拿到外壳；2026-12-26 用 ego lite 侦察确认分别托管在 **Moka** 与**飞书招聘**，且两个平台的列表接口都不能用裸请求直接复用，统一改用「CDP 预置 JSON.parse 钩子 + 分页 URL」采集（`scripts/fetch_cn_ats_ego.mjs`，平台由驱动在源码前注入 `globalThis.ATS_PLATFORM`，因为 ego node 不透传环境变量/脚本参数）。

- **月之暗面 Moonshot（Kimi）→ Moka**：招聘入口 `https://careers.kimi.com/` 的「加入我们」指向 `https://app.mokahr.com/apply/moonshot/148506#/jobs`（页面标题「Kimi社会招聘」，但一板含全职/实习等性质，2026-12-26 在岗 **113** 条全部为全职）。列表接口 `POST /api/outer/ats-apply/website/jobs/v2` 响应体加密（`{data: 密文, necromancer}`，前端解密后 `JSON.parse`）；钩子匹配 `data.jobStats + data.jobs`。分页 `#/jobs?page=<n>`，pageSize=30（4 页）。每条含 `jobDescription`（HTML 全文，职责要求合并）、`zhineng.name`（职能类，如 技术类/Technical、产品类/Product）、`commitment`、`locations[{provinceName,cityName,country}]`、`prior`（急招）、`publishedAt`；详情 URL 为 `#/job/<uuid>`。
- **MiniMax → 飞书招聘双门户**：`https://www.minimax.cn/careers` 的按钮分别指向校招 storefront `https://vrfi1sk8a0.jobs.feishu.cn/379481/`（2027 校招/2028 实习/日常实习/Top Talent，**119** 条，`recruit_type.parent=校招`，commitment 实习 82/正式 37）与社招门户 `https://vrfi1sk8a0.jobs.feishu.cn/index/`（**208** 条，`parent=社招`，全职 194/实习 8/外包 4/顾问 2）；两门户 id **零重叠**，合计 **327**。列表接口 `GET /api/v1/search/job/posts?...&current=<n>&limit=10&portal_type=6&_signature=<webmssdk 签名>`：裸 fetch（含原样复用签名）会回退成「字节跳动猎头平台」HTML，不逆向签名；钩子匹配 `data.job_post_list`，用 `?current=<n>` 直接翻页（社招 21 页、校招 12 页）。列表项的 `description`/`requirement` 即完整纯文本 JD（已与详情接口 `data.job_post_detail` 比对长度一致）；另有 `city_list`、`recruit_type{name,parent.name}`、`tag_list[{name:紧急/高优}]`、毫秒 `publish_time`；**列表不返回职位类别**（`job_function/job_category/job_subject` 多为 null 或招聘项目本地化对象），报告的职位族由标题规则归纳（`build_ai_startup_reports.py` 的 `FAMILY_RULES`），与官网筛选大类对齐。
- 采集：`zsh scripts/run_cn_ats_collect.sh moka` 与 `... feishu`（顺序执行即可，各自独立任务空间 `moka-<board>-collect` / `feishu-<board>-collect`；每轮每板最多 4 页、页间 3–6s 抖动、逐页原子落盘 `data/<platform>-<board>/checkpoint.json`、按 id 去重）；进度 `python3 -I scripts/cn_ats_collect_status.py [moka|feishu]`（0 完成 / 1 进行中 / 2 风控；驱动风控退出 3）。本地控制 `data/<platform>-collect-config.json`（已 gitignore）。
- 构建（两家共用一个构建器 + 通用图表脚本 `scripts/ai_startup_dashboard.js`，主题色走 CSS 变量）：
  - `python3 scripts/build_ai_startup_reports.py moonshot` → `reports/2026-12-26/月之暗面招聘专题.html` + `reports/2026-12-26/moonshot-jd/`（**113** 条、2 分片）。
  - `python3 scripts/build_ai_startup_reports.py minimax` → `reports/2026-12-26/MiniMax招聘专题.html` + `reports/2026-12-26/minimax-jd/`（**326** 条、4 分片；1 条社招 Legal 实习缺正文跳过，报告计数仍为 327）。
  - `python3 scripts/build_ai_startup_reports.py all` 一次构建两家；`--allow-partial` 允许未采完时出部分报告。

### 京东（2026-12-26 快照，ego lite 浏览器）

- 背景：12-09 裸请求 `zhaopin.jd.com/api/job/list` 返回 `{"error":"NotLogin"}` 被归类为「需登录，不接」，但那是错误路径；真实接口是 `POST /web/job/job_list`（form-urlencoded），ego lite 浏览器页面上下文内匿名可用，无需登录。
- **两个不同源接口**（社招与校招/实习不在同一域，采集器需先导航到正确 origin 再同源 fetch）：
  - 社招 `POST https://zhaopin.jd.com/web/job/job_list`：body `pageIndex=N&pageSize=100&workCityJson=[]&jobTypeJson=[]&jobSearch=&depTypeJson=[]`，响应**纯 JSON 数组**（无 total 包裹），每条含 `workContent`（职责全文）+ `qualification`（要求全文）、`positionName`、`positionDeptName`（京东物流/京东健康等）、`jobType`（运营类/研发类等）、`workCity`（省级）、`reqNumber`（JDZP 编号）、`publishTime`。pageSize 上限 **100**，约 **11 页 / 1,072 条**（探针标称 1,079，实际分页返回 1,072，7 条页间重复已去重）。越界页返回末页而非空，按返回条数 < pageSize 判断结束。
  - 校招/实习/TGT `POST https://campus.jd.com/api/wx/position/page?type=<present|talent|internship>`：JSON body **必须含 `parameter` 包裹层**（`{pageSize, pageIndex, parameter:{positionName:"",planIdList:[],...}}`），否则 400/415。响应 `{success, body:{totalNumber, items[]}}`，items 含 `workContent`+`qualification` 完整正文、`education`/`workYears` 结构化字段、`jobDirection`、`planName`。pageSize 上限 **40**（50 截断）。**注意：`totalNumber` 与实际分页返回数不一致**（present 标称 91 实际返回 51；talent 标称 117 实际 77；internship 标称 102 实际 62），以分页实际返回为准。
  - 项目类型来自 `GET /api/wx/position/getProjectList`：`talent`（TGT 顶尖青年技术天才计划）、`present`（应届生：JDS 新星/TET 管理培训生/新锐之星）、`internship`（实习生）。
- 采集：`zsh scripts/run_jd_collect.sh` 循环 `ego-browser nodejs < scripts/fetch_jd_ego.mjs`；每轮每渠道最多 5 页、页间 3–6s 抖动、逐页原子落盘 `data/jd-<channel>/checkpoint.json`、按 id 去重（社招 positionId 与校招 publishId 命名空间不同，预期零重叠）。进度 `python3 -I scripts/jd_collect_status.py`：全完成 0、风控 2、进行中 1；驱动风控退出 3。本地控制 `data/jd-collect-config.json`（已 gitignore）。
- 构建：`python3 scripts/build_jd_report.py` → `reports/2026-12-26/京东招聘专题.html` + `reports/2026-12-26/jd-jd/`（**1,262** 条完整 JD、13 个分片；社招 1,072 / 应届生 51 / TGT 77 / 实习 62）。复用双栏阅读器模板，京东红主题在 `ai_startup_dashboard.js`（CSS 变量驱动）。

### 拼多多（2026-12-26 快照，ego lite 浏览器）

- 背景：12-09 探测 `careers.pinduoduo.com/api/careers/api/position/list` 返回 403（error_code 40003），但真实招聘站在 **careers.pddglobalhr.com**（不同域名），ego lite 浏览器内匿名可用。仅校招渠道（2027 届），**无社招**（所有 social 端点返回 40003 需签名，不接）。
- **两阶段采集**（列表 + 详情补全）：
  - 列表 `POST /api/careers/api/recruit/position/list` body `{page, size:10}`：响应 `{success, result:{list[], total:"35"}}`；size 固定返回 10（传 50/100/200 也回 10）；列表项含 `jobDuty`（职责全文）但 **`serveRequirement` 为空**。
  - 详情 `POST /api/careers/api/recruit/position/detail` body `{id, t:null}`：响应含 `serveRequirement`（要求全文）+ `jobDuty` + `bonus`（加分项）+ `shareUrl`。逐条补全，共 35 次。
  - 合计约 4 页列表 + 35 次详情 = 39 次请求，全部同源匿名 fetch，一轮完成。
- 规模：**35** 条（管培生 20 / 研发专场 7 / 仓储类管培生 4 / 区域业务管培生 4），全部 2027 届，上海 23 条最集中，5 条标注「紧缺」。
- 采集：`zsh scripts/run_pdd_collect.sh` 循环 `ego-browser nodejs < scripts/fetch_pdd_ego.mjs`；页间 3–6s 抖动、逐页原子落盘 `data/pdd-campus/checkpoint.json`。进度 `python3 -I scripts/pdd_collect_status.py`：完成 0、风控 2、进行中 1。本地控制 `data/pdd-collect-config.json`（已 gitignore）。
- 构建：`python3 scripts/build_pdd_report.py` → `reports/2026-12-26/拼多多校招专题.html` + `reports/2026-12-26/pdd-jd/`（**35** 条、1 分片）。复用双栏阅读器模板。

### 腾讯 / 网易 / 美团（2026-12-26 快照，ego lite 浏览器）

三家均为 12-09 已验证的公开 JSON API，ego lite 浏览器页面上下文内同源 fetch 匿名可用，无签名/加密/WAF。共用一个采集器 `fetch_cn_public_ego.mjs` + 配置 `config/cn_public_boards.json`，分页参数名各不相同（已实测修正）：

| 公司 | 接口 | 方法 | 分页参数 | pageSize | 总数 | JD 字段 |
|---|---|---|---|---|---|---|
| 腾讯 | `/tencentcareer/api/post/Query` | GET | `pageIndex`（query 参数） | ≤100 | **1,899** | `Responsibility`（职责+要求合并） |
| 网易 | `/api/hr163/position/queryPage` | POST | **`currentPage`**（不是 pageNum/page） | ≤200 | **2,396** | `requirement`（要求）+ `description`（职责） |
| 美团 | `/api/official/job/getJobList` | POST | **`page:{pageNo,pageSize}`**（嵌套对象）+ **`keywords`**（不是 keyword） | ≤100 | **3,413** | `jobDuty`（职责）+ `jobRequirement`（要求） |

- **分页踩坑记录**：网易 `pageNum`/`page` 参数被忽略（12 页全返回同一批），正确参数是 `currentPage`；美团扁平 `pageNo`/`keyword` 参数被忽略（始终返回第 1 条），正确格式是 `page:{pageNo,pageSize}` 嵌套对象 + `keywords` 字段。两家均通过 CDP 钩子捕获页面自身请求确认正确格式后修复重采。
- 美团 `department` 字段是数组（可能为空），构建器已做类型兼容；部分网易记录无 `beeUrl`，阅读器回退到职位列表页链接。
- 采集：`zsh scripts/run_cn_public_collect.sh` 循环 `ego-browser nodejs < scripts/fetch_cn_public_ego.mjs`；每轮每板最多 5 页、页间 3–6s 抖动。进度 `python3 -I scripts/cn_public_collect_status.py`。本地控制 `data/cn-public-collect-config.json`（已 gitignore）。
- 构建：`python3 scripts/build_cn_public_reports.py all` → 三个专题 + 三个阅读器（腾讯蓝 / 网易红 / 美团黄主题）。

### 跨公司全景分析（2026-12-26）

- 汇总 8 家公司全部 checkpoint（小米/腾讯/网易/美团/京东/月之暗面/MiniMax/拼多多），去重后 **13,252** 条 JD。
- 分析维度：公司 JD 分布、技能族热力图、核心技能跨公司对比、AI/Agent 深度分析、移动端→AI 转型缺口（含需要补的 AI 技能清单）、城市/学历门槛、学习优先级建议。
- 构建：`python3 scripts/build_landscape_report.py` → `reports/2026-12-26/全景分析.html`。

### 岗位方向 × 技能需求分析（2026-12-26）

- 汇总 8 家公司全部 checkpoint，按标题+正文关键词归入 15 个统一方向（算法/AI/大模型、后端、前端/移动端、测试、数据、产品、设计、运营、市场、销售、职能、游戏、硬件、汽车、其他）。
- 分析结构：全局方向分布饼图 → 各公司方向热力图 → **每个方向展开**（公司分布 + TOP 技能条形图 + 技能跨公司热力图 + 代表岗位表）→ 转型窗口与需要补的 AI 技能。
- 核心发现：算法/AI/大模型以 34.5%（4,567 条）居首；转型窗口 = 移动端 ∩ AI 岗位。
- 构建：`python3 scripts/build_direction_report.py` → `reports/2026-12-26/岗位方向分析.html`。

## 七、报告发布规则（GitHub Pages）

**硬规则：任何分析报告产出后，只要能发布就必须发布到 Pages，不允许只留在本地。**

- 所有分析在 GitHub Pages 首页按主题或期次平铺，分析入口直接打开报告。专题内的技能、城市、趋势等图表与结论在报告正文连续展示。
- 只有完整 JD 等大批量明细使用二级页面，从对应分析页进入。JD 页面在桌面端左栏放可搜索、可筛选的职位索引，右栏放所选职位的完整原文和官网链接。窄屏上下排列，保留返回索引入口。
- 每条 JD 都提供稳定的独立链接。发布前核对职位键唯一性、索引与原文对应关系，并保留原文段落和官网来源链接。

-站点：https://adrianandroid.github.io/boss-analysis/（仓库 `main` 分支根目录，push 后约 60s 构建）

每次报告的标准动作：

1. `python3 scripts/build_md_html.py "reports/<日期>/<报告>.md"` —— 转自包含 HTML（图片走同目录相对路径）。
2. 在根目录 `index.html` 的对应期次卡片里加一条入口链接，文案写清报告主题。
3. `git add -A && git commit -m "feat(report): <主题>" && git push origin main`。
4. 发布后校验：报告页与它引用的每个 `.png` 都要 `curl -o /dev/null -w "%{http_code}"` 返回 200。

一键执行（转换 → 检查入口链接 → 提交 → 推送 → 打印地址）：

```bash
python3 scripts/publish_reports.py                    # 最新一期全部报告
python3 scripts/publish_reports.py --date 2026-12-07  # 指定期次
python3 scripts/publish_reports.py --no-push          # 只本地转换 + 提交
```

细则：

- 报告必须有 `.md` 与 `.html` 两份，只提交 `.md` 视为未发布。
- `index.html` 未挂入口的报告 = 用户看不到，等同于没发布；脚本会报 `missing entry`。
- 原始抓取数据（`data/external/**/*.json|*.csv`、`data/auth/`）一律不入库，只提交派生图表与报告。
- 新报告页命名沿用中文主题名，与同目录既有页面风格一致。

## 八、新增来源接入清单

1. 在 `config/` 建 `<源名>.json`：端点/字段路径、关键词与技能正则、质量闸门、输出文件名。
2. 写 `scripts/fetch_<源名>.py`：串行 + 间隔、逐文件过闸门、`<抓取日>/` 与 `latest/` 双写、`--force`、当日幂等。
3. 写 `scripts/build_<源名>.py`：算指标 → 出图（matplotlib，字体走 Hiragino Sans GB）→ 渲染 Markdown。
4. `python3 scripts/build_md_html.py <md>` 转自包含 HTML，并在 `index.html` 加一条入口链接。
5. 本文件第二节总表加一行；`README.md` 快速开始加对应命令。
6. 按第六节发布规则把报告页推到 Pages。
6. 体积大的原始数据加进 `.gitignore`，只提交 `meta.json` 与派生图表。
