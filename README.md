# LitLens · AI 论文精读与横向对比

上传 PDF → 结构化精读 → 多篇横向对比 → 基于原文的 RAG 问答。
**自带 API Key，本地部署，数据不出你的机器。**

- 🐳 **一条命令启动**：`docker compose -f docker-compose.single.yml up -d`，打开 `http://localhost:8000` 即用
- 🔑 **自带 Key（BYOK）**：用你自己的 API Key，不需要向任何人付费或注册
- 🧩 **领域包**：换一个垂直领域（法学判例、社科论文…）只需加一个目录，不改代码
- 🚫 **零遥测**：不收集任何数据，Key 只存在你的浏览器里

---

## 快速开始

### 方式一：Docker（推荐）

```bash
git clone <repo-url> && cd ai-literature-compare
docker compose -f docker-compose.single.yml up -d
```

打开 <http://localhost:8000> → 点击左下角「模型配置」→ 填入你的 API Key。

> 首次启动会构建镜像，约 3–5 分钟。数据保存在 `./data`，删容器不丢数据。

### 5 分钟跑通一次完整流程

仓库自带两篇**合成的**示例论文（[samples/](samples/)，页眉标注 `DEMO SAMPLE`，非真实文献）：

1. 左下角「模型配置」→ 选厂商 → 填 Key → 「测试连接」
2. 文献库 → 上传 `samples/demo-01-efficient-attention.pdf` 与 `demo-02-low-rank-adaptation.pdf`
3. 对两篇各做一次「结构化抽取」
4. 选中两篇 → 「多篇对比」→ 得到对比表格 + 深度分析

> 没有配模型时，文献库空状态会直接引导你去配置——不会出现「上传了但没反应」。

### 方式二：本地开发

```bash
# 后端
pip install -r requirements.txt
SINGLE_USER_MODE=1 uvicorn backend.main:app --reload --port 8000

# 前端（另开一个终端）
cd frontend && npm install && npm run dev
```

前端 dev server 会把 `/api` 代理到 `127.0.0.1:8000`。

---

## 模型配置（BYOK）

开源版**不需要**在服务端配置任何模型密钥。打开网页后：

1. 点左下角「模型配置」
2. 选厂商预设，或手填 `base_url` / `api_key` / 模型名
3. 点「测试连接」验证
4. 保存

配置只写入**你自己浏览器的 `localStorage`**，随请求以 `X-LLM-*` 请求头发送，后端用完即弃、**不落库、不写日志**。

| 厂商 | base_url | 对话模型示例 | 向量模型示例 |
|---|---|---|---|
| 阿里云百炼 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` | `text-embedding-v3` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` | `text-embedding-3-small` |
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` | ⚠️ 暂不提供向量接口 |
| Moonshot | `https://api.moonshot.cn/v1` | `moonshot-v1-8k` | ⚠️ 暂不提供向量接口 |

> **向量模型必填**，否则论文上传后无法建立检索索引。DeepSeek / Kimi 目前没有 embedding 接口，
> 可以对话用它们、向量用别家：把 `base_url` 填成支持 embedding 的厂商即可。

**安全提示**：`localStorage` 对 XSS 是可见的。请使用**可随时吊销**的 key，并在厂商后台设置**额度上限**。

---

## 功能

| 功能 | 说明 |
|---|---|
| 私有文献库 | 批量上传 PDF、本地持久化、分类管理 |
| 结构化抽取 | LangGraph 多阶段流水线，逐字段可手动修正 |
| 多篇对比 | RAG 检索原文 → 对比表格 → 深度分析 + Research Gap |
| 引用溯源 | 每条结论带 `[A1]` / `[A-S2]` 编号，可点回原文片段 |
| 反幻觉 | 只取原文明确信息，未提及即标注；过滤通用套话 |
| Agent 对话 | 基于 RAG 的多轮对话，可关联多篇论文 |
| 中英双语 | 界面、错误消息、生成内容均随语言切换 |

---

## 领域包（Domain Pack）

**换一个垂直领域，只需加一个目录，不改一行 Python。**

抽取 schema、反幻觉规则、分块参数、对比维度、全部 prompt 都由 `domains/<name>/` 下的
JSON + Markdown 描述：

```
domains/<name>/
├── domain.json      # 元数据 / 分块参数 / 对比维度 / 反幻觉规则
├── schema.json      # 抽取字段（分类 → 字段 → 说明）
├── prompts/         # extraction / column / analysis / profile
└── eval_cases.jsonl # 可选，评测用例
```

```bash
python -m src.domains list                 # 列出（* 为当前激活）
python -m src.domains validate             # 校验
python -m src.domains show legal-cases     # 查看完整配置
DOMAIN_PACK=legal-cases docker compose -f docker-compose.single.yml up -d --build
```

内置两个领域包：`ai-papers`（AI/ML 论文，中英双语）与 `legal-cases`（法学判例）。
完整说明见 [domains/README.md](domains/README.md)。

---

## 技术栈

| 层 | 技术 |
|---|---|
| 前端 | Vue 3 + Element Plus + Vite |
| 后端 | FastAPI + Uvicorn |
| AI | LangGraph + LangChain + OpenAI 兼容接口 |
| 向量库 | ChromaDB |
| 数据库 | SQLite |
| PDF | PyMuPDF |

---

## 数据与隐私

- 所有数据（PDF、SQLite、向量库）都在 `./data`，不上传任何第三方。
- 唯一的出站请求是你配置的 LLM / Embedding 接口。
- API Key 只存在浏览器；服务端日志不记录请求头。
- 无埋点、无遥测。

---

## 运维者模式（可选）

如果你要运营一个多用户站点（注册登录 + 套餐配额 + 在线支付），使用完整编排：

```bash
cp .env.example .env   # 填写 JWT_SECRET_KEY、LLM_API_KEY 等
docker compose up -d
```

此时 `SINGLE_USER_MODE=0`，并可通过以下开关控制商业化能力：

| 环境变量 | 作用 |
|---|---|
| `SINGLE_USER_MODE` | `1`=单机免登录；`0`=完整 SaaS |
| `PAYMENT_ENABLED` | `0`=隐藏在线支付，走人工开通；`1`=开启微信/支付宝 |
| `CONTACT_WECHAT_ID` | 人工开通客服微信号 |
| `LLM_ALLOWED_HOSTS` | **托管场景必配**：BYOK 允许的厂商域名白名单（防 SSRF） |

> ⚠️ 托管场景务必配置 `LLM_ALLOWED_HOSTS`。用户能自定义 `base_url`，等于让你的服务器
> 替他发起请求；不加白名单可能被用来探测内网。

---

## 项目结构

```
├── backend/            # FastAPI 路由（library/extraction/comparison/chat/...）
├── src/
│   ├── domains/        # 领域包加载器（纯标准库）
│   ├── agents/         # LangGraph：抽取 / 对比 / 对话
│   ├── services/       # LLM 客户端、向量库、PDF、数据库、BYOK
│   └── config.py
├── domains/            # 领域包数据（ai-papers / legal-cases）
├── frontend/           # Vue 3 + Vite
├── tests/              # pytest
└── data/               # 运行时数据（不提交）
```

---

## 常见问题

**Q：必须联网吗？**
A：必须能访问你配置的 LLM / Embedding 接口，其余全部本地。

**Q：支持多少篇论文？**
A：单机模式无限制，受限于磁盘和你的模型额度。

**Q：换电脑怎么迁移？**
A：拷贝整个 `./data` 目录即可（含 PDF、数据库、向量库）。

**Q：为什么上传后搜不到内容？**
A：多半是向量模型没填或不支持。到「模型配置」检查向量模型是否可用。

---

## 参与贡献

欢迎 issue 与 PR。新增领域包是最容易的贡献方式——复制 `domains/ai-papers/` 改内容，
`python -m src.domains validate <name>` 通过即可提交。

```bash
python -m pytest tests -q        # 运行测试
cd frontend && npm run build     # 构建前端
```

---

## License

[Apache-2.0](LICENSE)
