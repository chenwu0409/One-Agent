# 控制失效修复证据

LegacyExecutor新增后，公开API离线执行、旧线程入口隔离、运行凭据固定与主/自检/收尾调用的业务Task预算归属已覆盖。模型preflight异常零调用。真实文件写入在临时项目中经持久网关完成，未启用Shell/子Agent。工具精确scope现包含Task/Revision和参数摘要；跨任务同参数无法复用精确批准，11项相关测试通过（3.05秒）；用户显式通配授权不由系统自动缩窄或扩大。最新19组合并188 passed见I05/RESULTS。

受控执行增量：tool_execution/worker_delivery_path/delivery组合12 passed（3.64秒）覆盖派发标记确认丢失不释放／重发、停止后保存在途回执。后补跨租户上下文与worker版本检查后13 passed（2.03秒）。预算损坏场景补测后control_failure/task_budget/tool_execution三组27 passed（2.98秒），零派发且账本原文保留。真实外部系统和付费模型未执行。

持续增量：持久租约与TaskStore19项通过（4.41秒）；新增运行API/SDK后的合并回归143 passed（20.90秒），命令覆盖test_task_api、test_run_leases、test_task_store、test_intake、test_sdk、test_ops、test_control_failure、test_task_budget、test_run_status、test_contract、test_development_docs。随后新增Action记录，Action/Lease/Store/Intake组合31 passed（9.18秒）。143项不包含之后的Action和产物检查新增用例。

命令：`.venv/Scripts/python.exe -m pytest tests/test_control_failure.py tests/test_task_budget.py tests/test_run_status.py -q -k 'not api and not meta'`，50 passed、3 deselected，6.89秒，退出0。

注入预算和限流异常后，model.invoke计数均为0；异常敏感原文不进入公开detail；独立控制错误映射正确。原有停止与预算关联回归通过。辅助HTTP状态回归将在共同检查中再运行。

未证明全调用路径已统一、并发额度预留或运行后记账失败处理完成。未接真实模型，无外部写入。I03仍未整体完成。
