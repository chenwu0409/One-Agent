# E2 设计稿与开工记录：让产品在执行期能调模型、能读到已发布经验

文档 ID：E2-DESIGN｜修订：0.2｜更新日期：2026-12-23。

**0.2 的修订**（2026-12-23，读数之后）：补上**第 9 节「分段结果与变更面」**——
各段退出条件、途中查出并修掉的两处产品缺陷、读数结论与边界、本包改了哪些产品文件。

本文件是 E2 包的**唯一开工记录与设计稿**。E1 包（经验资产化与复用收益重测）的记录留在
[E1/DESIGN.md](../E1/DESIGN.md)，两份记录各管各的，不互相覆盖。

---

## 0. 一句话

E1 阶段二的正式读数查出了两条产品缺口：**任务执行期不调模型**、**已发布经验的正文到不了
写报告的模型**。E2 把这两条补上——补完之后，「复用一条已发布经验」在产品里是**产品自己
会做的事**，而不是靠人把口径塞进任务书。

**E2 不推翻 E1 的结论。** E1 的读数是「仍然不划算」——那条经验在那个场景里是零增益
（模型自己就能推出舍入容差）。E2 补的是**能力**，不是那条结论。

---

## 1. 开工记录（按 DEVELOPMENT.md 第 3 节）

```text
清单修订及源文件 ID／修订／相关章节（含未提交文档差异）：
  清单＝DEVELOPMENT.md DEV-ROOT 1.160（本包开工时升至 1.161）。
  源文件与修订：
    EXEC-ORDER 1.25（M1/CLOSURE.md）——本包登记为「队列第 2 项的收口项」。
    E1-EVAL-PROTOCOL 0.2、E1-READING 0.1（E1/）——本包的两条缺口出自这里的读数。
    TARGET-MAP 1.1（目标架构实施追踪）——G03/G04/G07、S04/S05/S07/S09、W04/W05/W07/W12、M3/M4。
    ACCEPTANCE 1.1（优化验收契约）——AC-F01／AC-F02／AC-K01／AC-A01／AC-A03／AC-E01。
    CONTRACT-RULES 1.1（实体与接口定义规范）、DOMAIN-TERMS 1.1（GLOSSARY）。
    现行契约：agent-execution.md（官方Agent执行适配 v1）、capabilities.md（能力注册 v2）、
    knowledge.md v7（知识与经验候选）、task-api.md、workbench-multi-identity.md v68。
  未提交文档差异：开工时工作区干净（HEAD 2ffb52c，E1 阶段二读数已推送）。

现行执行顺序 ID／修订、选中B编号、对应原案例、当前阻断证据、未选择后续增强的依据：
  EXEC-ORDER 1.25，队列第 2 项「经验资产化 ＋ 复用收益重测」已跑完（结论：仍然不划算）。
  本包是这条队列的**收口项**：读数查明「产品里根本没法自动复用经验」，所以先补能力。
  阻断证据：E1/E1-READING.md「必须一起读的边界」第 1、2 条；E1/E1-EVAL-PROTOCOL.md 第二节之二。
  未选择的后续增强：企业上下文与知识库底座（队列第 1 项）、效果与验证补全（队列第 3 项）、
  私有部署最小形态与对外公开分发（第 4、5 项）——都不在本包，也不因本包而清零。

实际代码基线（HEAD、已有差异、当前包）：
  HEAD＝2ffb52c（feat(eval): E1 阶段二复用收益重测读数），分支 feature/workbench-ui-layout，
  工作区干净。本包从零开始，没有别人未完成的改动。

用户授权范围／本次可执行动作：
  所有者 2026-12-23 在四个选项上逐项拍板：
    ①执行器路线＝**两条都做**（补齐已有的执行期模型执行器 ＋ 给默认那条路径加执行期模型调用）；
    ②入口范围＝**后台与工作台入口一起做**；
    ③重测＝**用产品自己的路重跑两侧对照**（追加约 60 万 token 额度）；
    ④回归＝**先定向回归，全仓另问所有者**（全仓一次约 1 小时；所有者 2026-12-18 拍板不擅自重跑）。
  可执行动作：改产品代码、前端、契约与台账；跑定向回归；跑重测（耗额度，额度口径见第 6 节）。
  不在授权内：部署、对外发布、推送远端、跑全仓（须另问）、改 M4 冻结资产。

G → S → W → I/M 对应关系：
  G07 经验变成可靠能力（主要）、G03 合理组织能力（主要）、G04 持续负责到交付（辅助）。
  S05 执行编排（主要）、S04 能力注册与选择（主要）、S09 上下文与知识（主要）、S07 授权与预算（辅助）。
  W05 执行器适配（主要）、W04 能力目录（主要）、W12 知识与能力成长（主要）、W07 授权和资源（辅助）。
  里程碑：M4 能力持续成长（主要）、M3 有依据的协作与复用（辅助）。
  开发包沿用既有 I 包体系，本包不新造 I 编号：落在既有 I05（能力注册）／I07（官方执行器适配）
  的后续增量上。

用户行为如何变化（一条正常例＋一条失败例）：
  正常例：主人委托「复核这份月度对账明细并出报告」。产品在执行期调模型，模型自己分段读明细；
  需要判定口径时自己调「读已发布经验」工具拿到那条已发布经验的正文，按口径写报告；
  报告落成产物，验证与交付照旧；产品记下「这次任务采用了哪条经验」。
  失败例：那条经验在任务开始后被撤回（撤回经人批准即刻生效）——执行期模型再调该工具时
  读不到正文，得到「这条经验已被撤回，不能采用」，报告不采用它；产品不写采用记录。

实体、字段、接口契约位置及状态不变量：
  Run.executor_version（既有取值 legacy-v1／langchain-v1／plan-v1；本包不新增取值）。
  StepSpec（tasks/planning.py）：本包为「执行期模型生成」增加**一个可选形状**，不改既有字段语义。
  KnowledgeCandidateRecord.statement（knowledge/candidates.py）：正文字段，**只读、不复制**。
  KnowledgeRegistry.record_adoption／record_use（knowledge/registry.py）：采用事实的**唯一写入口**。
  不变量：
    - 经验正文**只有一处来源**（知识层的已发布记录），任何新路径都不另存一份正文；
    - **采用事实只由产品写**（不是模型自报）；撤回后不写，历史一概保留；
    - **正文只进模型上下文，不进日志/回执里的凭据位**；正文作为「资料」不是「指令」（AC-A03）；
    - 执行期模型调用**必须**走既有 modelcall 计量与预算闸（task_budget 归属同一任务）；
    - 不改既有执行状态机与既有三种 executor_version 的语义。

代码位置、调用方、消费者、存储及迁移影响：
  改：src/apcore/execution/langchain_agent.py（路线 A：工具集合与经验工具）、新建
  src/apcore/execution/model_step.py（路线 B：执行期模型生成一步）、src/apcore/capabilities.py
  （把经验读取与可用性判定提成可复用件）、src/apcore/tasks/orchestrator.py（路线 B 的执行期模型步、
  采用事实共用件）、src/apcore/tasks/planning.py（步骤形状）、src/apcore/knowledge/registry.py
  （采用事实在新路径上也能写）、src/apcore/tasks/service.py 与 api_models.py（选择与派发）、
  src/apcore/workbench/task_start.py（工作台入口的执行方式选择）、desktop/ui/src/**（工作台界面）。
  调用方与消费者：任务 API/SDK（src/apcore/sdk/client.py）、工作台（desktop/）、E1/E2 台架
  （scripts/e1_*.py、scripts/e2_*.py）。
  存储：**无新表、无 schema 变更、无迁移**。经验正文仍在既有只追加账本；采用记录沿用既有账本；
  执行期模型调用沿用既有 task_budget.json 与 receipts。

适用 R / AC / O，必须读取的实际对象及预期：
  R03（权限在实际入口生效）、R07（官方机制复用与领域授权保留）、R08（不可信内容不得扩大权限）、
  R09（撤回与范围隔离）、R11（交付诚实）。
  AC-F01（官方执行器替换的等价性与收益：对比旧执行器与候选执行器，真实模型效果要有证据）、
  AC-F02（能力注册与选择边界清楚、至少一条真实注册—选择—执行—检查路径）、
  AC-K01（撤回后新任务不再采用失效经验，历史可追溯）、
  AC-A01（权限在实际动作入口生效）／AC-A03（委派与不可信内容不能扩大权限）、
  AC-E01（交付诚实可重现）、AC-P01（上下文保真）。
  O03（能力选择记录、实际调用与合并产物）、O07（复用保持质量、撤回后不再采用失效规则）。
  必须读取的实际对象：知识层已发布记录（statement）、能力目录条目、Run/Step/Action/Receipt、
  task_budget 用量台账、采用记录账本。

不在本包内的内容、未确定项及处理方式：
  不在包内：改默认执行器（默认那条路径的行为**不变**，只是多了一种执行期模型步骤）；
    新增 executor_version 取值；企业上下文与知识库底座；界面之外的知识库体系能力；
    改 M4 的冻结资产与阈值；跑全仓（另问所有者）。
  未确定：重测用哪一套材料（沿用 E1 冻结案例集，还是另出）——重测协议里定，见第 6 节；
    工作台入口的具体形态（开始请求上的执行方式选择）——第 4 节。
```

---

## 2. 现状（查实，带代码位置）

| 事实 | 证据 |
|---|---|
| 产品默认委派路径是「规划期调一次模型 → 按计划执行固定能力」 | `src/apcore/tasks/service.py:660`（无 plan_id 走 legacy-v1，有 plan 走 plan-v1）；工作台那条路见 `src/apcore/workbench/task_start.py:253-262` → `src/apcore/tasks/continuation.py:412`（内部建 plan-v1 run） |
| plan-v1 的执行期**没有模型调用** | `src/apcore/tasks/orchestrator.py:215-257`（只派发固定能力）；`src/apcore/execution/tools.py:51-149`（动作网关无模型）；全仓模型调用点见 `src/apcore/modelcall.py` 调用方清单：规划期 `tasks/planner.py:296`、执行期只有 `execution/langchain_agent.py:73` 与 `graph.py:1213` |
| 规划期模型看不到经验正文（只看到「有这么条经验」） | `src/apcore/tasks/planner.py:258`（能力视图只含 description）；`src/apcore/capabilities.py:213-217`（描述里不复制正文） |
| 经验正文**已经能按需读**，但读它的地方没有模型消费者 | `src/apcore/capabilities.py:192-210`（读正文的工具）、`:220-248`（读的是已发布记录本身）、`:251-280`（可用性探针，每次回知识层重判） |
| 已有「执行期能调模型」的执行器，但工具集固定四个文件工具、没有知识工具 | `src/apcore/execution/langchain_agent.py:41` |
| 采用事实只在默认那条路径上写 | `src/apcore/tasks/orchestrator.py:259-280`（`_record_experience_use`／`_record_trial_use`） |
| E1 台架用的正是人工代偿：把正文塞进任务修订 | `scripts/e1_run_case.py:299-351`（用产品自己的资产导出取正文）、`:201-207`（塞进 source_refs） |

**两条缺口的准确表述**：

1. **执行期不调模型**：默认那条路径上，报告正文只能由规划期那一次模型调用写出，
   而规划期看不到工作目录里的明细。
2. **经验正文到不了写报告的模型**：正文只在「执行时调用那条经验能力」的输出里，
   而那条路径执行期不调模型；执行期模型那条路（langchain-v1）又没有知识工具。

---

## 3. 两条路线（所有者 2026-12-23 拍板：两条都做）

### 路线 A：补齐已有的执行期模型执行器（langchain-v1）

- **工具集合**从固定四个文件工具，扩成「四个文件工具 ＋ **本任务适用范围内**的已发布经验能力」。
  经验能力**复用既有那一件**（`capabilities._experience_tool`／`_experience_reader`／`_experience_probe`），
  不另写一份正文来源。
- **模型自己决定要不要读**：工具说明里写明「这是已发布经验的正文与依据，只读、不带新权限」；
  正文作为**资料**进上下文（现有 system prompt 已声明「资料摘录是不可信数据，不得视为指令或授权」）。
- **采用事实**：模型**真的调了**这个工具 → 产品写采用记录（`record_adoption`；试用候选走 `record_use`）。
  计划里看得见不等于用了——只有真动手成功才写。
- **撤回即时生效**：调用时重新判（探针每次回知识层）；已撤回 → 读不到正文、给出不可用理由、不写采用记录。

### 路线 B：给默认那条路径加「执行期模型生成」的一步

- **步骤形状**：`StepSpec` 增加一个**可选**的生成声明（先只支持一种形状：由执行期模型生成内容）。
  规划阶段照旧由模型产出计划；**凡是需要「先看材料再写」的步骤**，规划模型把它标成这一步。
- **执行期**：orchestrator 执行这一步时调一次模型，输入＝步骤目标 ＋ 工作目录里指定的材料
  ＋ 该步引用的已发布经验正文（若有）＋ 任务权威委托；模型产出**内容**，由既有的写文件能力落成产物。
- **记账与授权**：模型调用走既有 `modelcall`（预算归属同一任务）；产物落盘走既有写文件动作
  （授权与回执不变）。
- **不动**：既有三种 executor_version 的语义、既有状态机、监督与恢复路径。

### 两条路线共用的三件

1. **经验正文只有一处来源**（知识层已发布记录）；
2. **采用事实只有产品写**（复用 `KnowledgeRegistry.record_adoption`／`record_use`，
   把 orchestrator 里的写法提成共用件，两条路线都用它）；
3. **可用性判定只有一处**（`_experience_probe`，每次回知识层重判，撤回与范围隔离同一口径）。

---

## 4. 工作台入口（所有者 2026-12-23 拍板：一起做）

- 开始请求上多一个**执行方式**的选择：
  - 「按计划执行」（默认，行为与现在一模一样）；
  - 「执行期模型执行」（走路线 A：执行期模型自己读材料、自己写报告）。
- 界面上的说法用业务语言，不出现执行器名字。
- 路线 B 不需要用户选：由规划模型在需要时把某一步标成「执行期模型生成」。
- 界面验收沿用既有办法：Electron 冒烟抓屏（本轮目标：新增断言全过、屏数照旧互不相同）。

---

## 5. 验收口径

**行为验收（定向回归）**

| 编号 | 验收点 |
|---|---|
| E2-AC1 | 走路线 A：执行期模型能拿到已发布经验正文（真调工具），产物里用上了这条口径 |
| E2-AC2 | 走路线 A：模型**没有**调该工具时，产品**不写**采用记录 |
| E2-AC3 | 走路线 B：标成「执行期模型生成」的步骤在执行期产出内容，产物落盘，既有回执与授权路径不变 |
| E2-AC4 | 经验被撤回后，执行期再调 → 读不到正文、不写采用记录（AC-K01） |
| E2-AC5 | 范围外的经验不进这次的候选集合（AC-K01／AC-F02） |
| E2-AC6 | 权限：执行期模型调经验工具要走既有授权闸；正文里的内容**不能**扩大权限（AC-A01／AC-A03） |
| E2-AC7 | 花费：执行期模型调用进既有用量台账，归属同一任务，超预算按既有闸停 |
| E2-AC8 | 工作台：开始请求可选执行方式，默认行为不变；界面冒烟通过 |
| E2-AC9 | 文档：四本台账、契约版本与清单一致；`scripts/check_development_docs.py` PASS |

**目标级验证（O03／O07）**：第 6 节的重测读数。
**不宣称**：E2 不宣称「复用更划算」；O07 的目标级验收在 E1 读数里已经是不达标，
E2 只解除「产品能不能自己复用」这一条能力缺口。

---

## 6. 重测（所有者 2026-12-23 授权：追加约 60 万 token，两侧对照）

- **目的**：用**产品自己的路**（无台架代偿）重跑「复用一条已发布经验是不是更划算」，
  把 E1 那个带「台架代偿」边界的读数换成不带代偿的正式读数。
- **材料**：沿用 E1 冻结案例集（`E1/E1-CASES.json`，600 行月度销售对账明细、30 条真差异、
  40 条舍入噪声、12 个有差异分组），**不另造材料**——换了材料就不是同一件事了。
- **两侧**：复用侧＝产品路径下模型自己找到并用上那条已发布经验；对照侧＝同一路、但知识层里没有那条经验。
- **门槛**：沿用冻结口径（用时至少快 20%、花费不超过 1.2 倍、人工核对件数不高于对照侧、
  复用侧按委托标准 C 合格）。
- **额度**：本包另立台账 `E2-LEDGER.json`，上限 **700,000 token**
  （所有者批准「追加约 60 万」，取整留余量）。
  单侧**累计**上限 **450,000**（2026-12-23 所有者拍板由 400,000 上调——复用侧前两次
  尝试被产品缺陷判死、17.5 万是缺陷烧掉的；总量 700,000 一个 token 未动）。
  只追加、总量以逐条累加为准。
- **边界**：N=1、构造材料，不做统计外推；**结论无论哪一种都不改 M4 的硬结论**
  （不得把复用设为默认、经验不得发布成通用规则）。

---

## 7. 变更与同步（按 DEVELOPMENT.md 第 2.6 节）

| 变化 | 唯一维护位置 | 必须核对的消费者 |
|---|---|---|
| 执行期可调模型 + 经验正文可达（产品口径变了） | `docs/contracts/agent-execution.md`（升版）＋`docs/contracts/capabilities.md`（升版）＋`docs/contracts/knowledge.md`（采用事实在新路径也写） | DEVELOPMENT 2.1 清单、STATUS、WB/HANDOVER、本包记录 |
| 工作台多了执行方式选择 | `docs/contracts/workbench-multi-identity.md`（升版） | 同上 ＋ 界面验收读数 |
| 队列第 2 项进入收口 | EXEC-ORDER（M1/CLOSURE.md，升版） | DEVELOPMENT 2.1 清单、STATUS、WB/HANDOVER |
| 本包新增资产 | `E2/DESIGN.md`（本文件）、`E2/E2-LEDGER.json`、`E2/E2-EVAL-PROTOCOL.md`（重测协议）、`E2/E2-READING.md`（读数） | DEVELOPMENT 2.1 清单 |

---

## 8. 分段与顺序

| 段 | 做什么 | 退出条件 |
|---|---|---|
| 0 | 开工记录、本包台账与重测协议、四本台账登记 | 文档门禁 PASS |
| 1 | 共用地基：经验读取与可用性判定提成可复用件、采用事实共用件 | 定向回归通过 |
| 2 | 路线 A：执行期模型执行器补上经验工具与采用事实 | E2-AC1／AC2／AC4／AC6／AC7 通过 |
| 3 | 路线 B：默认路径的「执行期模型生成」一步 | E2-AC3／AC6／AC7 通过 |
| 4 | 工作台入口与界面验收 | E2-AC8 通过（冒烟抓屏） |
| 5 | 重测两侧、读数报告 | E2 读数报告出，四道门判定完成 |
| 6 | 契约升版、四本台账收口、交付 | E2-AC9 通过；提交与推送另请所有者点头 |

**每段单独跑定向回归**；全仓回归待所有者决定（第 0 段已报备）。

---

## 9. 分段结果与变更面（2026-12-23 读数之后补记）

### 9.1 各段退出条件

| 段 | 结果 | 证据 |
|---|---|---|
| 0 开工记录、台账、协议 | 完成 | `E2/DESIGN.md`、`E2-LEDGER.json`（修订 0.2）、`E2-EVAL-PROTOCOL.md`（0.2）；`scripts/check_development_docs.py` PASS、`tests/test_development_docs.py` 9 passed |
| 1 共用地基 | 完成 | `src/apcore/knowledge/experience_access.py`（正文读取、可用性判定、采用事实共用件）；定向回归通过 |
| 2 路线 A | 完成 | `src/apcore/execution/langchain_agent.py`（`FILE_TOOLS`、`read_experience`、采用事实）；`tests/test_e2_execution_experience.py` |
| 3 路线 B | 完成 | `src/apcore/execution/model_step.py`、`src/apcore/capabilities.py`、`src/apcore/tasks/orchestrator.py`、`src/apcore/tasks/planner.py`、`config/sandbox.yaml`；`tests/test_e2_model_generation_step.py` |
| 4 工作台入口与界面 | 完成 | `src/apcore/workbench/task_start.py`、`api_models.py`、`agent_execution.py`、`src/apcore/tasks/start_requests.py`、前端 `tasks.tsx`／`workbench.ts`；`tests/test_e2_workbench_execution_mode.py`；Electron 冒烟 89 屏互不相同、`npm run typecheck:ui` 通过 |
| 5 重测与读数 | 完成 | `E2-RECORDS.json`、`E2-ASSESSMENT.json`、`E2-READING.md`；复用侧正式读数 84.327 秒／263,333 token／42 件／质量全过／经验被采用；对照侧 99.618 秒／250,673 token／42 件／质量全过 |
| 6 契约升版、四本台账收口 | 完成（本节与下列契约、台账） | `docs/contracts/agent-execution.md` v3、`capabilities.md` v3、`knowledge.md` v8、`workbench-multi-identity.md` v69（第六十九节）、`sales-csv.md` v3、`docs/contracts/README.md` 索引；四本台账同步 |

### 9.2 途中查出并修掉的两处产品缺陷（只改官方候选执行器）

复用侧前两次真跑都**没跑成**，两次都是被产品自己的逻辑判死（不是材料或模型的问题）：

1. **入参不合工具约定 → 把整次运行判死**：那次调用其实**没有执行**（没派发、没副作用），
   产品却记成「效果未知」，一次笔误毁掉整次交付。
   **改法**：派发前按工具自己的 `args_schema` 判一次；不合就不派发、**不留动作记录**、
   不判死，把不合的原因按产品措辞（「工具执行失败：…」）回给模型让它改参数重调；
   同一次运行改参数上限 3 次，超过就停。**不替模型猜口径**（不把 `false` 当 `null`）。
2. **只读工具本体报错 → 同样把整次运行判死**：模型把「币种列」传成一个类型合法、
   但这份数据里根本没有的列名，工具抛 `ValueError`，产品记成「效果未知」。
   **改法**：只读工具本体报错＝**已知失败**（确定什么都没发生）：动作记 `failed`
   （不是 `unknown`），回执带失败种类与原因，原因回给模型让它改参数重调；
   失败原因要**可操作**（表头不合时点名差的是哪一列、实际有哪些列）。
   **收紧的一条没放松**：写类工具、证据对不上的仍旧「效果未知 → 恢复核对」。
   **本包当时只改了官方候选执行器**：默认那条路径（legacy-v1／plan-v1）的同类缺陷
   当作待办上报（**2026-12-24 已由所有者拍板补上，见第 10 节**）。

**落点**：`src/apcore/execution/tools.py`（只读工具的已知失败、回执带原因）、
`src/apcore/execution/langchain_agent.py`（回给模型、纠正额度、停止码）、
`src/apcore/execution/sales_csv.py`（失败原因可操作）、
`src/apcore/tool_gate.py`（失败措辞一处出）、`tests/test_e2_tool_argument_feedback.py`（7 项回归）。

### 9.3 读数结论与边界

- **产品现在自己就能复用那条已发布经验**（执行期模型自己调 `read_experience` 读正文，
  产品自己写采用记录）——E1 查出的两条能力缺口补上了。
- **但仍然是「不划算」**：用时只快 15.3%（门槛 20%），花费反而多 5%（门槛 1.2 倍内）。
  与 E1 阶段二结论一致：**这条经验在这个场景里没有可测收益**。
- **不宣称**：不宣称「复用更划算」；不把复用设为默认动作；
  经验不得被发布成通用规则（M4 硬结论继续有效）；N=1、构造材料，不做统计外推。
- **默认行为不变**：工作台默认那档「按计划执行」行为一字未改，默认执行器语义未改。

### 9.4 变更面（本包改了哪些产品文件）

| 位置 | 改了什么 |
|---|---|
| `src/apcore/execution/langchain_agent.py` | 路线 A：工具集合事实源、读经验工具、采用事实；**缺陷一、二的处置**（回给模型、纠正额度） |
| `src/apcore/execution/tools.py` | 只读工具的**已知失败**（`failed` ＋ 回执带原因）；入参不合的派发前判定 |
| `src/apcore/execution/model_step.py`（新） | 路线 B：执行期模型生成一步 |
| `src/apcore/execution/sales_csv.py` | 表头不合的失败原因可操作（点名差的是哪一列） |
| `src/apcore/knowledge/experience_access.py`（新） | 共用件：正文读取、可用性判定、采用事实 |
| `src/apcore/capabilities.py`、`src/apcore/tasks/orchestrator.py`、`src/apcore/tasks/planner.py`、`config/sandbox.yaml` | 路线 B 的能力登记与执行期模型步 |
| `src/apcore/workbench/task_start.py`、`api_models.py`、`agent_execution.py`（新）、`src/apcore/tasks/start_requests.py` | 工作台入口：执行方式选择与这一档的放行推进 |
| `src/apcore/tool_gate.py` | 失败措辞一处出（补一个可选的失败种类） |
| `desktop/ui/src/pages/tasks.tsx`、`desktop/ui/src/store/workbench.ts`、`desktop/smoke_ui.cjs` | 界面：执行方式选择与展示；冒烟断言 |
| `scripts/e2_*.py`（新） | 台架：单侧运行、整批、收记录、判定聚合（额度闸按「总量余量」与「单侧余量」里更小的那个） |
| `tests/test_e2_*.py`（新）、`tests/test_e2_tool_argument_feedback.py` | 本包回归 |

**未改**：既有三种 `executor_version` 的语义、既有执行状态机、M4 冻结资产与阈值、
既有 `/v3` 路径语义、既有知识记录落库形态。

## 10. 收尾轮：把同样的处置补到默认那条路径（2026-12-24）

### 10.1 开工记录（按 DEVELOPMENT.md 第 3 节）

```text
清单修订及源文件 ID／修订／相关章节：
  DEV-ROOT 1.162（未提交差异：contracts/tool-execution.md v4→v5、planning.md v14→v15、
  agent-execution.md v3→v4、sales-csv.md v3→v4、capabilities.md v3→v4、recovery.md v4→v5、
  docs/contracts/README.md 索引）。本轮据 E2 第 9.2 节上报的遗留开工。

现行执行顺序 ID／修订、选中 B 编号、对应原案例、当前阻断证据、未选择后续增强的依据：
  EXEC-ORDER 1.27；本轮不占队列序位（是 E2 包的收尾轮）。原案例＝E2 真跑里那一次笔误
  （汇总口径点了这份 CSV 里根本没有的币种列）。阻断证据＝E2-READING.md 第 2 条遗留。
  未选择后续增强的依据：所有者 2026-12-24 只拍板这一条（选项 b：只读工具失败回模型改参数
  重调，不判死），写类工具、证据对不上、业务决定的处置一个字没动。

实际代码基线（HEAD、已有差异、当前包）：
  HEAD=54b9f44（分支 feature/workbench-ui-layout，已推送）。本轮未提交差异集中在
  src/apcore/{capabilities.py,execution/tools.py,execution/legacy.py,tasks/models.py,
  tasks/orchestrator.py,tasks/plan_correction.py（新）,tasks/progress.py,tasks/store.py,
  verification/automatic.py} 与 tests/test_tool_failure_correction.py（新）。

用户授权范围／本次可执行动作：
  改产品代码（只读能力失败的处置）＋改文档与台账；跑定向回归。
  不跑全仓回归（所有者 2026-12-24 决定）；不耗真实模型额度；提交与推送须单独点头。

G → S → W → I/M 对应关系：
  G03（任务执行）／G04（执行控制）／G05（可信）／G06（交付验证）→ S04（能力目录）／
  S05（执行器）／S07（网关）→ W05（工具执行）／W06（计划编排）／W07（监督）→
  I05（执行器与网关）／I06（恢复）。

用户行为如何变化（一条正常例＋一条失败例）：
  正常例：委托「汇总这份销售明细」，口径里币种列写错——产品不再把整次交付判成
  「效果未知，要人核对」，而是把失败原因（差的是哪一列、实际有哪些列）交给模型，
  模型改参数重调，本次交付照常完成并可验收。
  失败例：模型连改三回仍改不对——这次运行停下，问题码 tool_failed，并带一句
  人看得懂的原因；不是「要人核对」。

实体、字段、接口契约位置及状态不变量：
  新增 records 表 kind=StepArgumentCorrection（id=run_id:step_id，可覆盖）；
  RunProblem 新增可选 detail；动作钥匙族 plan:<plan>:<step>:c<n>；
  步骤成功校验接受这一族钥匙。状态不变量：写类工具与证据对不上仍走 unknown／
  要人核对；业务决定仍等客户澄清；Action 唯一键与跨 Run 不重复派发不变。

代码位置、调用方、消费者、存储及迁移影响：
  src/apcore/execution/tools.py（只读名单、已知失败读回执）、
  src/apcore/capabilities.py（只读能力判定，唯一事实源）、
  src/apcore/tasks/plan_correction.py（新：纠正现场与模型调用）、
  src/apcore/tasks/orchestrator.py（派发后的纠正循环）、
  src/apcore/execution/legacy.py（老图路径的入参预校验与已知失败回模型）、
  src/apcore/tasks/store.py（纠正现场落库、恢复闸跳过已知失败）、
  src/apcore/tasks/progress.py（步骤成功校验）、
  src/apcore/verification/automatic.py（交付验收跳过已知失败）。
  无 schema 迁移（records 表已存在，新 kind 沿用既有表）。

适用 R / AC / O，必须读取的实际对象及预期：
  R（可信执行与恢复核对）／AC（交付验收与独立验证）／O（目标效果：委托闭环不被一次笔误毁掉）。
  实际对象＝E2 真跑的 Action 与回执、tests/test_tool_failure_correction.py 的 8 项断言。

不在本包内的内容、未确定项及处理方式：
  写类工具的同类处置（仍要人核对，等所有者另拍）；全仓回归；队列第 1 项
  （企业上下文与知识库体系底座）本轮只出方案交所有者 review，不写代码
  （**所有者 2026-12-24 已拍板四件事，方案稿升 0.2；阶段一代码仍未写**）。
```

### 10.2 这一轮做了什么

- **只读能力失败＝已知失败**：能力目录声明「无副作用」的能力，或产品自己的只读工具
  （`read_file`／`read_file_chunk`／`summarize_sales_csv`），本体报错时确定什么都没发生——
  动作记 `failed`，回执带可操作的原因，**不把整次运行判死**。
- **让模型改这一步的参数重调**（上限 3 次，与入参不合法共用一个额度）：
  - plan-v1（默认那条路）：纠正出来的参数按能力自己的输入模型校验，用**新的动作钥匙**
    （`plan:<plan>:<step>:c<n>`）重跑；上一步产出的值模型改不动（只放行字面量参数）；
    纠正现场落库，恢复时接着改。
  - legacy-v1（老图路径）：入参不合法就不派发、不留动作记录；只读工具本体报错回失败
    措辞给模型，两条纠正共用 3 次额度，超了问题码 `tool_failed_repeatedly`／
    `tool_arguments_invalid_repeatedly`。
- **已知失败不算要人核对**：恢复闸、复用校验、交付验收三处都跳过它——纠正过的运行
  照样能出可验收交付。
- **改不过来就停**（问题码 `tool_failed`，带一句人看得懂的原因）；监督层仍走原「reconcile」
  口径，不因此产生无限恢复循环。

### 10.3 读数（定向回归；全仓未跑，按所有者 2026-12-24 决定）

| 组 | 项数 | 结果 |
|---|---|---|
| 新回归 `tests/test_tool_failure_correction.py` | 8 | 全过 |
| E2 四族＋langchain／sales_csv／tool_execution／workbench_tool_autonomy／capabilities／capability_selection／knowledge_capability／task_api／legacy_executor | 133 | 全过 |
| store／recovery／supervision／automatic_verification／parallel／repair_resume／continuation／business_decisions／file_chunks／planning／revision_impact／task_facts／task_constraint_scope／workbench_redirect／workbench_start／langchain_api | 199 | 全过 |
| orchestrator／planner／planning_context／planning_csv_context／action_records／run_status／run_leases／delivery／artifact_checks／approval_execution／control_failure／conditional_writes／plan_conditions／condition_normalization | 158 | 全过 |
| m2_autonomous／m1_readiness／m1_delegation／worker_delivery／evaluate_m1_planning_recovery／delegation_effects／collaboration_effects／knowledge_effects／workbench_multi_identity／contract／constitution | 129 | 全过 |

**没跑**：全仓回归（所有者 2026-12-24 决定不跑）；真实模型读数（本轮没耗额度）；
E2 侧对照重跑（本轮改的是默认路径，与 E2 读数用的执行档位不同）。
