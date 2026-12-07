# 监督后的自动预定核验 v4

G04/G06/G08→S06/S08/S02/S10→W08/W09/W10/W13→I04/I06、M1；R01/R02/R05/R06，AC-D05/V01/V02/R01/R03，DEV-03/04/05/06/09/10。唯一类型verification/automatic.py；实际纠偏依据与结果见[M1闭环清单](../eval/one-agent-upgrade/M1/CLOSURE.md)及[结果](../eval/one-agent-upgrade/M1/RESULTS.md)。Criterion/Delivery/语义证据各自沿原唯一契约，不复制schema。

## 核心语义

显式核验读取当前全部预定产物和执行控制事实，历史查询返回原版本记录。产物A通过后换成B，新核验不能重放A的通过；A的Delivery/Acceptance仍不可变。保持同输入请求幂等，不以修改历史解决过期证据。

`verify_predefined_delivery(store,run_id)->AutomaticVerification`为受信任同步内部接口，只使用当前租户TaskStore。Run须ended；当前Task版本、停止状态、项目根/固定执行目录、已派发Action及其实际回执/结算均须合法，方法来自不可变Revision.required_checks。未配置方法记not_configured，不猜对象/预期。相同客户端监督请求仍重放原观察；新监督请求才检查当前事实。GET或读取旧Delivery不触发模型、工具或重新核验。

核验只读项目预定产物，经原文件/控制路径保护；模型、业务工具、外部提交或人Acceptance不会因本接口发生。普通read_file授权不能绕过Verifier的专用边界，反之亦然。已配置plan-v1 worker可在既有推进时触发核验；不承诺终态worker持续监视所有外部文件变化。

## 实体与属性

AutomaticVerification由S08拥有；服务器生成verification_id，固定run_id/task_id/revision_id，schema_version=1，UTC created_at。status=recorded/blocked/not_configured；delivery_id/verdict可空，空表示没有已记录判定，绝非默认passed。recorded必须有实际Delivery且reason_code=predefined_checks_recorded；verdict=passed/failed/unknown/stale来自真实checks聚合；blocked/not_configured不得声称交付或判定。not_configured仅对应verification_methods_missing。

evidence_basis可空字符串，旧记录缺失为null；新核验使用服务器生成basis。review_job_ids缺省空，只是证据引用，不授予评审通过。旧数据没有记录这些字段时不据此推断已评审或零成本。类型冻结且extra=forbid；身份/判定/时间/basis禁止客户端或LLM填写。数据与任务同租户、同保留策略，无独立删除接口，原因中不保存敏感文件正文。

VerificationHead仅是可更新选择索引：head_id=verification-head:<run_id>、run_id/task_id/basis；指向requests中的原不可变核验结果，不能拥有另一份可改写判定。相同basis不制造新选择事件；换basis才更新最近明确核验的结果。恢复相同旧材料时可重新选择其有效原记录，不依靠插入时间把后来的错误永久盖在其上。

## 当前材料与控制证据身份

确定性路径为material-v1:<SHA256>；含semantic_review的方法为semantic-v1:<SHA256>。摘要覆盖当前Task版本、停止/项目/Action/回执/结算可用性及**全部**预定产物的规范路径/digest/size/方法；混合方法不能只看语义评审文件而遗漏规则产物。v4同时纳入CsvSalesSummary明确引用的原始数据路径/digest/size；原数据改变而报告不变也必须生成新basis，检查保持stale，旧历史不可覆盖。语义路径另含匹配的ReviewJob/Attempt与实际判断，完整规则见[语义评审](semantic-review.md)。

捕获ID和本次读取时间不进入basis，避免相同输入被当成新证据；无法读取或控制不可用用明确程序原因，不能用默认空对象匹配旧passed。基于旧或新缓存选择前仍复核材料一致性，核验读后basis改变拒绝发布；目标变化/停止已明确时可记录对应当前阻断结果，不能发布旧要求下的新passed。文件系统与领域库没有原子快照承诺，接受前仍须核对实际摘要。

内部operation=automatic_verification:<run_id>，请求键为basis、载荷{}；Delivery键=automatic-verification:<basis>:<run_id>。同basis的读取/写事务幂等、并发只保留一个核验/交付，状态及事件同事务。过程在Delivery提交后退出，再次纯核验复用原Delivery，不重发模型/业务动作。旧v1 operation/key/Delivery不迁移、不覆盖；无Head的GET仍可读旧v1，新显式核验选择当前材料basis。schema11及公开字段不变，旧请求直接重放仍得到其历史值。

## 判定、错误与恢复

先确认动作事实：所有Action须succeeded，回执路径是服务器指定位置、摘要与JSON action_id正确，原reservation已settled且outcome=succeeded并匹配真实scope。未知效果、缺回执、坏回执、缺结算先blocked/对账；文件看似正确不能掩盖执行不确定性。

按Revision原方法调用create_delivery重新读取实际对象，任一failed优先，其次stale、unknown，全部passed才passed。规则失败不能被模型赞同覆盖；IndependentReview无证据保持unknown。接受仍按[Delivery契约](delivery.md)绑定具体清单，不继承旧Acceptance。调用前Run未结束抛Conflict，不持久化会污染后续合法核验的临时结果。

Reason唯一Literal仍在automatic.py，涵盖停止/要求变化/项目不可用或换根、动作/回执/预留待核对、控制不可用、路径拒绝、产物不可用。错误沿既有服务映射；存储/模型自检异常不能兜底为成功。此接口可安全重试纯读，但不进行无限模型修复/业务重发或补偿，不授予新的权限/预算。

## 公共消费者与案例

GET /v3/runs/{id}/automatic-verification，operation_id=getAutomaticVerification，read scope，200原最近明确结果或null；401/403鉴权，404不可见，存储错误沿原503；不新增写参数/任意路径/后台付费。HTTP、两Python SDK和JS读取同一AutomaticVerification。没有结果返回null，不能默认成功。查询返回的是该Delivery版本的历史事实，不是持续文件监控。

正常：A金额30.50通过→B金额32.50→新supervise/显式核验得到新Delivery failed，旧Delivery仍passed；修回A同字节可以复用旧有效basis。反例：语义报告不变而规则CSV改变，不能沿旧语义basis重放；缺文件恢复后可按当前材料核验；控制回执损坏后不能借旧passed放行；真实进程重启后旧历史可查且B必须复验。测试tests/test_verification_material_refresh.py/test_automatic_verification.py及旧semantic/repair/worker回归，真实效果/独立审核另记。

本契约不等同M1目标通过，不提供代码执行隔离、联网来源真实性核查或任意外部补偿；这些保留在M1阻断清单，不扩写成通用平台工程。
