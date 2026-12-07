# I04 任务级自动评审实施证据

基线HEAD18d023310f1c204dd569a1d09828f6eb08b88a32；DEV-ROOT1.4及其清单各源修订未变，全部已有改动保留且未提交。授权为用户明确继续持续目标，含既定方案内本地Coding/隔离验证；无部署、外部业务写入、付费模型或独立审核。

| 变更 | G/W及契约 | 实现位置 | AC/O及已执行证据 | 未覆盖 |
|---|---|---|---|---|
| 任务版本固定配置与明确上限 | G05/G06/G08，W07/W09/W13；review-automation v1，DEV-05/06/07 | automation_models、automation.create/list/get/resume | test_review_automation、test_review_automation_api；创建不调用/严格输入/同键/新键不重置/租户隔离 | 多设备交互 |
| 跨材料/Run累计与双重门禁 | G04/G05，W07/W08；DEV-07/09，AC-C02/R03 | ReviewJob.automation_id、attach_job/admit_job、原run/resume入口 | 同材料跨Run复用失败/新材料仍受cap；真正并发实际model.cursor=1；公开Job派发不能绕cap | 租户滚动窗口原子计费仍原缺口 |
| 停止、未知和等待上限 | G04/G05，W07/W08；AC-C01/R02/R04 | automation.stop/_inflight_state、Job.active、resume校验 | 在途停止保留response但无result；实际子进程调用后os._exit(71)，重开不重发；超时保留claimed并拒绝盲恢复；provider超时无第二调用 | 通用供应商对账 |
| 已知格式错误有界重试/明确补权 | G04/G05/G06，W09/W10；AC-A02/V02/C02 | 原resume_review_job与自动化ResumeTicket | 假引文→原Job两次以内复验；派发前撤权0调用，明确新grant后同Job接续1调用，原grant/历史保留 | 真实模型可靠性 |
| 原worker失败修复复验闭环 | G04/G06/G08，W08/W09/W10；DEV-03/04/09/10 | worker→automation→原ReviewJob→automatic→原resume_cycle事务门禁 | test_review_automation_worker实际CSV32.50失败→原规划修复30.50→新评审passed；review2、planner1、write2；旧失败仍可查，Acceptance0；重开worker无重复 | 不代表M1/M2目标效果验收 |
| 统一API/SDK/工作台 | G05/G06/G08，W13；AC-E01/O08 | tasks.service/api、Python两SDK、JS client/task-workbench | TestClient相同实体/模型计数/OpenAPI；真实浏览器保存不调用→原文/引文→复验通过但未接受→刷新→停止 | 真实多设备/完整视口矩阵 |

## 执行记录

所有pytest均使用新临时AP_HOME、AP_MAEF_OFFLINE=1及合成模型。没有访问用户生产状态，假模型的确定输出只验证编排/控制，不证明语义效果。

1. 初轮新自动化/旧Job/模式：23通过1失败，失败为新增测试误用不存在的store.request_stop；改用实际stop_run后再次检查，未放宽产品预期。
2. 自动化/旧API/监督/新证据接续：30 passed（55.30秒，exit0）。
3. 新自动化/API/完整worker：13 passed（42.32秒，exit0）。
4. 新自动化/API/worker＋旧Job/模式/交付/修复接续：46 passed（86.11秒，exit0），不覆盖最后等待超时变更。
5. 等待超时及相关最终代码：`pytest tests/test_review_automation.py tests/test_review_automation_api.py tests/test_review_automation_worker.py tests/test_semantic_review_api.py tests/test_repair_verification_resume.py tests/test_supervision.py -q -o faulthandler_timeout=45`，39 passed（90.28秒，exit0）。
6. `test_known_not_dispatched_refusal_can_resume_only_after_explicit_new_decision`，1 passed（1.44秒，exit0）。这是随后新增的反例，不再改产品代码。
7. node --check两个改动JS、check_development_docs.py及git diff --check均exit0；git仅提示已有换行规范差异。
8. 自动评审完整基线全仓1150 passed（535.58秒，exit0），完成记录写到C:/Users/<user>/Documents/Codex/oneagent-automation-full-20261202.result.json，同名.log保留输出；该结果不覆盖随后轮转游标增量，后者另验。

浏览器专用环境oneagent-review-ui-cb8jcg0s，仅临时项目及合成模型。通过实际UI操作检查保存、输入拒绝、推进、材料引文、交付未接受、刷新和停止；关闭服务后直接读取隔离SQLite确认配置stopped、maxcalls2、owned1、Job reviewed/passed/1 Attempt、Acceptance0。页面和服务均已关闭；没有改变用户工作状态。

## 接续与兼容

原schema11和旧Job缺省automation_id=null兼容；旧手动ReviewJob策略不自动变为任务授权。新归属只内部创建，公共请求不能伪造；停止只作用owned Job，保留已知结论和在途费用。回退应先停止对应配置和显式worker，不能让不识别归属门禁的旧版本继续同库派发。

本包实现及离线行为已取得上述证据，完整基线全仓通过、轮转专项16 passed（27.77秒，exit0），随后I09广关联57项也覆盖轮转纵向；最新完整全仓另记；真实质量、O01–O08效果指标、M1/M2和独立审核均未验收。下一步继续任务实际行为验证与未完成包，真实模型预算仍需明确决定后才可运行；该缺口不阻断其他本地开发。

轮转反例实际结果：4个Task自动评审配置、limit=1，四次不同worker身份推进覆盖4个模型调用；再扫描四次零新增模型调用、配置无新业务状态/事件，游标技术记录跨重开TaskStore保留。专项与旧监督16 passed；随后I09变化后的广关联57 passed仍含该反例。
