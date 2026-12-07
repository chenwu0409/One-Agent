# I05 自测证据

2026-12-01公共规划接入本轮：临时AP_HOME、AP_MAEF_OFFLINE=1，仓库.venv运行`python -m pytest -q`，**888 passed，104.46秒，退出0**。随后补强Job proposed状态和实际Plan归属的事务检查，运行`python -m pytest tests/test_planning_jobs.py tests/test_planner.py tests/test_planning.py -q`，**34 passed，4.79秒，退出0**。两组不相加冒充另一轮全仓结果。此前12组关联回归130 passed（27.54秒），保留为历史局部证据。

test_planning_jobs覆盖真实HTTP/本地SDK创建规划作业、重复请求只调用一次离线模型、实际临时项目执行已绑定计划；不同键并发只创建一个活跃Job；模型派发权领取后崩溃不重调；取消提交竞态和目标改口不发布迟到计划；模型配置变化不影响原票据重放；缺授权/跨租户/只读主体边界。单次运行先持久化派发权，再通过统一模型入口，未调用真实厂商。

工作台两轮浏览器验证见UI-QA：从委托到规划、选定计划、实际文件、独立检查；修正保存/执行后规划按钮禁用及规划记录误报“尚未执行”，演练输出使用Job独立文件名并展示写入路径。未独立审核、未运行真实方案质量/成本评测；888通过不能证明O02/O03已达成或M2通过。

2026-12-01本轮：空临时AP_HOME、AP_MAEF_OFFLINE=1，仓库.venv执行`python -m pytest -q`，**869 passed，212.62秒，退出0**。测试仅本地连接与离线替身，不调用真实模型。首轮839通过/3失败原因已定位为记忆/评测未初始化L0，现通过模块显式initialized_memory夹具修复环境依赖；产品宪法读取与断言未改。

全仓运行期间新增旧幂等请求兼容测试及最后文档/共享包装调整后，执行`python -m pytest tests/test_planning.py tests/test_planner.py tests/test_orchestrator.py tests/test_legacy_executor.py tests/test_development_docs.py -q`，**42 passed，13.01秒，退出0**。新增测试尚未包含在869的收集列表内，不将两个数字相加冒充另一轮全仓结果。另文档registry检查PASS、git diff --check退出0（原文件换行提示非失败）。

行为证据：test_orchestrator真实临时项目写入→读取→独立Delivery检查；停止后只派发一次；未知条件阻塞；条件读取成功回执事实后派发或跳过；缺写权限未生成文件。test_task_api公共HTTP/SDK保存计划、绑定plan-v1、实际写文件及持久查询通过。test_planner仅离线模型，候选保存不创建Run，缺授权/无效JSON/未知能力/错误选择/环/缺输入不产生默认计划。旧Run、旧Plan可读，旧计划幂等键不因新增缺省字段失效。

AC-L02覆盖串行/已知与未知条件及停止等子场景，未完成并行、执行中变更重规划、跨进程恢复全部验收；O02/O03方案质量和协作收益、三类真实任务及独立审核仍未执行。I05保持部分实现，不据测试数量宣称M2完成。

2026-12-01最新合并：capabilities、legacy_executor、planning、worker_delivery_path、delivery、tool_execution、artifact_checks、action_records、run_leases、task_store、task_api、intake、control_failure、task_budget、run_status、contract、sdk、ops、development_docs共19组，188 passed（18.59秒，退出0）。任务工作台另有实际隔离浏览器路径，见I04/UI-QA；JS语法及文档检查通过。未调用真实模型、未部署、未提交、未独立复核。

合并回归：pytest对planning、worker_delivery_path、delivery、tool_execution、artifact_checks、action_records、run_leases、task_store、task_api、intake、control_failure、task_budget、run_status、contract、sdk、ops、development_docs共17组运行，177 passed、12.58秒、退出0，使用仓库.venv；HTTP测试在限制外运行，数据与模型仍隔离离线。未进行真实模型效果或独立审查。

`.venv/Scripts/python.exe -m pytest tests/test_planning.py -q`：5 passed，0.83秒，退出0。覆盖并行前置、串行依赖、条件未知/false/true、bool与int不混同、重复ID、缺失依赖、环、未知能力和验收ID覆盖。

不证明LLM能选择合理方案、生成高质量计划、持久调度或完成任务；对应O02/O03仍待真实任务评测和独立复核。
