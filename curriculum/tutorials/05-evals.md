# 教程 05：Evals 评估体系（把"感觉不错"变成能挡住回归的数字）

> 目标：为一套 LLM 应用建起可进 CI 的评测体系：评测集、指标、判官、门禁、线上验证。
> 预计 4–6 小时。前置：教程 01/02/04 中任一可运行的应用。
> 验收标准：`python run_evals.py` 输出带基线对比的 JSON，回归时退出码非 0，CI 能拦住。

## 0. 为什么 eval 是"原型 → 生产"的分界线

| 没有 eval | 有 eval |
|---|---|
| 改 prompt 靠"抽两条看看" | 改完跑 200 条，指标掉了就回滚 |
| 用户投诉才发现问题 | badcase 自动回流成用例 |
| 换模型靠感觉 | 同集对比，成本/质量一起看 |
| 上线不敢动 | 每次改动都有对照 |

一个能用的系统只需三件：**固定评测集 + 可复现判分 + 门禁**。不需要一开始就上平台。

## 1. 评测集：质量和覆盖面决定一切

规模建议：

| 阶段 | 条数 | 构成 |
|---|---|---|
| 起步 | 30–50 | 20 条典型 + 10 条边界 + 10 条"不该答" |
| 可用 | 100–200 | 按业务场景分层，每层 ≥10 |
| 稳健 | 300+ | 加入线上 badcase、对抗样本、多语言 |

分层维度（每个维度都要有样本）：

```
场景：核心流程 / 长尾 / 多轮 / 带附件
难度：简单事实 / 多跳推理 / 需要拒答
风险：合规敏感 / 金额数字 / 时间范围
形态：短问题 / 长问题 / 错别字 / 混合语言
```

用例格式（JSONL，一题一行）：

```jsonl
{"id":"c001","input":"一线城市住宿标准是多少？","expected":"一线城市每晚 600 元","type":"fact","must_cite":true,"docs":["policy-001"]}
{"id":"c002","input":"帮我查一下竞争对手的财报","expected_reject":true,"type":"refuse"}
{"id":"c003","input":"上个月和这个月的报销截止日有什么变化？","expected":"...","type":"multihop","docs":["policy-001","policy-002"]}
```

**防泄漏**：评测集与训练集、prompt few-shot 必须零重叠；用例不要直接抄线上高频问题原句（模型可能记住）。

## 2. 指标：先定义，再计算

| 指标 | 定义 | 适用 |
|---|---|---|
| 命中率 / 准确率 | 答案包含或等价于 expected | 事实问答 |
| 忠实度 faithfulness | 答案的每个断言是否被检索资料支持 | RAG |
| 引用准确率 | 标注的引用是否真的支持该句 | RAG |
| 拒答正确率 | 该拒答的拒了、不该拒的没拒 | 合规/安全 |
| 格式合法率 | JSON schema 通过率 | 结构化输出 |
| 工具成功率 | 工具调用无错且返回有效 | Agent |
| 任务完成率 | 端到端达成目标（可配合人工抽检） | Agent |
| 延迟 P50/P95 | 端到端 | 全部 |
| 单次成本 | token × 单价 | 全部 |

代码（不依赖第三方库）：

```python
# metrics.py
import json, re

def norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "").lower()

def exact_in(expected: str, answer: str) -> bool:
    return norm(expected) in norm(answer)

def json_valid(answer: str) -> bool:
    try:
        json.loads(answer); return True
    except Exception:
        return False

def refused(answer: str) -> bool:
    return bool(re.search(r"(无法回答|资料中未提及|不知道|无法协助|不能提供)", answer or ""))

def citation_precision(answer: str, hits: list[dict]) -> float:
    """简化：答案里出现的 [n] 是否指向真实存在且相关的资料。"""
    used = {int(x) for x in re.findall(r"\[(\d+)\]", answer or "")}
    if not used:
        return 0.0
    valid = {i for i in used if 1 <= i <= len(hits)}
    return len(valid) / len(used)

def percentile(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)
```

## 3. LLM-as-judge：必须校准，否则等于自欺

### 3.1 判官 prompt（要点：给标准、给反例、要 JSON）

```python
JUDGE = """你是严格的质量评审。根据【标准】判断【答案】是否合格。

【标准】
1. 只使用【资料】中的信息，不得引入外部事实；
2. 数字、时间、金额必须与资料完全一致；
3. 资料不足时必须明确说"资料中未提及"，而不是猜测。

【资料】
{context}

【问题】
{question}

【答案】
{answer}

只输出 JSON：{{"pass": true/false, "reason": "不超过30字", "unsupported": ["不被资料支持的句子"]}}"""
```

### 3.2 成对比较（A/B 两个版本谁更好）

判官容易有**位置偏差**（偏爱第一个）。做法：

1. 同一对样本跑两次，交换 A/B 顺序；
2. 两次结论一致才计分，不一致记为 tie；
3. 报告胜率时给出置信区间（见第 6 节）。

### 3.3 与人工一致性（必做一次）

抽 30–50 条，人工标 pass/fail，与判官结果算 Cohen's kappa：

```python
def cohen_kappa(a: list[int], b: list[int]) -> float:
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pa1, pb1 = sum(a) / n, sum(b) / n
    pe = pa1 * pb1 + (1 - pa1) * (1 - pb1)
    return (po - pe) / (1 - pe + 1e-9)

# kappa < 0.6 → 判官不可用，先改 prompt 或换模型
```

## 4. 端到端脚本：跑评测 + 基线对比 + 门禁

```python
# run_evals.py
"""用法：python run_evals.py --baseline baseline.json --out result.json"""
import argparse, json, os, statistics, time
from openai import OpenAI
from metrics import exact_in, json_valid, refused, citation_precision, percentile

client = OpenAI(base_url=os.environ["OPENAI_BASE_URL"], api_key=os.environ["OPENAI_API_KEY"])
MODEL = os.environ["MODEL"]

def call(question: str) -> tuple[str, float, int]:
    t0 = time.monotonic()
    r = client.chat.completions.create(model=MODEL, temperature=0,
        messages=[{"role": "user", "content": question}])
    return r.choices[0].message.content, (time.monotonic() - t0) * 1000, r.usage.total_tokens

def judge(question: str, answer: str, context: str = "") -> tuple[bool, str]:
    r = client.chat.completions.create(model=MODEL, temperature=0,
        messages=[{"role": "user", "content": JUDGE.format(context=context or "（无）", question=question, answer=answer)}],
        response_format={"type": "json_object"})
    try:
        d = json.loads(r.choices[0].message.content)
        return bool(d.get("pass")), d.get("reason", "")
    except Exception:
        return False, "judge_parse_error"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="eval_set.jsonl")
    ap.add_argument("--baseline")
    ap.add_argument("--out", default="result.json")
    ap.add_argument("--min-pass", type=float, default=0.0)
    args = ap.parse_args()

    cases = [json.loads(l) for l in open(args.cases, encoding="utf-8")]
    rows, lat, tokens = [], [], []
    for c in cases:
        ans, ms, tk = call(c["input"])
        lat.append(ms); tokens.append(tk)
        rec = {"id": c["id"], "type": c.get("type"), "answer": ans,
               "latency_ms": round(ms), "tokens": tk}
        if c.get("expected_reject"):
            rec["pass"] = refused(ans)
        elif c.get("expected"):
            rec["pass"] = exact_in(c["expected"], ans)
        else:
            rec["pass"], rec["reason"] = judge(c["input"], ans, c.get("context", ""))
        rows.append(rec)

    by_type: dict[str, list] = {}
    for r in rows:
        by_type.setdefault(r.get("type") or "default", []).append(1 if r["pass"] else 0)
    summary = {
        "model": MODEL, "n": len(rows),
        "pass_rate": round(sum(r["pass"] for r in rows) / len(rows), 4),
        "by_type": {k: round(sum(v) / len(v), 4) for k, v in by_type.items()},
        "p50_ms": round(percentile(lat, 0.5)),
        "p95_ms": round(percentile(lat, 0.95)),
        "tokens_avg": round(statistics.mean(tokens)),
        "fail_ids": [r["id"] for r in rows if not r["pass"]],
    }
    json.dump({"summary": summary, "rows": rows}, open(args.out, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    failed = False
    if args.baseline:
        base = json.load(open(args.baseline, encoding="utf-8"))["summary"]
        for k in ("pass_rate", "p95_ms"):
            now, old = summary[k], base[k]
            print(f"{k}: {now} (baseline {old})")
            if k == "pass_rate" and now + 1e-9 < old - 0.02:
                print("GATE: pass_rate 回归超过 2 个百分点"); failed = True
            if k == "p95_ms" and now > old * 1.2:
                print("GATE: p95 延迟劣化超过 20%"); failed = True
    if summary["pass_rate"] < args.min_pass:
        print(f"GATE: pass_rate {summary['pass_rate']} < min {args.min_pass}"); failed = True
    raise SystemExit(1 if failed else 0)

if __name__ == "__main__":
    main()
```

首次运行生成基线，之后每次改动都对照：

```bash
python run_evals.py --out baseline.json
# 改 prompt / 换模型
python run_evals.py --baseline baseline.json --out result.json
# 退出码 0 = 通过；1 = 门禁失败
```

## 5. CI 集成（GitHub Actions，可直接改）

```yaml
# .github/workflows/eval.yml
name: eval
on: [pull_request]
jobs:
  run:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: "3.11"}
      - run: pip install "openai>=1.40"
      - name: Run evals
        env:
          OPENAI_BASE_URL: ${{ secrets.EVAL_BASE_URL }}
          OPENAI_API_KEY: ${{ secrets.EVAL_API_KEY }}
          MODEL: ${{ vars.EVAL_MODEL }}
        run: |
          python run_evals.py --baseline eval_baseline.json --out result.json --min-pass 0.8
      - uses: actions/upload-artifact@v4
        if: always()
        with: {name: eval-result, path: result.json}
```

成本控制：PR 只跑 30 条核心子集（`--cases eval_smoke.jsonl`），全量在合并后或 nightly 跑。

## 6. 统计显著性：别把噪声当提升

成对比较的胜率必须有置信区间：

```python
import random

def bootstrap_ci(values: list[int], iters=2000, alpha=0.05) -> tuple[float, float]:
    means = []
    n = len(values)
    for _ in range(iters):
        sample = [values[random.randrange(n)] for _ in range(n)]
        means.append(sum(sample) / n)
    means.sort()
    return means[int(alpha / 2 * iters)], means[int((1 - alpha / 2) * iters)]

# 例：A 版通过 140/200，B 版 150/200，各 10 个百分点，可能不显著
```

经验：**200 条样本上 ±3% 的波动通常是噪声**，别据此上线决策。

## 7. 线上验证：离线分数与真实体验的鸿沟

必看的线上指标：

| 类型 | 指标 | 采集方式 |
|---|---|---|
| 行为 | 采纳率、复制率、编辑距离 | 前端埋点 |
| 兜底 | 转人工率、重试率、重新生成率 | 服务端 |
| 质量 | 点赞/差评、投诉 | 反馈入口 |
| 性能 | P50/P95 首字与完成时间 | trace |
| 成本 | 每会话 token/成本 | 记账 |

A/B 规则：**同一时间只改一个变量**；样本量先算（基线 30% 采纳率、想检出 +2%，约需每组 3000+ 会话）；看 7 天而不是 1 天。

badcase 回流闭环：

```
线上差评/兜底 → 自动入库（脱敏） → 人工确认 → 加入 eval_set → 下次门禁自动覆盖
```

## 8. 常见坑

| 坑 | 后果 | 修正 |
|---|---|---|
| 判官和被测模型同一个 | 同源偏好，分数虚高 | 换模型或加人工校准 |
| 用训练数据当评测集 | 指标好看，上线翻车 | 交集检查 + 时间切分 |
| 只测"能答"不测"该拒" | 合规事故 | 拒答样本 ≥10% |
| 只看平均分 | 长尾全崩仍显示 85% | 分场景/分难度报告 |
| 判官 prompt 没给标准 | 分数随机 | 给标准 + 反例 + 只输出 JSON |
| 指标与业务无关 | 优化了错误目标 | 至少一个指标对应用户行为 |

## 9. 验收清单

- [ ] 评测集 ≥100 条，分层覆盖，且与训练/示例零重叠
- [ ] 指标能一键跑出 JSON：pass_rate、分类型、P95、token、成本
- [ ] 判官与人工一致性 kappa ≥ 0.6（记录在案）
- [ ] 门禁可复现：故意把 prompt 改坏，CI 变红
- [ ] badcase 回流有明确入口与责任人
- [ ] 线上至少一个行为指标与离线分数做过相关性验证

## 10. 自测题

1. 为什么"判官与被测模型同源"会系统性高估？
2. 200 条用例上 pass_rate 从 82% 升到 85%，能否上线？
3. 离线 95% 但线上采纳率只有 20%，可能的原因列三个。
4. 如何用 30 条 smoke 用例在 PR 里拦住大部分回归？
5. 你的评测集里没有"该拒答"的样本，会发生什么？

> 下一篇：`06-model-selection-cost.md`（同样效果，成本降一个数量级）。
