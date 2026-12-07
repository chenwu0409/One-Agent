# HANDOFF — 移交给 OpenCode 的开工指令

> **现行入口：**所有开发者先读 [AGENTS.md](AGENTS.md) 和 [DEVELOPMENT.md](DEVELOPMENT.md)。后者统一维护文档权威、当前状态和接续流程。以下是历史交接记录，旧的开工／暂停／审批文字不能单独决定当前授权；以用户最新指令和顶层规约为准。

## 历史交接记录

> **定义要求（后续 Coding 必须执行）：**先读 [领域术语](GLOSSARY.md) 和 [实体与接口定义规范](docs/plans/One-Agent实体与接口定义规范.md)。每个开发包先定义实体、字段、输入输出、状态不变量及错误／版本行为，再实现；类型、schema、文档与消费者必须同步。用户已认可详细方案总体方向并提出此补充，本轮仅落实定义规范。

> **当前实施闸门：暂停业务 Coding，等待方案审核。**用户要求先形成并审核详细落地方案。请先读 [详细落地方案（待审核）](docs/plans/2026-11-30-One-Agent详细落地方案-待审核.md)。审核通过前只读查证和完善方案；先前未提交代码保留为候选修改，不视为已批准。以下旧“继续执行”指令在审核前不适用。

> **目标与架构主入口：**先读 [目标、架构与实施追踪](docs/plans/2026-11-30-One-Agent目标架构实施追踪.md)，再读技术交接单和验收契约。任务按核心目标与架构职责拆解，现有缺陷修复归入对应工作包；参考材料仅作为借鉴。

> **执行者变更：**用户于 2026-11-30 指定由当前 Codex 开发，OpenCode 后续独立确认、验证或接续；不再要求先交给 OpenCode 才启动。当前进展见 [开发记录](docs/eval/one-agent-upgrade/B1a-01/HANDOVER.md)。

> **2026-11-30 当前优化任务入口：**执行“可信工作伙伴”优化时，先完整阅读 [OpenCode 执行交接单](docs/plans/2026-11-30-One-Agent可信工作伙伴优化交接单.md) 与 [验收契约](docs/plans/2026-11-30-One-Agent优化验收契约.md)。两份文档已包含产品目标、复用决策、分批范围、代码线索和证据要求，不依赖原聊天。
>
> **历史内容适用范围：**下文保留历次实现记录。旧“公司级 Coding 底座优先”“LangChain 仅作适配”“Deep Agents 不进生产”及固定主图要求，在本次优化中按新交接单第 3 节处理；已验证的权限、预算、保真与专业接口行为仍须保留。历史通过记录不代表本次改造已经验收。用户之后的明确指令优先。

> 本文件是给 OpenCode 读的第一份材料。项目根目录：`F:\projects\oneagent`
> 迁移已完成并通过验收（v0.1.0 骨架，离线自检 8/8 PASS，pytest 5 passed）。

---

## 一、身份承接

你现在接手企业级自研 Agent 平台项目，项目代号 **apcore**。

技术路线已定（路线 A）：

- **LangGraph** —— 核心编排运行时
- **LangChain** —— 仅作模型 / 工具 / MCP 组件适配层
- **自研控制层** —— 记忆分层、压缩策略、预算闸门、模型路由、审计、沙箱

定位：公司级多 Agent Coding Agent 底座，用于 Vibe Coding、多 Agent 任务委派、长周期编码工程落地。

硬性约束：禁止把 DeepAgents 或 OpenCode 原生 Harness 换成主框架。DeepAgents 只允许作为对标基准 / POC 对照，不进生产。

---

## 二、三条架构红线（任何迭代不得破坏）

1. **对话是视图**：送进模型的 payload 在每次推理前由 `build_payload()` 从四层记忆现拼，不直接灌原始全量历史。LangGraph 里的 `messages` 仍是 append-only 真实历史，两者不是一回事。
2. **只有 L2 可压缩**：L0 宪法（`constitution.md`）、L1 账本（`goal / decisions / refuted / progress`）、L3 归档（`archive/`）在结构上不进入摘要器。
3. **预算闸门在模型前**：图结构固定为 `compress → agent → (tools | END)`，工具返回后重新进 `compress`。不存在“没算预算就调模型”的路径。

代码落点：`src/apcore/memory/assemble.py`、`src/apcore/memory/compress.py`、`src/apcore/graph.py`。

---

## 三、当前状态

已具备：

- 最小可运行骨架，离线假模型（`src/apcore/fake.py`）可全链路闭环，无 API Key 也能自测
- 四层记忆 + 上下文装配
- 压缩五级阶梯（L1 遮蔽 / L2 裁剪 / L3 摘要 / L4 重写 / L5 截断）+ 摘要验收
- Token 预算护栏、模型路由、缓存计价字段
- 工具沙箱（路径白名单 + 危险命令正则拦截；判定口径已升级为「只读免审 / 改动必审 / 高危直拒 / 未登记最严」，见下方人工审批部分）
- trace 埋点（按 thread 落 JSONL）
- **SQLite 持久化 checkpointer**（`src/apcore/checkpoint/`）：状态落盘、重启可续、审计快照、任务回放
- **依赖基线**：`requirements.lock.txt` 锁死 59 个包的精确版本，doctor 第 10 项核对环境漂移
- **子 Agent 委派子图**（`src/apcore/subagents/`）：编码 / 评审 / 测试三种角色，各自独立预算、独立状态、独立模型路由，结构化交接与回执
- **Web 控制台**（`src/apcore/webui.py` + `static/console.html`）：`ap console` 起服务，浏览器看对话、线程与回放
- **可选模型 + 网页闭环聊天**（`src/apcore/catalog.py`、`src/apcore/credentials.py`）：网页上选服务来源与模型、填 API Key、测试连通性、多轮对话；密钥默认只存内存，落盘需显式勾选
- **Git 版本管理**：`main` 分支，基线提交 `ec4e12b`，工作区与运行产物已分离
- **压缩保真度评测集**（`src/apcore/eval/`）：8 个合成样本 + 3 条够格的人工入库真实轨迹样本
  （另有 6 条按判据不够格、已降级，文件保留），三层口径（红线 100% 硬门槛 /
  可见性只报告 / 预警单列），doctor 第 12 项自检"尺子准不准"
- **评测集自动吸收真实干活样本**（`src/apcore/eval/intake.py` + `config/eval.yaml`）：
  `ap eval export-real` 从状态库捞本平台真干过活的对话，脱敏后自动收进评测集；
  收之前过一道够格判据（消息 ≥ 8 条、有效用户诉求 ≥ 1 条且单条 ≥ 12 字、
  可核对证据指针 ≥ 1 条），冒烟测试进不来且拒的时候说清为什么；
  样本分两处放：`eval/samples/real/`（人工入库，进版本管理）与
  `eval/samples/auto/`（自动收录，运行产物，不入库），撞名以人工入库为准；
  自动样本参与评测但**不进回归基线**。doctor 第 28 项自检
- **存量样本体检与清退**（`src/apcore/eval/intake.py` 的 `assess_case` +
  `src/apcore/eval/cases.py` 的 `audit_cases` / `set_case_status`）：
  `ap eval audit` 把已入库的样本也用同一把够格判据过一遍，输出"够格 / 不够格 + 为什么"；
  不够格的**移出统计但保留文件**（报告里有一节「未计入统计的样本」写明原因），
  人可手工标注够格 / 降级（`--activate` / `--retire`），标注写进样本文件；
  合成样本永远算够格。doctor 第 29 项自检
- **人工样本晋级通道**（`src/apcore/eval/cases.py` 的 `promote_case`）：
  `ap eval promote <case_id>` 把自动收录的样本晋级为人工入库样本——
  落进 `eval/samples/real/`（进版本管理）、来源标人工、**重新脱敏一次**
  （人手工改过文件时手滑贴进密钥是常事）、复核够不够格（不够格的拒绝晋级，
  钉进基线只会稀释指标）、自动目录不留副本。
  自动收录负责"广撒网捞真样本"，晋级负责"精挑细选钉基线"，两条路合成一条流水线。
  晋级后重新生成基线即进回归基线。doctor 第 30 项自检
- **自动收录样本的租户隔离**（`src/apcore/eval/cases.py` 的 `auto_samples_dir`）：
  状态库是分租户的，但自动收录的**产物目录原来是全局一份**——租户 B 跑一次收录，
  租户 A 的对话就落进了同一个目录，另一个租户跑评测时会把这些对话当自己的样本
  读进来（跨租户看到别人的对话）。其它所有数据目录都分租户了，唯独这里漏了。
  现在自动收录按租户分目录（`eval/samples/auto/<租户号>/`）；
  人工入库的样本**不分租户**——那是主人签字留下的项目资产，与宪法、账本同一性质。
  旧版不分租户的样本自动挪进默认租户目录（不留死角，也不静默消失）。
  doctor 第 31 项自检：两个租户各收各的、互相读不到对方的对话、
  人工样本两边都读得到。
- **业务机密脱敏规则**（`config/redact.yaml` + `src/apcore/eval/redact.py` 的 `RedactPolicy`）：
  内置脱敏挡得住技术凭据（密钥、令牌、邮箱、用户主目录），挡不住业务机密——
  客户名、金额、内部地址这类机器认不出来，只能由人把尺子配出来。
  规则文件四段：`keywords`（字面量）、`patterns`（正则）、
  `domains`（内部域名后缀）、`keep`（白名单：命中了也不脱）。
  脱敏时一并应用，并**把命中的规则记进样本备注**；规则名只给序号标签
  （"关键词#1"），不把被脱掉的原文写进备注——备注要进版本管理，
  泄了等于脱了个寂寞。白名单只对业务规则生效，内置的技术凭据脱敏是安全底线，
  不许被白名单放松；白名单与业务规则命中范围重叠时以白名单为准。
  规则文件位置可用 `AP_REDACT_CONFIG` 改（自检与回归测试用）。
  `ap eval redact --text "..."` 试规则。doctor 第 32 项自检。
- **评测的对外出口**（`src/apcore/api.py` 的 `/v1/eval/*` + `src/apcore/sdk/client.py` +
  `src/apcore/static/console.html`）：评测以前只有命令行入口，主人得敲命令才看得见
  自己干了什么。现在三个出口说的是同一套话（同一份契约、同一套业务语义）：
  HTTP（`GET /v1/eval/samples` 看样本库现状、`GET /v1/eval/report` 拉报告、
  `POST /v1/eval/collect` 点一下收录真实对话）、SDK 两个实现
  （`eval_samples()` / `eval_report()` / `eval_collect()`）、Web 控制台顶部
  新增「评测」标签（看样本库现状、跑一遍评测看红线存活率、点一下收录）。
  权限档**沿用既有两档、不新增**：看与拉报告要 `read`，收录（写样本库）要 `manage_ops`——
  评测不是一类新角色，只是既有权限档上的新动作。
  收录走的是同一条够格判据（冒烟对话仍被拒并说清理由），成功写一条审计流水。
  doctor 第 33 项自检。
- **评测周期：攒够就提醒该跑一轮**（`src/apcore/eval/cycle.py` + `config/eval.yaml` 的
  `auto_eval` 段）：样本库会随着真实使用一天天变大，但评测不会自己跑——
  攒了一堆新样本却没人想起来跑评测，等于没攒。现在有一道闸替人盯着：
  新攒够够格的真实对话 ≥ 阈值（默认 10 条），或距上次评测 ≥ 阈值天数（默认 14 天），
  任一满足就该跑一轮；阈值写在配置里，不写死在代码里。第一次跑也过同一把尺子。
  跑完记下"上次跑到哪儿"（时间、样本数），下一轮才知道又新攒了多少条；
  进度记在当前租户的 `state/eval_cycle.json`（运行产物，不进版本管理），按租户各算各的。
  不够格的样本不计数。没到点就跑，明说跳过，不假装跑过。
  对外沿用既有三处：HTTP `GET /v1/eval/cycle` / `POST /v1/eval/cycle/run`、
  SDK `eval_cycle_status()` / `eval_cycle_run()`、控制台「评测」面板里的周期区块。
  权限档沿用既有两档（看现状 `read`、跑一轮 `manage_ops`）。
  跑完只对基线、不自动更新基线（基线是钉子，更新是人的决定）；审计事件 `eval.cycle.ran`。
  doctor 第 34 项自检。
- **自迭代最后一环：跑一轮之前先自动收录**（`src/apcore/eval/cases.py` 的
  `pending_real_threads` / `harvest_new_cases` + `src/apcore/eval/cycle.py` 的
  `count_pending_real` / `survey`）：原先"该不该跑"数的是**样本库里已入库**的样本，
  但主人在本平台真干过的对话先落在状态库，要等他想起来点"收录"才进得去——
  于是出现"明明干了很多活，尺子却说只攒了 3 条"。现在：
  - **计数口径改成"够格的真实对话总数"** = 已入库的够格真实样本
    + 状态库里还没收进样本库的够格对话；主人在本平台真干过的活就算数，
    跟他有没有想起来点"收录"无关；
  - **跑一轮之前先自动收录**新攒的够格对话，再计数、再判定、再跑——
    收样本、算该不该跑、跑，是一条闭环；
  - 收录沿用既有规则：落进自动收录目录（运行产物，不进版本管理）、
    够格判据同一把尺子（冒烟对话照拒并说清为什么）、**只收没收过的**不重复收；
  - **看现状只看不写**（`GET /v1/eval/cycle`）：还没收的只报个数，不替他收样本；
  - 记进度用同一把尺子，下一轮"又新攒了多少"是拿同一口径相减。
  回归：`tests/test_eval_cycle_harvest.py` 新增 5 例、
  `tests/test_eval_cycle_api.py` 新增 1 例（跑之前确实收进来了）。
- **报告里标出样本来源**：评测报告的逐样本表格看不出哪些是合成样本、哪些是人工入库、哪些是自动收录——数字说不清是怎么来的，样本数变多变少就成了糊涂账。现在逐样本表格多了「来源」一列（合成 / 人工入库 / 自动收录，用业务说法不出现内部代号），汇总处写一句「样本构成：8 合成 + 3 人工入库」，没计入统计的样本同样标明来源；机读版（JSON）里也带上同一份来源统计。
- **压缩器三处缺陷已修**（`src/apcore/memory/compress.py`）：归档漏写、尾部裁剪切出孤儿工具调用、
  摘要卡证据指针被截断；另加"摘要卡固定保留用户明确约束"与摘要验收的保真检查
- **token 估算校准**（`src/apcore/memory/calibration.py`）：从模型报回来的真实 input_tokens
  拟合"真实 ≈ 固定开销 + 斜率 × 估算"，按模型分别记；预算闸门不再靠猜
- **安全沙箱层**（`src/apcore/sandbox.py`、`tool_gate.py`，规则在 `config/sandbox.yaml`）：
  只读免审、改动必审、高危直拒、未登记工具按最严；主图与子 Agent 图共用同一道闸门
- **人工审批**（`src/apcore/approvals.py`）：用 LangGraph `interrupt()` 在动手之前挂起等人批，
  待批清单落 `.agent/state/approvals.json`；CLI（`ap approvals` / `ap approve` / `ap resume`）、
  Web 控制台「等待批准」面板、HTTP 接口（`/api/approvals`、`/runs/{id}/resume`）三条入口
- **授权一次就作废**：批过的动作执行完结论即失效，同一动作再提出来要重新批；
  人还没批就恢复不默认当成拒绝，继续挂着等答复；高危命令不受授权影响
- **MCP 工具接入**（`src/apcore/mcp.py`，接入方式在 `config/mcp.yaml`）：
  外部服务器的工具带命名空间（`mcp__<服务器>__<工具>`），从**同一道沙箱口进**——
  只读免审、改动必审、未登记最严、审批口径与内置工具完全一致；
  服务器连不上只记 trace 不让任务崩掉；`ap mcp` 列出服务器与每个工具的口径
- **可观测与熔断**（`src/apcore/observability.py`）：按节点记账（压缩/模型/工具/收尾），
  账随 checkpoint 落盘 + 进程级累计；缓存写入按写入价单独计价（没配就按原价，宁可高估）；
  三种熔断（工具连续失败、模型接口连续报错、压缩连续没收益），阈值写在
  `config/budgets.yaml` 的 `limits`；`ap usage` 按节点打印用量与成本，控制台有成本面板
- **压缩质量进入收益判定**（`src/apcore/memory/quality.py`）：收益按"量 × 质"算——
  红线级（指针被改写/截断、宪法被改写、用户明确约束丢失）系数 0 且这次压缩**不采用**；
  一般级（结构缺项、摘要过短）系数 0.5，收益减半仍采用；
  连续压出红线单独熔断（`limits.compress_quality_breaker`）；
  判定不额外调模型，运行时与评测集共用同一把尺子（`compress.verify_digest` 转到这里）
- **多租户与权限隔离基础层**（`src/apcore/tenancy.py`、`config/tenants.yaml`）：
  单进程多租户 + 每租户独立数据目录（状态库 / 记忆四层 / 审批清单 / trace / 归档各归各租户，
  默认租户沿用原来的 `.agent/`，旧数据不迁移不丢）；令牌 → (租户, 主体, 权限范围)，
  令牌值只从环境变量读；默认租户免鉴权但只允许本机访问；跨租户访问一律 404；
  接入信息按 (租户, 来源) 存；用量按租户分账（只报告不设硬闸）；工具口径可按租户收紧/放开
- **对外接口契约**（`src/apcore/contract.py`）：请求 / 响应 / 错误 / 事件的唯一事实源，
  状态机四态、7 个错误码 + HTTP 映射、4 个权限范围、7 种事件，版本号 `v1`
- **业务门面**（`src/apcore/service.py`）：HTTP 与对外 SDK 共用的那一层，
  每个动作都在调用方的租户作用域里执行
- **对外统一 SDK**（`src/apcore/sdk/`）：`ApcoreClient`（httpx，跨进程）+ `LocalClient`（进程内），
  类型化错误、类型化模型、统一事件流；`run_and_wait` 把"提交 → 等结果 → 挂起等人批 → 批 → 恢复"
  整个状态机封在客户端里；默认审批口径只读免审、改动必审
- **Web 控制台改走契约**（`static/ap-client.js`）：页面不再自己拼 URL，
  12 处请求收进薄客户端，路径统一 `/v1/*`；命令行也走同一门面，并支持 `--tenant`
- **用户约束自动提升到 L1 台账**（`src/apcore/memory/promote.py` + `layers.py`）：
  用户当面说过的硬约束自动落进 L1「约束台账」`constraints.md`，每轮注入模型视野；
  只认人话（模型复述不算）、硬性措辞入账、偏好类只报告、按指纹去重（跨进程成立）；
  只写 L1、**绝不自动改 L0 宪法**；台账满 30 条停止自动提升并报告；
  写失败只记 trace 不阻断任务；落在当前租户目录；`ap constraints` 可查可撤销
  （撤销是追加一条记录，不删历史）；doctor 第 19 项自检

已知缺口（属于后续迭代，不是 bug）：

- 未接远程仓库（只有本地仓库，无 origin）
- 评测周期机制**不自带定时器**：它是一道闸，要有人（或计划任务）去推。
  可行的做法是把 `ap eval cycle --run` 挂到系统计划任务上，每隔一段时间推一次。

---

## 四、任务序列（按优先级执行，不要乱序）

### P0

1. ~~实现 SQLite Checkpointer，替换内存 checkpoint：状态持久化、断点续跑、任务回放、审计快照。~~ **已交付**（`src/apcore/checkpoint/`，doctor 第 9 项自检）
2. ~~实现子 Agent 委派子图：主调度可拆分任务，委派独立子 Agent（编码 / 评审 / 测试），子图状态与上下文互相隔离，各自独立 token 预算。~~ **已交付**（`src/apcore/subagents/`，主图通过 `delegate_task` 工具委派；子图写 `sub-<父>-<子>` 线程，预算档案 `subagent_coder / subagent_reviewer / subagent_tester`）

### P1

1. ~~搭压缩回归测试集，验证压缩保真度，重点防关键代码路径、需求约束被摘丢。~~ **已交付**
   （`src/apcore/eval/`，doctor 第 12 项自检）。配套的三处压缩缺陷也已修完，
   基线 17 样本全通过。
2. ~~接 MCP 工具协议；封装安全沙箱层（文件读写 / shell / git），高危操作加 human-in-the-loop 审批节点。~~
   **已全部交付**（`src/apcore/sandbox.py`、`tool_gate.py`、`approvals.py`、`grants.py`、`mcp.py`，
   规则在 `config/sandbox.yaml`、接入方式在 `config/mcp.yaml`；doctor 第 14、15 项自检全链路）。

### P2

1. ~~可观测链路完善：全链路日志、每节点 token 消耗、缓存读/写成本埋点、异常熔断。~~
   **已交付**（`src/apcore/observability.py`）：按节点记账（压缩/模型/工具/收尾各记各的，
   账随 checkpoint 落盘 + 进程级累计）；缓存写入按写入价单独计价（没配就按原价，宁可高估）；
   三种熔断（工具连续失败、模型接口连续报错、压缩连续没收益），阈值写在
   `config/budgets.yaml` 的 `limits`；`ap usage` 按节点打印用量与成本；控制台有成本面板；
   doctor 第 16 项把这三件事真跑一遍。
2. ~~压缩收益不能只看压缩率，要看压缩质量。~~
   **已交付**（`src/apcore/memory/quality.py`）：收益按"量 × 质"算——
   红线级（证据指针被改写/被截断、宪法条款被改写、用户明确约束丢失）系数 0 且
   **这次压缩不采用**（不挂摘要卡、不截断历史，原始内容仍在归档里可回溯）；
   一般级（结构缺项、摘要过短）系数 0.5，收益减半仍采用；
   连续压出红线会单独熔断（`limits.compress_quality_breaker`），与"没收益"熔断分开计数。
   判定全用运行时就有的信号（不额外调模型），运行时与评测集共用同一把尺子；
   doctor 第 17 项自检。
3. ~~多租户与权限隔离基础层。~~ **已交付**（`src/apcore/tenancy.py`、`config/tenants.yaml`）：
   单进程多租户 + 每租户独立数据目录；令牌 → (租户, 主体, 权限范围)；
   默认租户免鉴权但只允许本机访问；跨租户访问一律 404；
   凭证按 (租户, 来源) 存、用量按租户分账、工具口径可按租户收放；
   doctor 第 18 项真实起两个租户实测隔离。
4. ~~对外统一 SDK。~~ **已交付**（`src/apcore/contract.py` + `src/apcore/service.py` + `src/apcore/sdk/`）：
   一份契约三处消费（HTTP / SDK / Web 控制台）；`ApcoreClient`（跨进程）与 `LocalClient`（进程内）
   说同一套话；`run_and_wait` 封装挂起→批→恢复；类型化错误与事件；
   Web 控制台改走 `/v1/*`；命令行走同一门面并支持 `--tenant`。

### P3

1. ~~用户当面说过的约束，自动提升到 L1 账本。~~ **已交付**
   （`src/apcore/memory/promote.py` + `layers.py` + `assemble.py` + `graph.py`）：
   硬性措辞入账、偏好类只报告、问句不算、模型复述不算；按指纹去重（去重靠台账本身，
   跨进程/重启/换租户都成立）；每轮注入模型视野并计量 `constraints_tokens`；
   压缩摘除前兜底提升；只写 L1、**绝不自动改 L0 宪法**；台账上限 30 条、满了停手并报告；
   写失败只记 trace 不阻断任务；落在当前租户目录；
   `ap constraints` 可查可撤销（撤销追加记录不删历史）；
   归一化与包含判断抽到 `src/apcore/textnorm.py`，运行时与评测共用一把尺子
   （压缩摘要卡的约束词表也改为引用同一份）；doctor 第 19 项自检，
   `scripts/verify_promote_live.py` 真服务端到端实测。
2. ~~访问令牌的签发、吊销与轮换。~~ **已交付**
   （`src/apcore/tokens.py` + `contract.py` + `service.py` + `api.py` + `sdk/` + `cli.py`）：
   平台自己签发令牌（`ap tokens --issue` / `POST /v1/tokens`），**只存 sha256 哈希、
   明文只返回一次**；可设有效期（默认 30 天）；吊销即时生效；一个租户多把并存、
   标用途（如「调度器」）；令牌不跨租户；签发与吊销写租户自己的审计流水；
   新增权限档位 `manage_tokens`；租户配置里的静态环境变量令牌继续有效（两把并存）。
   doctor 第 20 项自检，`scripts/verify_tokens_live.py` 真服务端到端实测。
3. ~~约束台账对外可查可撤。~~ **已交付**
   （`contract.py` + `service.py` + `api.py` + `sdk/`）：`GET /v1/constraints`
   （`?include_all=true` 连已撤销的一起列）、`POST /v1/constraints/{id}/revoke`；
   SDK `list_constraints()` / `revoke_constraint()`；查台账要"读"这一档权限，
   撤台账要"给结论"那一档权限；撤销是追加记录不删历史；撤销不存在的按 404 处理
   （不泄露别的租户有没有这条）；跨租户看不见。
   doctor 第 21 项自检，`scripts/verify_constraints_api_live.py` 真服务端到端实测。
4. ~~宪法的人工提升通道。~~ **已交付**
   （`src/apcore/constitution.py` + `contract.py` + `service.py` + `api.py` + `sdk/` + `cli.py`）：
   **先提议、再确认**——提议只进提议台账（`constitution_proposals.md`），宪法一个字不动；
   确认才写进 L0 硬约束段（只追加，已有条款不动），**写之前留改动前的完整旧版快照**
   （`<租户目录>/history/constitution/`）；写入必须带"确认人"，没有就拒绝（自动流程
   没有确认人，也就不可能自己改宪法）；新增权限档位 `manage_constitution`；
   全程留痕在提议台账里。
   doctor 第 22 项自检，`scripts/verify_constitution_live.py` 真服务端到端实测。
5. ~~Web 控制台补齐（约束、令牌、审计、租户四个治理面板）。~~ **已交付**
   （`src/apcore/static/console.html` + `src/apcore/static/ap-client.js`）：
   四个治理面板都在控制台上（顶部标签切换），请求一律走薄客户端（页面不自己拼地址、
   不自己发 `fetch`）；令牌明文只在签发成功后弹一次，之后台账里只有掩码；
   治理面板不显示底部输入框；审计导出用浏览器下载，不给页面开口子。
   配套：`scripts/check_console_js.py`（用 node --check 体检两处脚本语法）、
   `scripts/verify_console_live.py`（真服务端到端实测，端口 8024）。
   doctor 第 25 项自检。
   后续补齐：控制台又多了「评测」标签（见第 33 项），
   `scripts/verify_console_live.py` 也跟着扩到五个面板一起实测。
6. ~~顺带修掉：停用租户会把它的权限范围放大。~~ **已交付**
   旧口径下，停用一个只存在于静态定义的租户，会在叠加配置里写一个空的
   `scopes` 占位；合并时空列表被当成"没设"→回落到全局默认权限，
   窄权限租户（run/read）被悄悄放大成 run/read/approve/manage_tenants。
   停用一个不存在的租户号还会**凭空造出一个**拥有默认权限的新租户。
   现在：叠加配置里**空值不覆盖**静态定义（空 = 没写），停用只写"停用"这一件事；
   静态定义与叠加配置里都没有的租户号按"不存在"处理（404）。
   回归：`tests/test_tenant_admin.py` 增 5 例（停用不改权限范围、令牌登记不丢、
   改名字不清空权限、停用未知租户报错、接口层 404）。
7. ~~评测扩容与回归基线。~~ **已交付**
   （`src/apcore/eval/baseline.py` + `src/apcore/eval/cases.py` 增 3 个合成样本）：
   样本从 14 条扩到 **17 条**（新增多轮追问、工具穿插、长对话三类）；
   回归基线落 `eval/baseline/compression.json`（进版本管理，跟代码一起提交），
   命令行 `eval compress --baseline <文件>` 比对、`--update-baseline <文件>` 更新。
   口径与 D-01 一致：红线存活率 / 样本通过数 / 样本数是硬门槛（不得比基线差），
   可见性只报告不判失败。doctor 第 26 项自检。
8. ~~顺带修掉：离线假模型的用量污染了 token 估算校准。~~ **已交付**
   自检与 CI 用的假模型报回来的用量是脚本里写死的假数字（恒为 1200），
   却被当真实用量喂给校准器，斜率被一路带歪（0.35），预算闸门形同虚设——
   实测导致「载荷超预算该拦」的用例没被拦住。
   现在：假模型自带 `apcore_offline` 标记，运行时拒收它的用量（主图 + 子 Agent 图）；
   `doctor` 第 16 项（可观测与熔断）整体改跑在临时 `AP_HOME` 下，不碰真实 `.agent/`；
   已被污染的校准文件按真实样本重建（5 条真实样本 → slope 0.7566 / offset 634.4）。
   回归：`tests/test_token_calibration.py` 增 2 例（假用量不进校准、真实用量照常进），
   `tests/test_observability.py` 增 1 例（自检不碰真实 `.agent/`）。
9. ~~生产化运维（备份恢复、健康检查、按花费上限的限流）。~~ **已交付**
   （`src/apcore/backup.py` + `src/apcore/health.py` + `src/apcore/ratelimit.py`
   + `contract.py` + `service.py` + `api.py` + `sdk/` + `cli.py`）：
   - **备份恢复**：zip + `manifest.json`（路径/大小/sha256/时间）；恢复**先校验 sha256
     再落地**，对不上整体拒绝（不落地半份数据）；目标目录非空必须显式 `--force`；
     只打包当前租户自己的目录；产物落租户自己的 `backups/`；防目录穿越。
   - **健康检查**：**存活**（不碰外部依赖、永远快、永远不误报）与**就绪**
     （数据目录可写、配置可加载、限流账本可读）分开报；不回数据目录绝对路径。
   - **限流**：按**花费上限**卡（与预算闸门同一把尺子）；窗口内累计花费超上限即拒；
     闸门三道（提交前拒 → 429／主图与子 Agent 调模型前再拦／每次真实调用后记账）；
     账本落租户自己的 `state/spend_ledger.json`（跨进程、跨重启都还在）；
     离线假模型的用量不计入也不拦；上限配在 `config/budgets.yaml` 的 `limits.rate_limit`。
   新增权限档位 `manage_ops`、错误码 `rate_limited`（HTTP 429，SDK 抛 `RateLimitedError`）；
   命令行 `ap health` / `ap ratelimit [--reset]` / `ap backup [--list|--restore|--force]`；
   HTTP 8 个接口；SDK 双实现各 6 个方法。
   doctor 第 27 项自检，`scripts/verify_ops_live.py` 真服务端到端实测（端口 8024）。
10. ~~顺带修掉：全局配置只缓存一份，换数据目录后写错地方。~~ **已交付**
    `get_settings()` 原来用 `lru_cache` 只缓存一份。进程里不只有主线程——后台跑的图
    也会读配置；数据目录（AP_HOME）一换，后来者拿到的还是**上一份**配置，
    于是本该写进临时目录的东西写进了真实 `.agent/`（实测真的把限流账本写进去了）。
    现在配置**按环境变量分档缓存**：换了目录就一定换一份配置。
    回归：`tests/test_ops.py` 增 23 例（备份/恢复/校验/穿越/健康/限流/429/SDK 一致）。
11. ~~评测集自动吸收真实干活样本。~~ **已交付**
    （`src/apcore/eval/intake.py` + `config/eval.yaml` + `src/apcore/eval/cases.py`）：
    `ap eval export-real` 从状态库捞本平台真干过活的对话，脱敏后自动收进评测集。
    收之前过一道**够格判据**（阈值配在 `config/eval.yaml` 的 `sample_intake`，不在代码里）：
    消息 ≥ 8 条、有效用户诉求 ≥ 1 条（单条 ≥ 12 字，"你好""说句话"按冒烟话处理）、
    可核对证据指针 ≥ 1 条（路径/行号/sha/错误码）；不够格的**不收并说清为什么拒**。
    样本分两处放：`eval/samples/real/` 人工入库（进版本管理）、`eval/samples/auto/`
    自动收录（运行产物，不入库）；撞名以人工入库为准。
    自动样本参与评测但**不进回归基线**（每台机器捞到的对话不一样，钉进基线会天天
    报"样本数少了"）。新增 `ap_eval_samples_dir` 设置，让自检与测试在临时目录里跑。
    回归：`tests/test_eval_intake.py` 增 15 例、`tests/test_eval.py` 增 1 例。
    doctor 第 28 项自检。
12. ~~存量样本体检与清退。~~ **已交付**
    判据原来只管"新来的对话"，已入库的样本没人回头看——实测 9 条人工入库样本里
    有 6 条按同一把判据不够格（"你好""说句话""测试一下"那种），而且它们钉在基线里。
    现在 `ap eval audit` 把每条已入库样本过一遍同一把判据（`assess_case`），
    输出"够格 / 不够格 + 为什么"；不够格的**移出统计但保留文件**——
    报告里有一节「未计入统计的样本」写明被排除的原因，删不删由人决定。
    人可手工标注：`--activate`（认定够格，判据不许推翻）/ `--retire`（降级），
    标注写进样本文件的 `status` / `status_reason`，一次性决定、以后照它走。
    合成样本永远算够格（拿错尺子了）。
    基线从 17 个样本收到 11 个（8 合成 + 3 够格真实），是一次**有意的口径收紧**：
    基线对照里"被人工降级造成的样本数变化"判提示（口径收紧），真丢的样本仍判退化。
    顺带修掉口径不一致：事实抽取里的"像样诉求"长度门槛原来写死 8 字，
    现在与判据读同一个配置值（`config/eval.yaml` 的 `min_intent_chars`）。
    回归：`tests/test_eval_intake.py` 增 6 例、`tests/test_eval.py` 增 1 例。
    doctor 第 29 项自检。
13. ~~人工样本晋级通道。~~ **已交付**
    自动收录捞回来的样本只能停在"自动"这一档，没法被人工认可后转成正式样本。
    现在 `ap eval promote <case_id>` 把自动样本晋级为人工入库样本：
    落进 `eval/samples/real/`（进版本管理）、来源标人工、**重新脱敏一次**
    （自动收录时脱过一遍，但人可能手工改过文件，手滑贴进密钥是常事）、
    复核够不够格（不够格的拒绝晋级——钉进基线只会稀释指标）、自动目录不留副本。
    自动收录负责广撒网捞真样本，晋级负责精挑细选钉基线，两条路合成一条流水线。
    回归：`tests/test_eval_intake.py` 增 3 例。doctor 第 30 项自检。
14. ~~自动收录样本的租户隔离。~~ **已交付**
    状态库是分租户的，但自动收录的**产物目录原来是全局一份**——租户 B 跑一次收录，
    租户 A 的对话就落进了同一个目录，另一个租户跑评测时会把这些对话当自己的样本读进来
    （跨租户看到别人的对话）。其它所有数据目录都分租户了，唯独这里漏了。
    现在自动收录按租户分目录（`eval/samples/auto/<租户号>/`）；
    人工入库的样本**不分租户**——那是主人签字留下的项目资产，与宪法、账本同一性质。
    旧版不分租户的样本自动挪进默认租户目录（不留死角，也不静默消失）。
    回归：`tests/test_eval_intake.py` 增 4 例。doctor 第 31 项自检。
15. ~~业务机密脱敏规则。~~ **已交付**
    内置脱敏挡得住技术凭据，挡不住业务机密——客户名、金额、内部地址这类
    机器认不出来，只能由人把尺子配出来。现在有 `config/redact.yaml`（与
    `config/eval.yaml` 同级）配四段：`keywords` / `patterns` / `domains` / `keep`。
    脱敏时一并应用，**命中的规则记进样本备注**（规则名只给序号标签，
    不把被脱掉的原文写进备注——备注要进版本管理，泄了等于脱了个寂寞）。
    白名单只对业务规则生效，内置的技术凭据脱敏是安全底线，不许被白名单放松。
    规则文件位置可用 `AP_REDACT_CONFIG` 改（自检与回归测试拿临时规则跑，不动主人那份）。
    `ap eval redact --text "..."` 可以先试规则再收样本。
    回归：`tests/test_eval_redact.py` 新增 10 例。doctor 第 32 项自检。
16. ~~评测周期：随使用自迭代，攒够就提醒该跑一轮。~~ **已交付**
    （`src/apcore/eval/cycle.py` + `config/eval.yaml` 的 `auto_eval` 段 +
    `contract.py` + `service.py` + `api.py` + `sdk/` + `cli.py` + 控制台）：
    评测集靠工具自动吸收真实对话，样本库会一天天变大，但评测不会自己跑——
    攒了堆新样本却没人想起来跑评测，等于没攒。现在有一道闸替人盯着：
    - **触发条件**（任一满足即该跑）：新攒够够格的真实样本 ≥ 阈值（默认 10 条），
      或距上次评测 ≥ 阈值天数（默认 14 天）；阈值在配置里，不写死在代码里；
    - **第一次跑也过同一把尺子**（不是"没跑过就无条件跑"）；
    - **跑完记进度**：时间、样本总数、够格真实样本数、这一轮结果，
      记在当前租户的 `state/eval_cycle.json`（运行产物，不进版本管理）；
      下一轮"又新攒了多少条"按这个算；**按租户分**，各租户各算各的；
    - **不够格的样本不计数**（拿它们凑"新攒了多少"是自欺欺人）；
    - **没到点就跑，明说跳过**，不假装跑过；
    - **对外沿用既有三处**，不新增一套：HTTP `GET /v1/eval/cycle`（看现状）/
      `POST /v1/eval/cycle/run`（跑一轮）、SDK `eval_cycle_status()` /
      `eval_cycle_run()`（两个实现都带）、控制台「评测」面板里的周期区块与
      "到点了就跑一轮"按钮；
    - **权限档沿用既有两档、不新增**：看现状要 `read`，跑一轮要 `manage_ops`；
    - **跑完只对基线、不自动更新基线**——基线是钉子，更新基线是人的决定，
      仍然走 `eval compress --update-baseline`；
    - 审计事件 `eval.cycle.ran` 留痕。
    命令行：`ap eval cycle` 看该不该跑，`ap eval cycle --run` 到点就跑一轮。
    回归：`tests/test_eval_cycle.py` 新增 17 例、`tests/test_eval_cycle_api.py`
    新增 7 例。doctor 第 34 项自检。
17. ~~控制台实测脚本纳入「评测」面板。~~ **已交付**
    （`scripts/verify_console_live.py`）：控制台早就有「评测」标签，
    但真服务端到端实测脚本一直只管四个治理面板，评测面板从没被这条实测链覆盖过。
    现在面板清单从四个扩到五个、薄客户端方法清单补齐评测那五个方法、
    新增 F 段「评测面板」实测（样本库现状、拉报告、点一下收录、
    评测周期现状、跑一轮）。收录那一段先在服务端用离线假模型攒一批够格的对话
    （消息 ≥ 8、有诉求、有可核对的路径:行号）再点收录——验的是真链路不是空跑。
    脚本也改成可反复跑（租户已存在就复用，种子线程号带时间戳）。
    实测：对着真实 HTTP 服务跑通，五个面板全 PASS。
18. ~~自迭代最后一环：跑一轮评测之前先自动收录新攒的对话。~~ **已交付**
    （`src/apcore/eval/cases.py` + `src/apcore/eval/cycle.py` + `service.py` +
    `contract.py` + `cli.py` + 控制台）：原先"该不该跑一轮"数的是**样本库里已入库**的样本，
    但主人在本平台真干过的对话先落在状态库，要等他想起来点"收录"才进得去样本库——
    于是出现"明明干了很多活，尺子却说只攒了 3 条"，这不是没攒够，是量错了地方。现在：
    - **计数口径改成"够格的真实对话总数"**：已入库的够格真实样本
      + 状态库里还没收进样本库的够格对话；
    - **跑一轮之前先自动收录**新攒的够格对话，再计数、再判定、再跑——
      收样本、算该不该跑、跑，是一条闭环；
    - 收录沿用既有规则：落进自动收录目录（运行产物，不进版本管理）、
      够格判据与人工收录同一把尺子（冒烟对话照拒并说清为什么）、
      **只收没收过的**（已收过的不重复收，"又新攒了多少"才准）；
    - **看现状只看不写**：还没收的只报个数（"未收录条数"），不替主人收样本；
    - 记进度用同一把尺子，下一轮"又新攒了多少"是拿同一口径相减；
    - 权限档沿用既有两档：看现状 `read`、跑一轮（内含自动收录）`manage_ops`。
    对外多带一个"未收录条数"：HTTP `GET /v1/eval/cycle` / `POST /v1/eval/cycle/run`、
    SDK `eval_cycle_status()` / `eval_cycle_run()`、控制台「评测」面板周期区块、
    命令行 `ap eval cycle`。
    回归：`tests/test_eval_cycle_harvest.py` 新增 5 例、
    `tests/test_eval_cycle_api.py` 新增 1 例（跑之前确实收进来了）。
    doctor 第 34 项同步加了这条链路的自检。

### P4 · 数字分身：One Agent 接入 MAEF harness（阶段 0–10 已交付，**真实执行未验证**）

- 方向：One Agent 作为所有者的数字分身，接替 OpenCode Build 个人助手的角色，
  通过 MAEF 的**固定入口**驱动 Coding。方案全文见
  `docs/plans/2026-11-27-接入MAEF作为数字分身方案.md`，**后续开发以它为准**。
- 三层边界：只替代**入口层**；MAEF 内部的编排/开发/复核角色不动，
  承载角色会话的运行时（`maef-adapter-opencode`）本轮也不动。
- 与 OpenCode 的关系：One Agent 代码里**没有任何 opencode 依赖**（依赖只有
  langgraph / langchain / mcp / httpx）；OpenCode 现在的身份只有两个——
  ① 开发这个 Agent 所用的载体 ② MAEF 角色会话的运行时；
  在 OpenCode 里攒的对话历史**不算 Agent 的资产**，不迁移、不导入。
- 接缝：Agent 的活到"**准备好并提交材料**"为止，之后全归 MAEF。
  Agent 只**翻译** MAEF 的结论，不自己下技术判定；
  被拒/失败是合法结果，**绝不自行重试**；不新建轮次重发。
- 需求保真：适配层必须同时递**主人原话（逐字）**与**Agent 补齐（明确标注）**，
  prepare 之后仍可分辨——否则"需求有没有传偏"这条验收会永远判通过。
  **2026-11-27 实跑核实后的落法**：`prepare` 的 `--spec` 要的是
  **JSON 轮次配置**（由 MAEF `package` 按常设授权档生成，不是我们写的），
  `--request` 才是原话文本文件；我们只写**一份原话文件**，里面把原话与补齐
  分成两块并逐条标注。冻结后回读核对读的是 **MAEF 写出来的文件**，
  比的是"同一段话"而不是"同一串字节"（受管正文用 `\n`、受管配置用 `\r\n`）。
- MAEF 场景必须卸掉：写文件、通用 shell、**自身子 Agent 委派**
  （否则会变成 MAEF 之外第二套 coder/reviewer，且主人看不见）。
  **靠独立场景化配置关，不靠提示词叮嘱。**
- 通用化：MAEF 只是第一个专业能力；MAEF 的概念不得进入核心状态/记忆/契约，
  换领域 = 新适配层 + 新场景配置，不改 Agent 核心。
- 验收清单在方案第八节（红线 100% 硬门槛，可见性只报告），
  其中新增两条：**脱离 OpenCode 仍可用**（只用自带 HTTP/控制台跑通全链路）、
  **Agent 记忆与 MAEF 状态的矛盾次数 = 0**。
- 实施顺序见方案第九节（阶段 0 只读核对 MAEF CLI → 前置修复 → 适配层与场景配置 →
  接缝 → 执行句柄 → 验收演练 → 泛化演示）；
  **阶段 1 之前必须拿到拍板**（预算硬闸门 / 恢复配置 / 作用域隔离是否列为前置）。
- 执行计划（阶段拆分、完成判据、风险、待拍板项）见
  `docs/plans/2026-11-27-MAEF数字分身接入执行计划.md`，**待批准，批准前不动业务代码**。
  所有者已批"按顺序往下"，演练任务等前置就绪后再给。
- **阶段 0（只读核对）已交付**：MAEF 真实命令面写在
  `docs/plans/2026-11-27-MAEF调用面备忘.md`（含退出码口径 0/1/2/3、
  stderr 有 Node 的 SQLite 实验性警告要忽略、轮次三命令不需要 Core 在跑）。
- **阶段 1（任务级预算硬闸门）已交付**：`src/apcore/budget.py`；
  管"这一轮任务能花多少"（限流管租户与时间窗口），钱与 token 两种口径到线即停；
  子 Agent 的花费记在父任务头上；账落租户自己的 `state/task_budget.json`；
  阈值在 `config/budgets.yaml` 的 `limits.task_budget`（默认关着）；
  doctor 第 35 项自检；回归 `tests/test_task_budget.py`（12 例）。
- **阶段 2（运行凭据）已交付**：`src/apcore/runcfg.py`；
  每一轮用什么模型/预算档案/工具开关记成凭据随状态落盘，**续跑按原条件**；
  调用方要换条件明确拒绝（同一轮次不换条件，与 MAEF 侧同一口径）；
  没有凭据的旧任务不兜底，明确报错请重跑；回放报告带出这一轮当时是什么条件；
  doctor 第 36 项自检；回归 `tests/test_run_credentials.py`（7 例）。
- **阶段 3（作用域化工具集）已交付**：`src/apcore/scenario.py` + `config/scenarios.yaml`；
  一份配置决定这一轮能用哪些能力，**靠配置关不靠提示词**——
  被收的工具①不绑给模型②闸门里也拒；优先级作用域 > 租户 > 全局，
  但"禁止"是粘的（作用域不能放开上层的禁止）；
  MAEF 场景收掉写文件、通用 shell、自身子 Agent 委派；
  场景名进运行凭据（续跑不换场景），子 Agent 沿用父任务的能力边界；
  `ap scenarios` 看清单；doctor 第 37 项自检；
  回归 `tests/test_scenario_scope.py`（13 例）。
- **阶段 4（MAEF 适配层骨架）已交付**：`src/apcore/adapters/maef/`（`client.py` 真身 +
  `fake.py` 离线替身）、`config/maef.yaml`、`src/apcore/core_boundary.py`；
  适配层只做四件事：**拼命令 → 跑进程 → 解析输出 → 分类结果**；
  **进程外**调 `node <MAEF 仓库>/packages/maef-cli/dist/cli.js`，不嵌进 MAEF 内部函数、
  不改 MAEF 任何文件；只解析 stdout 的 JSON，**stderr 一律忽略**；
  退出码口径 `0` 成功 / `1` 没跑完 / `2` 用法错 / `3` 拒绝或没读到，
  **1 与 3 都是合法结果**，如实呈报，**绝不自行重试**；
  四条纪律只继承不削弱（目标创建时绑定、决定一次性消费、报告只读、轮次不可重发）；
  离线用**假 MAEF 替身**跑通全链路，与真身共用同一份契约；
  命令口径以 `docs/plans/2026-11-27-MAEF调用面备忘.md` 为准，不得凭代码臆造参数；
  **核心运行时不得 import 适配层**（清单在 `core_boundary.py`；CLI/HTTP/控制台/自检
  属接缝面，可按需 import）；doctor 第 38 项自检；
  回归 `tests/test_maef_adapter.py`（19 例）。
- **阶段 5（入口封装与契约）已交付**：`src/apcore/adapters/maef/entries.py`；
  方案第 4.1 节的表格落成代码——每个入口都声明
  **能传什么 / 不能做什么 / 失败语义**（`can_pass` / `cannot_do` / `failure`）；
  "不能做什么"**由代码执行**：禁止的参数（如 `--approvals-dir` 决定来源）、
  缺的必填（resume 没带主人的话）、互斥冲突（`--role-models` 与 `--provider`）
  **本地就拦下，请求一个字节都不发**（结果标 `called=False`，不算一次尝试）；
  读类入口（report / report-digest / evidence / status）**明确要 JSON**，
  否则 MAEF 给文本渲染、解析会落空；
  失败语义分三类：`legal`（合法结果，如实呈报不重试）/ `gap`（呈报缺口）/
  `stop`（保留现场，不判定成败）；
  离线替身与真身**共用同一份契约**，替身不会比真身宽松；
  doctor 第 39 项自检；回归 `tests/test_maef_entries.py`（19 例）。
- **阶段 6（原话与补齐分离）已交付**：`src/apcore/adapters/maef/materials.py`；
  提交材料分两块：**原始需求（逐字，未改写）**与
  **补齐说明（One Agent 整理，不是主人的原话；每条都有依据）**，
  每条补齐都写清**缺的是什么、补的是什么、依据是什么**，用固定前缀标注，
  冻结之后仍能逐条分辨哪句是主人说的、哪句是补的；
  **补齐只许补事实，不许补方向**——类别不在事实性清单里、或没有依据，
  在**提交前**就拒，不进 MAEF；
  冻结之后回读核对读的是 **MAEF 写出来的文件**（受管任务正文、受管配置、
  冻结的轮次配置），比的是"同一段话"而不是"同一串字节"；
  接口层有两条通道：`request_text`（原话）、`gaps`（补齐，每条带
  `kind`/`missing`/`filled`/`basis`）；
  **核心层只守"每条补齐必须有依据"这条通用纪律**（不 import 适配层），
  领域专属的类别白名单留在适配层；
  doctor 第 40 项自检；回归 `tests/test_maef_materials.py`（26 例）。
- **阶段 7（决定一次性消费 + 失败不重试）已交付**：`src/apcore/adapters/maef/ledger.py`；
  Agent 侧引用台账（落租户自己的 `state/maef/ledger.json`）
  ＋`DisciplineGuard`（把台账接到 MAEF 入口上）；
  **决定只消费一次**：同一个决定第二次提**本地就拒，请求一个字节都不发出去**
  （结果标"已消费"，`called=False`）；键跟着决定的**内容**走
  （跟 MAEF 同一口径：锁跟内容走、不跟文件名走），改过内容的决定算新决定；
  **失败不重试**：失败、没跑完、被拒、超时都算**"发过了"**，如实呈报，
  **不重发、不新建轮次**；续跑走原轮次（同一次尝试的继续，不另起一轮）；
  台账里**只有"发过什么"**（引用与摘要），**没有结论、没有审批**——
  工程事实与结论仍然只有 MAEF 一个来源，所以这不是第二套账本，是防重复发送的护栏；
  已消费这件事**跨进程记住**（重启不会把同一个决定再提一遍）；
  本地拦下的请求**不算一次消费**；台账写不下去**不崩**（结果照实呈报 + 警告）；
  doctor 第 41 项自检；回归 `tests/test_maef_decisions.py`（16 例）。
- **阶段 8（执行句柄与对账）已交付**：`src/apcore/adapters/maef/handles.py`；
  Agent 侧**轮次引用台账**（落租户自己的 `state/maef/handles.json`）＋`Reconciler`；
  台账里**只有引用**——轮次号、材料摘要、最后观察到的状态、证据位置，
  **没有结论、没有报告正文**（结论仍然只有 MAEF 一个来源，台账只是指路牌）；
  超时或进程重启之后的顺序是固定的：**先查原轮次**（只调只读的 `status`），
  **不新建轮次重发**；状态**读不到**就如实说"未知，保留现场"，
  **不判定成功也不判定失败**，等下一次对账；对账结果记回台账；
  句柄落盘、**换进程还在**（重启不丢轮次，也不会误以为要重跑一遍）；
  doctor 第 42 项自检；回归 `tests/test_maef_handles.py`（15 例）。
- **阶段 9（出口与界面）已交付**：`src/apcore/adapters/maef/portal.py`；
  把适配层收成**一个门面**（`MaefPortal`），门面把一轮的每个动作都收进来：
  **发起**（备料 `package` → 冻结 `prepare` → 读 MAEF 写的文件核对）、
  **批准**（生成绑定主人原话的批准记录，助手不代签）、
  **计划**（无副作用体检）、**执行**（一次尝试）、**续跑**（走原轮次）、
  **看轮次状态**（引用台账 ＋ 对账，先查原轮次）、
  **看待决事项**（还没出结论的轮次）、**呈报缺口**（每条补齐都带依据）；
  待决口径只有一条：**没有结论就算待决**（含状态未知）——
  读不到不是"没问题"，是"还不知道"，得等人看一眼；
  一轮绑着：原话、补齐、任务卡、验收条目、轮次号、摘要、授权引用、证据位置；
  **同一份材料再提 ＝ 幂等**（不新建轮次、不发第二次）；
  **四处出口说的是同一套话**（门面是唯一实现）：
  ① HTTP 十二个接口（全挂 `/v1/maef/*`：`submit`、`rounds/{key}/approval`、
  `/plan`、`/run`、`/resume`、`rounds/{key}/status`、`rounds`、`rounds/{key}`、
  `pending`、`gaps`、`entries`、`actions`）；
  ② SDK（`ApcoreClient` 与 `LocalClient` 各有同一组方法，返回结构一致）；
  ③ 控制台"数字分身"标签页（发起/待决/轮次/缺口四块＋批准/计划/执行/续跑/查状态）；
  ④ 命令行 `ap twin submit|approval|plan|run|resume|status|rounds|round|pending|gaps|entries`；
  接口全挂 `/v1/*`，**没另起平行协议**；权限档沿用 `run`/`read` **没新增**；
  离线替身由 `AP_MAEF_OFFLINE=1` 或 `config/maef.yaml` 的 `maef.offline` 触发
  （替身与真身共用同一份入口契约，不会比真身宽松；替身状态**进程内共享**，
  因为真实 MAEF 是独立服务）；
  doctor 第 43 项自检；回归 `tests/test_maef_portal.py`（23 例）
  ＋ `tests/test_maef_round.py`（22 例，一条轮次走完五步）。
- **阶段 10（预授权登记）已交付**：
  - **领域无关的核心模块** `src/apcore/preauth.py`（加进 `core_boundary.py` 的核心清单）：
    只认四个通用字段，**缺一项就不算授权**（不留"默认授权"后门）：
    范围（动作名不透明，各领域自己定义）／期限（到期即失效，不自动续期）／
    预算（至少填一项上限：次数或金额；不限预算=没有预算）／来源；
  - **范围匹配**支持 `*` 与 `x.*`，其它**全等**——不做前缀猜测，避免"看起来像"就放行；
  - **登记 ≠ 放行**：超范围／过期／超预算／已撤销一律**本地拒**（请求一个字节都不发），
    理由说人话（主人要能一眼看出哪一项不满足）；
  - 台账落租户 `state/preauth.json`：跨进程在、撤销立刻生效；
  - **MAEF 侧对接** `src/apcore/adapters/maef/guard.py`：动作名 `maef.submit` / `maef.run` /
    `maef.resume` / `maef.report` / `maef.build-*` 由 MAEF 侧定义，核心不认识这些名字；
    门面 `submit` 凭 `preauth_id` 发起时**先本地校验**，超范围直接拒（请求不发），
    成功后记一次用量；
  - **服务层** `service.py`：`list_preauths` / `register_preauth` / `revoke_preauth` /
    `check_preauth`；权限档沿用 `read`（看）与 `approve`（登记/撤销），**没新增**；
  - **出口**：HTTP `GET/POST /v1/preauths`、`POST /v1/preauths/{id}/revoke`、
    `POST /v1/preauths/check`；SDK 两个实现各有 `preauth_list` / `preauth_register` /
    `preauth_revoke` / `preauth_check`；控制台新增"预授权"标签页（登记/看/撤销）；
    命令行 `ap preauth list|add|revoke|check`；
  - **额度按"预留 → 结算"走**（`reserve` / `settle` / `release`）：
    执行权在预留那一刻取得；请求根本没发出去 → 释放（额度还回去）；
    跑完了但结果读不到 → **不返还**（它可能已经花掉了）；
    跨进程文件锁（Windows `msvcrt.locking` / POSIX `fcntl.flock`）＋线程锁，
    同一台机器上两个进程抢同一份额度**只有一次能放行**；
    **次数 / 金额 / token 三种计量分开**，各有自己的上限，不互相折算；
    **费用未知 ≠ 零元**（`cost_cny=None`）：只有金额上限而费用未知 → 不放行；
    有次数上限 → 放行但记 `cost_unknown_calls`，如实呈报；
    期限**统一带时区**（naive 按本机时区，`now >= deadline` 即到期，到期即失效）；
    撤销与预留**同一把锁**，撤销之后立刻不认；各租户各记各的、编号各算各的；
    **各授权的额度各算各的**：预留号在整个台账里唯一，结算时还要核对
    这份预留属于哪份授权（两份授权都从 `RS-0001` 起号会撞，
    结算落到另一份头上，那一份的额度就永远占着）；
  - **授权有两条道**：预授权（`preauth_id`，走额度预留）与
    当场批准（`owner_approval`：原话/来源/范围/决定时间）；
    **给了 `preauth_id` 不等于当场批准**；两个都没有时结论是"没有授权"；
    登记/撤销要"批准"权限，用授权跑一轮要"运行"权限；
  - doctor 第 44 项自检；回归 `tests/test_preauth.py`（50 例）。
- **阶段 11 的"真实契约核对"已交付**（`52f0f88`、`a05e8d8`、`0a3e53b`、`d32733f`）：
  - 三个读法：`roundspec.py`（真实轮次配置 schema 与事实核对）、
    `taskbinding.py`（真实任务卡绑定，关闭状态 = done/closed/cancelled/canceled/abandoned）、
    `roundinputs.py`（一轮真实运行需要的宿主输入，缺项**如实报缺**）；
  - 隔离夹具从 `tests/maefenv.py` 提到包内 `src/apcore/adapters/maef/offline_env.py`，
    自检与回归**共用同一份事实**；
  - 真实 MAEF 的两个坑已修并在真 CLI 上复验：授权档缺 `ceiling.files/commands/network`
    （`Cannot read properties of undefined (reading 'filter')`）、
    角色缺 `network`（`role.network is not iterable`）；
  - 真实链路的参数形状已核实：`package` 输出驼峰键（`specFile/configFile/…`），
    `prepare` 输出蛇形（`spec_file/package_digest/problem/model_selection`），
    `budget-status` 的 `money/model_tokens` 恒为 `null`；
  - `config/maef.yaml` 的 `maef.round:` 集中放宿主输入，**默认全部留空＝如实报缺**。

---

## 五、编码规范

- 新增代码保持现有风格，模块化，State 显式定义（必须用 TypedDict，不要用 `StateGraph(dict)`，会丢 `add_messages` 归约器导致历史被覆盖）。
- 改架构层 / 记忆规则 / 压缩逻辑前，先出方案说明，确认后再写代码。
- 新能力优先做成 LangGraph 子图，便于单独调试、单独路由模型。
- 产出物要求：可执行代码 + 注释 + 启动/自测命令。
- 不引入重型黑盒 harness 耦合，调度逻辑必须自主可控。

---

## 六、环境与自测命令

```powershell
Set-Location F:\projects\oneagent
.\.venv\Scripts\Activate.ps1

# 离线全链路自检（44 项，无需 API Key）
python -m apcore.cli doctor

# 压缩保真度评测（只测量，不改策略）
python -m apcore.cli eval compress --out docs/eval
python -m apcore.cli eval export-real      # 把真干过活的对话收进评测集（只收够格的）
python -m apcore.cli eval audit            # 体检：每条已入库样本够不够格 + 为什么
python -m apcore.cli eval promote real-xxx # 把自动样本晋级为人工入库样本（进基线）
python -m apcore.cli eval redact --text "..." # 试业务机密脱敏规则

# 评测周期：该跑一轮了吗（攒够 10 条新的，或距上次 14 天）
python -m apcore.cli eval cycle
python -m apcore.cli eval cycle --run      # 到点了就跑一轮（没到点会明说跳过）
python -m apcore.cli eval cycle --run --baseline eval\baseline\compression.json

# 与回归基线对照（红线层面倒退即失败，退出码 1）
python -m apcore.cli eval compress --baseline eval\baseline\compression.json

# 端到端干跑（假模型）
python -m apcore.cli run "自检框架状态" --dry

# 状态持久化：列出 thread / 回放 / 审计快照 / 断点续跑 / 清理旧状态
python -m apcore.cli threads
python -m apcore.cli replay <thread>
python -m apcore.cli snapshot <thread>
python -m apcore.cli resume <thread> --dry
python -m apcore.cli prune --keep 50

# 单测
python -m pytest -q

# 人工审批：看待批清单 → 批 → 从断点继续
python -m apcore.cli approvals
python -m apcore.cli approvals --thread <thread>
python -m apcore.cli approve <申请号> --approve    # 或 --reject
python -m apcore.cli resume <thread>

# MCP：看接了哪些服务器、每个工具什么口径
python -m apcore.cli mcp

# 用户约束台账：看当前生效的约束 / 撤销某条
python -m apcore.cli constraints
python -m apcore.cli constraints --all
python -m apcore.cli constraints --revoke K-01

# 成本：按节点看 token 与钱花在哪
python -m apcore.cli usage
python -m apcore.cli usage --thread <thread>

# 访问令牌：看台账 / 签发一把（明文只打印一次） / 吊销
python -m apcore.cli tokens
python -m apcore.cli tokens --issue --label 调度器 --scopes run,read --ttl-days 30
python -m apcore.cli tokens --revoke <令牌号>

# 宪法：看全文 / 提议条款 / 确认写入（只有人能改 L0）
python -m apcore.cli constitution
python -m apcore.cli constitution --proposals
python -m apcore.cli constitution --propose "以后所有对外发布必须先问人"
python -m apcore.cli constitution --apply P-01

# 租户治理：看全部租户 / 新建 / 停用 / 启用
python -m apcore.cli tenants
python -m apcore.cli tenants --create team-b --name "B 组" --scopes run,read --token-env TEAM_B_TOKEN
python -m apcore.cli tenants --disable team-b
python -m apcore.cli tenants --enable team-b

# 审计：看流水 / 概览 / 导出 / 脱敏体检
python -m apcore.cli audit
python -m apcore.cli audit --summary
python -m apcore.cli audit --export jsonl --output audit.jsonl
python -m apcore.cli audit --scan

# 控制台：语法体检（node --check 两处脚本）+ 真服务端到端实测
python scripts\check_console_js.py
python scripts\verify_console_live.py --home "<服务端的 AP_HOME>"

# 生产化运维：健康检查 / 限流账本 / 备份恢复
python -m apcore.cli health
python -m apcore.cli ratelimit
python -m apcore.cli ratelimit --reset
python -m apcore.cli backup
python -m apcore.cli backup --list
python -m apcore.cli backup --restore <备份名>   # 目标目录非空时要加 --force
python scripts\verify_ops_live.py --home "<服务端的 AP_HOME>"

# 依赖版本基线：锁文件在 requirements.lock.txt，doctor 第 10 项逐项核对
python scripts\make_lock.py     # 升级依赖后刷新锁文件

# 真实模型（先在 .env 填 MINIMAX_API_KEY）
python -m apcore.cli run "你的任务"
```

`.env` 已由 `.env.example` 生成但**未填密钥**，真实调用前需补 `MINIMAX_API_KEY`。

---

## 七、Git 约定

仓库已 `git init`（分支 `main`），基线提交 `ec4e12b`。改动按下面几条走：

- **提交前必须跑自检**：`python -m apcore.cli doctor` 44 项 PASS + `python -m pytest -q` 全绿 + `python -m apcore.cli eval compress --baseline eval\baseline\compression.json` 不比基线差，再提交。
- **一次提交一件事**：一个能力一个提交，提交信息首行写清楚交付了什么，body 写实现要点和自检结果。
- **运行产物不入库**：`.agent/state/`（checkpoint、快照）、`.agent/trace/`、`.agent/archive/`、`.venv/`、`.env` 已在 `.gitignore`。
- **但 L0/L1 记忆文件必须入库**：`.agent/constitution.md`、`.agent/goal.md`、`.agent/decisions.md`、`.agent/progress.md`、`.agent/refuted.md`、`.agent/constraints.md` 是项目资产，改动要留痕（宪法是最高层约束，更不能悄悄改）。
- **换行统一**：`.gitattributes` 规定文本文件 LF 存储，避免 Windows 上整文件刷成差异。
- **回滚**：`git log --oneline` 看历史，`git revert <sha>` 安全回滚单个提交。不要用 `reset --hard` 丢未提交的工作。

```powershell
git status                 # 看改了什么
git diff                   # 看具体差异
git add -A && git commit -m "..."
```

---

## 八、迁移基线（用于比对回归）

新目录验收结果，改动后若指标漂移需解释：

| 项目 | 基线值 |
|---|---|
| 预算档案 m27 | effective 140000 / soft 120000 / hard 150000 / output_reserve 16000 / protect_tail 40000 |
| 模型注册表 | 4 个：m27、m3、qwen_coder_local、qwen_coder_cloud |
| L0 宪法 | 227 token |
| L1 账本 | 170 token |
| 装配总量 | 7078 token（宪法 227 / 账本 170 / 历史 6642） |
| 压缩效果 | 84404 → 3387（回收 81017），级别 L3，摘要验收 problems=[] |
| 路由 | 短任务 m27 / 长任务 m3 |
| 主图节点 | compress / agent / tools / finalize |
| 冒烟闭环 | 4 条消息 / 工具返回 1 条 |
| 持久化 | SQLite checkpointer 落 `.agent/state/checkpoints.db`，doctor 第 9 项自检通过 |
| 留痕策略 | 自动只留摘要（`.agent/state/snapshots/<thread>.index.jsonl`），完整快照按需 `ap snapshot` 生成 |
| 清理策略 | `limits.checkpoint_keep_per_thread` 默认 0（不自动清理），`ap prune --keep N` 手动清理，保留最近 N 个 + 1 个父节点 |
| 离线自检 | 44 项全 PASS（第 9 项持久化 checkpoint；第 10 项依赖版本基线；第 11 项模型目录与密钥脱敏；第 12 项评测判定自检；第 13 项 token 估算校准；第 14 项工具沙箱与人工审批；第 15 项 MCP 工具接入；第 16 项可观测与熔断；第 17 项压缩质量与收益；第 18 项多租户隔离与统一 SDK；第 19 项用户约束提升到 L1 台账；第 20 项访问令牌签发与吊销；第 21 项约束台账对外可查可撤；第 22 项宪法的人工提升通道；第 23 项租户治理；第 24 项审计流水与脱敏体检；第 25 项 Web 控制台补齐；第 26 项评测回归基线；第 27 项生产化运维；第 28 项评测样本自动收录；第 29 项评测样本体检与清退；第 30 项人工样本晋级通道；第 31 项自动收录样本的租户隔离；第 32 项业务机密脱敏规则；第 33 项评测的对外接口与控制台面板；第 34 项评测周期；第 35 项任务级预算硬闸门；第 36 项运行凭据；第 37 项作用域化工具集；第 38 项 MAEF 适配层；第 39 项 MAEF 入口契约；第 40 项需求保真；第 41 项决定一次性消费与失败不重试；第 42 项执行句柄与对账；第 43 项数字分身出口与界面；第 44 项预授权登记） |
| 沙箱口径 | 只读免审 / 改动必审 / 高危直拒 / 未登记工具按最严；规则唯一事实源 `config/sandbox.yaml` |
| 人工审批 | 动手之前用 `interrupt()` 挂起；待批清单 `.agent/state/approvals.json`；授权一次就作废；人没批不默认拒绝 |
| MCP 接入 | 外部工具带命名空间 `mcp__<服务器>__<工具>`，从同一道沙箱口进；接入方式在 `config/mcp.yaml`，口径在 `sandbox.yaml` 的 `mcp:` 段；`ap mcp` 可查 |
| 压缩保真评测 | 11 样本（8 合成 + 3 够格的人工入库真实），红线存活率 100%，关键诉求可见率 92.86%，**11 样本全通过**；另有 6 条不够格的存量样本已降级（移出统计、文件保留） |
| 评测样本自动收录 | `ap eval export-real` 从状态库捞真干过活的对话，脱敏后收进 `eval/samples/auto/`（运行产物，不入库）；**够格判据**配在 `config/eval.yaml`（消息 ≥ 8、有效诉求 ≥ 1 且单条 ≥ 12 字、证据指针 ≥ 1），冒烟测试被拒并说明理由；人工入库的 `eval/samples/real/` 优先，撞名不覆盖；自动样本参与评测但**不进回归基线**；doctor 第 28 项自检 |
| 评测样本体检与清退 | `ap eval audit` 把已入库样本也过一遍同一把够格判据，输出"够格 / 不够格 + 为什么"；不够格的**移出统计但保留文件**（报告里有一节「未计入统计的样本」写明原因）；人可 `--activate` / `--retire` 手工标注，写进样本文件的 `status` / `status_reason`；合成样本永远算够格；doctor 第 29 项自检 |
| 人工样本晋级通道 | `ap eval promote <case_id>` 把自动收录的样本晋级为人工入库样本：落进 `eval/samples/real/`（进版本管理）、来源标人工、**重新脱敏一次**（人手工改过文件容易手滑贴进密钥）、复核够不够格、自动目录不留副本；晋级后重新生成基线即进回归基线；doctor 第 30 项自检 |
| 自动收录样本的租户隔离 | 自动收录产物**按租户分目录**（`eval/samples/auto/<租户号>/`）：状态库分租户、产物目录原来全局一份，租户之间会串对话；人工入库样本不分租户（项目资产）；旧版不分租户的样本自动挪进默认租户目录，不静默消失；doctor 第 31 项自检 |
| 业务机密脱敏规则 | `config/redact.yaml`（与 `config/eval.yaml` 同级）配四段：`keywords`（字面量→`<关键词>`）/ `patterns`（正则→`<匹配>`）/ `domains`（内部域名→`<域名>`）/ `keep`（白名单，命中了不脱）。脱敏时一并应用，命中的规则记进样本备注（规则名只给序号标签，不泄密）；`ap eval redact --text "..."` 试规则；白名单只对业务规则生效，不放松内置的技术凭据脱敏；doctor 第 32 项自检 |
| 评测的对外出口 | HTTP `GET /v1/eval/samples`（样本库现状）、`GET /v1/eval/report`（红线存活率/可见率/逐样本判定）、`POST /v1/eval/collect`（点一下收录真实对话）；SDK 两个实现都带 `eval_samples()`/`eval_report()`/`eval_collect()`；控制台新增「评测」标签。**权限档沿用既有两档、不新增**（看与拉报告要 `read`，收录写样本库要 `manage_ops`）；doctor 第 33 项自检 |
| 评测周期（随使用自迭代） | 一道闸替人盯着"该跑一轮评测了没"：新攒够够格真实对话 ≥ 10 条、或距上次 ≥ 14 天，任一满足即该跑；阈值配在 `config/eval.yaml` 的 `auto_eval` 段，不写死在代码里；第一次跑也过同一把尺子；跑完记下"上次跑到哪儿"，下一轮才知道又新攒了多少条，记在租户自己的 `state/eval_cycle.json`（运行产物，不入库）；不够格的样本不计数；没到点就跑会明说跳过。命令 `ap eval cycle` / `ap eval cycle --run`；HTTP `GET /v1/eval/cycle` / `POST /v1/eval/cycle/run`；SDK `eval_cycle_status()` / `eval_cycle_run()`；控制台「评测」面板有周期区块。跑完只对基线、**不自动更新基线**（基线是钉子，更新是人的决定）；doctor 第 34 项自检 |
| 自迭代最后一环（跑前先收录） | "该不该跑"数的是**够格的真实对话总数** = 已入库的够格真实样本 + 状态库里还没收进样本库的够格对话；跑一轮之前**先自动收录**新攒的够格对话（自动收录目录，运行产物；同一把够格判据，冒烟照拒；只收没收过的），再计数、再判定、再跑——收样本、算该不该跑、跑是一条闭环；**看现状只看不写**（多带一个"未收录条数"，不替主人收样本）；跑一轮要 `manage_ops` |
| 报告标来源 | 逐样本表格多了「来源」一列（合成 / 人工入库 / 自动收录，业务说法）；汇总处写「样本构成：8 合成 + 3 人工入库」；没计入统计的样本同样标来源；JSON 版带同一份来源统计 |
| 回归基线 | 基线文件 `eval/baseline/compression.json`（进版本管理）；`eval compress --baseline <文件>` 比对（红线存活率 / 样本通过数 / 样本数不得比基线差，硬门槛；可见性只报告），`--update-baseline <文件>` 更新；doctor 第 26 项自检 |
| token 估算 | 从真实用量拟合"真实 ≈ 固定开销 + 斜率 × 估算"，按模型分别记，落 `.agent/state/token_calibration.json`（运行产物）；无样本时不校准；**工具签名（约 730 token）已计入主图与子 Agent 的预算闸门**；**离线假模型的用量不参与校准**（假模型带 `apcore_offline` 标记，运行时拒收） |
| 依赖基线 | 锁文件 74 个包；langgraph 1.2.24 / langchain-core 1.8.5 / langchain-openai 1.8.5 / checkpoint-sqlite 3.1.3 / mcp 1.30.0 / langchain-mcp-adapters 0.3.2 / pydantic 2.14.4 |
| 子 Agent | 三角色（coder/reviewer/tester），独立预算档案 + 独立 thread + 独立模型，深度封顶 1 |
| 控制台 | `ap console --port 8000`，单文件页面，SSE 实时推送，离线假模型可演示；**七个标签**：对话 / 回放 / 约束 / 令牌 / 审计 / 租户 / 评测（后五个是治理面板，令牌明文只弹一次） |
| pytest | 618 passed（新增：接口契约 8 / 对外 SDK 与多租户隔离 11 / 用户约束提升 11 / 访问令牌 11 / 约束台账接口 6 / 宪法提升 7 / 租户治理 19 / 审计与脱敏 14；webui 9；评测基线与校准隔离 9；生产化运维 23；评测样本自动收录 16；评测周期 24；MAEF 适配层 19 / 入口契约 19 / 需求保真 26 / 决定一次性消费 16 / 执行句柄 15 / 数字分身门面 23 / 一轮闭环 23 / 预授权 50） |
| 成本可见性 | 按节点记账（压缩/模型/工具/收尾），账随 checkpoint 落盘 + 进程级累计；缓存写入按写入价单独计价；`ap usage` 打印，控制台有成本面板 |
| 版本管理 | Git 仓库，分支 `main`，基线提交 `ec4e12b`，运行产物已忽略 |
| 多租户隔离 | 单进程多租户 + 每租户独立数据目录；默认租户沿用 `.agent/`（旧数据不迁移不丢）；令牌只从环境变量读；默认租户免鉴权但只允许本机访问；跨租户访问一律 404；凭证按 (租户, 来源)、用量按租户分账；doctor 第 18 项真实起两个租户实测 |
| 租户治理 | 静态定义在 `config/tenants.yaml`（人写、纳管、带注释），运行时治理动作写叠加配置 `<数据目录>/tenants.overlay.yaml`（可用 `AP_TENANTS_OVERLAY` 指到别处，不入库）；同名租户叠加优先，**但空值不覆盖**（空 = 没写，仍以静态定义为准，避免停用时把窄权限租户放大）；**不存在的租户号按 404 处理，不凭空造租户**；**停用 = 该租户所有令牌下一次调用就 401**，启用即恢复；"删除"= 停用（历史数据一条不删）；令牌只登记环境变量名、范围不超过租户范围；可绑预算档案；新增权限档位 `manage_tenants`；`ap tenants` + `/v1/tenants` 五个接口；doctor 第 23 项自检 |
| 审计与脱敏 | 新增 `src/apcore/audit.py`：统一审计流水（谁、何时、做了什么、结果），落在租户自己的 `<租户目录>/trace/audit.jsonl`；字段里的密钥类值一律掩码、明文不落盘；关键动作都留痕（改凭证、撤约束、写宪法、停租户、签发/吊销令牌）；可导出 jsonl/csv；**脱敏体检**扫租户目录里的日志与 trace，命中就报位置与类型（只报告不删改）；写审计失败不阻断业务；命令行 `ap audit` + `/v1/audit` 四个接口 + SDK 四个方法；doctor 第 24 项自检 |
| 对外契约与 SDK | 契约 `v1`（`src/apcore/contract.py`）是唯一事实源；HTTP `/v1/*` + `ApcoreClient`/`LocalClient` + Web 控制台三处按它来；`run_and_wait` 封装挂起→批→恢复；旧路径保留兼容 |
| 模型目录 | 4 个来源（MiniMax / 百炼 / 本地 Ollama / 自定义）、4 个正式模型；网页上可现填自定义模型 |
| 密钥存放 | 默认只存内存（进程重启失效）；勾「记住」才写 `.env`；接口回显只给掩码 |
| 强制模型 | 网页上选定后钉死该模型，跳过按载荷的自动路由 |
| 用户约束台账 | L1 `constraints.md`（当前租户目录）；只认用户亲口说的硬性措辞、偏好类只报告、问句与模型复述都不算；按指纹去重；每轮注入模型视野并计量 `constraints_tokens`；只写 L1 不自动改 L0 宪法；上限 30 条满了停手并报告；写失败不阻断任务；`ap constraints` 可查可撤销 |
| 访问令牌 | `src/apcore/tokens.py`；平台可自己签发（`ap tokens --issue` / `POST /v1/tokens`）：**只存 sha256 哈希，明文只返回一次**；可设有效期（默认 30 天）；吊销即时生效；一个租户多把并存、标用途；不跨租户；签发与吊销写租户自己的审计流水（`trace/audit.jsonl`）；新增权限档位 `manage_tokens`；静态环境变量令牌继续有效 |
| 生产化运维 | 备份恢复（`src/apcore/backup.py`）：zip + `manifest.json`（路径/大小/sha256/时间）；恢复先校验 sha256 再落地，对不上整体拒绝；目标目录非空必须显式 `--force`；只打包当前租户目录；产物落租户自己的 `backups/`。健康检查（`src/apcore/health.py`）：存活与就绪分开报；不泄露数据目录绝对路径。限流（`src/apcore/ratelimit.py`）：按花费上限卡（与预算闸门同一把尺子）；闸门三道（提交前拒 429／调模型前再拦／调用后记账）；账本落租户自己的 `state/spend_ledger.json`；离线假模型不计入不拦；上限配 `config/budgets.yaml` 的 `limits.rate_limit`。新增权限档位 `manage_ops` 与错误码 `rate_limited`（429）；`ap health` / `ap ratelimit` / `ap backup` + HTTP 8 接口 + SDK 6 方法；doctor 第 27 项自检 |
| 全局配置缓存 | `get_settings()` **按环境变量分档缓存**（不是只缓存一份）：换数据目录后后台线程不会拿到上一份配置，不会把东西写进真实 `.agent/` |

---

## 九、命名坑（已经踩过，勿重犯）

- 包名不能叫 `platform`，与 Python 标准库同名，`python -m platform.cli` 会报 `__path__ attribute not found`。已改为 `apcore`。
- 改包名后必须删旧 `*.egg-info` 再 `pip install -e .`，否则入口点残留旧模块名。
- 骨架最初写死的依赖下限（`langgraph>=0.2.60` 之类）比实际运行版本老一大截，看 `pyproject.toml` 会被误导。以 `requirements.lock.txt` 与 doctor 第 10 项为准。

---

## 十、开工动作

先确认三件事，再动下一项：

1. `python -m apcore.cli doctor` 44 项全 PASS
2. `python -m pytest -q` 618 passed
3. 阅读 `SOP.md` 的 P3–P6 与「七个最常见的返工点」

P2 全部完成：多租户与权限隔离基础层、对外统一 SDK 均已交付。
P3 全部完成：用户约束自动提升到 L1 台账、访问令牌签发与吊销、
约束台账对外可查可撤、宪法提升通道、租户治理、审计与脱敏体检、
Web 控制台补齐、评测扩容与回归基线、生产化运维、评测样本自动收录、
评测样本体检与清退、人工样本晋级通道、自动收录样本的租户隔离、
业务机密脱敏规则、评测的对外接口与控制台面板、评测周期
**均已交付并提交**；
脱敏后的真实对话样本这一外部输入也已解决——`ap eval export-real` 会自动从状态库
捞本平台真干过活的对话，过够格判据后收进评测集（冒烟测试进不来）；
`ap eval audit` 则回头体检已入库的样本，不够格的移出统计但保留文件；
`ap eval promote` 把自动捞到的样本晋级为人工入库样本，钉进回归基线；
`ap eval cycle` 盯着"该跑一轮评测了没"（攒够 10 条新的、或距上次 14 天）；
业务机密由 `config/redact.yaml` 里的规则挡住，不用每次人工过一遍。
沙箱层、人工审批、MCP 接入、可观测与熔断、压缩保真评测、压缩器修复、
token 估算校准、多租户隔离、对外统一 SDK、用户约束提升、评测样本自动收录、
评测样本体检与清退、人工样本晋级通道、自动收录样本的租户隔离、
业务机密脱敏规则、评测周期均已完成并提交。
P4（数字分身接 MAEF）阶段 0–11 已完成并提交：适配层、入口契约、需求保真、
决定一次性消费、执行句柄、出口与界面、预授权（额度按预留→结算）、
真实契约核对与一轮闭环。
**剩下没做的**：真实 MAEF 的 `plan` / `run` / `resume` / `report` 全链路**未验证**
（需主人给定任务与授权后才启动，不花钱、不碰真实工程轮次）；
泛化演示未做；
**未接远程仓库**（只有本地仓库，无 origin）——等主人给地址与凭据。

每完成一项能力：跑一遍自检，然后按第七节的 Git 约定提交。

有不清楚的先提问澄清，不要自行假设修改底层架构规则。

---

## 十一、本轮新增：项目（本地目录）与两处修掉的真问题

### 一、能在网页上新建项目、选本地目录、在项目里对话与 Coding

- **项目 = 一段本地目录 + 一个名字**（`src/apcore/projects.py`，领域无关）。
  台账落在租户自己的目录里，跨进程可读可写（文件锁），按租户隔离。
- **工作根跟着项目走**：对话落在哪个项目里，工具的读写就落在那段目录里；
  不选项目时仍回落默认根（仓库本身）。子 Agent 继承父任务的工作根。
- **控制台新增「项目」标签**：新建项目、浏览目录（逐层挑子目录）、项目列表、
  注销项目、"用它开新对话"；输入框旁有项目下拉，选中后随消息一起提交；
  打开已有对话会自动回填它所属的项目。
- **口径**：目录必须真实存在且确实是目录（写错当场拒，不替主人建目录）；
  一段目录不重复登记；一条对话只属于一个项目（换项目请另起对话）；
  注销只删台账、**磁盘上的目录一个字节不动**；台账按租户分开。
- **不新增权限档**（仍是 8 档）：登记/注销项目复用既有的"给权限/收权限"那一档。
- **对外接口**：`GET/POST /v1/projects`、`DELETE /v1/projects/{id}`、
  `GET /v1/projects/dirs`、`GET /v1/projects/of-thread/{thread_id}`；
  SDK 两个客户端都补了对应方法；`RunRequest` 加了 `project_id`。
- **排障材料**：新增 `GET /v1/threads/{id}/diagnostics` 与控制台上的
  「导出这一轮的排障材料」按钮（对话原文 + 回放时间线 + 工具轨迹 + 审计流水，
  密钥类字段已脱敏）——主人自测完把这份文件贴回来就能照着定位。

### 一点五、项目目录改成"点系统选择框"，不手打路径

主人反馈：新建目录应该是打开本地目录选择，而不是手填路径。已改：
控制台「项目」面板的目录输入框改成只读 + 「**选择本地目录…**」按钮，
点它会在**跑服务的那台机器**上弹系统的文件夹选择框
（Windows 优先用系统自带 Shell 对话框，退路是 tkinter；两者都不行时如实报错，
不塞假路径）；服务跑在无桌面的机器上时回退到「在服务器上浏览」逐层挑。
新增 `POST /v1/projects/pick-dir` 与 SDK 的 `pick_project_dir()`；
新增 `src/apcore/picker.py`（核心运行时，不含任何业务名）。
取消 = 返回空串，调用方能分辨"取消"与"选好了"；对话框有超时，挂不死服务。

### 二、顺手修掉的两个真问题（都挡住了验收）

1. **控制台的对话区此前一直是空的**（一直显示"该对话还没有内容。"）：
   事件线上发的是信封 `{"type","ts","data"}`，界面把整个信封当内容渲染了。
   控制台、前端薄客户端、SDK 解析器现在都拆信封。
2. **doctor 第 45 项一度误判**：路径越界的检查原本在图运行时之外做，
   拿不到"当前对话"，判成失败。改成**跑一次真实图**再验工作根，
   顺带确认 Agent 读到的是项目里的文件而不是仓库里的。

### 三、这一轮的验证结果

- `python -m apcore.cli doctor`：**45 项全 PASS**（第 45 项是"项目（本地目录）"）。
- `python -m pytest -q`：**638 passed**（新增 `tests/test_projects.py` 18 例，
  `tests/test_sdk.py` 事件信封回归 1 例，`tests/test_webui.py` 控制台回归 1 例）。
- 隔离环境端到端（`scripts/verify_projects_e2e.py`）：13 项全通过
- **真服务实测**（`scripts/verify_projects_live.py`，对着真的 HTTP 服务跑）：21 项全通过
  （页面与薄客户端、目录不存在当场拒、登记、浏览目录、项目内开对话且 Agent 读到的是
  项目里的文件、排障材料含项目与对话原文、注销不动磁盘）
  （登记项目 → 目录不存在当场拒 → 浏览子目录 → 项目内发起对话 → 对话绑定项目 →
  Agent 读的是项目里的文件、没读到仓库根 → 导出排障材料 → 注销不动磁盘）。
- **浏览器实测**（隔离控制台实例 + 真实 Chromium）：控制台「项目」面板登记项目、
  浏览目录、在项目里发消息（离线假模型，不花钱）、对话区正常显示内容、
  导出排障材料、注销项目——全部走通，磁盘目录未被动过。

### 四、仍未验证的（别当成已完成）

- **真实付费模型 + 真实工程轮次**（`plan` / `run` / `resume` / `report` 全链路）：未启动，
  需要主人给定任务、项目、授权档、任务卡与凭据方式（清单见
  `docs/plans/2026-11-27-真实Coding验收材料清单.md`）。
- **界面原生对话框**（`window.prompt`）在真实浏览器的原生对话框下未验。
- MAEF team 用什么模型、怎么设任务卡：本轮未做（主人视为顺理成章的后续事）。

### 五、当前的提交

`a573658` 项目台账核心 → `5bea9b2` 工作根按项目切换 → `041d394` 项目门面/接口/SDK →
`58a2da4` 控制台项目面板与排障材料导出 → `474561c` 事件信封拆包 →
`c57533e` 项目层回归与自检第 45 项 → （本节文档提交）。

---

## 十二、修正（2026-11-28）：「发送 hello 没反应」的真实原因与实测结论

### 一、原因（不是服务端没回，是浏览器里跑着旧页面）

主人报告在 `http://127.0.0.1:8000/` 发 hello 界面没反应。查证：

- 服务端**确实收到并回复了**：对话 `ui-demo` 的真实内容是
  `human: hello` → `ai: Hello! How can I help you?`；
- 事件线上发的是信封 `{"type","ts","data"}`，旧版页面脚本把它当内容直接渲染，
  `exists` / `messages` 取到的是 `None`，于是对话区永远显示「该对话还没有内容。」
  （证据脚本 `.scratch/prove_stale_js.py`：拿旧版页面脚本喂新版事件帧复现）。

### 二、这次改了什么

1. **首页与薄客户端都不许缓存**（`Cache-Control: no-store, no-cache, must-revalidate` + `Pragma: no-cache`）。
2. **页面自带版本号**：`webui.console_version()`（页面 + 薄客户端内容哈希前 12 位），
   服务端渲染时填进页面，`/v1/meta` 也报同一个值；页面对不上就**自动重载一次**
   （sessionStorage 记着已重载过，避免来回刷）。
3. **跑完之后按真状态重渲染**：`run.done` 里调 `refreshThreadView(tid)`，
   拉 `/v1/threads/{id}` 的真实状态再渲染一次，不再只依赖最后一帧事件；
   `!v.exists` 时只在对话区为空才写提示，不冲掉已有内容。

### 三、这一轮的真实页面回归（对着 8000 端口的真实服务，用真实点击走）

| 环节 | 结果 |
|---|---|
| 首页响应头 | `Cache-Control: no-store, no-cache, must-revalidate` |
| 页面内嵌版本 vs `/v1/meta` | 一致（`34a8e60dc694`） |
| 打开旧对话 `ui-demo` | 12 条消息正常渲染（修之前首屏是空的） |
| 新对话发一条（离线假模型，不花钱） | 约 4.2 秒后对话区 2 条消息、状态「已回复」 |
| 项目面板登记（服务器上浏览 → `.scratch\proj_demo`） | 成功，显示 P-001 |
| 「用它开新对话」 | 下拉选中 P-001，状态显示工作目录 |
| 在项目里发消息 | 工具读的是 `F:\projects\oneagent\.scratch\proj_demo\README.md`（读不到即"文件不存在"）→ 工作根切换生效 |
| 「导出这一轮的排障材料」 | 真实触发 blob 下载 `diagnostics-api-3430edcbd9.txt` |
| 「注销」 | 台账清空、下拉只剩「（不选项目：默认目录）」、磁盘目录未动 |

### 四、测试覆盖的坦白

此前的测试大多跑在**隔离实例**上、且**直接调用页面里的 JS 函数**，
没有在 `http://127.0.0.1:8000/` 用真实点击走完整条链路——
这就是"页面被缓存"这种问题能溜过去的原因。现在补上：

- `tests/test_console_freshness.py` 9 例：不缓存（首页 + 薄客户端）、
  `/v1/meta` 报版本且与页面内嵌的一致、版本自检与防循环、
  `renderState` 是整体覆盖（同一批消息不渲染两遍）、
  空内容提示不冲掉已有内容、跑完按真状态重渲染；
- 全套 `pytest -q`：**651 passed**；`doctor`：**45 项全 PASS**；
- `scripts/check_console_js.py`：控制台两处脚本 `node --check` 全 PASS。

### 五、仍未验证的

- **真实付费模型 + 真实工程轮次**：仍未启动（需主人给定任务、项目、授权档、任务卡、凭据方式，
  清单见 `docs/plans/2026-11-27-真实Coding验收材料清单.md`）。
- **原生文件夹选择框里"人点选确认"**：只能由人点，助手无法自主完成；
  已用「在服务器上浏览」的退路在页面上验证了登记全链路。
- 界面原生对话框（`window.prompt`）在真实浏览器下未验。

### 六、本轮提交

`f2481fe` 页面不缓存 + 版本自检自动重载 + 跑完按真状态重渲染 →
`31d00a4` 控制台"不会骗人"回归 9 例 → （本节文档提交）。

---

## 十三、修正（2026-11-28）：「发消息要等 40 秒」的真正原因，与网页轮次过不了批准

### 一、这一轮做了什么

主人要求：**自己把 Web 工作台每一格都实测一遍**，不让主人手动测。
于是用真实浏览器（真实点击、真实模型、真实 MAEF CLI）把工作台从头到尾走了一遍。

### 二、查出的三个真问题

**1）回复其实早就到了，是状态库把服务堵住了。**

主人在网页发消息，界面长时间没反应。真查下来：模型回复一直到达，
只是取不出来。原因是读状态库的查询把整个服务按住——

- 控制台每 8 秒轮询一次对话列表，每 0.6 秒轮询一次对话内容；
- 这两个查询都会把整个状态库反序列化一遍（真实库 2099 条记录 / 51 MB），
  还占着写库那把锁。

实测接口延迟：列表 **51.7 秒**、单条对话 **49.8 秒**。

改法：取"最新一条"只取几条最新候选再按时间挑；列对话改用 SQL 聚合，
每条对话只解最新那一条；另开一条只读连接，查询不再插进写的事务里
（保留原来的全量扫描写法作退路）。

真实状态库 109 条对话逐字段对账：新旧口径的条数、最后时间、最后 id
**一个不差**，显示顺序也一致。列表查询 **3.0s → 0.08s**；
网页上从发消息到看见回复 **37 秒以上 → 3.0 秒**。

回归：`tests/test_checkpoint_query.py` 5 例。

**2）网页上发起的轮次永远过不了批准关。**

MAEF 要求批准记录带上「这一轮列出的风险」，而适配层从来没传过。
现在风险清单只有一份事实来源：冻结下来的轮次配置，备料时写进去、
批准时原样带上；清单缺了**如实报缺**，不拿占位值凑。
贯通命令行（`--accepted-risks`）、SDK、配置（`maef.round.accepted_risks`）、离线夹具。

**3）「批准」「续跑」两个按钮点了没反应。**

它们用的是 `window.prompt`，而有些浏览器环境根本不提供它
（实测报 `prompt() is not supported`），按钮静默失败。
现在改成**页面内的输入框**（`twin-words-file` / `twin-answer-source` / `twin-resume-note`）。

另外：MAEF 拒一轮时给的是明细（缺什么材料、哪条命令不合规），
门面却只透一句「被拒绝」。现在原样带出。

回归：`tests/test_twin_panel.py` 7 例。

### 三、这一轮的真实实测清单（不是模拟路径）

真实服务（8000 端口，真实 MiniMax 模型）：

| 环节 | 结果 |
|---|---|
| 发消息到看见回复 | **3.0 秒**（修之前 37 秒以上） |
| 成本面板 | agent 1 次 / 4432 输入 / 17 输出 / 0.0092 元 |
| 测试连接 | 真实往返 1200 ms |
| 签发 + 吊销令牌 | 成功（明文只显示一次） |
| 审计概览 / 流水 | 222 条事件 |
| 导出 audit.jsonl / audit.csv / diagnostics-*.txt | 真实 blob 下载 |
| 脱敏体检 | 扫 192 个文件通过 |

隔离实例（8010 端口，临时数据目录，不碰主人真实的 `.agent/`）：
租户新建/停用/启用、目录浏览、项目登记/重复拒/不存在拒、项目内对话工具读写根切换、
预授权缺项拒/登记/撤销、评测收录/跑评测/周期跳过、项目注销——全部走通。

真 MAEF CLI（`F:\projects\MAEF\packages\maef-cli\dist\cli.js`，node v24）：
发起 → 批准 → 计划被拒 → 查状态/执行/续跑，均如实呈报。
**计划被拒是真实结论**：这一轮缺 execution-plan 材料，
且 guardian 的验证命令写进了 verification root——这是主人侧的事实，不该由助手编。

### 四、仍未验证的（别当成已完成）

- **真实付费模型 + 真实工程轮次跑到底**：仍需主人侧真实事实——
  常设授权档（guardian 验证命令不能写进 verification root）、
  带 execution-plan 材料的轮次配置、真实任务卡与验收条目、模型路线与凭据环境变量名。
- **原生文件夹选择框里"人点选确认"**：只能由人点，助手无法自主完成；
  已用「在服务器上浏览」的退路在页面上验证了登记全链路。
- （上一节写的「界面原生对话框在真实浏览器下未验」已在本轮解决——
  不是绕过去，是把 `window.prompt` 整个去掉，改成页面内输入框。）

### 四点五、实测中真服务崩过一次（一条坏行）

真跑真服务时，对话列表接口报过一次 500，页面一片空白。
原因：库里有一条记录的序列化类型是空的，反序列化直接抛异常，整个查询跟着挂掉。
现在读库自己解：解不出的行**跳过**；取最新一条、列对话、取历史三处都走这套；
任何一步出错都还有退路，异常不会抛到接口层。
回归：`tests/test_checkpoint_query.py` 7 例（新增"坏行不崩"两例）。
真实状态库 111 条对话逐字段对账：新旧口径一个不差。

### 五、当前的提交

`1e79258` 状态库查询不再拖住整个服务 →
`79e732d` 网页轮次能过批准关 + 批准/续跑按钮不再静默失败 →
`b3db0f2` 一条坏行不能再把整页查询打崩 →
`ab6bffe` 网址里的查询参数不再被当成高危命令 →
`220a472` 新增只读取回网页内容的 http_fetch 工具 + Windows 命令行写法提示 →（本节文档提交）。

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
## 修正记录（2026-11-28）——Agent 不会自己连着做：工具额度按整段对话累计了

主人在网页上写广州马拉松页面，每一步都要人推一下。翻 `api-23cf4f1337`（76 个检查点）
的轨迹定位到根因，**不是模型偷懒**。

### 一、根因

「一轮最多调几次工具」这道闸门计的是**整段对话累计值**，上限只有 5。
第一条指令用掉 5 次后，后面每条新指令都从 6 往上接着数，一超 5 就跳收尾节点，
让模型"不要再调用工具、给个阶段性结论"——于是每条新指令实际只跑 1 次工具就被掐断。

证据：`tool_cap` 事件 10 次（轮次 6→15，闸门恒为 5），`finalize` 事件 10 次。
每一次停下都是这道闸门造成的。

### 二、改法

1. **额度按轮算**：主人每下一条新指令就重新算（判据：最后一条消息是人话）。
   累计值另记，不再当闸门用。
2. **上限 5 → 20**（`config/budgets.yaml` 的 `limits.max_tool_iterations`）。
3. **图步数上限跟着额度放大**（原来固定 60 步）。
4. **收尾与网页提示写清怎么接着做**（回一句话即可继续，额度会重算）。

改动落在：`src/apcore/graph.py`（状态里加本轮计数、agent 节点判新一轮并清零、
工具节点计数、闸门按本轮判）、`src/apcore/settings.py`（额度与步数预算两个口径）、
`src/apcore/service.py`（后台跑的步数与运行凭据）、`src/apcore/webui.py`、
`src/apcore/contract.py`（状态快照带本轮计数与上限）、
`src/apcore/static/console.html`（页面显示"本轮 x/20"与继续提示）、
`src/apcore/checkpoint/audit.py`（摘要里记本轮计数）。

### 三、实测

- 网页同款问法：一条指令内自己连做 3 步，中间没等人；
- 马拉松页面场景（改标题→读回→复核）：一条指令内连做 7 步；
- 原来那条卡住的对话上再发一句话：连做 20 步才收尾。

改文件、装包这类会动东西的动作**仍然要人批准**（"改动必审"口径，未改）。

### 四、回归

`tests/test_tool_rounds.py` 5 例；全套 `pytest -q` **683 passed**；
`doctor` **45 项全 PASS**；控制台两处脚本语法检查通过。

## 修正记录（2026-11-28，二次修正）——目标明确时，Agent 自己跑到做完

上一轮把"额度按整段对话累计"改成了"按主人一条指令算"。但主人的要求更高：
**目标已经指明了，就该自己跑到底**，而不是做几段就停下来等下一句。

### 一、上一轮还差在哪

- 工具调用用满一轮额度就跳收尾节点，给阶段性结论；
- 模型说"做完了"就信，没人问它"到底做完没有"；
- **目标没送到模型面前**——模型看不到"主人这一轮要什么"，不知道什么才叫做完，
  于是自然会用一句"阶段性结论"提前收工。

### 二、这一轮改了什么

1. **目标进载荷**：每次调模型，系统层都带一段「本轮目标 + 完成口径」
   （达成且有证据才算做完；没做完就接着调工具，别用阶段性结论代替完成；
   缺信息要授权才停，并在最后一行写【继续】）。见 `memory/assemble.py` 的 `build_payload(goal=...)`。
2. **三道额度**（`config/budgets.yaml` 的 `limits`）：
   - `max_tool_iterations: 30` 一段 30 次，用完**不收尾**，自动开下一段；
   - `max_tool_rounds_per_turn: 100` 一条指令总共 100 次，硬闸门，到线才收尾；
   - `max_auto_continues: 6` 一条指令最多自动续跑 6 次。
3. **模型写【继续】→ 自动接着做**（不等人推）。
4. **收工前目标自检**：单独问模型一次"达成还是继续"；只认【继续】，
   认不出就当完成（宁可停，不让它无限转）。见 `graph.py` 的 `verify_node`。
5. **续跑交代只进载荷，不进对话历史**（页面看到的仍是 Agent 自己的话）。
6. **页面计数**：「本段 a/30，第 n 段 · 本条指令 b/100」，额度用完提示
   "你回一句话就能让它接着做"。

改动落在：`graph.py`（verify / continue / segment 三节点与新边、目标与续跑注入）、
`memory/assemble.py`、`settings.py`（三道额度 + 步数预算放大）、`config/budgets.yaml`、
`contract.py` / `webui.py` / `service.py`（状态快照）、`static/console.html`、
`checkpoint/replay.py`。

### 三、真机实测

指令：逐个 read_file 读回 `.scratch/loopdemo` 下 45 个文件核对内容。

- **一条指令内连做 74 次工具调用**，中途一次没停；
- 第 30 次、第 60 次各触发"一段用完"，**自动开下一段继续**（`segment_cap`/`auto_continue` 各 2 次，
  全程无 `finalize`）；
- 收工前自检：模型答「【达成】45/45 一致」，据此收工；
- 页面显示：`步数 75 · 工具轮 74（本段 14/30，第 3 段） · 本条指令 74/100`。

另一条指令（写文件 + 读回 + 复核）一条指令内 11 步；改文件的动作仍等人批准，
批准后自己接着走。

### 四、回归

`tests/test_tool_rounds.py` 6 例；全套 `pytest -q` **687 passed**；
`doctor` **45 项全 PASS**；控制台两处脚本语法检查通过。

**改文件、装包、改状态仍要人批准**（"改动必审"口径未改）。
现在会停的只剩两类：真的要人点头的动作，和一条指令的总闸门到线。

## 修正记录（2026-11-28，三次修正）——真机压出来的四个真问题

上一轮做实了"目标明确时它自己跑到做完"（一条指令连做 74 次工具调用）。
这一轮是在真机上反复压，压出来的不是新功能，是四个真问题。

### 一、真机实测

真服务（8000 端口）+ 真 MiniMax 模型。指令：把 40 个文件逐个读回来核对内容。

- **一条指令内连做 99 次工具调用**，中途一次没停；
- 第 30、60、90 次各自动开一段新额度（`segment_cap` / `auto_continue` 各 3 次），
  全程没有收尾节点；
- 最后停下是**服务商自己的 Token Plan 额度用完**（429 / 2056），不是本系统拦的。

### 二、四个真问题（都已修）

1. **模型看不见还剩多少额度，会自己猜"没额度了"就停**——把额度实况写进送给模型的消息，
   交代里也明说"额度用完系统会自己告诉你"。
2. **续跑交代没说清"额度已经重置"**——模型以为没额度了。改成明说额度已重置、可以继续做。
3. **模型接口报错后，图还会再调一次模型做目标自检**——白花钱。
   加"这一轮不要再调模型"的标记（接口报错/限流/预算到线/路由拦截/自检报错/收尾报错都置位）。
4. **收尾那一步没兜底，一报错整轮崩**——跑了一百步的成果会丢。现在保留进展，
   主人回一句话就能从断点接着做。

另修两处设计含糊：
- **"我还没做完"与"我要人拍板"原本共用一个标记** → 分成【继续】与【待批】，
  后者停下来问人，不自己转。
- **开新一段不该占"自动续跑"额度**——段的条数由总量闸门兜着，分开算。

### 三、页面与可观测

要人拍板时页面提示**「它停下来等你的话（这一轮需要你拍板）」**；
状态快照多带"要不要人拍板"的标记（`needs_human`）。

### 四、回归

`tests/test_tool_rounds.py` 8 例；`tests/test_observability.py` 新增 1 例；
全套 `pytest -q` **690 passed**；`doctor` **45 项全 PASS**；控制台两处脚本语法检查通过。

### 五、这次没做完的那一半（如实说）

**服务商 Token Plan 额度用完**（429 / 2056），另一个服务商密钥 401 无效，
本地模型服务未启动。所以"额度实况注入""两个标记分离""页面提示"三处
只做了离线回归与静态检查，没有真机复测。

一处**有真机证据**：修好之后真跑一条指令，服务商照样报 429，轨迹里
`model_error` 1 次、`verify_error` **0 次**；修之前同一情形是
`model_error` 1 次、`verify_error` 1 次。这是"报错后不再多调一次模型"的现场对比。

额度恢复后要补真机复测：一条指令连做远超 30 步、页面计数显示、
要人拍板时页面提示。

**改文件、装包、改状态仍要人批准**（"改动必审"口径未改）。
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
