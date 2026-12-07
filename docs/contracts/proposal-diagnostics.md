# 提案字段诊断 v1

状态：已实现有限结构诊断；工程证据见M1/B05-FLOW-RESULTS，不是实际模型纠正质量验收。B05 BATCH10的literal/output同名冲突及BATCH11的check缺path/criterion只有粗代码，现有有界纠正无法获知具体字段。G01/G02/G04/G05/G08→S01/S03/S06/S07→W01/W03/W07/W08/W10，M1/B05。仅新增私有恢复诊断，不改变公开Job/IntakeResult/API、原话/验收/授权、调用次数或校验强度。

## 唯一类型及语义

ProposalIssue由tasks/proposal_runtime.py唯一Record定义：code为固定枚举missing/extra_forbidden/type_mismatch/invalid_choice/constraint/invalid_json/ambiguous_input/invalid_plan；location为模型输出的有限字段定位，最多16段，每段为严格非负整数或≤80字符的已知schema字段/脱敏占位<field>；JSON语法失败可给line/column严格正整数，未测为null。不含message/input/ctx/异常对象/任意输入值，不放模型自报修复建议。

ProposalDiagnostic保留category/code；增加issues最多8项、默认空并序列化省略，旧schema1/2诊断继续可读，不为添加可选诊断升全库版本。原输入与失败响应/摘要保持不可变，issues只是对真实校验失败的程序派生视图，不代替原证据。不得以新诊断回写旧失败为通过。

## 生成与消费

只有原领域接纳已确定失败才构建诊断。生产者用原_plan_from_model/_proposal_from_model及Pydantic ValidationError.errors(include_input=False,include_context=False,include_url=False)；字段名白名单从唯一领域及能力input_model的生成schema properties取得，不手写另一份结构。区分器常量仅用于去除非字段的校验分支标记，未知动态键统一<field>。不复制业务验证或从自由异常文本猜错误类别。

Intake成对模型视图将canonical required_checks[i]定位转回criteria[i].check；旧canonical输出保留原定位。Planner projected literal/output定位从原JSON的显式映射重建，不能推断哪一种输入才正确；冲突分别指向两个输入源，字面值包装仅由既有原转换器生成。无法准确定位的领域拒绝仍只给固定粗原因，不能为了详细而猜位置。

公共内核admit允许返回ProposalDiagnostic/稳定不可恢复原因/null：已知可纠正失败仍按原资格与最多一次规则处理；控制/未知结果不因有issues而变成可重试。第二次输入附原响应和已保存诊断，原记录/指纹/冻结输入不改。旧ready第二次保留既有输入，不能重建后偷偷注入新字段。诊断保存在本租户私有ProposalAttempt，不进入普通错误或日志；用户问题/lookup仍有效，不能被字段纠正自动作答。

## 验证

建立BATCH10/11同型的输入源冲突与检查包装缺字段，检查第二次模型消息中实际包含对应路径、来自唯一校验器的代码且任务/验收不变。加入未知字段名/异常输入中带私密标记，确认诊断不回显；原私有response_text仍原样保存。多错误最多8项，路径16段及纯语法坐标有界。最后跑既有中断/并发/预算/人工决定和完整数据/研究链路；真实质量与独立审核仍未验收，不追加供应商请求。

覆盖边界：自定义业务/图/修复约束未提供结构化字段位置时仍返回粗invalid_plan/constraint，不解释任意异常文本，不宣称全部运行时约束都已转为JSON Schema。未知字段名可脱敏到<field>；这不是对其真实名称的推断。
