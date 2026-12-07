# I02/I09最小事实保真增量

2026-12-01，DEV-ROOT1.4及现行清单修订未变，HEAD18d0233及全部未提交差异保留；连续实施授权，不付费评测或部署。G01/G08→S01/S02/S09→W01/W02/W11→I02/I09最小接入，DEV-01/05/06/07、R01/R09、AC-T01/T03/P01、O01/O08。

实际缺口：intake.SourceRef与Gap存在并可持久化，但TaskStore.confirm_draft只复制request_text/objective/constraints/criteria；assume允许确认却未进入Revision，来源只能靠追查历史draft.confirmed事件。planner发送Revision完整JSON仍缺这些事实；legacy与官方适配还手选四个字段。重启/换模型后看不到初始业务假设，可能在错误口径下执行。

先定义docs/contracts/task-facts.md，再实现唯一模型、确认转换和执行上下文。正常例：草案引用来源s1并明确使用可撤回假设，确认后重开库、拟订计划及两种模型执行均看到原话/来源/假设。反例：伪造来源、重大不可撤回假设、空说明或重复身份拒绝；确认不会把假设变为已验证事实或自动授予权限。

范围：SourceRef类型移到tasks/models.py，intake仍导入并重导出同一类型；RevisionSpec增加缺省空元组source_refs/assumptions/non_goals。新定义Assumption只允许low/reversible=True并保存question、statement、source_ids及稳定本Revision内ID。旧JSON缺省空表示未记录，不表示无假设或已查证。无数据库表迁移，旧空字段请求幂等payload必须继续旧形状；新增非空事实改变请求内容并冲突。确认从原草案sources与assume gaps显式转换，不从摘要推断；旧确认幂等响应不变，旧Revision不回填猜测事实。

规划已消费完整Revision；两种执行器改为同一Revision完整JSON上下文，材料仍是不可信数据且不授予权限。按实际模型输入检查，不只断言store里有字段。此最小增量不包含自动lookup/澄清解决/公开付费intake、结构化Criterion语义验证、按需原始材料检索或全量I09压缩保护；缺口保持可见。I07官方版本显式选择已验证后使用，不取代旧路径。

证据要求：旧存储/确认/幂等兼容；源引用/假设反例；同一来源类型身份；重启后事实不丢；Planner/legacy/官方实际模型输入含当前版本事实；中途改口后的旧Run不继续；全仓相关及必要回归。行为通过不代表语义抽取效果或独立审核通过。

后续项目确认衔接：来源保真完成后发现确认链路固定Task.project_id=None，无法执行。沿用I02/M1、G01/G08/S01/S02/S10/W01/W13，按intake.md先定义可选project_id/原请求重放优先语义，再补ConfirmDraftRequest、Store确认事务、鉴权服务及现有SDK消费者。默认无项目和旧幂等payload不变，项目必须本租户登记；确认仍不自动创建Run/授权。验证确认→重启读取项目→显式授权离线执行，非法/跨租户项目拒绝、同键变项目冲突、项目删除后原请求可重放但执行拒绝。无数据库迁移，无部署或真实模型调用。
