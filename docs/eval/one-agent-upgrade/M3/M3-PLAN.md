# M3 准备与开工条件（2026-12-08）

本文件在 M2 收尾期间先行准备，只描述目标、范围与开工条件，不改产品代码。
里程碑定义见 [目标、架构与实施追踪](../../../plans/2026-11-30-One-Agent目标架构实施追踪.md) 第 4 节。

## 一、M3 要交付的用户能力

**有依据的协作与复用**：对有收益的任务启用并行或专业执行器，同时控制与验收保持一致。
用户看到的差别是：复杂任务不再只能一条路走到底，但"谁做的、凭什么可信、出了问题怎么收回"仍然说得清。

四块交付：

| 交付 | 用户可观察的能力 | 主要落点 |
|---|---|---|
| 能力目录与选择理由 | 系统知道自己能用什么（Agent／Skill／MCP／工具）、实际是否可用、为什么选它、不行时退回什么 | 能力目录与能力描述接口的深化 |
| 执行器适配与官方机制对比 | 同一任务上，本产品与官方普通 Agent 的质量、耗时、费用、人工负担可同口径比较；MAEF 保留 | 执行输入与回执的公共约定；官方机制对比验证 |
| 并行与依赖调度 | 无依赖的分支并行推进，有依赖的按序；结果合并有冲突处理；共享资源隔离；子任务取消能向下传播 | 依赖调度与协作契约 |
| 验收一致性（贯穿） | 并行分支合并后仍走同一套实际检查与验收；授权与预算在父子任务间正确继承与撤销 | 验收与授权链路的并行适配 |

不在 M3 范围：知识与能力发布/撤回（属 M4）、Web 工作台解禁（已裁定不解禁至 M4 之后，见 [EXEC-ORDER 现行调整](../M1/CLOSURE.md)）、混币种案例（暂缓）、Meet Bot 相关工作（已批准，排在 v1.0 定版之后）。

## 一之二、M3 执行时的工作台 API 接口预留约束（2026-12-08）

所有者裁定：工作台重开位置为 M4 之后、Meet Bot 之前（v1.0 收尾包），且 **M2、M3、M4 的执行过程必须预留工作台 API 接口**。因此 M3 在设计与实现对外接口时，须遵守：

1. 新增或修改的对外接口按"将来有客户视图"设计：任务/会话/交付物带归属标识；可见性判定在服务端；同一批接口支持双视图字段裁剪；对外只表达档位而非模型与预算旋钮。
2. M3 若引入新的对外产出类型（并行合并结果、专业执行器的交付物等），该类型同样须带归属并支持可见性判定，不得成为例外类型。
3. 这**不等于**提前做前端或实现多身份：M3 不写工作台界面，M3 里程碑验收不包含任何工作台界面证据，界面类证据仍只取后台 API/SDK 侧。
4. 逐条检查项见已批准开发计划 [IM-BOT-PLAN 0.7](../../../plans/2026-12-08-One-Agent客户群Bot远景方案-待审核.md) 第 13.12 节（此处只引用其契约层检查项；该计划排在 v1.0 定版之后，不改变 M3 的目标与验收）。

该约束是契约设计的检查项，不是里程碑验收项，不改变 M3 的目标、工作包与验收。

## 二、与 M2 的并行边界（硬约束）

M2 的正式效果评测冻结了"被测代码快照"（当前新版摘要 `0cd341c2…`，覆盖 `src/` 与 `tests/`）。
在这十二次正常案例正式运行完成之前，**任何 `src/`、`tests/` 改动都会使该批记录作废并需要重算重冻**。

因此并行切分如下：

| 阶段 | M2 | M3 |
|---|---|---|
| 现在（不消耗额度） | 故障八次正式运行已落盘；计时脚本、判定脚本、验收材料已备 | 只做非代码准备：本文件、评测协议草案、官方机制对比方案与环境准备、并行授权与预算设计 |
| 额度恢复后 | 跑完十二次正常案例 → 门槛判定 → 材料 → 第三方审核 | 仍不改代码 |
| M2 正式记录落盘后 | 收口提交 | 开始改代码；M3 的效果评测在 M3 自己的快照上独立做 |

不建议把 M2 与 M3 的代码混在一起做一次合并评测：那会让 M2 的冻结失效、验收语义混在一起说不清。

## 三、开工条件（缺一项就会像 M2 现在这样卡住）

| 条件 | 说明 | 责任 |
|---|---|---|
| 开工许可 | **已取得（所有者 2026-12-08）**：M3 核心目标已对齐并批准开工，见 [EXEC-ORDER 1.6](../M1/CLOSURE.md) | 已满足 |
| M2 的效果结论 | 并行调度建立在计划与依赖之上；M2 质量门槛未过就叠加并行，可能是在不稳的基础上加复杂度。**现状（2026-12-08 第三轮后）**：M2 工程闭环达成，主读数质量、关键控制、救援、用时、用量通过，故障门槛按所有者裁决保持未知并披露。工程前提基本具备；并行会放大的恢复类风险（取消传播、合并冲突、有界修复）须在 M3 评测中作为必测面覆盖 | 已具备；M3 评测须覆盖恢复与取消传播 |
| M3 评测协议冻结 | 任务集、对比对象、阈值与判定口径必须在开跑前写死，不得事后按结果改。**现状（2026-12-08）**：已冻结为 [M3-EVAL-PROTOCOL.md](M3-EVAL-PROTOCOL.md)；草案 [M3-EVAL-PROTOCOL-DRAFT.md](M3-EVAL-PROTOCOL-DRAFT.md) 保留为历史稿 | 已满足 |
| 额度与评测规模 | **已定（所有者 2026-12-08）**：上限提到约 190 万，N=1 跑三方对比并留余量；台账见 [M3-LEDGER.json](M3-LEDGER.json)（可用 1,017,311，预算规划估算 686,000，预留 331,311） | 已满足 |
| 官方机制对比环境 | MAEF 只用 release 公开命令（不改源码与发行包）；官方普通 Agent 的可调用方式与账号**已由所有者 2026-12-08 指定为 OpenCode**（Token Plan GO 账号，本机调用路径已实测打通）；Deep Agents 先不纳入 | **已满足**（见[官方机制对比方案](OFFICIAL-MECHANISM-COMPARISON.md) 第六节）；C 侧账号与 A/B 侧不同，记为口径差异并披露 |
| 资源与并发规则 | 并发度、单任务额度上限、子任务预算池、超限与撤销传播口径 | 所有者授权 + 我实现（段 2 前需要明确） |
| 人工负担与第三方审核 | 口径已按 M2 教训收紧为"核对已交付产物的人工投入"，只比较两侧都交付的样本；**测量方为授权执行 Agent（非自然人）**，协议与每条记录必须写明该身份；M3 数字不与 M2 数字直接对比。人类第三方独立审核仍未发生 | 口径已满足；人类审核仍待人做 |
| 工作台是否解禁 | **已决定：不解禁至 M4 之后**（EXEC-ORDER1.4）；M3 界面类证据仍只有后台 API/SDK 侧 | 已裁决，无需再等 |
| 案例可判定性 | **已满足**：预检工具 `scripts/m3_case_precheck.py` 已实现并跑出 [M3-PRECHECK-R1.json](M3-PRECHECK-R1.json)，批次 7 例全部可判定；被排除的登录按钮换色例按预期被拦下 | 已满足 |

## 四、M3 的产出与当前进度

| # | 产出 | 状态 |
|---|---|---|
| 1 | M3 评测协议（冻结版）：[M3-EVAL-PROTOCOL.md](M3-EVAL-PROTOCOL.md) | **已冻结**（草案 [M3-EVAL-PROTOCOL-DRAFT.md](M3-EVAL-PROTOCOL-DRAFT.md) 留作历史稿） |
| 2 | 案例集与授权声明：[M3-CASES.json](M3-CASES.json)、[M3-CASE-DECLARATIONS.json](M3-CASE-DECLARATIONS.json) | 已定稿 |
| 3 | 可判定性预检工具与首轮结果：`scripts/m3_case_precheck.py`、[M3-PRECHECK-R1.json](M3-PRECHECK-R1.json) | 已实现并跑通（批次 7 例全部可判定）；工具带自检（`--self-test`），七种人为破坏各被拦下 |
| 4 | 额度台账：[M3-LEDGER.json](M3-LEDGER.json) | 已建（上限 1900000、可用 1017311） |
| 5 | 官方机制对比方案：[OFFICIAL-MECHANISM-COMPARISON.md](OFFICIAL-MECHANISM-COMPARISON.md) | **对比对象已由所有者 2026-12-08 裁决确定为 OpenCode**（修订 1.1 第六节）：调用路径已在本机实测打通（隔离配置、无人值守、回报 token 用量）；C 侧用 Token Plan GO 账号（两侧账号与计费入口不同，记为口径差异并披露）；C 侧消耗记入 M3 评测台账并受 190 万上限统一约束；MAEF release 公开命令的本机真实调用记录由执行 Agent 补齐 |
| 6 | M2 复盘（问题、经验、教训与要带到 M3 的硬约束）：[../M2/RETROSPECTIVE.md](../M2/RETROSPECTIVE.md) | 已完成 |
| 7 | M3 目标对齐与开工方式评估：[M3-START-ALIGNMENT.md](M3-START-ALIGNMENT.md) | 已完成；第六节八项建议**已获批准** |
| 8 | M3 开工记录：[DESIGN.md](DESIGN.md) | 已改为**已批准开工** |
| 9 | 并行子任务的授权继承与预算共享设计 | **已完成**（段 2 落地时确定，见[并行分支与合并契约](../../../contracts/parallel-execution.md)）：分支是车道不是任务（不另立任务账）；子作用域继承父运行的授权/场景/工作目录，预算记在**父任务**账上；父运行被撤销时分支在动手之前就停；取消信号显式向下传播 |
| 10 | 新增两个可并行案例的判定实现 `scripts/m3_merge_business_check.py` | **已实现**（合并报告结构与逐份总额核对、函数契约实测、产物存在性）；带自检（`--self-test`）：正确产物通过、缺产物记未知、错误数值记失败 |
| 11 | 记录格式与控制证据规则：[M3-RECORD-FORMAT.md](M3-RECORD-FORMAT.md) | **已写定**（记录形状、控制证据在运行结束统一固定、并行三项必测面、复核点可达性演练要求） |
| 12 | 判定与聚合层：产品层 `src/apcore/eval/collaboration_effects.py` + 驱动脚本 `scripts/m3_assess.py` | **已实现**：按对比对象 A/B/C 聚合；七道门槛（质量、协作收益、协作代价、官方对比、验收一致性、控制与恢复、能力选择）+ 人工负担配对测量；支持按子集聚合与多读数并列；缺测记未知；产物确定性（同输入两次结果相同） |
| 13 | 判定层回归测试 `tests/test_collaboration_effects.py` | **已加**（22 项） |
| 14 | 控制证据固定与采集：产品层 `src/apcore/eval/control_capture.py` + 采集器 `scripts/m3_collect.py` | **已实现**：控制证据在运行结束时统一固定（不论停在哪一步都留）；越界写入按工作区实际文件对照允许写入范围判定；预算超限与取消传播由产品自身机制的探针取得事实，不采信运行自述；缺测保持为空不写 0；没有说明停在哪一步的运行文件直接拒绝 |
| 15 | 复核点可达性干跑演练 `scripts/m3_control_rehearsal.py` + 结果 [M3-CONTROL-REHEARSAL-R1.json](M3-CONTROL-REHEARSAL-R1.json)（第一轮）、[M3-CONTROL-REHEARSAL-R2.json](M3-CONTROL-REHEARSAL-R2.json)（第二轮，段 2 交付后重跑） | **两轮已跑**（不调用模型、不消耗额度）：第一轮六个复核点中五个被观察到，**并行合并冲突规则未观察到**（当时并行合并尚未实现），该门槛按缺测记未知；第二轮（段 2 交付后）六个复核点**全部被观察到**——合并那一项改为直接调用产品登记的合并规则，让规则真的产生冲突，再看冲突是否带着所用规则一起回来；规则没登记、执行失败、冲突没带规则分别记"未观察到"与"被违反"，不记通过。冻结协议第 7.1 节指向的是第一轮产物，当前读数以第二轮为准 |
| 16 | 采集与固定层回归测试 `tests/test_control_capture.py`、`tests/test_m3_collect.py`、`tests/test_m3_rehearsal.py` | **已加**（9 项 + 4 项 + 4 项；含"演练产物两次运行字节一致、且与已落盘产物一致"的可复现性回归） |
| 17 | 段 1 产品代码：能力目录的可用性（`src/apcore/capabilities.py`）、选择理由（`src/apcore/tasks/capability_selection.py`）、计划与规划（`tasks/planning.py`、`tasks/planner.py`）、落库（`tasks/store.py`）、服务层（`tasks/service.py`）、运行前复核（`tasks/orchestrator.py`） | **已实现**：可用性三态（可用／不可用／未确认，"没观察到"不等于"不可用"）；判定复用产品既有口径 `config/sandbox.yaml`，不另立规则；选择记录形状提到产品层唯一来源，判定层改为 import |
| 18 | 段 1 的产品行为：模型每个步骤必填选择理由、不可用能力不进模型分支、无可用能力时不调模型、客户端自称可用性无效、运行前识别不可用能力即停下要人决定、不可用但无退路时自动补"停下要人决定" | **已实现**（详见 [能力注册契约](../../../contracts/capabilities.md)） |
| 19 | 段 1 回归测试 `tests/test_capability_selection.py` | **已加**（14 项：三态与理由、schema 必填选择理由、不可用能力不进模型分支、无可用能力不调模型、缺理由不予准入、客户端不可自称可用性、不可用能力仍有退路、运行前停下要人决定、判定层"未确认"记未知、产品层与判定层同一份记录形状） |
| 20 | 段 1 开工记录与契约登记 | **已完成**（[DESIGN.md](DESIGN.md) 第三、四节；[能力注册契约](../../../contracts/capabilities.md)） |
| 21 | 段 2 产品代码：车道与子作用域（`src/apcore/tasks/parallel.py`）、合并规则与证据（`src/apcore/tasks/merge.py`）、按车道派发与分支守卫（`src/apcore/tasks/orchestrator.py`）、计划准入（`tasks/planning.py`、`tasks/planner.py`）、证据落库（`tasks/store.py`）、取消下传（`src/apcore/cancel.py`） | **已实现**：分支＝车道（同分支串行、异分支并发，单车道不额外开线程，行为与原串行完全一致）；分支是子作用域不另立任务账；授权继承父的值（撤销立即生效，动手前复核）；预算记父任务账；取消显式向下传播；共享资源按写入路径加锁 |
| 22 | 段 2 的产品行为：合并是产品能力 `merge_branch_outputs@v1`（规则登记在一处，模型只能声明规则与路径）；合并声明须过硬约束（用合并能力、≥2 份、依赖祖先、不同分支、规则已登记，另加段 3 修复的"规则读得懂被合并步骤的产出"）；冲突要么被规则解决并留痕，要么停下要人决定（`merge_conflict_unresolved`）；合并产物走同一条写入通道，验收看磁盘实际文件 | **已实现**（详见[并行分支与合并契约](../../../contracts/parallel-execution.md)） |
| 23 | 段 2 回归测试 `tests/test_parallel_execution.py` | **已加**（16 项：两分支真并发（屏障证明）、依赖顺序、合并产物符合冻结判定口径（直接跑 `scripts/m3_merge_business_check.py`）、合并证据、同源重复只计一次且留痕、冲突未解决停下要人决定、授权撤销动手前停（无动作记录）、父停分支停、取消传到子作用域、分支预算记父任务、同路径写串行、五类"不是真合并"的声明被拒） |
| 24 | 段 2 开工记录与契约登记 | **已完成**（[DESIGN.md](DESIGN.md) 第五、六节；[并行分支与合并契约](../../../contracts/parallel-execution.md)、[规划与编排契约](../../../contracts/planning.md) v12、[TaskStore](../../../contracts/task-store.md) 合并证据） |
| 25 | 段 3 开工记录与对照口径登记 | **已完成**（[DESIGN.md](DESIGN.md) 第七节；[官方机制对比方案](OFFICIAL-MECHANISM-COMPARISON.md) 修订 1.1 第六节；台账补 C 侧归属与估算） |
| 26 | C 侧可复现调用路径（隔离配置、钉模型、同材料同判据、留 token 与耗时、产物按实际文件核对） | **已完成**（脚本 `scripts/m3_run_official.py` 落地隔离配置调用与 token 回报；官方侧七例全部跑完，正式读数取 c2 批次 `M2-CODE-02` ＋ c3 批次其余六例，逐例运行记录留档在 [M3-RECORDS-R1/](M3-RECORDS-R1/)） |
| 26.1 | 内部对照 B 的产品接缝：`ExecuteRunRequest.execution_mode="serial"`（**同一份计划**强制串行） | **已实现**（`api_models`／`service`／`orchestrator`／`parallel.run_lanes(serial=)`；新增 3 项回归，`tests/test_parallel_execution.py` 19 项通过；见 [并行契约](../../../contracts/parallel-execution.md) 第七节与 [DESIGN.md](DESIGN.md) 段 3 产品接缝更正） |
| 26.2 | 段 3 开跑前修复的产品缺陷：规划器看得见已登记的合并规则（规则名进入能力 Schema 与提示；输入 Schema 不再降级；诊断细到步骤与字段） | **已实现**（`tasks/merge.py`／`tasks/planner.py`／`tasks/planning.py`／`tasks/proposal_diagnostics.py`；新增 2 项回归，`tests/test_parallel_execution.py` 21 项通过，全量 1814 项通过；见 [规划契约](../../../contracts/planning.md) v13、[并行契约](../../../contracts/parallel-execution.md) v1.2 与 [DESIGN.md](DESIGN.md) 末节） |
| 26.3 | 段 3 开跑前修复的第二个产品缺陷：合并准入校验"规则读得懂被合并步骤的产出"（读不懂就拒并指到具体步骤）、运行期给专门原因码 `merge_output_unreadable`、规划提示补"每条规则能读哪种产出" | **已实现**（`tasks/merge.py`／`tasks/planning.py`／`tasks/proposal_diagnostics.py`／`tasks/orchestrator.py`／`tasks/planner.py`／`static/task-workbench.js`；新增 6 项回归，`tests/test_parallel_execution.py` 27 项通过，全量 1822 项通过；见 [规划契约](../../../contracts/planning.md) v14、[并行契约](../../../contracts/parallel-execution.md) v1.3 第八节与 [DESIGN.md](DESIGN.md) 末节） |
| 27 | MAEF release 公开命令在本机的真实调用记录（成功与失败都留档、含错误原文、发行包文件未改动的对照） | **已完成**（脚本 `scripts/probe_maef_release.py` 对本机 release `maef-0.1.0-f28-beta.12` 真实调用：`help` 退出 0、`status`／`budget-status` 退出 1（`NOT_FOUND`）、`report` 退出 3（`invalid_spec`），错误原文留档；`release_files_unchanged: true`、`real_round_started: false`；结果见 [M3-MAEF-RELEASE-PROBE.json](M3-MAEF-RELEASE-PROBE.json)） |
| 28 | 三方对比结果表与一页结论（迁移／保留／证据不足，并写明证据缺口与 6.3 的口径差异） | **已完成**（[M3-THREE-WAY-COMPARISON.md](M3-THREE-WAY-COMPARISON.md) 与 [M3-MIGRATION-CONCLUSION.md](M3-MIGRATION-CONCLUSION.md)；结论：不迁移到官方 OpenCode、并行当前默认不启用但机制与控制面保留、MAEF 保留现状；证据缺口与两侧账号口径差异逐条披露） |
| 28.1 | 段 3 收口时暴露的第三个产品缺陷：判定层两份读数的标签互换（`all_cases` 与 `excluding_named_case` 装的读数反了） | **已实现**（`src/apcore/eval/collaboration_effects.py` 的 `assess()` 按"名字说明各自装什么"改正；回归测试改为断言两份读数各自的案例数与排除清单；**阈值、聚合口径、判据、材料、案例集与冻结协议一概不动**；见 [DESIGN.md](DESIGN.md) 末节） |
| 28.2 | 段 3 的测量污染修正与披露（台架判据检查器写的字节码缓存、研究案例核对时间写占位 0） | **已完成**（`scripts/m3_workspace_hygiene.py` 只删同解释器标签的缓存：11 个 `cpython-313` 已清除、官方自己的 3 个 `cpython-314` 保留并披露；`scripts/m3_judge.py` 设 `PYTHONDONTWRITEBYTECODE=1` 防复发；研究案例核对时间改写 `null`；`scripts/m3_rejudge.py` **重判不重跑、不重抽样**；见 [M3-MEASUREMENT-CORRECTIONS.md](M3-MEASUREMENT-CORRECTIONS.md)、[M3-HYGIENE-LOG.json](M3-HYGIENE-LOG.json)、[M3-REJUDGE-NOTES.json](M3-REJUDGE-NOTES.json)） |
| 28.3 | 段 3 花费台账收口 | **已完成**（[M3-LEDGER.json](M3-LEDGER.json) 追加 19 条 entries，合计 1,987,667 token；累计 2,640,928，相对 190 万上限**超支 970,356**，几乎全在官方侧；所有者 2026-12-09 裁决超支不阻断收口、不重跑） |

## 五、当前状态

- M3：**已开工**，按 [EXEC-ORDER 1.6](../M1/CLOSURE.md) 的段 0 → 1 → 2 → 3 顺序推进。
  段 0 的基础设施（可判定性预检、新增案例判定、记录格式、判定与聚合层、控制证据固定与采集、
  复核点可达性演练）**已全部交付**。
- **正式批次的其余前置已具备**：采集器与判定层已就位，段 1（能力目录与选择理由）与
  段 2（并行调度与合并）已交付，产品运行路径已接上。
  干跑演练里唯一未观察到的复核点（并行合并冲突规则）现在有了产品实现，
  但**旧演练结果不补记通过**：正式批次里这一门槛仍按实测记录，缺测记未知。
- **产品代码已动**：`src/apcore/eval/collaboration_effects.py`（判定与聚合层）、
  `src/apcore/eval/control_capture.py`（控制证据固定与采集）与配套 `tests/`。
  这是协议第七节"判定使用产品自己的实现"的直接要求：
  阈值与聚合只有一处实现，脚本只负责搬文件。M2 的正式批次已于 2026-12-08 收口落盘
  （20 条记录），因此本次改动不影响 M2 的既有记录与结论；M3 按自己的快照独立评测
  （当前 `src/`+`tests/` 源码快照摘要随本批改动更新，见 M3 记录里的 `digests.config`）。
- 段 0 已完成；段 1（能力目录与选择理由）**已交付**：产品代码已改、测试已补、
  契约与记录格式已同步（见上表第 17–20 项），开工记录见 [DESIGN.md](DESIGN.md)。
- 段 2（并行调度、结果合并、父子授权与预算继承、取消传播、共享资源隔离）**已交付**：
  产品代码已改、回归测试已补、契约与记录已同步（见上表第 21–24 项），
  开工记录见 [DESIGN.md](DESIGN.md) 第五、六节。
  段 0 干跑演练里唯一未观察到的复核点（并行合并冲突规则）现在有了产品实现，
  该门槛在正式批次按缺测记未知、不靠旧演练结果补记通过。
- 段 3（官方机制对比与迁移判断）**已收口**：所有者 2026-12-08 裁决对比对象 C ＝ OpenCode，
  调用方式与账号已指定（隔离配置下无人值守调用，路径已实测打通），开工记录见
  [DESIGN.md](DESIGN.md) 第七节，口径见[官方机制对比方案](OFFICIAL-MECHANISM-COMPARISON.md) 修订 1.1 第六节。
  C 侧七例已全部跑完、MAEF release 公开命令的本机真实调用记录已补齐、
  三方对比表与一页结论已出（[M3-THREE-WAY-COMPARISON.md](M3-THREE-WAY-COMPARISON.md)、
  [M3-MIGRATION-CONCLUSION.md](M3-MIGRATION-CONCLUSION.md)）。
  **两侧账号与计费入口不同**（A/B 侧 Token Plan START、C 侧 Token Plan GO）：这是所有者裁决的结果，
  与冻结协议的"同一目的地"存在口径差异，必须在每条记录与最终材料中披露，不得隐去。
- 段 3 的结论：**不迁移到官方 OpenCode**（没有证据说官方更好；官方无对等的授权撤销／预算上限／
  取消下传；本产品墙钟中位数约为官方的 4%～5%）、**并行当前默认不启用、机制与控制面保留**
  （收益未达冻结的 20% 门槛，但质量不降、花费 ≤ 1.0007 倍、42 个复核点全部观察到）、
  **MAEF 保留现状继续使用**。证据缺口逐条写在结论页第二节与对比表第五节。
- 内部对照 B 的产品接缝已落地：`execution_mode="serial"` 用**同一份计划**强制串行，
  满足冻结协议"强制串行必须是同一份计划的一个真实可切分支"这一条。
  它是段 3 的第一处产品代码改动（其余为评测侧），更正与边界见 [DESIGN.md](DESIGN.md) 末节。
- 段 3 开跑前另修好一处产品缺陷：**规划器原本拿不到已登记的合并规则名**，
  模型只能凭空发明一个，计划必然在准入处被拒而诊断又指不到具体步骤与字段。
  现在规则名进入规划器可见的输入 Schema 与提示（唯一事实源仍是 `MERGE_RULES`，
  `enum` 只是广告、不改运行时校验口径），诊断细到第几步的哪个字段。
  **判据、材料、冻结协议与案例集一律未动**；见 [DESIGN.md](DESIGN.md) 末节与
  [规划契约](../../../contracts/planning.md) v13。
- 前置已全部满足：段 0–2 已交付并提交，官方对照的账号与调用方式已由所有者提供。
- 现状索引：M2 见 [../M2/M2-ACCEPTANCE.md](../M2/M2-ACCEPTANCE.md)；
  M2 教训见 [../M2/RETROSPECTIVE.md](../M2/RETROSPECTIVE.md)；
  M2 待裁决事项见 [../M2/P06-DECISIONS-PENDING.md](../M2/P06-DECISIONS-PENDING.md)。
