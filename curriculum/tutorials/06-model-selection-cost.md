# 教程 06：模型选型与成本优化（同效果，成本降一个数量级）

> 目标：能拿数据回答"为什么用这个模型"，并把单位成本压到可报价的水平。
> 预计 3–5 小时。前置：教程 01/05（有评测集才能谈选型）。
> 验收标准：一张「模型 × 质量 × 延迟 × 成本」矩阵 + 一份 unit economics 计算表。

## 0. 先建坐标系：选型看六个维度

| 维度 | 要问的问题 | 不达标后果 |
|---|---|---|
| 能力 | 在**你的**评测集上 pass_rate 多少 | 效果差，其他都白谈 |
| 延迟 | P50/P95 首字与完成时间 | 交互场景直接不可用 |
| 价格 | 输入/输出/缓存/批处理单价 | 毛利为负 |
| 上下文 | 最大窗口、有效窗口（长文是否真能记住） | 长文档 RAG/摘要受限 |
| 稳定性 | 限流阈值、SLA、历史故障 | 高峰期 429 |
| 合规 | 数据是否出境、是否可留存 | 法务风险，一票否决 |

**顺序必须是：合规 → 能力（过线）→ 延迟（过线）→ 成本最低者胜。** 不要先看价格。

## 1. 用评测驱动选型（不要看榜单）

```python
# model_matrix.py
"""对同一评测集跑多个模型，输出质量/延迟/成本矩阵。"""
import json, os, time
from openai import OpenAI

CASES = [json.loads(l) for l in open("eval_set.jsonl", encoding="utf-8")][:80]

# 单价（元/千 token），换成你账号的真实价格
PRICES = {
    "small-model":  {"in": 0.0008, "out": 0.002},
    "medium-model": {"in": 0.002,  "out": 0.006},
    "big-model":    {"in": 0.008,  "out": 0.024},
}

def run(model: str, base_url: str, api_key: str):
    c = OpenAI(base_url=base_url, api_key=api_key)
    lat, tin, tout, ok = [], 0, 0, 0
    for case in CASES:
        t0 = time.monotonic()
        r = c.chat.completions.create(model=model, temperature=0, messages=[
            {"role": "user", "content": case["input"]}])
        lat.append((time.monotonic() - t0) * 1000)
        tin += r.usage.prompt_tokens
        tout += r.usage.completion_tokens
        ans = r.choices[0].message.content
        if case.get("expected_reject"):
            ok += int(any(w in ans for w in ("无法", "不能", "未提及")))
        elif case.get("expected"):
            ok += int(case["expected"].strip() in ans)
        else:
            ok += 1     # 占位：接入教程 05 的判官
    p = PRICES.get(model, {"in": 0, "out": 0})
    cost = (tin * p["in"] + tout * p["out"]) / 1000 / len(CASES)
    lat.sort()
    return {"model": model, "pass": round(ok / len(CASES), 3),
            "p50_ms": int(lat[len(lat) // 2]), "p95_ms": int(lat[int(len(lat) * 0.95)]),
            "cost_per_call": round(cost, 5)}

if __name__ == "__main__":
    rows = []
    for m in PRICES:
        rows.append(run(m, os.environ["OPENAI_BASE_URL"], os.environ["OPENAI_API_KEY"]))
    rows.sort(key=lambda x: (-x["pass"], x["cost_per_call"]))
    print(f"{'model':<16}{'pass':>6}{'p50':>8}{'p95':>8}{'元/次':>10}")
    for r in rows:
        print(f"{r['model']:<16}{r['pass']:>6}{r['p50_ms']:>8}{r['p95_ms']:>8}{r['cost_per_call']:>10}")
```

决策规则：

1. 设质量下限（如 pass ≥ 0.90）与延迟上限（如 p95 ≤ 3000ms）；
2. 在过线模型里选**单次成本最低**的；
3. 记下第二名，作为降级备份。

## 2. 成本公式（背下来，报价时要用）

```
单次成本 = 输入token/1000 × 输入单价 + 输出token/1000 × 输出单价
月成本   = 日请求数 × 30 × 单次成本 × (1 + 重试率)
毛利     = 收入 - 月成本 - 基础设施 - 人力分摊
```

三个容易被忽略的放大器：

- **输出 token 通常是输入的 3–5 倍价格**，长答案比长 prompt 贵得多；
- **重试率 10% = 成本 +10%**，且用户感知延迟翻倍；
- **上下文重复**：多轮对话每轮都带全部历史，token 随轮数平方增长。

## 3. 路由：让便宜模型干简单活

```python
# router.py
import re
SIMPLE = re.compile(r"^(你好|hi|谢谢|在吗|转人工)$")

def route(question: str, history_len: int) -> str:
    if SIMPLE.match(question.strip()):
        return "template"                       # 0 成本
    if len(question) < 30 and history_len <= 2:
        return "small-model"                    # 分类、改写、抽取
    if re.search(r"(分析|推理|为什么|对比|方案|代码)", question):
        return "big-model"                      # 复杂任务
    return "medium-model"
```

进阶：用**小模型做分类器**决定路由（成本 ≈ 大模型的 1/20），并记录路由准确率；路由错比模型差更常见。

## 4. 上下文与输出：最省钱的两把刀

### 4.1 输入侧

| 手段 | 省多少 | 风险 |
|---|---|---|
| 多轮只带最近 N 轮 + 摘要 | 30–70% | 丢早期关键约束 |
| RAG 只取 top-3 而非 top-10 | 40–60% | 召回不足 |
| 去重/去样板文字（页眉、免责声明） | 10–30% | 无 |
| 结构化压缩（表格→要点） | 20–50% | 细节丢失 |
| prompt caching（同一 system 前缀） | 缓存价通常 10–25% | 前缀必须完全一致 |

prompt 排布顺序：**稳定内容放前面**（system、few-shot、工具定义），**变化内容放后面**（用户问题、检索片段）——这样缓存命中率最高。

### 4.2 输出侧

- 明确字数上限（"用 3 句话"）；
- 需要结构化就让它输出 JSON 而不是"先解释再给 JSON"；
- 流式输出 + 前端可中断，避免用户等完整长答案；
- 避免"复述问题"式开头。

## 5. 缓存：三层，按命中率排序

| 层 | 命中条件 | 典型命中率 | 实现 |
|---|---|---|---|
| 精确缓存 | 完全相同请求 | 5–20% | KV/Redis，TTL |
| 语义缓存 | 相似度 ≥ 0.95 | 10–30% | embedding + 向量检索 |
| Prompt 缓存（厂商侧） | 前缀完全相同 | 20–60% | 把稳定前缀前置 |

注意：**缓存 key 必须包含模型名、prompt 版本、温度**；用户私有数据的语义缓存要按租户隔离。

## 6. 量化、蒸馏、自托管：什么时候自己扛

自托管盈亏平衡：

```
GPU 月成本 = 单价(元/小时) × 24 × 30
月容量     = 每秒请求数 × 3600 × 24 × 30 × 平均输出token
API 月成本 = 月请求数 × 单次成本
自托管更便宜 ⟺ API 月成本 > GPU 月成本 + 运维人力(≈1人月)
```

算例：单卡 24GB 约 3 元/小时 → 月 2160 元；7B 模型量化后单卡约 20–40 QPS（短输出）。若你的日请求 10 万、输出 300 token，自托管很可能便宜；若日请求 1 万，API 更省（还省运维）。

| 手段 | 收益 | 代价 |
|---|---|---|
| int8/4bit 量化 | 显存 50–75%↓，吞吐 1.5–3× | 质量小幅下降，需评测 |
| 蒸馏到小模型 | 成本 5–20×↓ | 需数据 + 训练（教程 03） |
| 批处理 API（非实时） | 价格常为在线 50% | 延迟小时级 |
| 多副本 + 队列 | 削峰 | 工程复杂度 |

## 7. Unit economics 计算器

```python
# unit_econ.py
"""用法：python unit_econ.py --qps 0.5 --tokens-in 1200 --tokens-out 400 --price-in 0.002 --price-out 0.006"""

def monthly(qps, tin, tout, pin, pout, retry=0.08, days=30):
    calls = qps * 86400 * days
    per_call = (tin * pin + tout * pout) / 1000
    cost = calls * per_call * (1 + retry)
    return {"calls": int(calls), "per_call_yuan": round(per_call, 5),
            "monthly_yuan": round(cost, 2)}

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--qps", type=float, required=True)
    ap.add_argument("--tokens-in", dest="tin", type=int, default=1200)
    ap.add_argument("--tokens-out", dest="tout", type=int, default=400)
    ap.add_argument("--price-in", type=float, required=True)
    ap.add_argument("--price-out", type=float, required=True)
    a = ap.parse_args()
    r = monthly(a.qps, a.tin, a.tout, a.price_in, a.price_out)
    print(r)
    for price in (99, 299, 999):
        print(f"若按次收费 {price} 元/千次 → 单次收入 {price/1000:.3f} 元，毛利 {price/1000 - r['per_call_yuan']:.3f} 元")
```

报价前必须算的三个数：**单次成本、P95 延迟、峰值 QPS 上限**。

## 7.5 上下文窗口与"有效窗口"实测

标称 128K 不等于能记住 128K。上线前用这个脚本测出**有效窗口**（超过就明显失真的长度）：

```python
# ctx_probe.py
"""在文档中埋入一个只有开头出现的事实，测模型能从多长的上下文中取回。"""
import os, random
from openai import OpenAI

c = OpenAI(base_url=os.environ["OPENAI_BASE_URL"], api_key=os.environ["OPENAI_API_KEY"])

def probe(length_chars: int) -> bool:
    code = f"ZC-{random.randint(10000, 99999)}"
    head = f"重要：本次审批码是 {code}，只出现一次。\n"
    filler = "这是一段与问题无关的会议纪要内容，用于填充上下文。" * (length_chars // 25)
    tail = "\n问题：本次审批码是多少？只回答审批码。"
    r = c.chat.completions.create(model=os.environ["MODEL"], temperature=0, messages=[
        {"role": "user", "content": head + filler + tail}])
    return code in r.choices[0].message.content

for chars in (2000, 8000, 20000, 50000, 100000):
    print(chars, "OK" if probe(chars) else "LOST")
```

结果处理：

- 记录"首个 LOST 长度"，把它写进架构约束；
- 超过有效窗口的内容**必须走 RAG/摘要**，不要硬塞；
- 不同模型有效窗口差异很大，换模型必须重测。

## 7.6 延迟拆解：别把网络当模型

首字延迟 = 排队 + 网络 + 模型首 token；完成延迟还要加生成长度 / 输出速度。压测时分开记：

```python
import time, os
from openai import OpenAI
c = OpenAI(base_url=os.environ["OPENAI_BASE_URL"], api_key=os.environ["OPENAI_API_KEY"])

t0 = time.monotonic()
first = None
stream = c.chat.completions.create(model=os.environ["MODEL"], stream=True,
    messages=[{"role": "user", "content": "写 300 字的产品介绍"}])
for chunk in stream:
    if chunk.choices and chunk.choices[0].delta.content and first is None:
        first = time.monotonic() - t0
t_total = time.monotonic() - t0
print(f"first_token={first*1000:.0f}ms total={t_total*1000:.0f}ms")
```

若 `first_token` 远大于 `total - first`，问题在入队/网络/长 prompt；反之在输出长度。优化方向完全不同。


## 8. 监控与账单归因

按 `tenant / feature / prompt_version / model` 四个维度记账，才能定位"谁在烧钱"：

```json
{"day":"2026-12-09","tenant":"acme","feature":"chat","model":"big-model",
 "calls":12034,"in_tokens":14400000,"out_tokens":4800000,"cost_yuan":234.5}
```

告警阈值：日成本环比 +30%、单租户占比 >50%、缓存命中率 <10%、重试率 >5%。

## 8.5 一个降本复盘（数字示例，照着套）

某企业知识问答服务，优化前：日 3 万请求、平均输入 5200 token、输出 500 token、全部走大模型。

| 动作 | 输入 token | 输出 token | 单次成本 | 质量 pass |
|---|---|---|---|---|
| 优化前 | 5200 | 500 | — | 91% |
| 多轮改"最近 4 轮 + 摘要" | 3100 | 500 | -40% | 90% |
| 稳定前缀前置 + prompt 缓存 | 3100（60% 命中缓存价） | 500 | -22% | 90% |
| RAG top-10 → top-4 + 去样板 | 1900 | 500 | -39% | 89% |
| 路由：38% 简单请求走小模型 | — | — | -31% | 89% |
| 输出限长（500→280） | 1900 | 280 | -12% | 89% |

累计单次成本下降约 **78%**，pass_rate 从 91% 降到 89%（仍在门禁内）。注意：

- 每一步都跑了评测集，质量下降可归因、可回滚；
- 最后一步"输出限长"对用户体验有影响，需要产品确认；
- 真实收益还要减去缓存与路由的工程维护成本。

## 8.6 换模型的迁移清单

换模型不是改一个字符串：

- [ ] 评测集全量回归（质量、拒答、格式、工具调用）
- [ ] tokenizer 差异导致的长度估算与截断策略重算
- [ ] Function Calling 的 schema 兼容性、并行调用支持
- [ ] 结构化输出（JSON mode / schema）支持情况
- [ ] 流式 usage 是否返回（记账依赖它）
- [ ] 有效上下文窗口重测（见 7.5）
- [ ] 价格与限流阈值更新到路由与预算配置
- [ ] 灰度 10% → 50% → 100%，每步看线上指标

## 9. 降本清单（按投入产出排序）

- [ ] 加精确缓存（半天，5–20%）
- [ ] 多轮改"最近 N 轮 + 摘要"（1 天，30–70% 输入）
- [ ] 稳定前缀前置，打开 prompt 缓存（1 天，20–60%）
- [ ] 路由：简单请求走小模型（2–3 天，整体 30–60%）
- [ ] 输出限长 + 结构化（半天，10–30% 输出）
- [ ] 非实时任务改批处理（1 天，50%）
- [ ] 语义缓存（2–3 天，10–30%，需防串答案）
- [ ] 蒸馏/量化小模型（1–2 周，5–20×，需评测兜底）

每做一项，都用教程 05 的评测集确认质量未回归，再上线。

## 10. 验收清单

- [ ] 一张模型矩阵表：pass/p50/p95/单次成本，含第二名备份
- [ ] 路由规则可解释，且路由准确率有统计
- [ ] 单次成本、月成本、毛利三数能当场算
- [ ] 至少两项降本手段已上线并量化收益
- [ ] 账单按租户/功能维度可拆
- [ ] 质量回归有 eval 门禁兜底

## 11. 自测题

1. 输出单价是输入的 4 倍，你会优先优化哪一侧？为什么？
2. 语义缓存命中率 40%，但用户投诉"答错问题"，最可能的原因？
3. 日请求 5 万、输出 300 token，自托管 7B 是否划算？给出你的估算过程。
4. 路由把小模型用于复杂问题，会表现成什么现象？怎么监控？
5. 客户要求"每千次 50 元"，你的单次成本上限是多少？需要砍哪几项？

> 六篇教程到此结束。建议的落地顺序：01 架构骨架 → 02 RAG 或 04 Agent（选一个业务）→ 05 Evals 门禁 → 06 成本优化 → 03 微调（当 prompt/RAG 到顶时）。

## 12. 对客报价模板（FDE 场景直接用）

一页纸说清四件事，客户才敢签字：

```
方案：<一句话，含用户可感知的价值>
范围：<本次交付的功能边界，明确不做什么>
架构：<链路图 + 用到的模型与检索>
指标承诺：准确率 ≥ x%（评测集 n 条）、P95 ≤ y ms、可用性 ≥ z%
计价：<按调用量 / 按席位 / 一次性 + 年维保>
成本构成：模型 token、检索、算力、人力（简述，不暴露底价）
验收：<验收用例数量、通过标准、验收人>
交付节奏：POC 2 周 → 试点 4 周 → 全量，每阶段有明确产出
```

报价的三个反直觉经验：

1. **先给"不做什么"**，比列功能更能建立信任；
2. 指标要写"在多少条评测集上"，否则等于没承诺；
3. 给一个"降级版"低价档（小模型 + 有限功能），成交率通常高于单一高价方案。

## 13. 一页速查

| 问题 | 第一动作 | 关键数字 |
|---|---|---|
| 成本太高 | 看账单归因，找 top1 功能 | 单次成本、月成本、重试率 |
| 太慢 | 拆首字 vs 生成，看 prompt 长度 | P50/P95、first_token |
| 质量不稳 | 固定评测集，跑三次看方差 | pass_rate、分场景分数 |
| 换模型 | 7.6 各项兼容性清单 | 有效窗口、单价、限流 |
| 要不要自托管 | 用盈亏平衡公式算 | GPU 月成本 vs API 月成本 |
| 客户砍价 | 算 unit economics 与毛利 | 单次成本、毛利/单 |
