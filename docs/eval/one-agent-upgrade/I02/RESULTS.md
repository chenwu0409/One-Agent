# I02 接入切片自测

最新合并回归：同下列10组pytest命令，132 passed（15.53秒，退出0）；新增HTTP草案确认测试后独立运行tests/test_task_api.py，5 passed（1.49秒，退出0）。确认同键重放只产生同一任务，换键重复确认409。132项运行不包含之后新增的这条用例，单独报告而不虚加数量。文档检查器与git diff --check通过。

连续推进增量：需求草案与control_unavailable修复合并回归129 passed（8.59秒，退出0）；命令为pytest tests/test_intake.py tests/test_control_failure.py tests/test_task_store.py tests/test_task_api.py tests/test_task_budget.py tests/test_run_status.py tests/test_sdk.py tests/test_contract.py tests/test_ops.py tests/test_development_docs.py -q。随后增加草案持久化测试，intake与store两组18 passed（2.31秒）。均使用仓库.venv，真实模型未执行。

2026-12-01。未提交工作区，HEAD18d0233；使用临时AP_HOME、无真实模型或外部业务操作。

第一轮完整关联回归：`.venv/Scripts/python.exe -m pytest tests/test_task_api.py tests/test_task_store.py tests/test_contract.py tests/test_sdk.py tests/test_ops.py tests/test_development_docs.py -q`，66 passed，5.97秒，退出0。

后续新增并发幂等、v1升级、跨任务Revision引用与过期修订用例后：`.venv/Scripts/python.exe -m pytest tests/test_task_api.py tests/test_task_store.py -q`，14 passed，3.43秒，退出0。HTTP测试在限制外运行，临时数据不变；不是生产验证。

验证覆盖：HTTP/本地SDK同服务、OpenAPI由类型生成、未知输入拒绝、scope检查、跨租户不可见、同键同参重放、同键异参冲突、修订版本冲突、并发只产生一任务、旧库加表升级保留原对象。

未覆盖：自然语言需求理解、自动澄清、完整来源与假设模型、统一v3错误外壳、UI接入、worker执行、真正跨进程恢复、任务目标效果、独立审核。不得将这个切片称为I02全部完成或M1达成。
