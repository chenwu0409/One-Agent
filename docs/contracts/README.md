# 契约索引

入口规范：[实体与接口定义规范](../plans/One-Agent实体与接口定义规范.md)。本索引按实际开发增量登记；计划中的模块不标为已实现。

**开发工作台（Electron）的接入入口**：知识层对外接口的接入手册是
[知识层对外 API 契约 v1](knowledge-api.md)（逐字段说明、错误行为、在线 `/docs` 与
`/openapi.json`、离线快照 `knowledge-openapi.json` 三种查看方式）；
语义口径以[知识与经验候选 v5](knowledge.md)的"对外接口"一节为准；
多身份与归属的底座口径见[工作台与多身份（后台口径）v18](workbench-multi-identity.md)（第二包 Electron 窗口级验收 50 屏；客户安全启动与任务级决定两条写入口已按 v9 实现；对外正文裁剪口径见 v10 第十节；界面排版与模型选择口径见 v12 第十二节；模型选择也管任务执行见 v13 第十三节；界面口径升级见 v14 第十四节；工具自主权与可批入口见 v15 第十五节；对话口径（聊天不是任务、寒暄不汇报、【待批】有纪律）见 v16 第十六节；取数收敛（读回落盘正文、网页抽正文、查不到就如实说并停下、对话轮额度收窄、叫停不算失败）见 v17 第十七节；**状态文案按口径说话（聊天里说"已回复"不说"结果待核实"）见 v18 第十八节**）
（谁看得见什么、两种视图怎么裁、客户材料上传必须带什么）。

| 契约 | 定义／类型 | 实现 | 消费者／验证 | 目标 |
|---|---|---|---|---|
| 有界代码检查绑定v2（实施中） | [版本/方法/范围/父账本派生](check-dispatch.md)；verification/check_dispatch唯一类型 | 原Job/接续阶段/API/两SDK/JS已接入待验证；不新增检查引擎或预算 | M2-P03绑定/实际原检查器纵向待验 | G04/G05/G06/G08、W07/W08/W09/W10/W13 |
| 独立受限代码检查v6（实施中） | [profile/Job/授权/真实证据](isolated-code-checks.md)；code_check_contracts唯一method/ref类型 | 产品Job/runner/API/SDK/工作台及Verifier已实现；固定控制已通过，真实三代码案例待验 | B04-DESIGN；CODE-01/02/03未验收 | G03/G04/G05/G06/G08、W05/W07/W08/W09/W13/W14 |
| 单次结构化模型响应v4 | [响应格式/编号/授权保留](structured-model-output.md)；models.structured_model、AuthorizedModel.bind | Intake/Planner/Review公共bind接缝；严格JSON不降级 | test_structured_models、B05真实评测；部分真实结果仍unknown | G01/G02/G05/G06、W01/W03/W07/W09/W14 |
| 业务口径等待v1 | [字段/只读拒绝/监督/修订](business-decisions.md)；decision_contracts.BusinessDecision、RunProblem | 原网关、三执行器、监督、SDK及工作台 | test_business_decisions、原DATA-03控制；真实理解未测 | G01/G04/G05/G06/G08、W01/W02/W07/W08/W13/W14 |
| MAEF发行包查询v1 | [入口/身份/命令/环境/失败](maef-release.md)；adapters/maef/release唯一类型 | 原MaefClient→ProcessTransport，仅公开bin查询，真实写操作未开放 | test_maef_release、probe_maef_release及M1/B04证据；不是业务验收 | G03/G05/G06/G08、W05/W07/W09/W13/W14 |
| 有界销售CSV v2 | [明确口径/程序执行/独立源核对](sales-csv.md)；sales_contracts/criteria唯一类型 | execution/sales_csv、verification/sales_summary及原网关/执行器/交付 | test_sales_csv、M1/B03记录；真实理解未测 | G03/G05/G06/G08、W04/W05/W07/W09/W14 |
| 任务级自动评审v3 | [实体/累计调用/接口/停止](review-automation.md)；automation_models唯一类型 | automation控制器/worker/ReviewJob原子归属/API/两SDK/工作台，离线自测通过 | test_review_automation；I04设计与后续证据 | G04/G05/G06/G08、W07/W08/W09/W10/W13 |
| 版本绑定文本片段v1 | [范围/版本/结构化回执](file-chunks.md)；execution/file_chunks唯一类型 | 原生工具/能力目录/两执行器/计划结构化输出，共用授权及文件保护 | test_file_chunks/test_file_access、I09记录；真实理解效果未测 | G01/G03/G05/G08、W04/W05/W07/W11 |
| M1代表任务报告v3 | [原12案例/控制与目标分离](m1-readiness.md)；eval/task_readiness唯一类型 | scripts/evaluate_m1.py使用隔离项目和公开SDK | test_m1_readiness、M1/READINESS.json及RESULTS | G05/G06/G08、W14/W09/W13 |
| 任务模型预算v1 | [原子预留/实际结算/未知占用](task-budget.md)；budget.BudgetAmount/BudgetReservation | budget/modelcall/子图父预算身份、内置SDK无隐藏重试 | test_task_budget_reservations、I03/BUDGET-DESIGN及BUDGET-RESULTS；完整回归另记 | G05/G03/G04/G08、W07/W08/W13 |
| 有界修复周期v6 | [固定配置/轮次/人工接续/新核验事实](repair-cycles.md)；tasks/repair.py | records事务、共享Job/Run、worker/API/两SDK/UI；新核验接续 | test_repair_cycles/test_repair_resume/test_repair_verification_resume/test_single_repair_proposal_journal；I06证据 | G02/G04/G05/G06/G08、W03/W07/W08/W09/W10/W13 |
| 独立语义评审v4 | [给定材料/有界作业/证据](semantic-review.md)；semantic_models唯一类型 | 真实输入、Job/Attempt、review_evidence、API/两SDK/工作台；任务级自动配置已接通，最终全仓另记 | test_semantic_review_*、I04/SEMANTIC-REVIEW-RESULTS；真实质量未评测 | G06/G05/G04/G08、W09/W07/W10/W13 |
| 自动预定核验v4 | [核验结果与只读查询](automatic-verification.md)；AutomaticVerification/VerificationHead | supervisor/worker、Delivery与requests幂等结果；语义basis与最新索引 | API/两SDK/JS工作台、test_automatic_verification、test_semantic_review_delivery；I04/I06证据 | G04/G06/G08、W08/W09/W10/W13 |
| 任务预定检查v4 | [任务版本与方法承诺](verification-requirements.md)；criteria.py、RevisionSpec.required_checks | 完整定义核对、独立评审未知；语义Job/版本证据/来源约束已接通 | test_verification_requirements、test_semantic_review_*及工作台 | G01/G06/G08、W01/W02/W09/W13 |
| 委托解释会话v5 | [会话/尝试/澄清](intake-sessions.md)；tasks/intake_sessions.py | schema11、原预算身份、缺省单次/显式纠正、草案原子发布及两SDK/工作台 | tests/test_intake_sessions、test_intake_session_api；I02记录 | G01/G05/G08、W01/W02/W07/W11/W13 |
| 委托事实v1 | [来源与可撤回假设](task-facts.md)；tasks/models.py | I02/I09按契约增量实施 | 草案确认/Planner/两执行器及事实保真测试 | G01/G08、W01/W02/W11 |
| 官方Agent候选v1 | [执行适配](agent-execution.md)；execution/langchain_agent.py | 显式版本选择API/SDK、官方middleware循环 | 不改变默认路由/旧检查点；I07证据及两组测试 | G03/G04/G05/G06、W05/W07 |
| 文件边界v1 | [业务文件与控制路径](file-access.md)；execution/file_access.py | I03按契约增量实施 | 原生工具/网关/Verifier及反例，以I03证据为准 | G05/G08、W07 |
| 有界监督v3 | [真实信号与自动接续](supervision.md)；tasks/supervision.py | schema10、共享领取事务、worker模块 | API/SDK/工作台、test_supervision、I06证据 | G04/G05/G08、W08/W10/W13 |
| 修复规划v2 | [失败证据与策略差异](repair-planning.md)；RepairBasis/RepairEvidence | 原PlanningJob及create_plan领域核对 | test_repair_planning、工作台失败交付入口 | G02/G04/G06/G08、W03/W09/W10/W13 |
| 提案字段诊断v1 | [有限位置/脱敏/结构校验来源](proposal-diagnostics.md)；ProposalIssue/ProposalDiagnostic唯一类型在proposal_runtime.py | proposal_diagnostics仅从原解码器/类型生成，两个Adapter复用；旧粗诊断兼容 | test_proposal_diagnostics、两类恢复及M1完整场景 | G01/G02/G04/G05/G08、W01/W03/W07/W08/W10 |
| 提案恢复内核v6 | [两领域身份/输入版本/有界派发](proposal-recovery-runtime.md)；ProposalOwner/ProposalAttempt唯一类型 | planning/intake两个Adapter，共用领取/计量/响应/恢复，不复制循环 | test_planning_proposal_recovery、test_intake_proposal_recovery、test_m1_delegation_flow | G01/G02/G04/G05/G08、W01/W03/W07/W08/W10 |
| 规划提案恢复v4 | [显式次数/响应证据/并发及中断](planning-proposal-recovery.md)；tasks/proposal_runtime.py（唯一类型）/proposal_attempts.py（规划适配） | 原modelcall/授权/账本、Plan与Job原子发布；共享Intake有限驱动 | API/两SDK/工作台；test_planning_proposal_recovery | G02/G04/G05/G08、W03/W07/W08/W10/W13 |
| 规划作业v12 | [幂等规划公共入口](planning-jobs.md)；tasks/planning_jobs.py | create_job/run_job/stop_job、可选修复证据、schema11兼容 | API/SDK/工作台；test_planning_jobs、test_repair_planning、I05/UI-QA | G02/G05/G08、W03/W13 |
| 持久步骤与恢复v4 | [尝试、回执和接续](recovery.md) | progress.py、claim_recovery（含已配置queued补权）、continue_plan | 恢复API/SDK、test_recovery、I06/UI-QA | G04/G08、W08/W10 |
| 任务变更影响v1（实施中） | [影响/在途/后台查询](change-impact.md)；tasks/change_impact唯一类型 | revise原子记录及新版本门禁/API/两SDK | M2-P04本批待验证，不等于成果复用通过 | G01/G02/G04/G05/G08、W02/W03/W07/W08/W10/W13 |
| 规划与串行编排v11 | [计划、输入与方案](planning.md)；tasks/planning.py、planner.py | 计划/修复依据持久化；orchestrator.execute_plan；plan-v1 Run绑定 | API/SDK；test_planning、test_planner、test_repair_planning、test_orchestrator、test_task_api | G02/G03/G04、W03/W06/W10 |
| 并行分支与合并v1 | [车道/子作用域/合并规则与证据](parallel-execution.md)；tasks/parallel.py、tasks/merge.py | 分支车道并发、授权与预算同账、取消下传、共享资源按路径加锁、合并能力与证据落库 | tests/test_parallel_execution；M3段2记录 | G03/G06、W06 |
| 工具执行v4 | [授权预算与回执](tool-execution.md) | execution/tools.py；tasks/worker.py单动作适配 | tests/test_tool_execution.py、test_worker_delivery_path.py | G04/G05/G06、W05/W07/W08 |
| Delivery v3 | [交付及人的接受](delivery.md)；verification/delivery.py类型 | verification/delivery.py | tests/test_delivery.py、test_worker_delivery_path.py、test_verification_requirements | G06/G08、W09/W13 |
| Run控制v2 | [租约与运行接口](run-control.md)；tasks/models.RunLease | tasks/store.py；tasks/service.py；api.py | 两种SDK；tests/test_run_leases.py、test_task_api.py | G04/G05/G08、W07/W08 |
| Action记录v2 | [动作身份与回执](action-records.md)；tasks/models.Action | tasks/store.py、execution/tools.py | tests/test_action_records.py、test_recovery.py | G04/G05、W07/W08 |
| 产物检查v5 | [确定性检查契约](artifact-checks.md)；criteria.py唯一类型、verification/artifacts.py | capture/check，新语义方法无独立证据仍unknown | tests/test_artifact_checks.py、test_verification_requirements、test_semantic_review_input | G06、W09 |
| Intake v4 | [需求草案与澄清](intake.md)；tasks/intake.py的Pydantic模型 | tasks/intake.py interpret | 后续自然语言委托入口；tests/test_intake.py | G01/G05、W01 |
| Task API v3.0 | [HTTP及SDK契约](task-api.md)；src/apcore/tasks/api_models.py | tasks/service.py、api.py | LocalClient/ApcoreClient；tests/test_task_api.py | G01/G08、W01/W02/W13 |
| TaskStore v1 | [实体与内部接口](task-store.md)；src/apcore/tasks/models.py | src/apcore/tasks/store.py | 后续I02领域服务；tests/test_task_store.py | G04/G06/G08、W02 |
| 只读规划材料快照v6（实施中） | [披露/动作证据/版本输入](planning-context.md)；tasks/planning_context唯一快照类型 | 原动作网关读取→快照→PlanningAdapter，旧无快照协议兼容 | M2-P02首项已关联验证；CSV统计首项已关联验证，多轮/Intake/待编辑目标仍未完成 | G01/G02/G05/G08、W01/W03/W07/W08/W11 |
| 任务接续配置v20（实施中） | [归属/接口/派发门禁](task-continuation.md)；tasks/continuation_models唯一类型 | continuation/原PlanningAdapter/工具网关/公共API与SDK | M2首项查证/独立检查/原修复已离线验证，恢复/默认调度首项通过；深化查证/剩余恢复窗口/B/效果仍未完成；Web按M2-D02延期未验 | G04/G05/G06/G08、W02/W07/W08/W09/W10/W13 |
| M2效果测量v1 | [冻结样本/真人监督/配对比较](m2-effects.md)；eval/delegation_effects唯一类型 | 纯评估函数，不派发模型或修改产品状态 | M2协议及tests/test_delegation_effects；实际目标尚未评测 | G01/G02/G04/G05/G06/G08、W00/W14 |
| I00 文档一致性检查 | [I00 DESIGN](../eval/one-agent-upgrade/I00/DESIGN.md) 的 check(root) 输入输出及错误语义 | scripts/check_development_docs.py | 开发者／pytest；tests/test_development_docs.py | G08、W00 |
| I00 目标评测协议 v1 | [I00 DESIGN](../eval/one-agent-upgrade/I00/DESIGN.md)；[cases.json](../eval/one-agent-upgrade/I00/cases.json) | 原12项冻结协议；M1另有5个实际控制适配器，其余7项未执行 | [M1报告契约](m1-readiness.md)；控制结果不等于目标验收 | G01–G08、W14 |
| 知识与经验候选v5 | [四要素/状态流转/只追加/来源/隔离/验证/发布/撤回/采用/对外接口](knowledge.md)；knowledge/candidates唯一形状、knowledge/sources来源接入、knowledge/store只追加账本、knowledge/registry验证发布撤回、knowledge/workbench视图与可见性判定唯一入口 | src/apcore/knowledge/（M4段1–3）；落任务库records表新增kind（KnowledgeCandidate/KnowledgeValidation/KnowledgePublication/KnowledgeRevocation/KnowledgeAdoption），不改既有表结构；M4段5另加src/apcore/knowledge/workbench.py（视图形状／可见性判定／裁剪规则／发布与撤回入口）与knowledge/api_models.py，路由挂/api.py的/v3/knowledge/* | tests/test_knowledge_candidates、tests/test_knowledge_registry、tests/test_knowledge_revoke、tests/test_knowledge_workbench（13项）、tests/test_knowledge_api_contract；能力目录接入见下一行（M4段4已接入） | G07/G09、W12 |
| 知识层对外 API 契约v1（工作台接入手册） | [鉴权/通用约定/逐字段/错误行为/三种查看方式](knowledge-api.md)；只增不改，语义以知识契约v5为准 | 快照docs/contracts/knowledge-openapi.json（由scripts/export_knowledge_openapi.py从实现导出） | 回归tests/test_knowledge_api_contract核对文档与快照不漂移；消费方＝工作台（Electron）接入方，在线看本机服务的/docs与/openapi.json | G07/G05、W13 |
| 工作台与多身份（后台口径）v18（实施中） | [v1归属/裁剪/上传；v2身份边界；v3项目/会话/目录方向；v4–v18个人工作台API](workbench-multi-identity.md)；workbench/ownership.py唯一可见性判据 | 个人项目/会话/文件、任务来源/修订、交付核对及 Electron 页面已编码；客户安全启动（提出请求→放行→才产生规划作业）与任务级人的结论（落档→仍需一次显式启动）已按 v9 实现；对外正文裁剪（模型思考过程、产品通道标记）已按 v10 第十节实现；会话命名按 v11 实现；界面排版（菜单可收起、输入框固定底部）与模型选择按 v12 第十二节实现；**模型选择也管任务执行（钉在任务上、放行与执行都以它为准、仍受 preauth 覆盖约束）按 v13 第十三节实现**；界面口径升级（收起只收左栏、选项式提问、回复自动刷新、只看对外正文）按 v14 第十四节实现；**工具自主权（具名工具集 readonly_network／project、对话链路默认只读联网、"用户只授权不提供接口"硬约束）与可批入口（待批清单可看、有批准权限才可批）按 v15 第十五节实现**；**对话口径（对话轮不套任务完成口径、账本只是背景、寒暄就寒暄、【待批】只在真要人拍板时写）按 v16 第十六节实现**；**取数收敛（读回落盘正文 read_fetched、网页抽正文、查不到就如实说并停下、对话轮工具额度收窄至 8、叫停不再记成执行失败）按 v17 第十七节实现**；**状态文案按口径说话（状态码一套、人话两套：对话轮说"已回复／等你回话／没答完"，任务轮那套一个字未改）按 v18 第十八节实现** | 启动与结论回归tests/test_workbench_task_start.py 8项通过、客户安全HTTP面6项通过、契约回归5项通过；会话命名回归tests/test_workbench_conversation_naming.py、模型选择回归tests/test_workbench_model_selection.py 4项通过；**任务侧模型回归tests/test_workbench_task_model.py 7项通过**；**工具自主权回归tests/test_workbench_tool_autonomy.py 7项通过**；**对话口径回归tests/test_workbench_conversation_framing.py 11项通过**；**读回落盘/抽正文/叫停口径回归tests/test_workbench_fetch_readback.py 10项通过**；**状态文案口径回归tests/test_workbench_conversation_status_wording.py 8项通过**；快照workbench-openapi.json 32路径；Electron窗口级验收50屏/49张不同（含待批可批入口两屏）；真实模型端到端8屏/8张不同（对话回复页已取真实证据）；新增对外正文回归tests/test_workbench_message_projection.py 7项通过；**真实模型实测：hello→正常问候、天气→自查工具、追问→仍自查** | G05/G06/G08、W13/W14 |
| 能力注册v2 | [可用性三态/选择记录/经验类能力](capabilities.md)；capabilities.RegisteredCapability、CapabilityChoice、experience_capability_id唯一类型 | src/apcore/capabilities.py（登记分支与三态探针）、tasks/planner.py（按任务范围建目录）、tasks/orchestrator.py（动手前复核并写采用记录） | tests/test_capability_selection、tests/test_knowledge_capability（17项）；M4正式批次读数（M4-K04复用侧采用experience_K-CAND-04、K-CAND-04:a0001；K02撤回后不再入选） | G03/G07、W04/W12 |
| 持续集成流水线v1.3 | [阶段/判定口径/两个开关/谁触发/推送前门禁/远端审计/已知限制](ci-pipeline.md)；ci.config模式定义、ci.runner阶段接口为唯一结构 | ci/（六阶段：文档清单、密钥扫描、隐私扫描、静态扫描、回归测试、动态探针）、scripts/ci.py、ci/gate.py、scripts/gate.py、.github/workflows/ci.yml | 本机实跑：文档清单通过、密钥扫描0命中、静态扫描17处基线命中全部有理由、门禁组回归223项通过（含流水线自身11项与本地门禁15项回归）、动态探针7条全部符合期望；自托管运行器实跑（推main与提PR各一轮）同样六项全绿，且已验证门禁能挡住违规（故意放一个像密钥的字符串即变红，撤掉后重新变绿）；本地推送前门禁已实跑验证：违规内容推不出去（远端确认未收到），删文件仍挡（历史里还在），改写历史后放行；远端独立审计对真实远端克隆后扫描0命中；托管侧见契约第8节（私有库拿不到官方托管机器，改用仓库自登记的自托管机器跑；"必须通过检查才能合并"的规则在本账号不可用，结论需人工看）；托管侧已实跑验证一条命令带两个引用（main 与 pr/1）→ 两项各自跑完都六项全绿 | 不改变产品目标、契约与验收 |

| 桌面发行与版本纪律v1.0 | [版本号规则/贯穿物/版本握手/数据目录/打包/发布门槛/更新口径](desktop-release.md)；发行版本、数据格式版本、契约版本三字段为唯一判据 | 未实现（阶段一至三均未开工）；第1–4节的纪律先定死，避免装到用户机器后再补 | 所有者已定：主进程当后台看门人、最终目标对外发布、数据目录放`~/.one-agent` | 不改产品目标、对外接口契约与验收口径 |

Task/TaskRevision/Run 等在 I01 建立具体实体卡及类型定义后登记，不用本索引将设计标为现实。现有公共 HTTP 模型入口为 src/apcore/contract.py，与未来 v3 模型分开审查兼容。
