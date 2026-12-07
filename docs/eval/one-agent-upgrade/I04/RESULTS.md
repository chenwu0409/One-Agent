# I04 局部证据

项目绑定交付接口增量后task_api/delivery/worker_delivery_path/tool_execution四组19 passed（5.51秒），覆盖实际项目文件读取、交付幂等、实际来源主体接受、文件变化冲突与路径越界拒绝。最终UI浏览器运行未执行；薄客户端语法检查`node --check src/apcore/static/ap-client.js`通过。

最新运行同此前命令加入test_worker_delivery_path、test_delivery、test_tool_execution：168 passed，13.20秒，退出0；该运行覆盖项目绑定交付API、跨租户执行上下文、执行器版本保护、跨派发窗口和在途停止结果。随后仅增加浏览器薄客户端方法，未执行浏览器UI测试，不能称前端整体通过。规约入口修订到DEV-ROOT1.3仅同步已授权执行状态，不改变验收语义。

最新完整关联回归：`.venv/Scripts/python.exe -m pytest tests/test_artifact_checks.py tests/test_action_records.py tests/test_run_leases.py tests/test_task_api.py tests/test_task_store.py tests/test_intake.py tests/test_control_failure.py tests/test_task_budget.py tests/test_run_status.py tests/test_contract.py tests/test_sdk.py tests/test_ops.py tests/test_development_docs.py -q`，154 passed，10.20秒，退出0。HTTP测试在限制外运行，全部使用隔离数据／离线模型。随后文档检查器及git diff --check通过。独立审核与真实任务评测未执行。

`.venv/Scripts/python.exe -m pytest tests/test_artifact_checks.py -q`：9 passed，0.57秒，退出0。

临时文件测试，覆盖真实字节读取、行数、总额错误、摘要变化失效、缺失文件、重复列、字段缺失、非法金额、NaN、极端指数及无法精确计算。只证明确定性检查器，不证明完整任务效果或独立复核。此前产物／租约／Action组合运行18 passed，不包括之后新增的2个金额反例。
