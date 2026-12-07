# I06 接续记录

最新暂停（2026-12-01，用户token将尽）：持续目标paused，所有测试/预览已结束。新增verification_unavailable可按同Run新known核验证据接续原executing阶段，6项专项通过；扩大关联回归被用户停止中断，未计通过。完整基线1122不覆盖本后补切片。恢复先读STATUS及PAUSE-HANDOVER最新顶部，再重跑中断关联。下文active/旧暂停均为历史，不能覆盖本次明确停止。

当前（2026-12-01恢复持续实施后）：人工处理后同Run/同周期接续、冲突快照/显式解除、明确补权继承已实现；关联61项、在途停止/撤销及接续14项通过，全仓1050项通过，详[REPAIR-RESUME-RESULTS](REPAIR-RESUME-RESULTS.md)。真实浏览器明确补权→同轮修复→原方法复验及刷新已验证。持续目标active，下文暂停为历史；当前以STATUS为准。下一项检查I03任务预算并发预留，不重复实施本切片；真实模型效果及独立审核未做。

当前最新（本次token窗口收尾）：跨Run有界自动修复周期已实现，完整1039项通过，详[REPAIR-CYCLES-RESULTS](REPAIR-CYCLES-RESULTS.md)。显式固定模型/规划授权、继承工具权限、两轮上限、同事务Job/Run关联、worker跨新进程、未知模型结果不重发及API/两SDK/UI已验证；模型结算不明阻止提案/继续执行。仅当前原生文件能力，不是通用修复或M2验收。用户现要求暂停，精确风险/下一步见STATUS及PAUSE-HANDOVER最新顶部，下文“控制器待实现”保留为历史阶段记录，不再作为当前事实。

最新推进：失败证据→修复规划→明确执行→原方法复验链路已实现并自测，完整1024项通过；见[REPAIR-PLANNING-RESULTS](REPAIR-PLANNING-RESULTS.md)。模型收到真实检查与旧计划，存储拒绝无依据/重复内容“修复”；只产生提案，不自动执行。跨Run有界修复控制器当前待实现，不能按下面历史描述说完全没有失败驱动规划，也不能说自动loop已完成。STATUS为当前进度入口。

最新增量（2026-12-01）：监督器已实际调用任务版本预定检查，保存AutomaticVerification及Delivery；只读API/两SDK/JS/工作台可查。并发及真实进程在Delivery提交后退出的恢复已验证不重复交付或业务调用；相关69项、全仓1011项通过，浏览器确认通过/未知区别与刷新。见[AUTO-VERIFY-RESULTS](AUTO-VERIFY-RESULTS.md)。M1/M2未验收，下一步有界修复设计。下文901等为历史基线，最新源事实以STATUS及本增量记录为准；I03控制路径保护已实施，不能再按旧下一步重复开工。

规约清单DEV-ROOT1.4及其余源修订不变；HEAD18d0233，全部已有差异保留未提交。用户授权连续推进，当前无待用户决定事项，真实模型预算和独立审核仍未执行。

当前真实实现：schema8新增step_attempts；models.py增加StepAttempt/RunProblem/RecoveryTicket及Action.receipt_digest；progress.py拥有步骤事件/最新投影；store.py加入有限领取恢复和intent转交，旧token不能派发。execution/tools.py保存实际回执字节摘要、可选可信文件观察，结算缺失不能正常结束。orchestrator先核对旧回执/原额度/最后文件版本，再按原图复用成功输出与派发剩余步骤；修改输入绑定时拒绝旧成果复用。

有界监督增量：schema10新增supervision_ticks，supervision.py由真实回执/跳过事实判断start/resume/wait/reconcile/replan/verify/needs_decision；政策从budgets.yaml读取，首次锁定后计数跨进程延续。Store首次领取/恢复拆出共享事务函数，观察计数与真正lease同事务；未知效果不重发，新intent/身份不计进展。worker.py提供显式启动的持续模块与--once，先处理可推进任务；稳定等待/人工处理不反复挤占独立任务。没有在Web启动时自动部署常驻服务。

API/本地SDK/HTTP SDK/薄JS接入POST /v3/runs/{id}/resume及GET /steps。恢复票据只表示领取，公共重复请求不重复执行；workspace变化不允许新接续，已完成请求重放先取原票据。工作台展示程序原因和业务步骤，能明确补授权接续；两轮浏览器证据和实际测试见RESULTS/UI-QA。

监督入口POST /v3/runs/{id}/supervise及GET /supervision共用同一Pydantic类型，工作台显示最近决定与计数。记录不是实时完成状态；Run结束仍需独立Delivery。最近明确恢复票据的新授权可继承，系统不自行选更宽权限。

验收边界：最新901全仓通过，随后政策配置及授权继承相关58项通过；完整命令见RESULTS。三类真实任务及独立复核均未做，M1/M2未验收。无外部查询/补偿、legacy恢复、完整自动修复/计划改版复用。遇到unknown拒绝重发，不等于已经能自动解决所有unknown。控制路径权限缺口见I03/CONTROL-PATHS，优先修复。

I05公共规划作业与工作台已接通，不能再按旧记录说尚无消费者。下一优先先修I03控制路径保护，再推进I07 Agent/专业执行器实际能力，补I02需求澄清/来源、I04行为和语义验证。不能用已实现的文件工具闭环代替完整个人工作委托目标。无需重新收取旧进程结果，当前所有测试/预览均已结束；待用户决定项为空。

重要后续风险：跨计划重新规划时operation_key目前含plan_id，不能据此宣称跨计划危险动作已去重；外部能力开放前必须定义重规划动作映射与未知效果隔离。执行配置/预算保持原事实，允许恢复显式绑定新授权但不得扩大任何未批准的动作。付费模型评测须先明确预算，不阻塞其他离线工程。
