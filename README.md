# Agent Platform（路线 A 骨架）

> **当前 One Agent 优化开发入口：**任何 Coding Agent 开始前先读 [AGENTS.md](AGENTS.md) 与 [DEVELOPMENT.md](DEVELOPMENT.md)。后者统一管理目标、架构、契约、验收及跨模型接续规则。以下定位与实现说明包含历史内容；本次优化以该入口指向的现行规范为准。

基于 **LangGraph（运行时）+ LangChain（组件层）+ 自研控制层** 的公司级多 Agent 平台骨架。
目标是先把"骨架能跑、结构不歪"这件事做出来，再往上长业务。

## 三条设计红线

1. **对话是视图，磁盘才是真相。** 每次进模型都从四层记忆现拼 payload，历史消息不直接进模型。
2. **只有 L2 允许压缩。** L0 宪法、L1 账本、L3 档案一律不经过摘要器，从结构上杜绝"压缩丢约束"。
3. **连续性是状态机问题。** 靠 `.agent/` + checkpoint 恢复，不靠对话续命。

## 目录

```
src/apcore/
  settings.py        配置与路径（YAML 管预算，环境变量管凭证）
  models.py          模型注册表、OpenAI 兼容适配、路由、成本核算、计价护栏
  catalog.py         服务来源 / 模型目录（网页下拉框的数据源）
  credentials.py     运行时凭证：内存态默认、脱敏回显、按需落 .env
  memory/layers.py   四层记忆读写、决策/证伪追加、约束台账、产物登记、L3 归档
  memory/promote.py  用户约束识别：硬性措辞入账、偏好只报告、指纹去重
  textnorm.py        文本归一化 / 包含判断 / 指纹：运行时与评测共用一把尺子
  memory/assemble.py 上下文装配 + 工具结果遮蔽 + token 估算
  memory/compress.py 五级压缩阶梯 + 结构化摘要卡 + 摘要验收
  memory/quality.py  压缩质量判定：红线/一般级/合格，收益按「量 × 质」算
  graph.py           LangGraph 主图（compress → agent → tools）
  checkpoint/        SQLite 持久化 checkpointer、审计快照、任务回放
  subagents/         子 Agent 委派子图（编码 / 评审 / 测试）
  tools.py           受控文件读写、受控 shell、账本写入、子 Agent 委派工具
  sandbox.py         工具沙箱判定：自动放行 / 等人批 / 直接拒绝
  approvals.py       人工审批：待批清单落盘、批决、挂起与恢复
  grants.py          授权能力名（可改项目 / 可委派子任务）
  tool_gate.py       闸门：一轮工具调用怎么分流怎么执行
  mcp.py             外部 MCP 服务器接入：连上、取工具、包成同步工具
  observability.py   可观测与熔断：按节点记账、缓存读写计价、三种熔断的判定
  trace.py           JSONL 追踪
  eval/              压缩保真度评测集（spec / redact / cases / judge / runner / report / selftest）
  contract.py        对外接口契约：请求/响应/错误/事件的唯一事实源（v1）
  tenancy.py         多租户与权限隔离：身份判定、数据目录归属、跨租户可见性
  audit.py           统一审计流水与脱敏体检：留痕、脱敏、密钥泄露扫描
  tenant_admin.py    租户治理：叠加配置、新建/停用/启用、绑预算档案
  tokens.py          访问令牌：签发、吊销、有效期、只存哈希、审计留痕
  service.py         业务门面：HTTP 与对外 SDK 共用的那一层
  sdk/               对外统一 SDK（client / errors / events）：跨进程 HTTP 客户端 + 进程内客户端
  webui.py + static/console.html + static/ap-client.js  Web 控制台（对话 / 模型接入 / 回放 / 人工批准）
  api.py             HTTP 层：鉴权 + 门面 + 契约三层，/v1/* 按契约暴露
  cli.py             init / doctor / run / status / threads / snapshot / replay / resume / console / eval / approvals / approve / constraints / tokens / constitution / tenants / audit / scenarios
  core_boundary.py   核心运行时清单：核心不得 import 适配层（接缝面不算核心）
  adapters/          适配层：把外部专业系统接进来（目前有 maef/）
```

另有 `config/sandbox.yaml` 存放沙箱规则（唯一事实源）、`config/mcp.yaml` 存放 MCP 服务器接入方式、
`config/tenants.yaml` 存放租户定义（唯一事实源）、`config/scenarios.yaml` 存放场景（作用域）配置、
`config/maef.yaml` 存放 MAEF 适配层的命令路径与超时，
`examples/mcp_demo_server.py` 是自带的演示 MCP 服务器。

另有 `eval/samples/real/` 存放脱敏后的真实轨迹样本（进版本管理，当回归基线用）、
`docs/eval/compression.md` 与 `docs/eval/compression.json` 存放评测基线报告。

## 快速开始

```powershell
pwsh -File scripts\verify.ps1                        # 建环境 + 装依赖 + 离线自检 + 回归
.\.venv\Scripts\python.exe -m apcore.cli run "任意任务" --dry   # 假模型干跑，验证循环闭环
Copy-Item .env.example .env                          # 填凭证
.\.venv\Scripts\python.exe -m apcore.cli run "梳理 src 下的模块依赖"
```

## 依赖版本口径

- `pyproject.toml`：下界 = 实测通过的版本，上界 = 下个大版本之前（例如 `langgraph>=1.2.24,<2`）。
- `requirements.lock.txt`：精确锁定 74 个包的实际版本，新机器照此安装即可复现同一环境。
- `doctor` 第 10 项逐项比对"锁文件 vs 当前环境"，**版本漂移即 FAIL**，并给出刷新命令。
- `doctor` 第 11 项核对模型目录与密钥脱敏，**目录为空或脱敏失效即 FAIL**。
- 升级流程：`pip install -U <包名>` → `python scripts\make_lock.py` → 跑 `doctor` 与 `pytest`。

当前基线：langgraph 1.2.24 / langchain-core 1.8.5 / langchain-openai 1.8.5 / langgraph-checkpoint 4.3.2 / langgraph-checkpoint-sqlite 3.1.3 / mcp 1.30.0 / langchain-mcp-adapters 0.3.2 / pydantic 2.14.4 / fastapi 0.165.0 / pytest 9.2.0（均为 PyPI 当前最新稳定版）。

API：

```powershell
.\.venv\Scripts\python.exe -m uvicorn apcore.api:app --port 8000
```

## Web 控制台（看得见的 Agent 窗口）

```powershell
.\.venv\Scripts\python.exe -m apcore.cli console --port 8000
# 浏览器打开 http://127.0.0.1:8000/
```

页面能做的事：

- **选服务来源和模型**：下拉里是 `config/models.yaml` 配好的来源（MiniMax / 阿里云百炼 / 本地 Ollama），
  外加一个「自定义」入口——任意 OpenAI 兼容服务，填地址 + 模型名就能用，不用改配置文件；
- **填 API Key 并测试**：填完点「测试连接」，会真发一个最小请求验证"地址 + 密钥 + 模型名"三件事，
  通不通几毫秒内就返回，错误原样透出（比如 401 说清是密钥问题还是地址问题）；
- **聊天**：底部输入框直接对话，支持多轮（同一个对话会一直累积上下文）；
- **看过程**：对话与工具调用按轮次铺开，底部实时显示步数、工具轮数、本轮载荷 token；
- **回放**：切到「回放」页看整个任务的 checkpoint 时间线与埋点事件；
- **人工批准**：左侧「等待批准」面板列出 Agent 想做的改动，批准或拒绝，批准后自动续跑；
- **治理面板**：切到「约束 / 令牌 / 审计 / 租户」标签，能查台账、签发吊销令牌、
  看审计流水、停用启用租户（详见下文「Web 控制台的治理面板」）。

两个开关：

- 「允许 Agent 调工具」——关掉是纯聊天（模型不挂工具），打开是 Agent 模式（能读写文件、跑命令）；
- 「离线假模型」——用假模型跑，不联网不花钱，用于演示与自检。

实现要点：原生 JS + 本服务的薄客户端（`static/ap-client.js`），不引任何 CDN，内网/离线可用；
页面只做渲染，请求统一按接口契约走 `/v1/*`；页面读的是 checkpoint 里的
真实状态（磁盘是真相），不另存一份对话；实时性靠 SSE 推送。

![控制台](docs/console.jpg)

### API Key 怎么存（安全边界）

- **默认只存内存**：进程重启即失效，不落盘、不进状态库、不进日志；
- **回显只给掩码**：任何接口都不会把明文 Key 返给前端；
- **落盘必须显式勾选**：只有你在页面上勾了「记住这个 Key」，才会写进 `.env`（`.env` 已被版本管理忽略，永远不会被提交）。

### 网页上选了就一定用这个模型

选了模型之后，这条对话会被**钉死**在该模型上，不会被按载荷大小的自动路由换掉——
路由只在"你没指定模型"时才生效。

## 子 Agent 委派

主 Agent 通过工具 `delegate_task` 把子任务交给独立子 Agent（编码 / 代码评审 / 测试）：

```
delegate_task(role="coder", objective="…", acceptance="…", inputs="…", constraints="…")
```

- **上下文隔离**：子 Agent 看不到主图对话，但一定看得到 L0 宪法与 L1 账本；
- **独立预算**：每个角色在 `config/budgets.yaml` 里有自己的预算档案，闸门焊在调模型之前；
- **独立状态**：子图状态写在 `sub-<父任务>-<子任务号>` 线程，可单独回放与审计；
- **深度封顶**：子 Agent 的工具集里没有委派工具，不会无限下派；
- **回执限长**：回给主 Agent 的结构化回执受 `subagent_return_tokens` 约束，不灌爆主上下文。

## 安全沙箱与人工审批

**Agent 唯一能对外动手的通道是工具，所以防线必须落在代码里，而不是提示词里。**
沙箱层（`src/apcore/sandbox.py` + `src/apcore/tool_gate.py`）在每次工具调用前判定一次，
三种结果：

| 判定 | 含义 | 例子 |
|---|---|---|
| **自动放行** | 不改任何东西，直接执行 | 读文件、看 git 状态、跑测试、写决策日志 |
| **等人批准** | 会改东西，先问人 | 写文件、改 git 历史、装包、委派子任务 |
| **直接拒绝** | 高危动作，不给授权的机会 | `rm -rf`、`git push`、格式化磁盘、删注册表 |

三条口径写在 `config/sandbox.yaml` 里（唯一事实源，改规则不用改代码）：

1. **只读免审**——`run_shell` 按 `&&` / `||` / `;` / `|` 拆段，每一段都必须是只读命令才放行；
2. **改动必审**——写文件、装包、改 git、委派子任务，先挂起等人批；
3. **未登记的工具按最严处理**——我们不知道它会干什么，就不能默认信任。
   这条同时是将来 MCP 工具进来的那道门：外部工具一律从同一个口子进，一样受管控。

**审批发生在动手之前。** 用 LangGraph 的 `interrupt()` 实现：图在工具节点里挂起，
工具一次都没跑过，状态存进 checkpoint；人给了答复再从挂起处继续。
待批清单落盘在 `.agent/state/approvals.json`，批了什么、谁批的都留痕（兼审计）。

```powershell
.\.venv\Scripts\python.exe -m apcore.cli run "任务" --thread t1     # 跑到要审批的动作就挂起
.\.venv\Scripts\python.exe -m apcore.cli approvals                 # 看有哪些在等批
.\.venv\Scripts\python.exe -m apcore.cli approvals --thread t1     # 只看某个任务
.\.venv\Scripts\python.exe -m apcore.cli approve ap-xxxx --approve # 批（--reject 拒绝）
.\.venv\Scripts\python.exe -m apcore.cli resume t1                 # 批完接着跑
```

Web 控制台左侧有「等待批准」面板，批准/拒绝后自动续跑；接口是
`GET /api/approvals`、`POST /api/approvals/{id}`、`POST /runs/{thread}/resume`。

几条容易忽略但很关键的语义：

- **授权一次就作废**——批过的动作执行完，结论即失效；同一个动作再提出来要重新批，
  否则批一次就变成永久通行证。
- **人还没批就恢复，不会默认当成拒绝**——继续挂着等答复。
  把人还没看过的高危动作直接判死是更糟的错误。
- **高危命令不受授权影响**——批了也没用，直接拒绝。
- **子 Agent 拿不到人**：只读放行；改动类要么凭父级授权放行，
  要么退回并说明"需人工批准，请交回主任务"。

`doctor` 第 14 项会自检整条链路：只读放行、改动需审、高危直拒、未登记最严、
授权放行、待批清单位置，以及"挂起 → 批准 → 恢复 → 工具真的执行了"。

### 场景（作用域）：一份配置决定这一轮能用哪些能力

同一套骨架要服务不同领域。有的领域 Agent 该自己动手改文件；
有的领域（MAEF 场景）Agent 的活只到"准备好并提交材料"为止——
写文件、通用 shell、自己派子 Agent 这三样必须**卸掉**，
否则就变成 MAEF 之外第二套 coder/reviewer，主人看不见。

**靠配置关，不靠提示词叮嘱**——模型不听叮嘱，配置才作数。做法是两层：

1. 被收掉的工具**根本不绑给模型**（模型看不见它，不会去试）；
2. 闸门里**照样拒**（万一有人硬塞进来，包括额外注入的工具与外部 MCP）。

配置写在 `config/scenarios.yaml`：

```yaml
scenarios:
  default:
    description: "默认场景：能力不额外收放"
  maef:
    description: "MAEF 场景：只准备与提交材料，动手全归 MAEF"
    deny_tools: [write_file, run_shell, delegate_task]
```

三层作用域的优先级是 **作用域 > 租户 > 全局**：

| 层 | 配置在哪 | 管什么 |
|---|---|---|
| 全局 | `config/sandbox.yaml` | 所有租户的默认口径 |
| 租户 | `config/tenants.yaml` 的 `tenants.<id>.sandbox` | 这个租户收紧或放开 |
| **作用域（场景）** | `config/scenarios.yaml` 的 `scenarios.<名>` | **这一轮任务**能用哪些能力 |

但**"禁止"是粘的**：任何一层写了禁止，最终就是禁止——作用域不能把上层的禁止放开。
收能力永远比放能力容易。

```powershell
ap scenarios                                  # 看有哪些场景、各自收了什么
ap run "任务" --scenario maef                 # 这一轮按 MAEF 场景的能力边界跑
```

场景名会记进**运行凭据**（随状态落盘），续跑时按原来的场景恢复，
同一轮次不换场景。子 Agent 沿用父任务的能力边界——父任务收掉的工具它也拿不到。

`doctor` 第 37 项自检：MAEF 场景拒那三个工具、只读工具不误伤、
作用域盖住租户、禁止是粘的、被收的工具不绑给模型。

## 适配层：把外部专业系统接进来（只翻译，不判定）

核心不认识任何具体领域。接一个新领域 = **加一个适配层 + 加一份场景配置**，
核心零改动。

```
src/apcore/            核心运行时（状态 / 记忆 / 契约 / 图）——不认识领域
src/apcore/adapters/   适配层：一个领域一个子包（目前有 maef/）
```

**一条硬纪律：核心运行时不得 import 适配层。** 领域概念一旦漏进核心，
换领域就要动核心，泛化就成了口号。CLI / HTTP / 控制台 / 自检属于"接缝面"——
它们本来就要把各领域能力露给人看，按需 import 适配层是对的，
但只能**转发**，不能把领域判定写进核心逻辑里。
清单在 `src/apcore/core_boundary.py`，`doctor` 第 38 项会自查。

### MAEF 适配层（数字分身那一路）

`src/apcore/adapters/maef/` 只做四件事：**拼命令 → 跑进程 → 解析输出 → 分类结果**。

- **进程外**调 `node <MAEF 仓库>/packages/maef-cli/dist/cli.js <command> ...`，
  不嵌进 MAEF 内部函数，不改 MAEF 任何文件；
- 只解析 **stdout** 的 JSON；**stderr 一律忽略**（Node 的 SQLite 实验性警告
  打在那里，它不是失败信号）；
- 退出码统一口径：`0` 成功 / `1` 这一轮没跑完 / `2` 用法错 / `3` 拒绝或没读到；
  **1 与 3 都是合法结果**，如实呈报，**绝不自行重试**（重发等于把一次尝试变成两次）。

命令名与参数以 `docs/plans/2026-11-27-MAEF调用面备忘.md` 为准（只读核对 MAEF CLI 的结果），
**不得凭本文臆造参数**。CLI 路径配在 `config/maef.yaml` 的 `maef.cli_path`
（或环境变量 `AP_MAEF_CLI`）。

四条纪律由 MAEF 侧保证，适配层只能继承、不能削弱：

| 纪律 | 意思 |
|---|---|
| **目标在创建时绑定** | 调用方只能报操作名与决定引用，请求不可能指向别的轮次 |
| **决定一次性消费** | 跨进程也只消费一次 |
| **报告只读** | 读报告不重新计数、不重新判定 |
| **轮次不可重发** | 同一轮次只有一次尝试，`resume` 不消耗第二次 |

### 入口契约：每个入口能传什么、不能做什么、失败意味着什么

方案第 4.1 节的表格在 `src/apcore/adapters/maef/entries.py` 里落成了代码。
每个入口都写清三件事，**并且"不能做什么"由代码执行，不靠调用方自觉**：

| 入口 | 真实命令 | 能传什么 | 不能做什么 | 失败语义 |
|---|---|---|---|---|
| package | `work-loop package --profile --run-id --project-dir …` | 常设授权档、任务卡、运行时、模型路线、两个端口 | 不得自己编造授权档与任务卡（`--task-ref` 必填） | 材料不齐 → 呈报缺口（不重跑） |
| prepare | `work-loop prepare --spec --request` | **JSON 轮次配置草案**（`package` 写的）、**原话文本文件** | 不得改写原话；`--role-models` 与 `--provider/--model` 不能同时给；模型选择必须写来源 | 材料不齐 → 补齐请求（不重跑） |
| approval | `work-loop approval --spec --owner-words --answer-source --out` | 冻结的轮次配置、**主人的原话文件**、答案来源 | 不得由助手代签主人的批准；不得覆盖已存在的记录 | 批准记录写不出来 → 呈报（不重跑） |
| plan | `work-loop plan --spec --approval` | 材料引用 | 不得指定实现细节 | 计划失败 → 呈报 |
| run | `work-loop run --spec --approval` | 材料引用 | 不得自行重发 | 失败/被拒 → **合法结果**，如实呈报 |
| resume | `work-loop resume --spec --approval --note` | 原轮次标识 ＋ 主人的话（必填） | 不得新建轮次替代；不带主人的话不许续跑 | 不可恢复 → 保留现场并呈报 |
| report | `work-loop report --spec [--run-id]` | 轮次标识 | 不得改写结论 | 读取失败 → 呈报 |
| report-digest | `work-loop report-digest --spec [--run-id]` | 轮次标识 | 不得当作最终结论 | 同上 |
| build-context | `build-context --project (--task｜--ac)` | 任务/验收条目引用 | 不得当作无限上下文 | 取不到 → 呈报缺口 |
| build-handoff | `build-handoff --project [--task] [--spec]` | 轮次标识 | 不得改写工程事实 | 取不到 → 呈报缺口 |
| build-gate | `build-gate --project [--run-id]` | 项目/轮次标识 | 不得当作"通过"的默认前提（读不到 ≠ 通过） | 读不到 → 呈报 |
| build-control | `build-control report｜resume｜decision-draft --spec` | 操作名 ＋ 决定引用 | **不得指向别的轮次**；**不得指定决定来源** | 决定已消费 → 明确报"已消费" |

**不合规的请求在本地就拦下，一个字都不发出去**：

- 禁止的参数（`--approvals-dir` 决定来源）→ 报错并说明为什么，请求不发；
- 缺必填（resume 没带主人的话）→ 报错，请求不发；
- 互斥冲突（`--role-models` 与 `--provider` 同时给）→ 报错，请求不发。

被拦下的调用会标成"**没有真的调 MAEF**"（`result.called` 为假），
所以它**不算一次尝试**，不会污染"同一轮次只有一次尝试"的账。

读类入口（report / report-digest / evidence / status）会**明确要 JSON**
（`--format json`），否则 MAEF 给的是文本渲染，解析会落空。

**离线可跑**：没装 MAEF 时用**假 MAEF 替身**（`fake.py`）跑通全链路。
替身与真身**共用同一份入口契约**（同样的参数检查、同样的命令名），
所以替身不会比真身宽松，两边的代码路径都能验证。

`doctor` 第 38 项自检：替身上跑通一轮、退出码分类对、被拒与没跑完不重试、
一次尝试、resume 不消耗第二次、决定一次性、报告只读、读不到报告 ≠ 通过、
原话与口径仍可分辨、核心运行时没有对适配层的依赖。

`doctor` 第 39 项自检：每个入口都有三句话、禁止的参数与缺的必填本地就拦下、
命令与参数跟 MAEF CLI 现状一致、读类入口明确要 JSON。

### 需求保真：原话与补齐分开（prepare 之后仍可分辨）

真实 MAEF 的 `prepare` 要的是**一个 JSON 轮次配置 ＋ 一个原话文件**。
轮次配置那份**不是我们写的**——它由 MAEF 的 `package` 按常设授权档生成，
我们自己造一份交上去会被真实 MAEF 直接拒。所以提交材料只有**我们自己写的那一份原话文件**，
里面把原话与补齐分成两块：

| 块 | 是什么 | 规矩 |
|---|---|---|
| **原始需求（逐字，未改写）** | 主人说的话 | 一个字符都不改，不润色、不夹带执行指令 |
| **补齐说明**（One Agent 整理，不是主人的原话） | 缺的事实性缺口 | 每条都要写清缺的是什么、补的是什么、**依据是什么** |

补齐用固定前缀标注（`【补齐】`），所以冻结之后回读时仍然**逐条可分辨**，
哪句是主人说的、哪句是补的不会混。

**补齐只许补事实，不许补方向。** 这条在**提交前**就拦：

- 补齐必须有**依据**——没有依据的"补"就是替主人做方向决定，直接拒；
- 补齐的**类别**必须在允许清单里（文件路径 / 事实 / 来源引用 / 缺失信息 / 验收条件），
  方向与取舍由主人定。

提交给 MAEF 冻结之后，读回来核对的**是 MAEF 写出来的文件**
（受管任务正文、受管配置、冻结的轮次配置），不是把我们提交前的文件读一遍就报"保真通过"：
原话是不是逐字在里面、补齐是不是一条不少一条不乱、绑的是不是主人要的那张任务卡。
对不上就是"没提交成功"，不会装作提交好了。

核对比的是"**同一段话**"，不是"同一串字节"：真实 MAEF 在受管任务正文文件里写 `\n`、
在受管配置里写 `\r\n`，逐字比字节会把真的那一轮判成"不一致"——
那是核验太苛，不是 MAEF 改写了正文。

接口层（`RunRequest`）有这两条通道：`request_text`（原话）、`gaps`（补齐清单），
每条补齐都要带 `kind` / `missing` / `filled` / `basis`。
核心层只管"每条补齐必须有依据"这条通用纪律；某一领域还要更严的，由那一层自己的契约把关
（核心不认识领域，不 import 适配层）。

`doctor` 第 40 项自检：原话逐字落盘、每条补齐都标注、缺依据与方向类补齐在提交前就拒、
冻结后读回来仍可分辨。

### 决定一次性消费 + 失败不重试（Agent 侧的护栏）

Agent 自己要守住两件事，都写在 `src/apcore/adapters/maef/ledger.py`：

| 纪律 | 怎么做 |
|---|---|
| **决定只消费一次** | 同一个决定第二次提 → **本地就拒，请求一个字节都不发出去**（结果标"已消费"） |
| **失败不重试** | 失败、没跑完、被拒、超时都是**发过了** → 如实呈报，**不重发、不新建轮次** |

台账落在租户自己的 `<租户目录>/state/maef/ledger.json`，里面**只有"我发过什么"**
（引用与摘要），**没有结论、没有审批**——工程事实与结论仍然只有 MAEF 一个来源，
所以这不是第二套账本，是**防重复发送的护栏**。

决定已消费这件事**跨进程记住**：进程重启不会把同一个决定再提一遍。
键跟着决定的**内容**走（跟 MAEF 同一口径：锁跟内容走、不跟文件名走），
所以改过内容的决定算新决定，同名不同内容不会互相顶掉。

本地拦下的请求（参数不合规）**不算一次消费**——根本没发出去的东西不算用过。

台账写不下去时**不崩**：结果照实呈报，附一句"台账写入失败"的警告。

`doctor` 第 41 项自检：同一决定第二次本地就拒、请求不发；失败/被拒/超时都不重试；
台账跨进程记住已消费的决定，且只记"发过什么"不记结论。

### 执行句柄与对账（超时先查原轮次，不新建轮次）

Coding 任务可能跑很久，超时或进程重启之后要能回答"它跑到哪了"。
Agent 侧存一份**轮次引用台账**（`<租户目录>/state/maef/handles.json`）：

| 台账里有什么 | 说明 |
|---|---|
| 轮次号 | MAEF 给的 `run_id` |
| 材料摘要 | 冻结材料的指纹 |
| 最后观察到的状态 | 跑 / 已出结论 / 被拒 / 未知 |
| 证据位置 | MAEF 那边的指针 |

台账里**只有引用**——没有结论、没有报告正文。结论仍然只有 MAEF 一个来源，
Agent 侧的台账只是"指路牌"：指着 MAEF 说"去看这一轮"。

超时的处理顺序是固定的：

1. **先查原轮次**（`status` 只读），不新建轮次重发；
2. 状态**读不到** → 如实说"未知，保留现场"，**不判定成功也不判定失败**，等下一次对账；
3. 对账结果记回台账，下次接着看。

句柄落盘，**换进程还在**：重启之后不会丢轮次、也不会误以为要重跑一遍。

`doctor` 第 42 项自检：轮次引用落盘、换进程还在；超时之后走原轮次不新建轮次；
状态读不到就说未知并保留现场；台账里只有引用，没有结论。

### 数字分身：出口与界面（一个门面，四处出口）

到这里 MAEF 适配层的**能力**都齐了，但主人还"看不见"。这一阶段补的是出口：
把适配层收成**一个门面**（`src/apcore/adapters/maef/portal.py`），门面把一轮的每个动作都收进来：

| 门面动作 | 做什么 | 主人看到什么 |
|---|---|---|
| **发起** | 备料（`package` 出轮次配置草案）→ 冻结（`prepare`）→ **读 MAEF 写的文件核对** | 冻结成功/被拒、回读核对是否一致、绑上了哪张任务卡与哪些验收条目 |
| **批准** | 生成批准记录（绑定**主人的原话**，助手不代签） | 批准记录落盘位置、覆盖了哪些动作 |
| **计划** | 无副作用地检查这一轮 | 能不能跑、缺什么 |
| **执行** | 跑一次尝试（同一轮次只有一次） | 跑成功 / 被拒 / 没跑完（**合法结果**，如实呈报） |
| **续跑** | 把主人的话交回**同一轮次** | 续到了哪一步 |
| **看轮次状态** | 轮次引用台账 ＋ 对账（先查原轮次） | 这一轮跑到哪了、证据在哪 |
| **看待决事项** | 还没出结论的轮次 | 一句话说明为什么还没完 |
| **呈报缺口** | 材料里标出来的每一条补齐 | 缺什么、补什么、依据是什么 |

**待决的口径只有一条：没有结论就算待决**（包括状态未知）——
读不到不是"没问题"，是"还不知道"，得等人看一眼。

**四处出口说的是同一套话**（门面是唯一实现，谁也不另写一套）：

| 出口 | 怎么用 |
|---|---|
| **HTTP** | `POST /v1/maef/submit`、`POST /v1/maef/rounds/{round_key}/approval`、`/plan`、`/run`、`/resume`、`GET /v1/maef/rounds/{round_key}/status`、`GET /v1/maef/rounds`、`/rounds/{round_key}`、`/pending`、`/gaps`、`/entries`、`/actions` |
| **SDK** | `ApcoreClient`（走网络）与 `LocalClient`（进程内）各有同一组方法，返回结构一致 |
| **控制台** | "数字分身"标签页：发起、待决事项、轮次、呈报缺口四块（批准 / 计划 / 执行 / 续跑 / 查状态都在面板上） |
| **命令行** | `ap twin submit / approval / plan / run / resume / status / rounds / round / pending / gaps / entries` |

接口全挂 `/v1/*`——**没有另起一套平行协议**，也不新增权限档：
发起要 `run`，看要 `read`，还是既有那两档。

命令行示例：

```powershell
# 发起：原话逐字给，补齐写清缺什么/补什么/依据什么
.\.venv\Scripts\python.exe -m apcore.cli twin submit `
  --request "把登录页按钮改成品牌色，并补一条回归测试。" `
  --gap "文件路径|登录页在哪个文件|src/web/login.tsx|项目目录结构"

# 看轮次 / 待决 / 缺口 / 入口清单
.\.venv\Scripts\python.exe -m apcore.cli twin rounds
.\.venv\Scripts\python.exe -m apcore.cli twin pending
.\.venv\Scripts\python.exe -m apcore.cli twin gaps
.\.venv\Scripts\python.exe -m apcore.cli twin entries
```

**一轮真实运行还需要主人那边的输入**（常设授权档、任务卡、原生运行时、指令文件、
模型路线、两个端口…）。这些不是助手能编出来的：写在 `config/maef.yaml` 的 `maef.round:` 下面，
**默认全部留空**（＝没配）。留空不是占位值，是"如实报缺"——
发起时缺哪一项，就报"缺这一轮运行的输入：xxx"，不拿假值凑。
每一项也可以在发起请求时逐项覆盖。

**离线也能跑**：设 `AP_MAEF_OFFLINE=1` 或把 `config/maef.yaml` 的 `maef.offline` 设为 `true`，
就换成离线替身——不装 MAEF、不花钱也能把面板和接口验完。
替身与真身**共用同一份入口契约**，不会比真身宽松。

`doctor` 第 43 项自检：HTTP 十二个接口可用、SDK 两个实现结构一致、控制台有数字分身面板、
权限档仍是 run/read 两档没新增、接口全挂 `/v1/*` 没另起平行协议。

### 预授权：身份 ≠ 授权

"是谁在说话"只说明**谁**，不说明**准不准做**。主人可以事先划一块授权：
"这类事你可以自己去做，做到 X 为止"。这块授权必须**记下来**——
否则事后没人说得清"当时到底准没准"（事后追认 ≠ 当时授权）。

这一层是**领域无关**的（`src/apcore/preauth.py`）：它只认四个通用字段，
**缺一项就不算授权**（不留"默认授权"的后门）：

| 字段 | 是什么 | 例子 |
|---|---|---|
| **范围** | 这次授权管哪些动作 | 动作名由各领域自己定义（MAEF 那边形如 `maef.submit`），核心不认识这些名字 |
| **期限** | 到什么时候为止 | 到期即失效，**不自动续期** |
| **预算** | 最多做几次、最多花多少 | 至少填一项上限（次数或金额）——不限预算的授权等于没有预算 |
| **来源** | 这份授权从哪来 | 主人原话、工单号、合同条款 |

**登记 ≠ 放行**：登记只是记下来；真正放行的是**每次动作都校验**——
超范围、过期、超预算、已撤销，一律**本地就拒**（请求一个字节都不发出去），
并如实呈报理由（说人话：主人要能一眼看出"哪一项不满足"）。

范围匹配支持 `*`（全放）与 `x.*`（某个前缀），其它**全等**——
不做前缀猜测，避免"看起来像"就放行。

台账落租户自己的 `state/preauth.json`：跨进程、跨重启都在；撤销立刻生效。
各租户各记各的、编号各算各的，互不可见。

### 额度怎么扣：预留 → 结算（并发只放行一次）

额度不是"事后记一笔"，是**执行权在那一刻取得**：

1. **预留**：动作开始前先把额度占住（`reserve`），拿到一张预留凭据；
2. **结算**：动作跑完再按实际消耗结算（`settle`）：
   - 请求**根本没发出去** → 释放，额度还回去；
   - 跑完了但**结果读不到** → **不返还**（它可能已经花掉了）；
3. 预留用**跨进程文件锁**（Windows `msvcrt.locking` / POSIX `fcntl.flock`）＋线程锁保护：
   同一台机器上两个进程抢同一份额度，**只有一次能放行**。

次数、金额、token 是**三种分开的计量**，各有自己的上限与算法，不互相折算。

**费用未知 ≠ 零元。** `cost_cny=None` 的意思是"这次动作多少钱还不知道"：
- 只有**金额上限**而费用未知 → **不放行**（没有可靠依据的上限等于没有上限）；
- 有**次数上限** → 放行，但记一笔"费用未知的调用次数"，如实呈报。

期限**统一带时区**：不带时区的按本机时区解释；`now >= deadline` 就是到期，
到期即失效，不自动续期。撤销与预留**同一把锁**——撤销之后立刻不认。

**各授权的额度各算各的**：预留号在整个台账里唯一，结算时还要**核对这份预留
属于哪份授权**。两份授权都从 `RS-0001` 起号会撞——结算落到另一份头上，
那一份的额度就永远占着（表现为"额度凭空少了一次"）。

### 授权有两条道：预授权 与 当场批准

| 道 | 是什么 | 什么时候用 |
|---|---|---|
| **预授权**（`preauth_id`） | 事先划好的一块授权：范围 / 期限 / 预算 / 来源 | 主人说"这类事你可以自己去做" |
| **当场批准**（`owner_approval`） | 主人这一次的点头：原话 + 来源 + 范围 + 决定时间 | 这一次的事，当场批 |

**给了 `preauth_id` 不等于当场批准**——两者是两条独立的道。
两个都没有时，结论是"**没有授权**"，而不是"默认允许"。
当场批准的范围必须**覆盖这个动作**，否则本地拒。

登记/撤销要"批准"权限；用授权去跑一轮要"运行"权限。

四处出口跟数字分身一样是同一套话：

| 出口 | 怎么用 |
|---|---|
| **HTTP** | `GET /v1/preauths`、`POST /v1/preauths`、`POST /v1/preauths/{id}/revoke`、`POST /v1/preauths/check` |
| **SDK** | `preauth_list` / `preauth_register` / `preauth_revoke` / `preauth_check`（两个实现语义一致） |
| **控制台** | "预授权"标签页：登记、看、撤销 |
| **命令行** | `ap preauth list \| add \| revoke \| check` |

权限档沿用既有的 `read`（看）与 `approve`（登记/撤销），**没新增**。

凭授权发起一次：

```powershell
# 先登记一份授权（范围/期限/预算/来源四项齐全）
.\.venv\Scripts\python.exe -m apcore.cli preauth add `
  --scope "maef.submit" --expires-at "2026-12-31" `
  --source "主人原话" --max-calls 5

# 再凭它发起（这份授权不覆盖 maef.submit 的话，本地就拒，请求不发）
.\.venv\Scripts\python.exe -m apcore.cli twin submit `
  --request "把登录页按钮改成品牌色。" --preauth "PA-01"
```

`doctor` 第 44 项自检：缺范围/期限/预算/来源都拒；登记内容可回读；
超范围、过期、预算用尽、已撤销一律本地拒且请求不发；台账落租户目录跨进程还在。

## MCP 工具接入（外部工具从同一个口子进）

外部 MCP 服务器是别人写的，我们不知道它的工具到底会干什么——所以它们**不走后门**，
和内置工具走**同一道沙箱闸门**，口径也一样。

```yaml
# config/mcp.yaml —— 连哪个服务器、怎么连
servers:
  filesystem:
    enabled: true
    transport: stdio          # stdio 起本地子进程 / http 走远端
    command: npx
    args: ["-y", "@modelcontextprotocol/server-filesystem", "."]
```

```yaml
# config/sandbox.yaml —— 每个外部工具的管控口径（唯一事实源）
mcp:
  filesystem:
    read_file:
      action: allow
      reason: "只读项目内文件，不改任何状态"
    write_file:
      action: approve
      reason: "会改动项目文件，需要人工确认"
      grant: write
```

- **工具带命名空间**：外部工具暴露成 `mcp__<服务器>__<工具>`，不会和内置工具撞名
  （外部服务器很常见地提供 `read_file` 这种名字）；
- **没登记的外部工具按最严口径处理**（要审批）——服务器里多出来的工具我们没审过，
  不能默认信任；
- **审批口径完全一致**：只读的直接放行，改动的挂起等人批，批完才真的调外部服务器；
- 服务器连不上只记一条 trace，**不让整轮任务崩掉**。

看一眼当前接了哪些服务器、每个工具什么口径：

```powershell
.\.venv\Scripts\python.exe -m apcore.cli mcp
```

`doctor` 第 15 项会真起一个子进程走一遍 MCP 协议，验证：连得上、工具带命名空间、
只读免审、改动必审、未登记最严，以及"挂起 → 批准 → 恢复 → 真的调到了外部服务器"。

仓库自带一个演示服务器 `examples/mcp_demo_server.py`（一个只读回显工具 + 一个写文件工具），
默认不启用；要用就在 `config/mcp.yaml` 里把它打开，并在 `sandbox.yaml` 里登记它的口径。

## 看得见的成本与该停就停（可观测 + 熔断）

钱花在哪、什么时候该停下来，都写死在代码里，不靠人盯。

**按节点记账**——一次任务里的开销按段拆开：压缩、模型调用、工具、收尾各记各的。
记账口径来自模型报回来的真实用量，不是猜的：

| 记的东西 | 含义 |
|---|---|
| 输入 / 输出 token | 这一轮送进去的、这一轮产出的 |
| 缓存读 | 命中缓存、按缓存价计费的部分 |
| 缓存写 | 写进缓存的部分，**按写入价单独计价**（没配写入价时按原价算，宁可高估） |
| 成本（元） | 按 `config/models.yaml` 的单价折算 |

账有两份：一份随 checkpoint 落盘（那一轮任务自己的账，换进程也还在），
一份进进程级累计（`/usage` 接口、控制台面板）。

```powershell
.\.venv\Scripts\python.exe -m apcore.cli usage                # 当前进程总量 + 按节点
.\.venv\Scripts\python.exe -m apcore.cli usage --thread t1    # 某一轮任务随 checkpoint 记的账
```

Web 控制台左侧有"成本"面板，随对话实时显示这一轮各段的开销。

**三种熔断**——重复浪费时间之前先停下来，并且说清楚为什么停：

| 情形 | 阈值（`config/budgets.yaml` 的 `limits`） | 停下来之后 |
|---|---|---|
| 同一个工具连续失败 | `tool_failure_threshold`（默认 2） | 不再调它，告诉模型换做法 |
| 模型接口连续报错 | `model_error_threshold`（默认 3） | 停止本轮，提示检查接入信息 |
| 压缩连续没收益 | `compress_circuit_breaker`（默认 3） | 跳过压缩，不再白花 token |

阈值都写在配置里，改口径不用改代码。

`doctor` 第 16 项会把这三件事都真跑一遍：按节点记账的数字对得上、缓存写入按写入价计费、
三种熔断都真的会触发（工具连着失败后不再重复调、模型连着报错后熔断、压缩连着没收益后跳过）。

## 状态持久化（SQLite checkpointer）

运行状态落在 `.agent/state/checkpoints.db`，进程重启后同一 `thread_id` 可以接着跑。

```powershell
.\.venv\Scripts\python.exe -m apcore.cli threads                 # 列出所有 thread
.\.venv\Scripts\python.exe -m apcore.cli snapshot <thread>       # 生成完整快照（消息全文）
.\.venv\Scripts\python.exe -m apcore.cli snapshot <thread> --summary   # 只追加一条摘要记录
.\.venv\Scripts\python.exe -m apcore.cli replay <thread>         # 回放 checkpoint 时间线
.\.venv\Scripts\python.exe -m apcore.cli resume <thread> --dry   # 从最后一个 checkpoint 续跑
.\.venv\Scripts\python.exe -m apcore.cli run "任务" --thread t1 --resume
.\.venv\Scripts\python.exe -m apcore.cli prune --keep 50          # 每 thread 只保留最近 50 个 checkpoint
```

留痕分两档：

- **摘要档（默认，自动）**——每个任务结束追加一行元数据（任务、步数、消息条数、token 估算、摘要卡长度）到 `.agent/state/snapshots/<thread>.index.jsonl`，成本极低。
- **完整档（按需，手动）**——`ap snapshot <thread>` 才落消息全文的 JSON 文件。

保留策略写在 `config/budgets.yaml` 的 `limits` 里：

```yaml
checkpoint_keep_per_thread: 0   # 0=不自动清理；>0 时每次任务结束只保留最近 N 个 checkpoint
snapshot_mode: summary           # summary=自动只留摘要；full=自动落完整快照
```

清理时会额外保留最老那条的父节点，避免链路断裂导致断点续跑失效。

可用 `AP_STATE_BACKEND=memory` 退回内存态（仅调试用）。

### 续跑不换条件（运行凭据）

每一轮任务跑起来时，用的什么模型、什么预算档案、开不开工具，会记成一份**运行凭据**
放进状态里（随 checkpoint 落盘，换进程、换机器、重启服务都还在）。续跑时按凭据恢复：

| 情况 | 怎么做 | 为什么 |
|---|---|---|
| **续跑** | 按凭据里的模型/档案/工具开关来 | 默认配置早变了，这一轮还是原来那一轮——同一件事前后得是同一件事 |
| **调用方要换条件** | 明确拒绝，提示开新一轮 | 同一轮次不换条件（与 MAEF 侧同一轮次只有一次尝试是同一口径） |
| **没有凭据的旧任务** | 明确说续不了，请重新发起 | 不能悄悄按当前默认值接着跑出一个"看着接上了、其实条件全换了"的结果 |
| **回放** | 报告里带出这一轮当时是什么条件 | 出问题时先能回答"当时是什么条件" |

`doctor` 第 36 项会端到端自检这四条：凭据落盘、续跑按原条件、换条件被拒、缺凭据不兜底。

## 压缩保真度评测集（只测量，不改策略）

回答一个问题：**历史被压缩之后，关键约束还在不在？**

```powershell
.\.venv\Scripts\python.exe -m apcore.cli eval compress                # 出报告
.\.venv\Scripts\python.exe -m apcore.cli eval compress --out docs/eval  # 顺便落盘
.\.venv\Scripts\python.exe -m apcore.cli eval export-real              # 把真实对话收进评测集（只收够格的）
.\.venv\Scripts\python.exe -m apcore.cli eval audit                    # 体检：每条样本够不够格
.\.venv\Scripts\python.exe -m apcore.cli eval promote real-<线程号>    # 把自动样本晋级为人工入库样本
.\.venv\Scripts\python.exe -m apcore.cli eval cycle                    # 该跑一轮评测了吗（到点加 --run）
.\.venv\Scripts\python.exe -m apcore.cli eval redact --text "..."     # 试脱敏规则
```

### 评测集自动吸收你真干活的对话

评测集不该只靠合成样本撑着——合成历史再像，也没有真实对话那种
"第 3 轮说的一句约束埋在第 40 轮工具输出中间"的形状。

所以工具会从状态库里捞你在本平台真干过活的对话，脱敏后收进评测集。
捞的时候有一道**够格判据**（阈值在 `config/eval.yaml`，不在代码里）：

| 看什么 | 门槛 | 为什么 |
|---|---|---|
| 消息条数 | ≥ 8 | 太少撑不起一次有意义的压缩 |
| 有效用户诉求 | ≥ 1 条，单条 ≥ 12 字 | "你好""说句话""测试一下"是冒烟话，不算诉求 |
| 可核对证据指针 | ≥ 1 条 | 没有路径/行号/sha/错误码，红线无从核对 |

没过判据的对话不收，而且会**说清为什么拒**：

```
未收录 chat-1: 像样的用户诉求只有 0 条，不足 1 条（少于 12 字的按冒烟话处理）；没有可核对的证据指针，不足 1 条
```

这道闸不是为了少收样本，是为了**不让评测集被稀释**：冒烟测试攒到几十条，
样本总数是上去了，红线存活率却变成在测"能不能把废话保住"——
这种样本测不出压缩到底有没有把关键约束摘丢，反而让人以为评测在保护真东西。

两类样本分开放，互不覆盖：

| 目录 | 是什么 | 版本管理 |
|---|---|---|
| `eval/samples/real/` | 人工挑过、改过的样本 | 进 |
| `eval/samples/auto/<租户号>/` | 工具自动捞的，运行产物 | 不进（随时可重捞） |

同一个对话两边撞名时，**以人工入库那份为准**，自动收录的那份丢弃。

自动收录的产物**按租户分目录**：状态库是分租户的，产物目录原来却是全局一份——
租户 B 跑一次收录，租户 A 的对话就落进了同一个目录，
另一个租户跑评测时会把这些对话当自己的样本读进来。其它所有数据目录都分租户了，
唯独这里漏了，这里补上。人工入库的样本不分租户——那是主人签字留下的项目资产。

收进来的样本立刻参与评测，但**不进回归基线**——基线是进版本管理的那根钉子，
自动样本随时会变，拿它当基线等于拿会动的东西当尺子。
基线只在人工入库了新样本时才更新（`--update-baseline`）。

`doctor` 第 28 项会端到端验这条链路：够格的对话落盘并跑通评测、
冒烟对话被拒且说明理由、真实样本库与 `.agent/` 一个字节都没动。

### 已入库的样本也要体检（存量清退）

判据只管住"新来的"，已入库的样本也得回头看一遍——人工入库那侧同样可能
混进冒烟对话。`eval audit` 把每条样本过一遍同一把判据：

```
| 样本 | 来源 | 人工标注 | 结论 | 原因 |
|---|---|---|---|---|
| real-api-959e93bbfe | real | （按判据自动） | 够格 |  |
| real-chat-1 | real | （按判据自动） | **不够格** | 像样的用户诉求只有 0 条… |
```

不够格的样本**移出统计但保留文件**——它不再撑样本数，也不会出现在
"通过"的统计里，但文件还在样本库里、报告里也有一节「未计入统计的样本」
写明为什么被排除。删不删由人决定，误删的代价太大。

人也可以手工标注：

```powershell
# 标成不够格（移出统计，文件保留）
.\.venv\Scripts\python.exe -m apcore.cli eval audit --retire real-chat-1 --reason "冒烟测试对话"

# 标成够格（判据不再推翻人的决定）
.\.venv\Scripts\python.exe -m apcore.cli eval audit --activate real-chat-1 --reason "人工补过证据指针"
```

标注写进样本文件（`status` / `status_reason`），所以是一次性决定，
以后每次评测都按它走。合成样本永远算够格——用"真实对话够不够格"
去卡它们是拿错尺子。

`doctor` 第 29 项会验这条链路：不够格的样本不计入统计但仍在报告里标注原因、
降级保留文件、人工标注生效并写回文件、真实样本库未被触碰。

### 晋级：把自动捞到的样本钉进基线

自动收录负责**广撒网捞真样本**，晋级负责**精挑细选钉基线**——两条路合成
一条完整的流水线：

```powershell
# 看哪些自动样本可以晋级
.\.venv\Scripts\python.exe -m apcore.cli eval audit

# 晋级某一条：落进 eval/samples/real/、来源标成人工、进版本管理、进基线
.\.venv\Scripts\python.exe -m apcore.cli eval promote real-abc123 --note "手工核对过"
```

晋级时做三件事：

- **再脱敏一次**——自动收录时脱过一遍，但人可能手工改过文件，
  改的过程里手滑贴进密钥是常事；
- **够格复核**——不够格的样本不值得钉进基线（它只会稀释指标）；
- **换身份**——落进人工目录、来源标成人工、判据不再推翻这个决定。

晋级后要重新生成基线，它才真正进那根钉子：

```powershell
.\.venv\Scripts\python.exe -m apcore.cli eval compress --update-baseline eval\baseline\compression.json
```

`doctor` 第 30 项会验这条链路：不够格的拒绝晋级、够格的落进人工目录、
来源改人工、重新脱敏过、自动目录不留副本、真实样本库未被触碰。

### 业务机密：把规则配出来（`config/redact.yaml`）

内置脱敏挡得住**技术凭据**（密钥、令牌、邮箱、用户主目录），
但挡不住**业务机密**——客户名、金额、内部地址这类东西机器认不出来。
`config/redact.yaml` 就是给人写的那把尺子：

| 段 | 写什么 | 命中后 |
|---|---|---|
| `keywords` | 客户名、品牌、内部代号 | 换成 `<关键词>` |
| `patterns` | 金额格式、工号格式、自己的正则 | 换成 `<匹配>` |
| `domains` | 内部域名后缀 | 换成 `<域名>` |
| `keep` | 白名单：命中了也**不脱** | 原样保留 |

```yaml
keywords:
  - 某某科技有限公司
patterns:
  - name: 金额
    regex: '(?<!\d)\d{1,3}(?:,\d{3})+(?:\.\d+)?\s*元'
domains:
  - .internal.corp
keep:
  - '\b\d+:\d+\b'      # 行号是证据指针，不许脱
```

规则配好后先拿一段话试：

```powershell
# 只列当前生效的规则
.\.venv\Scripts\python.exe -m apcore.cli eval redact

# 看一段文字会被改成什么样
.\.venv\Scripts\python.exe -m apcore.cli eval redact --text "客户是 某某科技有限公司，内网 db.internal.corp"
```

脱敏时还会记下**命中了哪条规则**，写进样本备注——一看就知道
"这里原来有个客户名"，不用猜是脱敏脱的还是原文就没有。

> **白名单只对业务规则生效**，不影响内置的技术凭据脱敏——
> 内置那层是安全底线，不许被白名单放松。
> 白名单与业务规则的命中范围重叠时，以白名单为准（放过）。

> **规则名不会泄密**：备注里写的是"关键词#1""正则#2"这样的序号标签，
> 不是被脱掉的原文——备注要进版本管理，把客户名写进备注等于脱了个寂寞。

`doctor` 第 32 项会验这条链路：三类规则都生效、白名单放过的内容不脱、
证据指针保住、内置脱敏不受影响、命中的规则记进样本备注。

### 评测的对外接口与控制台面板

前面这些活儿总得有个地方能看见、能点一下。评测现在有三个出口，
说的是同一套话（同一份契约、同一套业务语义）：

| 出口 | 能做什么 |
|---|---|
| **HTTP** | `GET /v1/eval/samples`（样本库现状）、`GET /v1/eval/report`（评测报告）、`POST /v1/eval/collect`（点一下收录真实对话）、`GET /v1/eval/cycle`（该跑一轮评测了吗）、`POST /v1/eval/cycle/run`（跑一轮） |
| **SDK** | `eval_samples()` / `eval_report()` / `eval_collect()` / `eval_cycle_status()` / `eval_cycle_run()`——走网络的（`ApcoreClient`）与进程内的（`LocalClient`）两个实现都带上了 |
| **控制台** | 顶部多了一个"评测"标签：看样本库现状、跑一遍评测看红线存活率、点一下把真干活的对话收进来、看该跑一轮评测了没 |

权限档**沿用既有的两档，不新增**：

| 动作 | 需要什么权限 | 为什么 |
|---|---|---|
| 看样本库、拉报告、看评测周期 | `read` | 读动作，和看线程、看用量同一档 |
| 收录真实对话、跑一轮评测 | `manage_ops` | 写样本库 / 写评测进度记录，是运维级动作（和备份/恢复同一档） |

> 评测不是新的一类角色，只是既有权限档上的新动作——
> 加一档 `manage_eval` 会让所有现成的令牌配置都得改一遍，收益却不明显。

`doctor` 第 33 项会端到端验这条链路：HTTP 三个接口真的能用、SDK 两个实现方法齐全、
控制台面板在页面上、权限档按 read/manage_ops 分开、够格的对话收得进来、
真实样本库一个字节都没动。

### 评测周期：攒够就自动提醒该跑一轮（随使用自迭代）

样本库会随着你真干活一天天变大，但评测不会自己跑——
攒了一堆新样本却没人想起来跑评测，等于没攒。

所以有一道闸，替你盯着：

```powershell
.\.venv\Scripts\python.exe -m apcore.cli eval cycle            # 该跑一轮了吗？为什么？
.\.venv\Scripts\python.exe -m apcore.cli eval cycle --run      # 到点了就跑一轮（没到点会跳过）
.\.venv\Scripts\python.exe -m apcore.cli eval cycle --run --baseline eval\baseline\compression.json
```

触发条件（阈值在 `config/eval.yaml` 的 `auto_eval` 段，不写死在代码里）：

| 条件 | 默认值 | 为什么 |
|---|---|---|
| 新攒够够格的真实对话 | 10 条 | 攒够一批再测，测出来的数才有意义 |
| 距上次评测 | 14 天 | 样本来得慢时也定期体检一次 |

**数的是什么**：够格的真实对话总数 = 已经收进样本库的够格真实样本
+ 状态库里还没收进样本库的够格对话。你在这平台真干过的活就算数，
跟你有没有想起来点"收录"无关。

**跑之前先自动收录**：`--run`（以及对外的"跑一轮"接口）会先把状态库里
新攒的够格对话收进自动收录目录，再计数、再判定、再跑——收样本、算该不该跑、
跑，是一条闭环。够格判据与人工收录同一把尺子：冒烟对话照拒并说清为什么；
只收没收过的，不重复收。自动收录的样本是运行产物，不进版本管理。

跑完一轮会记下"上次跑到哪儿"（时间、样本数），下一轮才知道**又新攒了多少条**。
这个进度记在当前租户的 `state/eval_cycle.json` 里，是运行产物，不进版本管理。

没到点就跑，会明说"还没到该跑的时候"，不会假装跑过。

`doctor` 第 34 项会端到端验这条链路：够格真实对话数算得出（含还没收进样本库的那部分）、
到点没到点说得清、跑完一轮的进度记得住、HTTP/SDK/控制台三处说的是同一套话、
权限档按 read/manage_ops 分开。

> 这个机制本身不自带定时器——它是一道闸，闸是好的，但要有人（或计划任务）去推。
> 可行的做法是把 `ap eval cycle --run` 挂到系统计划任务上，每隔一段时间推一次。

### 报告里的每个数字都说清是怎么来的

评测报告里"11 个样本"这个数字，不说明白是合成的还是人挑的，
就成了一笔糊涂账——样本数变多变少都说不清是"口径变了"还是"样本丢了"。

所以报告现在自带来源说明：

```
- 样本数：11（未通过 0）
- 样本构成：8 合成 + 3 人工入库
- 另有 6 条样本未计入统计（6 人工入库）（不够格或已降级，文件仍保留）
```

逐样本表格里也多了"来源"一列（合成 / 人工入库 / 自动收录），
没计入统计的样本同样标明来源——降级的是哪一类样本，看得出来。
机读版（JSON）里也带上同一份来源统计。

## 回归基线（改动之后必须不比基线差）

评测报告只说"这一轮怎么样"，不说"比上一轮是好了还是坏了"。压缩逻辑、样本、
记忆层任何一处改动，都可能让某个指标悄悄掉下去——而报告仍然显示"通过"。

基线就是那根钉子：基线文件进版本管理（`eval/baseline/compression.json`），
和代码一起改、一起看、一起回滚。

```powershell
# 跑一遍并跟基线对照：红线层面有倒退就判失败（退出码 1）
.\.venv\Scripts\python.exe -m apcore.cli eval compress --baseline eval\baseline\compression.json

# 确认这轮确实更好之后，把这一轮写成新基线
.\.venv\Scripts\python.exe -m apcore.cli eval compress --update-baseline eval\baseline\compression.json
```

判定口径与 D-01 一致：

| 指标 | 门槛 |
|---|---|
| 红线存活率 | **不得比基线差**（硬门槛，差了就失败） |
| 样本通过数 | **不得比基线差**（硬门槛） |
| 样本总数 | **不得比基线少**（硬门槛；人工降级造成的是口径收紧，不算丢失） |
| 关键诉求可见率 | 只报告，不判失败（压缩策略变狠了是提示，不是 bug） |

当前基线：11 个样本全部通过（8 合成 + 3 人工入库），红线存活率 100%，可见率 92.86%。

> 样本数从 17 降到 11 是一次**有意的口径收紧**：原先入库的 9 条人工样本里，
> 有 6 条按同一把判据不够格（多是"你好""说句话""测试一下"这类冒烟对话），
> 已移出统计、文件保留。详见 `eval/samples/real/` 里的 `status` 字段。

`doctor` 第 26 项会真跑一遍评测并跟基线对照，确认基线机制本身没坏。
新增样本时同步更新基线（`--update-baseline`），基线跟着代码一起提交。

评测口径分三层，不混：

| 层 | 含义 | 判定 |
|---|---|---|
| **红线** | 宪法条款、账本内容、证据指针（路径:行号 / sha / 错误码） | **100% 硬门槛**，掉一条即失败 |
| **可见性** | 关键诉求在"模型这一轮当下看得见的内容"里的比例 | 只报告，不判失败 |
| **预警** | 用户说过、但没写进 L0/L1 的约束 | 单列清单，是流程信号不是压缩 bug |

另外两项结构性指标不看模型也不看关键词，只看事实：L0/L1 是否逐字进载荷、
被摘掉的每条消息是否都能在归档里按原样找回（"看不见"可以，"找不回"不行）。

**尺子要自己验。** `doctor` 第 12 项会故意造四种坏压缩（不归档 / 改写宪法 /
改写证据 / 切出孤儿工具调用），确认评测集全部抓得住，且正常压缩不误报。
尺子不准就等于拿坏尺子改策略，所以这项是硬门槛。

真实轨迹样本入库前必须过一遍脱敏（密钥、令牌、邮箱、用户主目录），
但 commit sha、行号、错误码原样保留——评测集要盯的就是它们。

### 压缩器守住的三条硬保证

评测实测出三处缺陷并已修掉，现在压缩器自己保证：

1. **凡是没进保留区的消息，一律进归档。** 不允许有消息既没保留也没归档——
   那样它就永久消失了。
2. **切点落在工具调用边界上。** 保留区不会出现孤立的工具结果——
   那种载荷发出去模型接口直接 400。
3. **摘要卡不改写证据指针。** 指针必须是原文里的完整片段，
   验收环节会逐字比对，路径被截断（`src/a/b.py` → `/a/b.py`）会被当场抓住。

另外摘要卡会固定保留用户明确说过的约束句（"不得修改 X"这类），
不受"只保留最后 3 条人类诉求"的限制——那是最容易被违反、也最不该丢的东西。

### 压缩的收益 = 省了多少 × 省得对不对

只看压缩率会得出荒唐结论：压掉一堆工具噪音，省得多但没价值；压掉一条用户明确约束，
省得少却是净亏。所以压缩的收益按 **量 × 质** 算：

| 质量判定 | 触发什么 | 系数 | 后果 |
|---|---|---|---|
| **红线级** | 证据指针被改写或被截断、宪法条款被改写、用户明确约束丢失 | 0 | **这次压缩不采用**：不挂摘要卡、不截断历史，原始内容仍在归档里可回溯，任务继续跑，并留痕告诉人为什么 |
| **一般级** | 摘要卡结构缺项、摘要过短 | 0.5 | 仍然采用，但收益减半；减半后不够门槛就记一次"没收益" |
| **合格** | 以上都没有 | 1 | 正常收益 |

- 质量判定全部用运行时就有的信号，**不额外调用模型**（本地字符串比对，毫秒级）；
- **运行时决策与离线评测共用同一把尺子**（`memory/quality.py`），避免线上判一套、评测判另一套；
- 连续压出红线级质量问题会**单独熔断**（`limits.compress_quality_breaker`），
  与"压了没收益"的熔断分开计数——一个是压不出价值，一个是压出价值但压错了。

`doctor` 第 17 项会真跑一遍：合格摘要卡系数 1、指针被改写判红线（系数 0、不采用）、
一般级问题系数 0.5（收益减半仍采用）、连续质不合格后压缩熔断。

### token 估算是学出来的，不是拍出来的

预算闸门（什么时候压缩、什么时候拦下这次调用）建立在"这段内容值多少 token"之上。
这个数字如果不准，闸门就是摆设：估小了该压时没压，载荷会被接口拒；估大了提前压缩，白丢上下文。

原来我们的估算是按字符猜的（中文 1.2 字/token，其余 3.5 字符/token），实测下来：

| 载荷 | 我们的估算 | 真实 token | 偏差 |
|---|---|---|---|
| 纯中文长文 | 高估 | 实际约 0.56 token/字 | 高估约 1 倍 |
| 纯英文长文 | 高估 | 实际约 0.17 token/字符 | 高估约 1.7 倍 |
| 数字密集的日志 | 低估 | 实际约 0.33 token/字符 | **低估约 1.7 倍** |
| 任意一次请求 | 没算 | 接口自带约 200 token 固定开销 | 漏算 |
| **工具签名** | **完全没算** | 6 个工具约 730 token | **低估 52%** |

最后一条是真漏洞：工具签名是跟着请求一起发出去、也要计费的一部分，
之前只在"消息"里估算，签名被漏掉了——一次带工具的调用，真实成本被低估一半，
闸门形同虚设。现在主图和子 Agent 图都把签名成本算进闸门，也算进校准样本。

所以现在改成**从真实用量里学**：每次模型调用回来都带真实的 input_tokens，
我们用它拟合"真实 ≈ 固定开销 + 斜率 × 我们的估算"，按模型分别记，
存在 `.agent/state/token_calibration.json`（运行产物，不入库）。

- 没有样本时系数是 1.0 / 开销 0，等于不校准，行为与从前完全一致。
- **离线假模型的用量不参与校准**：自检与 CI 用的假模型报回来的用量是脚本里
  写死的假数字，拿它去学会把斜率一路带歪（估得越来越不准，该拦的不拦）。
  假模型自带"离线"标记，运行时据此拒收；`doctor` 的自检也整体跑在临时数据目录里，
  不碰真实的 `.agent/`。
- 样本太小（不足 200 token）不学，参数越界自动夹紧，坏数据带不歪闸门。
- 样本规模拉不开时不拟合固定开销（最小二乘在那种情况下会跑出负斜率），
  退回"按总量比例估"，此时估算偏保守（偏大），对闸门是安全的方向。
- **只影响"估算值"，绝不影响"内容"**——任何一条消息的内容都不会因为校准而改变，
  压缩红线（归档、逐字保真）不受影响。
- `doctor` 第 13 项检查这条链路：拟合、越界保护、工具签名计入、文件位置。

实测效果（真实接口，同一次调用）：修正前估算 839 / 真实 1758（低估 52%），
修正后估算 1765 / 真实 1758（误差 0.4%）。

## 多租户与权限隔离（一个服务，多个租户）

对外是**一个服务多租户**，隔离靠"每个租户一份数据目录"，不靠进程——
这样模型网关与观测仍能共享，接入方也只需要面对一个服务。

三个维度分开做：

| 维度 | 做法 |
|---|---|
| **身份** | 令牌 → (租户, 主体, 权限范围)。令牌值只从环境变量读，**不落配置文件**（配置文件是纳管文件，令牌写进去等于把钥匙挂在门上）。 |
| **边界** | 状态库、记忆四层、待批清单、trace、归档各归各租户；接入信息按 (租户, 服务来源) 存；用量按租户分账。 |
| **可见性** | 列表类接口只返回本租户的数据；**跨租户访问一律 404**（不区分"不存在"和"不归你"，避免泄露存在性）。 |

默认租户免鉴权，但**只允许本机访问**（`127.0.0.1` / `localhost`）；
配了令牌的租户走 `Authorization: Bearer <token>` + `X-Ap-Tenant`，
令牌不能跨租户使用。

```yaml
# config/tenants.yaml —— 租户定义（唯一事实源）
defaults:
  scopes: [run, read, approve, manage_credentials]

tenants:
  default:
    name: 本机自用
    home: ""            # 留空 → 用 .agent/ 本身（旧数据原地不动，不迁移、不丢）

  team-a:
    name: A 组
    home: .agent/tenants/team-a
    scopes: [run, read, approve]
    auth:
      required: true
      tokens:
        - env: TEAM_A_TOKEN     # 令牌值放环境变量，不写进这个文件
          principal: svc-a
    sandbox:
      deny_tools: [run_shell]   # 按租户收紧工具口径
```

按租户收放工具口径的口径写在 `tenants.<id>.sandbox`：
`deny_tools` / `approve_tools` / `allow_tools` / `tools.<工具名>` 逐工具改写，
优先级 **deny > approve > allow**。

命令行也能按租户执行：

```powershell
.\.venv\Scripts\python.exe -m apcore.cli --tenant team-a threads
.\.venv\Scripts\python.exe -m apcore.cli --tenant team-a approvals
```

`doctor` 第 18 项会**真实起两个租户**实测：线程互不可见（跨租户按 404 处理）、
凭证不串、审批不串、用量分开，并校验 SDK 与 HTTP 共用同一份契约。

## 对外统一 SDK（一份契约，三处消费）

以前对外有三套入口（HTTP / 命令行 / Web 控制台），语义各说各话：怎么等结果？
挂起等人审批怎么办？错误怎么表达？每个接入方都得自己读文档拼请求、自己写轮询状态机。

现在收敛成**一份契约**（`src/apcore/contract.py`，唯一事实源），
三处按它来：HTTP 层、对外 SDK、Web 控制台。版本号写在 `CONTRACT_VERSION`（当前 `v1`）。

```
                ┌──────────────────────────┐
                │  接口契约（唯一事实源）      │
                │  请求 / 响应 / 错误 / 事件   │
                └───────────┬──────────────┘
      ┌─────────────────────┼─────────────────────┐
 对外 Python SDK       命令行              Web 控制台
（httpx / 进程内）    （走同一门面）        （薄 JS 客户端）
```

```python
from apcore.sdk import ApcoreClient

client = ApcoreClient(base_url="http://127.0.0.1:8000", token="...")

# 跑一个任务，等到有结果（中途挂起等人审批再继续，整个状态机封在客户端里）
result = client.run_and_wait("把依赖关系梳理清楚")
print(result.status, result.answer)

# 或者自己控制审批
run = client.run("改一下配置")
if client.wait_for_approval(run.run_id):
    client.decide_approval(run.approval_id, "approve")
    client.resume(run.run_id)

print(client.usage().cost_cny)
```

- **两个客户端说同一套话**：`ApcoreClient`（httpx，跨进程/跨机器）与
  `LocalClient`（进程内直调门面，免网络），底下是同一份契约、同一套业务语义；
- **错误是类型化的**：`NotFoundError` / `NeedsApprovalError` / `PermissionDeniedError` …，
  直接 `except` 就行，不用猜是不是要重试；
- **默认审批口径沿用「只读免审、改动必审」**：客户端的自动审批只放行只读工具，
  改动类一律拒绝——宁可任务失败，也不替人做改动的决定；
- **事件流统一**：`run.started` / `run.state` / `run.approval` / `run.done` /
  `run.failed` / `run.idle` / `trace`，SSE 与回调两种消费方式。

对外接口清单（契约 v1）：

| 方法 | 路径 | 用途 |
|---|---|---|
| POST | `/v1/runs` | 提交任务，返回 run_id / thread_id |
| GET | `/v1/runs/{run_id}` | 查状态：running / waiting_approval / done / failed |
| GET | `/v1/runs/{run_id}/events` | 事件流（SSE） |
| POST | `/v1/runs/{run_id}/resume` | 审批结论给出后，从断点继续 |
| GET | `/v1/approvals` | 待批清单（本租户） |
| POST | `/v1/approvals/{id}` | 给结论：批准 / 拒绝（可只针对某几笔） |
| GET | `/v1/threads` | 线程列表（本租户） |
| GET | `/v1/threads/{id}` | 线程状态快照 |
| GET | `/v1/threads/{id}/messages` | 对话内容 |
| GET | `/v1/threads/{id}/replay` | 任务回放时间线 |
| GET | `/v1/usage` | 用量与成本（按租户分账） |
| GET | `/v1/models` | 模型目录 |
| POST | `/v1/credentials` | 登记接入信息（需 manage_credentials 权限） |
| GET | `/v1/eval/samples` | 评测样本库现状（需 read 权限） |
| GET | `/v1/eval/report` | 跑一遍评测，拿红线存活率与可见率（需 read 权限） |
| POST | `/v1/eval/collect` | 把状态库里的真实对话收进评测集（需 manage_ops 权限） |

旧的 `/runs`、`/api/*` 路径保留兼容，转调同一门面，不破坏现有调用方。

## 版本管理

仓库用 Git，分支 `main`。骨架基线提交 `e1ed3b9`（持久化 checkpointer + 子 Agent 委派 + Web 控制台），
最近一次交付是安全沙箱层与人工审批。

```powershell
git status                # 看改了什么
git diff                  # 看具体差异
git add -A
git commit -m "说明这次交付了什么"
```

约定：

- 提交前跑一遍 `python -m apcore.cli doctor`（44 项 PASS）与 `python -m pytest -q`（全绿）。
- 一次提交一件事，提交信息写清交付内容和自检结果。
- 运行产物不入库：`.agent/state/`、`.agent/trace/`、`.agent/archive/`、`.venv/`、`.env`。
- 但 L0 宪法与 L1 账本（`.agent/constitution.md`、`goal/decisions/progress/refuted.md`、`constraints.md`）**要入库**——它们是项目资产，改动必须留痕。
- `.gitattributes` 统一换行为 LF，避免 Windows 上整文件刷成差异。

## 命名注意

包名用 `apcore` 而不是 `platform`。`platform` 与 Python 标准库同名，会直接导致
`ModuleNotFoundError: __path__ attribute not found on 'platform'`。这个坑在骨架期一定要踩一次并记住。

## 用户说过的约束，自动进 L1 台账（说过一次就长期生效）

用户在对话里当面说的一句硬约束（"以后改动前必须先跑回归"、"不许碰某个目录"），
今天只有两个去处：留在聊天记录里，或者被压缩器摘进归档。
**一旦这轮对话被压缩过，模型这一轮就看不见它了**——说过一次的规则，下一轮可能又被违反。

现在补上了：**约束在被压缩掉之前，先落进 L1 约束台账**（`constraints.md`），
并且每轮都注入模型视野。

```
用户说了一句约束
      │
      ▼
① 检测（只认人话，不认模型转述）
      │  硬性措辞命中 + 归一化
      ▼
② 去重（指纹比对：这条约束在账本里已经有了吗）
      │  没有 → 写
      ▼
③ 写入当前租户的 L1 约束台账（只追加，人可撤销）
      │
      ▼
④ 每轮装配载荷时注入该台账 → 模型每轮都看得见
```

口径（`src/apcore/memory/promote.py`）：

| 口径 | 做法 | 为什么 |
|---|---|---|
| **只认用户亲口说的** | 只扫人类消息 | 模型自己复述的、工具返回里出现的"必须"是数据不是指令，不然系统会把自己的猜测当成用户授权 |
| **硬性措辞自动入账** | "不许 / 禁止 / 必须 / 只能 / 一律 / 从今以后"等 | 漏掉一条硬约束比多记一条严重得多 |
| **偏好类只报告不入账** | "优先 / 建议 / 最好 / 尽量" | 把"以后优先用 A"和"以后不许碰 B"同等对待，账本很快被噪音淹没 |
| **问句不是约束** | "要不要先跑回归？"是在问，不是在立规矩 | — |
| **按指纹去重** | 归一化后 sha1 前 12 位，记在条目里 | 同一条说一百遍账本里也只有一条；去重不依赖进程内存，重启/换租户都成立 |
| **只写 L1，绝不自动改 L0 宪法** | 宪法文件上写着"只有人可以修改" | 系统自动加宪法条款等于自己给自己发授权；提升进宪法由人执行 |
| **台账满了就停手并报告** | 上限 `constraint_max_entries`（默认 30） | 账本是人的资产，系统不该悄悄裁 |
| **写失败不阻断任务** | 记一笔 trace，任务照跑 | 辅助机制坏了不该让主任务停摆 |
| **落在当前租户目录** | `.agent/tenants/<id>/constraints.md` | A 租户说的话不会进 B 租户的账本 |

什么时候做：**每轮扫新增的人话，当场生效**（用 `promoted_upto` 记住扫到第几条，开销是常数级的）；
**压缩真正摘除前再兜底扫一次**即将被摘掉的消息，确保没漏。

看台账与撤销：

```powershell
.\.venv\Scripts\python.exe -m apcore.cli constraints            # 当前生效的约束
.\.venv\Scripts\python.exe -m apcore.cli constraints --all      # 连已撤销的一起列
.\.venv\Scripts\python.exe -m apcore.cli constraints --revoke K-01
```

撤销是**追加一条**"已撤销，取代 K-01"的记录，不删历史——和 L1 其它文件一个规矩。

对外接口（外部系统也能查、也能撤）：

```http
GET  /v1/constraints                    列当前生效的约束
GET  /v1/constraints?include_all=true   连已撤销的一起列
POST /v1/constraints/{id}/revoke        撤销某条（追加记录，不删历史）
```

```python
from apcore.sdk import ApcoreClient

client = ApcoreClient(base_url="http://127.0.0.1:8000", token="...")
for c in client.list_constraints():
    print(c.id, c.text)
client.revoke_constraint("K-01")
```

口径：查台账要"读"这一档权限；撤台账要"给结论"那一档权限（撤销是改动）。
撤销一条不存在的约束按"不存在"处理（404），不泄露别的租户有没有这条。

`doctor` 第 19 项会端到端自检这条链路：检测 → 写入 → 去重 → 逐字进载荷 →
模型自己的话不算约束 → 偏好类只报告 → 跨租户不串。
`doctor` 第 21 项自检对外接口这一侧：接口查得到、撤得掉、撤销是追加不删历史、跨租户看不见。

真服务端到端实测（另开终端起服务，然后跑）：

```powershell
.\.venv\Scripts\python.exe -m uvicorn apcore.api:app --host 127.0.0.1 --port 8016
.\.venv\Scripts\python.exe scripts\verify_promote_live.py

$env:AP_HOME = "<临时目录>"
.\.venv\Scripts\python.exe -m uvicorn apcore.api:app --host 127.0.0.1 --port 8020
.\.venv\Scripts\python.exe scripts\verify_constraints_api_live.py --home "<同一个临时目录>"
```

## 访问令牌：签发得出来，也收得回去（能管得住的钥匙）

租户要能通，今天只有一条路：有人手工把密钥写进环境变量。
没有签发动作（谁给谁发）、没有吊销动作（人走了怎么断）、没有有效期（泄露了只能手工换）。

现在补上了生产形态的令牌（`src/apcore/tokens.py`）：

```
ap tokens --issue --label 调度器 --scopes run,read --ttl-days 30
        │
        ▼  明文只打印这一次（落盘只有 sha256 哈希，之后谁也查不出来）
   apt_<令牌号>_<随机串>
        │
        ├─ 用它调接口 → 身份与权限范围按登记的来
        ├─ 吊销（ap tokens --revoke <令牌号>）→ 下一次调用就 401
        ├─ 到期 → 自动失效
        └─ 拿它指别的租户 → 403
```

口径：

| 口径 | 做法 | 为什么 |
|---|---|---|
| **只存哈希** | 台账里只有 sha256，明文签发那一次返回 | 明文落盘等于把钥匙挂在门上；丢了只能吊销重发 |
| **吊销即时生效** | 吊销后下一次调用就失败，不等重启 | 人离职了要马上断，不是"下次重启生效" |
| **可以设有效期** | 默认 30 天（`--ttl-days`，0 = 不过期） | 长期有效的密钥迟早泄露 |
| **一个租户多把并存** | 每把标用途（调度器 / 控制台），互不影响 | 换密钥不用把所有人都踢下线 |
| **不跨租户** | 令牌只对签发它的租户有效 | 令牌就是租户边界本身 |
| **留痕** | 签发与吊销写进租户自己的审计流水 | 出了事要能查"谁在什么时候发了哪把钥匙" |
| **新增权限档位** | `manage_tokens`：签发/吊销/看台账 | 管钥匙这件事不该跟普通读取一个档 |

与旧的静态令牌并存：租户配置里用环境变量登记的令牌（`env: NAME`）继续有效，
那是部署期手工配的"长期钥匙"；平台签发的是可轮换的那把。两者走同一套鉴权。

HTTP 与 SDK：

```powershell
# HTTP
POST /v1/tokens                    签发（响应里的 secret 只出现一次）
GET  /v1/tokens                    看台账（只有元信息与掩码）
POST /v1/tokens/{id}/revoke        吊销
```

```python
from apcore.sdk import ApcoreClient

client = ApcoreClient(base_url="http://127.0.0.1:8000", token="...")
issued = client.issue_token(label="调度器", scopes=["run", "read"], ttl_days=30)
print(issued.secret)        # 只有这一次
client.revoke_token(issued.token.id)
```

`doctor` 第 20 项会端到端自检：签发即可用、明文不落盘、跨租户被拒、吊销即失效、
过期自动失效、签发与吊销都留痕。

真服务端到端实测（另开终端起服务，然后跑）：

```powershell
$env:AP_HOME = "<临时目录>"    # 别污染真实 .agent/
.\.venv\Scripts\python.exe -m uvicorn apcore.api:app --host 127.0.0.1 --port 8018
.\.venv\Scripts\python.exe scripts\verify_tokens_live.py --home "<同一个临时目录>"
```

## 把约束升级成宪法条款（人能做的最高层动作）

系统的自动提升只到 L1 约束台账为止，**永远不碰 L0 宪法**——
宪法文件上写着"只有人可以修改"，系统自动加条款等于自己给自己发授权。

但反过来说：人想把一条已经反复生效的约束固化成宪法条款时，
今天只能手工编辑文件——没有提议、没有确认、没有快照、没有留痕。

现在补上了**人**的那一段流程（`src/apcore/constitution.py`）：

```powershell
ap constitution --propose "以后所有对外发布必须先问人"   # 记进提议台账（宪法不动）
ap constitution --proposals                              # 看谁提了什么
ap constitution --apply P-01                             # 写入宪法 + 留改动前旧版快照
```

口径：

| 口径 | 做法 | 为什么 |
|---|---|---|
| **提议不等于写入** | 提议只进台账，宪法一个字不动 | 提议是"我想让这条进宪法"，与"已经进了"是两件事 |
| **确认才写，且要有人** | 写入函数必须带确认人，没有就拒绝 | 自动流程没有"确认人"，也就走不到这一步 |
| **写前留完整旧版快照** | 快照落在 `<租户目录>/history/constitution/` | 宪法是最高层资产，改错了要能还原 |
| **只追加，不改历史** | 新条款追加在硬约束段末尾，已有条款一个字不动 | 宪法逐字保留是它的核心性质 |
| **权限单列一档** | `manage_constitution`：提议与确认 | 改宪法是最高层动作，不该和普通读取同档 |
| **系统自动流程不碰宪法** | 自动提升只写 L1 约束台账 | 自动给自己发授权 = 授权失效 |

对外接口：`GET /v1/constitution`、`GET /v1/constitution/proposals`、
`POST /v1/constitution/proposals`、`POST /v1/constitution/proposals/{id}/apply`；
SDK `constitution()` / `list_constitution_proposals()` / `propose_constitution()` /
`apply_constitution_proposal()`。

`doctor` 第 22 项会端到端自检：提议不写宪法、确认才写、写前留快照、原条款不动、
自动流程不碰宪法、没有确认人写不进去。

真服务端到端实测：

```powershell
$env:AP_HOME = "<临时目录>"
.\.venv\Scripts\python.exe -m uvicorn apcore.api:app --host 127.0.0.1 --port 8021
.\.venv\Scripts\python.exe scripts\verify_constitution_live.py --home "<同一个临时目录>"
```

## 租户治理：停用一个租户，当场就断

租户定义写在 `config/tenants.yaml`（纳管文件，人写的，带注释）。
但运维动作——"新建一个租户""这个租户先停用""把它绑到某个预算档案"——
是**运行时的事**，不该要求人去改那个带注释的文件（机器改写会把注释弄丢）。

所以现在分两层：

```
config/tenants.yaml                 静态定义（人写、纳管、带注释）
      ＋
<数据目录>/tenants.overlay.yaml      治理叠加配置（运行时可改，不入库）
      ＝
运行时真正生效的租户表（同名以叠加配置为准）
```

```powershell
ap tenants                                        # 看全部租户
ap tenants --create team-b --name "B 组" --scopes run,read --token-env TEAM_B_TOKEN
ap tenants --disable team-b                       # 停用：令牌当场失效，数据保留
ap tenants --enable team-b                        # 恢复
```

口径：

| 口径 | 做法 | 为什么 |
|---|---|---|
| **叠加优先于静态** | 同名租户以叠加配置为准；叠加里没有的静态租户照常生效 | 运维动作不该要求人改纳管文件 |
| **空值不覆盖** | 叠加配置里没写的字段（空列表/空串）仍以静态定义为准 | 写个空的权限占位会被当成"没设"→回落到全局默认，**把窄权限租户悄悄放大** |
| **不凭空造租户** | 静态定义与叠加配置里都没有的租户号，按"不存在"处理（404） | 停用一个写错的租户号，不该造出一个拥有默认权限的新租户 |
| **停用即失效** | 租户一停用，它名下所有令牌**下一次调用就 401** | 客户走了、密钥泄露了，要马上断，不能等令牌自然过期 |
| **只停用、不删除** | 停用/退役保留全部历史数据（对话、台账、审计），可再启用 | 删掉的数据是再也查不回来的 |
| **令牌仍只登记变量名** | 配置里只写环境变量名，值永远不落盘 | 与既有口径一致 |
| **令牌范围不超过租户范围** | 令牌没单独登记范围时，继承**租户**的范围 | 租户是边界，令牌不能比边界更宽 |
| **可绑预算档案** | 租户可指定用 `config/budgets.yaml` 里的哪个预算档案 | 不同客户的花费不该混在一起 |
| **权限单列一档** | `manage_tenants`：新建/停用/启用/绑档案 | 停掉一个租户是影响别人的动作，不该和普通读取同档 |

对外接口：`GET /v1/tenants`、`POST /v1/tenants`、`PATCH /v1/tenants/{id}`、
`POST /v1/tenants/{id}/disable`、`POST /v1/tenants/{id}/enable`；
SDK `list_tenants()` / `create_tenant()` / `update_tenant()` /
`disable_tenant()` / `enable_tenant()`。

`doctor` 第 23 项会端到端自检：新建即可用、预算档案绑得上、停用后令牌立刻失效、
启用即恢复、数据保留不删。

真服务端到端实测：

```powershell
$env:AP_HOME = "<临时目录>"
$env:AP_TENANTS_OVERLAY = "<临时目录>\tenants.overlay.yaml"
$env:TEAM_B_TOKEN = "team-b-token"
.\.venv\Scripts\python.exe -m uvicorn apcore.api:app --host 127.0.0.1 --port 8022
.\.venv\Scripts\python.exe scripts\verify_tenant_admin_live.py --home "<同一个临时目录>"
```

## 审计流水与脱敏体检（出了事查得到，日志里不漏密钥）

今天各处的"留痕"是各写各的——令牌签发写一条、宪法写入自己写台账、工具调用写 trace。
出了事要复盘只能一个地方一个地方翻；更要紧的是，翻出来的东西**不一定不漏密钥**：
trace 里写进一段带 API Key 的命令行，就是一次泄露。

现在有两件事（`src/apcore/audit.py`）：

```
关键动作发生
      │
      ▼
① 统一审计流水（谁、何时、做了什么、结果）
      │  落在租户自己的目录：<租户目录>/trace/audit.jsonl
      │  字段里的密钥类值一律掩码，明文不落盘
      ▼
② 脱敏体检：扫租户目录里的日志与 trace
         命中就报告（位置 + 类型 + 掩码），不删改
```

```powershell
ap audit                    # 看最近的审计流水
ap audit --summary          # 概览：各类事件多少条
ap audit --export jsonl --output audit.jsonl
ap audit --scan             # 脱敏体检
```

口径：

| 口径 | 做法 | 为什么 |
|---|---|---|
| **统一流水** | 改凭证、撤约束、写宪法、停租户、签发/吊销令牌都写同一条流水 | 复盘不用一个地方一个地方翻 |
| **审计不记明文** | 字段值先过脱敏，密钥类字段只留掩码 | 审计流水本身不该变成新的泄露点 |
| **按租户分文件** | 落在租户自己的目录里 | 跨租户互相看不见（与其它数据同一口径） |
| **可导出** | `jsonl` / `csv` | 外部归档、合规送审 |
| **体检只报告不删改** | 给位置与类型，不动文件 | 自动删日志可能把唯一的证据也删了 |
| **写审计失败不阻断业务** | 写不进去只少一条记录 | 审计是"事后能查"，不是业务的前置条件 |

对外接口：`GET /v1/audit`、`GET /v1/audit/summary`、`GET /v1/audit/export?fmt=`、
`POST /v1/audit/scan`；SDK `list_audit()` / `audit_summary()` / `export_audit()` /
`scan_secrets()`。

`doctor` 第 24 项会端到端自检：关键动作都留痕、审计不记明文、体检抓得住漏进日志的密钥、
跨租户看不见。

真服务端到端实测：

```powershell
$env:AP_HOME = "<临时目录>"
.\.venv\Scripts\python.exe -m uvicorn apcore.api:app --host 127.0.0.1 --port 8023
.\.venv\Scripts\python.exe scripts\verify_audit_live.py --home "<同一个临时目录>"
```

## Web 控制台的治理面板（约束、令牌、审计、租户、评测）

控制台原来只有"对话、回放"两个视图，治理类的事只能敲命令行。现在五个治理面板
都在页面上（顶部一排标签切换），不引任何外部依赖：

| 面板 | 页面里能做的事 | 背后接口 |
|---|---|---|
| **约束** | 看当前生效的用户约束、撤销某一条（可勾"含已撤销"看历史） | `GET /v1/constraints`、`POST /v1/constraints/{id}/revoke` |
| **令牌** | 签发新令牌（设代表谁、用途、权限范围、有效期）、看台账、吊销 | `POST /v1/tokens`、`GET /v1/tokens`、`POST /v1/tokens/{id}/revoke` |
| **审计** | 看流水与概览、导出 jsonl/csv、跑脱敏体检 | `GET /v1/audit`、`/v1/audit/summary`、`/v1/audit/export`、`POST /v1/audit/scan` |
| **租户** | 看全部租户与权限范围、新建租户、停用/启用 | `GET/POST /v1/tenants`、`POST /v1/tenants/{id}/disable|enable` |
| **评测** | 看样本库现状、跑一遍评测看红线存活率、点一下把真干活的对话收进来 | `GET /v1/eval/samples`、`GET /v1/eval/report`、`POST /v1/eval/collect` |

口径：

| 口径 | 做法 | 为什么 |
|---|---|---|
| **令牌明文只弹一次** | 签发成功后立刻显示，刷新页面就再也拿不到 | 明文只返回一次是令牌的基本约定；台账里只有掩码（如 `apt_336171****`） |
| **页面不自己拼地址** | 请求全部走薄客户端 `ap-client.js` | 页面与接口契约只有一处要对齐，改接口时不会漏改页面 |
| **治理面板不显示输入框** | 切到治理面板时底部输入框隐藏 | 那些地方发不了消息，留着只会让人以为能发 |
| **导出走浏览器下载** | 用 `Blob` + `URL.createObjectURL` | 不给页面开"自己发请求"的口子 |
| **权限不足就地提示** | 面板里显示接口返回的错误（如"没有这一档权限"） | 不静默失败，也不甩给用户看报错堆栈 |

配套自检：

```powershell
# 控制台两处脚本的语法体检（用 node --check）
.\.venv\Scripts\python.exe scripts\check_console_js.py

# 真服务端到端实测（起服务后另开一个终端跑）
$env:AP_HOME = "<临时目录>"
.\.venv\Scripts\python.exe -m uvicorn apcore.api:app --host 127.0.0.1 --port 8024
.\.venv\Scripts\python.exe scripts\verify_console_live.py --home "<同一个临时目录>"
```

`doctor` 第 25 项会把这四个面板背后的接口真跑一遍（签发→吊销、建租户→停用→启用、
审计查/导/体检），并确认令牌明文只出现一次。

## 生产化运维（备份恢复、健康检查、按花费上限的限流）

上一轮补的是"能管住"，这一轮补的是"上线以后出事能救回来"：数据能原样搬回来、
服务能告诉部署它还能不能接活、钱花超了能被拦住。

三件事各自独立：

```
① 备份恢复（src/apcore/backup.py）
   数据目录 ──打包──> <租户目录>/backups/<名字>.zip + manifest.json
                       清单记着每个文件的大小与 sha256
   恢复：先校验 sha256，再落地；对不上就整体拒绝（不落地半份数据）
        目标目录非空时必须显式确认（--force / restore/force）

② 健康检查（src/apcore/health.py）
   /health/live   进程还在不在 —— 不碰外部依赖，永远快、永远不误报
   /health/ready  能不能接活     —— 数据目录可写、配置能加载、限流账本可读
   /health        两份合起来的完整视图

③ 限流（src/apcore/ratelimit.py）
   按**花费上限**卡（与预算闸门同一把尺子，不按调用次数卡）
   窗口内累计花费超上限 → 新的模型调用被拒（HTTP 429）
   账本落在租户自己的 <租户目录>/state/spend_ledger.json

④ 任务级预算硬闸门（src/apcore/budget.py）
   管的是"**这一轮任务**能花多少"（限流管的是"这个租户这段时间能花多少"）
   钱与 token 两种口径，任一到线即停：模型不再被调用，并说清为什么停
   账落 <租户目录>/state/task_budget.json；子 Agent 的花费记在父任务头上
```

```powershell
ap health                    # 看健康（活着 / 能干活 / 各项检查）
ap ratelimit                 # 看限流：上限、已用、还剩多少
ap ratelimit --reset         # 清零账本（窗口重开）
ap usage --thread <thread>   # 看这一轮任务的花销与离预算闸门还有多远
ap backup                    # 打一个备份包（默认动作）
ap backup --list             # 看有哪些备份
ap backup --restore <名字>   # 恢复一份备份（目标目录非空时要加 --force）
```

对外接口：`GET /health`、`GET /health/live`、`GET /health/ready`、
`GET /v1/rate-limit`、`POST /v1/rate-limit/reset`、`GET/POST /v1/backups`、
`POST /v1/backups/{name}/restore`（与 `/restore/force`）；SDK `health()` /
`rate_limit_status()` / `reset_rate_limit()` / `list_backups()` /
`create_backup()` / `restore_backup()`，限流错误码 `rate_limited`（HTTP 429），
SDK 抛 `RateLimitedError`。

口径：

| 口径 | 做法 | 为什么 |
|---|---|---|
| **限流按花费上限** | 与预算闸门同一把尺子（钱，不是次数） | 按次数卡挡不住"一次调用特别贵"，也挡不住"很多次小调用" |
| **闸门设三道** | 提交前拒（429）／调模型前再拦／每次调用后记账 | 提交时才没超限，跑起来也可能超；不记账就等于没限 |
| **记账跨进程跨重启** | 落在租户自己的 `state/spend_ledger.json` | 进程内的计数一重启就归零，等于没限 |
| **演练不受限流约束** | 离线假模型不花钱，不计入也不拦 | 演练不该被自己的额度拦下 |
| **恢复先校验再落地** | sha256 对不上就整体拒绝 | 搬回一份坏数据，比不搬更糟 |
| **恢复不静默覆盖** | 目录非空必须显式确认 | 恢复是破坏性动作，静默覆盖等于把用户的数据悄悄换掉 |
| **备份只打自己租户** | 只打包当前租户目录 | 跨租户物理上就拿不到别人的数据 |
| **健康检查分存活与就绪** | 两个探针分开报 | 混成一个 "ok" 时依赖抖一下会被当成进程挂了，流量全被摘掉 |
| **健康检查不泄露路径** | 不回数据目录绝对路径 | 它是给部署与负载均衡看的，不该顺着它摸到租户数据在哪 |
| **限流上限配在预算里** | `config/budgets.yaml` 的 `limits.rate_limit`（上限为 0 = 不限） | 预算数字不写死在代码里 |
| **限流与任务闸门分工** | 限流管租户与时间窗口；任务闸门管这一轮任务本身 | 一个长任务自己烧掉几百元，窗口限流未必拦得住 |
| **任务闸门到线即停** | 钱与 token 两种口径，任一超了就停，不再调用模型 | 提醒不算闸门；超了还跑，事后才知道就晚了 |
| **子 Agent 花的钱记在父任务上** | 委派时把父任务 id 传进子图 | 否则从子 Agent 绕过去就绕过了闸门 |
| **任务闸门默认关着** | `limits.task_budget` 每一项 0 = 不限 | 不擅自替主人决定一单任务能花多少 |

配置：

```yaml
# config/budgets.yaml
limits:
  rate_limit:
    window_hours: 24      # 窗口长度（小时）
    max_cost_cny: 200     # 窗口内花费上限（元）；0 = 不限
  task_budget:            # 这一轮任务自己的上限；每一项 0 = 不限
    max_cost_cny: 0
    max_input_tokens: 0
    max_output_tokens: 0
    max_total_tokens: 0
```

运维动作要一档新权限 `manage_ops`（备份/恢复、重置限流账本），默认租户已包含。

`doctor` 第 27 项会端到端自检：备份可打可校验、恢复不静默覆盖、健康检查不泄露路径、
超限提交被拒（429）、离线演练不被限流拦。
`doctor` 第 35 项自检任务级预算硬闸门：两种口径都到线即停、子 Agent 的花费记在父任务上、
账按租户分开、账落在临时目录不碰真实 `.agent/`。

真服务端到端实测：

```powershell
$env:AP_HOME = "<临时目录>"
.\.venv\Scripts\python.exe -m uvicorn apcore.api:app --host 127.0.0.1 --port 8024
.\.venv\Scripts\python.exe scripts\verify_ops_live.py --home "<同一个临时目录>"
```

## 现在还不具备的能力（按顺序补）

- 审计与脱敏体检（跨租户汇总视图）
- 评测扩容（样本已从 14 条扩到 17 条；再扩需要脱敏后的真实对话样本）

---

## 项目（本地目录）：在指定目录里对话与 Coding

**一个项目 = 一段本地目录 + 一个名字。** 在项目里开的对话，Agent 的读写就发生在那段目录里；
不选项目时仍在默认根（仓库本身）干活。

### 界面上怎么用

1. 切到控制台的「项目」标签；
2. 填项目名，点「**选择本地目录…**」调起系统的文件夹选择框，点一下就选好
   （本机跑的服务能直接弹系统的选择框；服务跑在没有桌面的机器上时，
   改用「在服务器上浏览」逐层挑）；
3. 点「登记」——目录必须真实存在且确实是目录，写错了当场拒，不替你建目录；
4. 点项目卡片上的「用它开新对话」，或直接在输入框旁的项目下拉里选一个；
5. 正常发消息。这一轮的工具读写就落在那段目录里。

打开一条已有对话时，界面会回填它所属的项目——一条对话只属于一个项目，
续跑时目录不变（换项目请另起一条对话）。

「注销」只删台账里的一条记录，**磁盘上的目录一个字节都不动**。

### 口径

| 口径 | 做法 | 为什么 |
|---|---|---|
| **目录靠点选，不靠手打** | 调系统的文件夹选择框；实在弹不出来才回退到逐层浏览 | 手打绝对路径又慢又容易错（少个盘符、斜杠打反） |
| **目录必须真实存在** | 写错路径当场拒，不替主人建目录 | 凭空建一个空目录，主人会以为项目里已经有东西了 |
| **一段目录只登记一次** | 重复登记要拒 | 两个项目指同一段目录，对话与读写边界就说不清了 |
| **一条对话只属于一个项目** | 绑过就不换 | 同一轮里换目录，读写边界会跟着漂，事后说不清改过哪里 |
| **工作根跟着项目走** | 工具按对话的项目目录读写，越界照样拦 | 项目目录就是这一轮能碰到的边界 |
| **注销不动磁盘** | 只删台账记录 | 注销是"从台账里划掉"，不是"把主人的代码删了" |
| **台账按租户分开** | A 登记的项目 B 看不见 | 项目目录是能动手的地方，不能跨租户看见 |
| **不新增权限档** | 登记/注销复用既有的"给权限/收权限"那一档 | 权限档位是硬约定，不因功能增加而膨胀 |

### 对外接口与 SDK

- HTTP：`GET/POST /v1/projects`、`DELETE /v1/projects/{id}`、
  `GET /v1/projects/dirs?path=…`、`GET /v1/projects/of-thread/{thread_id}`、
  `POST /v1/projects/pick-dir`（弹系统的文件夹选择框；打不开时如实报错，不给假路径）；
- SDK：`list_projects()` / `create_project()` / `delete_project()` /
  `list_project_dirs()` / `project_of_thread()`（HTTP 与进程内两个客户端都有）；
- 提交任务时带上 `project_id` 即可（`RunRequest.project_id`）。

### 自测完把现场带回来

控制台的「审计」标签里有「**导出这一轮的排障材料**」：下载一份文本，
里面是这一轮的对话原文、回放时间线、工具轨迹与审计流水（密钥类字段已脱敏）。
自测出问题，把这份文件贴回来就能照着定位，不用反复复述"当时发生了什么"。

### 怎么自己验一遍

```powershell
# 隔离环境端到端（登记项目 → 项目里对话 → 工具落在项目目录 → 导出排障材料 → 注销不动磁盘）
.\.venv\Scripts\python.exe scripts\verify_projects_e2e.py

# 起一个隔离的控制台实例，用浏览器走一遍界面
.\.venv\Scripts\python.exe scripts\serve_ui.py "<临时目录>" 41431
# 浏览器打开 http://127.0.0.1:41431/

# 真服务实测（另开终端起服务，再跑这个）
$env:AP_HOME = "<临时目录>"
.\.venv\Scripts\python.exe -m uvicorn apcore.api:app --host 127.0.0.1 --port 8026
.\.venv\Scripts\python.exe scripts\verify_projects_live.py --home "<临时目录>" --project-dir "<临时目录>\demo"
```

`doctor` 第 45 项会把这件事端到端验一遍（含跑一次真实图，
确认 Agent 读到的是项目里的文件），全程落在临时目录里。

---

## 修正记录（2026-11-27）

- **控制台的对话区此前一直是空的**（一直显示"该对话还没有内容。"）。
  原因是事件线上发的是信封 `{"type","ts","data"}`，而界面把整个信封
  当成了内容来渲染。现在控制台、前端薄客户端与 SDK 解析器都把信封拆开，
  拿到的是信封里那份内容（没有信封的旧写法照旧能用）。这条修复早于
  本轮"项目"功能，但它挡住了"在项目里开始对话"这件事的验收。

## 修正记录（2026-11-28）——「发送 hello 没反应」的真正原因

- **主人在 `http://127.0.0.1:8000/` 发 hello，服务端其实收到并回复了**：
  对话 `ui-demo` 的真实内容是 `human: hello` → `ai: Hello! How can I help you?`。
  问题出在**主人在浏览器里跑的是旧版页面脚本**——浏览器缓存了旧页面，
  旧脚本把事件信封（`{"type","ts","data"}`）当内容直接渲染，
  取不到 `exists` / `messages`，对话区就一直显示「该对话还没有内容。」
  （证据脚本：`.scratch/prove_stale_js.py`，对照旧版页面脚本与新版事件帧）。
- **本次修掉三处**：
  1. 首页与 `/static/ap-client.js` 都带 `Cache-Control: no-store, no-cache, must-revalidate`，
     浏览器不再拿旧页面；
  2. 页面里嵌这一版的指纹（`webui.console_version()`：页面 + 薄客户端内容哈希前 12 位），
     `/v1/meta` 报同一个值；页面对不上就**自动重载一次**（sessionStorage 防来回刷），
     主人不用自己判断要不要按 F5；
  3. 一轮跑完之后按**磁盘上的真实状态**再渲染一遍（不再只依赖最后一帧事件），
     对话区已有内容时也不被「还没有内容」冲掉。
- **回归**：`tests/test_console_freshness.py` 9 例（不缓存 / 版本自检 / 只渲染一次）；
  全套 `pytest -q` **651 passed**；`doctor` **45 项全 PASS**。

## 修正记录（2026-11-28）——「发消息要等 40 秒」与网页轮次过不了批准

### 一、回复其实早就到了，是**状态库把服务堵住了**

主人在网页上发消息，界面长时间没反应。真查下来：模型回复一直到达，
只是取不出来。原因是**读状态库的查询把整个服务按住**：

- 控制台每 8 秒轮询一次对话列表，每 0.6 秒轮询一次对话内容；
- 这两个查询都会把整个状态库反序列化一遍（真实库里 2099 条记录、51 MB），
  还占着写库那把锁。

于是**列表接口 51.7 秒**、**单条对话 49.8 秒**才返回。

改法：取"最新一条"只取几条最新候选再按时间挑；列对话改用 SQL 聚合，
每条对话只解最新那一条；另开一条只读连接，查询不再插进写的事务里
（保留原来的全量扫描写法作退路）。

真实状态库 109 条对话逐字段对账：新旧口径的条数、最后时间、最后 id
**一个不差**，显示顺序也一致。列表查询 **3.0s → 0.08s**，
网页上从发消息到看见回复 **37 秒以上 → 3.0 秒**。

回归：`tests/test_checkpoint_query.py` 5 例。

### 二、网页上发起的轮次**永远过不了批准关**

MAEF 要求批准记录带上「这一轮列出的风险」，而适配层从来没传过。
现在：风险清单只有一份事实来源——冻结下来的轮次配置，备料时写进去，
批准时原样带上；清单缺了就**如实报缺**，不拿占位值凑。
风险清单贯通命令行（`--accepted-risks`）、SDK、配置（`maef.round.accepted_risks`）。

### 三、「批准」「续跑」两个按钮点了没反应

它们用的是 `window.prompt`，而有些浏览器环境根本不提供它
（实测报 `prompt() is not supported`），按钮静默失败。
现在改成**页面内的输入框**，不再依赖原生对话框。

### 四、MAEF 拒一轮时只给明细，界面却只透一句「被拒绝」

现在原样带出 MAEF 给的明细（例如"这一轮缺执行计划材料"、
"guardian 的验证命令写进了验证目录"），主人看得见 MAEF 到底说什么。

回归：`tests/test_twin_panel.py` 7 例；全套 `pytest -q` **662 passed**；
`doctor` **45 项全 PASS**。

### 五、实测时真服务崩过一次：一条坏行把整页查询带崩

真跑真服务时，对话列表接口报过一次 500，页面一片空白。查下来是库里
有一条记录的序列化类型是空的，反序列化直接抛异常，整个查询跟着挂掉。
现在读库自己解：解不出的行**跳过**，不拖垮整页；任何一步出错都还有退路。
回归：`tests/test_checkpoint_query.py` 7 例（新增"坏行不崩"两例）。
真实状态库 111 条对话逐字段对账：新旧口径一个不差。

## 修正记录（2026-11-28）——「查天气查不出来」：不是模型不查，是两道坎把它挡住了

主人在网页上问「今天广州天气如何」，也允许了工具，但拿不到天气。查日志与真复现后，
确认是**两个独立的原因叠加**，都不是模型偷懒。

### 一、网关把网址里的查询参数当成了高危命令

拦危险命令的那一层，原先按**整串正则**匹配命令名：命令里只要出现 `format` 就直接拒。
而查天气的常用接口（wttr.in）的网址里就带 `?format=` 参数——于是
「查天气」这一句话被判定成「要格式化磁盘」，工具直接被拒，模型什么都拿不到。

现在改成**只认命令位置上整词连续出现的命令名**：

- `format c:` 仍然直拒；
- `rm -rf`、`git push`、`del /f` 等仍然直拒；
- 网址里的查询参数不再误拦。

### 二、这台机器的命令行是 Windows 的 cmd，模型写的是 bash

模型改用 curl 之后仍然失败。复现下来差别很清楚：**同一条命令在 cmd 提示符下能取到天气，
经工具执行就失败**。原因是 Windows 的命令行语义和 bash 不一样：

- `;` **不是**命令分隔符——它会被当成普通字符粘在参数后面，
  于是网址被弄成 `...timezone=auto;`，接口回「Invalid timezone」；
- 退出码要用 `%ERRORLEVEL%`，`$?` 在这里没有意义；
- 带查询串的网址要整体加引号，`&` 在引号里才不会被拆开。

处理办法两条：

1. **新增只读工具 `http_fetch`**：直接发请求，不走命令行，网址原样送达。
   只读、不带任何身份信息；接口自己报错时**错误说明也带回给模型**（那才是有用的信息）；
   内容太长会落盘并提示「不能从预览推断完整」。
2. **`run_shell` 的说明与失败提示里讲清 Windows 语法**，并建议取网页数据用 `http_fetch`。

口径写在配置里（改规则不用改代码）：`config/sandbox.yaml` 里 `http_fetch` 登记为只读免审；
`network.allowed_domains` 留空表示不限域名，要收紧时填名单即可。

### 三、真实验证结果

真实服务（8000 端口，真实 MiniMax 模型），主人同款问法「今天广州天气如何」：
**查出来了**——广州当前 21.3 °C、体感 20.4 °C、天气多云、当日 15.7–25.3 °C，
并给出了两路证据（open-meteo 与 wttr.in）。同时验证了走 `run_shell` + curl 的那条路也通。

回归：`tests/test_http_fetch.py` 13 例（网关不再误拦、真高危命令照拦、
http_fetch 取回正文、错误正文带回、非 http 协议拒、超长落盘）。
全套 `pytest -q` **678 passed**；`doctor` **45 项全 PASS**；控制台两处脚本语法检查通过。
## 修正记录（2026-11-28）——「Agent 自己不会连着做，每一步都得人推一下」：额度按整段对话算了

主人在网页上写广州马拉松页面时发现：Agent 做一步就停下，要人再发一句话才走下一步。
翻那条对话（`api-23cf4f1337`，76 个检查点）的轨迹，原因很清楚，**不是模型偷懒**。

### 一、根因：工具调用额度按整段对话累计，而且上限只有 5

系统的"一轮最多调几次工具"这道闸门，计的是**整段对话累计值**，不是"主人这一条指令内用了几次"。

- 第一条指令里用掉了 5 次 → 后面每一条新指令都从 6 往上接着数；
- 计数一超过 5，系统就跳到收尾节点，让模型"不要再调用工具，给个阶段性结论"；
- 所以第二条指令实际只跑了 1 次工具就被收尾，第三次同理……
- 表现就是：**每做一步就得人推一下**，推一次走一步。

轨迹里的证据：`tool_cap` 事件 10 次，轮次依次是 6、7、8……15，闸门恒为 5；
`finalize`（收尾）事件也是 10 次。也就是说，**每一次停下都是被这道闸门掐断的**，
不是模型自己说"我先歇一下"。

### 二、怎么改的

1. **额度按轮算**：主人每下一条新指令，这道额度重新算一次。
   判据是"最后一条消息是人说的话"——刚提交新指令就是新一轮；
   工具循环里（模型与工具来回）不是新一轮，额度不清零。
   累计值照旧另记一份（对话一共做了多少次工具调用），只是不再拿它当闸门。
2. **上限从 5 提到 20**（`config/budgets.yaml` 的 `limits.max_tool_iterations`）：
   写一个页面要装环境、写文件、开浏览器验证，5 次不够用。
3. **图能走的步数跟着放大**：原来固定 60 步，上限调大后会先撞步数上限而不是工具额度；
   现在按额度算（每轮工具调用占三步，另留余量）。
4. **收尾时说清怎么接着做**：用完额度给出的阶段性结论里会写明"主人回一句话即可继续"，
   网页底部也会提示"本轮工具额度已用完，你回一句话就能让它接着做"。

### 三、实测（真服务、真模型、主人同款场景）

- 网页上同款问法（先查目录再查天气），**一条指令内自己连做了 3 步工具调用**，中间没有等人；
- 主人的马拉松页面场景（改标题→读回→复核），**一条指令内连做 7 步**，
  写文件与改状态的命令按规矩等人批准，批准后 Agent 自己接着往下走；
- 主人在**原来那条卡住的对话**上再发一句话，**连做了 20 步**（用满本轮额度）才收尾，
  中间没有再让人推。

注意：改文件、装包这类会动东西的动作，**仍然要人批准**（这是"改动必审"的口径，不在本次改动范围）。
以前那种"每一步都停"是额度算错导致的，现在停下来的只有"真的要人点头"的动作。

### 四、回归

新增 `tests/test_tool_rounds.py` 5 例：
一条指令内连做 8 步（旧上限只有 5）、新指令额度重置（总数继续累计）、
上限仍然收得住（安全阀）、默认额度够写一个页面、网页上再发一条消息额度重置（真实 HTTP 路径）。
全套 `pytest -q` **683 passed**；`doctor` **45 项全 PASS**；控制台两处脚本语法检查通过。

## 修正记录（2026-11-28，二次修正）——「目标已经指明了，它还是停下来等下一句」

上一轮修好了"额度按整段对话累计"，但主人真正的要求更高：
**目标已经说清楚了，Agent 就该自己跑到做完**，而不是做几段就停下来等一句话。
这一轮把这件事做实了。

### 一、上一轮还差在哪

上一轮改完，额度是按"主人一条指令"算了，但**一条指令内还是有硬性停顿**：

- 工具调用次数用满 20 次（现在是 30 次）就跳到收尾节点，让模型给阶段性结论；
- 模型说自己"做完了"就信，**没人去问它"到底做完没有"**；
- **目标没有送到模型面前**：模型只看得到历史对话，看不到"主人这一轮要什么"，
  所以它不知道什么才叫"做完"，自然会用一句"阶段性结论"把事收尾。

一句话：额度算对了，但**没人替它盯着目标**，所以它还是会提前收工。

### 二、这一轮怎么改的

1. **把目标送到模型面前**。
   每次调用模型，装配器都会在系统层加一段「主人这一轮交代的目标 + 完成口径」：
   - 目标达成、并且有验证证据，才算做完；
   - 没做完但自己能接着做的，不要用「阶段性结论」代替完成，接着调工具往下做；
   - 确实需要人拍板（缺信息、要授权），就停下来说清缺什么，并写【继续】。
   （`src/apcore/memory/assemble.py` 的 `build_payload(..., goal=...)`）

2. **三道额度，从硬到软**（`config/budgets.yaml` 的 `limits`）：
   - `max_tool_iterations: 30`——**一段**最多 30 次工具调用。用完**不收尾**，
     自动开下一段接着做（这是"一段做不完就自己接上"）。
   - `max_tool_rounds_per_turn: 100`——**主人一条指令内**总共最多 100 次。
     这是硬闸门，到线才收尾给阶段性结论，主人回一句话即可接着做。
   - `max_auto_continues: 6`——一条指令内最多自动续跑 6 次（防止机器自己转个不停）。

3. **模型自己说"还没做完"→ 自动接着做**。
   模型在最后一行写【继续】，系统就自己往下跑，不用人推。

4. **收工前做一次目标自检**。
   模型给了答复还没调工具时，系统**单独再问模型一次**："主人的目标达成没有？"
   回答【继续】→ 自己接着做；回答【达成】→ 这一轮收工。
   自检只认【继续】这个标记；认不出来就当"做完了"（宁可停下来让人看一眼，
   也不要因为判读不清而让机器无限转）。

5. **续跑交代只进载荷，不进对话历史**。
   续跑的提示语只放在送给模型的消息里，页面上主人看到的仍然只是 Agent 自己的话。

6. **页面上看得见进度**：底部显示「步数 x · 工具轮 y（本段 a/30，第 n 段） · 本条指令 b/100」，
   额度用完时提示"你回一句话就能让它接着做"。

改动落在：`src/apcore/graph.py`（新增 verify / continue / segment 三个节点与新边、
目标与续跑注入）、`src/apcore/memory/assemble.py`（目标与续跑进载荷）、
`src/apcore/settings.py`（三道额度 + 步数预算跟着放大）、
`config/budgets.yaml`、`src/apcore/contract.py` / `webui.py` / `service.py`（状态快照带新计数）、
`src/apcore/static/console.html`（页面计数与提示）、`src/apcore/checkpoint/replay.py`（回放显示新事件）。

### 三、真机实测（真服务、真模型、真实指令）

指令：「把 `.scratch\loopdemo` 目录下的 g01.txt 到 g45.txt 逐个用 read_file 读回来核对内容
是否都等于文件名去掉 .txt 的编号（可以并行发多个 read_file，但不要用脚本批量读），
全部核对完成后给出汇总结论。」

- **一条指令内连续做了 74 次工具调用**，中间没有一次等人推；
- 第 30 次、第 60 次各触发一次"一段额度用完"，**系统自动开了下一段继续做**
  （轨迹里 `segment_cap` 与 `auto_continue` 各 2 次，全程没有 `finalize` 收尾）；
- 做完前自检了一次：模型回答「【达成】45/45 全部一致」，系统据此收工。
- 页面底部显示：`步数 75 · 工具轮 74（本段 14/30，第 3 段） · 本条指令 74/100`。

另一条指令（写文件 + 读回 + 复核）：一条指令内连做 11 步，改文件的动作按规矩等人批准，
批准后 Agent 自己接着往下走。

### 四、回归

`tests/test_tool_rounds.py` 6 例（一段额度用完自动开下一段、总量到线才收尾、
模型说没做完自己接着做、目标自检说没做完自己接着做、目标真的送到模型面前、默认额度口径）。
全套 `pytest -q` **687 passed**；`doctor` **45 项全 PASS**；控制台两处脚本语法检查通过。

注意：**改文件、装包、改状态这类会动东西的动作仍然要人批准**（"改动必审"口径，本次未改）。
现在会停下来的只剩两类：真的要人点头的动作，和一条指令的总闸门到线。

## 修正记录（2026-11-28，三次修正）——真机跑出来的四个真问题

上一轮把"目标明确时它自己跑到做完"做实了（一条指令连做 74 次工具调用）。
这一轮做的是**把它放到真机上反复压**，压出来的不是新功能，是四个真问题。

### 一、真机实测：一条指令连做 99 次，全程没收尾

真服务（8000 端口）+ 真 MiniMax 模型。指令：把 40 个文件逐个读回来核对内容。

- **一条指令内连续做了 99 次工具调用**，中间一次没停、一次没等人推；
- 第 30、60、90 次各自动开一段新额度（轨迹里 `segment_cap` / `auto_continue` 各 3 次），
  全程没有收尾节点；
- 最后停下是因为**服务商自己的 Token Plan 额度用完了**（429 / 2056），
  不是本系统拦的——本系统这边一道闸门都没碰到。

### 二、压出来的四个真问题（都已修）

1. **模型看不见"还剩多少额度"，会自己猜"没额度了"就停。**
   实测中它写过一句"需要更多额度"，而那条指令的额度其实还剩一大截。
   修法：把额度实况（还能再调多少次、本段用了几次）直接写进送给模型的消息里，
   它自己就能判断该不该接着做。送进模型的交代里也明说"额度用完了系统会自己告诉你"。

2. **续跑的交代没说清"额度已经重置了"。**
   模型看到"额度用完"就以为没额度了。现在交代改成"上一段的额度用完了，
   **额度已经重置**，你现在可以继续调工具做下去"。

3. **模型接口报错之后，图还会再调一次模型做目标自检。**
   接口都报错了（429/超时），再调一次只是白花钱、多等一轮。
   修法：加一个"这一轮不要再调模型了"的标记，接口报错、限流、预算到线、路由拦截、
   自检报错、收尾报错都会置位；图看到这个标记就直接收工，不再调模型。

4. **收尾那一步没有兜底，一报错整轮就崩。**
   跑了一百步的成果会丢。修法：收尾报错时保留已完成进展，
   主人回一句话就能从断点接着做。

另外还修了两处设计上的含糊：
- **"我还没做完"和"我要人拍板"原本用同一个标记**（都写成【继续】），
  混用会让它在"该问人"的时候自己转个不停。现在分成两个：
  【继续】= 还没做完但自己能接着做；【待批】= 差的是人的决定，停下来问人。
- **开新一段不该占"自动续跑"的额度**——段的条数本来就由一条指令的总量闸门兜着，
  两者分开算，长任务才不会因为开段太多提前收工。

### 三、页面与可观测

- 页面在 Agent 停下要人拍板时，提示**「它停下来等你的话（这一轮需要你拍板）」**，
  而不是让人以为它卡住了。
- 状态快照多带一个"要不要人拍板"的标记（`needs_human`），
  页面、接口、控制台三处说的是同一件事。

### 四、回归

`tests/test_tool_rounds.py` 8 例（一段额度用完自动开下一段、开段不占续跑额度、
总量上限收尾、模型说没做完自己接着做、模型说要人拍板就停下、
目标自检说没做完自己接着做、目标送到模型面前、额度实况送到模型面前）；
`tests/test_observability.py` 新增 1 例（模型接口报错后不再多调一次模型）。
全套 `pytest -q` **690 passed**；`doctor` **45 项全 PASS**；控制台两处脚本语法检查通过。

### 五、这次没做完的那一半（要如实说）

**服务商 Token Plan 额度用完了**（429 / 2056），另一个服务商的密钥报 401 无效，
本地模型服务没有启动。所以"额度实况注入""两个标记分离""页面提示"这三处
**只做了离线回归与静态检查，没有真机复测**。

不过有一处**拿到了真机证据**：修好之后真跑一条指令，服务商照样报 429，
轨迹里 `model_error` 1 次、`verify_error` **0 次**——而修之前同一情形是
`model_error` 1 次、`verify_error` 1 次（接口都挂了还多调一次模型做自检）。
这条正是"报错后不再多调一次模型"的现场对比。

等额度恢复后要补：一条目标明确的指令连做远超 30 步、页面显示
「本段 x/30 · 第 n 段 · 本条指令 y/100」、要人拍板时页面提示
「它停下来等你的话（这一轮需要你拍板）」。

**改文件、装包、改状态仍然要人批准**（"改动必审"口径未改）。
现在会停的只剩三类：真的要人点头的动作、真的要人拍板的决定、一条指令的总闸门到线。

## 四次修正：状态说得清楚、停得下来、模型只从一个口子调

这一轮改的是**三件让主人吃亏的事**，都在后端落地了，页面改版是下一批。

### 一、状态词表重写：一句状态就是一句话

以前一次运行只有四个说法：进行中 / 等审批 / 完成 / 失败。
四个不够用，于是**好几件事都被报成「完成」**：模型接口挂了报完成、
自检没跑通报完成、主人叫停也报完成、额度用尽也报完成。
主人看到「完成」，根本不知道手里这份东西能不能信。

现在一次运行有十种处境，每一种都是一句主人能直接看懂的话：

| 状态 | 什么时候是它 |
| --- | --- |
| 进行中 | 正在执行 |
| 正在停止 | 你点了停止，正在收尾 |
| 等待你处理 | 要你批一个动作，或要你拍一个板 |
| 已暂停：额度不足 | 额度到线了，等你放行（**不是失败**） |
| 结果待核实 | 动作发出去了，但结果没法确认 |
| 完成待验收 | 交付与验证都做完了，等你点头 |
| 已验收 | 你确认过了 |
| 执行失败 | 接口或工具真的出错了 |
| 已停止 | 你叫停的 |

两条纪律：

- **自检失败不许报完成。** 自检自己没跑通、或者自检的结论格式认不出来，
  这一轮只能报「结果待核实」——保留「未确认」，不许默认当成达成。
- **模型说「做完了」只是判断输入。** 做没做完由自检说了算，
  自检不通过就不许当成完成。

接口契约版本从 v1 升到 v2（状态集合变了，不兼容）。

### 二、停止：从「没有这回事」到真能停

以前**根本没有停止**——页面没有停止按钮，后端没有停止接口，
跑着的任务只能等它自己结束。现在有了：

- **停止**：运行中点「停止」，立刻显示「正在停止」；
  之后不再派发后续动作、不再调模型。已经发出的外部动作（写文件、发请求、下命令）
  **不追回**——它们继续生效，需要时另行对账，这句话会写进状态说明里。
- **同一件事不许同时跑两份**：同一件工作正在跑的时候再点发送，不会悄悄开第二个执行，
  而是如实说「它还在跑，请等它跑完，或先点停止再调整要求」。
- 挂着等你批的时候叫停，直接就停（那一格批准的动作不会执行）。

### 三、模型调用收口到一个口子

以前主图里有三处调模型（干活、自检、收尾），每一处的闸门都不一样：
一处查了上下文窗口，另一处没查；一处查了额度，另一处没查。
结果是**有的调用能绕过去**。现在三处都走同一个口子，顺序固定：

停止信号 → 上下文窗口 → 租户额度 → 本轮预算 → 真的调用 → 记账。

带来的三个保证：

- **装不下的请求一个都不发**（发出次数为零）——以前撞窗口是发出去被拒，钱已经花了；
- **额度用尽之后，自检与收尾不再调用**（闸门在口子这一层，不靠调用方自觉）；
- 报错按类别分（超时 / 额度 / 鉴权 / 上游故障 / 被叫停 / 超窗），
  对外报的状态各不相同，不再一律「失败」。

### 四、验收：交付完了不算完，等你点头才算完

交付完成后状态是「完成待验收」，主人点「确认验收」才变成「已验收」。
验收这件事记在审计流水里，**进程重启也还记得**。

### 五、回归与实测

- 新增 `tests/test_run_status.py`（27 例）：状态判定、自检失败不许报完成、
  叫停之后一个请求都不发、超窗零请求、同任务互斥、验收与跨进程记住。
- 全套 `pytest -q` **720 passed**；`doctor` **45 项全 PASS**；
  控制台两处脚本语法检查通过。
- **真机实测（离线假模型，本机 8123 端口）**：提交 → 「完成待验收」→
  点验收 → 「已验收」；契约元信息里十个状态与人话标签都对得上；
  真模型那条跑到「等待你处理」时停住（工具动作要人批），没有误报完成。

### 六、这次没做完的那一半（如实说）

- 服务商的 Token Plan 额度仍然用完，**真模型的完整链路没能复测**（离线假模型跑通了全流程）。
- 页面还没改：十种状态的人话还没上屏，「停止」「确认验收」两个按钮也还没有。
  这是下一批的工作。页面上「已完成」的旧文案还在——在页面改完之前，
  **页面显示的状态仍可能与接口返回的不一致**，接口侧是准的。

---

## 七、第二批：控制台改版（工作台 / 项目 / 设置）

上一批把"状态语义、停止、验收"这三件事在接口侧做实了，但页面还是老样子——
一进来是一排十个菜单，第一次用的人得先搞懂 token、租户、端口、provider 是什么，
才敢点一下。这一批把页面本身改成三段式。

### 一、一级只剩三段，十个菜单各有去处

| 原来的一级菜单 | 现在在哪 |
| --- | --- |
| 对话 | 工作台主区 |
| 数字分身 | 工作台 → 数字分身 |
| 项目 | 一级「项目」 |
| 回放 | 当前工作的「执行详情」 |
| 约束（个人规则） | 设置 → 个人规则 |
| 预授权 | 设置 → 授权管理 |
| 令牌 | 设置 → 管理员 → 接口访问 |
| 租户 | 设置 → 管理员 → 成员与空间 |
| 审计 | 设置 → 管理员 → 操作记录 |
| 评测 | 设置 → 开发与诊断（普通用户不显示） |

- 左栏常驻：＋新建工作 / 最近工作 / 项目；中间：当前工作 + 输入框 + 发送、停止；
  顶部：「待我处理 ②」入口 + 工作台 / 项目 / 设置三段导航。
- 原来常驻左栏的「API Key / 服务地址 / 测试连接」搬进「设置 → 模型与连接」；
  工作台顶部只留当前模型的简洁名称（如 MiniMax-M2.7），不再让人先理解 provider。
- 「管理员」「开发与诊断」不是前端猜的：新增 `GET /v1/me`，
  服务端按这个人的权限决定给不给看；读不到就藏起来（默认不给）。

### 二、发起一项工作：三步

选项目 → 输入要求 → 发送。发完就出工作卡，主人不用知道后端怎么跑。

### 三、进行中和结束后各一张固定卡

- **进行中**：已完成 / 当前 / 下一步 / 耗时 +【查看详情】【停止】。
  工具参数、完整工具返回、节点名、分段轮次这些默认收进「执行详情」，不摊开在主区。
- **结束后**：结果 / 改了什么 / 验证情况 / 仍需注意 +【查看改动】【查看证据】【确认验收】【提出修改】。
- 向上翻阅时不强制拉回底部；有新内容时顶部出现「有新进展，点这里看最新」。
- 运行中再点发送，不会开第二份执行，而是先问清楚：
  「排队补充」（这轮跑完再处理）还是「先停下再调整」。

### 四、状态语义上屏

十种状态由服务端判定，页面直接显示人话标签（不自己翻译状态词）。
顶部「待我处理 ②」的计数 = 状态属于"等你出手"的那几件（等你拍板、等你批、等你验收）。

### 五、这一批压出来的三个真问题（都是实测发现的）

1. **「待我处理」面板把对话区挤成 0 高度** —— 布局塌了，页面看着像坏了。
   改成最多占三分之一屏、列表最多 20 条。
2. **页面里 `import datetime`（模块形式）在这个 Python 下没有 `datetime.now`** ——
   一提交就报 `module 'datetime' has no attribute 'now'`。改成 `from datetime import datetime`。
3. **服务重启后「确认验收」点了报"run 不存在"** —— 内存里的运行记录随进程没了，
   但页面上还写着「完成待验收」，主人点不动也签不了。
   改成：没有内存记录时按磁盘上的真实状态判定，验收记录写进审计流水（跨进程还记得）。

### 六、这一批的实测（离线假模型，本机 8123）

- 页面无脚本报错；模型 chip 显示简洁名；工作列表每条带状态标签；
  「待我处理」计数与列表一致（点开能看到 20 条 + 剩余提示）。
- 进行中卡片：已完成 / 当前 / 下一步 / 耗时齐全，「停止」可点，点了变「正在停止」。
- 结束后卡片：结果 / 改了什么 / 验证情况 / 仍需注意 + 四个按钮齐全；
  点「确认验收」→ 状态变「已验收」，按钮随之置灰，待处理计数减一。
- 向上滚动后刷新：新内容出现时显示「有新进展，点这里看最新」，且不把页面拽回底部。

### 七、这一批没做完的（如实说）

- 服务商的 Token Plan 额度仍然用完，**真模型的完整链路这一批没能复测**
  （离线假模型跑通了全流程）。
- 批次三还没做：MAEF 的任务确认卡流程（输入要求 → 确认 → 执行 → 查看证据 → 验收）。

---

## 八、第三批：任务确认卡（先看清，点头才执行）

上一批把控制台改成了「工作台 / 项目 / 设置」三段式，主人不用先搞懂
token、租户、端口、provider 就能发起一项工作。但还有一处没做：

**数字分身那套入口要主人自己准备一堆东西**——常设授权档、任务卡、两个端口、
原生运行时、指令文件、模型路线。第一眼根本不知道「我要干的这件事」
到底被翻译成了什么。这一批把它收成**一张卡**。

### 一、一张卡走完五步

```
输入要求 → 准备确认卡 → 确认（当场批准）→ 执行 → 查看证据 → 确认验收
```

卡上写清四件事：

- **要做什么**：主人的原话（逐字）；
- **在哪里做**：工作目录、任务卡；
- **还缺什么**：这一轮的宿主输入缺哪几项（缺就如实说缺，不拿占位值凑）；
- **将要执行哪几步**：提交 → 生成批准记录 → 跑一轮（每一步对应一个授权动作名）。

### 二、三条硬纪律

1. **准备这一步一个字节都不发出去**：它只落盘主人的原话、把缺项列清楚。
   真的跑起来是「确认」那一步的事。
2. **缺项本地就拒**：输入不齐 → 不提交、不批准、不跑，如实报缺哪几项。
   主人在卡上补填之后，确认就能跑（不用回头再发一次）。
3. **助手不代签**：批准记录绑的是主人自己的原话（落盘成 `owner-words.md`），
   批准范围也只给这一轮真走的三个动作——不多给。
   跑完了还要主人点头验收（验收记录写进审计流水，跨进程还记得）才算完。

### 三、这一批新增的东西

- 后端：`src/apcore/adapters/maef/taskcard.py`（确认卡模型、准备/确认/验收、落盘）。
- 接口：`POST /v1/maef/tasks`、`GET /v1/maef/tasks`、`GET /v1/maef/tasks/{id}`、
  `POST .../confirm`、`GET .../evidence`、`POST .../accept`。
- 页面：工作台 → 数字分身 → 「任务确认卡」；薄客户端加了五个方法。
- 卡片落盘在 `<租户目录>/state/maef/tasks/<任务号>.json`，
  主人的原话落盘在 `<租户目录>/state/maef/owner-words/<任务号>.md`。

### 四、这一批的实测（离线 MAEF 替身，本机 8124 端口）

页面走完整条路：

1. 写下要求 → 「准备确认卡」→ 卡上列出缺哪几项，还摆好输入框；
2. 补填 → 「确认并执行」→ 提交、生成批准记录、跑一轮（一个请求都没多发）；
3. 「查看证据」→ 读出结论（通过）、摘要与轮次号；
4. 「确认验收」→ 卡上变成「已验收」。

**实测压出来的三个问题（都已修）**：

1. **证据读不出来**：证据指针是 `ledger://...` 这种台账指针，不是磁盘文件——
   按文件去读当然读不到。改成走 MAEF 的报告入口去读（只读，不改写结论）。
2. **缺项只给了一句话，页面没法摆输入框**：原来把中文提示当数据用，
   页面得靠正则从「缺这一轮运行的输入：xxx」里抠字段名。改成后端直接给
   字段名清单，页面照着摆。
3. **验收之后卡上还写着「跑完了，等你验收」**：验收后的措辞漏了一处。

另外查出一条**本来就对**的行为，记下来免得以后误判：同一份要求再发一次，
轮次号不变（跟着材料摘要走），MAEF 那头「已经发过一次尝试了，不重发」——
这是对的，不是 bug。拒绝时的措辞改成了「没有执行」，并把理由摆出来。

### 五、这一批的回归

- 新增 `tests/test_maef_taskcard.py`（15 例）：准备不发请求、缺项本地拒、
  主人补填后能跑、只跑一次、验收前后、跨进程读得到、HTTP 六个接口、
  控制台有这张卡。
- 全套 `pytest -q` **745 passed**；`doctor` **45 项全 PASS**；
  控制台两处脚本语法检查通过。

### 六、这一批没做完的（如实说）

- **真 MAEF 这条链路这一批没能实测**：服务商 Token Plan 额度仍然用完，
  而且 MAEF 真身本机没装。跑通的是**离线替身**（与真身共用同一份入口契约）。
  真身第一次跑之前，建议先单独验一次 `submit → approval → run → report`。
- 确认卡目前只在「工作台 → 数字分身」下面，还不是工作台主区的一等公民；
  「待我处理」也没有把待确认的卡算进去。
