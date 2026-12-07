# 产物检查v5（I04）

v5新增isolated_project_check及CheckResult.code_evidence，固定profile与真实作业定义见[独立受限代码检查v3](isolated-code-checks.md)。普通check无Job仍unknown且零执行；Delivery仅采用同Run/材料版本、实际回执与授权结算一致的结果。动态回归测试版本来自实际input_artifacts，接受前核对；旧字段缺省省略保持历史manifest。

v4增加CsvSalesSummary及CheckResult.input_artifacts：按明确源版本和口径独立核对程序汇总；完整语义/输入输出/边界见[销售CSV契约](sales-csv.md)。旧结果缺省空输入证据，不能反推已验证来源；旧manifest省略该空字段。下文v3等为原有方法说明。

类型唯一来源现为apcore.criteria，verification/artifacts.py继续重导出原三种类型，旧导入兼容。新增independent_review只表达独立评审尚未提供，真实产物版本读取后unknown；不是已实现模型/代码评审。任务版本预定检查及消费者见[任务预定检查](verification-requirements.md)。

v3新增显式SemanticReview方法，rubric/source_ids/scope定义见[语义评审](semantic-review.md)。当前纯check没有Job证据时返回unknown（semantic-review-unavailable-v1），不得落入CSV分支或因合法文本直接通过；IndependentReview原行为不变。真实输入和提案校验已有16项，完整语义路径仍在实施。

G06→S08→W09→I04，AC-D05/V01/V02。先实现不依赖worker的确定性检查，后续再接交付与状态投影。本接口不执行代码、不访问网络、不调用模型。

ArtifactSnapshot包含服务生成artifact_id、workspace内相对path、SHA256 digest、size_bytes。capture(workspace,path)只读取文件快照；工作目录限制用于定位，不宣称是OS安全沙箱。检查读取一次实际字节，先比较原digest；不同为stale，无法读取为unknown。

Criterion为判别联合：text_contains(id,kind,text)；csv_rows(id,kind,expected非负整数)；csv_sum(id,kind,column,expected有限Decimal)；independent_review(id,kind,reason)。input明确，额外字段拒绝；不使用可执行表达式。CSV为UTF-8带可选BOM，必须有表头，无额外字段、缺字段或重复列名，金额必须有限。非法文件或检查器不能解析为unknown；合法文件不满足断言为failed；满足为passed。独立评审未提供始终unknown，不能走CSV/文本分支兜底通过。通过只适用于该判据和字节版本，不表示完整业务目标已达成。

CheckResult包含criterion_id、artifact_id、artifact_digest、checker_version、verdict(passed/failed/unknown/stale)、detail。单个检查不修改Task/Run或人的接受。产物缺失、过期、内容错误的独立反例必须覆盖。语义研究核查、代码行为测试及整体交付仍待后续包。
