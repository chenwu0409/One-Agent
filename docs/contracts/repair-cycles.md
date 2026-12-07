# 有界修复周期 v6

v4增量：planning阶段遇到已领取running Job时，用planning-jobs v4的reconcile_job核对原已提交计划；可证明才继续使用同一plan_id，无证据仍planning_result_pending、矛盾Conflict且事务不改状态。不再次调用模型、不新建尝试或重置预算，后续沿原授权/版本/取消/证据门禁派生Run与复验。GET纯查询不执行对账。

v3增量：verification_unavailable暂停可在显式resume时依据同一派生Run新出现的已知复验证据接续executing，而不要求重跑或增加Run版本。必须实际ended、原Attempt关联、Actions/额度可核对；当前recorded passed/failed的revision_bound Delivery与任务预定方法一致，重新读全部产物摘要匹配，最终事务重读核验身份。未知/过期/未配置/停止/改口/换项目仍拒绝，轮次和固定配置不变，不派发模型/工具。设计见I06/VERIFICATION-RESUME-DESIGN.md；新增专项6项通过（27.43秒），全仓待后续合并验证，其余v2语义沿用。

v2增量定义（先于编码）：RepairCycle新增blocked_phase可空Literal[active,planning,executing]、blocked_run_version可空正整数、blockers元组默认空。RepairBlocker由服务器保存kind=run/planning_job、object_id、status（Run非终态或Job running）、version可空（Run正整数、Job无业务版本为null）。它们是暂停时快照，不是对其他工作的新权限；GET不刷新事实，resume与实际创建重新读取。旧JSON缺省不推断已处理。

POST /v3/repair-cycles/{id}/resume（resumeRepairCycle），run scope；ResumeRepairCycleRequest(client_request_id非空≤200,expected_version严格正整数)，200 RepairCycle。与原Cycle版本/事件/幂等结果同事务；同键先重放，同键异参或过期版本409。不派发模型/工具、不替换固定配置或重置轮次，只将可证明已处理的暂停恢复到原阶段，后续由已有worker推进。已取消/verified、修复上限、规划结果unknown或原模型结果未知不能借此重新开始。

task_has_unfinished_work暂停须相关独立Job/Run已非未完成；保持原active/planning阶段和已发布修复方案，不能重复模型。execution_requires_decision/action_reconciliation_required暂停须当前派生Run已完成、版本高于暂停快照（旧快照缺省仍须实际完成证明）、回执/额度可核对。需要补权时先用原Run的显式resume形成RecoveryTicket并完成，周期resume本身不挑选授权。新一轮派生使用当前Run最近明确RecoveryTicket的授权引用，仍固定原白名单/项目并重新检查动作参数，不能推导更宽权限。取消/改口/项目变化优先，拒绝无条件resume。errors沿原401/403/404/409/422/503；无分页/任意字段覆盖。

冲突事实必须与创建Job/Run同事务读取；有独立未完成工作则周期needs_decision/task_has_unfinished_work，保留blockers与blocked_phase，不反复抛同一错误或取消别人的工作。恢复需要显式决定，worker不会仅因轮询发现冲突解除就擅自重新开始。旧任务、接受与验证事实不被改写。本增量已实现；设计与验证边界见I06/REPAIR-RESUME-DESIGN.md及REPAIR-RESUME-RESULTS.md，不代表完整I06或M2验收。

G02/G04/G05/G06/G08→S03/S06/S07/S08/S02/S10→W03/W07/W08/W09/W10/W13，I06/M2。首版只控制已知结果的plan-v1原生文件任务，复用失败证据修复规划、Action网关、Supervisor与自动预定核验。已按此契约实施首个增量，验证边界见I06/REPAIR-CYCLES-RESULTS.md，不据契约标题宣布M2完成。

## 实体与属性

RepairPolicy：max_rounds服务端严格整数1..5，默认2，从受信任limits.task_repair配置读取，首次周期创建锁定；请求/模型不能提高。round是一次新的修复规划尝试，模型被拒、无有效提案或无进展仍消费该尝试，重启/换Run不清零。

RepairCycle归S06拥有：cycle_id服务器UUID；schema_version=1；task_id/revision_id/root_run_id固定同租户归属；current_run_id为当前推进对象，初始原失败Run；model_key/planning_preauth_id/dry由明确配置请求冻结；execution_config继承原运行工作目录、工具白名单、最近明确恢复工具授权，不能从其他更宽授权自动挑选；policy服务器冻结；status=active/planning/executing/verified/needs_decision/canceled；reason_code受控；attempts为服务器追加的RepairAttempt；version乐观锁从1递增；created_at/updated_at服务端UTC。verified只表示当前Run预定方法全部通过，不表示人已接受或语义目标全部达成。其他状态不得写通过交付。

RepairAttempt：attempt_id服务器UUID、sequence同周期从1单调递增；source_run_id/source_delivery_id/source_manifest_digest指向实际失败版本；planning_job_id必填（作业与尝试同事务建立），plan_id/run_id/result_delivery_id可空表示尚未产生对应对象，不能默认成功；status=planning/executing/passed/failed/unknown；原因由Cycle.reason_code及所关联Job/Run唯一记录表达，不复制第二份reason；created_at/finished_at UTC，未完成finished_at=null。原因假设/策略差异以已保存Plan.repair为唯一来源，实际变化与检查以Run/Action/Delivery为唯一来源，不复制第二套可篡改事实。模型没有写这些字段的接口。原设计的prepared过渡状态已收敛到同事务planning，未引入额外窗口。

持久化复用records(kind=RepairCycle,id=cycle_id,task_id,data)，事务内保证同TaskRevision最多一个周期；查询/事件同租户。模型作业仍属planning_jobs，不能将requests变成可变模型队列。保留历史，不提供删除；数据库schema11与旧Task/Run JSON不变，备份/快照保留新增kind，任务查询按kind过滤；不承诺旧软件可以执行新周期。唯一类型在tasks/repair.py，OpenAPI与SDK从该定义生成。

## 接口与授权

POST /v3/runs/{id}/repair-cycles（createRepairCycle），run scope；请求CreateRepairCycleRequest仅含client_request_id、明确model_key、planning_preauth_id、dry严格bool默认false。返回201 RepairTicket(cycle_id/root_run_id/task_id/revision_id)，只持久化显式选择，不立即派发。Run必须ended、当前Revision、有绑定方法的真实failed交付且控制回执已知，项目未换根，执行配置/工具版本支持首版；不从任意历史failed中挑选已过期数据。未知结果先对账。每TaskRevision一个周期，不能创建另一个周期绕过原次数上限；同键返回原Ticket，同键异参409。

GET /v3/repair-cycles/{id}（getRepairCycle）及GET /v3/tasks/{id}/repair-cycles（listRepairCycles）为read，返回周期或有界列表，仅查状态。POST /v3/repair-cycles/{id}/advance（advanceRepairCycle）为run，空请求体，推进已明确配置的周期，不接收模型/授权替换；重复/并发调用由持久阶段、原PlanningJob领取及原Run领取共同去重，不创建第二次尝试或派发。返回当前周期；可前进多于一个纯状态转换，但每次最多开始一轮新模型规划，不在HTTP内无界loop。POST /v3/repair-cycles/{id}/stop（stopRepairCycle）为run、空体，幂等持久canceled，同时停止已关联的在途Job发布与未结束派生Run；已发出操作如实保留，不声称撤回效果。不存在/跨租户404，权限401/403，前置/配置/版本冲突409，字段422，存储503；普通查询与重试不能触发未配置模型或扩大权限。

本地与HTTP SDK及JS同义；工作台明确“启用已授权的有界修复”，选择固定模型/已有规划授权并说明最多轮次；不把泛化开发授权当成对运行时付费的授权。默认旧任务不开启周期。停止周期有独立入口，用户不必猜测哪一个派生Run还活着。

## 持续推进与故障窗口

active：读取current_run的实际自动核验。passed→verified；unknown/stale/未配置/blocked→needs_decision或对账，不作为确定可修复失败；failed且未到policy上限→事务追加planning尝试及关联作业，冻结真实失败交付。到上限→needs_decision/repair_attempt_limit。当前任务改口/取消/项目变更优先阻止后续动作。

planning：用attempt_id派生固定规划请求键，在同事务创建PlanningJob和尝试/周期关联；只有原job未领取才可调用run_job。已领取但结果未落库维持待核实，记录planning_result_pending，不因观察超时启动另一个付费调用；在途并发仅等待。模型/提案unknown→本尝试unknown、周期needs_decision。proposed方案必须符合repair-planning的真实失败/修改规则，原预期不可改。

proposed→executing：新Run身份、继承配置、周期/尝试关联必须同事务，避免取消或崩溃留下可自动执行却无归属的Run；复用原Store创建/配置不变量，不另造弱校验。用户停止与该事务串行，停止后不配置/派发新Run。执行调用原监督器及Action网关，任务预算不变；参数改变仍需实际有效授权，原精确批准不能沿用。新Run的危险未知动作不进入下一轮重规划。

executing：实际派发和恢复沿原Supervisor；ended自动核验并登记新的Delivery。passed记本尝试passed、周期verified；failed保存原检查及产物版本，下一轮只能据新失败交付且仍受总轮次上限；缺权限/unknown/等待决定则周期needs_decision，不能自动选更宽授权。相同内容提案被拒，不以新ID或说明变化计进展；每轮实际文件变化与复验结果可追溯。未受影响产物留在原工作目录并由原方法复查，不要求重做所有无关工作，也不虚构已复制的成功Action。

worker只扫描显式已配置周期，和已配置Run共同有界推进；一个周期的失败不阻塞独立任务，终态不反复创建观察。不得在Web启动时默认部署后台服务。测试涵盖正常自动修复复验、原预期不变、原预算、上限跨Run/进程、模型已领取不重发、并发创建/推进、规划/派生Run关联窗口、停止/改口/撤销/未知动作、旧快照兼容；仅离线工程通过不代表真实模型诊断质量。

任务级自动评审增量：仅明确ReviewAutomation覆盖同TaskRevision全部semantic方法，且当前Cycle因verification_unavailable暂停并已取得原Run已知复验证据时，控制器可用稳定审计幂等键调用原resume_cycle。内部automation_id不作为新公共请求字段；发布事务再次检查配置active、原作用域及停止，原Cycle仍核对产物/方法/其他工作/轮次，不扩大人工决定范围。见review-automation.md与test_review_automation_worker。


## 单次修复提案的持久响应增量（2026-12-03）

实际REPAIR1只有一次none修复规划，模型消费10229但提案被拒，旧单次路径未保存正文，只剩粗错误。此增量只影响今后repair_delivery_id非空的none规划Job，普通none规划/Intake不迁移。沿公共ProposalAttempt schema2和同一驱动，不另建记录/账本/重试器；none最多一条记录、最多一次调用，额外第二条视为损坏，invalid按原错误终结，不能准备纠正输入。one_correction及其两次上限不变。

修复none响应先保存received/unknown和实际正文摘要/计量，再走原完整验证与Plan+Job+Attempt原子发布。接纳失败保留私密正文及脱敏诊断，公开Job/请求字段/指纹与none advance409不变。收到并持久保存正文后内部reconcile可复验，不重复模型；claimed无响应不重发。旧none修复Job无Attempt则沿原已提交计划对账，旧unknown终态不会因新代码重开或补造正文。实际旧REPAIR1保持失败，无法补回旧供应商响应，不复跑。新证据限本租户库/整库备份，不进普通日志/API。

对应G02/G04/G08、W03/W08/W10、AC-L01/R01/E01；工程与实际模型效果分别记录。此次增量不是增加第二次纠正授权，也不是将单次提案成功等同交付通过。


## v6：受控任务接续归属

新增服务器continuation_id默认空省略；prepare/commit/stop事务helper供原API与接续共用，创建事务再次检查revision owner，修复周期与父引用原子绑定。无父旧流程不变；owned周期以父明确能力上限/实际grant/路径门禁执行，轮次取父/服务器较小值，Task预算及模型/检查资格累计不重置。当前四个有版本回执的本地能力可用于修复，未开放任意Shell/外部写。

派生Job/Run内部携带父归属，原PlanningAdapter/工具网关从实际Cycle.attempts定位父，状态/计数以原Cycle为准。父停止原子停止owned周期和其最新工作；原公共周期入口复核父，不能新建独立周期逃逸。内部readonly context Run不作为任务交付。原语义自动评审仅凭已知新版本证据接续同轮，unknown不自动抽样；代码检查父授权/全部人工恢复仍下一项。
