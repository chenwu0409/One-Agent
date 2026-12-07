# I06/I04 自动预定核验：实现与证据

2026-12-01。DEV-ROOT1.4现行清单及七源修订未变，HEAD18d0233；保留全部未提交差异。G04/G06/G08→S06/S08/S02/S10→W08/W09/W10/W13，契约[automatic-verification](../../../contracts/automatic-verification.md)，DEV-03/04/05/09，AC-D01/D02/V01/V02/R01/R03/E01，O04/O06/O08的离线工程证据。目标效果和独立复核未执行。

## 实现映射

| 变化 | 实际位置与契约 | 行为证据 | 未覆盖 |
|---|---|---|---|
| 执行结束后真正读取预定产物 | verification/automatic.py，AutomaticVerification及verify_predefined_delivery；固定内部请求键、Delivery键 | 实际CSV总额/行数通过与错误/缺列反例，方法缺失不猜测 | 方法语义充分性及研究/代码业务验证 |
| 不掩盖未知执行效果 | 检查Action状态、受控回执路径/真实摘要/JSON身份与授权预留settled/outcome/action | unknown、回执变化/缺失/错身份、结算引用无效均blocked/reconcile，无Delivery | 通用外部查询/补偿未实现 |
| 并发和中断不重复交付 | requests结果与事件同事务、Delivery既有幂等；schema11无新增表 | 3线程同结果、1Delivery/事件；真实子进程在Delivery提交后os._exit(71)，下一worker复用原交付，调用仍1次 | 跨账本/宿主文件原子快照不承诺 |
| 监督决定消费真实验证 | tasks/supervision.py先原请求重放、事务外核验、事务内重读决策；worker补历史缺失结果 | 同start请求重放不触发新核验；failed→replan、unknown→needs_decision，旧观察可补实际结果，自动执行次数不增长 | 自动修复/重规划尚未实现 |
| 只读公共消费者 | tasks/service.py、api.py GET automatic-verification、两SDK、ap-client.js、task-workbench.js | HTTP/SDK相同结果、read权限、无权限拒绝、跨租户404、OpenAPI生成、实际浏览器 | 多设备完整UI未验证 |

## 已执行检查

最初普通受限进程的HTTP测试无输出，已终止该测试句柄；在允许本机HTTP及子进程的隔离测试环境重跑。首组1 failed/29 passed（33.50秒），失败为测试误将identity作为LocalClient构造参数；按实际服务身份入口修正，不改产品权限或放松断言。补更多真实进程/历史兼容/任务变化反例后：

`.venv/Scripts/python.exe -m pytest tests/test_automatic_verification.py tests/test_supervision.py tests/test_delivery.py tests/test_verification_requirements.py tests/test_sdk.py -q`

**69 passed in 35.54s，exit0**。独立临时资源、AP_MAEF_OFFLINE=1，无付费模型、生产数据或外部业务动作。文档入口检查PASS，两JS语法检查通过。完整全仓隔离离线回归：**1011 passed in 320.98s，exit0**，含自动核验及全部既有测试；测试结束后未改产品代码。该结果证明适用工程场景，不证明整体目标效果。

## 实际浏览器验证

本机8881，work/automatic-preview.py构建合成项目，实际plan-v1写CSV并监督，不伪造ended状态；一个预定金额30.50/两行的方法、一个独立评审尚缺方法。工作台“查看监督记录”显示实际自动结果；未知任务为“仍待核实”，打开自动交付只提供限制接受；正常任务为“预定检查通过”，打开交付显示实际30.50及2行。整个页面刷新后重开任务，自动结果和交付入口仍存在。未点击接受，不自动替人决定。

临时夹具oneagent-auto-ui-on3ek691，仅合成资源；标签及预览进程均已关闭。该演练不验证语义评审质量。无常驻部署。

## 接续

下一增量是证据驱动的有界修复，须先定义跨Run修复身份、失败证据、策略差异、可复用成果、固定模型/授权/预算配置和恢复窗口；不能把ended自动核验当完整自主闭环。未知检查需查证或独立评审，不能以修复名义反复调用同一计划或修改预期值。M1/M2继续未验收。
