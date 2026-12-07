# 有界代码检查授权绑定 v2（实施中）

M2-P03，G04/G05/G06/G08→S06/S07/S08/S10→W07/W08/W09/W10/W13，AC-A01/A02/C01/C02/R01/R03/V01/V02。唯一类型verification/check_dispatch.py；沿原CodeCheckJob、isolated_checks、preauth和Task预算，不新建检查引擎/子额度。

## 定义与权限

CodeCheckScope是只读、不可变的未来检查范围：服务端读取当前Task/Revision/project、明确criterion、固定profile、该ArtifactRequirement完整摘要、原runner SHA和全部目标/辅助/回归/保护文件相对路径。字段非空，摘要小写SHA256，路径去重排序。没有运行或目标文件尚未生成也可计算；不读源码/不执行检查，不根据模型文本推断新方法。

CheckDispatchBinding(scope,preauth_id,max_dispatches严格1..20)进入接续policy，默认空省略兼容；必须与服务端重新计算scope完全相同，criterion唯一，单绑定和父累计上限共同生效。审批动作范围为check.bound.isolated.<task>.<revision>.<scope_digest>.*，仅批准此完整版本方法/runner/文件范围的未来材料。要求原grant明确包含此精确前缀范围；不使用check.isolated.*或全局*替代本次绑定。scope_digest排除grant ID和额度以避免自指；其中包含不可变需求、profile、全部文件与runner版本。

实际Job创建时程序产生DerivedCodeCheckAuthorization(continuation_id,scope,input_manifest_digest)，scope_digest及action从唯一类型确定性派生，action为该前缀加真实input_manifest_digest。派生对象只保存收窄证明，不能由API/模型提交；不另登记一份preauth或新预算。原preauth.reserve直接在同一父grant中预留该具体action，settle/revoke和剩余额度沿原账本，避免父子分别扣费或子授权绕过撤销。Task预算和跨版本接续累计检查资格仍有效，未知保守占用资格；不能凭新Job清零。

## 生产者和消费者

规划前GET /v3/tasks/{task_id}/check-dispatch-scopes/{criterion_id}（拟接通operation getCheckDispatchScope，read）返回CheckDispatchScopePreview(scope,authorization_scope)，后者严格等于该scope的父授权范围，用户据此明确注册原有grant并配置接续。没有授权就等待，不隐式创建授权。配置校验、Job创建/派发前再次校验当前scope、真实父归属、allowed产物范围和活动grant。Worker通过同一产品接续入口选择当前required_checks并运行原检查器；父/Job引用同事务，停止覆盖实际派发和运行取消回调。

TaskContinuation仅存code_check_job_ids，不拥有验证结果；S08仍从当前实际Job/材料/结算证明形成Verification/Delivery。派生scope/action与实际reservation一起可追溯；控制结束后历史已结算证据仍可验证，不依赖父继续active。新CodeCheckJob响应可增加服务器归属引用但不暴露源码/原始私有证据；旧无绑定Job仍按原精确manifest action处理。

## 接口/兼容和反例

GET不派发，不读目标文件正文，当前版本无该固定方法409、不可见404，鉴权沿read；字段schema由唯一类型生成。policy新增默认空，派生Job字段默认null且省略；原请求拒绝未知字段，原schema11不变，无数据批量迁移。API/两SDK/JS与原CodeCheckJob/接续阶段现已接入，当前待工程验证，不因类型/文档存在标P03完成。

必须验证：错误版本/criterion/profile/runner/文件范围拒绝；宽泛grant不能冒充明确绑定；未生成目标仍能准备范围；不同manifest产生具体收窄授权；原grant同时覆盖修复前后检查且累计扣一次/次；撤销/停止/并发末次额度/未知不重发；旧精确检查保持；实际坏代码→独立失败→产品修复→新材料复验→新Delivery，用户不逐Job串联。真实隔离执行和真实模型效果与离线替身分开。


累计资格的存储不变量：所有父配置引用的ReviewAutomation、ReviewJob和CodeCheckJob必须真实可达、归属一致且计数字段通过唯一类型校验。缺失、跨父/任务/版本或非法dispatch状态不能被忽略成零消耗；应抛出check_ownership_unavailable/check_ownership_invalid并停止新派发，原账本占用不释放。此为本v1实现过程对原DEV06/07/09的具体落位，不新增额度或降低验收。


## v2：补权和观察分责

原queued且从未claimed/预留/保存响应的owned CodeJob，可在父明确决定同事务更换相同scope的有效grant，保留Job/input/runner/派发次数并追加父决定引用。旧已完成结果不改grant。派发仍核对active父/当前grant/累计资格；原capture接纳使用独立observation模式，只允许enabled的active/needs_decision父、完整原归属/范围/版本，不能调用派发或创建新Job。该模式不以撤权/预算不足否定已经发生的已结算事实，停止/closed仍禁止确定发布。
