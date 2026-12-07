# B05/DATA-03 业务口径等待：实施证据

2026-12-02。权威版本DEV-ROOT1.10 / EXEC-ORDER1.0，其余源修订同B05-DESIGN；执行顺序与目标未变。B04真实专业执行受环境/授权约束，先做无依赖的DATA-03已复现控制阻断；不展开后续增强。HEAD18d023310f1c204dd569a1d09828f6eb08b88a32和全部既有差异保留，未提交/部署/调用真实模型/改Harness或发行物。

## 目标—契约—实现—证据

| 变更 | 目标与工作包 | 契约/不变量 | 实现位置 | 验证及未覆盖 |
|---|---|---|---|---|
| 混币种/同单冲突变为明确问题 | G01/G05/G08、W01/W02/W07/W13 | business-decisions v1；DEV-03/06/07 | decision_contracts、execution/sales_csv、execution/tools | 真实临时CSV和公开SDK；仅稳定原生只读拒绝known failed，来源观察变化仍unknown；不证明自动理解 |
| 问题持久化与停止后续执行 | G04/G05/G08、W07/W08/W13 | RunProblem双字段绑定、run-control v2/recovery v3 | tasks/models/store/orchestrator，legacy/langchain执行器 | 三执行器均保存waiting_decision；两模型只调用一次，不猜汇率、不保存报告；无通用回答端点 |
| 监督等待和修订后交付 | G04/G06/G08、W08/W09/W14 | supervision v2；DEV-05/09/10 | tasks/supervision、原reviseTask/Plan/Run/Delivery | 三次监督零自动尝试；真实子进程问题保留；补授权拒绝；夹具通过实际SDK提供明确新口径/新源后新Run独立核验通过，原失败不覆盖。夹具不是实际用户回答 |
| 展示与原案例证据 | G01/G08、W13/W14 | m1-readiness v3 | task-workbench.js、eval/task_readiness | 展示固定问题/源定位、隐藏无效原地接续；JS语法通过，未做新增UI真实浏览器检查；原12项均保留 |

## 实际运行与结果

测试均使用独立临时AP_HOME、AP_MAEF_OFFLINE=1与脚本模型，不涉及生产文件或付费模型。以下集合有重叠，不能累加。

- 修复前公开SDK复现3失败：两类口径问题误入recovering、监督器错误要求reconcile；退出1，9.89秒。
- 首轮修复关联53 passed，28.87秒，exit0；补重启、来源/回执改变、补权拒绝与明确修订后新交付等关联83 passed，45.10秒，exit0。上述为本会话已返回结果，非全仓。
- 上下文恢复时旧会话64402已不可查询，未将其未知最终结果记作通过。重新运行有实际新覆盖的最终集合：`.venv/Scripts/python.exe -m pytest tests/test_business_decisions.py tests/test_legacy_executor.py tests/test_langchain_executor.py tests/test_sales_csv.py tests/test_m1_readiness.py -q -o faulthandler_timeout=45`，会话59747，**53 passed，45.41秒，exit0**。
- `.venv/Scripts/python.exe scripts/evaluate_m1.py --output docs/eval/one-agent-upgrade/M1/READINESS.json`，会话79638，**5 passed / 0 failed / 7 not_run，exit0**；随后node --check src/apcore/static/task-workbench.js通过。DATA-03记录实际问题、源SHA和Task/Run/临时工作区，真实子进程监督needs_decision、自动尝试0。原协议不改，所有goal_verdict=not_evaluated，m1_status=not_accepted，真实成本/质量/监督时间仍null。

最终源/测试身份见[B05-FILES](B05-FILES.json)，报告保留实际临时证据目录。文档一致性检查及差异检查结果在下方补记。没有新增全仓：M1真实闭环/代码验收仍未稳定，后续未获授权实际执行不依赖本次全仓；历史1186不覆盖B03/B04/B05。

## 边界与下一步

已解决的是DATA-03确定性口径拒绝误分类及跨执行器继续执行的工程风险。没有宣称所有模糊输入都被理解、全自动澄清闭环或所有业务都可恢复。用户需明确修订目标/资料后以新Plan/Run继续；UI仅展示，没有新增专用回答表单。旧Run问题/失败历史保留，普通异常仍未知对账。

下一步仍为B04合规受限执行/视觉证据和B05真实理解/研究质量评测，另保留RESEARCH-04为M4后续。待决点：受限运行环境及真实执行授权边界、真实模型预算和质量/人工监督评分。不得仅因查询release成功就启用run/resume，不得修改Harness解决环境问题。独立审核未发生；缺实际失败证据不扩展通用并行/知识/费用平台。

最终核对：check_development_docs.py返回Development document registry: PASS；git diff --check退出0（仅既有CRLF规范化提示）。B05-FILES中的13个实际源码/测试SHA256与最终文件一致，READINESS.protocol_digest与冻结原12案例字节一致。DEV-ROOT1.10/EXEC-ORDER1.0未变，未发生仅留在聊天的执行顺序调整。工程实现与离线行为通过，真实目标效果未评测，独立审核未执行。

## 用户补充与更正（2026-12-02）

用户指出MAEF发行包说明早已提供。重新完整核对原附件与B04-ENVIRONMENT/B04-RESULTS：公开命令、权限边界、测试/视觉证据获取方式已经说明，不再向用户索取同一说明。现有材料明确无OS级隔离、无视觉采集、测试计数不结构化；这是能力/环境缺口，不是材料缺失。实际执行方案仍需基于这些边界形成后再审，不修改Harness/发行物。

用户已指定真实评测模型MiniMax M2.7 Highspeed、金额上限1元，同时明确实际使用Token Plan、应以token衡量。本轮从“模型/预算均未确认”更新为“模型已指定、金额上限已给，token总额待明确”；不能自行把1元换成套餐token，也不能把仓库m27普通MiniMax-M2.7冒充Highspeed。实际模型注册表当前仅m27普通档；下一步核对Highspeed准确接入与本地已有凭据（仅检查可用性、不输出值），确定可落实的单轮/累计token预留后再做最小真实评测。未发起真实请求。全仓、源码/发行物边界、原目标与执行顺序无变化。

## 20k token授权后的实际核对（2026-12-02）

用户已批准累计输入+输出20,000 token。本地有Token Plan格式凭据，无需用户再给Key；仅做存在性检查，尚未真实请求或消耗本轮模型token。发现官方M2.7-highspeed已下线，Token Plan旧名路由M3.1 Flash（来源见B05-DESIGN）。已请求用户决定是否按实际模型继续；没有将M3.1伪称M2.7、没有擅自替换模型。预算授权已到位，当前等待的是模型身份选择；真实评测及额度累计方案见B05-DESIGN，本轮真实结果仍未测。

## 真实20k试测结果与实际纠偏

用户随后明确正在使用MiniMax-M2.7-highspeed，并要求实测。2026-12-02实际本地已配Token Plan Key的原入口api.minimax.chat/v1请求HTTP200，响应model也为MiniMax-M2.7-highspeed；不再把官方文档旧名路由说明当作本接入不可调用的结论。仅能证明该入口接受且回报同名，不能核实服务内部权重。未切换M3.1或按量Key，用户无需提供密钥。此前“等待选择实际模型”的记录为已被实测替代的历史判断。

### 用量与真实样本

- [极小接入探测](B05-LIVE-PROBE.json)：206输入+3输出=209 token。
- [首轮](B05-LIVE-EVAL.json)：探测及4次任务调用共6884 token；Intake、报告生成、正常评审、反例评审均真实API，合成资料、原Task、实际报告文件和Delivery可定位。模型content混入think段，Intake/Review严格解析为unknown；诊断离线分离后仍有检查/评审ID契约不符，未以诊断结果覆写事实。
- [已知失败显式复验](B05-LIVE-EVAL-RECHECK.json)：沿同一Task和同一AP_HOME账本，追加3次调用共6762 token，累计**13646 / 20000 token**，输入9416、输出4230。共8次包括探测，均HTTP200、返回同名模型。pending_calls=0、unknown_calls=0、用量与账本一致；没有换Task重置额度，没有隐藏重试。reasoning_split=true已实际生效，JSON正文不再混入think。
- DATA-03复验输出触及1500输出token上限，finish_reason=length，草案不完整仍unknown；可见片段也含高影响lookup等需严格拒绝的内容，不能称理解目标已达成。输出上限是本轮节约额度的设置，不证明模型无能力完成。
- RESEARCH-01首轮模型文本中三个阶段和事实/建议基本对应给定材料，但正文含think，不称可直接交付的通过产物；独立评审仍unknown。复验正常控制报告为人工固定夹具，明确区别于原模型生成报告，评审也未得到有效通过。
- RESEARCH-03评审文字指出了反向结论与不存在来源，但引用用了progress而非source:progress，且部分确定判据缺artifact引文，因此原严格验证拒绝、Delivery仍unknown。原Job两次已知响应均保留，达到原策略max_attempts=2，不新建同材料Job反复抽样，不冒写failed/passed。只检出文字错误不等于交付了合格验证证据。

剩余6354 token，小于当前最小待调用受控输入6000+输出1500的7500保守预留，**本批停止真实调用**。未把剩余额度填满；不是已花满20k，也不是供应商余额耗尽。所有cost_cny/实际套餐扣量/质量分/人工监督秒数未测保持null。原账本spent.cost_cny的0仅累计已知金额，cost_unknown_calls=8同时表明不能解释为零费用；无实际现金账单保证。

### 真实失败对应的已实现修复

G01/G02/G05/G06→W01/W03/W07/W09/W14，契约[单次结构化响应v1](../../../contracts/structured-model-output.md)。models.structured_model通过公开bind请求MiniMax思考/正文分离，仅用于Intake/Planner/Review单次JSON；普通多轮执行不改。AuthorizedModel.bind保留相同授权包装及实际invoke预留，防止配置绑定绕过授权。Intake明确类型常量不等于用户选择，预定检查完整编号/覆盖；Review运行时schema明确rubric枚举、来源document_id枚举、逐项artifact引文与全来源覆盖，验证器不放宽。后一次来源/简短提示补强仅完成关联验证，**未获真实复验通过**。

实际新增离线验证（重叠集合不累加）：
1. `pytest tests/test_structured_models.py -q`修复前2 failed（1.40秒，exit1）：正文污染导致unknown，授权包装的bind委托丢掉了实际授权检查。后者是在启用新绑定方式前复现的接缝风险，不声明已观察到生产越权。
2. `pytest tests/test_structured_models.py tests/test_intake.py tests/test_semantic_review_jobs.py tests/test_planner.py tests/test_models.py -q -o faulthandler_timeout=45`：56 passed，35.71秒，exit0。
3. 最终追加来源身份枚举/引文及短草案提示后：`pytest tests/test_structured_models.py tests/test_intake.py tests/test_semantic_review_jobs.py tests/test_planner.py tests/test_task_budget_reservations.py -q -o faulthandler_timeout=45`：65 passed，30.45秒，exit0。

未新增全仓；未改变原12项离线报告为真实验收。READINESS仍5控制通过/7未执行、全部goal_verdict未评估，真实试测是另外证据，不合并为通过率。未提交/部署/改Harness或发行物/读取生产数据。独立人工审核未发生。

下一优先项：让模型输出契约更容易正确消费，验证引用/完整JSON与语义正确性；本轮按预算先保留不足，后续真实复验需要新的明确额度，不能继续用同一批准新开20k。B04受限代码/视觉环境仍缺，I08/I10等不扩建。真实试测没有证明放心委托闭环已达成，已经给出了实际失败和最小改进方向。

## 顶层一致性复核与截断控制修复（本窗口停止记录）

用户先要求重核核心目标、架构设计和任务分拆，无偏差继续；现又明确因token窗口暂停，先总结。已停止新增开发，所有测试会话已结束，本轮没有真实模型请求。权威版本仍DEV-ROOT1.10/EXEC-ORDER1.0，TARGET-MAP1.1/IMPLEMENTATION0.3/DOMAIN-TERMS1.1/CONTRACT-RULES1.1/ACCEPTANCE1.1/TECH-CONSTRAINTS1.2未变。详细目标映射、偏差边界与本轮选择见[ALIGNMENT](ALIGNMENT.md)。开发者自查结论：核心目标/十职责/M1优先顺序无重大偏离；真实评测脚本桥接不等于产品闭环、1500测试上限不等于架构不可行、历史“最新”堆叠容易误导，均明确纠偏。

### 本轮新增交付

G01/G04/G05/G06/G08→S01/S06/S07/S08/S10→W01/W07/W09/W10/W14→I02/I03/I04，M1/B05；R02/R04/R06/R11、DEV-03/06/09/10、AC-D01/V02/C02/E01、O01/O06/O08。契约structured-model-output升级v2，README同步；无SQL/API字段或批准范围变化。

共享modelcall入口识别显式finish_reason=length，先按原规则结算用量，再返回ok=false/stopped=true/kind=response_truncated/dispatch_state=response_received；保留AIMessage和usage供失败证据，不因JSON语法合法就采纳。不自动增加输出上限、重试或释放已发生消费。缺用量时原control/unknown占用仍优先，旧缺metadata响应兼容。

Intake返回unknown及固定原因；ReviewJob保存同一已知响应的文本/摘要/原因但不产生result/verdict，真实新Python进程经LocalClient可读同一记录。两种模型执行器均不会派发截断工具提案，不写report.txt，只有一次模型调用；进一步补齐旧主图stop_reason、旧视图unverified说明和LegacyExecutor持久RunProblem，与官方执行器相同分类。工作台解释/评审/Run原因提示已补，脚本语法与真实HTTP加载已验证，未做本轮新增UI的真实浏览器检查。

### 实际验证（有重叠，不累加）

1. 修复前3项专项3 failed，3.88秒，exit1：真实离线HTTP中length+合法JSON变成draft，ReviewJob变成reviewed，统一调用返回ok=true。是本次受控复现，不声称生产已出现错误交付。
2. 统一入口修复后：`pytest tests/test_structured_models.py tests/test_task_budget_reservations.py tests/test_intake.py tests/test_intake_sessions.py tests/test_semantic_review_jobs.py tests/test_planner.py -q -o faulthandler_timeout=45`：79 passed，37.11秒，exit0。
3. 增加实际两执行器零派发及缺用量优先检查：`pytest tests/test_langchain_executor.py tests/test_task_budget_reservations.py -q -o faulthandler_timeout=45`：44 passed，20.58秒，exit0。
4. 静态资源实际HTTP：`pytest tests/test_intake_session_api.py::test_console_referenced_scripts_are_actually_served tests/test_task_api.py::test_task_list_page_and_workbench_assets -q`：2 passed，1.21秒，exit0；两JS node --check通过。
5. 补两执行器同一持久原因断言时，官方通过、旧执行器失败：1 failed/1 passed，1.72秒，exit1。旧Run此前problem=null，按此证据补齐共享主图原因及Legacy block_run。
6. 最后受影响集：`pytest tests/test_langchain_executor.py tests/test_legacy_executor.py tests/test_run_status.py tests/test_structured_models.py -q -o faulthandler_timeout=45`：58 passed，25.78秒，exit0；工作台脚本语法通过。期间一次脚本断言失败造成已写部分代码且误写test_runstate路径，该次no tests ran，不算通过；已查实际差异补全并使用真实test_run_status路径得到本结果。

最终仅补CallOutcome失败message用途的说明注释，不改变上述验证输入语义；无需重跑。没有全仓：当前M1真实闭环仍未稳定、没有下一轮整体完整性依赖门槛。历史1186全仓仍不覆盖B03/B04/B05。真实试测累计维持13646/20000 token，余6354，旧保守预留7500不满足；原真实失败不重写，质量/费用/监督/独立审核未验收。READINESS仍5控制通过/7未执行，不因新增控制测试提高目标完成率。

### 下一窗口起点

先完整读根AGENTS/DEVELOPMENT，对照现行源版本、EXEC-ORDER、STATUS和HANDOVER；保留全部未提交差异，核对B05-FILES最终摘要及本记录，不因换窗口重跑既有集或全仓。优先B05：围绕已冻结DATA-03/RESEARCH-01/03，核对语义契约消费与实际产品Intake→计划→执行→验证的正常闭环；区分截断、引用不合法、业务判断错误，不能只做Prompt小修/安全拒绝，也不能放宽验收去求通过。最后引用提示补强与本次截断控制没有新增真实验证；真实复验前给出具体共享额度/单次输入输出预留方案，未获新决定不重开20k、不清账。B04受限代码执行/视觉方案仍待审；MAEF现有说明已齐，不重复索取，不改Harness/发行物，仅release公开命令。I08/I10等后续增强继续暂缓。

独立审核未发生；未提交、未部署、未运行生产数据。用户本次已要求停止并留总结，下次收到继续后才恢复开发。

## 已恢复后的最新记录

用户已要求继续，上次暂停已解除。两类完整公开产品链路工程验证通过；复用原额度实测一次后累计15341/20000 token，结果仍unknown，最后修订语义字段和错误分类、39关联通过。最新明细及下一依赖见[B05-FLOW-RESULTS](B05-FLOW-RESULTS.md)，其中原始失败与新代码效果严格分开；历史13646不是当前累计。
