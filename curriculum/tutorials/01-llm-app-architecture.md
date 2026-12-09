# 教程 01：大模型应用架构（从 Demo 到生产）

> 这是「滴滴 FDE 专家」六项技能的第一篇。目标：把"能跑通一次对话"的脚本，改造成**能上线、能降级、能算账、能排障**的系统。
> 预计 3–5 小时（含动手）。前置：Python 3.10+、一个 OpenAI 兼容的模型端点（火山方舟 / vLLM / Ollama 均可）。
> 验收标准：能在本地起一个带流式、重试、限流、缓存、trace 与 token 记账的服务，并用压测脚本打出 P95。

## 0. 环境准备

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install "openai>=1.40" fastapi "uvicorn[standard]" httpx numpy python-dotenv
```

任选一个端点，下文统一用三个环境变量：

```bash
# 火山方舟（示例，模型名换成你账号下的 endpoint id 或模型名）
export OPENAI_BASE_URL="https://ark.cn-beijing.volces.com/api/v3"
export OPENAI_API_KEY="<your-key>"
export MODEL="<your-endpoint-or-model>"

# 本地 Ollama 也可以，注意模型名与 base_url
# export OPENAI_BASE_URL="http://127.0.0.1:11434/v1"
# export OPENAI_API_KEY="ollama"
# export MODEL="qwen2.5:7b"
```

自检（必须先跑通，否则后面全是空转）：

```python
# check.py
import os
from openai import OpenAI

c = OpenAI(base_url=os.environ["OPENAI_BASE_URL"], api_key=os.environ["OPENAI_API_KEY"])
r = c.chat.completions.create(
    model=os.environ["MODEL"],
    messages=[{"role": "user", "content": "只回复两个字：通了"}],
    temperature=0,
)
print(r.choices[0].message.content, r.usage)
```

```bash
python check.py
# 期望：通了 CompletionUsage(prompt_tokens=..., completion_tokens=..., total_tokens=...)
```

## 1. 先明确"应用架构"到底指什么

模型本身你改不了，它是**慢（秒级）、贵（按 token）、不稳（429/超时/输出不合法）**的下游依赖。所谓大模型应用架构，就是围绕这个依赖做四件事：

| 目标 | 手段 | 不做会怎样 |
|---|---|---|
| 稳 | 超时、重试、降级、熔断、幂等 | 一次 429 打穿整个接口 |
| 快 | 流式、缓存、并行、预热 | 首字 8s，用户直接关页 |
| 省 | 路由、上下文裁剪、缓存、批处理 | 账单线性爆炸 |
| 可控 | prompt 版本、灰度、trace、评测门禁 | 改一个字全量回归，无法定位 |

一张最小生产链路（复制到你的设计文档里改）：

```
client
  │  HTTPS + SSE
  ▼
[API 网关]  鉴权 / 租户 / 配额 / 限流(令牌桶) / 幂等键
  ▼
[编排层]    prompt 版本选择 → 上下文裁剪 → 模型路由 → 工具/检索
  ▼
[模型调用]  超时 30s → 重试 2 次(仅网络/429) → 降级链 big→small→规则话术
  ▼
[后处理]    结构化解析 → 引用拼装 → 敏感词/合规 → 落库
  ▼
[可观测]    trace_id / 阶段耗时 / token / 成本 / 失败原因 / 采样回放
```

## 2. 最小可用的生产骨架（可直接跑）

`app.py`：流式接口 + 超时重试 + 令牌桶限流 + trace + token 记账。

```python
# app.py
import json, os, time, uuid, asyncio
from collections import defaultdict
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import StreamingResponse
from openai import AsyncOpenAI, APITimeoutError, RateLimitError, APIConnectionError

app = FastAPI()
client = AsyncOpenAI(
    base_url=os.environ["OPENAI_BASE_URL"],
    api_key=os.environ["OPENAI_API_KEY"],
    timeout=30.0,        # 单次调用超时
    max_retries=0,       # 自己控制重试策略，便于打点
)
MODEL = os.environ["MODEL"]
PRICE_IN, PRICE_OUT = 0.0008, 0.002   # 元/千 token，按你的实际价格改

# ---------- 限流：按租户的令牌桶（生产请换 Redis） ----------
class Bucket:
    def __init__(self, rate=5, burst=10):
        self.rate, self.burst = rate, burst
        self.tokens, self.ts = burst, time.monotonic()
    def allow(self, n=1):
        now = time.monotonic()
        self.tokens = min(self.burst, self.tokens + (now - self.ts) * self.rate)
        self.ts = now
        if self.tokens >= n:
            self.tokens -= n
            return True
        return False

buckets = defaultdict(Bucket)

@app.middleware("http")
async def guard(request: Request, call_next):
    tenant = request.headers.get("x-tenant", "anon")
    if not buckets[tenant].allow():
        raise HTTPException(429, "rate limited")
    request.state.trace_id = request.headers.get("x-trace-id") or uuid.uuid4().hex[:12]
    request.state.t0 = time.monotonic()
    return await call_next(request)

# ---------- 重试：只对"可重试错误"重试，且带抖动 ----------
async def call_model(messages, temperature=0.3, max_tokens=1024):
    last = None
    for i in range(3):
        try:
            return await client.chat.completions.create(
                model=MODEL, messages=messages,
                temperature=temperature, max_tokens=max_tokens,
            )
        except (APITimeoutError, APIConnectionError, RateLimitError) as e:
            last = e
            await asyncio.sleep(0.4 * (2 ** i) * (0.8 + 0.4 * __import__("random").random()))
    raise last

def sse(obj):
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"

@app.post("/chat")
async def chat(req: Request):
    body = await req.json()
    messages = body.get("messages", [])
    if not messages:
        raise HTTPException(400, "messages required")
    trace_id = req.state.trace_id

    async def gen():
        prompt_tokens = completion_tokens = 0
        try:
            stream = await client.chat.completions.create(
                model=MODEL, messages=messages, stream=True,
                stream_options={"include_usage": True},
            )
            async for chunk in stream:
                if chunk.usage:
                    prompt_tokens = chunk.usage.prompt_tokens
                    completion_tokens = chunk.usage.completion_tokens
                if chunk.choices and chunk.choices[0].delta.content:
                    yield sse({"type": "delta", "text": chunk.choices[0].delta.content})
            cost = (prompt_tokens * PRICE_IN + completion_tokens * PRICE_OUT) / 1000
            yield sse({"type": "done", "trace_id": trace_id,
                       "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens,
                       "cost_yuan": round(cost, 6),
                       "latency_ms": int((time.monotonic() - req.state.t0) * 1000)})
        except Exception as e:
            # 降级：不要把异常直接抛给用户
            yield sse({"type": "error", "trace_id": trace_id, "message": type(e).__name__,
                       "fallback": "系统繁忙，请稍后重试"})

    return StreamingResponse(gen(), media_type="text/event-stream")
```

运行与验证：

```bash
uvicorn app:app --port 8000 &
curl -N -X POST localhost:8000/chat \
  -H 'content-type: application/json' -H 'x-tenant: demo' \
  -d '{"messages":[{"role":"user","content":"用三句话解释 RAG"}]}'
# 期望：连续 delta 事件，最后一条 done 带 tokens 与 cost_yuan
```

限流验证（第 11 次应 429）：

```bash
for i in $(seq 1 12); do
  curl -s -o /dev/null -w "%{http_code} " -X POST localhost:8000/chat \
    -H 'content-type: application/json' -H 'x-tenant: burst-test' \
    -d '{"messages":[{"role":"user","content":"hi"}]}'
done; echo
```

### 这一节的关键决定

1. **`max_retries=0`**：SDK 自带重试会掩盖故障，自己重试才能按错误类型打点（429 要退避，400 绝不能重试）。
2. **流式 + `include_usage`**：很多端点只有流式才返回 usage；不拿 usage 就无法记账。
3. **错误降级到 SSE 事件**：前端已经 200 了，抛 500 只会白屏。
4. **限流按租户**：单机字典够 demo，生产换 Redis + 滑动窗口，否则多副本时配额翻倍。

## 3. Prompt 版本化与灰度（最容易漏的一环）

prompt 是代码，必须进 git、有版本号、可灰度、可回滚。

```
prompts/
  chat/
    v1.md
    v2.md          # 当前全量
    v3.md          # 灰度 10%
```

```python
# prompts.py
import os, json, random
from pathlib import Path

BASE = Path("prompts/chat")
def load(version: str) -> str:
    return (BASE / f"{version}.md").read_text(encoding="utf-8")

def pick_prompt(tenant: str) -> tuple[str, str]:
    """返回 (版本, prompt文本)。灰度按租户哈希，保证同一用户稳定。"""
    gray = os.environ.get("PROMPT_GRAY", "v3:10")   # 版本:百分比
    ver, pct = gray.split(":")
    bucket = hash(tenant) % 100
    version = ver if bucket < int(pct) else "v2"
    return version, load(version)
```

规则：

- **一次只改一个变量**（prompt / 模型 / 温度），否则无法归因；
- 灰度必须有**对照指标**（见教程 05 Evals），否则灰度只是换了个写法；
- 旧版本至少保留两个周期，出问题 30 秒内能切回。

## 4. 缓存：精确缓存与语义缓存

```python
# cache.py
import hashlib, json, time
import numpy as np
from openai import OpenAI

EXACT: dict[str, tuple[float, str]] = {}          # key -> (expire_at, text)
SEM: list[tuple[np.ndarray, str, float]] = []      # (vec, text, expire_at)

def key_of(model: str, messages: list, temperature: float) -> str:
    h = hashlib.sha256()
    h.update(json.dumps([model, messages, temperature], ensure_ascii=False, sort_keys=True).encode())
    return h.hexdigest()

def get_exact(k):
    v = EXACT.get(k)
    if v and v[0] > time.time():
        return v[1]
    return None

def set_exact(k, text, ttl=3600):
    EXACT[k] = (time.time() + ttl, text)

def embed(text: str) -> np.ndarray:
    c = OpenAI()
    v = c.embeddings.create(model="<your-embedding-model>", input=text).data[0].embedding
    a = np.asarray(v, dtype="float32")
    return a / (np.linalg.norm(a) + 1e-9)

def get_semantic(text: str, threshold=0.95):
    q = embed(text)
    for vec, ans, exp in SEM:
        if exp > time.time() and float(q @ vec) >= threshold:
            return ans
    return None

def set_semantic(text: str, ans: str, ttl=1800):
    SEM.append((embed(text), ans, time.time() + ttl))
```

使用顺序：**精确命中 → 语义命中（阈值 0.95+）→ 调模型**。注意：

- 语义缓存阈值低于 0.9 会把"7 天"和"7 个月"当同一个问题，事故高发区；
- 含时间、用户私有数据的请求**禁止**语义缓存；
- 缓存 key 必须包含模型名、prompt 版本、temperature，否则换模型后读到旧答案。

## 5. 路由与降级链

```python
ROUTES = [
    {"name": "big",   "model": "big-model",   "max_tokens": 2048},
    {"name": "small", "model": "small-model", "max_tokens": 1024},
]

def classify(messages) -> str:
    """极简路由：长上下文/复杂任务走 big，其余走 small。
    生产可用小模型分类，或按业务字段显式指定。"""
    chars = sum(len(m.get("content", "")) for m in messages)
    return "big" if chars > 4000 else "small"
```

降级原则：

- **能力降级**：big 不可用 → small（输出质量下降但可用）；
- **路径降级**：模型全挂 → 规则/模板/知识库直出；
- **体验降级**：流式不可用 → 一次性返回；同步不可用 → 异步任务 + 轮询。

任何降级都必须**打点**，否则你永远不知道自己在给用户看降级内容。

## 6. 可观测：没有 trace 就没有架构

每次请求至少记录：

| 字段 | 用途 |
|---|---|
| `trace_id` | 全链路串起来；前端回传便于用户报障 |
| `tenant` / `user_id` | 配额、账单归因、滥用排查 |
| `prompt_version`、`model` | 归因：效果变化到底是谁变了 |
| `prompt_tokens` / `completion_tokens` / `cost` | 成本 |
| `first_token_ms` / `total_ms` | 体验 |
| `retry_count`、`error_type` | 稳定性 |
| `cache_hit`（exact/semantic） | 省钱效果 |

落地形态：JSON 一行一条进 stdout（`json.dumps`，不要 print 多行），由 Loki/ES 收集；或直接写表。**不要**把 prompt 全文默认打日志（隐私与体积），需要时按 `trace_id` 采样回放。

## 7. 压测与容量估算

```bash
# 安装 hey 或使用 wrk；这里用 curl 循环做最小验证
time (for i in $(seq 1 20); do
  curl -s -o /dev/null -X POST localhost:8000/chat \
    -H 'content-type: application/json' -H 'x-tenant: load' \
    -d '{"messages":[{"role":"user","content":"写一句 slogan"}]}' &
done; wait)
```

容量公式（背下来）：

```
所需并发 ≈ 目标 QPS × P95 延迟(秒)
实例数   ≈ ceil(所需并发 / 单实例并发上限) × 1.5（留余量）
成本/天  ≈ 日请求数 × 平均总 token × 单价
```

例：目标 20 QPS、P95 3s → 需要 60 并发；单实例（异步 + 外部 API）可撑 100 并发 → 1 个实例够，但为可用性至少 2 个。

## 8. 故障演练清单（上线前逐条过）

| 注入 | 期望行为 | 检查点 |
|---|---|---|
| 模型返回 429 | 退避重试 2 次后降级 | 用户侧仍 200，有 degrade 事件 |
| 模型超时 30s | 熔断 60s，不再打满 | 熔断计数 + 快速失败 |
| 输出非法 JSON | 解析失败 → 重问一次 → 兜底 | 不把异常抛给前端 |
| 上下文超长 | 裁剪/摘要而不是报错 | 裁剪策略生效 |
| 重复提交（同幂等键） | 返回同一结果 | 无重复计费 |
| 单个租户刷量 | 429，其他租户不受影响 | 限流按租户隔离 |

## 9. 验收清单

- [ ] `curl` 能拿到流式 delta，最后有 `done` 且带 tokens 与成本
- [ ] 第 11 次请求返回 429，其他租户正常
- [ ] 拔掉模型端点（改错 base_url）后接口仍 200 并返回降级文案
- [ ] 同一问题第二次请求 `cache_hit=exact`，成本为 0
- [ ] 日志里能用 `trace_id` 串起一次请求的所有阶段耗时
- [ ] prompt 从 v2 切 v3 不需要改代码、不需要重启

## 10. 自测题

1. 为什么 SDK 的自动重试在生产里通常是坏主意？
2. 语义缓存阈值设 0.85 会发生什么？举一个具体事故。
3. 首 token 延迟从 3s 降到 800ms，你会先动哪三处？
4. 多副本部署时，令牌桶用进程内字典会怎样？
5. 如何在不记录 prompt 全文的前提下，仍能复现一次 badcase？

> 下一篇：`02-rag.md`（让模型回答私有知识）。架构里的"检索"环节会在那里展开成完整链路。
