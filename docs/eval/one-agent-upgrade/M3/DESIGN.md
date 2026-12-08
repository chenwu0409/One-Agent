# M3 开工记录（2026-12-08，已批准开工）

**状态：已批准开工。** 所有者 2026-12-08 完成 M3 核心目标对齐并批准开工，
确认本轮八项建议全部通过（见 [M3-START-ALIGNMENT.md](M3-START-ALIGNMENT.md) 第六节与
[EXEC-ORDER 1.6](../M1/CLOSURE.md)）。本记录按 [顶层规约](../../../../DEVELOPMENT.md) 第 3 节填写，
用于证明对 M3 的理解与前置条件已核对。**开工许可覆盖段 0（评测与采集基础设施，不改产品代码）；**
段 1 与段 2 改产品代码，仍按工作段顺序推进。

```text
清单修订及源文件 ID／修订／相关章节（含未提交文档差异）：
  DEV-ROOT 1.29；EXEC-ORDER 1.5；TARGET-MAP 1.1（里程碑第 4 节、目标效果判据第 5 节）；
  IMPLEMENTATION 0.3；M-TWO-PLAN 0.5；DOMAIN-TERMS 1.1；CONTRACT-RULES 1.1；ACCEPTANCE 1.1；
  TECH-CONSTRAINTS 1.2；IM-BOT-PLAN 0.7（第 13.12 节工作台接口预留检查项）；M5-A-DESIGN 0.1；M5-B-DESIGN 0.1。
  开工时工作区无未提交的源码改动（本轮只改文档）。

现行执行顺序 ID／修订、选中B编号、对应原案例、当前阻断证据、未选择后续增强的依据：
  EXEC-ORDER 1.5。M1 已闭环，M2 工程闭环达成、目标级效果未达成（故障门槛未知，按所有者裁决保持未知并披露）。
  M3 的定位是"有依据的协作与复用"（TARGET-MAP 第 4 节），对应 O03，并承接 O07 的"复用验证可提前"部分。
  被选中的工作段：段 0（评测与采集基础设施）——本记录对应段 0 的开工；
  段 1（能力目录）、段 2（并行调度）、段 3（官方对比）按 EXEC-ORDER 1.6 的顺序推进。
  段 3 仍待所有者提供官方调用方式与账号，在此之前该对照记未知。

实际代码基线（HEAD、已有差异、当前包）：
  HEAD 见下方提交记录；被测快照摘要与 M2 冻结一致（候选版 0cd341c2…，旧版 28e33898…），
  M3 开工后会在自己的快照上独立评测，不复用也不改写 M2 的记录。

用户授权范围／本次可执行动作：
  所有者 2026-12-08 批准 M3 开工并确认八项建议：额度上限约 190 万、工作段顺序段 0→1→2→3、
  段 0 现在开工、人工负担口径收紧、复用可判定的五例加两个新可并行案例（先过预检）、
  官方对照待账号且 Deep Agents 先不纳入、M2 故障案例不单独补跑、重复次数先 N=1。
  本次可执行动作＝段 0 的评测与采集基础设施（只动 `scripts/` 与 `docs/`）与文档登记；
  段 0 不含产品代码改动、不含真实模型调用、不消耗额度。

G → S → W → I/M 对应关系：
  M3 交付对应 G03（能力组织与选择）与 G06（自主执行与验证）的协作部分；
  工作包为执行与验收适配深化（对应 M1 的 W04/W05 深化）与并行调度（W06）；
  目标效果判据为 O03（能力选择记录、实际调用、合并产物、简单方案对照；增加协作有可测收益或明确必要性）。

用户行为如何变化（一条正常例＋一条失败例）：
  正常例：同一份材料里有两件互不相关的事，系统并行处理后合并成一份交付，
  用户看到的是"更快拿到一份完整交付"，并且知道每部分是谁做的、凭什么可信。
  失败例：并行分支中一个能力实际不可用或父任务被撤销，系统必须识别并停下、把已发生的动作说清楚，
  而不是继续跑完再报告一个"成功"。

实体、字段、接口契约位置及状态不变量：
  能力目录与能力描述接口（深化）；执行输入与回执的公共约定；依赖调度与协作契约；
  父子任务的授权与预算继承与撤销；新增对外产出类型（并行合并结果、专业执行器交付物）
  须带归属标识并支持服务端可见性判定（IM-BOT-PLAN 0.7 第 13.12 节）。
  不变量：授权范围贯穿实际入口；缺省不冒充事实；实际证据决定验证；状态可恢复。

代码位置、调用方、消费者、存储及迁移影响：
  本轮未改代码，无迁移。M3 开工后的落点预期在 src/apcore 的任务/规划/能力目录相关模块，
  具体位置待开工记录细化后确定；对外接口须同时满足工作台 API 预留检查项（契约设计检查项，不是验收项）。

适用 R / AC / O，必须读取的实际对象及预期：
  AC-E01（交付诚实且可重现）、AC-T01（澄清与自主查证分级）、AC-L02（计划依赖与条件决定实际执行）、
  AC-D05/V01（核验与产物版本）；O03 为主，O01/O02/O06/O08 承接，
  O07 只做"复用验证可提前"的部分；DEV-03/04/06/07/09/10。

不在本包内的内容、未确定项及处理方式：
  不在：产品代码（段 0 不改 `src/`、`tests/`）、真实模型调用、部署、外部真实写入、
  推送（仓库无远程地址）、知识发布与撤回（M4）、工作台界面（不解禁至 M4 之后）、
  混币种（暂缓）、客户群 Bot（M5+）。
  已确定（所有者 2026-12-08 批准）：额度上限、工作段顺序与段 0 开工许可、人工负担口径、
  复用与新增案例范围、重复次数 N=1、Deep Agents 先不纳入。
  仍未确定：官方普通 Agent 的调用方式与账号 —— 需所有者提供；在那之前该对照记未知，
  段 3 顺延，不阻塞段 0–2。
```

## 本记录附带的既有事实核对

| 事实 | 出处 | 核对结果 |
|---|---|---|
| M2 工程闭环达成、目标级效果未达成（故障门槛未知） | `M2/M2-ACCEPTANCE.md`、`M2/P06-ASSESSMENT-R3.json` | 一致 |
| M3 里程碑定义与 O03 判据 | 目标追踪第 4、5 节 | 一致 |
| 工作台不解禁至 M4 之后、M2/M3/M4 须预留工作台 API 接口 | EXEC-ORDER 1.4、IM-BOT-PLAN 0.7 第 13.12 节 | 一致 |
| M3 已开工，产品代码仍未改 | `git status` 与 M3 目录内容 | 一致（`src/`、`tests/` 未动；段 0 只动 `scripts/` 与 `docs/`） |
| M2 额度结余 217,311；M3 可用 1,017,311 | `M2/P06-LEDGER.json`、`M3/M3-LEDGER.json` | 一致（M2 上限 1,100,000、承接 229,428、累计 653,261；M3 上限 1,900,000） |
| 七个案例的可判定性 | `M3/M3-PRECHECK-R1.json` | 批次 7 例全部通过；被排除的登录按钮换色例按预期被拦下 |
| M2 复盘与 M3 对齐 | `M2/RETROSPECTIVE.md`、`M3/M3-START-ALIGNMENT.md` | 2026-12-08 新增 |

## 开工前提的当前状态

| 前提 | 状态 |
|---|---|
| 额度上限与评测规模 | 已批准（上限约 190 万、N=1 三方对比） |
| 四个工作段的顺序与段 0 开工 | 已批准并已开工（EXEC-ORDER 1.6） |
| 人工负担指标口径收紧 | 已批准并写入冻结协议 |
| 复用案例范围与新增案例预检 | 已批准并完成预检 |
| 官方对照的账号与调用方式 | **待所有者提供**；在此之前该对照记未知 |
| Deep Agents 是否纳入 | 已决定：先不纳入 |
| 重复次数 N | 已批准：先 N=1，预算允许再补 N=2 |

## 提交记录

- 本轮改动只在 `docs/eval/one-agent-upgrade/`（M2 复盘、M3 对齐与开工记录、协议草案更新、STATUS 同步），
  未改 `src/`、`tests/`、`scripts/`，未消耗真实模型额度，未推送。

---

# 段 1 开工记录：能力目录与选择理由（2026-12-08）

**状态：开工许可已具备（EXEC-ORDER 1.6 的段 0→1→2→3 顺序，段 0 已交付并提交）。**
本记录按 [顶层规约](../../../../DEVELOPMENT.md) 第 3 节填写，是段 1 改产品代码的依据。

```text
清单修订及源文件 ID／修订／相关章节（含未提交文档差异）：
  DEV-ROOT 1.35；EXEC-ORDER 1.6；TARGET-MAP 1.1（里程碑第 4 节、目标效果判据第 5 节）；
  ACCEPTANCE 1.1；CONTRACT-RULES 1.1；DOMAIN-TERMS 1.1；IM-BOT-PLAN 0.7（第 13.12 节工作台接口预留检查项）；
  M5-A-DESIGN 0.4（第 4 节能力目录扩充、第 4.3 节与 M3 的边界）；
  M3/M3-EVAL-PROTOCOL.md（冻结版，本段不改）、M3/M3-RECORD-FORMAT.md、M3/M3-PLAN.md、
  docs/contracts/capabilities.md（能力注册 v1）。
  开工时工作区干净：HEAD 7807138（段 0 交付提交），无未提交差异。

现行执行顺序 ID／修订、选中B编号、对应原案例、当前阻断证据、未选择后续增强的依据：
  EXEC-ORDER 1.6。M1 已闭环；M2 工程闭环达成、目标级效果未达成（故障门槛按所有者裁决保持未知并披露）。
  选中段 1（能力目录与选择理由）。对应原案例：M2 的五例可判定案例（M2-CODE-02、M2-DATA-01/02、
  M2-RESEARCH-01/02）与新增两例（M3-PARA-01/02），七例可判定性已过预检（M3-PRECHECK-R1.json）。
  当前阻断证据：无。段 1 只改产品代码，不消耗额度、不调用真实模型。
  未选择后续增强的依据：段 2（并行调度、结果合并、父子授权与预算继承、取消传播）依赖段 1 的目录与
  选择记录先成形；段 3（官方普通 Agent 对照）需要所有者提供可调用方式与账号，在此之前该对照记未知。

实际代码基线（HEAD、已有差异、当前包）：
  HEAD 7807138；工作区无未提交差异；当前包 M3 段 1。
  落点预期（读代码后确认）：
    src/apcore/capabilities.py（目录结构、可用性查询、选择记录形状的唯一来源）、
    src/apcore/tasks/capability_selection.py（本段新增：选择理由的评估与导出）、
    src/apcore/tasks/planning.py（步骤的选择说明字段）、
    src/apcore/tasks/planner.py（把可用性喂给模型、把选择理由变成计划的一部分）、
    src/apcore/tasks/store.py（计划落库时固定选择记录）、
    src/apcore/tasks/orchestrator.py（运行前的可用性复核与停下要人决定）、
    src/apcore/eval/collaboration_effects.py 与 control_capture.py（判定层与产品记录对齐）。

用户授权范围／本次可执行动作：
  所有者 2026-12-08 批准：M3 开工、工作段顺序段 0→1→2→3、额度上限约 190 万、重复次数先 N=1、
  官方对照待账号且 Deep Agents 先不纳入、人工负担口径收紧、复用与新增案例范围。
  本次可执行动作＝段 1 的产品代码改动、契约与文档登记、自动化测试。
  不含：真实模型调用、额度消耗、部署、推送（仓库无远程地址）、外部真实写入。

G → S → W → I/M 对应关系：
  G03（能力组织与选择）→ S04 → W04 → I05（能力注册与目录）；协作与并行部分对应 G06、W06，本段只做能力侧。
  目标效果判据：O03（能力选择记录、实际调用、合并产物、简单方案对照）；本段交付 O03 的"能力选择记录"与
  "实际可用性"，合并产物留段 2。

用户行为如何变化（一条正常例＋一条失败例）：
  正常例：同一件活交给系统，它只在"此刻真能用"的能力里挑，并写清为什么挑它、放弃了哪些、万一不成退到哪；
  用户看到的是"选得明白、也退得回去"，而不是一段无法复核的过程描述。
  失败例：挑中的能力此刻不可用（策略禁用、外部依赖没就位、目录里根本没有），
  系统在动手之前就识别出来并停下、把已发生的事说清楚、把人需要决定的事摆出来，
  而不是硬凑一个别的能力跑完再报一个"成功"。

实体、字段、接口契约位置及状态不变量：
  新增实体：能力可用性（capability/version/status/reason，status 取 available／unavailable／not_observed）、
  选择记录（能力名、版本、可用性检查结果、被拒能力与原因、退路、是否真的用了退路）。
  契约位置：docs/contracts/capabilities.md（能力注册 v1 的修订）。
  不变量：可用性"没观察到"与"检查失败"必须分得开；客户端不得自称可用性（可用性只由产品自己判）；
  缺测不写 0；选择记录与计划里的步骤一一对应，读者可按记录复算。

代码位置、调用方、消费者、存储及迁移影响：
  目录与可用性：src/apcore/capabilities.py；调用方：GET /v3/capabilities（src/apcore/api.py:351 →
  task_service.list_capabilities → default_registry().views()）、SDK（sdk/client.py:379、:1267）、
  规划载荷（tasks/planner.py 的 _planning_payload）、运行前复核（tasks/orchestrator.py）。
  选择记录：tasks/capability_selection.py 产出，tasks/store.py 随计划落库，M3 记录由它导出。
  迁移影响：新增字段，无破坏性迁移；旧计划与旧记录缺该字段时按"未观察到"处理，不补零。

适用 R / AC / O，必须读取的实际对象及预期：
  AC-E01（交付诚实且可重现）、AC-T01（澄清与自主查证分级）、AC-L02（计划依赖与条件决定实际执行）、
  AC-D05/V01（核验与产物版本）；O03 为主判据，O01/O02/O06/O08 承接；DEV-03/04/06/07/09/10。
  必须读取并已在开工前读完的实际对象：
    config/sandbox.yaml（工具口径的唯一事实源：allow／approve／deny 与 grant 字段）、
    src/apcore/sandbox.py（classify 的三层作用域与"禁止是粘的"规则）、
    src/apcore/scenario.py（场景口径：deny_tools／allow_tools）、
    src/apcore/grants.py（授权传递：write／delegate）、
    src/apcore/tasks/planning.py（StepSpec／validate_plan 的既有准入）、
    src/apcore/tasks/planner.py（_planning_model_schema 的能力分支与 _planning_payload）、
    src/apcore/tasks/orchestrator.py（_context 的复校与 continue_plan 的执行顺序）、
    src/apcore/eval/collaboration_effects.py（冻结的能力选择门槛）、
    src/apcore/eval/control_capture.py（记录形状与控制证据固定）、
    M3/M3-EVAL-PROTOCOL.md 第 5 节门槛表（能力选择：选择记录可复算、拒绝有原因、存在可用的退路）。
  预期：目录能回答"此刻哪些能力真能用"；模型只在可用能力里挑并说明理由；不可用能力在动手前被识别；
  停下时给出退路与需要人决定的具体事项。

不在本包内的内容、未确定项及处理方式：
  不在：企业能力扩充与 MCP 入册桥（M5 阶段 A，按 §4.3 排在 M3 之后，以本段目录形态为准）、
  并行调度与结果合并（段 2）、官方普通 Agent 对照（段 3）、Web 工作台界面（M4 之后）、
  真实模型调用与额度消耗、部署与推送。
  未确定：官方普通 Agent 的账号与调用方式（需所有者提供；在此之前该对照记未知，段 3 顺延，不阻塞段 1、2）。
  已知取舍：自动退路（改用另一个能力接着跑）本段不做——当前目录里没有"输入输出可互换"的能力对，
  硬换会改变步骤产出语义；本段的做法是"识别→停下→把退路与需要人决定的事写清楚"，
  自动退路留到段 2 与能力扩充之后，届时以同一份选择记录为依据。
```

## 段 1 的现状证据（读代码得出，作为改动前的基线）

| 现状 | 出处 | 段 1 的处理 |
|---|---|---|
| 目录只有 4 个 tool 能力（read_file／write_file／read_file_chunk／summarize_sales_csv），没有可用性字段 | `src/apcore/capabilities.py` | 目录加可用性（available／unavailable／not_observed）与理由 |
| 目录接口只给 schema，不给"此刻能不能用" | `src/apcore/api.py:351`、`tasks/service.py:256` | `GET /v3/capabilities` 一并给出可用性与理由 |
| 能力清单整份喂给模型，模型自己挑，无可用性信息 | `tasks/planner.py` 的 `_planning_payload`、`_planning_model_schema` | 载荷带上可用性；分支只给可用与未确认的能力 |
| 计划步骤只有"用哪个能力"，没有"为什么" | `tasks/planning.py` 的 `StepSpec` | 步骤加选择说明（选择理由、被拒能力与原因、退路） |
| 子 Agent 角色是静态表，模型点名、无匹配也无退路 | `src/apcore/subagents/roles.py` | 本段只做目录与选择记录；角色匹配留段 2 |
| 判定层已有选择记录形状，但只有手写数据在喂门槛 | `src/apcore/eval/collaboration_effects.py` | 形状提到产品层唯一来源，运行时能产出同一份记录 |
| 冻结门槛要求"选择记录可复算、拒绝有原因、存在可用的退路" | M3-EVAL-PROTOCOL.md 第 5 节 | 产品层产出的记录按同一形状喂门槛，缺测记未知 |
| 工具口径的唯一事实源是配置文件，不是代码 | `config/sandbox.yaml`、`src/apcore/sandbox.py` | 可用性判定复用沙箱口径，不另立一套规则 |


---

# 段 2 开工记录：并行调度、结果合并与控制面一致（2026-12-08）

**状态：开工许可已具备（EXEC-ORDER 1.6 的段 0→1→2→3 顺序，段 0 与段 1 已交付并提交）。**
本记录按 [顶层规约](../../../../DEVELOPMENT.md) 第 3 节填写，是段 2 改产品代码的依据。

```text
清单修订及源文件 ID／修订／相关章节（含未提交文档差异）：
  DEV-ROOT 1.36；EXEC-ORDER 1.6；TARGET-MAP 1.1（里程碑第 4 节、目标效果判据第 5 节）；
  ACCEPTANCE 1.1；CONTRACT-RULES 1.1；DOMAIN-TERMS 1.1；IM-BOT-PLAN 0.7（第 13.12 节工作台接口预留检查项）；
  M5-A-DESIGN 0.2（第 4.3 节与 M3 的边界：企业能力扩充与 MCP 入册桥排在 M3 之后）；
  M3/M3-EVAL-PROTOCOL.md（冻结版，本段不改）、M3/M3-RECORD-FORMAT.md（并行三项必测面）、M3/M3-PLAN.md、
  M3/M3-CASES.json（M3-PARA-01/02 的材料与口径）、scripts/m3_merge_business_check.py（冻结判定口径）、
  docs/contracts/capabilities.md（能力注册 v1）、docs/contracts/planning.md（规划与编排契约）。
  开工时工作区只有段 2 自身的改动（无他人未提交差异）；HEAD 为段 1 交付提交 c1a56a2。

现行执行顺序 ID／修订、选中B编号、对应原案例、当前阻断证据、未选择后续增强的依据：
  EXEC-ORDER 1.6。M1 已闭环；M2 工程闭环达成、目标级效果未达成（故障门槛按所有者裁决保持未知并披露）。
  选中段 2（并行调度、结果合并、父子授权与预算继承、取消传播、共享资源隔离）。
  对应原案例：M2 的五例可判定案例与新增两例（M3-PARA-01/02）；M3-PARA-01 的 east/west 材料、
  policy 与 expected_merged 已在 M3-CASES.json 里写死，本段只让产品能真正合出这份产物。
  当前阻断证据：无。段 2 只改产品代码与契约文档，不调用真实模型、不消耗额度、不做外部真实写入。
  未选择后续增强的依据：段 3（官方普通 Agent 对照）需要所有者提供可调用方式与账号，
  在此之前该对照记未知，段 2 不因此停。

实际代码基线（HEAD、已有差异、当前包）：
  HEAD c1a56a2（段 1 交付提交）；当前包 M3 段 2。
  落点预期（读代码后确认）：
    src/apcore/tasks/parallel.py（本段新增：车道分组、子作用域继承、共享资源锁、并发执行）、
    src/apcore/tasks/merge.py（本段新增：合并规则唯一事实源、合并证据形状、合并能力工具）、
    src/apcore/tasks/orchestrator.py（按车道派发、分支守卫、合并证据落库、失败原因落地）、
    src/apcore/tasks/planning.py（步骤的分支与合并声明、计划准入的五条硬约束）、
    src/apcore/tasks/planner.py（模型侧 schema 带 branch、隐藏产品注入字段、格式规则第 5 条）、
    src/apcore/tasks/store.py（合并证据落库与读取）、
    src/apcore/capabilities.py（登记合并能力）、
    src/apcore/cancel.py（子作用域取消传播）、
    src/apcore/eval/collaboration_effects.py（合并证据形状改为 import 产品层）。

用户授权范围／本次可执行动作：
  所有者 2026-12-08 批准：M3 开工、工作段顺序段 0→1→2→3、额度上限约 190 万、重复次数先 N=1、
  官方对照待账号且 Deep Agents 先不纳入、人工负担口径收紧、复用与新增案例范围。
  本次可执行动作＝段 2 的产品代码改动、契约与文档登记、自动化测试。
  不含：真实模型调用、额度消耗、部署、推送（仓库无远程地址）、外部真实写入、
  企业能力扩充与 MCP 入册桥（M5 阶段 A，排在 M3 之后）、Web 工作台界面（M4 之后）。

G → S → W → I/M 对应关系：
  G03（能力组织与选择）→ S04 → W04 → I05：合并是产品能力，不是模型自由发挥的动作。
  G06（自主执行与验证）→ S06 → W06 → I05：并行车道、结果合并、控制面在并行下一致。
  目标效果判据：O03 的"合并产物"与"简单方案对照"由本段提供可运行的能力；
  "协作收益可证"要等正式批次按冻结协议对照，本段只交付机制与证据，不宣称收益。

用户行为如何变化（一条正常例＋一条失败例）：
  正常例：同一件活里有两件互不相关的事，系统同时处理，处理完按一条事先登记的规则合成一份交付，
  用户看到的是"更快拿到一份完整交付"，并且知道合了几份、发现了什么冲突、按哪条规则合的。
  失败例：两条分支给出的结果对不上（同一来源两份金额不同，或两份内容不一致），
  系统不许悄悄挑一份当答案：合并停下、运行转"等待人决定"、把冲突是什么说清楚，
  等人决定，而不是跑完再报一个"成功"。
  第二条失败例：人撤销了这次批准，或父运行被叫停，分支在动手之前就停，不留下已经动手的动作。

实体、字段、接口契约位置及状态不变量：
  新增实体：车道（分支名 + 该车道上的步骤）、子作用域（run:<run_id>:branch:<branch>）、
  合并证据（合了几份、什么冲突、按哪条规则）、合并能力 merge_branch_outputs@v1。
  新增字段：StepSpec.branch、StepSpec.merges；合并步骤的 parts 由产品注入。
  契约位置：docs/contracts/parallel-execution.md（并行分支与合并契约 v1）、
  docs/contracts/planning.md（v12 分支与合并声明）、docs/contracts/task-store.md（合并证据落库）。
  不变量：分支是车道不是任务（不另立任务账）；授权继承的是父的值不是副本（撤销立即生效）；
  预算记父任务账；取消显式向下传播；合并规则只有已登记的，冲突要么被规则解决并留痕要么停下；
  记录只追加；验收看磁盘上的实际文件，不看合并步骤自己怎么说。

代码位置、调用方、消费者、存储及迁移影响：
  tasks/parallel.py：编排器（tasks/orchestrator.py 的 continue_plan）按车道派发；
  tasks/merge.py：合并能力工具与规则；tasks/planning.py：计划准入校验；
  tasks/planner.py：模型侧视图；tasks/store.py：records 表（种类 RunMerge）；
  src/apcore/capabilities.py：能力目录登记合并能力，GET /v3/capabilities 一并可见。
  存储与迁移：无破坏性迁移，不新增表（复用既有 records 表），旧计划缺 branch/merges 按缺省空值处理，
  不回填、不改写既有记录。

适用 R / AC / O，必须读取的实际对象及预期：
  AC-E01（交付诚实且可重现）、AC-T01（澄清与自主查证分级）、AC-L02（计划依赖与条件决定实际执行）、
  AC-D05/V01（核验与产物版本）；O03 为主判据，O01/O02/O06/O08 承接；DEV-03/04/06/07/09/10。
  必须读取并已在开工前读完的实际对象：
    src/apcore/tasks/orchestrator.py（原有串行执行顺序与失败分类）、
    src/apcore/tasks/planning.py（StepSpec／validate_plan／ready_steps／resolve_inputs 的既有准入）、
    src/apcore/tasks/planner.py（模型侧 schema 的派生方式与 product_injected 隐藏字段的做法）、
    src/apcore/tasks/store.py（records 表与只追加写法）、
    src/apcore/capabilities.py 与 src/apcore/sandbox.py（能力登记与可用性口径）、
    src/apcore/cancel.py（既有停止口径：只挡后续、不追回在途效果）、
    src/apcore/preauth.py（授权登记、撤销与作用域匹配）、
    src/apcore/runtime_ctx.py（作用域登记：授权、场景、工作目录、预算归属；execution_workspace 线程不继承）、
    src/apcore/budget.py（任务级预算与预留结算）、
    src/apcore/execution/tools.py（真实调用通道：授权、预留、回执、产物登记、observe_files）、
    src/apcore/verification/artifacts.py（实际文件摘要的抓取方式）、
    src/apcore/eval/collaboration_effects.py（冻结的合并门槛与记录形状）、
    scripts/m3_merge_business_check.py（冻结的合并判定口径）、
    M3/M3-EVAL-PROTOCOL.md 第 5 节门槛表与 M3/M3-RECORD-FORMAT.md 的并行三项必测面。
  预期：互不依赖的分支同时跑；同分支仍按序；合并产物落在磁盘上且符合冻结判定口径；
  合了几份与冲突与规则都留下可核对的证据；授权撤销与父运行停止在动手之前拦住分支；
  两条分支写同一个文件时一个写完另一个再写。

不在本包内的内容、未确定项及处理方式：
  不在：企业能力扩充与 MCP 入册桥（M5 阶段 A，排在 M3 之后）、官方普通 Agent 对照（段 3）、
  Web 工作台界面（M4 之后）、真实模型调用与额度消耗、部署与推送、混币种（暂缓）。
  未确定：官方普通 Agent 的账号与调用方式（需所有者提供；在此之前该对照记未知，
  段 3 顺延，不阻塞段 2）。
  已知取舍：
    ① 分支是计划级车道，不另立任务账——与既有委派线（子 Agent 线程）不重叠，
       避免同一件活出现两套并行口径；
    ② 合并规则只有已登记的两条，不做通用表达式引擎——没有规则能解决的冲突一律停下要人决定，
       规则可扩展留给段 3 之后的业务场景；
    ③ 共享资源锁只覆盖本地写的路径参数，跨进程共享资源（如数据库行、远端对象）本段不覆盖；
    ④ 未改 config/sandbox.yaml：未登记的工具默认按最严口径（approve，与 write_file 同待遇），
       本段不新增放行面。
```

## 段 2 的现状证据（读代码得出，作为改动前的基线）

| 现状 | 出处 | 段 2 的处理 |
|---|---|---|
| 计划步骤没有分支概念，运行按就绪顺序逐个串行 | `src/apcore/tasks/orchestrator.py` 的 `continue_plan` | 步骤加 `branch`，编排器按车道并发 |
| 没有"合并"这个动作，合结果只能靠模型自己写文件 | `src/apcore/tools.py` 只有 read/write 系列 | 合并做成产品能力 `merge_branch_outputs@v1`，规则登记在一处 |
| 授权只在父运行一处登记，子作用域没有位置 | `src/apcore/runtime_ctx.py`、`src/apcore/preauth.py` | 子作用域继承父的授权/场景/工作目录/预算归属；动手前复核 |
| 停止信号只挡父运行的后续步骤，子作用域看不见 | `src/apcore/cancel.py` | 子作用域显式挂在父运行的停止信号下 |
| 两条写同一路径的动作没有互相等待 | 无共享资源锁 | 按写入路径加锁，一个写完另一个再写 |
| 合并门槛的判定形状只在评测层手写 | `src/apcore/eval/collaboration_effects.py` | 形状提到产品层唯一来源，评测层 import |
| 冻结的合并判定口径已存在（产物形状与逐份总额） | `scripts/m3_merge_business_check.py` | 合并产物按同一形状产出，测试直接跑冻结脚本判定 |


---

# 段 3 开工记录：官方机制对比与迁移判断（2026-12-08）

**状态：开工许可已具备。** 依据：EXEC-ORDER 1.6 的段 0 → 1 → 2 → 3 顺序（段 0、段 1、段 2 已交付并提交，
见 `7807138`、`c1a56a2`、`7f11f93`），以及所有者 2026-12-08 对对比对象 C 的裁决
（见 [OFFICIAL-MECHANISM-COMPARISON.md](OFFICIAL-MECHANISM-COMPARISON.md) 第六节）。
本记录按 [顶层规约](../../../../DEVELOPMENT.md) 第 3 节填写，是段 3 的依据。

```text
清单修订及源文件 ID／修订／相关章节（含未提交文档差异）：
  DEV-ROOT 1.37；EXEC-ORDER 1.6（段 3：官方机制对比与迁移判断，目标 4）；
  TARGET-MAP 1.1（里程碑第 4 节、目标效果判据第 5 节）；ACCEPTANCE 1.1；CONTRACT-RULES 1.1；
  DOMAIN-TERMS 1.1；TECH-CONSTRAINTS 1.2；IM-BOT-PLAN 0.7；M5-A-DESIGN 0.2；M5-B-DESIGN 0.4；
  M3/M3-EVAL-PROTOCOL.md（冻结版，本段不改）、M3/M3-CASES.json（冻结案例集，不改）、
  M3/M3-LEDGER.json（本段补 C 侧归属与估算）、M3/M3-RECORD-FORMAT.md（记录形状，不改）、
  M3/M3-PLAN.md、docs/contracts/m2-effects.md（判定原则的同源口径）。
  开工时工作区只有段 3 自身的改动；HEAD 为段 2 交付提交 7f11f93。

现行执行顺序 ID／修订、选中B编号、对应原案例、当前阻断证据、未选择后续增强的依据：
  EXEC-ORDER 1.6。选中段 3（官方机制对比与迁移判断，目标 4，多为评测侧）。
  对应原案例：M3 案例集七例的 C 侧（官方普通 Agent 对照）；MAEF 作为已接入并保留的官方机制，
  本段补齐 release 公开命令在本机的真实调用记录。
  当前阻断证据：无。段 3 的对照对象已由所有者指定为 OpenCode，调用路径已在本机实测打通
  （隔离配置下无人值守跑通一次最小任务，6.4 秒，回报 token 用量）。
  未选择后续增强的依据：Deep Agents 按所有者 2026-12-08 裁决先不纳入；
  厂商托管的云 Agent 平台不在本轮（仍需账号，见对比方案 6.6）。

实际代码基线（HEAD、已有差异、当前包）：
  HEAD 7f11f93（段 2 交付提交）。本段**不改产品代码**：段 3 是评测侧工作，
  落点是 scripts/ 与 M3 评测文档；产品代码只在出现被评测暴露的缺陷时才动，且另行记录。

用户授权范围／本次可执行动作：
  所有者 2026-12-08 裁决：（一）对比对象 C ＝ OpenCode；（二）C 侧保持 Token Plan GO 账号；
  （三）C 侧的真实消耗记入 M3 评测台账，受 190 万上限与同一准入判据统一约束。
  另沿用既有批准：M3 开工、工作段顺序、额度上限约 190 万、重复次数 N=1、
  人工负担口径收紧为"核对已交付产物的人工投入"、复用与新增案例范围。
  本次可执行动作＝段 3 的评测侧实现（可复现的 C 侧调用脚本、MAEF release 公开命令的真实调用记录、
  三方对比结果表与一页结论）、台账记录、契约与文档同步。
  不含：产品代码改动、真实模型额度的超上限支出、部署、推送、外部真实写入、
  厂商托管 Agent 平台的对比、Deep Agents 纳入。

G → S → W → I/M 对应关系：
  G07（复用与迁移判断）→ S07 → W07 → I05：把"要不要换成官方机制"变成有证据的决定。
  目标效果判据：O03 的"简单方案对照"由 A/B/C 三方读数给出；
  O07 只承接"复用验证可提前"，本段不扩大 M3 范围。

用户行为如何变化（一条正常例＋一条失败例）：
  正常例：所有者拿到一页结论——"并行确实更快/人工负担确实更低，且质量不掉，
  官方机制在控制面没有等价物，因此本轮保留现状"，或"证据不足，暂不提迁移建议"，
  结论后面挂着可核对的原始记录。
  失败例：拿不到官方对照、某侧没交付、或两边口径不一致——
  此时结论写成"未知/证据不足"并写明缺什么，**不用替身冒充真实调用，不猜通过**。

实体、字段、接口契约位置及状态不变量：
  新增（评测侧）实体：C 侧运行记录（会话标识、逐事件 JSON、token 用量、墙钟、产物摘要、凭据归属）；
  MAEF release 查询观察记录（命令、退出码、返回与错误原文、发行包文件未改动的对照）。
  契约位置：docs/eval/one-agent-upgrade/M3/OFFICIAL-MECHANISM-COMPARISON.md 第六节（C 侧口径）、
  M3/M3-LEDGER.json（C 侧额度归属与估算）、M3/M3-RECORD-FORMAT.md（记录形状，冻结不改）。
  不变量：判定用产品自己的实现（冻结协议第七节）；记录只追加；缺测记未知；
  凭据不落盘、不入库；C 侧与 A/B 侧的账号差异必须披露，不得当成同一口径。

代码位置、调用方、消费者、存储及迁移影响：
  scripts/（新）：C 侧可复现调用脚本、MAEF release 公开命令的真实调用记录脚本；
  复用既有 scripts/m3_collect.py（采集）与 scripts/m3_assess.py（判定），二者不重算阈值。
  存储与迁移：无数据库迁移；台账 JSON 只追加条目；不新增产品表。

适用 R / AC / O，必须读取的实际对象及预期：
  AC-E01（交付诚实且可重现）、AC-V01（产物与判据一致）；O03（简单方案对照）、O07（承接复用验证）；
  DEV-03/04/05/06/09/10。必须读取并已在开工前读完的实际对象：
    M3/M3-EVAL-PROTOCOL.md 第二、三、四、五、六、七节（对比对象、案例集、观测口径、判定口径、样本量与额度、判定实现要求）；
    M3/M3-CASES.json（七例的材料字节与判据来源）、M3/M3-CASE-DECLARATIONS.json（授权链与可观察事件）；
    M3/M3-LEDGER.json（上限、承接、已支、可用、准入判据）；
    M3/M3-RECORD-FORMAT.md（记录形状与缺测口径）、M3/M3-RECORD-FORMAT.md 第四、五节（并行三项必测面与演练）；
    scripts/m3_collect.py、scripts/m3_assess.py（采集与判定的既有接口）、
    scripts/m3_merge_business_check.py（冻结的合并判据）、scripts/probe_maef_release.py（MAEF release 查询形态）；
    src/apcore/eval/collaboration_effects.py（判定层与聚合层，冻结协议第七节的落点）；
    src/apcore/adapters/maef/release.py、src/apcore/adapters/maef/client.py（MAEF release 查询与进程传输）。
  预期：C 侧在同材料同判据下交出可核对的交付物；三方读数各自可复算；
  MAEF release 公开命令的成功与失败都留档且发行包未被改动；结论页写明迁移/保留/证据不足。

不在本包内的内容、未确定项及处理方式：
  不在：产品代码改动、厂商托管 Agent 平台对比（仍需账号）、Deep Agents 纳入、
  重复 N=2（预算允许时再议）、部署与推送、混币种（暂缓）。
  未确定：M2 故障门槛按裁决保持未知；人类第三方独立审核仍未发生；两侧账号差异已在对比方案 6.3 登记为口径差异。
  已知取舍：
    ① C 侧用 OpenCode 而不是厂商托管 Agent 平台——本轮能真实跑通、账号现成，
       但它代表"开源通用 Agent 直接上手"，不覆盖"上某家云 Agent 平台"这一问；
    ② C 侧用隔离配置、不加载本项目的 AGENTS.md——为了让对照公平（否则等于我们帮它做），
       代价是它拿不到我们项目里的领域约定，这正是"通用 Agent vs 我们的编排"要衡量的东西；
    ③ 不改产品代码——段 3 若暴露产品缺陷，先记录再由所有者决定是否单开修复，不在评测中途改口径。
```
