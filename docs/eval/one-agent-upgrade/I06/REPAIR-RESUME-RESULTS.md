# I06 人工处理后接续：实际证据

2026-12-01。对应REPAIR-RESUME-DESIGN.md、repair-cycles/recovery v2。HEAD18d023310f1c204dd569a1d09828f6eb08b88a32；既有修改全部保留，未提交、未部署、未调用付费模型或生产数据。

变更→G04/G05/G08、W07/W08/W10/W13；DEV-03/05/07/09；实现位于tasks/repair.py、store.py、api_models.py、service.py、api.py、sdk/client.py及static/ap-client.js/task-workbench.js。唯一类型生成API结构；schema11不增表，旧Cycle可空字段不充当处理完成证据。

周期暂停现在记录阻塞阶段、原Run版本和独立Job/Run快照；冲突与创建工作同事务判定。解除冲突仍需显式resume；执行暂停须原Run实际完成且结果已知，补权经原Run恢复入口，保留Run身份/轮次/原配置。下一轮只继承最近明确恢复授权。未知效果、未知模型结果、旧目标、轮次耗尽不允许借resume重试。

已执行：

- `.venv/Scripts/python.exe -m pytest tests/test_repair_resume.py tests/test_repair_cycles.py tests/test_recovery.py tests/test_supervision.py tests/test_task_api.py -q`：61 passed，100.26秒，exit0。
- `.venv/Scripts/python.exe -m pytest tests/test_repair_inflight.py tests/test_repair_resume.py -q`：14 passed，83.19秒，exit0。真实线程停在模型返回前或实际写入后回执前，停止/撤销后保留已发生事实，不调用第二个写步骤、不宣布核验通过；无需付费模型。
- 首次关联回归有1个用例失败：同一测试刻意撤销fixture授权后又用于构造另一个独立场景。拆开场景后通过；未放松产品授权检查。
- Node语法检查及开发文档检查此前通过；完整隔离离线pytest回归1050 passed，461.17秒（在途停止新增用例另由上述14项覆盖）。不以旧1039基线替代本增量结果。

合成浏览器实际链路（隔离临时home、脚本模型）：无所选授权时点击接续被拒；明确选新授权后恢复同一派生Run和原Cycle，仍为第1/2轮；继续推进后按原CSV金额30.50及2行要求实际核验通过，刷新可查；人的接受保持独立。临时预览8883及标签均已停止/关闭，不是部署或真实模型效果评测。

未覆盖：外部未知效果对账/补偿、legacy/官方运行恢复、更多能力的修复、常驻部署、三类真实任务效果及独立审核。M1/M2未验收。完整结果及后续方向统一到STATUS。
