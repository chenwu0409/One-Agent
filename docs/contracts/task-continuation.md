# 任务接续配置 v20

G04/G05/G06/G08、W02/W07/W08/W09/W10/W13、I06/M2-P01，原方案0.3第6.1/6.5节；DEV01–10、AC-R01/R03/A01/A02/C01/C02/D05/E01。唯一类型tasks/continuation_models.py，API/OpenAPI从类型生成；实现tasks/continuation.py，消费者worker、service/HTTP/Local/remote/JS SDK。当前已接规划、只读参考首项、原串行执行、规则/语义/固定代码独立检查、原有界修复与恢复首项；深化查证、完整补权、最小UI、变更接续及效果仍待收口，未知不冒充通过。

## 实体/字段

TaskContinuation属于S06，records同租户持久。服务端生成continuation_id、task_id、revision_id、project_id、workspace、created_at/updated_at(UTC)、actor。固定绑定Task当前版本和注册项目，客户端不能给任意目录/身份。schema_version=1；version严格正整数，变化才增长。policy冻结：planning_model_key、planning_grant_ref、execution_grant_ref非空；allowed_capabilities为明确id@version，无通配；source_ids必须覆盖实际发模型的Revision全部来源（不能给模型未披露source）；read_paths/write_paths为明确相对文件列表、规范化/拒绝..绝对路径/冒号；dry严格bool；context上限1..2、规划派发1..3、检查派发1..20、修复0..2。预算归Task原账本，字段不产生额度，不创建授权。

enabled初始false；disposition=active/needs_decision/stopped/closed只表示接续是否推进，closed的delivery_recorded需真实Delivery，不表示用户接受。reason_code程序写；planning_job_id/run_id/delivery_id可空、仅程序填合法同任务对象引用。创建Job/Run与归属同事务，旧任务无配置不隐式迁移。归属不接管人工Job，不复制Run或Verification状态。lease_owner/lease_expires_at/token为排他领取/令牌，持久过期不证明模型/动作未发生；旧worker不能覆盖新领取/停止后的配置。保留记录不级联删除；授权引用/材料仅同租户可见，凭据不入字段。

创建同任务版本/dry唯一；同键同体返回原配置，同键异参409，新键同配置返回原对象，新键异配置409，不清预算/次数。创建不调用模型/工具、enabled=false；enable仅用户明确写操作，检查当前版本/项目/授权/预算/来源/能力及是否有不可接管的未完成工作。新的配置不获取Task新额度。

## 接口

POST /v3/tasks/{task_id}/continuations createTaskContinuation：CreateContinuationRequest(client_request_id≤200非空,expected_revision_id,policy)→201 TaskContinuation。
GET同任务列表 listTaskContinuations：read、返回最新50上限列表；GET /v3/continuations/{id} getTaskContinuation→200对象；纯查询不派发。
POST对象/enable enableTaskContinuation、/advance advanceTaskContinuation、/stop stopTaskContinuation：ContinuationCommand(client_request_id非空≤200,expected_version严格正整数)。enable/advance返回202，stop200。写run权限/read查询，主体取鉴权。请求不同操作键分别幂等，重放返回原快照、最新状态另GET。推进仅明确enabled/active且上下文有效；一次至多推进一个阶段，worker调用相同领域入口。领取和命令回执先存；断线重放不得再派发，下一独立推进仍定位原owned对象。

P01阶段resume曾未开放；现按v8–v10分步接入。配置未知/failed仍需按原因决策，不能用enable解锁needs_decision或重抽旧模型。原方案resume能力保留P03，不提供空实现或默认成功端点。当前阶段模型提案仅原none单次，max_plan_generations不等于允许现在反复调3次；任何格式纠错/新规划待P02共享内核扩展，未知不重抽。

鉴权401/403/对象不可见404；版本/归属/状态/幂等冲突409；输入422；控制/存储不可用503沿现有ServiceError。跨租户引用按原不可见处理。请求未知字段拒绝。并发推进一个有效lease，长模型/工具调用不持SQLite写事务；同Owner字符串也不能重入新领取。响应丢失查原命令快照再GET当前。

## 流程与执行门禁

创建/启用无模型调用；advance依次原子建立PlanningJob→调用原单次持久驱动→接纳计划范围并原子建立/配置Run→原监督器执行/继续→原核验器产生Delivery。每一步回读实际事实，执行结束不提前通过；failed/unknown保留原Delivery，P03未接通时明确needs_decision。闭环不替人Acceptance。

规划器收到原Revision/能力schema，source_ids必须覆盖所有实际来源。Plan能力必须在明确allow列表，文件path必须LiteralInput且在read/write范围，动态路径当前拒绝；实际动作入口也校验解析后的工具/path和执行grant，防止新入口/恢复绕过范围。只允许现有文件/片段/CSV摘要，不以registry枚举或文字推断任意工具授权。

停止先持久stopped/disabled，再停止owned规划/Run；实际PlanningAdapter在构造上下文/claim/接纳及工具网关预留前读取owner门禁，禁止从旧公共入口继续，模型已在途结果事实保留。不对整个Task泛化停止，不误杀无关人工Job。根变化、改口、撤销/预算耗尽阻止新派发；lease过期继续原Job/Run对账，已claimed未知不再次调用。已有未拥有的未完成Job/Run阻止自动接管，返回明确冲突/待决定。

兼容：新增records种类，schema11不变；无配置的原Job/Run不受新范围限制，新增门禁只查询真实owned引用。回退前停止配置/worker；旧代码不识别归属时不允许继续owned运行。测试需读真实文件/调用计数/授权账本/Delivery关联，不只检查状态。

P01累计规划门禁：初版单次Job以真实dispatch_claimed计一次，所有同Task接续配置的owned Job累计（未知也占）；上限取历次明确上限的最小值，新Revision/新键不能加资格。新模型先查注册，未知模型为422，不给隐式默认。后续一次纠正/修复扩展必须从实际ProposalAttempt计数而非只数Job，并沿Task原预算；当前未开放这些模式。

P02首项增量：context_paths默认空省略、只读披露≤2路径且与write_paths不重合；context_run_ids/context_snapshot_id为服务器实际归属。stop和原派发门禁覆盖上下文Run；详planning-context唯一契约。旧无上下文请求/响应省略默认字段，原规划协议保持。

无进展门禁：原Job推进后仍running且未claimed表示没有完成派发，立即planning_not_dispatched待决定；已claimed则planning_result_pending保留原请求；模型注册消失planning_model_unavailable。不能让lease_token增长被误当业务进展，不用换键重试未知。v2新增P02归属/披露字段及上述无进展定义，旧默认形状兼容。


## v3：明确配置的独立语义评审归属

ContinuationPolicy.review可空、默认省略；非空为唯一ReviewBinding(model_key非空、preauth_id非空、max_model_calls严格1..20且≤父max_check_dispatches)，表示用户明确授权此模型/此grant按当前版本原semantic_review方法评审给定材料。不是用规划grant隐式增加评审资格，不改变用户原判据。TaskContinuation.review_automation_id只读可空默认省略；ReviewAutomation.continuation_id服务器可空默认省略，既有独立配置/Job不被隐式接管。

父阶段从Revision读取全部semantic方法ID，复用原prepare/commit事务helper创建ReviewAutomation并在同事务保存父归属；同版本存在其他人工/不同父配置即冲突，不为了自治覆盖或偷偷复用。仍是原ReviewJob/Attempt/原判据与规则合并Delivery。父推进一次最多调用一次原advance_automation，原模块继续拥有次数/在途/未知与评审证据；父不写Verification。

_scope/admit_job/check_active复核父enabled/active、版本/根/真实归属和固定review配置；停止父时原事务helper停止owned配置及其Job，不停止人工Job；公共原评审入口不能绕过父停止。在途响应可存私有事实，不因此自动交付。父所有历史配置的max_check_dispatches取最小上限，已有owned ReviewAttempt按真实派发状态累计（未知占用、not_dispatched不占），换Revision/Job不重置；各ReviewAutomation本地上限也仍有效，Task预算不重置。

passed评审仍以原核验器当前实际Delivery决定是否收口；failed保留失败、转后续修复阶段；unknown/未知/无资格停止而不反复抽样。此首项尚不自动创建RepairCycle或代码检查派生授权，不把语义接通当P03完成；只支持原SemanticReview给定材料scope，额外PlanningContext快照不自动外发给不同评审模型或变成新的验收来源。


## v4：任务版本的执行归属

服务端enabled_at可空、默认省略；成功enable时记录第一次UTC，失败enable不占有原人工工作。旧记录以enabled或已持久lease_token>0证明曾启用，不伪造历史时间。已启用（包括后续停止/待决定/交付）的任务版本，不允许通过新规划Job、新Run、新ReviewAutomation或新RepairCycle逃出接续范围；应走本接续或新的明确修订。创建纯Plan提案/历史请求重放及只读查询不受此新建执行门禁影响。

唯一事务检查ownership.assert_revision_owner(conn,task,revision,continuation_id)。continuation_id仅内部可信调用传递，不新增客户端可写字段；原子创建时需父当前enabled/active、同任务版本。公共新建入口缺少归属则409，先历史幂等再检查新建，旧无接续的人工流程不变。Root/Context内部创建显式传递并原子绑定引用；不能只用请求键看起来像continuation就当已授权。

父enable/advance同时查未接管的活动ReviewAutomation/RepairCycle（含待决定），不能因其暂未创建Job/Run便忽略。发现冲突保留原人工配置及执行事实，阻止自动接管；禁用未启用的配置不妨碍原人工任务继续。此限制不授予新的部署/文件/模型权限，不改变Task预算。


## v5：自动修复的原周期归属

TaskContinuation.repair_cycle_id服务器可空/默认省略，RepairCycle.continuation_id服务器可空/默认省略。父只针对当前Run真实recorded/failed的Delivery且max_repair_rounds>0创建原周期；prepare/commit共享原领域校验，周期/父引用同事务。普通人工周期不接管；同Revision唯一周期与原次数历史保留。

owned周期的执行上限为父明确allowed_capabilities（仅当前已支持的文件/片段/固定CSV汇总），路径、grant、预算仍实际入口检查；无父周期保持原继承配置。max_rounds取服务器/父上限最小，不清计数。原prepare支持当前四个有版本回执的本地能力，不开放Shell/外部写。派生PlanningJob/Run内部新建携带continuation_id，owned_work从原Cycle.attempts派生归属，不复制另一份步骤/业务状态。

原PlanningAdapter/工具门禁、Task累计规划资格、资料快照供给覆盖周期派生Job/Run；任何derived Job新键不创造额外资格。父stop同事务停止owned周期、其在途/排队子对象和评审；Cycle原入口复核父状态。父按原失败证据→原RepairCycle→实际变化→同判据复验→新Delivery，旧失败/Acceptance不改。语义证据晚到只沿既有ReviewAutomation已知新核验恢复，不重开周期、不增加授权；其他needs_decision不得自动当已解决。

此增量不代表代码检查授权派生/全部人工恢复已完成；代码检查新材料仍需下一项受控绑定。测试须包含规则和语义真实文件错误修复、旧失败保留、最大轮次、父停止、派生路径/能力拒绝与无重复模型派发。


## v6：底层检查入口和未接管检查

ReviewJob创建/恢复/领取事务与实际模型preflight均复核任务版本执行归属：只允许真实owned ReviewAutomation的内部父引用；普通请求无归属不得在已启用版本另开检查，不因另给grant或请求键绕过停止/累计资格。CodeCheckJob同样在创建/领取/派发前复核；尚未定义自动代码检查父绑定时，managed版本直接派发拒绝而非默认授权。后续父绑定需沿原精确授权与本契约明确接入，不通过客户端传父ID。

父enable/advance读取独立ReviewJob（queued/running/unknown及reviewed但verdict未知）和CodeCheckJob（queued/running/unknown）；同当前版本且未真实归属父的未完成检查返回task_has_unowned_work，保留人工状态。known passed/failed/canceled事实不接管，历史同键回执先重放，已知终态读取不派发。无父任务原人工入口保持。字段/API形状无变化，schema11不变；此安全增量不代表P03代码检查自动绑定已完成。


## v7：自动代码检查的真实归属

policy.code_checks为唯一CheckDispatchBinding元组，默认空省略，criterion唯一、每绑定上限不超过父max_check_dispatches；创建/推进核对同Task/Revision/project和当前服务端scope及活动grant。服务器code_check_job_ids（默认空省略、最多20）只追加原CodeCheckJob引用；Job与父引用同事务，新Job私有authorization由程序收窄至实际manifest，公共continuation_id只读默认空省略。具体范围、预览API及共享父grant详check-dispatch唯一契约。

原检查驱动每次claim/preflight/取消回调重新核对真实owned Run和父/绑定/派发资格；父stop同事务停止owned检查，已完成事实保留。代码和语义检查资格共享Task累计门禁，代码未知保守占位；新键/Run/修复不重置。接续每次至多创建或运行一个原检查阶段，dry不执行隔离检查。独立检查失败/新材料复验后调用原Cycle已知Verification恢复接口，保留原失败/轮次/账本，不新建修复循环。尚缺绑定时明确code_check_binding_missing，不偷偷放宽授权；unknown需对账，不重派进程。

当前已接代码主链待关联验证；真实OS隔离/模型效果和最小UI另验，不能用合成检查回执宣布M2完成。


控制引用缺失/非法时不当作零使用或继续派发：累计门禁校验所有引用可达/唯一类型/同父同版本；推进遇到缺失owned工作给owned_work_unavailable待决定，其他控制事实无法查证给continuation_control_unavailable。保留引用/账本，不生成成功/新身份。明确的检查次数耗尽使用continuation_check_call_limit或bound_code_check_dispatch_limit，不能被笼统的待对账文案隐藏；未知异常内容仍不直接暴露。


## v8：显式人的恢复决定（首项实施）

ResumeContinuationRequest继承ContinuationCommand，新增decision_ref（非空≤200的人的决定引用），可选grants:ContinuationGrantChanges，其planning_grant_ref/execution_grant_ref/review_grant_ref及code_grants（唯一criterion_id→preauth_id）仅替换授权引用，不改原policy。唯一ContinuationResumeDecision由服务器产生decision_id/continuation_id/task_id/revision_id/from_version/actor/UTC及本次引用，追加到父resume_decisions（默认空省略），与恢复状态/幂等回执同事务。请求不能提交actor/decision_id/状态。TaskContinuation.effective_policy()从原冻结policy和明确决定派生当前授权；范围、模型、判据、次数上限不变，无新Task/预算。默认无决定的旧数据/响应保持。

POST /v3/continuations/{id}/resume，operation resumeTaskContinuation，run权限，202 TaskContinuation；HTTP/两SDK/JS同领域入口。仅needs_decision、expected_version当前、无有效父lease且原阻断经实际事实解除；记录明确鉴权主体，不由worker自造人的决定。scope当前、grant活动且scope匹配、Task预算允许并无未核对预留才可恢复；只更新可推进配置，不在resume调用里派发模型/工具。首次enable失败的配置在合法恢复时记录真实首次enabled_at。幂等同原_command，错误401/403/404/409/422/503同原规范。stopped/closed不可恢复，enable不能替代resume。

首项允许恢复外部可核实条件（原人工冲突已终结、同项目原根恢复、同来源原版本恢复、原注册模型恢复、原预算/控制记录已对账）。旧模型claimed无响应、未知代码/工具效果、次数耗尽、原失败需重新抽样均拒绝；有待决定子修复/评审时需其原合法恢复，不伪造active。新的授权引用首项仅允许任何owned上下文/规划/Run/检查/修复尚未建立之前；已有Job/Run补权仍须后续沿原Recovery/Automation/Proposal票据接通，不静默替换已冻结派发身份。此限制是分步实现状态，不删除原方案后续补权要求，不以首项宣称P03/M2完成。

正常例：原人工Run冲突→父启用等待→人工Run明确结束→用户decision_ref恢复→同父原worker完成；初始grant失效→明确新grant且尚无owned工作→记录决定并用新grant完成。失败例：阻断未解决仍409、原父停止后409、旧claimed未知即使提供新grant也409、试图提交更多次数/新路径422。恢复不清计数/证据/lease_token，不代用户Acceptance。


## v9：后台调度只通过父接续推进owned工作

worker的接续池是owned Run/RepairCycle/ReviewAutomation的唯一后台选择入口；旧三个独立池仅选择无接续归属的人工配置/运行。不得在一次父配置/等待之后，继续从旧池单独推进同一owned对象。父needs_decision时保持子运行/计数/已知原因，不靠失败重试消耗子监督次数；真正停止仍调用原owned停止helper，人工工作不误停。原公开领域入口的派发门禁继续执行，查询历史事实保持。

实际反例：默认limit25在父仅配置Run的周期便由旧池执行；源变更使父待决定后旧池又把queued子Run推进为recovering并消耗一次尝试。两项已复现，修复只改变后台选择，不新建状态机/预算/恢复循环。修复后恢复原来源并明确resume，应沿同父/Run完成剩余动作且不重读/重规划。


## v10：已有作业的规划/执行补权（实施中）

ContinuationResumeDecision新增只读rebound_planning_job_ids/authorized_run_ids，默认空省略，记录本次实际影响的原对象，不接受客户端指定。原policy仍冻结，当前授权统一从effective_policy取得。人的决定、原Job引用更新、原Run授权待接续状态及幂等回执同事务；恢复调用本身零模型/工具派发。

规划新grant可用于后续合法规划；既有running且dispatch_claimed=false且没有任何ProposalAttempt的owned Job，可由原S03事务helper更新preauth_id并追加authorization_decision_ids（默认空省略），引用本次明确决定。Job/Task/Revision/model/输入策略/请求键不变，原创建请求与父授权历史保留旧引用。任何claimed/已准备冻结调用/未知响应都不可据补权重开；已proposed的旧事实不改，新授权仅用于将来确需的修复规划。已用资格仍从原全部owned作业累计，引用缺失不计零。

执行补权以父明确决定为owned Run的当前授权来源；原ExecutionConfig与旧RecoveryTicket保留历史，无父任务继续原票据行为。父恢复复用原Run恢复资格检查及回执/文件版本核对；对queued不假称执行，对waiting_decision中的纯authorization_required/已知可恢复位置只记录recovery_ready，不创建虚假lease，真正worker后续沿原claim_recovery领取。停止/业务决定/未对账预留/未知动作/活running lease/文件或回执变更均拒绝，不能靠新grant绕过。原监督总尝试/无进展上限不清零。Context读取仅对已知queued/ended位置使用父有效授权，不重派未知读取。

后台只通过父推进；原公开claim/supervise/resume入口同样检查owned父活动状态，不能在父待决定时消耗子尝试或用另一grant绕过父当前授权。新的语义/代码grant可在该子配置/Job尚未建立时更换，已建立检查的补权和只接纳迟到回执仍按后续原领域票据实现，不提前记完成。完整M2恢复/效果仍未验收。


v10补充：resumed_repair_cycle_id为服务器可空引用，明确本次恢复允许继续的原修复执行等待；控制器仅在真实Run完成后调用原Cycle.resume，不改轮次或重开周期。恢复前按原任务owned Action的实际顺序合并回执，核对最后文件版本，避免跨Run覆盖导致误判或丢失已知变化。ended的显式纯事实复核仍允许，可能产生新的failed/unknown Delivery，不能用父closed禁掉重新发现错误，也不自动重启父/改写旧交付。


## v11：检查补权与原已保存结果

ContinuationResumeDecision新增服务器可空resumed_review_automation_id、默认空省略rebound_code_job_ids。人的同一CAS决定与原检查票据/未派发CodeJob重绑同事务，原冻结policy/JobID/输入/累计资格保留。Review使用原AutomationResumeTicket，并记录parent_decision_id（旧空省略）；effective_grant与父最新review绑定必须一致。明确failed与语义unknown不借补权重抽，任何claimed/unknown Attempt拒绝；排队CodeJob只有无派发/无预留/无响应才更新grant并追加authorization_decision_ids。已完成检查保留历史grant，不重写费用。

父needs_decision时可显式run原CodeJob以接纳原已落盘capture，零新进程；校验原归属/方法/runner/材料/回执/结算和清理。不把此事实观察等同恢复父、创建新交付或重新派发。停止/closed不发布新的确定证据，缺capture/未知清理仍未知；需对账后再明确resume。


## v12：结构化统计披露

policy.csv_context_criterion_ids默认空省略，明确选择当前CsvSalesSummary判据内的只读业务源/固定口径统计提供给Planner；方法/来源/权限与真实回执规则唯一见planning-context v3。context_paths和新字段合计最多2，不增加Task上下文轮次、模型资格或授权。旧无CSV请求保持原摘要身份。


## v13：最小Web消费者（历史实现，M2-D02后延期未验）

ContinuationWorkbench只消费原create/list/get/enable/resume/stop与既有Delivery接口。创建配置不派发，页面GET/定时刷新不调用advance，不在界面创建规划/运行/检查/修复对象。表单显式选择模型、已有授权、允许文件和可披露片段/统计；不自动生成grant或扩大范围。共享policy/CAS/幂等键、decision_ref及服务器actor保持原契约，前端没有一套完成/恢复算法。

active未领取显示等待后台推进，lease实际有效才显示处理；needs_decision明确原因/原事实，stopped说明在途待核对，closed只表示推进结束，是否通过读取具体Delivery。原policy和追加决定分开展示，不在客户端重造effective_policy或将停止/结束当passed。已有启用版本不提供重复手工新建运行/规划，内部context-read-v1不当业务交付。原无接续人工入口保持。浏览器退出不表示stop，不承诺安装了后台常驻服务。

源码消费者static/continuation-workbench.js、task-workbench.js、console.html、ap-client.js。状态字段仍唯一continuation_models/既有Delivery类型；没有新持久化/API/授权语义。界面验证需真实服务端/浏览器/实际产物，明确离线模型不计真实质量和真人用时。


## v14：客户端独立的后台契约与M2-D02范围

当前开发与验收范围以M-TWO-PLAN0.5第13节M2-D02（第13.1节：延期对象延长至 M4 之后、M2／M3／M4 须预留工作台 API 接口）为准：后台API/两SDK继续，Web工作台含最小入口/浏览器交互延期且终点延至 M4 完成后。v13消费者规则仍是未来接入约束，不是当前前置任务；已有Web代码不记验证通过，后续可由Electron消费同一接口。

API权威结构仍唯一continuation_models及各领域DTO/OpenAPI，HTTP/两SDK共用领域入口。create只保存disabled配置；enable/resume只在有效前置下记录授权决定和可领取状态；推进由原worker/受控advance承担；GET只读；stop保留在途事实。后台必须明确同版本归属、expected_version、幂等重放/异参冲突、真实鉴权主体/UTC、固定scope和累计资格，以及failed/unknown/closed/Verification/Acceptance的不同含义。配置/续期不得变成客户端默认权限或自动接受。

后台验收经真实HTTP/SDK→原worker→实际文件/检查/修复/交付及故障接续，不依赖DOM、网页或Electron进程。未来UI/IPC只能提交相同有界请求并消费服务事实，不能复制编排/授权/完成状态机。此版不新增公开字段、修改数据库或扩大授权，契约成熟状态与具体实现/证据保持分层。


## v15：后台动态查证归属

policy.context_strategy缺省fixed并省略，on_demand明确选择新规划决定协议。TaskContinuation.planning_job_ids（默认空，≤3）追加根规划历史、planning_job_id为当前根Job；context_request_ids（默认空，≤2）追加已接纳请求。服务器引用不可由Create/Resume请求伪造。owned_work/实际派发累计资格覆盖原全部Job，不用当前指针覆盖旧消耗。Root needs_context→原context-read→快照→下一Job由同一父advance负责；Web仍按M2-D02延期。唯一模型及协议详planning-context v4，原fixed字段/默认摘要兼容。

## 原已收到规划响应的事实接纳（2026-12-05）

父enabled且active/needs_decision时，原PlanningJob仍running、原ProposalAttempt最后状态received且原输入/响应摘要、模型配置、TaskRevision、项目根、已读材料/失败依据及归属保持一致，原run/reconcile入口可仅本地接纳。父等待和授权过期/已结算预算不足本身不抹掉已收到事实；停止、关闭、改口、资料变化、未知/claimed无响应继续拒绝。接纳过程不准备/领取新Attempt、不调用模型/工具、不纠正无效响应、不重置计数。Plan/Job/原journal仍原子发布；on_demand的有效needs_context只登记请求，保持父等待原因和disposition，不实际读取。任何入库时再次核对父状态，防止读取后停止的竞争。

共享proposal_runtime以服务器内部observation_only模式复用原输入/接纳逻辑，默认关闭；不是客户端或模型可选权限。输入不一致/响应无效保持原received事实，不转成可重试错误。明确resume仍独立：原Job已proposed/needs_context后，解析后的当前父阻断已解除才恢复；未接纳received/claimed未知不借补权重发。

## 已证明未启动代码进程的显式接续（2026-12-05）

CodeNonDispatchEvent为服务器证据：记录原Job version、preauth_id、dispatch_claimed、reservation_id、固定动作scope、input_manifest_digest、未派发原因及UTC，resumed_decision_id初null；CodeCheckJob.non_dispatch_events默认空省略，最多2条。只有原固定transport的RunnerUnavailable（定义保证未启动项目进程）或实际派发前授权/父控制拒绝分支能生成；未知Exception/无capture不能推断为未派发。已有原回执/结果/取消、输入或runner变化、原预留未被证明释放均不允许恢复。

父resume必须明确提供对应criterion的code_grants（可同原grant，但必须显式），并保持原项目/版本/方法/输入/Job ID；父决定和原子Job变更同事务。每Job仅允许一次此类接续；原未派发事件追加父决定引用保留，不覆盖原claim/预留/原因证据，新当前派发字段才回到queued。累计检查资格用当前claim或任一历史claim，避免回queued后清零；本次原资格继续使用，不新建Job。原释放预留保留在旧grant账本，后续实际执行经原网关重新预留/留capture/结算。没有明确决定、旧public run、worker轮询、换grant/请求键都不得自动重派；第二次未启动保留新事件但不能再恢复。真实启动过但结果未知保持unknown。

## 受保护的编辑前镜像（2026-12-05，实施中）

ContinuationPolicy.editable_context_paths默认空省略，最多2个唯一规范化项目UTF8文本路径，必须显式在read_paths及write_paths交集，不得与readonly context_paths重合/不能是CSV；与readonly和CSV披露合计最多2来源，必须允许read_file_chunk@v1。原readonly context_paths仍与写范围不相交，不把所有read_paths默认发给模型。原固定/动态读取及Action/Receipt/预算复用，ContextSource.editable服务器从policy派生，模型不可提供。

PlanningContextSnapshot.editable_paths默认空省略，只列该快照实际包含的已披露编辑来源；进入manifest摘要及模型context-v3协议。materials中的这些片段明确是历史编辑前镜像，不能当作写后当前原文。旧纯文本context-v1/CSV context-v2、旧摘要和write_file@v1公共schema/Plan参数身份保持。编辑此类路径的Plan必须有从0连续到EOF、相同full digest的已核实前镜像，且write_file.content为字面值；资料不足/未披露/未完整读取不得写。动态协议可请求后续范围，已有轮次/总规划上限不变，超出支持范围等待决定。

只读来源仍按当前原文件验证；可编辑前镜像验证原native读取回执/结算并叠加同父原owned已成功写Action的真实文件/结算事实，当前文件必须等于最新已证实自身写入，外部变化/未知不能忽略。自写不把原前镜像改成新内容、不覆写旧快照。修复仍消费原失败依据和prior_plan实际字面值内容，其版本由原RepairEvidence核对，不另建修复LLM循环。已知前镜像与当前原失败内容分别标清。

实际write_file受保护写调用由服务端从前镜像及最新自身写回执派生期待版本，经内部调用上下文绑定唯一native writer；不接受模型/HTTP自填digest解除保护。期待条件在本次Action派发前固定，不在Action已dispatched后把自身在途当旧未知读取；网关原lease/权限/预算/动作回执全部保留。真正写入在Windows限制并发写/删除共享的句柄内读全SHA、验证普通单链接文件、版本匹配后才截断/写入/flush；预检查不代替真实写处检查。没有同等保护的非Windows平台拒绝此受保护编辑，不回退无条件写。已明确版本冲突保存write_version_changed且零覆盖；中途写异常仍unknown。普通未配置editable_context_paths的旧调用不改变。

API/SDK从唯一policy/schema自动接入，无新模型可写的预期摘要字段。模型提案接纳前、执行前、真正native写处分别处理范围/事实/竞争；资料变化不能通过换Job/grant/请求键绕过。新的Revision仍由人授权并取得其实际前镜像；旧失败/交付不修改。验收必须实际文件竞争/停止/重启与原失败修复全链，不以只有sha字段或互斥锁存在声称保护已生效。

## v19：版本切换在途动作门禁

新版本enable/advance先查[变更影响](change-impact.md)实时旧Action；prior_revision_actions_unresolved进入needs_decision，不能因旧Run stopped或租约过期清除。旧明确排队Run/旧版本Job不归新父且不能再派发，不再单凭非终态阻塞新版本；旧危险在途由原Action事实门禁负责。resolve后须显式resume，原_guard再次核实旧未知已消失、当前授权/预算及全部原限制；记录决定不新建旧Action、不代写passed、不清零Task资格。旧记录缺少影响对象仍查实际旧动作，防止迁移绕过。

## v20：明确选择只读来源

Policy.reuse_sources与TaskContinuation.context_reuse_ids缺省空省略，类型和不变量见[planning-context v6](planning-context.md)。它们表达复用选择及已建立证明，不赋予新的权限，不将来源Run登记为owned，不扩展动态/编辑/CSV或通用副作用复用。创建配置无IO派发；推进时验证来源并原子记录proof，后续每次装配再次校验。新版本Task累计调用上限/独立验收及人在途决定不变。
