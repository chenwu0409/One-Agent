# Delivery v3：实际检查与人的接受

v3增加显式核验输入证据：非空CheckResult.input_artifacts进入manifest；空字段仍省略以保持旧摘要。接受时除交付文件外核对CsvSalesSummary的冻结源摘要，原数据改变后即使报告未变也拒绝旧接受；定义见[销售CSV契约](sales-csv.md)。schema11不变，历史结果不重写。

版本增量：任务可在Revision.required_checks预定方法与对象，交付不能弱化；Delivery.check_basis由服务记录revision_bound/caller_configured，旧缺省仍原调用配置语义，旧摘要不重算。详见[任务预定检查](verification-requirements.md)。控制路径拒绝保留FileAccessDenied至公共服务映射403，不误报存储故障或一般状态冲突。

G06/G08→S08/S10→W09/W13→I04。Delivery是当前任务版本某Run的确定产物清单和检查结果；Run ended不自动生成Delivery。创建需Run已ended，revision仍当前，至少一个产物且每个产物至少一项判据；判据ID在交付内唯一。使用verification检查器读取真实文件，并绑定字节digest。缺文件直接拒绝构造，不生成空通过。

DeliverySpec为相对path及Criterion数组；服务生成delivery_id、task/revision/run关系与manifest_digest。manifest_digest覆盖产物与判据和结果，不受接受决定改变。交付存租户SQLite deliveries表，独立Acceptance存delivery_acceptances表；schema6增加这两表。创建后不可覆盖。读取和接受接口是内部可信服务，HTTP/UI后续接入。

当前文字判据按Revision.criteria顺序生成criterion-1至criterion-N；交付必须逐项且仅一次覆盖全部ID，并保存原判据文字。此规则防止漏检查，但不能自动证明程序断言忠实表达了语义要求，仍须定义审核与后续语义验证。后续CriterionSpec深化时迁移该映射，不静默重编号。

accept_delivery(store,delivery_id,expected_manifest,workspace,actor,accept_with_limits=False,note='')：核对清单版本、当前任务Revision、重新读取产物digest；缺失或变化拒绝接受旧交付。普通接受要求所有check为passed；未知／失败需显式accept_with_limits且note非空，保存accepted_with_limits，不修改检查事实。此接口不覆盖任何授权政策；不能接受不存在的交付、空检查、旧目标版本或已变化产物。

Acceptance包含服务生成decision_id、delivery_id、actor、decision、note、created_at；同一交付同决定重放返回原记录，不允许静默改写已存在决定。不同决定冲突。原始workspace不入业务DTO；调用方使用任务绑定的可信工作区，不接客户端任意根目录。

HTTP：POST /v3/runs/{run_id}/deliveries接收CreateDeliveryRequest(client_request_id,specs)，201返回Delivery；同run同键同参幂等，异参409。GET /v3/deliveries/{id}需read。POST /v3/deliveries/{id}/accept接收AcceptDeliveryRequest(expected_manifest,accept_with_limits,note)，需run scope，actor固定来自鉴权主体。工作区仅由任务project_id在当前租户项目台账解析；项目不存在、文件变化或越界409。错误沿用Task API，字段错误422。SDK两实现使用create_task_delivery/get_task_delivery/accept_task_delivery。HTTP只运行确定性检查，不启动worker或外部工具；尚未有最终工作台交互。

查询增量：GET /v3/runs/{id}/deliveries返回该Run最近写入的最多50项交付，GET /v3/deliveries/{id}/acceptance返回独立决定或null；均需read权限并核对当前租户。尚无超过50项的分页，不宣称全量历史列表。SDK同义list_task_deliveries/get_delivery_acceptance，UI可重开历史交付，展示绑定版本而非冒充当前文件已验证。
