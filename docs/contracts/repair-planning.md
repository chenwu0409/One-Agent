# 修复规划 v2（I05/I06）

G02/G04/G06/G08，S03/S06/S08，W03/W09/W10。唯一类型：tasks/planning.RepairBasis、tasks/repair_evidence.RepairEvidence；接口延续PlanningJob。属于任务记录，同租户、不可跨当前Revision；无独立删除，旧计划与失败交付留作历史。

RepairBasis为模型建议字段：source_delivery_id非空，failed_criterion_ids非空且不重复，cause_hypothesis与strategy_change均非空。前两项必须匹配服务器提供的原失败交付和全部failed checks；假设是建议而非已查证根因。只含修复理由，不拥有授权、执行或验证决定。PlanProposal.repair可空，普通旧计划缺省null；带修复的计划保存前必须通过真实证据核对。

RepairEvidence由服务器读取，字段含source_delivery_id、manifest_digest、run_id、task_id、revision_id、实际failures、原artifacts、prior_plan可空。CheckResult/ArtifactSnapshot/ValidatedPlan引用现有唯一类型，不再维护第二份schema。不接受模型或API提交该对象。读取时要求当前版本、原Run ended且无停止、登记项目可用且未换根、执行动作及回执/预留可核对、预定方法绑定，至少一项failed；逐个读取当前产物核对原摘要/大小。unknown不作为可确定的失败依据。没有自动改写检查预期的通道。

首批实际能力为read_file/write_file。修复方案至少对一个failed产物有可静态确定且内容摘要不同的write_file；只改说明、重命名步骤、写无关文件或重复相同字节不能视为新修复策略。可执行结构/schema/全部验收项覆盖仍按原validate_plan执行。该规则是本切片能力边界，不代表已具备任意代码修复或动态数据处理。

CreatePlanningJobRequest新增repair_delivery_id可空，默认不使用修复上下文；PlanningJob冻结该引用并随旧字段保存。POST /v3/tasks/{id}/planning-jobs及两SDK沿用run权限和client_request_id；同键异参409，跨租户/不存在404，不适用/过期证据409，非法结构422。创建前、实际模型派发前和保存提案前重新核对证据。取消/中途改口依旧不能发布新方案；模型已在途费用如实保留。实际派发仍经AuthorizedModel/modelcall，记原Task预算。无新公共任意文件路径或failed正文参数。

同步接口仍返回PlanningTicket，实际PlanningJob为proposed/unknown/canceled/running；修复证据不适用不生成默认成功提案。请求未提供新字段时从规范化幂等载荷省略，旧Job/Plan JSON缺省null，旧普通规划不要求RepairBasis。schema11无新表；旧任务快照按原行为可读。HTTP/SDK/UI读取同一类型。工作台提供“按失败证据拟订修复方案”，仍只保存方案，执行需现有明确入口和授权。

验收：实际错误CSV→模型收到真实失败/旧计划→新方案改变真实文件→原预定方法复验；引用别任务/旧版本/变动产物/unknown拒绝，无模型调用；相同内容换名不通过；同键重试不重复模型调用；原任务预算/取消和旧指纹保持。持久自动控制器、跨计划有效成果复用与自动循环另行深化，未完成前不标M2通过。

## v2：修复内容变化按实际保存字节判断

原生write_file按精确UTF8保存，修复提案比较同一content.encode的SHA256与失败产物摘要，不再模拟Windows换行转换。相同字节不得凭转换差异成为有效修复；目标路径/失败判据/依据版本和其他门禁不变。
