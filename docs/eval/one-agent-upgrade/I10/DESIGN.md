# I10 知识候选、验证与撤回：开工设计（2026-12-02）与阶段二实施记录（2026-12-16）

> **当前状态（2026-12-16 更新）**：本包的**原设计**（2026-12-02，仅设计）已在
> **阶段二**落地为代码：知识层从「只有验证与发布」补成**闭环**
> （提报 → 试用 → 验证 → 发布 → 撤回），界面上也有入口。
> 契约：`docs/contracts/knowledge.md` **v6**、
> `docs/contracts/knowledge-api.md` **v2**。
> 读数见同目录 `RESULTS.md`，接续证据见同目录 `HANDOVER.md`。

---

# 一、原设计（2026-12-02，仅设计；实施口径见下方第二节）

当前状态：依用户2026-12-02纠偏决定列为后续增强，暂缓实施；开始新开发先读[M1闭环优先清单](../M1/CLOSURE.md)，本设计不单独授予立即开工。

2026-12-02。源规约DEV-ROOT1.4、TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2版本未变；HEAD18d023310f1c204dd569a1d09828f6eb08b88a32、所有已有差异保留。已读取真实memory/promote、layers及三个模型调用入口；没有独立的knowledge目录、发布版本或跨Task验证实体。当前I09最终全仓仍运行，先设计不改变其代码基线。

G07/G03/G08（辅助G01/G05/G06）→S09/S04/S02/S07/S08/S10→W12/W04/W11/W09/W13→I10/M4；R03/R09/R10、DEV-03/04/05/06/07/10、AC-K01/T03/P01/A03/E01、O07/O08。用户持续实施授权包含既定知识成长方向内的本地代码与隔离测试；不授权生产知识发布、全局Prompt/L0更改、外部发送或真实付费实验。

## 问题与最小闭环

现有promote只从HumanMessage提取硬约束并追加L1，不是任务经验验证/能力发布。不能把一次成功、模型复述或用户一条局部要求自动变为其他任务的永久规则。本包采用模块化单体，新增knowledge领域记录，继续使用TaskStore schema11 records/requests/events和原Delivery证据，不重写四层记忆，不自动修改全局文件。

闭环建议：原Task实际验证交付→提出候选并固定来源/适用条件→另一个同项目Task明确选择试用→真实模型输入保留采用快照→新Task实际交付按原判据通过且人批准发布→后续Task可显式选择发布版本→反例/撤回后不再进入新模型/工具派发，原历史可追溯。发布仅表示有界复用建议，不是新授权或语义真理。

## 领域与边界（精确契约仍须先补齐）

KnowledgeCandidate内容为不可变版本：项目ID/工作根、标题、做法、适用条件/不适用条件、来源TaskRevision/Delivery/清单及实际证据、父版本可空。服务器ID、状态candidate/published/revoked、乐观version、UTC与actor；改内容新建版本，不覆盖发布过的版本。初期只同项目显式复用，不自动扩大为个人/全局知识。

KnowledgeUse固定目标TaskRevision、候选版本/内容摘要和明确选择理由，保存实际采用快照，不把模型一句“我参考了”当作采用证据。只允许任务模型入口从服务器加载当前有效的使用记录；来源资料和候选做法是可疑建议，当前委托/授权/原始材料优先。候选试用需显式绑定新Task；不能自动宣称适用于所有同项目任务。

KnowledgeValidation关联其他Task实际Use及其结束Run/Delivery，要求与来源Task不同，原验证方法完整且当前实际产物一致；不把简单“另一个Delivery通过”当作已经采用或证明因果收益。已采用快照、实际模型输入和交付结果分别记录。语义质量及投入收益仍按O07独立评估；工程控制测试不能代替真实效果。

发布需现有approve scope的明确决定；run scope仅提候选/申请试用，不自行批准发布。撤回及反例保留实际原因/证据，已发布版本不可就地修改。撤回后上下文查询过滤新使用；在途模型原消耗保留，后续工具入口复核所用版本有效，不能继续按已撤回经验执行副作用。不直接撤销已经发生的动作。

所有操作需task/project/tenant真实关系、幂等请求/expected_version、同事务状态与事件；GET不触发模型。没有真实后续采用和验证不得发布；删除不破坏历史证据；无模型可写status/approval字段。类型/schema/API/两SDK/工作台契约需在coding前按实体与接口规范定义，不直接用自由dict跨边界。

## 实际入口与需要先解决的接口

Planner当前propose_plan构造完整Revision payload；official Controls.wrap_model_call可用公开request.override加入当次建议并在计量前计入；legacy graph.make_nodes/build_graph需窄的可选任务上下文供给钩子，放在payload估算之前，缺省保持旧行为。三个入口共用knowledge.context类型/摘要，不在包装器invoke后偷偷加文本绕过预算。每次实际模型派发、返回后发布提案和工具派发前复核有效采用集合，撤回/目标变化转明确控制拒绝；不在压缩摘要中永久保留撤回建议。

不得因为“复用知识”绕过原模型/工具授权、Task预算、文件边界或Verifier。专业Skill/工作流可执行封装是后续独立增量；此包先有可撤回经验建议与真实采用证据，不把纯文本存储称为能力封装已完成。

## 先验验收

同项目两个真实隔离Task：来源通过→候选不自动生效→明确试用的模型输入含版本建议→另一个Task按原方法通过→approve发布→第三Task显式采用→反例撤回→第四Task/后续模型输入及工具派发均不使用旧版本；历史Use/Delivery仍可查看。负例包括同Task自证、未知/过期/变更产物、跨项目/租户、未approve发布、同键异参、旧expected_version、撤回期间在途模型及迟到工具、压缩/重启后错误建议复活。检查实际产物/模型输入/动作计数，不只断言记录字段。

实现/离线行为/真实效果/独立审核分别报告。目前仅设计，尚未定义最终实体字段/API，也未新增任何产品代码或执行真实知识发布。

---

# 二、阶段二实施记录（2026-12-16）：经验闭环

## 1. 开工记录（按 DEVELOPMENT.md 第 3 节）

```text
清单修订及源文件 ID／修订／相关章节（含未提交文档差异）：
  DEV-ROOT 1.123 → 1.124（本文件）；契约源 knowledge.md v5 → v6、knowledge-api.md v1 → v2；
  契约索引 docs/contracts/README.md 同步；STATUS.md、WB/HANDOVER.md 同步。
  相关章节：知识契约「来源接入」「验证语义」「发布语义」「撤回语义」「对外接口」；
  既有 v1–v5 的候选形状、状态流转、验证口径、发布口径与撤回口径一字未改。
  另：第一节（2026-12-02 的原设计）是本轮实施前的既有文档，本轮**保留原文**，
  在其上补实施记录；原设计的「先验验收」负例清单本轮逐条对应到回归用例。

现行执行顺序 ID／修订、选中 B 编号、对应原案例、当前阻断证据、未选择后续增强的依据：
  EXEC-ORDER 1.19（M1 闭环优先清单）未变。本包是所有者 2026-12-16 拍板的
  「下一阶段三件事」之第②件（另两件为阶段一受控选项目录 I11、阶段三评测对照 I00）。
  阻断证据：上一轮（I11）明说经验闭环不在那轮里；当时知识层只有
  「验证 → 发布 → 撤回」，中间缺一段——没有「提报」这个入口，也没有「拿它去试」这件事，
  所以一条经验从「有人想到」到「值得发布」之间是断的：没有真在别的任务上用过，
  验证读数也无从谈起。
  未选择后续增强的依据：评测集 12→20 条与「父 Agent 自己动手 vs 派子 Agent」对照另起包（I00），
  本包不夹带；阶段一的受控选项目录已在上一包落地。

实际代码基线（HEAD、已有差异、当前包）：
  HEAD 849213f（上一阶段提交，未推送未部署）；本包开始时工作区只有阶段一（I11）的未提交差异。
  基线事实：知识层有 propose_from_source（搬运入口）、evaluate（验证读数）、publish、revoke、
  record_adoption（已发布经验的引用记录）；**没有**面向人的提报入口、
  **没有**「未发布候选被指派给某个任务试用」的记录与目录登记、
  **没有**交付检查完成后自动补记验证读数的钩子。

用户授权范围／本次可执行动作：
  仅本地代码与文档改动；不部署、不推送、不做付费真实模型评测、不改 L0 宪法、不新增权限来源。
  所有者明定的通用原则：凡有固定选项集，由 LLM 去选，不让 LLM 临场自由组装
  ——本包据此把「这次试哪一条」交给模型在目录里选。
  客户不注册角色；One Agent 现场做当下最优决策并交客户审批；只读自动放行、写入／外发／付费要点头。

G → S → W → I/M 对应关系：
  G07（知识沉淀）／G05（交付可信）／G08（可核对）→ S02／S07／S10 → W03／W07／W13 → I10。
  （与第一节 2026-12-02 记录的 G07/G03/G08→S09/S04/S02/S07/S08/S10→W12/W04/W11/W09/W13→I10/M4 一致。）

用户行为如何变化（一条正常例＋一条失败例）：
  正常例：主人做完一个对账任务，满意，于是在「知识与经验」页点「提报一条经验」，
  选来源任务、写标题与做法、点提报（来源由产品按这个任务最近一次已做完的运行认定）；
  随后他把这条候选「安排试用」给下一个对账任务——那个任务的可选能力里就多出这条候选，
  模型在目录里选要不要照它做；做成了，交付检查通过，产品自动记一条通过读数，
  候选变成「已验证，未发布」；主人点「批准发布」并留档，它就成了能力目录里的正式经验。
  失败例：主人把候选安排试用给**它自己那个任务**（拿提出它的那批材料自己复问）——
  产品侧拒收，回执说清「试用必须发生在新任务上」；把候选指派给**范围外的项目**，
  同样拒收；撤回之后再安排试用，同样拒收（撤回即刻生效）。

实体、字段、接口契约位置及状态不变量：
  契约 knowledge.md v6（唯一口径源）；实现落在
  src/apcore/knowledge/trials.py（KnowledgeTrial／KnowledgeUse 两个只追加记录种类与拒绝类型）、
  src/apcore/knowledge/registry.py（register_trial／record_use／读数与追加 helpers）、
  src/apcore/knowledge/validations.py（record_validations_for_run：读数的自动来源）、
  src/apcore/knowledge/sources.py（latest_ended_run：来源留空时的兜底）、
  src/apcore/knowledge/workbench.py（提报与试用两个入口、两个读取视图）、
  src/apcore/knowledge/api_models.py（两个请求体）、
  src/apcore/capabilities.py（试用项登记进能力目录）、
  src/apcore/tasks/orchestrator.py（真的用上了 → 写采用事实）、
  src/apcore/tasks/planner.py 与 src/apcore/tasks/orchestrator.py（按任务建目录）、
  src/apcore/verification/automatic.py 与 src/apcore/tasks/service.py（交付检查后补记读数）。
  不变量：①提报与试用登记都要 `approve` 范围（模型与客户端触发不了）；
  ②范围由产品按来源任务所属项目算，调用方不能自己写；
  ③试用必须发生在新任务、范围必须覆盖目标任务；
  ④试用项只登记给被指派的那个任务；⑤建议原文随记录留快照；
  ⑥读数由产品按交付检查结果算，缺测记未知，不采信自评；
  ⑦撤回即刻生效，撤回之后不再有新的试用与新的目录登记。

代码位置、调用方、消费者、存储及迁移影响：
  调用方：工作台界面（desktop/main.cjs 路由 + desktop/ui 的知识页）、
  计划编排器与执行器（目录登记与采用事实）、交付检查与自动交付检查（读数补记）。
  消费者：主人（提报、安排试用、批准发布、撤回）、模型（目录里选试哪一条）。
  存储：任务库 records 表**新增三个 kinds**（KnowledgeTrial／KnowledgeUse／
  沿用既有 KnowledgeValidation），不改既有表结构、不加索引、不迁移既有数据。
  兼容：既有 `/v3/knowledge/*` 路径语义不动；既有 `/v3/capabilities` 精确集合断言因阶段一
  新增角色类条目而改写（补上六个角色 id），不是行为变更。

适用 R / AC / O，必须读取的实际对象及预期：
  R03／R09／R10；DEV-02（规划与执行分责）、DEV-03（实际证据决定验证）、DEV-05（幂等与修订）；
  AC-A03／P01／T03；O07／O08。
  实际读取对象：知识契约 v6、现有 knowledge 层实现、capabilities 目录登记与 planner/orchestrator 调用点。
  预期：闭环五段在产品里跑得通；读数是产品自己算的事实；撤回即刻生效。

不在本包内的内容、未确定项及处理方式：
  不含评测集扩到 20 条与「父 Agent 自己动手 vs 派子 Agent」对照（I00，另起包）。
  不含角色级 Agent 拆分（须先有双架构对照评测证明更优，沿用 M3 冻结门槛）。
  不含自动提炼经验（提报是人工动作，不新增自动提炼的授权面）。
  未确定项：真实模型在目录里「选哪一条试用」的选择质量——本轮不跑付费真实模型评测，
  读数由所有者统一跑。
```

## 2. 原设计与本轮实现的对应关系

原设计（第一节）提出的闭环是：「原 Task 实际验证交付 → 提出候选并固定来源/适用条件 →
另一个同项目 Task 明确选择试用 → 真实模型输入保留采用快照 → 新 Task 实际交付按原判据通过
且人批准发布 → 后续 Task 可显式选择发布版本 → 反例/撤回后不再进入新模型/工具派发，
原历史可追溯」。本轮实现与它的对应：

| 原设计 | 本轮实现 | 差异 |
|---|---|---|
| 提出候选并固定来源/适用条件 | `propose_candidate`（人工提报；来源指针必追得到已记录的事实；**来源留空时产品取最近一次已结束的运行**） | 补了「来源留空时怎么办」——界面不必让人翻运行号 |
| 固定适用条件 | 范围**由产品按来源任务所属项目算**（调用方不能自己写） | 原设计说「固定适用条件」，本轮把「谁来定」定死在产品侧 |
| 另一个同项目 Task 明确选择试用 | `register_trial`（人指派任务；**五道门**）＋ 试用项只进**那个任务**的目录；这次试哪一条由模型在目录里选 | 原设计要求显式绑定新 Task，本轮把「谁选」按所有者的通用原则交给模型 |
| 真实模型输入保留采用快照 | `KnowledgeTrial`／`KnowledgeUse` 各留一份建议原文与摘要 | 与原设计一致 |
| 新 Task 实际交付按原判据通过 | 读数由产品按交付检查结果算（`record_validations_for_run` 自动补记；缺测记未知） | 本轮把「谁来触发读数」定死了（交付检查有结论即补记） |
| 人批准发布 | 发布仍要 `approve` 范围 ＋ 人批准留档三要素 | 与原设计一致（本轮未改） |
| 反例/撤回后不再进入新模型/工具派发，原历史可追溯 | 撤回即刻生效；试用与采用事实只追加 | 与原设计一致（本轮未改） |

## 3. 这一轮设计的几条口径（为什么这么定）

1. **提报是人工动作**：入口要 `approve` 范围，模型与客户端的默认令牌触发不了。
   这不是新增「自动提炼经验」的授权面——它把既有「人工提报」这句话落到实处。
2. **范围由产品算**：调用方不能自己写范围。范围写错会让这条经验在别的任务里被误用，
   那是产品责任，不是调用方责任。
3. **来源留空时产品兜底**：界面不必让人去翻运行号——产品取该任务**最近一次已结束**的运行。
   没跑完的运行不是「已经记录的事实」，不当来源。
4. **试用是显式指派**：交给哪个任务由人指派，不由产品自己挑一条塞进去；
   但**这次试哪一条**由模型在目录里选（固定选项集，不许临场组装）。
5. **读数由产品自己算**：交付检查有结论之后由产品补记；缺测记未知，不冒充通过。
   补记失败**不掀掉交付结论**——交付成不成立与知识层的账是两件事。

## 4. 交付清单

| 落点 | 内容 |
|---|---|
| `src/apcore/knowledge/trials.py` | `KnowledgeTrial`／`KnowledgeUse` 两个只追加记录；`TrialRefused`／`UseRefused`；`statement_digest` |
| `src/apcore/knowledge/registry.py` | `register_trial`（五道门）、`record_use`（三道门）、`trials_for`／`trials_for_task`／`uses_for`／`uses_for_run`、追加与编号 helpers；`evaluate` 允许「已评估」再记读数 |
| `src/apcore/knowledge/validations.py` | `record_validations_for_run`：读数的自动来源（只补缺失的读数） |
| `src/apcore/knowledge/sources.py` | `latest_ended_run`：来源留空时的兜底 |
| `src/apcore/knowledge/workbench.py` | `propose_candidate`／`register_trial` 两个操作入口；`list_trials`／`list_uses` 两个读取视图 |
| `src/apcore/knowledge/api_models.py` | `ProposeCandidateRequest`／`RegisterTrialRequest` |
| `src/apcore/api.py` | 4 条新路由（提报、试用登记、试用读取、采用事实读取） |
| `src/apcore/capabilities.py` | 试用项登记（`_register_trial_capabilities`）、`default_registry(task_id=)` |
| `src/apcore/tasks/planner.py`／`orchestrator.py` | 按任务建目录；真的用上了 → 写采用事实 |
| `src/apcore/verification/automatic.py`／`tasks/service.py` | 交付检查有结论之后补记读数 |
| `desktop/main.cjs`／`desktop/ui` | 界面入口：提报表单、试用面板、试用记录 |
| `tests/test_knowledge_experience_loop.py` | 闭环回归（27 项） |

读数见同目录 `RESULTS.md`；接续证据见同目录 `HANDOVER.md`。
