# 提案恢复公共内核 v6

状态：公共内核及规划/Intake两个适配已实现；实际离线验证与限制见M1/B05-FLOW-RESULTS，不是M1或真实模型质量验收。本增量复用planning-proposal-recovery v1已验证的有限状态协议，使Intake已收到且确定非法的响应也能恢复；不扩展为通用工作流框架。G01/G02/G04/G05/G08→S01/S03/S06/S07/S02→W01/W03/W07/W08/W10，M1/B05。具体编排与输入输出由唯一类型tasks/proposal_runtime.py定义。

## 责任分配

一个advance_proposal(store, owner_id, adapter, model_factory=None)->None控制持久领取、最多两次派发、响应保存、已知无效纠正、恢复/并发与停止。实际调用仍是原modelcall+AuthorizedModel+structured_model、原Task预算，既不另立记账，也不复用未知外部调用。

ProposalOwner为不可变领域视图：kind仅planning/intake；owner_id指真实PlanningJob或IntakeAttempt；task_id为原Task或IntakeSession.reserved_task_id预算身份；revision_id规划必填、Intake为null（尚无TaskRevision，禁止伪造）；input_version规划为原Revision ID，Intake为原Session ID及IntakeAttempt.source_session_version冻结版本；model_key/preauth_id/dry/proposal_recovery从所属记录取；dispatch_claimed和status(normalized ready/running/admitted/unknown/canceled)由所属实体派生，不持久为第二套领域状态。

ProposalContext包含唯一模型消息、protocol_version、context_digest；指纹继续包含原非密钥模型配置，不改变已有规划指纹。两个领域Adapter只负责7种实际差异：read（可在原事务读owner）、context（重建有效输入）、claim（原领域领取+事件）、finish（保存受控未知，取消不覆盖）、admit（原正文验证及领域发布，返回已知失败ProposalDiagnostic/不可纠正的固定原因/null）、model（离线替身/实际建模）、legacy（原已领取无新Attempt的历史对账）。它们不拥有独立模型循环、预算、纠正次数或未知结果政策。

## ProposalAttempt v2与兼容

仍用records同一kind，最多两个确定主键有界读，不扫JSON全库。新增owner_kind/owner_id/input_version；保留规划revision_id，Intake为null。规划ID仍proposal:<job>:<seq>，Intake为proposal-intake:<attempt>:<seq>。schema_version=2；旧schema1仅可作为planning读取，job_id/旧planner_protocol_version作为明确兼容输入别名，旧input_version从真实revision_id派生，不创建假成功/假调用。新版序列化使用owner_id/protocol_version，不维护重复可写字段；job_id兼容属性仅供规划只读，旧planner_protocol_version作为输入别名，新代码读取protocol_version。双轨冲突输入拒绝，旧received可复验、旧claimed不重发，不改写旧行假装重跑。

admitted的规划结果仍plan_id；Intake为draft_id，二者不能混用。Draft/IntakeAttempt终态/ProposalAttempt admitted与事件同事务。通用字段、摘要、响应私密性、计量known/offline/unknown、时间、次数和完整校验沿原定义，不允许重启从新schema默认跳过旧未知结果。

## Intake适配与请求

CreateIntakeAttemptRequest/IntakeAttempt新增proposal_recovery=none/one_correction，缺省none且序列化省略，旧幂等指纹不变。选择与source_session_version冻结在原IntakeAttempt；版本在创建时等于该次更新后的Session.version。确认后Session版本变化不改变历史输入身份；旧none不增加该非空字段，旧one若缺冻结版本明确拒绝，不能猜当前版本。原execute就是显式接续，不新增另一套端点。只有one_correction进入公共内核，none继续旧单次路径。

只有proposal=None的确定非法解释才可纠正；有效needs_decision/needs_lookup是有效草案，立即按原流程保存，不用重试消除重大决定或未知事实。未知调用/截断/结算未确认/停止/Session已确认或当前Attempt变化不派第二次。reserved_task_id在两次调用及确认后保持不变，不创建虚假Task/Run/Action。纠正不能自填用户Clarification或修改SourceRef，人的回答仍来自原显式请求。

接口、两个Python SDK通用DTO、JS与工作台同步选择；旧GET纯读、停止不覆盖、确认仍只当前有效草案、同键与当前版本规则不变。私有原文不进入公开Attempt/错误体。有限结构字段诊断已按[诊断v1](proposal-diagnostics.md)接入；未知业务定位仍粗原因，不生成业务答案。

## 验证

先迁移原规划路径，现有完整执行/四个真实进程窗口/并发/预算/旧none/原子发布检查不回归，并实际读schema1样本证明可兼容。再接Intake：原话→非法完整响应→一次纠正→有效草案→公开确认→原预算身份→规划/实际产物/独立检查；另测有效重大决定只调用一次、不自动确认、两次非法上限、未知不重发、停止、并发、received/ready/claimed/发布窗口真实退出及回滚。既有None路径、真实进程窗口、完整产物验证与schema1读取按包证据分别报告。真实MiniMax仍72654/100000，当前只离线，无全仓/部署/MAEF变更。

v2增量：ProposalDiagnostic增加可选issues（最多8项、空时省略）及唯一ProposalIssue类型，旧schema1/2记录可读，旧ready的冻结消息不重建。此为诊断扩展，不变更提案envelope版本/公开响应/次数/未知结果及人的决定规则。


## 单次修复提案的持久响应增量（2026-12-03）

实际REPAIR1只有一次none修复规划，模型消费10229但提案被拒，旧单次路径未保存正文，只剩粗错误。此增量只影响今后repair_delivery_id非空的none规划Job，普通none规划/Intake不迁移。沿公共ProposalAttempt schema2和同一驱动，不另建记录/账本/重试器；none最多一条记录、最多一次调用，额外第二条视为损坏，invalid按原错误终结，不能准备纠正输入。one_correction及其两次上限不变。

修复none响应先保存received/unknown和实际正文摘要/计量，再走原完整验证与Plan+Job+Attempt原子发布。接纳失败保留私密正文及脱敏诊断，公开Job/请求字段/指纹与none advance409不变。收到并持久保存正文后内部reconcile可复验，不重复模型；claimed无响应不重发。旧none修复Job无Attempt则沿原已提交计划对账，旧unknown终态不会因新代码重开或补造正文。实际旧REPAIR1保持失败，无法补回旧供应商响应，不复跑。新证据限本租户库/整库备份，不进普通日志/API。

对应G02/G04/G08、W03/W08/W10、AC-L01/R01/E01；工程与实际模型效果分别记录。此次增量不是增加第二次纠正授权，也不是将单次提案成功等同交付通过。

本增量的单次入口由run_single_repair_job显式调用single_attempt模式，仅允许none+repair_delivery_id；旧run_recoverable_job默认仍要求one_correction。reconcile_job只对已持久received正文复验，ready/claimed均不派发模型；先对账已有已提交Plan，旧窗口不能被新日志遮蔽。

v4将既有single_attempt=True入口用于所有新普通none规划作业，与单次修复共享同一驱动；授权/任务预算/原子Plan发布/响应先落盘不变，none仍1次、显式one_correction仍最多2次。


## v5：规划材料请求的已接纳结果

ProposalAttempt新增schema_version=3支持服务器context_request_id（默认null省略）；只有planning已admitted时可在plan_id/context_request_id中恰有一个，intake仍仅draft_id。原schema1/2、无材料请求的写出和两Adapter单次/纠正行为保持。mark_admitted通过明确result_kind选择context_request引用，共用原received/计量/输入摘要检查；上下文Request与Job/Attempt/父引用同一事务发布。没有响应仍claimed/unknown，不因查证协议重试；最多两次格式资格不变，父总规划调用另按原Task累计限制。

## 原已收到规划响应的事实接纳（2026-12-05）

父enabled且active/needs_decision时，原PlanningJob仍running、原ProposalAttempt最后状态received且原输入/响应摘要、模型配置、TaskRevision、项目根、已读材料/失败依据及归属保持一致，原run/reconcile入口可仅本地接纳。父等待和授权过期/已结算预算不足本身不抹掉已收到事实；停止、关闭、改口、资料变化、未知/claimed无响应继续拒绝。接纳过程不准备/领取新Attempt、不调用模型/工具、不纠正无效响应、不重置计数。Plan/Job/原journal仍原子发布；on_demand的有效needs_context只登记请求，保持父等待原因和disposition，不实际读取。任何入库时再次核对父状态，防止读取后停止的竞争。

共享proposal_runtime以服务器内部observation_only模式复用原输入/接纳逻辑，默认关闭；不是客户端或模型可选权限。输入不一致/响应无效保持原received事实，不转成可重试错误。明确resume仍独立：原Job已proposed/needs_context后，解析后的当前父阻断已解除才恢复；未接纳received/claimed未知不借补权重发。
