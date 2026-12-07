# I02 公开委托解释与澄清：实现及行为证据

2026-12-01。用户恢复active持续目标；DEV-ROOT1.4及现行清单修订不变，HEAD18d0233、全部旧/新增差异未提交未部署。定义先于代码，见INTAKE-SESSION-DESIGN及docs/contracts/intake-sessions.md。以下是开发者自测，非真实模型效果或独立审核。

| 变更 | G / W / 规则 | 实现 | 已检查事实 | 尚未覆盖 |
|---|---|---|---|---|
| 会话原话及预留任务身份、澄清来源 | G01/G08；W01/W02/W11；DEV-01/05 | intake_sessions.py Session/Attempt、intake.py Clarification | 同原话多轮解释、问题取自真实旧草案、回答保留在正式Revision、确认沿用reserved_task_id | 自动来源lookup、真实语义正确性 |
| 单次派发、停止与预算 | G05；W07；DEV-06/07/09 | run_attempt/stop_attempt、modelcall+AuthorizedModel | 并发只领取一次、已领取崩溃不重发、取消迟到不发布、缺授权/预算拒绝实际调用0次 | 在途模型网络取消、已发模型结果自动对账、并发金额硬预留 |
| 版本/确认/原有路径兼容 | G01/G08；W02/W13；DEV-05 | store.confirm_draft、api_models、service/API/两SDK | 旧草案拒绝、两次并发确认只生成1个Task、null模型请求重放不受默认模型变化影响；新准备不建假Task | 已确认后自然语言修订及其影响分析 |
| schema11及快照 | G08；W02/W08；AC-M01 | TaskStore初始化/快照 | 构造隔离schema10形状升级，原records/events字节内容不改，旧请求同义重放，Session/待派发Attempt快照重开身份一致 | 不是用户真实数据迁移演练，企业多机恢复未做 |
| 工作台可用性与交付衔接 | G01/G06/G08；W01/W09/W13 | intake-workbench.js、固定静态路由、console_version | 真实浏览器完成原话→回答→确认→规划→实际文件→独立检查→接受→刷新 | 失败/取消/切换记录的浏览器竞态、移动端及真实质量 |

暂停前关联68 passed（11.46s）仅为当时代码证据。恢复后实际浏览器发现新脚本缺固定路由，界面报IntakeWorkbench is not defined；补/static/intake-workbench.js及no-store，并让console_version纳入两个工作台脚本。新增从实际console提取script src并请求所有脚本的HTTP回归，防止“文件存在但页面无法加载”。资源/API/WebUI组 **15 passed in 3.29s**。

新增预算拒绝、默认模型null重放、并发确认、schema10形状升级与快照4项；intake_sessions/intake_session_api/task_store关联 **28 passed in 9.52s**。全仓隔离离线回归本轮正在执行，未取到最终退出码前不登记通过；950是上一窗口较早基线，不代替schema11当前结果。

本轮最终全仓结果已取得：独立临时AP_HOME、AP_MAEF_OFFLINE=1，`.venv/Scripts/python.exe -m pytest -q`，**974 passed in 275.39s，exit0**。包含schema11、公开解释/澄清、资源加载修复及既有执行/监督/备份路径。该基线之后I04预定检查的新代码另行验证，不借用974覆盖后续变更。

真实浏览器过程及持久参数见INTAKE-SESSION-UI-QA.md。所有模型为明确离线替身，原生文件写入仅临时演练项目，不读取用户业务数据，不部署、发布或付费评测。新理解流程已有工程链路，不等于G01或M1目标效果验收通过。
