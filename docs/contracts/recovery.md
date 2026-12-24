# 持久步骤与恢复契约 v5（I06）

v2增量：已明确配置的queued plan-v1也可通过同一显式resume重新取得执行权，解决原授权在首次派发前不可用的补权路径；请求预期版本、当前任务版本、动作/额度已知、项目未换根等门槛不变。记录RecoveryTicket的新授权与新lease后按原计划执行，仍不修改原ExecutionConfig或重置Task预算。未配置queued、活租约running、legacy/官方Run仍拒绝；该扩展不意味着未知副作用可以重发。

G04/G08→S02/S05/S06→W08/W10，DEV-05/07/09，AC-R01–R04/O04/O08。当前实现范围以STATUS和I06证据为准；本契约先定义后编码。

## 实体与存储

schema8新增step_attempts(attempt_id主键,run_id,step_id,token,data；unique run_id/step_id/token)。StepAttempt由服务生成attempt_id，绑定run_id/plan_id/step_id、owner、lease_token、UTC created_at，status=running/succeeded/skipped/blocked；action_id、receipt_digest、reason_code可空；reused缺省false。同一租约同一步只建立一次；终态不可覆盖。succeeded只表示真实工具输出满足执行类型契约，不表示业务判据通过。skipped不附带虚构回执。latest_steps返回每步最新尝试，不抹掉历史，未知进度不生成成功状态。

Action新增receipt_digest可空（旧记录null，SHA256小写hex）；record_receipt新增可选digest，幂等比较包含摘要。受控网关实际写入回执字节后计算摘要，与Action状态同事务保存；成功回执含action_id/output，可选files（ArtifactSnapshot列表）。files仅由受信任执行器传入的observer在工具执行后采集，模型不能注入；采集失败意味着可能已执行，记unknown。摘要是损坏检测，不是防宿主恶意篡改的签名。原子文件替换后业务库故障仍需对账，不宣称跨文件/SQLite原子性。

Run新增problem可空，RunProblem(code非空,step_id可空)保存程序分类原因，不保存敏感异常原文。阻塞和Run状态同事务；claim恢复清空本次问题，历史事件和StepAttempt保留。等待人的授权用waiting_decision，其余执行/证据问题用recovering；stop/版本变化优先，不覆盖已停止状态。

## 领取与接续

claim_recovery(run_id,expected_version,request_key,preauth_id,owner,ttl)事务执行：同键同请求先返回原RecoveryTicket且不给第二份lease；同键异内容冲突；Run只能为已配置plan-v1且queued/recovering/waiting_decision（或下述租约已到期running）、版本匹配、任务Revision仍当前。所有该Run动作必须为succeeded且带回执摘要/预留引用，或intent且无预留；dispatched/failed/unknown/未对账额度拒绝。检查通过写新fencing token与running、problem=null、恢复事件、ticket和幂等结果。RecoveryTicket(recovery_id,run_id,lease_token,preauth_id)表示领取事实，非完成状态。

原配置保持不可变；恢复可显式提供新preauth_id（新授权记录进ticket和每步Action reservation），否则沿用原配置。每次新派发重新检查当前授权、停止、预算和任务版本，预算不会因恢复重置。旧owner/token不得派发；旧在途动作仍可报告其原回执事实。仅同Run、同operation_key且intent且未绑定预留可由新租约转交owner/token；其他动作不得重领或复制。

租约到期仍显示running的Run可由同一恢复事务判定expires_at≤可信当前时间后领取，无需用户先调用内部recover_expired；活租约不能被抢占。block_run允许仍持有当前owner/token的过期worker报告阻塞（只更新状态，不派发），新token和已stop状态始终优先。公共入口重新核对注册项目根与原执行配置一致，变更时拒绝自动接续。

恢复调度首先核对所有成功Action：回执必须位于本租户receipts/<action_id>.json，字节摘要一致、action_id一致、output符合能力类型、预留已settled，实际文件仍与回执files摘要一致。再按原依赖与条件重建成功输出和事实。缺少文件版本（旧回执）、回执损坏/缺失、产物变化或未知状态均阻塞，不猜测完成，不重发。多个步骤先后写同文件时，以已成功动作中最后一次文件版本核对当前状态；各步历史输出仍保留，不能要求所有历史版本同时存在。首版只支持read_file/write_file的普通文件，目录读取或未绑定文件证据不进入自动恢复。

## 公共入口和反例

POST /v3/runs/{id}/resume需run scope，ResumeRunRequest(client_request_id非空≤200,expected_version正整数,preauth_id可空非空字符串)，202返回RecoveryTicket。首个请求在本地同步继续已领取步骤，重放只返回同票据；执行结果/问题从GET Run与steps查询。客户端超时先查询；不会以HTTP重试再次派发。并发领取只一赢家409；不支持版本/未知效果409；不存在404；存储不可用503。GET /v3/runs/{id}/steps需read，返回当前每步最新StepAttempt，按计划顺序，未开始步骤不伪造记录。API/本地SDK/HTTP SDK同模型；UI只消费服务事实。

例：写报告回执已成功、读取前退出→租约过期标recovering→新进程resume→复用写回执、读取一次→ended→独立Delivery检查。写实际成功但回执未持久化→Action dispatched/unknown→resume拒绝，写次数仍1。授权不足留下未预留intent→明确补授权resume→同Action身份首次派发。文件被改/回执被改/Task改口→恢复拒绝；不得把旧检查继承到新产物。未实现外部查询/通用补偿、legacy恢复、自动修复规划、进度超时策略和并行；不能据本切片宣称全部AC-R通过。

本轮业务口径等待增量（2026-12-02）：RunProblem可选business_decision/decision_action_id由服务生成；类型、失败回执、监督needs_decision与补权不能替代答案的完整行为唯一见[业务决定契约v1](business-decisions.md)。缺回执仍对账、来源改变需重规划。正常旧Run兼容，schema11不变；不开放legacy/官方执行器通用自动恢复。


## v4：owned父的明确执行授权与待接续

TaskContinuation.resume复用原_recovery_run资格核对，在父决定/子Run同一事务记录_approve_recovery（内部helper）：queued保持queued，已知授权等待/可恢复运行进入recovering并清本次授权问题；版本增加，Action/Step/Run ID、原ExecutionConfig、旧票据和监督计数不改。此记录是人的授权已保存，不是worker领取，不能制造即将过期的假lease。worker随后仍用原_claim_run/_claim_recovery取得真实fencing token并核对实际文件/回执。

owned运行的当前执行grant由父effective_policy确定，与新派发Action reservation一致；原无父任务仍由最近RecoveryTicket/初始配置选择。原公共领取/恢复/监督在父非active/enabled时拒绝，历史同键票据重放保持只读；不得用另一grant越过父范围。实际未预留intent补权前检查原action scope和剩余额度；未知/dispatched/failed或已绑定未对账预留不得进入此恢复。业务问题仍需要Task修订，不把补权当业务答案。

## v5：参数纠正的现场与恢复（2026-12-24）

只读能力失败后让模型改参数重调（口径见[受控工具执行](tool-execution.md) v5 与[规划与串行编排](planning.md) v15），这一段在恢复口径上的落法：

- **纠正现场落库**：同一个运行同一步一份（可覆盖），记改了几回、现在用哪份参数、失败原因是什么（`records` 表，kind=`StepArgumentCorrection`，id=`<run_id>:<step_id>`）。运行停下来之后再恢复，**接着上回改到第几回接着改**，不从头再来。
- **恢复闸不再把这类失败挡在门外**：只读能力的「已知失败」确定什么都没发生，恢复时不必先核对，接着让模型改参数重调即可。**写类能力、证据对不上的仍旧要求先核对**（它们的效果可能已经发生），口径一个字没放松。
- **纠正用新的动作钥匙**（`plan:<plan_id>:<step_id>:c<n>`）：步骤成功的校验因此接受这一族钥匙——纠正出来的结果也是这一步的结果。跨Run仍然不得重复派发。
- **RunProblem新增可选 `detail`**：一句人看得懂的话（这次运行为什么停）。没有就一个字都不加，旧记录与旧RunProblem兼容。
