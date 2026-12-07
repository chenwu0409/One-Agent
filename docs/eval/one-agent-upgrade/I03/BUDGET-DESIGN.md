# I03 任务模型预算并发预留：开工记录

2026-12-01。DEV-ROOT1.4，TARGET-MAP1.1/IMPLEMENTATION0.3/DOMAIN-TERMS1.1/CONTRACT-RULES1.1/ACCEPTANCE1.1/TECH-CONSTRAINTS1.2未变；已核对现行入口与实际代码。HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，全部已有差异保留。基线1050项完整离线通过；修复在途/接续14项另通过。

G05（辅助G03/G04/G08）→S07/S05/S06/S10→W07/W08/W13→I03/M1及I08前置；R03/R04、DEV-05/06/07/09、AC-A03/C01/C02/R03及O05/O08。持续授权内进行离线实现和临时目录合成测试，不部署/真实外部写入/付费评测。不是修改上限或授权策略。

现状：budget.check与record分离，JSON仅进程内RLock，record吞写入失败；并发进程会重复放行、丢账。modelcall是主图/子图/Planner/Intake/官方适配共用入口；AuthorizedModel另管预授权调用次数，不能替代同Task多授权/多Run的费用上限。

调用点复核修正：旧subagents/graph.py实际有两处直接invoke及独立check/record，不能按上句历史认识算已收口。本增量一并将工作与收尾接入modelcall，保持父任务预算身份、子图线程与原角色/工具边界，移除重复记账。诊断连通性ping及显式评测probe是非委托入口，本包不宣称它们已有Task预算；未运行这些真实调用。

定义先行见contracts/task-budget.md。保留原租户state/task_budget.json及tasks累计；增加类型化reservations，跨进程文件锁+原子替换保护所有读改写。旧账无预留视为空，损坏不按空处理；未知结果不自动释放。公共预算查询追加预留/未知信息，原spent仍只表示已知实际用量。原有备份包含JSON；锁文件无业务状态，不另建数据库/迁移。

按登记ModelSpec的完整context_window与max_output分别保守预留输入/输出，费用按输入各缓存档最高价格与输出价估算；不用文本估算声称严格上界。未知规格拒绝有限预算派发；远程运行时零价不是免费，有限金额预算拒绝无定价。预留只是基于登记规格的本地控制，不承诺供应商遵守规格/报价、无隐性计费或宿主恶意配置。若实际返回越过预留，保留实际消费与unknown阻塞，不宣布成功或自动追加额度。

调用边界：原停止/上下文/租户/Task检查→原子预留→再查停止/preflight→invoke→真实usage结算。明确未派发的preflight失败释放；任何invoke异常/进程死/usage缺失保持unknown/held，不以超时没结果当零。默认上限全0不新增预留；已有未知仍阻止调用，不允许靠关闭上限绕开未对账事实。可信离线模型不占真账；原已花到线检查仍保留。

查证新增风险：models.build_chat_model原max_retries=2会在统一入口内部隐藏多次请求，与单次预算预留及未知不盲重发不一致。改为0，由任务层掌握重新尝试；实际SDK实例和root_client均检查为0。注入的自定义模型适配必须遵守同一无隐藏重试契约，不宣称可约束任意宿主代码。

1080项全仓通过后再次查证：无上限时无预留的未知定价仍沿旧cost_of返回0，后续启用金额预算会误当已知。补record(cost_cny=null)与tasks.cost_unknown_calls，模型统一记账保留未知；旧缺省字段为0但不反推历史定价已核实。该后补差异不由1080覆盖，另跑关联与完整回归。

正常例：同Task跨Run多授权、两进程竞争只容纳一份的预算，仅一调用进入；真实usage少于预留后释放差额，后续可用余额。失败例：已写预留后进程死亡，下一进程看到held不会清零；账本写失败发出次数0，结算失败不交正常结果。reset拒绝清除held/unknown，不能借管理入口抹除在途消费；无在途时保持原重置语义。

测试核对实际调用次数、合成usage与预留金额、两个真实进程竞争/丢账/死亡、旧JSON/租户隔离/备份、默认关闭兼容、模型异常/缺失usage/越界/preflight撤销。模型价格及窗口用合成固定规格，不验证供应商事实。消费者：budget CLI/tenant_summary/RunView附加字段、execution工具和supervision继续使用check；不新增模型生成的权限。租户滚动窗口限流仍非原子预算，本包不冒称已解决。
