# BOSS 岗位分析

> 数据来源、复抓命令、风控红线与**报告发布规则**集中在 **[docs/SOURCES.md](docs/SOURCES.md)**。
> 线上看板：**https://adrianandroid.github.io/boss-analysis/**（新增报告一律发布到这里，见 SOURCES.md 第六节）。

采集 BOSS 直聘「推荐 / 鸿蒙开发 / Android」等 tab，以及「AI/大模型/Agent」「FDE 前置部署工程师」等关键词检索组下的岗位 JD，拆解技能、统计热门关键词、输出带表格与趋势的分析结论，并为后续"技能 → 学习教程"沉淀映射结构。

## 目录

```
boss-analysis/
├── README.md               # 本文件
├── docs/
│   ├── SOURCES.md          # 全部数据来源一张表 + 复抓命令（先看这个）
│   ├── SPEC.md             # 口径规范（身份键、去重、采集红线、schema）
│   ├── PLAN.md             # 工作计划与阶段进度
│   ├── JD分析报告.md        # 首期 JD 分析产出
│   └── ai_fde_research.md  # AI/FDE 检索采集调研（URL 规则、召回、噪声、接入点）
├── config/
│   ├── tabs.json           # 目标 tab、城市、采集上限、限速参数
│   ├── search_groups.json  # AI/FDE 关键词检索组与过滤规则
│   ├── external_trends.json # 外部增速数据源规则（Indeed 指数口径/板块/闸门）
│   ├── external_ats.json    # ATS 数据源规则（公司池/关键词/技能词/职能规则/闸门）
│   ├── trend_growth.json    # 外部公开增速（报告口径，人工维护）
│   └── skills_dict.json     # 技能/关键词词典
├── scripts/
│   ├── detail_store.py      # 详情落盘 / 断点队列 / job_key 生成
│   ├── clean.py              # 清洗结构化、单批去重、校验指标
│   ├── build_report.py       # 技能/关键词统计与 Markdown 报告生成
│   ├── build_curriculum.py   # 技能→教程映射清单生成
│   ├── make_charts.py        # 增速对比图与存量结构图生成
│   ├── make_trend_lines.py   # 跨期岗位数量/占比折线图生成
│   ├── fetch_indeed_trends.py  # 抓取 Indeed Hiring Lab 岗位指数（外部增速锚点）
│   ├── build_external_trends.py # 外部指数算同比/环比、出图、生成对照页
│   ├── fetch_ats_jobs.py     # 抓取公司自有招聘板（Greenhouse/Ashby）岗位
│   ├── build_ats_report.py   # ATS 岗位的技能/公司/职能分析与出图
│   ├── fetch_cn_boards.py    # 抓取国内大厂官网岗位（腾讯/网易/美团/字节）
│   ├── build_cn_boards.py    # 国内大厂岗位分析（关键词/城市/技能）+ 出图
│   ├── build_learning_map.py # 反推「该学什么」：技能优先级/方向画像/城市差异/转型缺口
│   ├── probe_cn_sources.py   # 国内招聘来源可用性探测（每家一次，只读）
│   ├── publish_reports.py    # 一键发布本期报告到 Pages（转 html/提交/推送/校验）
│   ├── analyze.py            # 旧版词频统计（兼容保留）
│   ├── collect.mjs          # Playwright 本地复采骨架（规划项，未启用）
│   └── lib/                  # Playwright 骨架复用的配置/身份键/存储模块
├── data/
│   ├── raw/<日期>/
│   │   ├── lists/<来源>.json   # 按来源（tab/检索组）的列表快照
│   │   ├── list_merged.json    # 合并去重索引（详情待采队列）
│   │   ├── jobs_detail.json   # 全量详情底稿（归属见 tabs/groups）
│   │   └── companies.json      # 公司主页缓存
│   ├── auth/                    # 采集登录态（gitignore，禁止入库）
│   ├── external/indeed/        # 外部指数原始 CSV（gitignore，靠 fetch 脚本复抓）
│   │   ├── <抓取日期>/          # 当次抓取的 CSV + meta.json（sha256/行数/截止日）
│   │   └── latest/             # 最近一次通过质量闸门的数据 + sector_growth.json
│   └── processed/<日期>/
│       ├── jobs_clean.json/.csv       # 全量清洗明细
│       └── by_source/<来源>.json/.csv  # 按来源导出的视图
├── reports/<日期>/          # 每期分析报告（analysis.json + Markdown + 图表）
├── curriculum/              # 教程映射设计（schema + 待学清单）
└── progress/checkpoint.json # 断点续采进度记录
```

## 快速开始

```bash
# 1) 清洗去重：raw 底稿 -> processed 明细（含校验指标）
python3 scripts/clean.py

# 2) 技能/关键词分析 + 生成 Markdown 报告
python3 scripts/build_report.py

# 3) 生成增速对比图与存量结构图
python3 scripts/make_charts.py

# 4) 生成技能→教程映射清单（不写教程正文）
python3 scripts/build_curriculum.py

# 5) 生成本地可打开的岗位技能可视化看板（单文件 HTML，数据内联）
python3 scripts/build_dashboard.py

# 6) 生成跨期趋势折线图（数量走势 + 占比走势）
python3 scripts/make_trend_lines.py

# 7) 抓取外部增速锚点（Indeed Hiring Lab 岗位指数，含质量闸门）
python3 scripts/fetch_indeed_trends.py

# 8) 外部指数算同比/环比 + 出图 + 生成对照页
python3 scripts/build_external_trends.py

# 9) 抓取公司自有招聘板岗位（Greenhouse / Ashby，无需登录）
python3 scripts/fetch_ats_jobs.py

# 10) ATS 岗位按关键词/技能/公司/职能分析并出图
python3 scripts/build_ats_report.py

# 11) 抓取国内大厂官网岗位（腾讯/网易/美团/字节，无需登录）
python3 scripts/fetch_cn_boards.py

# 12) 国内大厂岗位分析（关键词 × 公司 × 城市 × 技能）
python3 scripts/build_cn_boards.py

# 12b) 反推「该学什么」：技能优先级 + 方向画像 + 城市差异 + 移动端→AI 缺口
python3 scripts/build_learning_map.py

# 13) 发布本期全部报告页到 GitHub Pages（转换 html → 提交 → 推送 → 校验）
python3 scripts/publish_reports.py
```

## 外部数据源

| 数据源 | 指标 | 频率 | 规则文件 | 落盘 |
|---|---|---|---|---|
| [Indeed Hiring Lab](https://github.com/hiring-lab/job_postings_tracker) | 岗位发布指数（2020-02-01=100，季节性调整） | 日频、仓库周更 | `config/external_trends.json` | `data/external/indeed/latest/` |
| [Greenhouse](https://boards-api.greenhouse.io) / [Ashby](https://api.ashbyhq.com) | 公司自有招聘板岗位与 JD 正文 | 实时拉取 | `config/external_ats.json` | `data/external/ats/latest/` |
| 腾讯 / 网易 / 美团 / 字节 招聘官网 | 国内大厂岗位与 JD 正文（无薪资） | 实时拉取 | `config/cn_company_boards.json` | `data/external/cn_boards/latest/` |

- 口径与闸门全部写在 `config/external_trends.json`：数据源 URL/分支、板块映射与中文名、增速窗口（30/91/365 天）、质量闸门（体积/行数/滞后天数/非数字行）。
- 同比按指数水平值计算：`(100+index_now)/(100+index_ref)-1`，不能直接相减指数。
- 原始 CSV 体积较大且可从官方仓库复现，已 gitignore；只提交 `meta.json` 与派生 `sector_growth.json`。
- 该指数是美国市场口径，仅作方向与量级参照，不能替代本地环比（本地仍需同口径多期快照）。
- ATS 源为公司官方招聘板公开接口（18 家 AI/数据/图数据库公司），无登录与验证码，串行 0.4s、全量约 60s；`jobs_index.json` / `hits_detail.json` 体积大已 gitignore，只需 `meta.json` 与派生图表入库，复抓命令见上。

> 本期采集走内置浏览器（已登录、免扫码、断点续采）；`collect.mjs` 为后续脱离内置浏览器的周期复采骨架，首次运行需人工扫码，其登录态目录 `auth/` 已被 gitignore。

## 数据口径（摘要，详见 `docs/SPEC.md`）

- **身份键 `job_key`**：优先岗位编号；缺失时用「公司 + 标题 + 地点 + 经验」归一化哈希。
- **去重**：单批内按 `job_key` 去重；跨期全量保留，不做物理合并；同一岗位不同时间重发不算重复。
- **跨期状态**：持续在招 / 新发布 / 重新发布 / 已下架，分析层标注。

## 风控与合规

- 采集限速（间隔 ≥1.5s，带随机抖动），不并发刷量；遇风控/验证页即停，交人工处理。
- 不读取、不导出 cookie、token、登录态；`auth/` 等目录已在 `.gitignore`，禁止入库。
- 采集内容仅用于个人岗位分析，不二次公开传播。

## 周期迭代

每期数据独立存 `data/raw/<日期>/` 与 `reports/<日期>/`，历史不覆盖；第二期起可做跨期环比（上升/衰退/新词）。
