# 规划提案有界恢复 v4

状态：代码已接入，定向与故障验证以M1/B05-FLOW-RESULTS实际记录为准，不是M1验收报告；原单次PlanningJob缺省行为保持。G02/G04/G05/G08→S03/S06/S07/S02→W03/W07/W08/W10/W13，I05/I06/M1-B05。开工依据及完整失败证据见M1/B05-DESIGN“下一开发段”；planning-jobs v7及契约索引登记本增量；旧字段/指纹/任务数据兼容。

## 责任与兼容

One Agent控制器决定是否有资格纠正；模型只返回新的PlanProposal，不调用工具、不修改授权/目标/验收。复用原AuthorizedModel、modelcall、Task预算、Plan验证与原子发布，不复制第二个执行器或预算账本。

CreatePlanningJobRequest.proposal_recovery，枚举none/one_correction，缺省none；PlanningJob冻结同值。旧Job缺字段按none；none请求/响应序列化省略该默认字段，保持旧严格客户端的缺省JSON形状，显式one_correction只由理解该新契约的客户端使用。普通旧请求指纹省略none，不能因新字段默认值改变旧请求重放；显式one_correction是该请求允许至多两次模型派发的选择，不等于已有preauth必定足够。不得由模型、后续请求或配置热更新扩大已冻结次数。外层SDK/UI应显示调用边界，但不要求每次纠正另找人审批。旧none路径单次语义不变。

## ProposalAttempt实体（唯一类型tasks/proposal_runtime.py）

现行共享实体/版本兼容以[提案恢复公共内核v2](proposal-recovery-runtime.md)为唯一来源；规划Adapter位于tasks/proposal_attempts.py，复用同一派发/响应/恢复控制，Intake没有第二个循环。本节旧job_id指规划owner_id兼容名称，schema_version现为2并可读1；规划ID仍不变，Intake版本不得充当TaskRevision。

归S06持久事实，服务器写入records(kind=ProposalAttempt)，不新建并行队列表。attempt_id由job_id+固定序号确定，序号严格为1或2；同Job/序号唯一。job_id/task_id/revision_id/model_key/preauth_id从原Job取，不接受模型指定。schema_version=2（旧1兼容），created_at/claimed_at/received_at/finished_at由服务端UTC记录，未知时间null，不补造历史。

input_messages保存该次实际发出内容的结构化副本，input_digest对规范序列化内容计算SHA256；同时记录planner_protocol_version、能力版本/生成schema摘要及来源Revision。原始输入、response_text与材料同敏感等级，仅本租户数据库/备份持久保存，不在普通日志、错误体或默认Job响应返回，不包含环境凭据。response_digest为实际正文UTF8字节SHA256，只在收到实际正文后计算；不能用模型生成的ID或摘要作为权威依据。

status=ready/claimed/received/invalid/admitted/unknown。ready尚未领取；claimed仅证明本地派发权已持久领取，不证明供应商收到；received说明本地已持久保存完整可采用响应及已知结算事实；invalid说明原输入下确定不符合结构/计划契约；admitted说明原Plan发布已提交；unknown表示控制、派发或结算事实不足、截断等，不能作为纠正资格。仅received有待确定是否可接纳的完整正文；invalid保留原正文/错误；unknown可保留实际返回文本但不采纳。admitted绑定真实plan_id，其他状态不默认有计划。

metering_state=not_recorded/known/offline/unknown；input_tokens/output_tokens为实际返回严格非负整数或null，未知不填零；offline明确是合成测试证据，不算真实用量。沿原权威账本记账，这些字段只记录该响应的计量证据，不另做扣费。上下文指纹同时绑定非密钥模型配置（模型名/供应商/资源/价格与端点身份），变化暂停，不将api_key写入或指纹化。

diagnostic含程序定义category和稳定code；可选issues由[有限字段诊断](proposal-diagnostics.md)定义，实际字段来自原解码器和唯一schema，未知业务位置仍粗原因。原消息/输入值/ctx/异常文本不进入诊断，公开Job不新增这些私有字段。控制错误继续原modelcall固定kind，不因诊断可读而获得重试资格；不获取模型隐含思维链。

## 持久协议与恢复

1. 首次在Job领取事务内准备序号1。领取Attempt与其claimed状态同事务；仅ready可领取。已有claimed无持久响应时，重启/并发观察不能再次调用，不自动创建序号2；Job保持原未知结果等待边界。旧Job无Attempt但已claimed时只按planning-jobs v4对账，不补造“没调用”。
2. 模型调用逐次经过原预算预留/授权/停止/上下文/版本检查。响应先保存received或unknown，再做解析与接纳。结算失败、截断、取消、任务修订、存储故障、未知供应商结果不触发纠正。不得释放未知费用后继续。
3. received重启可直接重验已保存正文，无新模型调用。接纳仍要求当前Revision、原Job、能力版本/输入身份兼容；当前实现协议不兼容时明确暂停，不按新schema静默解释旧响应。成功复用原create_plan稳定键、Plan/Job/事件同事务发布，并将Attempt admitted与该发布原子关联；不能先写Job成功再补Attempt。
4. 仅完整响应的确定json/schema/input_binding/plan_admission失败可写invalid。无有效Plan副作用且序号1、策略one_correction、控制仍允许时，同事务创建序号2 ready。并发判定必须重新读原Attempt状态，不能创建多个序号2。序号2输入重建原有效委托/能力schema并附前次原正文+诊断为不可信数据，不把原正文当新用户指令。无工具调用、不改验收、不扩大权限。实际派发仍检查原有效预算/授权，不因“已经允许纠正”跳过。
5. 序号2再次invalid或完全相同响应，无新一轮；原Job终结unknown并说明已达纠正上限，保留两次失败和真实消费。正常有效计划仍不代表执行/验证成功。失败响应不得被事后修剪为“原模型正确”。
6. POST同键重放仅在显式one_correction策略下允许推进原已准备的安全阶段；原票据不变，GET永远纯读。单次none、已终态、取消、未知派发均不重调模型。现有修复周期继续原单次策略，除非其契约明确增加同样可见的选择；不能借本功能把旧周期轮次重置。

## 显式接续入口

POST /v3/planning-jobs/{job_id}/advance（advancePlanningJob），run scope、无覆盖请求字段，200原PlanningJob。仅冻结one_correction的Job可推进；none返回409，终态同一Job幂等返回，claimed无响应只返回原running。跨租户404、权限403/401、状态/输入或协议冲突409、存储503。现有POST同键重放可同义推进，GET纯读。该入口只推进原预备阶段，不新建Job/预算或扩大策略；HTTP/本地SDK/JS与工作台提供同义操作，不要求用户重新提交任务或另找原幂等键。

## 验证与放行

先离线：非法完整响应→一次纠正合法→公开计划/原生工具→实际产物原判据→Delivery；统计原始失败不可变、总模型2次、同任务预算、Plan唯一、权限未扩展、未代用户接受。反例为两次非法/同文、预算或preauth不足、撤销/停止/修订、能力schema改变、截断、未知调用、事务故障。对每个claimed/received/invalid→下一ready/Plan发布窗口注入进程退出；恢复不重复派发，真实并发仅一个领取者。旧none请求/Job/指纹与现有repair周期保持兼容。

公共输入类型、OpenAPI、两SDK、JS、工作台、Job序列化、记录备份与定向测试须同步；只做类型校验或假模型成功不能声称M1达成。实际新增模型评测须另冻结协议与预留，沿72654/100000，不能修改旧BATCH7–11或循环抽样求通过。当前本稿没有新增真实调用授权或支出。

兼容与回退：数据库schema11不变，records新增kind不迁移旧行，Task/Run查询按原kind读取；既有租户整库备份覆盖这些记录。回退时停止新策略的推进，旧代码不能执行或默认为none重发此类Job；none旧Job仍沿原兼容路径。尚未在真实用户库运行迁移或备份恢复演练。


## 单次修复提案的持久响应增量（2026-12-03）

实际REPAIR1只有一次none修复规划，模型消费10229但提案被拒，旧单次路径未保存正文，只剩粗错误。此增量只影响今后repair_delivery_id非空的none规划Job，普通none规划/Intake不迁移。沿公共ProposalAttempt schema2和同一驱动，不另建记录/账本/重试器；none最多一条记录、最多一次调用，额外第二条视为损坏，invalid按原错误终结，不能准备纠正输入。one_correction及其两次上限不变。

修复none响应先保存received/unknown和实际正文摘要/计量，再走原完整验证与Plan+Job+Attempt原子发布。接纳失败保留私密正文及脱敏诊断，公开Job/请求字段/指纹与none advance409不变。收到并持久保存正文后内部reconcile可复验，不重复模型；claimed无响应不重发。旧none修复Job无Attempt则沿原已提交计划对账，旧unknown终态不会因新代码重开或补造正文。实际旧REPAIR1保持失败，无法补回旧供应商响应，不复跑。新证据限本租户库/整库备份，不进普通日志/API。

对应G02/G04/G08、W03/W08/W10、AC-L01/R01/E01；工程与实际模型效果分别记录。此次增量不是增加第二次纠正授权，也不是将单次提案成功等同交付通过。
