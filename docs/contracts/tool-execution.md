# 受控工具执行 v4（回执摘要与文件观察）

G04/G05/G06→S05/S07→W05/W07/W08→I03。execute_action(store,lease,operation_key,tool_name,args,tools,preauth_id)仅内部可信调用。tools由运行时注册，不接模型注入。结果是Action与持久回执，不直接返回验证通过。

调用顺序：校验租约并建立稳定Action → 检查已登记工具及sandbox（DENY不可绕过，宿主run_shell暂不开放）→ 检查取消与任务预算 → 对精确action scope预授权预留 → 绑定reservation → 再查取消与预算及租约 → 原子写dispatched → invoke → 保存回执 → Action结果 → 额度结算。scope=tool.<name>.<task_id>.<revision_id>.<args_digest>，精确批准不能跨任务/版本复用；只有用户显式批准的通配范围可跨这些身份，不由系统自动扩大；不使用模型自报批准。即使只读工具也需本接口的有界预授权。

进入前要求store路径等于当前租户task_db_path，防止使用另一租户的预算和预授权；参数在检查前复制为规范JSON，检查与调用使用同一份值。单动作worker仅接受executor_version=single-action-v1；公开API当前legacy-v1入队不得被该适配器冒充执行，需后续LegacyExecutor接通。

预留和Action跨库不原子：已预留未绑定崩溃保留额度待对账；绑定后未派发也不静默释放。已标dispatched而实际调用未知时不重发。普通工具异常按unknown保存，不能认为无副作用；唯一新增的原生只读、版本稳定业务拒绝例外见[business-decisions v1](business-decisions.md)，其Action failed及实际调用结算不能当未派发。停止后的在途回执仍保存，不声称已撤销。调用前明确未派发失败释放自己的预留；失败释放不掩盖原始状态，不自动重试。

回执存于任务数据库同目录receipts，内容包括实际工具输出或受控异常类别，不进入普通日志；包含业务敏感内容，应按租户私有数据备份和访问。回执写入失败保留unknown与missing引用，不能以缺回执宣布成功。文件原子替换后按实际字节保存SHA256到Action；可选observe_files仅由可信执行器提供，实际工具执行后采集版本，观察失败也记unknown。结算无记录时拒绝宣布本步正常结束，已发生动作保留等待对账。未知费用结算为未知，不填零。当前仅做工具调用次数预算，不承诺外部服务精确费用上限或OS隔离。单动作、legacy和plan-v1执行器已接入，外部对账仍未实现，plan恢复边界详见recovery.md。

## v4：原生文件保存的字节保真

write_file将content精确编码为UTF8字节保存，不自动按宿主OS转换LF/CRLF。登记sha按同一字节计算，实际产物版本与调用内容一致；不改已有文件、不放宽引用原文检查、不承诺read_file返回字节流。权限/边界/回执和verified=false语义不变；Windows默认换行转换是本次修复的缺陷。
