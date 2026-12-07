# 任务级自动评审 v3

状态：定义就绪，产品实现/验证按I04/REVIEW-AUTOMATION-DESIGN及RESULTS区分。G04/G05/G06/G08→S06/S07/S08/S02/S10→W07/W08/W09/W10/W13→I04/I06、M1/M2；AC-A02/A03/C01/C02/D05/V02/R02/R03/R04，DEV-03–DEV-10。只补任务控制，不另造模型循环。

## 所有者、实体与属性

S08拥有ReviewAutomation；records同租户保存，schema11不变，无删除/级联，权限run创建/推进/停止/恢复、read查询，原材料及授权引用仅同租户可见，不记录密钥。UUID automation_id由服务器生成。每TaskRevision/dry最多一个配置；新键不能重置预算，旧配置异参409，历史不覆盖。创建只配置，不调用模型。项目必须已绑定有效目录；无需先结束Run。Task改口/项目根变化不继承。

唯一结构定义verification/automation_models.py，OpenAPI从模型生成，不手写第二份schema。字段卡：

| 字段 | 来源、语义、约束及可变性 |
|---|---|
| automation_id/task_id/revision_id | 服务端身份/同租户Task及当前不可变Revision，非空，创建后固定 |
| project_id/workspace | 服务端从Task项目读取并resolve，非空固定；原生Run目录必须相同 |
| criterion_ids | 请求明确选择Revision内semantic_review ID，不重复1..20，固定、规范排序 |
| model_key/preauth_id/dry | 明确注册模型及有效预授权；dry严格bool缺省false，固定；演练/真实独立配置，演练不提供确定判断 |
| max_model_calls | 请求必填严格整数1..20；服务端ReviewAutomationPolicy.max_model_calls默认20、范围1..20，只能收紧创建值；固定，跨Run/材料/Job/恢复累计 |
| actor/created_at | 服务器主体及UTC时间，固定；不接受模型设置 |
| dispatch_wait_seconds | 服务端策略生成并冻结，严格整数30..86400秒，默认300；超时仅转待对账，不代表外部未执行、不重新派发 |
| version/updated_at | 从1起的严格正整数及UTC，每次实际变化增长；相同观察不写无限事件 |
| status/reason_code | active/needs_decision/stopped；程序原因，未发生判断不填成功 |
| owned_job_ids | 初始空，服务器追加，创建Job与归属登记同事务；不擅自接管人工Job |
| resume_tickets | 初始空，保存decision_id、明确新preauth_id、UTC；原授权不改，生效授权取最后决定，无次数重置 |
| observed_run_id | 可空，仅最近实际观察的Run，不冒充已验证 |

计数不复制易漂移账本：从owned_job_ids实际ReviewAttempt派生，claimed/response_received/unknown均占一次，只有明确not_dispatched不占。该次数保守限制派发机会，不等同实际金额。Job新增automation_id可空、旧记录缺省null；不可由公共CreateReviewJobRequest写。Job领取与所属配置状态、累计次数、Task版本及未完成执行/规划冲突检查在同一SQLite写事务；公共run入口也执行此门禁。金额/token/授权仍使用原modelcall+AuthorizedModel+Task预算，不重复结算。

## 接口

POST /v3/tasks/{task_id}/review-automations，operation_id=createReviewAutomation，201 ReviewAutomation；请求CreateReviewAutomationRequest(client_request_id非空≤200、expected_revision_id、criterion_ids、model_key、preauth_id、dry、max_model_calls)。规范化后同键同体重放；异参409，请求/响应同事务。相同Revision/模式的新键只返回兼容原配置，不创建新调用资格。

GET /v3/tasks/{task_id}/review-automations → 最新优先至多50；GET /v3/review-automations/{automation_id} → ReviewAutomation；均200，无派发。POST该对象/advance，空严格体，200 ReviewAutomation；同步单次推进、最多一次模型调用，重放/并发依Job领取排他，不因HTTP断开自动重发未知调用。POST /stop空严格体，200；停止及owned Job取消同事务，已发生/在途Attempt保留，不影响人工Job/独立Run，不声称撤销费用。停止终态不可恢复。

POST /resume，operation_id=resumeReviewAutomation，200 ReviewAutomation；ResumeReviewAutomationRequest(client_request_id、expected_version、preauth_id)。仅needs_decision且当前上下文/预算/授权已恢复、有剩余调用、无claimed/unknown结果时允许；原配置不覆盖、记录决定，同事务幂等/并发。明确failed不能重抽样；known invalid响应仅在固定Job与配置双上限内按有效授权自动重试。结构合法但unknown的语义判断不自动重抽，交人决定。

全部写需run、读需read，401/403鉴权，404不可见，409版本/状态/幂等冲突，422输入/业务约束，503存储；错误沿用任务ServiceError契约。HTTP/Local SDK/JS/工作台同义，不在GET或Web启动隐式运行worker。未知字段/数值字符串拒绝。

## 调度、停止与证据

advance先核对当前Revision、Task停止、原项目根、授权和预算；存在未完成Run/queued或running规划作业时等待，避免读取写入中材料。读取最新当前Revision已结束Run，按原方法实际材料创建Job。复用同材料已确定真实证据，包括failed；不重抽、不改挂原Job。人工未完成Job保持独立，自动化转needs_decision。新材料创建新Job，累计次数不重置。真实/演练证据优先规则沿用semantic-review-v2。

自动化只控制owned Job；公开resume所属Job必须通过配置门禁且授权与当前配置一致。已知无派发拒绝转needs_decision，禁止无进展自动刷调用；格式/引文错误可有界再试；结果未知/claim后崩溃不能自动重发；running超过冻结dispatch_wait_seconds转needs_decision，保留原claimed/预算事实，超时绝不释放或重发。其他任务继续。响应晚到保存原Attempt，停止后不发布确定证据。

每次已知评审终结用既有verify_predefined_delivery产生原方法Delivery；规则失败不被覆盖，人的Acceptance独立。只有明确配置覆盖该版本全部semantic方法、相关Job属于配置或已有同材料证据，RepairCycle唯一因verification_unavailable暂停且同Run新核验已known，才以automation身份稳定幂等决定调用原resume_cycle；原函数继续校验实际文件、轮次和其他工作，不直接写Cycle状态。

## 正反例及兼容

正常：显式配置→产物A评审失败→原修复流程产物B→同配置评审通过→原方法新Delivery，旧失败和未接受保留。未配置零调用；换Run/新材料/新请求仍共用上限；两worker至多一次领取；撤权/停止/改口/换根禁止新派发；人工Job不被停止或改授权；provider未知不重试；dry不声明真实通过。覆盖tests/test_review_automation*.py及旧semantic/repair/worker回归，实际执行另记。

新增records种类及ReviewJob可空归属不改变表版本，旧Job/SDK读取兼容；回退必须先停止配置及显式worker，不让旧版本worker忽略所属门禁继续运行。此包不含真实模型质量、任意代码执行隔离、供应商对账、部署或独立审核。


## 监督轮转游标增量（先定义后实现）

WorkerReviewCursor为S06技术扫描位置，不是Task/模型调用或业务完成记录。唯一服务器cursor_id=worker-review-scan-v1、after_automation_id为上次选中批次末尾ID（非空，游标不存在表示从头）。当前租户TaskStore.records以kind=WorkerReviewCursor、task_id空字符串存放技术元数据，无Task外键关系、不向普通Task事件流写扫描日志、不含凭据/材料。worker读active配置并按ID排序，以游标后继优先、末尾回绕，最多选剩余单轮额度；选择和游标推进同一写事务，实际推进仍走原Job门禁。两个worker可选不同批次，未知/停止/重放不增加调用资格。

游标跨进程保留，空闲配置不因毫无变化写新业务事件，且不能永远占据前N位。游标丢失只重扫，不改变Task/Job/预算或重发已领取调用。无独立HTTP/SDK写入口，无新表及schema版本；SQLite备份自然包含。该机制保证评审配置集合内轮转；持续超过总worker吞吐量的执行/修复负载不承诺实时调度，也不把个人底座声明为企业分布式调度器。验收使用多Task、limit=1、不同worker身份接续及真实模型计数，旧前N重复扫描应失败。


## v2：任务接续父级归属

ReviewAutomation.continuation_id为服务器可空字段，默认省略兼容原独立配置。父policy.review及review_automation_id与_prepare/_commit创建在同一事务绑定；_scope验证父启用/版本/项目/固定review模型授权及真实归属。人工配置不被自动接管。admit_job/check_active沿原入口追加父Task累计检查资格，未知照占/not_dispatched不占，所有调用仍Task预算。原公共create/stop复用事务helper，不另造评审循环。

父stop原子停止owned配置/Job；父交付通过后以continuation_delivered原因停用自动化，已确定评审事实不取消，不暗示用户接受。父暂停不授予新调用；恢复/修复按原累计资格，不用新配置刷样本。默认无父的已有API/行为不变。契约类型仍automation_models唯一，TaskContinuation字段/范围见task-continuation v3。


## v3：同父决定补权

父明确恢复复用原_resume_automation事务helper/AutomationResumeTicket；parent_decision_id为服务器可空引用，关联同一父决定，旧票据省略。原配置preauth_id保持历史，当前grant取最后ticket；父scope比较当前有效grant。普通公开resume仍只接受needs_decision且不能越过父；父决定可为active但原授权已撤销的配置追加明确新grant。未知派发、停止、语义unknown、上限耗尽拒绝。原owned_job_ids/Attempt/调用计数不变，queued原ReviewJob在实际领取时使用配置有效grant，已发生Attempt不改。
