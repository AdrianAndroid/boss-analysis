# 教程 02：RAG 检索增强生成（可跑通全链路）

> 目标：从零搭出一条"能把私有文档答对、且能证明答对"的 RAG 链路。
> 预计 4–6 小时。前置：教程 01 的环境；一个 chat 模型 + 一个 embedding 端点（可用 Ollama `nomic-embed-text`、火山方舟或任意 OpenAI 兼容 embedding）。
> 验收标准：用 20 条自造问题跑出 recall@3 与忠实度，能定位一次"答非所问"到底坏在切分、召回还是生成。

## 0. RAG 什么时候不该用

先做判断，不然会拿锤子找钉子：

| 场景 | 该用什么 |
|---|---|
| 知识在模型训练数据里、且不要求实时 | 直接问，别 RAG |
| 只需要"风格/格式"改变 | prompt 或微调（教程 03） |
| 需要精确计算、查库、下单 | 工具调用 / Agent（教程 04），不是 RAG |
| 私有文档问答、要求引用、要更新 | **RAG** |
| 文档量 < 5 页 | 全文塞进上下文，比 RAG 更准 |

## 1. 环境

```bash
pip install "openai>=1.40" numpy rank-bm25 pypdf
# 可选：真正的向量库
pip install chromadb
```

```bash
export OPENAI_BASE_URL="https://ark.cn-beijing.volces.com/api/v3"
export OPENAI_API_KEY="<key>"
export MODEL="<chat-model>"
export EMBED_MODEL="<embedding-model>"     # 例：本地 ollama 用 nomic-embed-text
```

## 2. 第一步：切分（决定上限的一步）

RAG 的天花板由切分和召回决定，生成模型只是最后一公里。先看三种切分策略的取舍：

| 策略 | 适用 | 参数 | 缺点 |
|---|---|---|---|
| 固定长度滑窗 | 无结构长文 | chunk 400–800 字，overlap 10–20% | 切断语义 |
| 按标题层级 | 手册、制度、API 文档 | 保留 `h1/h2/h3` 路径作为 metadata | 依赖文档结构质量 |
| 按语义/段落 | 论文、报告 | 句子级 embedding 合并，相似度阈值 0.75 | 慢，需 embedding |

可运行的切分器（中文友好，保留标题路径）：

```python
# chunk.py
import re
from dataclasses import dataclass

@dataclass
class Chunk:
    doc_id: str
    chunk_id: str
    text: str
    heading: str
    meta: dict

SENT_END = re.compile(r"(?<=[。！？；\n])")

def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT_END.split(text) if s.strip()]

def chunk_markdown(doc_id: str, md: str, size=500, overlap=80) -> list[Chunk]:
    """按标题切段，段内按句子滑窗。size 以字符计，中文约等于 1 token/字。"""
    chunks: list[Chunk] = []
    heading, buf = "", []
    def flush():
        nonlocal buf, heading
        text = "".join(buf).strip()
        buf = []
        if not text:
            return
        sents = split_sentences(text)
        cur = ""
        for s in sents:
            if len(cur) + len(s) > size and cur:
                chunks.append(Chunk(doc_id, f"{doc_id}-{len(chunks)}", cur.strip(), heading, {}))
                cur = cur[-overlap:] if overlap else ""
            cur += s
        if cur.strip():
            chunks.append(Chunk(doc_id, f"{doc_id}-{len(chunks)}", cur.strip(), heading, {}))
    for line in md.splitlines(keepends=True):
        if line.startswith("#"):
            flush()
            heading = line.strip("# \n")
        else:
            buf.append(line)
    flush()
    return chunks

if __name__ == "__main__":
    md = """# 报销制度
## 差旅
员工出差需提前 3 个工作日在系统提交申请。国内差旅住宿标准为一线城市每晚 600 元。
## 发票
发票需在行程结束后 30 天内提交，超期需部门负责人审批。
"""
    for c in chunk_markdown("policy-001", md):
        print(c.chunk_id, "|", c.heading, "|", c.text[:40])
```

验收：输出应为 2–3 个 chunk，每个都带 `heading`。

## 3. 第二步：最小可跑检索（不依赖向量库）

先用 numpy 建立一个"能验证流程"的检索器。**注意**：如果没有 embedding 端点，可以用下面的 `hash_embed` 兜底，它只能验证流程，效果极差，禁止用于评估。

```python
# store.py
import hashlib, json, os, numpy as np
from openai import OpenAI

_client = OpenAI(base_url=os.environ["OPENAI_BASE_URL"], api_key=os.environ["OPENAI_API_KEY"])
DIM = 512

def hash_embed(text: str) -> np.ndarray:
    """零依赖兜底：仅用于流程自测。"""
    v = np.zeros(DIM, dtype="float32")
    for i in range(0, len(text), 2):
        h = int(hashlib.md5(text[i:i+2].encode()).hexdigest()[:8], 16)
        v[h % DIM] += 1.0
    return v / (np.linalg.norm(v) + 1e-9)

def embed(texts: list[str]) -> np.ndarray:
    if os.environ.get("USE_HASH_EMBED") == "1":
        return np.stack([hash_embed(t) for t in texts])
    resp = _client.embeddings.create(model=os.environ["EMBED_MODEL"], input=texts)
    m = np.asarray([d.embedding for d in resp.data], dtype="float32")
    return m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-9)

class NumpyStore:
    def __init__(self):
        self.vecs: np.ndarray | None = None
        self.chunks: list[dict] = []

    def upsert(self, chunks: list, batch=32):
        """增量更新：同 chunk_id 先删后插。"""
        remove = {c.chunk_id for c in chunks}
        keep = [(v, c) for v, c in zip(self.vecs, self.chunks) if c["chunk_id"] not in remove] if self.chunks else []
        if keep:
            self.vecs = np.stack([v for v, _ in keep])
            self.chunks = [c for _, c in keep]
        for i in range(0, len(chunks), batch):
            part = chunks[i:i+batch]
            vecs = embed([c.text for c in part])
            self.vecs = vecs if self.vecs is None else np.vstack([self.vecs, vecs])
            self.chunks += [{"chunk_id": c.chunk_id, "doc_id": c.doc_id,
                             "text": c.text, "heading": c.heading} for c in part]

    def search(self, query: str, k=8, filters: dict | None = None) -> list[dict]:
        q = embed([query])[0]
        scores = self.vecs @ q
        idx = np.argsort(-scores)
        out = []
        for i in idx:
            c = self.chunks[i]
            if filters and any(c.get(key) != val for key, val in filters.items()):
                continue
            out.append({**c, "score": float(scores[i])})
            if len(out) >= k:
                break
        return out
```

跑通：

```python
from chunk import chunk_markdown
from store import NumpyStore

md = open("你的文档.md", encoding="utf-8").read()
store = NumpyStore()
store.upsert(chunk_markdown("doc-1", md))
for h in store.search("住宿标准是多少", k=3):
    print(round(h["score"], 3), h["heading"], h["text"][:60])
```

## 4. 第三步：混合检索（向量 + BM25 + RRF）

纯向量对**专有名词、编号、错误码**经常失灵（`ERR_2041` 与 `ERR_2042` 向量几乎一样）。必须加关键词通道。

```python
# hybrid.py
import re
from collections import Counter

def tokenize(text: str) -> list[str]:
    text = text.lower()
    tokens = re.findall(r"[a-z0-9_]+|[\u4e00-\u9fa5]", text)   # 英文词 + 单字
    return tokens

class BM25:
    def __init__(self, docs: list[str], k1=1.5, b=0.75):
        self.docs = [tokenize(d) for d in docs]
        self.k1, self.b = k1, b
        self.df = Counter(t for d in self.docs for t in set(d))
        self.avg = sum(len(d) for d in self.docs) / max(1, len(self.docs))

    def score(self, query: str, i: int) -> float:
        q = tokenize(query)
        d = self.docs[i]
        tf = Counter(d)
        s = 0.0
        for t in q:
            if t not in tf:
                continue
            idf = __import__("math").log(1 + (len(self.docs) - self.df[t] + 0.5) / (self.df[t] + 0.5))
            denom = tf[t] + self.k1 * (1 - self.b + self.b * len(d) / self.avg)
            s += idf * tf[t] * (self.k1 + 1) / denom
        return s

def rrf(rankings: list[list[str]], k=60) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion：合并多路召回的排名，无需分数归一化。"""
    agg: dict[str, float] = {}
    for ranking in rankings:
        for rank, cid in enumerate(ranking):
            agg[cid] = agg.get(cid, 0.0) + 1.0 / (k + rank + 1)
    return sorted(agg.items(), key=lambda x: -x[1])
```

组合：`vector_top20` + `bm25_top20` → RRF → 取 top 8 → rerank → 取 top 4 进 prompt。

## 5. 第四步：重排（rerank）

两选一：

1. **Cross-encoder**（效果最好，需 GPU/CPU 推理）：`sentence-transformers` 的 `BAAI/bge-reranker-base`；
2. **LLM 打分**（无需额外模型，慢且花钱）：

```python
# rerank.py
import json, os
from openai import OpenAI
_c = OpenAI(base_url=os.environ["OPENAI_BASE_URL"], api_key=os.environ["OPENAI_API_KEY"])

RERANK_PROMPT = """判断【文档】能否回答【问题】。只输出 JSON：{"score": 0-5}
5=直接给出答案，3=部分相关，0=无关。不要解释。"""

def llm_rerank(query: str, candidates: list[dict], top_n=4) -> list[dict]:
    scored = []
    for c in candidates:
        r = _c.chat.completions.create(
            model=os.environ["MODEL"], temperature=0,
            messages=[{"role": "user", "content":
                       RERANK_PROMPT + f"\n【问题】{query}\n【文档】{c['text'][:1200]}"}],
            response_format={"type": "json_object"},
        )
        try:
            score = int(json.loads(r.choices[0].message.content)["score"])
        except Exception:
            score = 0
        scored.append({**c, "rerank": score})
    scored.sort(key=lambda x: -x["rerank"])
    return scored[:top_n]
```

生产里优先 cross-encoder：LLM rerank 的延迟（每候选一次调用）在 20 候选时不可接受。

## 6. 第五步：拼上下文与生成（含引用）

```python
# answer.py
import os
from openai import OpenAI
_c = OpenAI(base_url=os.environ["OPENAI_BASE_URL"], api_key=os.environ["OPENAI_API_KEY"])

SYSTEM = """你是企业知识助手。只能用【资料】回答；资料不足就说"资料中未提及"，不要编造。
回答中用 [1][2] 标注引用，编号对应资料序号。"""

def build_context(hits: list[dict], max_chars=6000) -> str:
    parts, used = [], 0
    for i, h in enumerate(hits, 1):
        block = f"[{i}] ({h['heading']})\n{h['text']}"
        if used + len(block) > max_chars:
            break
        parts.append(block)
        used += len(block)
    return "\n\n".join(parts)

def answer(query: str, hits: list[dict]) -> tuple[str, list[dict]]:
    ctx = build_context(hits)
    r = _c.chat.completions.create(
        model=os.environ["MODEL"], temperature=0.1,
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": f"【资料】\n{ctx}\n\n【问题】{query}"}],
    )
    return r.choices[0].message.content, hits
```

要点：

- **必须允许"资料不足"**，否则模型一定会编；
- 引用编号要与资料顺序一致，前端才能跳转原文；
- 上下文超长时优先**删低分候选**，不要截断单个 chunk（会切断引用）。

## 7. 第六步：增量更新与权限隔离

```python
# 更新：整篇文档重切后 upsert（先删同 doc 的所有 chunk）
def reindex(store, doc_id: str, md: str):
    store.chunks = [c for c in store.chunks if c["doc_id"] != doc_id]  # 简化示意
    store.upsert(chunk_markdown(doc_id, md))

# 权限：把可见范围写进 metadata，检索时强制过滤，不要靠 prompt 约束
store.chunks[0]["acl"] = ["dept-a", "dept-b"]
hits = store.search(q, k=8, filters={"acl": "dept-a"})   # 示意：真实实现用数组包含判断
```

铁律：**权限过滤发生在检索层，生成层永远拿不到无权内容**。把权限交给 prompt 等于把门钥匙给了模型。

## 8. 第七步：证明它有效（否则只是感觉良好）

```python
# eval_rag.py
import json

def recall_at_k(gold_doc_ids: set[str], hits: list[dict], k: int) -> float:
    got = {h["doc_id"] for h in hits[:k]}
    return len(gold_doc_ids & got) / max(1, len(gold_doc_ids))

def mrr(gold_doc_ids: set[str], hits: list[dict]) -> float:
    for i, h in enumerate(hits, 1):
        if h["doc_id"] in gold_doc_ids:
            return 1.0 / i
    return 0.0

# 评测集：至少 20 条，覆盖"能答 / 不能答 / 多跳 / 专有名词"
cases = [
    {"q": "一线城市住宿标准是多少？", "gold_docs": {"policy-001"}, "answerable": True},
    {"q": "公司年会在哪办？", "gold_docs": set(), "answerable": False},
]
for c in cases:
    hits = store.search(c["q"], k=8)
    print(c["q"], "recall@3=", recall_at_k(c["gold_docs"], hits, 3), "mrr=", round(mrr(c["gold_docs"], hits), 2))
```

进阶：忠实度（faithfulness）用 LLM 判定"答案的每个断言是否被资料支持"，见教程 05。

## 9. 参数调优表（先调这些，别调模型）

| 参数 | 起点 | 调整信号 |
|---|---|---|
| chunk size | 400–800 字 | 答案缺上下文→变大；召回噪声多→变小 |
| overlap | 10–20% | 跨段问题答不全→增大 |
| top-k 召回 | 20 | 够不到 gold→增大，同时加 rerank |
| rerank 后 top-n | 4 | 上下文超长或成本高→减小 |
| 混合权重 | 向量 1.0 / BM25 1.0（RRF 自动） | 编号类查询失真→提高 BM25 |
| 语义阈值 | 0.75（作为过滤下限，非缓存） | 噪声多→提高 |

## 10. 故障排查表

| 现象 | 先查 | 常见根因 |
|---|---|---|
| 召回为空 | embedding 是否成功、维度是否一致、filters 是否过严 | 换模型后维度变了；权限过滤写错 |
| 召回相关但答错 | rerank 是否把正确项排掉、prompt 是否限制过度 | top-n 太小；system 太严 |
| 答案编造 | 是否允许"资料不足"、temperature | 缺少兜底话术 |
| 引用编号错 | context 拼装顺序与编号是否一致 | 拼装时重排了 |
| 延迟 3s+ | rerank 调用次数、embedding 是否同步 | LLM rerank 20 次 |
| 新文档不生效 | chunk_id 冲突、缓存未失效 | 未删旧 chunk |

## 11. 验收清单

- [ ] 20 条评测集跑出 recall@3、MRR，并写进 README
- [ ] 专有名词查询（错误码/编号）能命中，说明混合检索生效
- [ ] 问一个资料外的问题，回答"资料中未提及"而不是编造
- [ ] 删除一篇文档后，相关查询不再召回
- [ ] 引用编号能对上原文位置
- [ ] 单次查询成本与 P95 有记录

## 12. 自测题

1. chunk 太小和太大分别会在哪个环节出问题？
2. 为什么 RRF 比"分数加权平均"更常用？
3. 权限过滤放在生成层会有什么后果？
4. 用户问"上个月和这个月的政策有什么变化"，单轮 RAG 为什么容易答错？怎么改？
5. 你的 recall@3 是 0.9，但用户满意度很低，可能是什么原因？

> 下一篇：`03-fine-tuning.md`（什么时候该改模型而不是改检索）。
