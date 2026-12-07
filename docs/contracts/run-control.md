# 持久运行控制 v2

G04/G05/G08→S02/S05/S06/S07→W07/W08→I03/I06；AC-R03/C01。本接口领取与记录执行身份，不构成工具权限；已通过执行器在实际工具入口再检查授权。I06新增plan-v1公共恢复与步骤记录，详见recovery.md。

RunLease：run_id、owner（可信worker标识）、token（服务生成正整数 fencing token）、expires_at（UTC）。租约表位于任务库schema4，不依赖进程内锁。接口 claim_run(run_id,owner,ttl_seconds)、heartbeat(lease,ttl_seconds)、finish_run(lease,status)、stop_run(run_id)、recover_expired(run_id)。时间由Store可信clock提供，默认UTC；测试可注入，不接受HTTP请求时间。

只有当前任务版本的queued Run可首次领取；BEGIN IMMEDIATE保证一个赢家。claim写running与lease同事务；已领取运行不可直接重领。heartbeat/finish须匹配owner、token、未过期且Run仍running；结束只允许ended/failed。expired不代表外部动作未发生，recover_expired只标recovering。plan-v1另经claim_recovery和回执/额度/文件证据检查才可接续，未知效果不得重发。停止queued立即stopped，running也记录stopped并使heartbeat/finish失效；该状态仅表示停止后续派发，不承诺取消在途效果。事件、Run和lease变更同事务。

Conflict代表当前不可领取、身份失效、版本已变更或过期。无Run为NotFound；ttl必须有限正数、owner非空。不以租约代替授权与预算：每个实际工具动作仍需后续Action网关复核。当前transition内部旧接口若被误用把有租约运行改状态，也会让持有人失效，不能借此续执行。

测试验证跨连接并发单赢家、过期不能续租或完成、过期仅转recovering、stop失效、旧任务版本拒绝、重开后可读Run状态。尚不证明在途取消或外部副作用恢复。

HTTP增量：POST /v3/tasks/{task_id}/runs，CreateRunRequest(client_request_id,revision_id,plan_id=null)，run scope，202返回queued Run；不自动启动worker，不授权工具。plan_id为null固定legacy-v1，绑定计划固定plan-v1，客户端不能任意注入执行器；具体同任务/版本约束及串行派发见[规划契约](planning.md)。GET /v3/runs/{run_id}需read，返回持久Run；POST /v3/runs/{run_id}/stop需run scope，200返回幂等停止结果。错误沿用Task API，旧版/v1/runs不变。同键重放返回原创建响应；最新状态通过GET读取。版本过期409，跨租户不存在404。plan-v1公共resume及steps接口见[恢复契约](recovery.md)；legacy-v1尚无公共resume。

本轮业务口径等待增量（2026-12-02）：RunProblem可选business_decision/decision_action_id由服务生成；类型、失败回执、监督needs_decision与补权不能替代答案的完整行为唯一见[业务决定契约v1](business-decisions.md)。缺回执仍对账、来源改变需重规划。正常旧Run兼容，schema11不变；不开放legacy/官方执行器通用自动恢复。
