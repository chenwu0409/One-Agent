# Action记录v2（含I06恢复增量）

G04/G05→S05/S06/S07→W07/W08→I03/I06。schema5增加actions；schema8增加步骤记录。唯一类型tasks/models.Action；实现TaskStore。真实网关见tool-execution.md，恢复规则见recovery.md，不把记录层等同OS隔离或通用外部对账。

prepare_action(lease,operation_key,tool,args)先校验有效租约，按task_id/revision_id/operation_key唯一生成Action；同身份异工具或参数摘要拒绝。同一任务版本的后续Run也不能把已有动作重新当新动作。参数仅存规范JSON的SHA256，不存敏感原文；这是完整性标识，不是凭据加密。

Action属性：action_id稳定身份、task/revision/run关联、原领取owner/token、operation_key、tool、args_digest、state(intent/dispatched/succeeded/failed/unknown)、receipt_ref（未返回前null）。dispatch_action仅将intent原子改为dispatched且复核租约，不调用工具。调用方仍须另行复核授权与预算；此接口不公开给模型或HTTP用户。

record_receipt仅原派发身份可记结果；允许已停止／过期派发者报告在途效果，不允许新派发。unknown可由查询回执更新为succeeded/failed；相同回执重放幂等，终态不得任意覆盖。receipt_ref非空仅为引用，内容真实性与可达性由后续执行／验证层检查；不把记录succeeded等同交付验证通过。

Action已通过reservation_ref关联实际预留，受控网关加入批准参数绑定、取消/预算复查和真实回执；receipt_digest为可空SHA256，旧记录null仅可读，不能据此自动恢复。原派发身份记录回执时幂等比较也包含摘要。恢复仅能转交同Run未预留intent，保留action_id，新token阻止旧owner派发。状态事件与Action写入同事务。自动外部查询和补偿尚未实现；未知窗口仍不得直接重试。
