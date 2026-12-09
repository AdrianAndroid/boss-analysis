# 教程 03：微调 Fine-tuning（从判断该不该做，到上线与回滚）

> 目标：能独立完成一次 LoRA/QLoRA 微调，并用数据证明它比 prompt/RAG 更划算。
> 预计 6–8 小时（训练时间另计）。硬件：≥16GB 显存可玩 7B QLoRA；无卡则用闭源 API 微调跑通全流程。
> 验收标准：微调前后在同一评测集上的对比表，且能说清"为什么不用 RAG"。

## 0. 先做选择：prompt / RAG / 微调

**90% 的需求不该微调。** 按顺序排除：

```
知识不在模型里？            → RAG
输出格式不对？              → prompt + few-shot + 结构化输出（先试 20 条）
风格/语气/术语不一致？       → 微调（数据 500–3000 条起步）
要更小更便宜的模型达到同等效果 → 蒸馏 + 微调
要模型学会"拒绝"或"按固定流程输出" → 微调（SFT）
要复杂推理能力质变          → 等新模型，别微调
```

微调**不解决**：知识更新（会忘、会编）、长上下文、工具调用可靠性（那是 Agent 层）。

判断表：

| 信号 | 倾向 |
|---|---|
| 加 few-shot 后效果从 60→85，但 prompt 已 3000 字 | 微调（把 few-shot 蒸馏进权重） |
| 需要严格 JSON schema 且字段多 | 微调 + 结构化输出兜底 |
| 领域术语（医疗/法律/内部代号）识别差 | 微调或继续预训练（后者成本高） |
| 数据 < 200 条 | 先 prompt/RAG，不够再扩数据 |
| 需要多轮固定流程（客服 SOP） | 微调 + Agent 状态机 |

## 1. 数据：微调 80% 的工作量在这里

### 1.1 格式（OpenAI messages JSONL，行业通用）

```jsonl
{"messages":[{"role":"system","content":"你是报销助手，只回答制度问题。"},{"role":"user","content":"住宿标准？"},{"role":"assistant","content":"一线城市每晚 600 元，二线 400 元。[1]"}]}
```

要求：

- **system 固定**（训练与推理必须一致，否则效果断崖）；
- 每条一个完整对话，多轮就多条 message；
- 不要放"标准答案以外"的解释性前后缀；
- 单条长度 ≤ 训练 `cutoff_len`，超长要截断或拆分。

### 1.2 构造与清洗脚本

```python
# build_dataset.py
"""从业务日志/人工标注生成训练集。用法：python build_dataset.py raw.jsonl out.jsonl"""
import json, re, sys, hashlib
from collections import defaultdict

def norm(s: str) -> str:
    s = re.sub(r"\s+", " ", s.strip())
    return s

def is_bad(q: str, a: str) -> bool:
    if len(q) < 4 or len(a) < 2:
        return True
    if a.strip() in {"不知道", "无", "略"}:
        return True
    if re.search(r"(作为AI|我是一个语言模型)", a):
        return True
    return False

def main(src, dst):
    seen = set()
    keep = []
    for line in open(src, encoding="utf-8"):
        rec = json.loads(line)
        msgs = rec["messages"]
        q = norm(next(m["content"] for m in msgs if m["role"] == "user"))
        a = norm(next(m["content"] for m in msgs if m["role"] == "assistant"))
        if is_bad(q, a):
            continue
        h = hashlib.md5((q + "||" + a).encode()).hexdigest()
        if h in seen:            # 完全重复
            continue
        seen.add(h)
        rec["messages"] = [m for m in msgs if m["role"] in {"system", "user", "assistant"}]
        keep.append(rec)
    with open(dst, "w", encoding="utf-8") as f:
        for r in keep:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"保留 {len(keep)} 条")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
```

### 1.3 数据质量清单（逐条打勾再开训）

- [ ] 训练集与评测集**无重叠**（按问题文本做集合交集，必须为 0）
- [ ] 每条 assistant 内容是你希望模型说的话（不要"人类写的草稿"）
- [ ] 覆盖长尾：短问题、长问题、拒答、边界 case 各 ≥5%
- [ ] 去重后规模：格式类 500–2000；风格类 1000–5000；领域术语 3000+
- [ ] 有 50–100 条**留出集**专门看是否过拟合
- [ ] 脱敏：手机号、身份证、内部密钥已替换

> 经验值：**数据质量 > 数据数量**。1000 条干净数据通常打败 10000 条噪声。

## 2. 开源模型 LoRA 实操（推荐 LLaMA-Factory）

### 2.1 安装

```bash
git clone --depth 1 https://github.com/hiyouga/LLaMA-Factory.git
cd LLaMA-Factory
pip install -e ".[torch,metrics]"
llamafactory-cli version
```

下载基座（示例）：

```bash
# 国内可用 ModelScope
pip install modelscope
modelscope download --model Qwen/Qwen2.5-7B-Instruct --local_dir ./models/Qwen2.5-7B-Instruct
```

### 2.2 训练配置 `train_lora.yaml`

```yaml
stage: sft
do_train: true
model_name_or_path: ./models/Qwen2.5-7B-Instruct
dataset: my_sft
dataset_dir: data
template: qwen
cutoff_len: 4096
overwrite_cache: true
preprocessing_num_workers: 8

finetuning_type: lora
lora_rank: 16
lora_alpha: 32
lora_dropout: 0.05
lora_target: all

output_dir: saves/qwen7b-lora-v1
per_device_train_batch_size: 2
gradient_accumulation_steps: 8
learning_rate: 2.0e-4
num_train_epochs: 3.0
lr_scheduler_type: cosine
warmup_ratio: 0.05
logging_steps: 10
save_steps: 200
bf16: true
gradient_checkpointing: true
val_size: 0.05
eval_strategy: steps
eval_steps: 200
```

注册数据集（`data/dataset_info.json`）：

```json
{
  "my_sft": {
    "file_name": "my_sft.jsonl",
    "formatting": "sharegpt",
    "columns": { "messages": "messages" }
  }
}
```

把 `build_dataset.py` 产出的 `my_sft.jsonl` 放到 `data/`。

### 2.3 启动

```bash
llamafactory-cli train train_lora.yaml
```

显存参考（bf16 + gradient checkpointing，cutoff 4096）：

| 模型 | LoRA r=16 | QLoRA(4bit) |
|---|---|---|
| 7B | ~20–24 GB | ~10–12 GB |
| 13B | ~30–36 GB | ~16–18 GB |
| 70B | 需多卡 | ~48–60 GB（A100 80G） |

显存不够依次调：`cutoff_len` 2048 → `per_device_train_batch_size` 1 → 开 `gradient_checkpointing` → QLoRA。

QLoRA 额外开关：

```yaml
quantization_bit: 4
quantization_method: bnb
double_quantization: true
```

### 2.4 超参怎么调（别乱搜）

| 参数 | 常用 | 症状与调整 |
|---|---|---|
| `learning_rate` | 1e-4 ~ 2e-4（LoRA） | loss 震荡→降；收敛慢→升 |
| `num_train_epochs` | 2–3 | >3 常过拟合，先看留出集 |
| `lora_rank` | 8–64 | 任务复杂/数据多→升；显存紧→降 |
| `lora_alpha` | 通常 2×rank | 效果不稳→试 1× |
| `lora_target` | `all` 或 `q_proj,k_proj,v_proj,o_proj` | 效果差→全模块 |
| `cutoff_len` | 4096 | 业务长文→8192，显存翻倍 |
| `warmup_ratio` | 0.03–0.1 | loss 前期爆炸→升 |

### 2.5 合并与部署

```bash
# 合并 LoRA 到基座（可选，vLLM 也可直接挂 adapter）
llamafactory-cli export merge_lora.yaml
```

```bash
# vLLM 起 OpenAI 兼容服务（推荐，直接接教程 01 的架构）
pip install vllm
vllm serve ./models/Qwen2.5-7B-Instruct --port 8000 \
  --enable-lora --lora-modules my-lora=./saves/qwen7b-lora-v1 \
  --max-model-len 8192
```

调用时 `model="my-lora"` 即走微调权重，`model="Qwen2.5-7B-Instruct"` 走基座——**同一服务可做 A/B**，这一点非常关键。

## 3. 无 GPU 路线：闭源/云平台微调

各家界面不同但流程一致，用 REST 伪代码表达（字段以你的平台文档为准）：

```python
# cloud_ft.py（示意：文件上传 → 创建任务 → 轮询 → 部署）
import os, time, requests

BASE = os.environ["FT_API_BASE"]      # 平台 OpenAPI 地址
H = {"Authorization": f"Bearer {os.environ['FT_API_KEY']}"}

# 1) 上传训练文件（必须是平台要求的 JSONL）
f = requests.post(f"{BASE}/files", headers=H,
                  files={"file": open("data/my_sft.jsonl", "rb")},
                  data={"purpose": "fine-tune"}).json()
file_id = f["id"]

# 2) 创建任务
job = requests.post(f"{BASE}/fine_tuning/jobs", headers=H, json={
    "model": "<base-model>",
    "training_file": file_id,
    "hyperparameters": {"n_epochs": 3, "batch_size": 8, "learning_rate_multiplier": 0.6},
    "suffix": "v1",
}).json()
job_id = job["id"]

# 3) 轮询
while True:
    s = requests.get(f"{BASE}/fine_tuning/jobs/{job_id}", headers=H).json()
    print(s["status"], s.get("trained_tokens"))
    if s["status"] in {"succeeded", "failed", "cancelled"}:
        break
    time.sleep(30)

# 4) 部署/拿到模型名后，按教程 01 的方式调用
```

注意：闭源微调**看不到 loss 曲线细节**，必须靠评测集把关；且数据会离开你的环境，敏感数据禁止上传。

## 4. 训练过程看什么

| 指标 | 健康 | 异常含义 |
|---|---|---|
| train loss | 平稳下降 | 不降→lr 太小/数据格式错；爆 NaN→lr 太大/bf16 不支持 |
| eval loss（留出集） | 先降后平 | 上升=过拟合，早停回滚 |
| grad_norm | 通常 < 10 | 尖峰→梯度爆炸，降 lr |
| 显存 | 稳定 | OOM→降 batch/cutoff |
| 输出样例（每 200 步） | 格式正确 | 复读系统提示=system 不一致 |

训练中必须**每 200 步手动看一条生成**，不要只看 loss。

## 5. 评测：用同一套题对比四个版本

```python
# compare.py
import json, os
from openai import OpenAI
c = OpenAI(base_url=os.environ["OPENAI_BASE_URL"], api_key=os.environ["OPENAI_API_KEY"])
MODELS = {"base": "Qwen2.5-7B-Instruct", "lora": "my-lora"}
cases = [json.loads(l) for l in open("eval_set.jsonl", encoding="utf-8")]

def run(model, q):
    r = c.chat.completions.create(model=model, temperature=0,
        messages=[{"role": "system", "content": "你是报销助手，只回答制度问题。"},
                  {"role": "user", "content": q}])
    return r.choices[0].message.content

def score(ans: str, gold: str) -> int:
    """0/1 简化；真实项目用教程 05 的 LLM-as-judge + 人工校准"""
    return int(gold.strip() in ans.strip())

for name, model in MODELS.items():
    ok = sum(score(run(model, x["q"]), x["a"]) for x in cases)
    print(f"{name}: {ok}/{len(cases)} = {ok/len(cases):.1%}")
```

必须同时测：

1. **目标任务**（格式遵循率、术语准确率、拒答正确率）；
2. **通用能力回流**（跑 20 条通用问答/数学题，确认没有明显遗忘）；
3. **成本与延迟**（微调后是否能用更小模型达到原效果）。

## 6. 风险与回滚

| 风险 | 表现 | 处置 |
|---|---|---|
| 灾难性遗忘 | 通用能力下降 | 混入 5–10% 通用数据重训 |
| 过拟合 | 留出集 loss 上升、回答复读 | 降 epoch、加 dropout、早停 |
| 数据泄漏 | 评测题出现在训练集 | 训练前做交集检查，CI 卡住 |
| 格式崩坏 | JSON 缺字段 | 训练数据里补 schema + 推理侧结构化兜底 |
| 不可回滚 | 只存了最终权重 | 每个 checkpoint + 配置 + 数据版本一起归档 |
| tokenizer/chat template 不一致 | 输出乱码/带标签 | 训练与推理用同一 template（`qwen`/`llama3`） |

**回滚方案必须在上线前就绪**：保留基座 + 旧 adapter，路由层一个开关切回。

## 7. 成本核算（决定值不值）

```
训练成本 = GPU 小时 × 单价
推理成本 = 请求数 × token × 单价（自托管按 GPU 折旧算）
收益     = (效果提升带来的转化/工时节省) - (训练 + 维护成本)
```

经验：微调带来的收益通常体现在**短 prompt 替代长 prompt**（省钱）与**格式稳定**（少重试），而不是"变聪明"。

## 8. 验收清单

- [ ] 训练集/评测集零重叠，且有脚本可复现
- [ ] 同一 eval 集上 base vs lora 对比表（含拒答与格式）
- [ ] 留出集 loss 曲线截图或数字，证明未过拟合
- [ ] vLLM 同时挂载 base 与 lora，可随时切换
- [ ] 训练数据、配置、权重版本三者对应可查
- [ ] 敏感数据已脱敏，闭源路线确认合规

## 9. 自测题

1. 什么情况下微调会比 RAG 更便宜？举一个具体数字场景。
2. 为什么 system prompt 训练与推理必须一致？
3. LoRA rank 从 16 调到 64，显存和效果分别怎么变？
4. 留出集 loss 开始上升，但业务指标还在涨，你怎么办？
5. 微调后模型开始编造制度条款，最可能的原因是什么？

> 下一篇：`04-agent-orchestration.md`（让模型自己决定调用什么工具）。
