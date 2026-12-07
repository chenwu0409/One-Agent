# I07 官方Agent适配证据

2026-12-01，开发者离线自测，非独立审核。代码：execution/langchain_agent.py，真实langchain1.5.2 create_agent公开middleware接口；依赖解析只新增langchain，现有锁定依赖不升级，pip check无冲突。无数据库迁移，默认legacy/plan路径及旧检查点不改变。

实际对照：tests/test_langchain_executor.py运行相同用户原话、约束、判据、离线模型脚本和临时项目，legacy-v1与langchain-v1均实际写出correct文本；每个Run只有1次工具Action派发、模型脚本前进2次，并持久写入各自checkpoint_key。独立读取实际文件可检查正确文字passed、植入错误期望failed；执行器只能ended，不能自己宣布验证通过。官方模型/工具总计3次授权用量且零残留预留，不重复结算。约束/原话/判据进入官方每次模型输入。

首轮4处测试失败为误写了不存在的actions_for_run查询名，改用现有run_actions，未放松产品检查。随后关联41 passed（5.58s）。初始候选全仓隔离离线933 passed（115.51s），之后新增两项边界测试及公共选择，后续结果另记，不将933称作覆盖后加代码。

候选专项最终13 passed（7.02s）：无模型授权零模型调用，无工具授权仅intent；模型响应后停止/改Revision/撤销批准均零工具派发，停止事实不被覆盖；预算检查故障零派发；通配工具批准仍不能写私有控制文件；不同call_id不断请求时由官方recursion_limit有界退出；未登记run_shell拒绝；真实写入后工具抛异常保留Action unknown并停止，再次execute拒绝，实际写入只有一次。

公共显式选择增量：CreateRunRequest.executor_version可选，旧缺省/null/显式legacy同义重放，切换候选同键冲突；plan版本组合由原事务拒绝，未知枚举422。HTTP+远程SDK执行离线读取真实README后，本地SDK重启查询一致；旧v1 submit/resume不能拿新checkpoint_key绕过控制，官方Run暂不支持resume，不盲目重放。首个测试把旧成功202误写成201，修正测试与契约，未改现有接口状态码。官方API/执行器、旧Task API、租约/恢复/监督关联 **60 passed in 25.46s**。

范围仍有限：真实付费模型/三领域质量及成本对照未执行；候选只接两个原生文件工具，未接专业MAEF/子Agent、Plan中的模型执行步骤；官方安全自动恢复、框架迁移与清理旧循环尚未完成。无效或过期回执明确停止。checkpoint与业务库不是跨库事务。I07实现和离线行为是部分完成，M3/独立审核未通过。

公共选择增量全仓：独立临时AP_HOME、AP_MAEF_OFFLINE=1，`.venv/Scripts/python.exe -m pytest -q`，**938 passed in 192.97s，exit 0**。该进程启动时的I07代码基线，不覆盖随后I02事实保真增量；后者另行验证。无跳过或真实模型调用。
