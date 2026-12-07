# 规划作业契约 v12（I05/I06公共接入）

可选repair_delivery_id固定到Job，服务器从原交付读取失败证据，不接受客户端自填检查正文。创建/派发/提案持久前复核，沿原单次模型调用与取消控制；普通旧请求指纹省略null新字段。具体定义见[修复规划](repair-planning.md)，旧作业JSON缺省null；schema11不变。

G02/G05/G08→S03/S07/S10→W03/W13；DEV-02/05/06/07/09，AC-L02/C01/O02/O08。schema9新增planning_jobs(job_id主键,task_id,data)。创建持久作业后才允许派发；缺省none保持一次模型派发，不以HTTP重试重新调用。v5仅显式one_correction可按[规划提案有界恢复](planning-proposal-recovery.md)持久推进至多一次纠正；旧Job缺字段仍none。

## 类型及不变量

CreatePlanningJobRequest：client_request_id非空≤200，expected_revision_id非空，preauth_id非空，model_key可空（首次创建时解析服务端缺省），dry为严格bool缺省false。唯一Pydantic定义生成OpenAPI与SDK。请求不包含租户、已批准或已完成字段。

PlanningTicket(job_id,task_id,revision_id)由服务生成，202仅说明作业已记录。PlanningJob另含model_key实际值、preauth_id引用、dry、status(running/proposed/unknown/canceled)、plan_id可空、detail程序原因、created_at UTC、finished_at可空。绑定关系及执行配置不可变；只有proposed附真实plan_id。unknown/canceled不伪造计划。终态不可覆盖，取消为幂等状态变更。

dispatch_claimed缺省false，run_job在独立事务中只允许一次false→true，事件为planning.dispatch_claimed；它是本地派发权领取，不能据此断定厂商已收到请求。进程在此后崩溃，重复run_job也只返回已有状态，不重调模型；保留已占用额度等待查询/人工处理。

创建：run scope；BEGIN IMMEDIATE读取Task当前Revision，同键同原请求先重放原票据，同键不同内容409；一个Task同时最多一个running规划作业，不同键并发也不能重复付费。模型必须真实注册；配置缺省值首次锁定，此后设置改变不影响旧请求重放。Job、planning.started事件和幂等票据同事务保存。模型派发使用共用AuthorizedModel、modelcall的停止/任务预算/限流入口，预算归Task，不因换作业重置。缺授权或错误输出保存unknown，不自动重试。

规划模型无工具权限。输入重建Revision和能力schema，输出按PlanProposal校验，再以planning:<job_id>作为稳定计划请求键保存。create_plan同事务复核Job仍running、绑定Task/Revision一致；取消或目标改变后的迟到输出不能发布新计划。Job关联的候选计划、Job proposed终态、事件与幂等记录在同一create_plan事务提交；发布要求Job已领取dispatch_claimed，Plan/Task/Revision匹配且未取消。提交后进程退出，Job仍可读取同plan_id，重复run_job不调用模型；事务内故障全部回滚。末尾finish对同一已发布计划幂等返回。旧版本遗留running仍禁止重调模型，本增量不声称已对账全部历史旧跨事务窗口；没有候选计划且外部调用未知时保持原安全暂停，不自动重试。

取消只停止后续本地发布，不能保证撤销在途厂商请求或免除已发生费用。已终态取消返回原状态。进程退出遗留running可显式取消后再发新作业；用户必须知道旧在途费用可能仍发生，旧结果不会覆盖新作业。

## 入口与界面

POST /v3/tasks/{id}/planning-jobs需run scope，202返回稳定PlanningTicket；首次在请求中同步执行一次规划，重放仅返回票据不派发。GET /v3/planning-jobs/{id}、GET /v3/tasks/{id}/planning-jobs需read，后者最多最近50条；GET实际Job状态是事实来源。POST /v3/planning-jobs/{id}/stop需run，返回幂等Job。跨租户404、输入/未知模型422、过期/并发冲突409、存储不可用503。

工作台明确发起规划，显示选项、风险、选择理由和步骤；选定当前Revision计划后通过原queue/execute入口执行。创建计划不自动执行，计划不授予权限，最终交付仍独立检查。模型规划未证明最优，未知成本不填零。失联后可查询保存的作业，不靠页面内存判成功。

dry仅用显式离线替身返回演练计划，标明占位报告与不证明业务目标；仍检查model.<key>有界授权。后续按该计划执行可能实际读写已授权项目文件，UI必须明示。离线替身不得冒充真实效果评测，真实厂商调用只在用户明确选择且授权范围内发生；本次开发验证只运行dry/注入替身。

原子提交后调用方返回异常时，已提交proposed事实优先于迟到unknown错误，finish只读重放原Job；不重调模型、不覆盖已知计划。不同plan_id的矛盾成功结果仍冲突。

## v4：旧已提交计划窗口的按证据对账

reconcile_job(store,job_id)内部可信写操作，仅当前租户Store；不派发任何模型/工具，不重置预算。只对running且dispatch_claimed的Job查原稳定计划幂等记录create_plan:<task>/planning:<job>，严格校验请求Revision/规范提案、响应Plan和真实plans记录的完整内容及同Task/Revision（含表中归属列与JSON身份一致）。比较保留JSON类型差异，例如true不能等同数字1；不因Python相等判断而接受矛盾证据。全部匹配才事务完成原Job及一次planning.proposed事件，finished_at为本次对账时刻，不编造历史时间；原Plan不改。无记录保持running，矛盾记录Conflict，取消/未知/已完成不覆盖，不从最近计划或模型文字猜完成。

原POST创建请求同键重放在run scope/同租户/同请求验证后触发此零模型对账；票据仍原票据。内部重复run_job也可对账但永不重派已claimed调用；GET不产生写入。已修订Task仍可恢复原Job/原Revision的历史完成事实，不能用于当前版本排队或执行，原版本门禁保持。没有新增公开字段/表/SDK方法；历史事实与本次对账事件分开，不把缺证据外部调用视为失败或未发生。

## v5：显式一次提案纠正

请求/Job新增proposal_recovery=none/one_correction，缺省none且旧指纹省略none。仅one_correction建立ProposalAttempt记录、最多两个已领取调用；不是危险未知动作重试。POST同键或advancePlanningJob可接续原持久阶段，GET仍纯读。完整状态、额度、隐私与错误契约以planning-proposal-recovery v3为唯一来源。原修复周期未传此字段，仍单次；不会隐式增加修复轮次。

## v6：共用恢复内核

规划与Intake通过领域Adapter使用同一proposal_runtime有限驱动；新ProposalAttempt envelope为schema2，兼容读取schema1规划记录，收到正文后的校验和Plan/Job原子发布不变。公开策略/端点/默认JSON与v5相同，不增加尝试或隐式迁移旧none任务；领域状态仍以原PlanningJob为准。

v7增量：已知无效响应的私有恢复诊断可给有限字段位置；公开Job/票据/次数/授权与冻结输入不变，不更新旧失败为成功，不重构旧ready的请求消息。具体定义见proposal-diagnostics与现行公共内核，工程验证不等于真实模型改进。


## 单次修复提案的持久响应增量（2026-12-03）

实际REPAIR1只有一次none修复规划，模型消费10229但提案被拒，旧单次路径未保存正文，只剩粗错误。此增量只影响今后repair_delivery_id非空的none规划Job，普通none规划/Intake不迁移。沿公共ProposalAttempt schema2和同一驱动，不另建记录/账本/重试器；none最多一条记录、最多一次调用，额外第二条视为损坏，invalid按原错误终结，不能准备纠正输入。one_correction及其两次上限不变。

修复none响应先保存received/unknown和实际正文摘要/计量，再走原完整验证与Plan+Job+Attempt原子发布。接纳失败保留私密正文及脱敏诊断，公开Job/请求字段/指纹与none advance409不变。收到并持久保存正文后内部reconcile可复验，不重复模型；claimed无响应不重发。旧none修复Job无Attempt则沿原已提交计划对账，旧unknown终态不会因新代码重开或补造正文。实际旧REPAIR1保持失败，无法补回旧供应商响应，不复跑。新证据限本租户库/整库备份，不进普通日志/API。

对应G02/G04/G08、W03/W08/W10、AC-L01/R01/E01；工程与实际模型效果分别记录。此次增量不是增加第二次纠正授权，也不是将单次提案成功等同交付通过。

v9普通none单次规划也通过既有有限提案驱动先保存真实响应/摘要和结构化诊断再接纳；只有1次调用，无隐式纠正。旧已领取但没有journal的历史窗口继续只查已提交计划，不补造响应、不重派。

单次新路径的本地发布异常先核对已提交事实；未提交仍保留received用于只读恢复，不因错误丢失响应或重新派发。旧已领取且无journal的历史内部run优先_committed_plan_evidence对账，再考虑当前输入；后续Task修订不能抹掉旧提交事实。旧历史不补造journal。


## v10：接续人的决定为未派发Job补授权

PlanningJob.authorization_decision_ids为服务器只读、追加且去重的父ContinuationResumeDecision引用，默认空省略，旧JSON/创建指纹不变。preauth_id只有在owned父等待明确决定、Job running但未claimed、没有任何已冻结ProposalAttempt时允许由_rebind_unclaimed_job同事务替换；该决定必须明确新planning_grant_ref并反向列出此Job ID，actor/UTC来自鉴权/服务器。固定模型、版本、请求键、Job ID和已用资格不变，原创建请求和父决定保留原/新授权的来源，不伪造尚未发生的调用。

有journal/claimed/unknown/canceled/已完成Job不按此helper重开或修改；已proposed旧Job继续引用实际旧grant，父当前新grant仅用于未来合法修复Job。实际规划派发核对父当前模型/授权、决定引用及Task累计资格；缺失/非法归属不能默认为零。原无父创建/查询/单次或显式纠正行为保持。该扩展不允许客户端直接改Job字段，不扩大模型或调用次数。


## v11：有界材料需求为独立结果

PlanningJob新增服务器context_snapshot_id/context_request_id（默认null省略），新增终态needs_context（有实际dispatch、完成UTC、唯一context_request_id且plan_id=null）。proposed仍必须有真实Plan，其他状态不得带Plan；context请求不能伪造可执行方案。普通显式on_demand根Job消费新包装协议，旧无父/fixed/repair仍原Plan协议；上下文引用由创建事务固定，调用方/模型不能提交。需求接纳与原ProposalAttempt/父Request归属同事务，不重复调用或重置次数。API/两SDK按唯一PlanningJob生成；旧客户端只在明确新协议请求时可能看到新终态。业务source/范围限制见planning-context v4。

## 原已收到规划响应的事实接纳（2026-12-05）

父enabled且active/needs_decision时，原PlanningJob仍running、原ProposalAttempt最后状态received且原输入/响应摘要、模型配置、TaskRevision、项目根、已读材料/失败依据及归属保持一致，原run/reconcile入口可仅本地接纳。父等待和授权过期/已结算预算不足本身不抹掉已收到事实；停止、关闭、改口、资料变化、未知/claimed无响应继续拒绝。接纳过程不准备/领取新Attempt、不调用模型/工具、不纠正无效响应、不重置计数。Plan/Job/原journal仍原子发布；on_demand的有效needs_context只登记请求，保持父等待原因和disposition，不实际读取。任何入库时再次核对父状态，防止读取后停止的竞争。

共享proposal_runtime以服务器内部observation_only模式复用原输入/接纳逻辑，默认关闭；不是客户端或模型可选权限。输入不一致/响应无效保持原received事实，不转成可重试错误。明确resume仍独立：原Job已proposed/needs_context后，解析后的当前父阻断已解除才恢复；未接纳received/claimed未知不借补权重发。
