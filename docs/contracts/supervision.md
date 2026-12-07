# 有界自主监督 v3（I06）

G04/G05/G08→S06/S02/S05/S07/S10→W08/W10/W13；DEV-03/05/07/09、AC-L01/R01/R03/O04/O08。监督读取真实业务状态，不凭模型说“有进展”继续循环；本切片仅自动接续已明确配置且已授权的plan-v1本地文件计划。

## 实体与政策

schema10新增supervision_ticks(tick_id主键,run_id,data)，每次有效观察不可变；与监督事件、领取执行身份同事务。SupervisionPolicy由受信任运行时首次提供并锁定于该Run后续观察，字段max_automatic_attempts（默认3，严格整数1..10）、max_same_signal_attempts（默认2，1..10）。HTTP/LLM不能提交或扩大政策。任务预算和原授权继续生效，政策额度不是额外授权。

运行时从config/budgets.yaml的limits.task_supervision读取并按同一Pydantic类型验证；缺省使用该类型默认值，非法配置不静默回退。仅新Run首次观察取配置，既有Run仍使用已锁定政策，修改配置或重启不清零计数。

SupervisionObservation含tick_id/run_id、被观察run_version、observed_revision_id（当时Task当前Revision，旧记录可空）、created_at UTC、signal_digest、decision(start/resume/wait/reconcile/replan/verify/needs_decision/stopped/unsupported)、reason_code、automatic_attempts、same_signal_attempts、last_attempt_signal可空、policy、recovery_id可空。计数为监督器自动领取次数，不是厂商调用次数；manual resume不篡改这些计数。start/resume后实际成果从Run/Step/Delivery查询，不把观察当完成证明。缓存等待还须Task当前Revision一致，Task改口不能因Run版本未变而被略过。

信号摘要基于当前任务Revision、已离开intent的真实Action身份/状态/参数与回执摘要、已确认条件跳过的步骤；成功步骤已由Action表达，不重复计入。新intent、running/blocked尝试、lease token、Run版本增加、尝试新ID、重复文字或回执复用标记都不算新进展。每次自动领取更新last_attempt_signal，同信号尝试到上限时转needs_decision/no_progress_limit；总自动领取到上限转needs_decision/automatic_attempt_limit。合法等待/授权等待/对账等待不增加无进展次数。相同等待观察可复用原记录，避免后台轮询无限制造日志。

## 决策与真实派发

当前Revision改变→replan；已停止/停止信号→stopped；ended在原请求重放之外执行[自动预定核验](automatic-verification.md)，passed→verify并记录真实交付，failed→replan，unknown/stale→needs_decision，缺方法→verify/未配置，控制/动作不确定→reconcile，其他前置受阻→replan；失败→replan；非plan-v1或无执行配置→unsupported/等待明确执行。活租约→wait，过期running或recovering才可能resume；已配置queued可start，配置只能来自原显式执行请求。未知/dispatched/失败动作、已绑定未对账预留、缺完整回执标识→reconcile；条件/输入/文件/回执版本问题→replan；缺授权或预算→needs_decision。项目必须仍为当前租户已登记根且与原配置相同。

候选start/resume在一个BEGIN IMMEDIATE事务内检查最新观察计数，并调用与公共执行/恢复相同的领取函数，再写观察和事件；不同worker只有一个获实际lease，HTTP同键重试返回原观察且不给第二lease。恢复使用最近RecoveryTicket的明确授权（无票据则原配置），不私自从其他授权中挑更宽范围。事务外continue_plan再次检查文件/回执/额度、任务版本、停止及每个动作实际授权，调用次数和预算不重置。执行异常保留Run问题，下一轮按真实事实分类，不吞掉已发生动作。

外部IO和文件检查不在领取事务内，不能承诺原子快照；真正派发前仍走原控制。控制存储不可用不派发。上限意味着暂停自动尝试并留下问题，不等于用户主动stop，不改写验证事实。自动重新规划、语义修复、通用外部查询/补偿尚需后续切片。

## 公共入口与worker

POST /v3/runs/{id}/supervise，run scope，SuperviseRunRequest(client_request_id非空≤200)，200返回本次SupervisionObservation；同键同请求只返回原观察，首次可在事务外继续领取后的工作。GET /v3/runs/{id}/supervision需read，返回最近观察或null。跨租户404、非法输入422、状态冲突409、存储不可用503。SDK/薄客户端同模型，界面显示“最近监督决定”，不得把旧start/resume决定当现在仍在执行。

python -m apcore.tasks.worker --once执行一个监督周期并退出；默认持续周期，--tenant显式选本机租户，--poll-seconds为有限正秒，--limit限制每周期扫描。只有已配置plan-v1可自动派发；不自动启用模型、创建授权或部署服务。先处理未结束运行，ended补实际核验与观察；旧终态观察没有核验结果仍可补，稳定结果不反复挤占活任务。周期中单Run错误记录类别并继续无关Run；进程重启不重置政策。当前作为可启动模块提供，不在Web启动时默认安装后台常驻服务；开发验证只运行--once/受控有限周期，不留下后台worker。

本轮业务口径等待增量（2026-12-02）：RunProblem可选business_decision/decision_action_id由服务生成；类型、失败回执、监督needs_decision与补权不能替代答案的完整行为唯一见[业务决定契约v1](business-decisions.md)。缺回执仍对账、来源改变需重规划。正常旧Run兼容，schema11不变；不开放legacy/官方执行器通用自动恢复。


## v3：接续归属的后台调度

M2已有TaskContinuation时，后台worker仅调用原父advance；旧Run/RepairCycle/ReviewAutomation池跳过真实owned对象，含父等待/停止/交付后残留对象。无父人工路径及其公平游标/监督上限保持。父恢复后原子引用、原Run/步骤/回执与已用计数继续，不能因为旧池在等待中空转耗尽可恢复次数。本版不改变原领域实际授权门禁/公共接口/初始监督政策。


v3补充：owned Run当前执行grant从父effective_policy取，暂停时公共claim/supervise拒绝新领取。ended显式纯事实复核不受active父门禁限制，可发现变化后的错误并生成新Verification/Delivery，旧交付与父closed不被改写或自动重启。证据P03-WORK-REAUTH。
