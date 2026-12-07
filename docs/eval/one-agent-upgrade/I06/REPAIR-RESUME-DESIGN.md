# I06 修复周期人工处理后接续与冲突：开工记录

2026-12-01，用户恢复持续目标。完整读取AGENTS/DEV-ROOT1.4及现行TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2规定章节，修订未变；HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，全部修改/untracked保留。上轮1039通过是基线，不覆盖本增量。

G04/G05/G08（兼G02/G06）→S02/S05/S06/S07/S08/S10→W07/W08/W10/W13→I06/M2；R03/04/05/06，DEV-03/05/07/09，AC-A02/C01/C02/R01/R03/R04/L01/E01、O04/O05/O08。现状证据：repair.advance_cycle对needs_decision立即返回；_create_job/_create_run的未完成工作Conflict未投影到周期；claim_recovery不接受已配置queued，原授权撤销后无法经同Run明确补权。工作台无周期resume消费者。

定义先行：repair-cycles v2增加只读阻塞阶段/原Run版本/冲突对象快照，以及POST周期resume的幂等请求（expected_version/client_request_id）。冲突判断与Job/Run创建同事务；只记录并等待，不取消/接管独立工作，不消费新轮次或模型。恢复周期是纯状态操作，不换模型、授权或次数上限：冲突需已解除；执行等待需原派生Run经既有明确恢复入口产生新进展、完成且动作结果可核对。未知模型调用、轮次耗尽、取消/旧要求等不能通过resume重置。

普通Run恢复扩展到已明确配置的queued plan-v1，仍要求预期版本、有效当前Revision、已知动作、精确授权及预算网关；新RecoveryTicket保留明确补权，不修改旧ExecutionConfig。该扩展补上“尚未派发就因授权不可用而暂停”的正常路径，不开放legacy/官方恢复。后续派生Run仅继承本周期当前Run最近明确恢复的工具授权引用，并逐动作复核，白名单/工作目录保持原范围。

正常例：旧写权限撤销→周期暂停且零新写入→用户选新授权恢复原queued派生Run→同Run完成→带预期版本恢复原Cycle→原方法复验，仍第1轮、原Task预算。失败例：只有重复点击/未知Action/未知模型结果/目标改变/轮次耗尽，拒绝接续；并发重复恢复只返回原状态，不增加模型、Run或Action。另一未结束Job/Run则列明阻塞对象，解除后显式resume沿原阶段继续。

实体唯一类型仍tasks/repair.py及api_models.py；schema11不增表，旧Cycle新增可空/空字段有保守兼容门槛；API/两SDK/JS/UI同义。回归包含实际失败文件与权限/调用计数、冲突对象不受干扰、请求重放/异参/版本/取消竞态、同Run补权、旧JSON。仍不运行付费模型或部署，目标效果与独立复核未完成。
