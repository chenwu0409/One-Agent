# I03 任务模型预算原子预留：实际证据

2026-12-01，HEAD18d023310f1c204dd569a1d09828f6eb08b88a32。现行源修订未变，全部既有改动保留且未提交。对应BUDGET-DESIGN.md及contracts/task-budget.md，G05/G03/G04/G08→S07/S05/S06/S10→W07/W08/W13。持续授权内的临时目录离线开发，不部署、不调用付费模型。

变更→契约/DEV→实现→证据：

| 变更 | 约束／实现位置 | 实际证据 | 未覆盖 |
|---|---|---|---|
| 同Task并发费用/token预留 | DEV-06/07/09；budget.py、filelock.py，原JSON+跨进程锁/原子替换 | 两真实进程抢只容一份预算，仅一个invoke；三进程75笔计量不丢失；进程退出71后held保留；旧JSON/租户/备份恢复 | 供应商超规格或变价、任意宿主代码 |
| 真实usage结算与未知隔离 | DEV-03/05/06/09；modelcall、BudgetReservation | 同actual重放不重记、异参拒绝；缺usage/超界/超时unknown不释放；账本失败不派发或不采用正常结果；有限预算缺Task身份拒绝 | 已有未知尚无通用账单对账接口；全局租户滚动限流非原子 |
| 父子工作及收尾共用预算 | DEV-07；subagents/graph/delegate、graph、runtime_ctx | 真实主图绑定业务父身份，换子任务ID/线程不另起账；只容1次时工作后收尾blocked，容2次时结构化收尾正常；无重复Task记账 | 不等于专业执行器/并行编排已完成；子工具旧边界并未借此升级为OS隔离 |
| 无隐藏供应商SDK重试 | DEV-09；models.build_chat_model(max_retries=0) | SDK及root_client均为0；httpx.MockTransport返回500，实际请求只有1次 | 自定义适配/供应商内部行为须另验证 |
| 保留小额费用与展示未知 | DEV-06；observability.cost_of(round_cost=False)、budget、CLI | 小于百万分之一元的实际折算消费不舍入为0；租户摘要包含未产生usage的held任务、CLI明确预留非实际 | 工作台尚无逐预留详情；历史已舍入的精度无法重建 |

最终关联命令（独立临时AP_HOME、AP_MAEF_OFFLINE=1）：

`.venv/Scripts/python.exe -m pytest tests/test_task_budget_reservations.py tests/test_task_budget.py tests/test_subagents.py tests/test_control_failure.py tests/test_models.py -q -o faulthandler_timeout=30`

**77 passed in 20.67s，exit0**。该版本完整隔离离线回归**1080 passed in 389.18s，exit0**。之后补上“无上限调用的未知定价保留、再启用金额预算不得按零放行”，上述关联命令新增用例后**78 passed in 15.62s，exit0**，最终完整隔离离线回归**1081 passed in 322.96s，exit0**。此前预算/Planner/Intake关联50项、子图/父预算57项、供应商单次请求1项均通过，但不替代最终关联或全仓。开发文档检查及git diff --check通过。1081运行启动后I04新语义类型/读取校验又有独立增量，不由1081覆盖；见I04当前记录。

过程反例如实保留：首次合成小窗口测试沿用了16,000输出预留，11项在上下文门槛前被挡（未到预算代码）；测试显式设置20后通过。两次普通权限下含本机HTTP的组合测试长时间无输出，被明确中止，未计通过；后续隔离临时环境、允许本机HTTP的上述关联回归通过。首次本增量完整回归进行中查出旧子图两处直接invoke，主动中止并完成收口后才重新完整验证，没有拿中止结果当全仓通过。

兼容边界：schema11无变化；原JSON tasks及查询字段保留，新增reservations与占用信息。exceeded可能表示预留/未知不能继续，不表示实际已花超；金额精度保留不等于供应商账单核实；新在途账不支持旧软件降级执行。保守预留使用完整登记窗口/输出上限，可能比实际请求需求高，不使用估值伪称确定上界。默认阈值全0不新增真实预留；已知unknown不得靠关闭或reset抹除。真实任务效果、M1/M2和独立审核仍未验收。
