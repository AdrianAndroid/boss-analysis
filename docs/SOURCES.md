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
| 百度 | `talent.baidu.com/httservice/getPostListNew` | 200 但 `{"status":"no-auth"}` | 需客户端签名，不接 |
| 阿里巴巴 | `talent.alibaba.com/position/search` | 403 Forbidden | 风控，不接 |
| 拼多多 | `careers.pinduoduo.com/api/careers/api/position/list` | 403（error_code 40003） | 需签名，不接 |
| 京东 | `zhaopin.jd.com/api/job/list` | 404 `{"error":"NotLogin"}` | 需登录，不接 |
| 快手 | `zhaopin.kuaishou.cn/recruit/e/api/v1/job/list` | 400 `{"code":1,"message":"fail"}` | 参数/签名不明，暂不接 |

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
