# Task API v3.0：显式委托接入

显式执行器选择增量：CreateRunRequest.executor_version可选，缺省/null仍按plan_id选择既有plan-v1/legacy-v1；可显式选择langchain-v1候选。完整版本/计划兼容、幂等、执行和恢复限制见[执行适配v1](agent-execution.md)。不会自动迁移旧Run或替换默认执行器。

G01/G08→S01/S02/S10→W01/W02/W13→I02。该首版接口接收调用方明确提供的结构化委托，不声称已实现LLM需求理解或自动澄清。单一schema来源 tasks/api_models.py，复用领域RevisionSpec；OpenAPI由FastAPI生成。

POST /v3/tasks：CreateTaskRequest(client_request_id非空，title非空，spec:RevisionSpec，project_id可选)。项目必须是当前租户已登记项目，否则404；Task保存绑定，创建后不暴露更换项目接口。返回201 Task；不开始运行。未绑定项目的任务不能创建或接受项目产物交付。

GET /v3/tasks/{task_id}：返回200 Task；GET /v3/tasks/{task_id}/revisions/{revision_id}：返回200 Revision，必须属于路径任务。

POST /v3/tasks/{task_id}/revisions：ReviseTaskRequest(client_request_id、expected_revision_id、spec)。返回201 Revision；本接口明确应用已由调用方确认的结构化版本，不调用模型，不承诺在途动作已取消。含歧义的自然语言规划入口后续单独实现，不能借此接口绕过准备检查。

身份由鉴权上下文取得；写入要求run scope，读取要求read scope。服务自身显式切换identity租户，不能只依赖HTTP middleware；跨租户对象返回404。未知输入字段422；非法字段422；无scope403；不存在404；幂等异参/版本冲突409；SQLite或schema不可用503。沿用已有错误外壳，HTTP校验错误保留FastAPI字段定位，本阶段不声称统一v3错误体已完成。

幂等记录与领域写入同事务；key=(operation,client_request_id)，数据库租户隔离；规范化请求JSON相同返回原对象，原请求重放优先于当前版本校验；同键异参409。operation包含修订目标task_id，避免不同任务互相覆盖；记录暂永久保留，删除策略以后评估。内部调用允许省略幂等键，公共API必填。

消费者：任务客户端及后续UI。正例：重复创建只产生一个Task；修订后同请求重放返回同Revision。反例：同键不同title拒绝；其他租户不能读取；scope不足不能写；revision不属于task不可读。该接口不暴露通用SQL、状态直接写入、外部授权或模型成功状态。

草案增量：GET /v3/intake-drafts/{draft_id}需read scope返回StoredDraft；POST /v3/intake-drafts/{draft_id}/confirm需run scope，输入ConfirmDraftRequest(title,client_request_id)，返回201 Task。来源及草案只在当前租户可见；未解决草案409，同草案重复确认按Intake契约处理。SDK同名get_intake_draft/confirm_intake_draft。暂不提供默认付费的公开“生成草案”接口；草案由可信调用方interpret后save_draft产生。确认仅创建委托，不开始执行。

执行方式增量：POST /v3/runs/{run_id}/execute 的 ExecuteRunRequest 新增 execution_mode，可选 "parallel"（缺省）或 "serial"。parallel 是常规方式（计划里声明的不同分支同时做）；serial 用**同一份计划**强制串行（车道一条接一条、车道内仍按序），步骤与产物与 parallel 完全相同，只是不再重叠——它是协作收益的内部对照。非法取值在请求校验处拒绝（422）。该字段只对 plan-v1 生效，legacy-v1/langchain-v1 忽略它（其执行方式由执行器决定）。详见[并行分支与合并契约](parallel-execution.md) 第七节。
