# I01 开工记录与实现范围

授权：用户明确要求持续实施，无重大变更自主推进。规约 DEV-ROOT1.2、TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2，均来自未提交清单；HEAD18d0233，保留I00与此前所有差异。

G04/G06/G08 → S02 → W02 → I01/M1。正常例：任务修订后新运行用新版本，旧运行仍指向旧版本；失败例：两个调用按同一expected_revision修订，只能一个提交。契约见 docs/contracts/task-store.md；类型唯一来源 tasks/models.py。

第一实现段仅内部 TaskStore，未接HTTP、LLM、worker或动作。SQLite通用records表存类型化JSON；对象关系由事务入口校验，不宣称数据库外键已约束JSON字段。后续需要查询和约束时可迁移为专用表，不改业务身份。所有写入在BEGIN IMMEDIATE中完成。schema版本未知拒绝；未迁移真实数据。

新增 Settings.task_db_path 使用现有租户state_dir，无新增环境参数。snapshot使用SQLite backup生成独立副本；backup.py 对 state/task_runtime.sqlite 使用一致性快照，排除其 WAL/SHM 文件，重新计算清单哈希。多库同一时点一致性仍未保证，不能据此整体恢复验收。

输入定义限制：RevisionSpec至少一个文字判据，详细来源／假设／CriterionSpec在I02扩充，现阶段不冒充完整Intake。内部实体服务端生成身份；无删除或任意SQL写入口。错误、状态机和并发行为见契约。

验收：AC-D03/T02/M01的存储前提，不能称公共API场景通过；O04/O08尚无目标效果。回退仅停用尚未接入的模块，保留新数据库，旧运行逻辑未改变。
