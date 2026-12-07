# I04 按所给材料独立语义评审：实际证据

2026-12-01；HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，现行DEV-ROOT1.4及源修订不变。已有差异全部保留，未提交未部署。预算包最终1081全仓是前置基线，不覆盖本增量；真实模型、生产资料与独立审核未执行。

| 变更／目标 | 契约与实现 | 已执行证据 | 未覆盖 |
|---|---|---|---|
| 实际材料与逐项评审 G06/W09 | criteria.SemanticReview；semantic_models/input；DEV-03/06/10 | 完整文本限额/UTF-8、来源归属、摘要/引文/全rubric覆盖，纯类型及实际输入18项 | 实际LLM推理质量、外部来源真实性、代码行为 |
| 单次派发与人的决定 G05/G04/W07/W10 | ReviewJob/Attempt/ResumeTicket；review_jobs、modelcall.dispatch_state；DEV-05/07/09 | Job/输入/类型31项；真实进程在底层invoke退出71后保持claimed、不重发；并发领取/明确补权/次数上限/停止后保留响应；新Run不能重刷同材料失败 | 自动任务级评审配置、通用账单对账 |
| 版本核验与交付 G06/G08/W09/W13 | SemanticEvidenceRef、review_evidence、automatic.VerificationHead、delivery；DEV-03/04/05 | 新评审新Delivery、旧未知保留、规则失败优先、材料变化/恢复同字节复用、跨Run复用、旧manifest省略空引用；最新交付专项7 passed（43.12秒） | 修复周期等待新语义证据后的接续/自动模型评审联动 |
| 公共入口 G05/G08/W13 | service、API、两Python SDK、JS、工作台 | HTTP/SDK/交付/TaskAPI/自动核验/预定方法57 passed（45.07秒）；读权限不能写、跨租户不可见、创建不调用、运行只一次、OpenAPI唯一schema、禁止配置覆盖 | 更完整失败/迟到/多设备UI矩阵 |

关联命令：

- `.venv/Scripts/python.exe -m pytest tests/test_semantic_review_jobs.py tests/test_semantic_review_models.py tests/test_semantic_review_input.py -q`：31 passed，15.68秒。
- `.venv/Scripts/python.exe -m pytest tests/test_semantic_review_delivery.py tests/test_semantic_review_jobs.py tests/test_semantic_review_models.py tests/test_semantic_review_input.py -q`：37 passed，24.93秒（后补历史尝试引用专项另7项通过，不将重叠结果相加）。
- 隔离AP_HOME、AP_MAEF_OFFLINE=1、允许本机HTTP的回归：`pytest tests/test_semantic_review_api.py tests/test_semantic_review_delivery.py tests/test_task_api.py tests/test_automatic_verification.py tests/test_verification_requirements.py -q -o faulthandler_timeout=45`：57 passed，45.07秒。
- 早期旧交付/自动核验兼容81 passed（60.81秒）、新模型/预算派发阶段关联53 passed（11.33秒）分别是阶段证据，不冒充最终全仓。
- Node三个工作台/薄客户端语法及开发文档检查通过；最终全仓隔离pytest **1122 passed in 562.15s，exit0**。启动后仅后补了“旧交付显示所引用历史Attempt而非Job最新结果”的UI修正及专项测试，后补交付专项7项通过，未拿1122替代该补充检查。

实际浏览器（临时home `oneagent-semantic-ui-uyq9j86x`，临时端口57171）：缺模型/授权保存被拒；显式配置后0/2等待，保存不调用；启动脚本模型后1/2，逐项产物/来源30.50引文可见，独立Delivery通过且仍需人接受；刷新整个页面后保留同记录及次数。另一独立Task使用产品正常dry路径，仍unknown，停止后保留1/2尝试。临时脚本模型计数文件最终为1，读取/刷新/保存未重复推理。预览进程76919和标签21已停止/关闭；固定8884端口首次被Windows拒绝，未运行，后改系统分配端口。这是合成控制/交互证明，不是模型效果。

浏览器后发现并修正历史证据显示：交付引用Attempt而不是只引用可继续评审的Job；新判断不能替换旧未知的依据。UI现在按引用的Attempt及输入摘要读取原响应，专项验证旧Delivery/Attempt不变7项通过；该历史尝试交互仍需下一轮浏览器确认。当前窄视口截图存在整体布局横向滚动，未宣称多设备视觉验收。

完成边界：新明确方法只评审给定材料，旧IndependentReview缺证据仍unknown；语义通过不是外部真伪或代码行为证明。没有任务级显式预配置时不会自动派发付费评审，通用修复周期尚不能自动创建这些Job或接续verification_unavailable暂停。M1/M2、真实语义质量和独立复核仍未验收。持续目标active，下一项优先接通这些监督联动及继续其他未完成包。
