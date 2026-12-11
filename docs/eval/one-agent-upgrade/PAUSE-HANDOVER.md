# Token窗口暂停：One Agent接续记录

## 最新暂停快照：预算、独立语义评审与核验接续（2026-12-01）

用户最新明确要求“token快用完了，你可以做一下总结，先停止”。持续目标已调用update_goal设为**paused**；没有把暂停记成完成或技术阻塞。下方1039等为旧窗口历史，不是最新基线。当前无活跃测试/预览/浏览器，未提交、未部署、未访问生产数据或运行付费模型。

### 本窗口任务清单对应

| 开发包与目标 | 本窗口实际推进 | 证据与局限 |
|---|---|---|
| I03，G05/G03/G04/G08，W07/W08/W13 | Task模型费用/token跨进程原子预留与实际结算；原JSON兼容、未知用量/定价保留、小额不舍入成零；旧子图工作/收尾收口且继承业务父Task；内置SDK不隐藏重试 | BUDGET-DESIGN/RESULTS；最终预算全仓1081通过。无供应商账单对账、租户窗口原子计量或OS隔离担保 |
| I04，G06/G05/G04/G08，W09/W07/W10/W13 | 明确SemanticReview方法；实际完整输入/来源/逐项引文；有界持久ReviewJob/Attempt、明确补权、单次领取；跨Run同材料去重/复用；SemanticEvidenceRef、新Delivery/VerificationHead；API/两SDK/JS/UI | SEMANTIC-REVIEW-DESIGN/RESULTS；全仓1122通过。仅给定材料语义判断，不是联网真伪、代码行为或真实质量已验证；任务级自动配置尚未实施 |
| I06，G04/G05/G06/G08，W07/W08/W09/W10/W13 | 原授权处理后同Run/同Cycle接续、独立工作冲突快照/显式解除；新增verification_unavailable在同派生Run新known核验到达后纯状态接续，不强制重跑Run或增加版本 | REPAIR-RESUME-RESULTS及VERIFICATION-RESUME-DESIGN；最新新增6项通过，扩大关联回归被本次停止中断，需重跑 |
| I00/I01/I02/I05/I07及I08–I10 | 保留既有成果。schema仍11，新增领域对象复用records/requests；共享方法schema进入Task/Intake/Planner/交付。没有把未实施包标完成 | 真实效果基线、自动lookup、专业执行器/并行、长资料/知识成长及独立审核仍有缺口，见STATUS |

### 当前精确基线与验证状态

- HEAD `cd79955e1bf88e061e1ee6cf428a6cc8d537a487146a5a68c1d70f6a461a971c`；全部原有及本窗口修改/untracked保留，均未提交。仅看git diff会遗漏大量新增模块/测试/契约，审查须包含untracked。
- 规约DEV-ROOT1.4；TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2未变。具体新增领域契约见contracts/task-budget.md、semantic-review.md、automatic-verification v2、repair-cycles v3。
- 最新完整隔离离线 `.venv/Scripts/python.exe -m pytest -q -o faulthandler_timeout=60`：**1122 passed in 562.15s，exit0**（独立AP_HOME、AP_MAEF_OFFLINE=1、允许本机HTTP/测试进程）。该启动后仅后补历史Attempt引用的UI/专项测试；随后才实现新核验证据的Cycle接续，不能用1122覆盖后补业务差异。
- 后补 `.venv/Scripts/python.exe -m pytest tests/test_semantic_review_delivery.py -q`：**7 passed in 43.12s**，包含原未知Attempt依据不被后续通过替换。
- 后补 `.venv/Scripts/python.exe -m pytest tests/test_repair_verification_resume.py -q`：**6 passed in 27.43s**，包含unknown→同Run新核验→同轮verified、缺证据/改文件/改要求/破回执拒绝、known failed沿原次数继续、停止后重放不复活。
- 新Cycle业务差异之后的组合19项也通过（test_semantic_review_models/test_semantic_review_delivery，12.55秒）。文档检查器及JS语法此前通过；本次暂停保存后再核对入口。
- 正在扩大的命令 `pytest tests/test_repair_verification_resume.py tests/test_repair_resume.py tests/test_repair_cycles.py tests/test_repair_inflight.py tests/test_semantic_review_delivery.py -q -o faulthandler_timeout=45` 在用户停止时仍运行，会话55996已Ctrl+C结束、exit1，**没有最终通过报告，不能计通过或归为业务失败**。恢复后可重新执行，原进程已终止，不需要等待旧句柄。
- 浏览器：真实本机界面验证配置0/2→单次脚本评审1/2→实际产物/资料引文→独立交付→页面刷新持久；另Task正常dry仍unknown并可停止保留次数。脚本模型实际调用计数最终1。标签21关闭、预览76919停止；固定8884首次绑定失败没有运行，成功预览用系统端口57171，已关闭。没有生产/付费调用。历史Attempt引用修正后的浏览器交互未再验证，窄视口仍有整体横向滚动，不能声称全设备视觉通过。

### 恢复后的顺序与未定项

1. 完整读取根AGENTS/DEVELOPMENT，按清单重核相关现行修订，读取STATUS、本节及相应包记录，检查实际git状态，保留所有差异。
2. 先重跑上述已中止的修复关联命令，补当前最终全仓和必要UI证据；最新I06业务代码在tasks/repair.py `_known_verification_for_resume`、resume_cycle新增verification_unavailable分支，UI对应“按最新复验证据接续修复”。不是所有Resume原因都允许重启。
3. 设计并实施任务级显式自动评审配置：当前ReviewJob需要已结束Run和显式model/preauth，公开/run后可生成新核验，但worker尚不会因任务有semantic_review方法而自行挑模型/创建付费Job。配置/次数/跨材料及跨Run预算/停止传播须先定义，不能把讨论中设想的默认参数当批准或代码现状；仍用既有授权/Task预算和原有修复上限，不新增暗中付费。
4. 当前同材料Job固定model/preauth/dry，不能简单换新ID重刷failed；后续应明确如何允许离线演练转真实评审，而不以新Run/dry标记绕过确定失败或次数限制。这里是待设计的用户路径，不是已实现功能。
5. 继续I04真实代码行为/外部来源查证、I07专业执行器、I08并行、I09长资料与I10知识成长，保留M1/M2未验收；真实模型评测预算和独立复核仍未执行。需要用户决定的实质事项记录后跳过关联操作，不因此停止无依赖工作；普通已授权实现不重新逐包请批。

当前没有待用户决定事项。下次用户明确恢复后撤销本次暂停；没有该指令前不继续编码、自动模型调用或后台推进。

---

## 当前最新暂停快照（本窗口收尾，2026-12-01）

用户因token将尽明确要求中断并总结，并另要给OpenCode一段只读熟悉现状的简短prompt。现停止新增开发，最新完整回归已收取：**1039 passed in 297.31s，exit0**。本节替代下面旧窗口的当前状态/下一步；不是整体完成或技术阻塞。

### 任务清单对应与本窗口实质进展

| 开发包 / G / W | 当前状态与本窗口变化 | 未完成 |
|---|---|---|
| I00 / 全G / W00/W14 | 规约、版本检查、契约索引和12项协议延续 | 真实目标效果基线、独立复核 |
| I01 / G04/G06/G08 / W02 | 领域持久层延续；周期复用records，schema11不增表；Job/尝试、Run/配置/周期关联各同事务，快照验证 | 后续完整领域约束及更多迁移/回退场景 |
| I02 / G01/G05/G08 / W01/W02/W13 | 上个窗口已收尾自然语言Session/Attempt与澄清确认，此窗口保留 | 自动查证、真实理解质量、失败/多设备UI |
| I03 / G03/G04/G05 / W04/W05/W07/W08 | 已有权限/预算/回执/路径保护；本窗口补模型结算必须SETTLED/succeeded，否则不发布提案/后续业务 | 原子并发费用预留、未知外部效果对账、长调用/超时、更多能力与OS隔离 |
| I04 / G06/G08 / W09/W13 | **自动按任务预定方法核验**已实现，生成真实Delivery/持久AutomaticVerification；未知仍未知；只读API/两SDK/UI | 语义/代码行为/研究事实核验、三类真实任务效果 |
| I05 / G02/G03/G04 / W03/W04/W06/W10 | **失败证据修复规划**已实现，模型收到真实失败/旧计划，RepairBasis记录原因假设/策略变化，领域拒绝无依据/相同内容/无关文件修复，旧指纹兼容 | 通用资源约束、专业能力、真实规划效果及完整重规划 |
| I06 / G04/G08（新含G02/G05/G06） / W03/W07/W08/W09/W10/W13 | **持久有界自动修复周期**已实现：明确固定模型/授权，原工具授权继承，默认两轮跨Run不清零，真实新进程worker持续推进、未知模型结果不重发、API/两SDK/UI与停止 | 只覆盖现有原生文件能力；人工处理后的周期接续、独立未完成工作冲突分类、更多故障组合/无进展评估；外部对账/补偿、legacy/官方安全恢复 |
| I07 / G03/G04 / W05 | 官方create_agent候选延续，共享模型结算保护已回归 | 默认迁移、专业能力/模型步骤、安全恢复、真实收益 |
| I08 / G03/G04 / W06 | 尚未整体实施 | 有效并行、隔离/汇合/取消、收益 |
| I09 / G01/G08 / W11 | 当前版本事实供给延续 | 超长资料按需读取、证据回取、压缩保真 |
| I10 / G07/G03 / W12 | 尚未整体实施 | 知识候选、跨任务/反例验证、封装/发布/撤回 |

M1/M2未验收。真实付费模型三领域质量/成本评测、独立审核/OpenCode确认未执行。没有待用户决定的工程阻塞；预算未申请不能冒称真实效果已过。

### 权威证据及代码入口

1. I06/AUTO-VERIFY-DESIGN.md、AUTO-VERIFY-RESULTS.md；contracts/automatic-verification.md。verification/automatic.py、supervision.py、worker.py；关联69项、全仓1011项通过；真实进程在Delivery提交后退出/恢复不重复交付，API/SDK/UI通过/未知/刷新验证。
2. I06/REPAIR-DESIGN.md、REPAIR-PLANNING-RESULTS.md；contracts/repair-planning.md、planning v4、planning-jobs v2。planning.RepairBasis、repair_evidence.py、planner.py、planning_jobs.py、store.create_plan及UI；关联74/64项、全仓1024项通过。曾发现Windows换行导致相同写入误认内容变化，按原生write_text实际换行行为修正；历史夹具显式排除新字段，未放宽兼容断言。
3. I06/REPAIR-CYCLES-RESULTS.md、contracts/repair-cycles.md。tasks/repair.py、api_models.CreateRepairCycleRequest/RepairCycleActionRequest、service/api/两SDK/ap-client/task-workbench；config/budgets.yaml limits.task_repair.max_rounds=2。Store._create_run/_configure_run、planning_jobs._create_job是共享事务入口，保持原幂等/版本/未完成Run校验。execution/models.py结算确认保护。
4. 新tests/test_automatic_verification.py、test_repair_planning.py、test_repair_cycles.py。周期关联59 passed（35.89秒）；最终全仓独立AP_HOME、AP_MAEF_OFFLINE=1、`.venv/Scripts/python.exe -m pytest -q`，**1039 passed（297.31秒）**，之后未改产品代码。文档入口和JS语法已过。
5. 合成浏览器8881/8882已验证：自动交付、手动修复规划链、有界周期显式模型选择（空选择拒绝）/授权/1轮修复/30.50与两行复验/刷新保留；用户接受仍未代办。模型为脚本，仅证明工程行为。两个精确文本等待没匹配含子元素容器，后续AX确认实际结果，未误重发业务动作。所有服务/标签/测试已结束。

### 恢复后的精确下一步

先AGENTS→完整DEVELOPMENT及其现行源文档→STATUS→本节→I06/REPAIR-CYCLES-RESULTS，核对git实际（含untracked）。根清单仍DEV-ROOT1.4、TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2，HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，全部差异未提交。不要按旧“尚无repair.py”或“自动核验仅设计”重复开工。

优先审查并深化新周期的未覆盖风险：needs_decision后用户补授权/恢复原派生Run，如何有依据地回到周期；独立未完成Run或规划Job存在时，_create_job/_create_run的Conflict目前安全拒绝但可能持续保持原阶段，应转为明确可操作状态；撤销/在途取消/未知Action/任务变更与并发组合；更丰富进展判断、跨计划成果复用和稳定危险动作身份。先设计契约、再编码与反例，不重置原尝试上限或盲重发已领取模型。接着仍推进I02查证、I04代码/语义核验、I07专业能力、I08–I10及目标评测，不把文件范围周期当通用可信工作伙伴已完成。

没有未经批准真实付费调用或常驻部署。保留work/内三个合成预览脚本（automatic-preview.py、repair-preview.py及已有内容）；它们不是用户数据/产品启动脚本，不要自动运行或误发布。临时演练目录不必保留为续接依赖，可以重新建夹具。

OpenCode本次只读熟悉：从统一入口定位最新规范/本节，再核对真实代码/差异/证据；不要修改、提交、部署或启动真实模型。未来是否由其审核/接手另按用户明确指令，不把本次熟悉当交接开发授权。

---

## 以下为上一窗口历史快照（非当前接续点）

## 最新暂停快照（2026-12-01，第二次窗口收尾）

用户本次明确要求“总结目前进度，和任务清单对应，为后续窗口继续工作总结，然后停止”。本节替代下方旧窗口的当前状态和下一步；旧记录保留作历史。没有技术阻塞，也没有完成整个目标。仅整理交接，不继续编码。根规约版本与HEAD仍同下方记录，所有修改和untracked文件保留，未提交、未推送、未部署。

### 任务清单差量与实际状态

| 包 / 对应目标与工作包 | 本窗口结果 | 包级状态及剩余 |
|---|---|---|
| I00 / 全G，W00/W14 | 现行入口与文档检查延续 | 基础已实现，真实任务效果基线及独立评估未完成 |
| I01 / G04/G06/G08，W02 | schema10→11实际旧表夹具升级、旧幂等数据与快照兼容验证 | 基础已实现，后续领域实体仍按包深化 |
| I02 / G01/G05/G08，W01/W02/W13 | Session/Attempt自然语言入口收尾：修复脚本未被服务提供；缓存版本纳入新脚本；澄清→确认→规划→真实文件→检查→接受→刷新完整浏览器链路通过；跨轮预算/并发确认/旧版本兼容补反例 | 当前工程切片已实现并自测；自动查证、真实需求理解效果、失败/多设备UI未完成 |
| I03 / G03/G04/G05，W04/W05/W07/W08 | 沿用已实现执行/权限/回执与控制路径保护；I04公共验证入口保护拒绝明确返回403 | 部分实现；未知效果对账/补偿、并发费用预留、更多能力及OS隔离未完成 |
| I04 / G06/G08（本增量含G01），W09/W13（含W01/W02） | required_checks绑定不可变任务版本；预定路径/类型/列/预期不可事后弱化；旧幂等/交付兼容；独立评审缺失unknown且仅可带限制接受；只读预定方法UI；迟到接受响应保护 | 本切片已实现并自测；语义/代码行为验证与真实任务效果未完成，不能标整个I04完成 |
| I05 / G02/G03/G04，W03/W04/W06 | 延续目录/schema、方案、持久规划作业、串行/条件派发 | 部分实现；资源约束、更多能力、真实规划效果及自动重规划未完成 |
| I06 / G04/G08，W08/W10 | 延续有界监督和跨进程plan恢复；新增自动核验开工设计及契约 | 部分实现；**自动核验尚未编码**，自动修复/重规划、未知外部效果及更多执行器恢复未完成 |
| I07 / G03/G04，W05 | 延续官方create_agent候选、公共领域控制与显式选择 | 部分实现；默认迁移、专业能力/模型步骤、安全恢复、真实收益未完成 |
| I08 / G03/G04，W06 | 未整体实施 | 有效并行、隔离/汇合/取消及收益评测待做 |
| I09 / G01/G08，W11 | 已有当前版本事实供给延续 | 部分实现；超长资料按需读取、证据回取与压缩保真待做 |
| I10 / G07/G03，W12 | 未整体实施 | 知识候选、跨任务/反例检验、封装/发布/撤回待做 |

M1/M2未验收。开发自测、目标效果、独立复核分开；没有真实付费模型三领域质量/成本评测，没有OpenCode独立确认。

### 本窗口验证与代码定位

- I02入口/升级：关联28 passed（9.52秒），当时全仓974 passed（275.39秒）。记录：I02/INTAKE-SESSION-RESULTS.md、INTAKE-SESSION-UI-QA.md、HANDOVER.md。脚本提供与缓存修复在api.py、webui.py；测试test_intake_session_api.py、test_intake_sessions.py。
- I04：关联55 passed（15.64秒）；公共保护路径403补测后关联48 passed（32.17秒）。**最新完整离线全仓991 passed（294.72秒，exit0）**，隔离AP_HOME及AP_MAEF_OFFLINE=1。命令`.venv/Scripts/python.exe -m pytest -q`。记录I04/REQUIREMENTS-DESIGN.md、REQUIREMENTS-RESULTS.md、HANDOVER.md。
- 全仓启动后另改纯JS显示代次保护；node语法检查与真实延迟响应浏览器验证通过，991不作为该异步交互覆盖证明。实际接受已落库1条后，页面仍保持用户切回的列表。所有浏览器演练用合成资源；I04夹具的ended Run不冒充实际业务代码执行。
- 核心新定义：src/apcore/records.py、criteria.py；RevisionSpec/IntakeProposal.required_checks在tasks/models.py及intake.py，store.py保留空新字段旧指纹；verification/artifacts.py、delivery.py读取实际对象与强制匹配；static/task-workbench.js和intake-workbench.js展示。测试test_verification_requirements.py。契约verification-requirements.md、artifact-checks.md v2、delivery.md v2。
- IndependentReview只是明确待独立核验的方法类型，返回unknown，未实现模型评审器或代码测试执行器；不把成功声明、用户接受或执行ended当验证通过。

### 精确接续点：先自动核验，再有界修复

已写且实际存在：I06/AUTO-VERIFY-DESIGN.md及docs/contracts/automatic-verification.md，均属**编码前设计**。监督器目前对ended仍只给verify决定，worker未自动生成Delivery。不要误读为已实现或从头重做I02。

恢复后先读AGENTS→DEVELOPMENT及现行源文档，核对STATUS、实际git状态与上述设计；继续I06/I04：

1. 查证preauth的get_reservation实际字段/API、supervision.py、worker.py、verification/delivery.py、store.requests事务结构。上次只查到设计完成，尚未完成这轮源码细节核对。
2. 新建verification/automatic.py的唯一AutomaticVerification类型及服务。仅按当前Revision.required_checks读产物，前置检查当前版本、未取消、项目根、Action真实回执/摘要和已结算预留；不明动作先对账。固定内部幂等键复用Delivery，typed结果与事件写既有requests，schema11不变。纯读崩溃可安全重读，不重发模型或业务动作。
3. supervisor先重放原请求再对新ended观察核验；passed/failed/unknown/stale/blocked保持事实区别。worker不能因历史verify观察而永久跳过缺少的实际结果，不扩大现有自动执行范围或自动领取次数。
4. 加只读GET /v3/runs/{id}/automatic-verification、两SDK及JS/UI实际结果展示；未产生结果返回null，不把决定冒充验证。验证通过仍不自动替人接受。
5. 反例至少包括并发/重启不重复Delivery、无额外模型/工具调用、错误CSV failed、IndependentReview unknown、未知Action/预留/回执阻止、修订/取消/项目/私有路径保护。补真实worker链路、必要回归和证据。
6. 再进入证据驱动有界修复/重规划，以及全清单其余包；自动核验切片完成不是整体目标完成。重大目标/权限/验收变更再由用户决定，其他工程工作沿已有授权继续。

### 环境与授权

所有已知临时预览及验证标签页已停止/关闭，无运行中测试或用户接管；当前没有必须由用户决定的工程阻塞。合成临时目录无需作为续接依赖，可重建夹具。继续保留所有已修改和新增文件，尤其未跟踪src/apcore/tasks、execution、verification、docs及tests。未完成风险包括原子并发预算、长模型调用/超时与租约、宿主路径竞态及OS隔离；未批准真实付费模型评测、生产访问、外部业务写入或发布部署。

用户恢复时可仅说“继续”，按本节接续；暂停期间不继续编码或测试。

---

## 上一次窗口历史快照（以下不是当前接续点）

2026-12-01。用户明确要求总结进度、为下一token窗口保存接续，然后停止。本次为**按用户要求暂停**，不是全部完成，也不是遇到技术阻塞。暂停后不继续编码、评测或部署；用户恢复后沿用既有授权与范围，从下列未完成项继续。

## 1. 接手入口与不变量

完整读根AGENTS.md→DEVELOPMENT.md→现行清单及本次相关源文档，再读固定STATUS.md和本文件。DEV-ROOT1.4、TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2，本次未改变这些源修订。HEAD仍18d023310f1c204dd569a1d09828f6eb08b88a32；全部旧改动和新增文件未提交，不能只看git diff而遗漏untracked文件。

用户核心目标仍是个人/OPC可放心委托的伙伴：理解→评估/规划→组织能力→持续监督/恢复→人掌握权限→独立验证→修复→知识成长。MAST与Remote仅参考，不能代替目标。契约先于代码，所有实施对应G/S/W/I与实际证据。已授权本地编码、测试、文档及离线演练；不提交/推送/部署，不用生产数据，不做真实外部业务写入或未批准付费模型评测。阶段完成不是永久停止理由，本次仅用户明确暂停。

## 2. 与开发任务清单对应

以下均为真实进展，未将“已有代码”“自测通过”“目标验收”“独立复核”合并成完成。

| 包 / 工作包 | 主要目标 | 已具备 | 仍需推进 |
|---|---|---|---|
| I00 / W00、W14 | 全部G，证据基线 | 顶层规约与版本检查、契约索引、三类12项评测协议 | 真实任务效果基线、完整替代关系检查、独立评估 |
| I01 / W02 | G04/G06/G08 | Task/Revision/Run、事务事件、幂等、租户库、快照/备份；当前代码schema11 | 新实体持续深化及当前schema11完整回归/备份兼容核对 |
| I02 / W01、W02、W13 | G01/G05/G08 | 显式委托API/SDK、草案解释/保存/确认、来源/假设/非目标保真、确认项目绑定；公开Session/Attempt/澄清/API/两SDK/工作台已编码，部分离线验证 | **当前接续点**：新工作台浏览器完整链路与全仓回归未完成；自动lookup、完整Criterion和真实理解效果未验证 |
| I03 / W04、W05、W07、W08 | G03/G04/G05 | 租约/停止/Action、精确批准与回执网关、Legacy适配、文件/控制数据保护 | 未知外部效果对账、并发费用预留、更多执行能力及OS隔离 |
| I04 / W09、W13 | G06/G08 | 实际文本/CSV检查、Delivery/Acceptance分离、API/SDK/工作台及旧隔离浏览器证据 | 语义/代码业务行为验证、失败/多设备UI、三类真实任务效果 |
| I05 / W03、W04、W06 | G02/G03/G04 | 能力目录/schema、方案/输入绑定、持久规划作业、串行/条件真实派发、API/SDK/UI | 更强执行能力、真实方案效果、Job丢失结果对账、资源约束及重规划 |
| I06 / W08、W10 | G04/G08 | 持久步骤、plan-v1跨进程恢复、有界监督/worker、真实新进程接续测试、API/SDK/UI | 自动修复/重规划、外部未知效果查询/补偿、legacy与官方Run安全恢复、常驻服务验证 |
| I07 / W05 | G03/G04 | 实际langchain1.5.2 create_agent候选，复用领域控制；显式API/SDK选择；同任务产物与故障对照 | 专业能力/计划模型步骤接入、默认迁移与旧循环收敛、安全恢复、真实质量/成本收益 |
| I08 / W06 | G03/G04 | 仅前包依赖与基础控制 | 有效并行、写冲突隔离、结果汇合/取消传播及协作收益，未整体实现 |
| I09 / W11 | G01/G08 | 当前Revision原话/约束/来源/假设/非目标进入Planner/两执行器/工作台 | 超长材料按需读取、原证据回取、压缩保真和完整任务上下文供给 |
| I10 / W12 | G07/G03 | 未整体实施 | 候选经验、反例检验、Skill/工作流封装、发布/复用/撤回 |

M1/M2均未验收；不能因文件/数据演练贯通或测试数增加声称“可信工作伙伴已实现”。真实模型预算尚未申请，独立复核/OpenCode验证未执行；其他工程任务仍能推进，不属于当前阻塞。

## 3. 本窗口新增的四组实质进展

1. **I03文件权限边界**：execution/file_access.py由受信任配置保护所有运行私有目录/已知凭证/checkpoint及侧车，活安装目录禁止写；原生工具实际IO、派发前、独立Verifier共享规则，包含真实硬链接/Windows junction别名与备用数据流反例。新增20项，关联86 passed，全仓922 passed。详I03/CONTROL-PATHS.md和contracts/file-access.md。不是OS沙箱或宿主竞态保证。
2. **I07官方循环候选**：只新增langchain==1.5.2，不升级既有依赖；pyproject及锁同步、pip check通过。execution/langchain_agent.py使用公开middleware接既有模型/工具控制和检查点；CreateRunRequest.executor_version可选，默认旧行为不变。专项13项、关联60项、该增量全仓938 passed。详I07/DESIGN/RESULTS/HANDOVER。未迁移默认执行器，未开放官方Run自动恢复。
3. **I02/I09正式事实与项目衔接**：SourceRef唯一类型移到models、原intake导入兼容；Assumption必须明确low及reversible=true；Revision持久来源/假设/非目标，草案状态按gaps复核，Planner/两执行器/UI保真，补两SDK版本查询。确认可绑定本租户登记项目；注销后原请求重放不丢，执行仍拒绝不可用项目。详I02/FACTS-DESIGN、FACTS-RESULTS、contracts/task-facts.md、intake.md。
4. **I02自然语言Session/Attempt（正在收尾）**：设计/契约先行，schema11两表；每轮解释冻结参数、单次领取，跨澄清/确认保留reserved_task_id预算身份；真实旧草案问题索引+鉴权用户回答，回答生成可追溯SourceRef；取消迟到不发布，旧草案不确认，准备不建假Task或自动执行。API/两SDK/分页/JS/工作台已接。当前仍属**部分验证，不能当已交付**。

## 4. 验证基线及当前精确状态

- 最后一次完整全仓结果：事实/上下文/UI基线 **950 passed in 211.38s，exit0**。此后又增加SDK查询、项目确认、新Session/Attempt/schema11，不可声称950已覆盖最新全部代码。
- SDK事实查询等关联 **51 passed in 7.84s**；项目确认关联 **44 passed in 10.03s**；事务/SDK/项目/租约/恢复/监督 **66 passed in 21.28s**。
- 新Session/Attempt第一次预算测试失败是测试误取snapshot.cost_cny，实际结构是snapshot.spent.cost_cny；已修正。此后内部+API组 **24 passed in 5.74s**。
- **最新已完成关联回归：68 passed in 11.46s**，命令：`.venv/Scripts/python.exe -m pytest tests/test_intake_sessions.py tests/test_intake_session_api.py tests/test_task_api.py tests/test_task_store.py tests/test_task_facts.py tests/test_draft_project.py tests/test_sdk.py -q`。包含来源/预算、并发领取、取消迟到结果、保守崩溃不重发、分页/重启/HTTP/两SDK，但不能代替浏览器流程或全仓。
- `node --check`已检查intake-workbench.js/task-workbench.js；文档入口检查PASS。后续改变后按必要范围重验。
- 旧事实展示UI已完整验证：刷新后源事实不丢、script摘录只作textContent，预览8877已停止，标签关闭。
- **新自然语言UI仅打开8878首页，用户随即要求暂停，尚未点击任务页或完成梳理/澄清/确认**。不要把“服务已启动/页面已开”写为UI通过。

所有测试/预览均独立临时AP_HOME、合成资料与离线模型，无真实付费模型或外部业务写入。所有历史失败及修正如实记包内，未通过删除断言或放宽保护变绿。

## 5. 下一窗口优先顺序和具体入口

**先收尾I02当前切片，不重新开始前面已通过的开发包。**

1. 重读规约、STATUS、本文件、I02/INTAKE-SESSION-DESIGN.md、contracts/intake-sessions.md，并核对实际git状态。新代码集中：tasks/intake_sessions.py、intake.py、api_models.py、store.py（schema11及确认预留身份）、tasks/service.py、api.py、sdk/client.py、static/intake-workbench.js、task-workbench.js、console.html、ap-client.js；测试test_intake_sessions.py/test_intake_session_api.py。
2. 检查新UI真实流程：Task页选择临时项目及已有授权、离线演练保持勾选，原话→按授权梳理→演练ask→明确回答→再次梳理→审阅确认；确认只建Task，原话/回答来源/项目在刷新后保留。可再用已有离线规划/执行/独立检查链路验证衔接，明确占位不是业务理解质量。
3. 注意新UI快照/请求竞态：请求开始时固定参数与幂等键；切换记录时迟到响应不能覆盖新选择；取消后不发布；未选项目确认可保存但当前不能执行。必要时修复并补反例。当前代码已有generation/selectedId保护，但未浏览器实测。
4. 补必要边界/兼容检查：schema10→11副本升级/快照与未知高版本拒绝；公开解释模型默认null幂等、同键异参、项目约束、预算跨确认不清零、同一Session多次确认互斥。已有测试部分覆盖，先读实际测试再补遗漏，不写镜像测试或盲目重跑。
5. 最终跑全仓：独立临时AP_HOME、AP_MAEF_OFFLINE=1，`.venv/Scripts/python.exe -m pytest -q`；权限/链接/HTTP与子进程测试需按环境正常审查运行。记录真实结果并更新I02证据、STATUS及契约索引；当前新切片证据页尚需补完整RESULTS/UI-QA/HANDOVER。
6. 再继续自动资料查证、完整Criterion与业务/语义验证、监督修复、I07专业能力/模型计划步骤、I08并行、I09上下文、I10知识成长。真实质量评测/重大权限变化需记录并由用户决定，继续其他独立任务，不能自行放宽验收。

## 6. 环境收尾与遗留风险

所有已知预览服务及验证标签页均已关闭。最新8878服务器session82157已CtrlC停止，验证tab11已关闭；没有进行用户接管。临时预览数据位于系统临时目录oneagent-intake-ui-rtzds8ez，仅合成项目和演练授权，不是用户数据或交付物；无需依赖该目录恢复，可重新构建隔离夹具。当前无运行中的测试会话。

仍无OS级代码执行隔离、未知外部结果的完整对账/补偿、原子并发费用预留；模型超时/长调用租约问题仍需处理。官方候选及新理解流程未做真实模型收益评估。以上不是本次暂停原因，本次原因只有用户窗口安排。
