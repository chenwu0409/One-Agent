# I01 自测证据

命令：`.venv/Scripts/python.exe -m pytest tests/test_task_store.py tests/test_development_docs.py tests/test_ops.py -q -k 'not endpoints and not http and not sdk'`

结果：退出0，35 passed、4 deselected，3.84秒。临时数据／离线控制验证；没有执行真实模型或外部业务。

覆盖：修订历史与运行归属、并发修订单赢家、状态版本冲突、非法终态恢复拒绝、独立数据库隔离、未知schema拒绝、失败事务回滚、独立快照、租户备份恢复及既有非HTTP运维回归。全仓测试、HTTP/SDK相关4项本次未执行，进程故障恢复、用户授权隔离和目标效果未据此验收。

此前14项通过时发现测试访问实例model_fields弃用警告，已改为类访问；最终运行无此警告。契约在docs/contracts/task-store.md，代码在src/apcore/tasks，配置增量在settings.py，备份适配在backup.py。没有更改旧HTTP契约，没有真实数据迁移。独立复核未执行。
