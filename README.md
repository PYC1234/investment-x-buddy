# Investment X Buddy

Investment X Buddy 是面向个人投资研究者的 AI Agent 工作台。用户给出研究目标后，系统生成受控研究计划，在用户批准工具范围后执行任务，将数据整理为可追踪的 Evidence 和 Report，并记录成本、时延、检查点与失败状态。

> 当前代码支持受控研究、持久化后台执行、真实事件流、证据覆盖检查与重新审批的补充研究。行情、利润表和估值快照可使用扶摇接口；历史估值、同业、完整财务表及公告工具使用显式导入的公开资料。未配置的资料不会被伪造或自动补齐。所有 Fixture 数值均为 **DEMO DATA**。本次升级的配置、使用和限制见 [Agent 升级说明](docs/AGENT-UPGRADE.md)；本地实现与线上部署状态须分别验收。

## 界面预览

[![Investment X Buddy 贵州茅台估值与风险分析完整长图](docs/images/maotai-analysis.png)](docs/images/maotai-analysis.png)

贵州茅台估值与风险分析实际案例：从研究问题、估值指标、行情与财务图表，到完整报告、风险限制和证据引用；右侧展示 Agent 运行监控。点击图片查看原尺寸长图。数据来源与时点以证据记录为准，不构成投资建议。

## 解决的问题

普通聊天式研究容易混淆计划、数据来源和模型结论。Investment X Buddy 把研究过程拆成可观察的对象：目标属于 Thread，单次尝试属于 Run，计划步骤属于 Task，工具结果保存为 Evidence，最终报告作为 Artifact 展示。用户可以在执行前审查计划和工具权限，并在失败后查看事件与恢复点。

## 主要功能

- 研究线程、新建研究目标和历史记录界面
- Planner 生成结构化任务计划，显式等待审批
- Tool Registry 白名单与 Pydantic 参数校验
- Fixture / 扶摇 / 导入公开资料工具、Evidence 引用、字段与计算校验和确定性报告
- 暂停展示、拒绝、取消、失败、重试、部分完成和恢复入口
- Token、估算成本、工具时延和事件轨迹
- SQLite 保存 Thread、Run、Task、Evidence、Tool Call、Checkpoint、Memory 和带租约的后台任务队列
- 依赖图、受限并发、真实 SSE、覆盖检查、新版本补充计划与再次审批
- Demo Mode 与 FastAPI 模式的明确视觉区分
- PE、PB、ROE、价格和财务趋势可视化；Fixture 数据始终标为 DEMO DATA

### FinAgent 能力迁入

从 X Buddy 首页输入问题，多资产与知识查询沿用同一套工具审批、证据和追问流程。

| 示例输入 | 数据和结果 |
| --- | --- |
| 比较 BTC 和 ETH 最近 90 天的收益、波动和回撤 | Binance 已收盘现货 K 线，对齐时间后计算区间收益、年化波动、最大回撤和夏普比率 |
| BTC 当前价格和 24 小时成交量是多少？ | Binance 滚动 24 小时现货快照 |
| 2025-01-05 的 100 美元能换多少人民币？ | Frankfurter 参考汇率与实际公布日 |
| 美股 AAPL 近 30 个交易日走势，以及最近 EPS | Twelve Data 日线和每股收益，另支持报价与公司资料 |
| 夏普比率怎么计算？ | 检索 FinAgent 迁入的本地金融概念条目，报告附上知识原文 |

加密现货支持 BTC、ETH、SOL、BNB、ADA、XRP、DOGE 的 USDT 交易对，每次最多比较三项。美股需要在后端配置 `TWELVE_DATA_API_KEY`，可用字段取决于 API 权限。典型追问「近 30 天呢」可沿用当前标的并生成待审批的补查计划。知识库当前按词检索，未启用向量索引。

## Agent Harness

```text
Research Goal
    ↓
Planner ──→ Plan + Tasks ──→ Human Approval
                                  ↓
Tool Registry ←── Executor ──→ Evidence ──→ Report
                    │              │
                    ├─ Events      ├─ source / demo label
                    ├─ Checkpoint  └─ missing information
                    ├─ Stop Rules
                    └─ Recovery
```

Harness 采用轻量、可审计的服务层，而不是复杂编排框架。Planner 只能选择注册工具；Approval 绑定计划版本和允许的工具集合；Executor 在工具调用次数、执行轮数、重试次数和总时限内运行。详细说明见 [架构文档](docs/ARCHITECTURE.md)。

## 核心对象关系

| 对象 | 含义 | 当前落地 |
|---|---|---|
| Thread | 持续研究主题和研究偏好 | SQLite；包含多个 Run |
| Run | 一次从规划到报告的执行 | 状态、计划版本、用量、错误和报告 |
| Task | Run 内的有序工具任务 | 参数、状态、尝试次数、Evidence ID |
| Evidence | 工具结果及其来源 | 与 Task/Run 关联；分别标注 Fixture、扶摇或导入公开资料 |
| Artifact | 面向用户的研究成果 | 当前以 Report JSON 和前端报告视图呈现；未实现独立制品表或文件导出 |

## 技术栈

- 前端：Next.js App Router、TypeScript、Tailwind CSS、Recharts、Lucide、Radix UI
- 后端：FastAPI、Pydantic、HTTPX、SQLite
- Planner：DeepSeek JSON Planner；可切换 Fixture Planner
- 测试：Pytest、TypeScript、ESLint、Next.js production build、浏览器交互检查

## 目录

```text
XBuddy/
├─ frontend/              # Next.js 研究工作台
├─ backend/               # FastAPI Harness、SQLite 与测试
├─ docs/                  # 架构、部署、AI 开发与审计记录
├─ README.md
└─ SUBMISSION.md
```

## 本地运行

需要 Python、Node.js 和 npm。以下命令以 PowerShell 为例；先克隆仓库，然后从仓库根目录执行：

```powershell
git clone https://github.com/PYC1234/investment-x-buddy.git
Set-Location investment-x-buddy
```

### 后端（PowerShell）

```powershell
Set-Location .\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

健康检查：`http://127.0.0.1:8000/api/v1/health`；OpenAPI：`http://127.0.0.1:8000/docs`。

### 前端（在另一个 PowerShell 中，从仓库根目录执行）

```powershell
Set-Location .\frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```

访问 `http://127.0.0.1:3000`。

## 环境变量

公开仓库只提交变量名和安全示例，不提交真实密钥。

| 变量 | 位置 | 用途 |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | 前端 | FastAPI 公网或本地 Origin；不能放 API Key |
| `PLANNER_MODE` | 后端 | `fixture` 或 `deepseek` |
| `DEEPSEEK_API_KEY` | 后端秘密 | DeepSeek 认证 |
| `DEEPSEEK_BASE_URL` | 后端 | DeepSeek API Origin |
| `DEEPSEEK_MODEL` | 后端 | 模型 ID |
| `CORS_ORIGINS` | 后端 | 允许的前端 Origin JSON 数组 |
| `SQLITE_PATH` | 后端 | SQLite 文件路径 |
| `MAX_TOOL_CALLS`、`MAX_EXECUTION_ROUNDS`、`MAX_TOOL_RETRIES`、`RUN_TIMEOUT_SECONDS` | 后端 | 停止规则 |
| `DEEPSEEK_INPUT_COST_PER_1M`、`DEEPSEEK_OUTPUT_COST_PER_1M` | 后端 | 可选成本估算 |

`FUYAO_API_KEY` 和 `DATABASE_URL` 已作为配置入口保留，但实时金融数据和外部数据库尚未接入主链路。

## Demo Mode 与真实 API 模式

| | Demo Mode | FastAPI 模式 |
|---|---|---|
| 计划 | 前端本地状态机或后端 Fixture Planner | FastAPI；可配置 DeepSeek Planner |
| 金融数据 | 本地/后端 Fixture，强制标记 DEMO DATA | 当前工具仍是 Fixture；实时金融供应商未接通 |
| 持久化 | 前端会话状态 | 后端 SQLite |
| Evidence / Report | 演示视图 | FastAPI Evidence 与确定性 Report 接口 |
| 适用范围 | 展示 UI 和失败恢复交互 | Harness 联调与后端行为验证 |

即使使用 DeepSeek Planner，当前金融工具结果仍是 Fixture，不能称为真实市场研究。

## 测试状态

- 已记录通过：DeepSeek 基础文本、JSON Output、Tool Calling 三次最小验证，共 685 Token；虚拟金融工具未执行。详见 `docs/stage-0.5-verification.md`。
- 已记录通过：前端 TypeScript、ESLint、production build、Demo 状态机；浏览器检查覆盖 1440px、390px、审批、Trace、Evidence 弹窗和控制台错误检查。
- 已记录通过：Stage 3 前端 typecheck、lint、production build，后端 Pytest 11 项；Fixture Planner 的创建—审批—执行—Evidence—Report、事件和刷新恢复已完成本地端到端验证。
- 待验证：DeepSeek Planner 的云端全链路、Netlify/Render 部署和线上持久化。

## 已实现与未实现

已实现：结构化规划、显式审批、注册工具白名单、Fixture 执行、Evidence、确定性报告、事件轨迹、成本/时延字段、SQLite Memory/Checkpoint、失败与 PARTIAL 路径、响应式工作台。

未实现或待验收：实时金融数据、鉴权与多租户、分布式任务队列、持久化事件的实时 SSE、PostgreSQL 迁移、独立 Artifact 存储/导出，以及线上部署与验收。

## 部署

前端计划部署到 Netlify，后端部署到 Render。仓库根目录的 `netlify.toml` 已将 Base Directory 设为 `frontend`，前端为纯客户端静态应用，使用 `output: "export"` 静态导出并发布 `frontend/out`（`.next` 是构建缓存，不是可发布目录）。

公开地址：
- Web 产品：`https://relaxed-cuchufli-47f2fa.netlify.app/`（FastAPI 模式，已联通后端）
- 后端健康检查：`https://investment-x-buddy.onrender.com/api/v1/health`
- GitHub 仓库：`https://github.com/PYC1234/investment-x-buddy.git`

Render 后端使用 `PLANNER_MODE=fixture`（不配置任何 `DEEPSEEK_*` 密钥），因此零付费请求、所有数值强制标为 DEMO DATA。SQLite 只有在挂载持久磁盘并正确设置 `SQLITE_PATH` 时才能跨重启保留；免费实例为单 worker、非持久磁盘，跨重启不保证保留。Render 的 `Root Directory` 必须设为 `backend`（否则 `uvicorn app.main:app` 报 `No module named 'app'`）。完整步骤和验收清单见 [部署文档](docs/DEPLOYMENT.md)。
