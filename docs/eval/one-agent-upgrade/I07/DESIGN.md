# I07 官方执行器适配：开工记录

2026-12-01。DEV-ROOT1.4、TARGET-MAP1.1、IMPLEMENTATION0.3、CONTRACT-RULES1.1、DOMAIN-TERMS1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2，现行清单未变。HEAD18d0233；全部既有未提交改动保留。用户授权连续实现和离线验证，未授权部署、外部业务写入或付费模型效果评测。

G03/G04/G05/G06→S05/S07/S08→W05/W07→I07/M3；R07、DEV-02/03/07/08/09、AC-F01/X01/A01/A02/C01/C02。官方通用循环承担消息/工具往返，自主层继续拥有Task版本、Run租约、Action、授权、预算和实际交付检查。先建立候选适配器和同任务对照，不将现有legacy检查点静默转换，不改默认路由，不宣称M1/M2/M3验收。

当前代码：execution/legacy.py通过build_graph及modelcall/AuthorizedModel/execute_action接控制；plan-v1目前只直接派发两个结构化文件能力，尚无模型分析步骤。pyproject只有langchain-core等组件，没有langchain包。2026-12-01实际依赖解析`pip install --dry-run langchain==1.5.2`只需新增该包，现有core1.8.5、graph1.2.24及其余锁定依赖均满足，无需升级。候选固定langchain1.5.2，读本地实际签名/实现后实现，不按网页示例猜测。

已核对官方公开接口：[create_agent](https://reference.langchain.com/python/langchain/agents/factory/create_agent)、[middleware hooks](https://docs.langchain.com/oss/python/langchain/middleware/custom)。允许模型/工具调用拦截和持久checkpointer；此接口能力是可行性依据，不是One Agent已完成接入证据。具体契约见docs/contracts/agent-execution.md。

正常例：同一临时项目写report.txt任务，通过legacy-v1与独立langchain-v1 Run运行相同离线脚本；实际写入一次、每次模型/工具调用有原授权与Task预算，Run ended后仍需相同独立产物检查。失败例：无工具授权/停止/预算检查故障/私有路径，真实写入为零，保留blocked问题，不因官方循环无更多tool_calls而通过业务验收。

第一增量改动：execution/langchain_agent.py、新增官方依赖及精确锁条目、tests/test_langchain_executor.py；无数据库迁移。run_langchain输入沿用run_legacy受信任内部参数，返回Run；跨模块既有ExecutionConfig/Run/Action为唯一结构。新的领域协议及公共入口在候选行为验证后深化，不能据此把其他Executor或子Agent全部标为接入。

必须检查：相同任务实际产物/Action/调用数/检查点；Task约束进入每次模型上下文；无授权零调用；停止后零后续派发；非法路径不发生副作用；超出循环限额有界退出；旧执行器及检查点继续原版本。记录模型/工具响应与checkpoint可恢复不等于自动安全恢复；未建立Action/checkpoint对账前禁止从头重发或公开自动恢复官方Run。下一增量再接公共选择、恢复和专业能力目录。

候选专项13项已通过后推进显式选择入口：按agent-execution.md补CreateRunRequest可选executor_version及服务按持久Run版本派发；默认/旧请求不变，plan绑定仍由原事务保障。公共入口仅显式选用候选，工作台不新增框架选择负担。目标/权限/验收不变；新增幂等同义/异参、非法版本/计划组合、HTTP及两SDK真实执行、旧API绕过拒绝和不支持恢复反例。
