# Intake v4：需求解释草案

事实保真增量见[委托事实v1](task-facts.md)：SourceRef移动到tasks/models.py并从intake原路径重导出；IntakeProposal增加可选空non_goals；确认显式复制来源与可撤回假设到正式Revision。save_draft和confirm_draft按真实gaps复核就绪状态，不允许伪造draft掩盖待查证/待决定。未改变确认即非执行/授权语义。

G01/G05→S01→W01→I02；AC-T01。内部接口 interpret(request_text, sources, model, model_key, task_id)→IntakeResult。调用方提供可信资料、预算归属与模型；模型调用仅经modelcall，不创建Task、不批准动作。来源是模型可用输入，不代表自动核验所有来源真实性。

SourceRef包含source_id、location（路径或URL定位）、excerpt（实际取回内容）；引用ID唯一。模型输出IntakeProposal：objective、constraints、criteria、gaps。Gap含question、strategy（lookup/assume/ask）、impact（low/high）、reversible、assumption、source_ids。assume仅允许low且可撤回，并有明确假设；high一律ask，lookup优先查证不冒称已查询。所有引用必须来自调用方实际传入的source_id。

IntakeResult包含原话（调用方原文）、proposal或null、status（draft/needs_lookup/needs_decision/unknown）、detail。status由程序推导，不由模型指定。任何ask优先needs_decision，否则lookup→needs_lookup，否则draft。draft也不表示已授权或验证完成；后续仍需执行准备检查。无有效判据、解析异常、幻觉来源、过高影响假设都返回unknown，不补默认值。一次调用，无隐式修复循环；模型错误保留受控类别，原始敏感异常不进公共结果。

公开schema直接从intake.py类型生成；模型生成视图按下文v3投影并转换。已接真实单次模型和公开解释会话；当前固定样本未达到真实需求效果验收，实际结果见M1/B05-FLOW-RESULTS。自动资料查询尚未实现，离线脚本模型只验证分支与控制，不影响显式Task API。

存储增量：StoredDraft(draft_id、result、sources、created_at UTC)由TaskStore.save_draft保存，get_draft读取；只保存来源与草案，不创建Task、事件授权或运行。草案不可变，后续修订另存。schema3增量加入intake_drafts，旧对象不变；身份与租户仍由可信Store路径约束。不能直接把draft当作批准。

确认增量：confirm_draft(draft_id,title,client_request_id)仅允许status=draft，在同事务建立Task/Revision、draft.confirmed事件及幂等记录；同键重放返回原Task，异参或同草案不同键重复确认冲突。needs_lookup/needs_decision/unknown必须先得到新的已解决草案。确认只表示接受任务契约，不授予工具权限、验证通过或开始Run。事件object_id保存draft_id用于来源追踪。公开鉴权接口与SDK见task-api.md。

项目衔接增量（编码前定义）：ConfirmDraftRequest增加project_id可选非空字符串，缺省/null保持未绑定。确认使用当前租户已登记项目，不接收任意工作目录，不隐式执行；不存在/其他租户项目404，无权限仍403。TaskStore.confirm_draft增加关键字project_id=None，和Task/Revision在同一确认事务持久化，不事后改Task项目。已有Task的项目仍不可另选。

确认幂等payload沿用无项目时[title]，非空项目时[title,project_id]；同键改项目409。TaskStore.replay_draft_confirmation(draft_id,title,key,project_id=None)->Task|null在只读事务复核原请求，服务在当前项目存在性检查之前调用，因此原项目后来移除不破坏已成功确认请求的重放；原确认写入事务再次复核相同键与同草案唯一确认以处理并发。重放不授予访问已删除项目文件的权利，执行仍复核真实可用项目。首次确认由服务检查项目登记，Store内部参数来自可信调用方，不从模型草案取项目。

## v2：模型生成视图与服务端检查编号

公开IntakeProposal/StoredDraft/TaskRevision字段不变。模型专用schema由IntakeProposal唯一类型生成后移除required_checks各Criterion变体的id，只投影为模型可写字段，不手写第二份语义类型。数组顺序按criteria对齐；非空检查仍须恰好全覆盖每个判据。服务端适配只在全部检查都未提供id、结构为对象且数量与criteria一致时按位置分配criterion-1..N，随后执行原IntakeProposal、来源校验及RevisionSpec不变量。

原模型/夹具显式给出全部规范ID继续严格读取；显式错误ID、null、混合缺失ID不自动修复，缺项/错方法/未知字段/伪造来源仍拒绝。绝不对已保存的旧响应补ID追认通过。仅机械身份由程序生成，模型仍须判断目标、约束、业务口径、判据、方法与相应输入；类型常量不成为业务决定。schema11/API形状/草案确认及权限语义无变化，新描述和模型视图由代码生成。

## v3：模型判据与方法配对视图

仅LLM生成输入/输出视图变化，公开IntakeProposal/TaskRevision仍为原字符串criteria数组和required_checks数组。生成schema由唯一IntakeProposal.model_json_schema派生：criteria.items投影为{statement: 原字符串schema, check: 原ArtifactRequirement引用或null}，这两个字段均必填、额外字段禁止；顶层不暴露required_checks，各方法id仍由服务端生成。其余目标/约束/缺口/非目标及方法类型字段来自原schema，不能手写第二份领域约束。

正常模型输出示例：
```json
{"objective":"保存报告", "constraints":[], "gaps":[], "criteria":[{"statement":"报告包含事实", "check":{"path":"report.txt", "criterion":{"kind":"text_contains", "text":"事实"}}}]}
```
适配只拆成criteria=["报告包含事实"]与一项criterion-1检查，不增加/删减语义。需人工判断或没有方法时，每项check都为null，得到required_checks=[]，仍不因此变为已验证。配对项字段必须恰好statement/check；check不能含id；所有check非null且对象完整才按顺序生成ID并走原校验。部分null、顶层又提供required_checks、混合字符串/配对项、错类型、未知字段均拒绝，不复制/猜测/丢弃方法。

兼容：旧模型及已存DTO仍用字符串criteria和严格完整required_checks，不迁移历史、不改旧事实。v2完整无ID旧数组也可经原严格适配；显式错误/null/重复/混合ID仍拒绝。缺口和来源不变量不变，DATA-03 high-impact lookup失败未通过本修复放宽。v2身份职责保留，本节替代其“模型分开生成两个数组”的投影视图。

## v4：缺口策略条件进入唯一类型的生成定义

Gap字段不变，运行时既有safe_decision规则不变。Gap的JSON Schema元数据增加条件：impact=high时strategy只能ask；strategy=assume时reversible必须true，assumption必须存在、是包含非空白字符的字符串。低影响lookup/ask仍合法，ask不自动授予工具权限。assume的low要求由high条件共同约束。Prompt及配对模型视图直接消费同一类型生成的schema，不维护另一份策略。

此增量表达原已执行的规则，不新增业务限制、不改变持久化旧对象、不把high lookup自动改为ask、不因另一项已正确提问而放行整个非法草案。对规范字段类型的策略/影响/可撤回/假设组合分别用标准JSON Schema验证器与真实Gap校验对照，防止两者语义漂移；语义质量和自动查证仍未因此验收。schema11/API形状不变。
