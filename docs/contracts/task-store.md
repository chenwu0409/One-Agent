# TaskStore v1：任务事实持久层

后续增量以各领域契约及STATUS为准，以下表版本7描述为初期基线，当前schema11另含步骤/规划作业/监督记录及[委托解释会话](intake-sessions.md)。I02/I09事实字段的可读兼容、旧幂等形状及消费者详见[委托事实v1](task-facts.md)，事实字段切片未另改表版本或回填旧记录。

映射：G04/G06/G08 → S02 → W02 → I01；R01/R02/R05。本契约是内部存储接口，不是 v3 HTTP API，不能直接接受模型提供的身份或状态。

所有者 tasks/store.py；唯一类型 tasks/models.py。每个实例绑定一个由可信调用方解析的租户数据库路径，使用短连接、SQLite事务与user_version=7；不缓存跨租户实例。v2加入幂等请求表，v3加入需求草案，v4加入租约，v5加入Action，v6加入Delivery/Acceptance，v7加入Plan，原记录不改写；对象关系由事务入口校验，JSON字段不是数据库外键。调用方必须先完成鉴权，存储层不接受请求中的tenant_id切换身份。生产构造入口使用当前租户Settings.task_db_path；自定义路径只供可信内部与测试使用。

Task：服务生成 task_id；title非空；project_id可为null（尚未绑定项目）；current_revision_id指向本任务唯一当前版本；version正整数并随修订增加。Revision：revision_id、task_id、sequence、request_text、objective、supersedes_revision_id、created_at；服务生成身份与UTC时间，内容不可变。RevisionSpec 是本阶段结构化委托输入，原话与目标分开、constraints为字符串元组，criteria为非空字符串元组（必须至少一项），未知字段拒绝；结构合法不代表语义正确。来源、假设及详细 CriterionSpec 在 I02 扩展，不以默认值冒充完成理解。

Run：run_id区别于task/thread；revision_id固定；executor_version必填；checkpoint_key独立生成；status初值queued，只能按显式转换图变更；version用于并发比较。此包不派发任务，不实现 lease、动作或验证状态，Run ended不表示验证通过。

接口：create_task(title, spec, project_id=None)→Task；revise(task_id, expected_revision_id, spec)→Revision；create_run(task_id, revision_id, executor_version)→Run；transition(run_id, expected_version, status)→Run；get_task/get_revision/get_run返回对象，不存在抛NotFound；events(task_id)返回按sequence排序的事件。每次状态变更和事件写入同事务。revise时过期版本或create_run使用非当前版本抛Conflict；执行过的Run仍可引用旧Revision作为历史事实。无删除接口。

状态：queued→running/stopped；running→waiting_decision/recovering/ended/failed/stopped；waiting_decision→running/stopped；recovering→running/failed/stopped；ended/failed/stopped为终态。恢复同Run必须在非终态通过后续worker实现，不直接变更终态。新运行使用新ID。

错误：字段错误为Pydantic ValidationError或ValueError；不存在为NotFound；并发／非法转换为Conflict；未知库版本为IncompatibleSchema。SQLite异常向上抛出，不默认继续执行。写事务失败全部回滚。HTTP层在I02映射错误，不在本包虚构状态码。

持久化可重新打开读取；snapshot(destination)使用SQLite backup生成一致的独立副本，目标已存在拒绝。该接口供备份集成，尚不承诺多库同一时点一致性。v1没有破坏性迁移；未知高版本拒绝打开，不降级覆盖。

验证：并发修订仅一个成功、旧运行历史归属保留、非法状态与过期版本拒绝、独立数据库隔离、事务事件计数、重开及快照恢复。此包不证明公共恢复入口或真实任务效果已完成。

合并证据（v2 增量，2026-12-08，M3 段 2）：新增 record_merge_evidence(run_id, merge_id, evidence) 与 merge_evidence(run_id)。证据落 records 表，种类 RunMerge，标识 `{run_id}:{merge_id}`，写入用 INSERT OR IGNORE —— 只追加不覆盖，记录只追加的口径不变；读取按标识排序返回该运行的合并证据。证据形状（合了几份、发现什么冲突、按哪条规则合的）在产品层 `tasks/merge.py` 定义，评测层 import 同一份，不出现两套"合并证据"。运行库版本不变（复用既有 records 表），无破坏性迁移，旧记录不受影响。
