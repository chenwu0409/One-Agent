# M2 开工记录

2026-12-04，M2-P00先行、A合批随后。开工读取DEV-ROOT1.13/EXEC-ORDER1.1/M-TWO-PLAN0.1；本次用户批准后同步1.14/1.2/0.2。TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2不变；源码/实体依据方案第2/6节及现行唯一契约。现行顺序差异：旧等待审核→用户已批P00→A→B，不按历史I05/I06重做。

HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，现有大量修改/未跟踪保留。修改前实际src/tests及配置依赖快照见SOURCE-BASELINE.json；不是历史HEAD或已跑的业务基线。M1 1501复用+2补验不重跑。

G01/G02/G04/G05/G06/G08→S01/S02/S03/S06/S07/S08/S10→W00/W14→I00/M2-P00；随后A对应W02/W03/W07/W08/W09/W10/W11/W13、I02/I04/I05/I06/I09。正常：用户一次启用后产品完成后续链路；失败：真实业务错误由原判据检出并有界修复，未知不重抽。

P00先定义M2评测Protocol/Observation/Intervention/Assessment及接口，以唯一类型生成schema；采集只读本地产物，不调用生产。人工秒数必须来自真人显式计时，Coding Agent操作不记真人零监督。冻结合成新材料/要求/原判据；source与protocol摘要随观察保存。已批准阈值先冻结，缺测目标保持unknown。

授权：现有批准范围内开发与验证、合成隔离评测沿500k总账；不外发真实私有业务材料、不部署/提交/改MAEF、不扩大权限。当前真实MiniMax228109/500000，本次新增0。全仓检查点未到：A整体业务闭环尚未实现，先局部/关联与纵向。

当前契约：m2-effects.md；唯一模型src/apcore/eval/delegation_effects.py（待实施）。消费者M2/PROTOCOL、cases.json、基线与后续新版本逐例结果、评测器与测试；不改现有产品状态或生产数据库。AC-E01/DEV-06/DEV-10及O01/O02/O04/O05/O06/O08。P01等先补实体/接口卡再Coding，不能以P00类型通过标A完成。


## P01开工：接续配置与首条产品链

2026-12-04用户明确认可0.3的客户端边界并要求继续，现DEV-ROOT1.15/EXEC-ORDER1.2/M-TWO-PLAN0.3。现行顺序为P00→A合批→B；P00测量代码20关联通过，真实样本criterion/profile/config映射和真人测量仍未执行，保留待验。修改前源清单已冻结，可继续独立P01契约/实现，不等待真人材料。

本包G04/G05/G06/G08→S02/S06/S07/S08/S10→W02/W07/W08/W09/W10/W13→I06/M2-P01及P05公共接口。具体阻断：worker只推进已配置对象，不能接管委托后的技术衔接。正常：创建disabled配置→明确启用→产品创建原规划Job/绑定Run/执行/规则检查/版本Delivery；失败：已claimed规划未知不再派发，停下原配置且不影响人工Job。首项只接通已有确定性检查；查证、代码/语义检查的自动配置与自动修复按P02/P03继续，缺口保持needs_decision，不能标A完成。

契约task-continuation.md，唯一continuation_models.py；存TaskStore.records，无schema表迁移。配置与owned子对象创建共享事务；接口HTTP/两SDK/JS使用同一领域入口。实际派发在PlanningAdapter和工具网关复核owner当前状态、版本/根/授权/范围；不新增模型循环，不修改既有默认路径。停止不接管无关人工工作，不声称撤销在途效果。未知和费用仍原账本，模型额度不清零。

验证AC-R01/R03/A01/A02/C01/C02/D05/E01与O04/O05/O06/O08：API配置/启用/推进→实际文件→规则Delivery；真并发领取、阶段创建回滚、故障重开TaskStore/新进程、旧请求重放、停止后旧公共入口、改口/根变/授权撤销、越范围计划。A整体仍未稳定，当前不触发全仓。Web仅加薄SDK能力，UI最低真实验证留P05，不做重界面。


## P02首项开工：只读参考材料版本快照

同DEV-ROOT1.15/EXEC-ORDER1.2/M-TWO-PLAN0.3，用户已再次明确认可并授权继续。P01首项最终27专项通过，证据P01-VERIFICATION；首批A整体仍未稳定，不全仓。G01/G02/G05/G08→S03/S09/S07/S02→W01/W03/W07/W08/W11→I05/I09/M2-P02。

正常：用户明确披露context_paths（最多2个已允许的只读参考文件），实际read_file_chunk动作/回执→不可变PlanningContextSnapshot→原PlanningJob读取真实内容规划，文件未读不编造。失败：来源变化、回执矛盾、未知读取停止；不盲重读未知动作，不扩来源/权限。上下文路径首项与write_paths不重合，避免新功能在未定义目标文件写入前镜像校验前覆盖用户文件；读取待编辑代码的完整前镜像控制、模型needs_context分支/多轮、CSV程序统计及Intake lookup仍后续，不冒充P02全完成。

唯一契约planning-context.md；唯一类型planning_context.py；policy新增context_paths缺省空且序列化省略，旧请求/Job的payload和planning-v9保持；新快照绑定后单独协议后缀，schema仍唯一生成。副作用/费用/记录通过原Task/Run/Action/授权账本，无新默认授权。新字段只读归属，HTTP不返回正文。需补新材料实际影响Plan、快照变更/截断、停止、恢复、无披露不读取反例；主线程不开真实模型。此增量不改变批准范围或原O阈值。


## P03首项：复用语义自动评审并绑定接续归属

现行DEV-ROOT1.15/EXEC-ORDER1.2/M-TWO-PLAN0.3不变，用户已恢复持续目标active。P02首项已验证，见P02-VERIFICATION；仍不全仓。G04/G05/G06/G08→S06/S07/S08/S02→W07/W08/W09/W10/W13→I04/I06/M2-P03。

正常：用户在初始policy明确review模型/授权/累计调用上限，产品原子建立原ReviewAutomation及归属，沿现有独立输入/Job/Attempt/原判据Review→规则与语义合并Delivery；无人工逐Run串联。失败：停止/改口/预算/语义未知保留事实和原失败，不接管兼容但独立的人工配置、不反复抽样。此首项不等于有界修复或代码检查父授权派生已完成，先接明确领域接缝再继续。

契约task-continuation v3及review-automation增量：唯一ReviewBinding，TaskContinuation只存review_automation_id；原ReviewAutomation服务器可空continuation_id，创建与父归属同事务；原create/stop提取事务内helper共用，不能复制评审循环。原admit_job/check_active的_scope追加父门禁，保证所有原公开入口、响应接纳和后台worker都遵守；停止原子处理owned子配置/Job，人工配置不接管。预算共原Task与明确grant，上限不重置。代码/SDK由同一schema同步，默认None省略兼容已有请求。验收AC-A02/C01/C02/D05/V01/V02/R01/R03/E01，O04/O05/O06/O08；正常/失败/无授权/停止/并发归属回滚与原Review API关联验证。


### P03修复归属开工补充

P03新建执行归属关联123通过340.65秒（60033终态），无新增真实请求；当前实际累计229428/500000，意外1319单列。下一只改原Cycle共享prepare/commit/stop及父分派，不新写修复循环。G02/G04/G05/G06/G08→S03/S05/S06/S07/S08→W03/W07/W08/W09/W10→I05/I06。契约task-continuation v5/repair-cycles增量，元数据默认空省略兼容；owned_work从真实Cycle.attempts派生，状态/次数仍Cycle唯一来源。Scope元数据在各创建事务验证，不能凭新键/新Run/新Cycle越过父停止；公共人工路径无父保持。

正常：实际错误报告失败→自动原周期→有具体差异的修复计划→真实写入→原规则/语义复验→新交付。失败：无新进展/轮次或总规划资格耗尽/未知响应停止，原失败和原周期保留；不给更多预算/权限。现行源版本/顺序/客户端边界不变，A未稳定不全仓；本次关联集从实际共享Cycle/Scope/Review消费者选取，离线HTTP禁止。


### P03检查实际入口归属补充

接续复核发现：ReviewAutomation/RepairCycle/新Run/规划Job已有事务归属，但直接ReviewJob/CodeCheckJob创建与实际派发尚未核对已启用父接续；父enable也未发现独立排队检查。这会让底层入口绕过父范围/停止，阻断G05/G06的可信自主闭环。现行DEV-ROOT1.15/EXEC-ORDER1.2/M-TWO-PLAN0.3不变，普通批准内修复，不扩大权限。

沿原检查Job单次驱动添加事务归属与实际派发前复核；语义Job仅从真实ReviewAutomation解析内部父引用，客户端不能传父ID。代码检查父授权尚未接通时，managed版本直接新建/派发检查应拒绝，后续由明确绑定合法接入，不能临时放宽。历史同键只读重放、已保存事实查询和无接续人工任务保留。父enable/advance拒绝未接管的排队/运行/未知检查，已知终态不接管。

契约task-continuation v6，消费者review_jobs/code_jobs/continuation._guard，新增test_continuation_check_ownership负例及原独立检查关联验证；AC-A01/A02/C01/C02/R03/V02，DEV05/07/09。先补反例，原P03-REPAIR输入运行期间不改产品。真实请求0，不触发全仓。


### P03自动代码检查绑定开工

同现行源版本/执行顺序；首项修复关联67通过，检查底层归属反例已复现并修复、当前关联验证中，不将其当A完成。当前实际阻断：原CodeCheckJob需要具体manifest授权，修复后新材料不能被旧精确批准覆盖；worker未自动串联检查。已批准方案6.3允许有界父授权确定性收窄，采用唯一CodeCheckScope/CheckDispatchBinding/DerivedCodeCheckAuthorization，对原Task/Revision/project/criterion/profile/完整方法/runner/全部文件范围冻结摘要。

preauth不派生新预算条目：用户明确批准完整scope_digest的前缀，实际Job只派生带真实manifest的具体action，原父grant直接reserve/settle，避免两个账本重复预留。真实Task累计检查资格及撤销贯穿。此为批准范围内实现取舍，不降低权限，不改MAEF/隔离runner。契约check-dispatch.md先定义；新模块尚未接入主链时不声称自动检查已实现。正常产品worker自行检查/失败修复复验；失败scope变动/停止/撤销/未知等待不重发。稳定后合批原CodeJob与新增纵向/反例，A仍未稳定、不全仓。


### P03人工恢复下一接缝（设计核对，尚未实施）

本段记录后续必须覆盖的真实接缝，不是恢复接口已实现或放行：仅needs_decision、同TaskRevision/项目/范围，明确decision_ref及鉴权主体/UTC/expected_version，决定追加记录且幂等；stopped/closed和次数耗尽不得借恢复复活。未启用且因人工工作冲突而等待的配置，可在原人工工作确定结束后显式恢复/首次启用，不接管人工Job。

新grant只替换明确记录的授权引用，不能改模型/路径/判据/额度或原授权记录；实际Run沿原RecoveryTicket/有效grant，评审沿原AutomationResumeTicket，规划沿原ProposalAttempt/单次驱动身份，不能新建Job清零。需要提取原领域事务helper以便父决定/子恢复同事务，不复制恢复循环。根规划尚未派发和已生成Job的授权变化必须分别处理；共享proposal内核当前要求Attempt.preauth_id与Owner一致，不能只改父字段便声称原Job已补权。

特别核对：当前CodeJob的run在dispatch_claimed后只读原capture、绝不重派；但父进入needs_decision后，实际结果接纳仍经过active归属门禁。恢复设计须区分只接纳原已落盘回执的观察与新的有成本派发，允许安全对账的真实证据进入原Job，不能为了对账先把未知状态清零或放宽停止。无capture/模型claimed无响应/未结算资格仍不可盲重试。已停止的在途事实可以保留，不因此创建后续任务或代用户接受。

修复执行补权后，原Cycle可能仍等待execution_requires_decision；先沿原Run完成剩余工作，再用原Cycle既有可恢复条件接续，不另开周期。原规则/代码/语义失败保持；只有真实新材料和新证据才允许原修复逻辑前进。本批CODE关联运行时不修改输入；上述恢复差异在其终态后按契约先定义，再实现/反例验证。


P03累计资格存储反例：52关联已通过且输入与运行中快照一致。审查新check_capacity发现SQL遍历实际行会静默跳过父引用中丢失的Job，原始JSON truthy计数也没有使用唯一类型验证。虽本地SQLite事务不应产生此窗口，恢复残缺控制记录不能变零消耗；在新检查资格实际入口补可达/类型/归属检查。新增合成存储缺失/非法bool反例，只改测试自己的记录；实际模型/WSL仍0。关联只补此共享计数消费者，不重跑52项全组。


### P03恢复入口首项开工

实际基线：CODE主链52通过，累计存储异常先2失败后11关联通过；公开缺失引用/明确额度原因及原规则/资料/语义共享守卫另6通过121.39秒（18066 exit0）。源规范DEV-ROOT1.15/EXEC-ORDER1.2/M-TWO-PLAN0.3不变，A未稳定不全仓。G04/G05/G08→S02/S06/S07/S10→W07/W08/W10/W13，AC-A02/C01/C02/R01/R03/E01。

先接人的明确恢复决定/原阻断事实核对、同身份继续和尚未创建owned工作时的明确新grant，原policy/上限冻结、effective_policy统一派生授权，HTTP/两SDK/JS同一入口，resume本身零派发。已经创建的Job/Run补权仍按上节接缝继续，claimed未知/子周期待决定/已停止/次数耗尽不通过首项接口解锁，不因首项能工作便缩减原M2恢复目标。类型、事件、父记录、授权消费者和旧默认兼容同步；正常实际文件链及未解决/未知/旧版本/幂等反例验证，真实模型/WSL新增0。


### P03默认worker归属纠偏

恢复首轮39项为34通过/5新SDK预期异常类型错误；仅改5个夹具预期后原5补验全部通过23.10秒，未改产品/重跑34。随后针对默认limit25实测2项失败：父创建Run后旧池同周期直接执行；父source stale待决定后旧池又消耗子尝试并写recovering。真实文件/Run/观察均取自合成测试，原失败P03-WORKER-OWNERSHIP-BEFORE保留。

G04/G05/G08→S06/S02/S10→W08/W10/W13，契约task-continuation v9/supervision v3，AC-R01/R03/C01/E01。按原方案“worker只领取/调用接续接口”纠偏：owned对象只从父推进，无父旧池保持；不复制业务状态/预算，不误停原人工配置。新两项加原worker/评审公平性与恢复消费者关联；批次全局HTTPX阻断，不调用真实模型，A未稳定不全仓。


### P03既有规划/运行补权开工

29关联已证明后台只由父调度；源1.15/1.2/0.3不变。现有原Run RecoveryTicket/Action/步骤已能安全领取，但父等待状态和冻结grant使普通子入口无法完成父补权。G04/G05/G08→S02/S03/S06/S07/S10→W03/W07/W08/W10/W13；契约task-continuation v10/planning-jobs v10/recovery v4，AC-A02/C01/C02/R01/R03/E01。

实施取舍：人的父决定拥有当前授权，Job只保存明确决定引用并仅在无journal/未claimed时更新授权；旧已用/已完成事实不改。owned Run当前grant读取父有效授权，无父仍原票据；提取原恢复资格供授权待接续使用，不创建假租约，不重复账本，不改执行配置/Model输入。已创建检查配置补权及迟到证据接纳保留下一增量；所有新真实派发仍原Gateway/S07。下一批验证前在同一命令提前保存源码/测试/配置依赖身份，再启动，避免继续遗漏起点快照。


### P03检查补权与已存代码回执接纳开工

现行源1.15/1.2/0.3不变，前批56关联通过且293输入未变。G04/G05/G06/G08→S06/S07/S08/S02→W07/W08/W09/W10/W13，AC-A02/C01/C02/R01/R02/R03/V02/E01。当前阻断：已有ReviewAutomation固定父scope仍比较原grant，父恢复拒绝；queued CodeJob固定旧grant；父等待时原已落盘有效capture也被active派发门禁拒绝。沿原领域共享resume helper/票据及派发前检查补齐，不新建Job、不清次数、不重抽已知失败。

契约task-continuation v11/review-automation v3/check-dispatch v2/isolated-code-checks v4。Review追加原AutomationResumeTicket及父决定引用，原Job/Attempt历史不改；排队CodeJob仅在从未领取/无预留/无响应时改明确grant并存父决定引用。已checked结果保留原grant，未来不同材料使用新grant。代码capture仅在真实原派发/完整匹配材料/runner/结算/进程清理证据已具备时允许父needs_decision下原Job接纳，不调新进程/创建交付或继续循环；stopped/closed、未知清理/材料变更仍拒绝确定结果。未保存模型响应/未知派发不由补权解锁；模型原响应安全接纳仍后续。

正常：检查已排队撤权→父等待→明确补权→同检查身份→原检查/修复复验交付。失败：unknown无capture不再派发，停止迟到结果不确定发布，事务失败回滚父/子，已failed证据不重抽。离线全局禁网、原模型/代码合成回执标明；稳定后新纵向与原受影响检查消费者合批验证。A未稳定，不全仓。


### P02结构化CSV查证开工

前批67关联已终态且294输入未变；DEV-ROOT1.15/EXEC-ORDER1.2/M-TWO-PLAN0.3未变。按A原P02待办继续，不改变执行顺序。G01/G02/G05/G06/G08→S03/S09/S07/S02/S08→W01/W03/W07/W09/W11，AC-T01/T03/P01/A02/V01/V02/E01。已有summarize_sales_csv和独立整数分Verifier，但规划上下文只支持文本、CSV被拒绝；data任务仍需人把程序汇总交给Planner。

契约planning-context v3/task-continuation v12：新增csv_context_criterion_ids明确披露已有CsvSalesSummary方法的只读结构化汇总。源path/digest/业务policy从该Revision唯一方法取，不新维护一套口径；源必须在read_paths、不得在write_paths，能力显式允许。与文本合计最多2份来源；不把read_paths默认外发、CSV仍不能冒充文本全文。快照新增PlanningSalesSummary(criterion_id,SalesReport)与sales_summaries默认空省略，旧文本无CSV的JSON/manifest/协议身份保持；新统计payload用context-v2。原context-read-v1 Run/网关真实执行/回执、原PlanningJob及原独立Verifier复用，不新增模型循环。

正常：实际大CSV程序统计→只发有界结构化数字/异常采样→模型据此生成report.json→原独立整数分重算交付。失败：未知口径/来源变/回执篡改/越披露/停止不派发模型；已知同订单冲突保存原business_decision，不由模型猜答案。已结束读取重启只复用回执。模型理解仅离线合成控制、不能声称真实质量通过；动态needs_context/Intake/待编辑前镜像仍待实施，A未稳定不全仓。


### P05最小Web接入开工（历史；M2-D02后延期）

P02 CSV关联63通过且353输入未变，源DEV-ROOT1.15/EXEC-ORDER1.2/M-TWO-PLAN0.3未变。按A合批中P05接共享能力，不调整A→B顺序。G05/G06/G08→S10/S02/S06/S07/S08→W07/W08/W09/W13/W14；AC-C01/D04/R01/E01、O05/O06/O08。当前后端API/两SDK/薄JS已具备，但工作台还要求用户创建技术Job/Run/检查，缺一次配置/启用、必要决定、停止和交付的入口。

最小实现：复用console/task-workbench，单独薄ContinuationWorkbench消费已有API，无新业务状态/授权账本/执行循环；表单仅表达明确模型/已有grant、read/write/context披露及原检查绑定、固定有界上限。保存不派发，显式启用后仅原worker推进；GET/页面轮询不advance。只显示已保存事实，未被领取不得显示已执行。必要恢复保留expected_version/decision_ref及明确新grant；停止不声称撤销在途。交付通过已有Delivery读取/接受入口。已接管版本收起/禁用重复手工新建入口，内部context-read不当业务Run展示。

验证：node语法/必要静态消费者检查后，用隔离合成AP_HOME、显式离线模型且HTTP外连硬阻断的真实本地服务端和真实浏览器，UI创建/启用→原worker→实际文件/独立Delivery；一次已解决等待恢复、停止与未知展示。请求不得用写替身，浏览器关闭不重置后台/预算；浏览器自动化不冒充真人监督秒数。无Electron/重Web/部署/MAEF改动，P02余项/B/效果仍未完成，A尚未到全仓点。


### M2-D02范围偏差审查与纠正

2026-12-05用户要求追查工作台延期为何未被遵循。开工源1.15/1.2/0.3；证据冻结WORKBENCH-SCOPE-AUDIT.json。查明方案/验收/契约/下一步链条存在“只暂停重Web”的收窄及最小Web强制例外，非单纯入口缺失。已按用户明确决定同步1.16/1.3/0.4及契约v14，M2效果协议v2接入口径调整前无正式配对运行；源材料/阈值和历史事实不改。G05/G06/G08→S02/S06/S07/S08/S10→W07/W08/W09/W13/W14；AC-E01及DEV-03/07/10不变。只修改文档，不启动产品编码/浏览器/模型。下一后端批次按上方STATUS当前区选择并先给出实体/API与纵向退出条件；Web不再作为收口前置。


### 2026-12-05 M2剩余工作估算（评估，非验收通过或固定工期承诺）

依据M2-D02及当前源代码接续记录，按可验收结果合并为8项：前6项后台开发/工程收口，后2项目标评测/独立审核；Web工作台及其浏览器交互延期不计入，代码任务自身必要视觉检查保留。此清单不新增范围、不把已有P01/文本CSV/检查补权通过结果当未做。

| 项 | 对应包 | 退出结果 |
|---|---|---|
| 1 | P02 | 模型可提出有界needs_context，系统查证后继续原规划流程；总轮次/来源/调用受控，未知不重抽 |
| 2 | P02/I02 | Intake needs_lookup能在明确授权资料范围内查证并回流，保留原reserved_task_id/预算及人的关键问题 |
| 3 | P02 | 读取待编辑目标后按前镜像/原版本保护写入，资料或外部编辑冲突可见，不无声覆盖 |
| 4 | P03 | 原已保存规划响应在父暂停后的安全接纳、已证明未派发代码Job的显式接续；身份/计数/未知事实保留 |
| 5 | P04/P05-B | 条件实际决定派发、改口定位影响、原成果证明有效后复用；变化项重做且授权/检查不误继承 |
| 6 | P05后台/A-B工程收口 | API/两SDK实体与输入输出/错误/鉴权/幂等/CAS确定；真实后台纵向、修复及跨进程检查统一收口，必要整体回归按DEV5.1判断 |
| 7 | P00/P06 | 固定6正常+4故障的真实评测、对照配置/模型wire/预算与真实产物证据；质量/耗时/token/救援/真人监督按原阈值报告 |
| 8 | P06 | 独立审核、发现项修复复验和验收报告，人的接受另记；缺测不改为通过 |

粗估（低置信度，尚无完整剩余工作实测速率）：后台工程约16–24小时有效执行；完整验收约24–36小时有效执行，另加真人计时及独立评审的排期等待。假设不扩大范围、不发生重大设计返工、工具和服务正常；不承诺一个5小时窗口完成。每个后台业务批次结束后以实际完成量/耗时校正估计，避免按测试数量推断进度。全天总用时未完整采集，不给伪精确剩余百分比。此前工具/文档/碎片化损耗不能全部归因于工程必要复杂度。


### P02有界动态规划查证开工（2026-12-05）

源DEV-ROOT1.16/EXEC-ORDER1.3/M-TWO-PLAN0.4、TARGET-MAP1.1/IMPLEMENTATION0.3/DOMAIN-TERMS1.1/CONTRACT-RULES1.1/ACCEPTANCE1.1/TECH-CONSTRAINTS1.2已在当前上下文核对，M2-D02后台优先有效。HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，原差异保留；无遗留python测试。用户休息期间继续已授权后台工作，普通实现不新增审批。Web/Electron/生产/MAEF/部署不在本批。

对应剩余第1项，G01/G02/G04/G05/G08→S03/S09/S06/S07/S02→W03/W07/W08/W10/W11/I05/I09，AC-T01/P01/L02/A02/C01/C02/R01/R03/V02/E01。现状：planning_context只固定预读一次，PlanningJob只收Plan；不足材料只能失败或让人串联。正常退出：显式on_demand协议下首个模型建议needs_context→实际有界读取→新不可变快照→原规划作业/共用journal继续模型提案→原执行/验证交付；跨进程复用已完成读取。失败退出：越披露/同一范围无进展/轮次和总规划资格耗尽/来源变化/未知请求不重派，不伪造Plan或完成。

契约planning-context v4、task-continuation v15、planning-jobs v11、proposal-recovery-runtime v5。唯一新类型planning_context_requests.py：严格请求text(path/start/max)或sales_summary(已有criterion_id)、NeedsContextProposal、ReadyPlanProposal、服务端PlanningContextRequest及真实read_run_ids/sealed_context_id。policy.context_strategy缺省fixed且省略，on_demand显式启用新输出协议；原固定文本/CSV payload/摘要保留。needs_context是已接纳的查证建议，不是可执行Plan；原Job新增终态needs_context/context_request_id，原ProposalAttempt支持context_request_id的新版本，发布三者及父归属同事务。后台/两SDK从唯一类型继承，外部不能伪造server引用。

parent追加planning_job_ids/context_request_ids，保留原当前Job指针；规划总资格从所有原Job累计，新键/轮次不清零。最多2轮请求、每轮最多2项、每项文本≤8000字符，只读已披露context_paths或csv_context_criterion_ids；后续文本必须从实际next_char继续且full digest相同，重复统计/已EOF/重叠请求不算进展。每轮封存快照含原真实材料，旧Job固定引用自己的快照，不因新轮改变原journal输入身份。工具调用/查证Run仍原gateway/租约/回执/结算。修复规划暂沿原失败证据及最新快照，不在本批额外引入修复阶段的动态查证协议；Intake lookup/待编辑前镜像/其他恢复窗口仍后续，不冒充P02完整完成。

验证合批：新增动态实际文件/真实payload/原HTTP配置与跨进程、额度/未知/无进展/越权/来源/发布回滚；原固定文本/CSV、planning journal及接续资格消费者。离线模型/HTTP硬阻断，不调用真实MiniMax；启动前冻结相关源码/测试/配置/规范输入，本批稳定后统一关联验证，不全仓。

### P03原规划响应暂停后事实接纳开工（2026-12-05）

DEV-ROOT1.16/EXEC-ORDER1.3/M-TWO-PLAN0.4未变；HEAD18d023310f1c204dd569a1d09828f6eb08b88a32及所有既有差异保留。选剩余第4项的原响应窗口：P02动态103关联通过/356起点输入不变后继续。G04/G05/G08→S03/S06/S07/S02→W03/W07/W08/W10，I05/I06，AC-R01/R03/A02/C01/C02/V02/E01，DEV-03/05/07/09。普通已授权实现，无新外部权限。

现有PlanningAdapter._input一律assert_owned_dispatch；父等待时共有journal可能把原received转unknown，无法安全接纳。正常：发布事务中断→原received保存→父等待→原run/reconcile仅本地接纳原Plan或needs_context→父仍等待→明确补权/恢复原身份。失败：停止竞争、来源/模型/输入变化、无效响应或unknown不得新模型/Plan/读取。契约planning-jobs v12/proposal-recovery-runtime v6/task-continuation v16先定义内部observation_only；共享runtime原循环复用，Observation不能准备/claim/纠正/finish未知，数据库发布时再核对父。API/两SDK继续原run/reconcile，未新增客户端逃逸字段。固定和动态建议/Plan、并发停止/来源变、未知/无效/跨进程及原journal消费者合批验证，禁真实HTTP；Web、Intake、前镜像、已证未派发CodeJob、B/效果仍未完，A未稳不全仓。

### P03已证未派发代码Job显式接续开工（2026-12-05）

上层1.16/1.3/0.4未变，HEAD及原差异保留；前批P03-PLANNING-OBSERVATION原106通过/357输入一致后补剩余第4项后半。G04/G05/G06/G08→S06/S07/S08/S02→W07/W08/W09/W10，I04/I06，AC-R01/R03/A02/C01/C02/V02/E01及DEV-05/07/09。实际code_jobs.run_code_job已区分RunnerUnavailable与未知，却都保存unknown，补权只收queued，已证明未启动检查仍无法同Job恢复。

唯一类型code_models.CodeNonDispatchEvent，isolated-code-checks v5/task-continuation v17：原分支留不可删除的未派发及释放预留证据，显式父resume一次恢复同Job，Task/binding资格由历史claim保持。当前Job返回queued不是擦除原事实；最多一次且未知/旧无证据/停止/输入变化不解锁。原public run不自动恢复，父/子事务一起回滚。相关容量消费者改为has_dispatch_qualification，原cap未增加；新事件默认省略兼容旧Job。验证新回执、缺释放、错误摘要、停止/材料变、一次上限及原检查补权/容量合批；真实transport/模型均替身并标明，不调用WSL/模型。Intake/前镜像/B/效果仍后续，不全仓。

### P02/I02需求lookup接缝核对（2026-12-05，设计记录，尚未编码）

已读intake.py/intake_sessions.py/intake_proposals.py、api_models、原确认store.confirm_draft、原worker和Intake会话契约。阻断是原needs_lookup已保存草案，不能自动读资料并建立新的理解尝试。确认前reserved_task_id不是Task：不能造占位Task/Run/Action去套用已确认任务网关，不能因新Attempt重置预算、替人回答ask或自动确认。

最小实现方向：CreateIntakeSessionRequest显式可选lookup_policy（默认null省略兼容旧请求）只披露最多2个项目UTF8文本相对路径、原工具批准引用及最多2查证轮次；非空需实际项目，服务端固定项目根。CSV仍须现有明确业务方法，不在此文本lookup增量里冒充支持。配置不触发读取，原显式execute首次领取时启用后台查证；无配置会话行为不变。

单独IntakeLookupState记录配置/冻结workspace、reserved_task_id/session身份、运行位置/停止/有界round引用及version。它不是Task/Run，也不改变Intake输入用的Session.version；避免启用元数据使已冻结ProposalAttempt输入失效。原worker只调用有界advance_lookup，pending原IntakeAttempt仍经run_attempt和同一proposal_runtime，未增加LLM恢复循环。recorded needs_lookup才读已披露片段；有ask的needs_decision立刻交人，draft就等待人的确认。一次阶段最多一次实际读取或原解释作业。

每次只读必须先持久claim、经原preauth/budget/停止/路径保护、调用唯一native read_file_chunk、保存有界真实TextChunk/原始receipt及digest与结算证明；来源ID回指查证证据，不将模型或用户填写URI当已查证。执行中断后只有原receipt/材料/结算可对账时复用，否则unknown且不重读。每轮来源先前digest/next_char固定，已EOF仍needs_lookup或轮次耗尽明确等待，不能无进展空转。新原IntakeAttempt继承model/preauth/dry/格式纠正策略及原clarifications，添加真实SourceRef，保留原草案和当前reserved_task_id预算；原create_attempt仍提供幂等/CAS，自动创建需同事务登记查证归属，避免重启重建。

停止复用原stopIntakeAttempt：只对所属当前托管会话阻止后续lookup，保留已recorded草案事实，不能因再次执行旧终态重启。确认仍由人；确认前核对所有查证来源/receipt当前版本，不能把陈旧材料升级成已确认事实。公共GET/两SDK投影需要同一状态/契约及只读查询；新状态API具体卡在代码前再锁定，不以本设计记录宣布能力已实现。

G01/G05/G08→S01/S09/S07/S02/S06/S10→W01/W02/W07/W08/W11/W13/I02/I09，AC-T01/T03/R01/R03/A02/C01/C02/E01。合成模型、真实文件和新进程验证正常查证回流、人决定优先、截断/来源改变/越披露/预算/停止/未知/并发与原身份确认；代码/工作台/Electron/外部数据不在本批。当前P03-CODE-NONDISPATCH原测试运行中，禁止修改冻结src/tests/contracts/plans，先接原终态，再锁定此批唯一契约与开工记录。

### P02/I02需求文本lookup实施开工（2026-12-05）

前批P03-CODE-NONDISPATCH 50关联通过、358起点输入不变；无测试在途，DEV-ROOT1.16/EXEC-ORDER1.3/M-TWO-PLAN0.4及G/W/AC源未变。按剩余第2项选择P02/I02，HEAD18d023310f1c204dd569a1d09828f6eb08b88a32全部原差异保留。G01/G05/G08→S01/S09/S07/S02/S06/S10→W01/W02/W07/W08/W11/W13/I02/I09，AC-T01/T03/R01/R03/A02/C01/C02/E01。契约intake-sessions v4先锁定，新的状态不改变Session输入版本/任务确认语义，工具动作归属尚未确认的Session，沿reserved_task_id预算，无假Task/Run/Action。

采用上节已核对接缝，小型文本查证状态仅组织唯一native工具和原解释job，不复制LLM循环。实体/字段/状态/API/兼容/停止/补权/确认前新鲜性见唯一契约v4；API/两SDK及worker调用同领域入口。普通实现/合成测试已授权，无真实外部写入/模型/WSL/MAEF/Web。正常退出为原HTTP创建/execute→原worker实际查证→新原Intake草案→显式确认同预算Task；失败/新进程/并发/父子发布/预算/关键人问题必须验证。暂不全仓，A仍缺编辑前镜像及真实后台总闭环，B/效果未实施。

P02/I02首批54通过后源码自查新增4项反例均已实际失败（P02-INTAKE-GUARDS-BEFORE，原74649 exit1，输入未变）：全局deny未消费、预留释放竞争仍记recorded、确认不查原结算、手工Attempt抢活跃查证。最小修复沿原sandbox.classify/完整结算证明/内部lookup归属，不增加权限或范围；正常及原输入消费者结果复用，只补增量与直接受影响的Intake链。原失败不可删除，不称首批54覆盖这些边界。

### P02待编辑前镜像接缝核对（2026-12-05，待锁定契约与实施）

需求lookup增量16通过、361输入未变后选择剩余第3项。现状context_paths必须与write_paths不相交；native write_file无原版本约束，规划到实际写入间外部编辑可能被覆盖。RepairEvidence已有实际失败产物digest及prior_plan（字面值实际写入代码），不能因此把旧上下文标成当前文件。

建议最小接缝：显式policy.editable_context_paths（默认空省略，与readonly context/CSV合计最多2个来源）只允许read_paths与write_paths交集的文本；沿原context-read-v1/native工具/回执取得前镜像，对模型明确标记历史可编辑前镜像，固定/动态披露均从唯一policy生成。写此类路径前要求已覆盖从0到EOF的连续文本及同一full digest，不能读到截断片段就无声重写全文。根Job/原修复/动态来源历史保持，readonly来源规则不变。

不增加模型填写expected_digest参数，不改变write_file@v1公共schema/旧Plan参数摘要；期待版本由服务端从不可变前镜像与同父已知成功写入回执派生，再以调用上下文传给唯一native writer。原模型不能靠填digest授权覆盖。原工具网关/预算/Action/回执不绕过。第一次写绑定原读到版本；同父后续/修复写绑定最新已证实自身写版本；任何未知/外部编辑先等决定，不把文件同名当未变化。

前镜像成为历史事实后不能因自身成功写入就让_guard误报资料陈旧，也不能忽略外部编辑：read_material验证原读取receipt/结算，叠加原父owned写Action的真实receipt/完整结算，以最新已证自身效果核对当前文件。readonly来源继续实际原版本校验，未知/失败Action不作为可复用证明。修复模型看到标记的原前镜像和原失败prior_plan实际字面值代码（其实际文件版本由原RepairEvidence再次证明）；不造新原文或把旧前镜像冒充最新。可编辑目标write content须字面值，动态未证明的生成内容不能在此首版冒充当前代码。

真正写入处再检查期待版本：Windows独占写/删除共享的文件句柄内核对完整SHA、普通文件/链接边界，再写/flush/fsync；在版本检查前不截断。对当前Windows本地产品实现，不把普通Python锁/Prompt称为阻止外部编辑；无可用同等原子保护的平台拒绝此可编辑路径写入，不降级覆盖。普通旧无此policy路径保留原行为。写前确定冲突明确write_version_changed且零文件覆盖；执行中写失败仍unknown，不误判未写。具体异常与Run/父展示须稳定可读，未知不自动重派。

下一先按实际实现锁定实体/API/旧摘要兼容契约和开工映射，再写代码与实际文件竞争/重启/原修复闭环测试。此为接缝设计记录，不是已经实现或通过；不得基于本段宣布P02/A/M2完成。规范仍DEV-ROOT1.16/EXEC-ORDER1.3/M-TWO-PLAN0.4，Web/Electron/MAEF/生产/部署边界不变。

### P02编辑前镜像实施开工（2026-12-05）

前批P02/I02原54+增量16通过按实际输入复用（有重叠），无测试在途；上层1.16/1.3/0.4、HEAD和原差异保留。选择剩余第3项，G01/G02/G04/G05/G06/G08→S03/S05/S06/S07/S08/S09/S02→W03/W05/W07/W08/W09/W10/W11/I05/I06/I09，AC-P01/L02/A02/R01/R03/V02/E01，DEV-03/05/07/09。已有无条件native写和readonly披露不支持代码编辑前镜像，规划至执行外部改动可能被覆盖。

唯一契约planning-context v5/task-continuation v18锁定显式editable_context_paths/快照editable_paths及历史角色、完整连续前镜像、字面值编辑、同父已知自写证明、派发前固定服务器期待条件与Windows真实写处保护。write_file公共schema/原参数摘要不变，条件不是LLM权限；不支持平台拒绝保护写，无宿主降级。唯一低层执行模块conditional_writes提供内部条件上下文及版本冲突类型，tasks/edit_preimages派生已授权期待条件，原gateway/Action/预算/RepairEvidence复用。正常：真实源文件→原规划payload→受保护写→原独立检查/失败修复→交付；失败：外部修改含紧邻真实写竞争、未完整读、未知、停止、链接/无保护平台拒绝且不覆盖。真实合成项目文件/线程及进程、原修复/readonly兼容合批，LLM/隔离checker替身明确，无真实模型/WSL/MAEF/Web/生产/部署。A未稳定，不全仓。

### 后续B接缝预查（2026-12-05，只读设计，未开工编码）

当前P02-EDITABLE-PREIMAGE原关联测试90697仍运行，365输入冻结，不修改src/tests/contracts/plans。M2修改前副本实际位于SOURCE-BASELINE.runtime_root/frozen，264项全匹配原SHA，证据P00-BASELINE-RECHECK.json；runtime_root本层不是源码目录。此检查不代表已跑旧版行为/真人基线，正式效果前仍冻结实际wire/config/方法/评分及原材料。

P04现状：未发现impact/reuse模块；store.revise只创建新Revision/Task引用，旧派发由现有currentRevision门禁阻止，没有RevisionImpact/合法跨Plan成果引用。ready_steps只使用已有祖先事实，true/false/unknown和严格标量类型已实现；依赖是AND，不能宣称任意条件分支/并行编排。B应先用真实产品链验证现有受支持条件，再按实际失败补缺，不另造表达式平台。

需要注意的变更边界：改口时记录实际仍在途Action并保留旧Plan/Run/Delivery/Acceptance，租约失效不代表无外部效果。新版本不能在旧未知上盲目接管；现有unowned Run门禁只能证明部分安全，旧Run已stopped但Action仍dispatched/unknown也需明确对账，不因换Revision/grant清空总资格。只读影响记录/GET不派发。原工具/已存回执能证明的事实优先复用，无法证明继续needs_decision，不代填执行成功。

成果复用先明确语义：可以证明旧产物未变并作为新Plan真实输入，与跳过新工具调用复用旧只读输出是两种不同证据。不得复制旧Action到新Run、移植旧passed或凭同名文件声明复用；所有消费需指回源Action/输入版本/实际digest，当前授权和新判据仍重新检查。若采用实际读取未变旧产物，应报告为产物输入复用，不能冒充零重读或通用跨Plan执行去重。具体最小范围/实体/API/验收在A后台纵向稳定后锁定，不以本预查替代批准方案或宣告B已实现。

### A后台合并纵向验收开工（2026-12-05）

P02-EDITABLE-PREIMAGE原89通过、365输入未变，前述P02/P03增量按实际摘要复用；无测试在途。当前第1/2/3/4项已具工程证据，尚需把Intake→确认→配置/启用→worker实际查证/规划/执行/独立失败修复/交付串成同一真实后台用户链。上层1.16/1.3/0.4及现有契约不变；本批仅新增合并验收场景和记录，不另写产品编排。G01/G02/G04/G05/G06/G08→S01/S02/S03/S06/S07/S08/S09/S10→W01/W02/W03/W07/W08/W09/W10/W11/W13/W14、P01/P02/P03/P05-A，AC-T01/P01/V01/V02/R01/C01/C02/E01。

测试驱动只通过原HTTP/SDK创建/显式execute需求、由原worker完成lookup，明确人确认后一次配置/启用；之后不代建/运行Job/Run/Cycle/Verification，观察原worker实际产物/规则检查/失败修复及Delivery。两条正常/可修复受控案例，模型为明确离线替身，真实材料/HTTP/backend/worker/文件/独立规则为真；不代填真人监督/真实LLM效果，不执行Web/WSL/MAEF/生产操作。此组合通过后再依据DEV5.1三问判断B开始前的整体完整性检查点，不因本段开工自动全仓。

A合并2条通过后，查到新Intake状态与原Model授权的未派发恢复接缝：现有过期grant会进入原journal claimed/unknown，Lookup仅支持读取grant替换，不能明确补模型grant。先以新增2个反例复现（初始pending和查证后pending），原16881在途；待终态后只允许未prepared原Attempt补权，原输入/SourceSessionVersion/预算/轮次/请求回执不改，已claimed/未知不重发。该问题阻断正常补权边界，属于A原G05/G08，不新建LLM重试机制或扩大权限；下一契约先提升intake-sessions局部版本。

P03/Intake补权开工：原16881新增两项复现均实际失败27.12秒，输入未变，原失败保留。局部契约intake-sessions v5先定义pending前置检查/唯一model_grant_ref/原Attempt授权决定；G05/G08→S01/S06/S07/S02/S10→W01/W07/W08/W10/W13，AC-A02/C01/C02/R01/R03/E01，DEV-05/07/09。仅never-prepared原位置可明确补权，原身份/版本/预算保留；prepared/unknown拒绝，原payload协议不变。前述合并A与旧无lookup消费者结果复用，补新2正例、未知/错误scope/事务回滚及直接lookup/API消费者增量，不全仓直到收口。

### A整体完整性检查点：DEV5.1三问（2026-12-05）

1. G01/G02/G04/G05/G06/G08、P01/P02/P03/P05-A已定义的最小用户闭环为原HTTP/SDK输入→有界查证→人明确确认和一次授权启用→原worker读取/规划/实际文件或程序处理→原独立规则/语义/代码检查及有界修复→版本Delivery，人的接受保持另记。A-BACKEND-FLOW 2条正常/实际错误后修复已由原worker全程完成；P03/Intake补权37关联同批复验合并链，P02编辑前镜像89包括真实Windows竞争/新进程/原代码Cycle、CSV63包括10000行真实程序及独立整数分检查，P03原检查/恢复106/50及此前原review/repair证据按输入复用。涉及LLM/隔离checker的替身明确，M1实际隔离运行证据仍只证明原执行器；此为工程闭环稳定依据，不是M2全部O/真人监督/真实模型验收。
2. A跨Intake/共享journal、TaskStore事务、父子授权/预算、动态上下文、native写处/回执、worker/API/两SDK形成多批共同接口变化。后续B要修改Revision切换、在途事实对账及成果引用，若沿未核对的旧持久化/执行器/账本/导入兼容假设前进，有较大跑偏风险。本次一次完整pytest支持“以A当前整体工程基线进入B”的判断，不宣布完整M2完成、不恢复Web或开工M3/M4。
3. 局部和实际纵向已覆盖当前主要分支，但不能充分覆盖Legacy/LangChain执行器、子代理/记忆/备份/CLI/旧API与schema导入及旧授权入口，故一次全仓必要。完整回归期间冻结实际src/tests/scripts/config、根规约/依赖、当前契约/计划、EXEC-ORDER及实际评测fixtures/protocol，逐文件SHA及真实字节副本，独立AP_HOME/basetemp、全局HTTPX真实transport阻断。原45746及本轮所有测试已终态；Get-Process未发现python在途，不重复已存在全仓记录。日志/起止/PID/会话/退出码/前后源核对据实保存。

当前“已到待执行”。全仓期间只读排查及eval设计/记录，不修改参与输入，也不开始B产品编码；失败先保留原终态，合并修复后只复验受影响集合，是否再全仓按新增风险决定，不为一次全绿重跑无关项。工作台验收按M2-D02延期，旧UI/static回归仍可揭示兼容问题，不能借延期把后台失败忽略；全仓通过也不冒充工作台浏览器验收或真人用时。新真实模型评测仍未启动，累计229428/500000不变。

### P04/P05-B 开工：条件实际派发（2026-12-05）

现行DEV-ROOT1.16/EXEC-ORDER1.3/M-TWO-PLAN0.4；TARGET-MAP1.1/IMPLEMENTATION0.3/DOMAIN-TERMS1.1/CONTRACT-RULES1.1/ACCEPTANCE1.1/TECH-CONSTRAINTS1.2无变。HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，git实查大量既有修改/未跟踪全部保留。原A-REGRESSION1694通过与444项起点一致，复用、不重跑。用户“你继续推进”沿已批准B；不推进Web/Electron/M3/M4/混币种，无部署/提交/生产/MAEF修改。

选择M2-P04/P05-B（不是历史M1 B队列）：G02/G04/G05/G06/G08→S03/S05/S06/S07/S08/S10→W03/W06/W08/W09/W13，I05/I06；AC-L02/D05/V02/R01/C01/E01、O02/O04/O06/O08。现状planning.validate_plan没有条件祖先校验；orchestrator在一轮只有skip时直接unresolved，ready_steps不传播skip，导致不选择的分支子树不能收束；结构化read_file_chunk真实内容不能作为条件。

唯一契约planning v11先定义Condition.output_pointer（默认空且序列化省略保持旧请求摘要）、真实输出标量比较、严格类型、祖先引用和skip传播。不增加表达式/脚本或新LLM循环；原Action网关/租约/预算/独立验收继续。普通旧不认识的事实保留unknown阻塞，不能充当批准；识别的<id>.output/succeeded必须来自依赖祖先。新增条件指针仅.output、最多16段字符串键/非负整型，缺失/null/非标量/类型不符均unknown。条件false子树skip保留真实原因；只依赖成功步骤的AND语义不变，无任意OR join。

退出案例：真实read_file_chunk读取flag后true路径写report、false路径及其子树零派发，正确路径继续原独立TextContains检查；unknown不写文件，跳过全部验收仍requirements_uncovered；兄弟/自身/未知祖先引用在持久化前拒绝；旧无指针条件dump完全兼容。先保留新增失败，再实现与原规划/执行/恢复/模型schema/后台API消费者合批验证。B尚缺RevisionImpact/在途保护/跨Plan有效复用，条件子项不冒充B完成；本批不触发全仓或真实模型。

条件子项原14项中9失败已保留，最小实现后90关联通过（原2527，164.56秒，输入未变），原A全仓复用为历史基线，不称本次差异已经全仓。

### P04/P05-B 开工：RevisionImpact与旧在途门禁

沿上节同一1.16/1.3/0.4和全部源版本/原HEAD/授权。G01/G02/G04/G05/G08→S02/S03/S05/S06/S07/S10→W02/W03/W07/W08/W10/W13，I05/I06；AC-T02/L02/A02/R01/R02/R03/D05/E01，O01/O02/O04/O08。TaskStore.revise仅写Revision/current引用，旧Action即使dispatched/unknown且Run stopped，新版Run仍可能领取；父_guard只查unowned Run状态，不查旧动作。

先定义change-impact v1：与新Revision同事务生成不可变RevisionImpact，保存实际字段差异、受影响旧Plan/Step、判据/授权待复核引用及原在途动作，不推断语义等价；GET投影实时未知动作，不启动执行/取消/模型。新Run领取/每次派发原事务检查所有更早版本dispatched/unknown，旧Run stopped/lease过期不消除门禁；原记录晚到回执仍可保存，不修改旧Delivery/Acceptance。原同版本恢复不受此门禁改变。

新版本父配置仍需明确当前授权；不继承旧enabled/passed/权限。旧版本排队Run不应无期限阻断新父，但旧在途动作必须先核对；原currentRevision门禁继续阻止旧Run。此批不自动取消/删除旧工作、不新增通用对账/补偿能力，unknown无证据继续等待。正常：改一项要求→影响记录→旧明确完成→新版本可继续；反例：旧Action派发后stop/revise→新Run零派发，真实晚到回执后才允许继续。事务失败/幂等重放/跨租户/API及两SDK须合批验证。成果复用仍下一部分，不能以影响记录存在声称完成B。

P04-IMPACT首批103项：102通过，1项旧事件总数断言失败；新增revision.impact_recorded使4→5，与v1同事务要求一致。原失败保留，不删事件规避；改为逐项精确事件序列并补“真实写成功但回执未存→旧Run stop→新父等待→原回执对账/结算→明确resume零模型”纵向反例，仅复验该失败和新增链，不重跑102项。局部task-continuation提升v19及索引，主体授权/目标/EXEC-ORDER无变化。

P04-IMPACT-INCREMENT原测试终态11通过4.78秒、输入不变。原102通过按输入复用，1旧失败改为同事务精确5事件并已补验；真实原生写→原回执持久窗口→旧stop/revise→新父needs_decision→原回执/结算→显式resume已覆盖，不称一次114全绿。

### P04/P05-B 开工：只读文本结果复用

沿1.16/1.3/0.4与已核对G/W/AC源/HEAD；选择M2-FAULT-02规定的先形成只读结果后改要求、保留有效部分。G01/G02/G04/G05/G08→S02/S03/S06/S07/S09/S10→W02/W03/W07/W08/W10/W11/W13，I05/I06/I09，AC-T02/L02/P01/A02/D05/R01/E01，O01/O02/O04/O05/O08。现有跨版本read_material严格拒绝，正确行为不能简单放宽；新增显式复用证明，不伪造新Run/Action/Step成功。

planning-context v6/task-continuation v20定义唯一ContextReuseSelection/ReadonlyContextReuse；仅固定策略、最多2个明确披露的readonly UTF8文本，复用本Task同项目根更早版本原生context-read-v1已成功来源，原参数/能力/回执/结算/快照manifest及当前全文件digest均核实。源不是可编辑前镜像/CSV/任意Plan动作，首版不递归复用链。新父仍须当前read_paths/能力/显式grant覆盖相同精确参数、停止与Task预算；不沿用旧授权/判据passed。

新proof有当前父/版本/来源全部身份、旧sourceRun/Action/输入manifest/参数摘要/能力版本/回执和输出摘要/创建授权UTC；新快照引用proof和原始read_run_ids，父owned.context_run_ids只含自己真正派发的Run。复用免去新read_file_chunk工具派发/授权计次，但仍本地读取字节核对新鲜性，不宣称零文件IO或费用改善。新Revision独立规划/执行/检查/Delivery；旧证明不改变旧事实。当前grant撤销/文件变化/未知/跨Task/伪引用/新范围不符均拒绝，proof+父引用同事务，回滚无悬挂。

退出：原worker实际读文件形成旧结果→改口新明确配置含reuse_sources→新worker使用原事实规划/新实际产物及独立检查，累计原读取Action只有一次，新需求真实重做；坏引用/来源变更/授权不符不调用模型、不写新文件；新进程读取同proof；原无复用/动态/CSV/编辑前镜像消费者关联验证。真实LLM、真人效果/P06和B总验收仍未完成，不启动全仓或Web。

只读复用首批P04-CONTEXT-REUSE原36714：62通过183.42秒、输入未变。实际拒绝来源变动/回执改变/错误归属/当前读权限、proof发布原子回滚及动态/CSV/编辑前镜像/版本消费者同批通过。下一补强B同链：先让旧Plan真正交付，改判据后新Plan使用原只读来源，原worker跳过错误条件子树且仅一次新写→新独立判据/Delivery，旧交付保持；并用真实新进程读取proof、撤销当前grant后零模型。只跑新增/被增强场景，62中无关结果复用，不按窗口重跑全仓。

B-FLOW首批2通过/1测试子进程隔离夹具失败：旧交付→新判据/跨Plan复用/错误条件子树零派发/新检查完整链已通过；child把socket.socket类替换成函数，导致ssl导入继承报TypeError，未执行产品读取。保留原失败，只改为阻断connect/connect_ex以保留类契约，复验该一个新增进程/撤权场景，不重复已通过两例。

### 2026-12-07 开工：自检两处失败适配 + 审批放行→工具执行回归覆盖

源版本DEV-ROOT1.16 / EXEC-ORDER1.3 / M-TWO-PLAN0.4 / TARGET-MAP1.1 / ACCEPTANCE1.1 / DOMAIN-TERMS1.1 / CONTRACT-RULES1.1 不变；HEAD bdfd37ebb6f223c9e0eda7a4919dea4f734669b6d831c158939115e7d9c5b7ab，工作区既有已跟踪改动（32文件）与未跟踪新增模块（src/apcore/execution、tasks、verification 等）全部保留。本包不动既有未提交成果、不部署、不改MAEF发行包、不调用真实付费模型。

用户已明确同意的执行顺序：先修自检两处失败（属自检口径适配，不放宽产品约束）并补审批链路回归；再把本轮事实写回STATUS与M2接续记录；再按包提交；之后推进P06真实配对评测与真人监督测量，最后独立审核。

现状证据（本轮实测，非历史数字）：

- 全仓回归实测 1728 passed（22:14，exit 0），日志 `.scratch/pytest_baseline_20261207.log`；上一轮记录的1129与本次1728口径不一致，不可相加，以本次为准。
- 自检（doctor）45项中2项失败：
  1. 沙箱与审批 →「批准后工具没有执行」。根因：新增的文件访问边界把运行私有根（agent_home、tenant_home、已登记租户home）列为禁写区，自检脚本写入 `.agent/state/_doctor_sandbox.txt` 正好落在该根内，工具被边界拒绝，文件自然不存在。
  2. 多租户隔离 →「A 的任务没跑完 status='unverified'」。根因：状态判定口径已改为「执行结束但未经独立检查＝结果待核实」，自检仍断言旧的「完成待验收」。
- 文档检查脚本与前端脚本检查均通过；M2冻结输入435个文件SHA与当前工作区全部一致（0 changed / 0 missing），说明工作区未偏离上次冻结输入。

本包G01/G02/G05/G06/G08→S02/S06/S07/S08/S10→W07/W08/W09/W13→自检项14/18与新增回归用例；AC-E01（行为自检）、AC-R03（授权放行后真实执行）、DEV-03/DEV-05/DEV-06/DEV-10。

用户行为变化（正常例）：运行自检时，沙箱项改为在一次性临时工作区里真实写一次文件并核对文件真实存在——审批放行后工具确实落地，结论仍由实际文件说话；私有根禁写的产品约束同时被显式断言保留（自检自己会验证往运行私有根写会被拒）。

用户行为变化（失败例）：多租户自检不再把「未经独立检查的结束」当成完成；一轮跑完但产物未验证时状态是「结果待核实」，自检按这个口径判定，并明确不接受把它算作完成。

契约与不变量位置：`src/apcore/contract.py`（状态词表与终态）、`src/apcore/runstate.py`（唯一状态判定处：done→结果待核实）、`src/apcore/execution/file_access.py`（运行私有根/安装根禁写边界，本包不改）、`src/apcore/tools.py`（write_file→_safe_path→check_project_path）、`src/apcore/cli.py`（自检项14/18实现位置）。

代码位置与影响面：只改 `src/apcore/cli.py` 两处自检断言与写入落点、增补测试；不改 file_access 的私有根语义、不改 accept_run 的验收收紧、不改状态判定处。消费者的状态口径（SDK/HTTP/控制台）不动。

不在本包内：P06真实配对评测、真人监督计时、独立审核、Web工作台（仍延期）、官方 create_agent 迁移、混币种、M3/M4。真实模型评测额度未获授权前不启动，保持 unknown。


### P06代码样本检查方法适配开工

B核心后台关联/纵向与真实新进程已取得分层工程证据，P06仍未完成。沿DEV1.16/EXEC1.3/M-TWO0.4及原冻结6+4材料，不修改fixture/request/预期，不恢复Web工作台。G06/G05/G02/G08→S08/S07/S03/S10→W09/W07/W03/W14，AC-V01/V02/A01/R01/E01，O02/O04/O05/O06。源证据code_check_contracts/isolated_worker/isolated_checks/code_models：M1 profile只支持discounted_total(amount,percent)和login_button_color/#login-submit；M2冻结材料实际为discount(amount)固定85折/负数拒绝，primary/#login-button，不能拿旧profile通过当原样本验收。

独立受限检查契约v6新增两个有界版本：discount-fixed85-v1（实际调用discount(amount)，正常/半分向上/零/负值拒绝/原单amount签名5项可信外部断言；负值样例含-1、-0.01），login-brand-primary-regression-v1（固定primary品牌字段/#login-button及同选择器backgroundColor声明式回归，实际Chromium和截图）。原3profile保持，不接受任意命令/选择器/代码oracle，不移植历史通过。新profile是明确能力范围，不宣称支持任意项目/折扣规则。

唯一类型/生成schema、worker允许集/输入/结果完整性/identity、SDK消费者同步；旧运行器按SHA保留，需精确安装新内容到既有专用WSL版本目录，先身份/隔离检查后实际合成好/坏候选，不修改MAEF/发行包/生产。新runner安装属于先前已授权独立本地测试环境，仅固定root-owned路径追加版本；若运行环境需要新增提权/安装其他组件再具体记录。旧版本真实证据保持独立，不伪造新profile已运行。局部/负例/实际隔离控制合批，不启动全仓或正式真实LLM直至每例mapping/config冻结。
### 2026-12-07 开工：P06 配对评测配置与判据映射冻结

清单修订及源文件 ID／修订：DEV-ROOT1.17（本次只做入口现状描述的事实更正，未改目标／顺序／契约／验收／权限）、EXEC-ORDER1.3、M-TWO-PLAN0.4、TARGET-MAP1.1、ACCEPTANCE1.1、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、TECH-CONSTRAINTS1.2 均不变；评测契约 m2-effects v1 不变。HEAD eb9bd56（上一轮四包提交后的提交点），工作区在本轮开始时干净。

现行执行顺序与所选阻断项：用户已同意的顺序中，第③步“按包提交并推送”目前只完成到“提交”——仓库没有任何远程地址（git remote -v 为空），推送无法执行，需要地址；第④步“P06 真实配对评测／真人监督→独立审核”尚未启动，因为真实付费模型额度尚未取得授权，真人监督秒数也还没有真人计时。本包只做该步骤的前置件：把评测要用的模型／权限／资源／评分口径与逐例判据映射固定下来。

实际代码基线：基线冻结副本 264 个文件（对应提交 bdfd37e 的源清单），候选工作区 310 个文件。

用户授权范围／本次可执行动作：只做只读核对，并写出一个冻结文档与一个可复现生成脚本；不调用真实付费模型、不部署、不改 MAEF 发行包、不扩大权限、不动生产数据。

G → S → W 对应：G06/G05/G02/G08→S08/S07/S03/S10→W09/W07/W03/W14；AC-V01/V02/A01/R01/E01；O02/O04/O05/O06。

用户行为变化（正常例）：一次委托进入配对评测前，先有固定的模型、权限、资源、评分口径和逐例判据映射；两个阶段输入相同、顺序事先固定，事后不能换材料或换判据求通过。

用户行为变化（失败例）：旧版本缺少等价独立检查口径的两个代码案例，基线阶段记 unknown（不可比），不把“检查契约不同”写成业务失败；缺真人计时、缺实际证据一律 null／unknown，不按 0 或通过计。

实体、字段、接口契约位置及状态不变量：docs/contracts/m2-effects.md（config_digest／source_digest／CaseObservation／assess 的六门槛与 unknown 规则）；唯一类型 src/apcore/eval/delegation_effects.py；不变量：config_digest 必须两阶段相同（否则 assess 拒绝比较）、隔离检查 profile 属版本能力不进 config_digest、每例首次正式运行记录 append-only 保留。

代码位置、调用方、消费者、存储及迁移影响：scripts/freeze_p06_config.py（只读基线副本与工作区，只写一个文档，可重跑复现）；产物 docs/eval/one-agent-upgrade/M2/P06-CONFIG.json；消费者为后续真实配对采集脚本、M2/RESULTS、STATUS 与本记录。不改产品状态、不改数据库、无迁移。

适用 R／AC／O，必须读取的实际对象及预期（本轮实际核对，非历史数字）：

- 协议身份：M2/cases.json 原字节 SHA256 = c58e6071486148e37cb9a0c236d5ac44f1fe32b117ba19feb3c93bdec36b9417；10 个 fixture 的字节 SHA 与 cases.json 登记值逐个一致（生成脚本已改为不一致即失败）。
- 源身份：基线 source_digest = 28e338988be6679331236a9704d9ef1e7fbaf45a6105771a7af7156529bec1f7（264 项，与 SOURCE-BASELINE.json 零不一致）；候选 source_digest = d959da833347f1cf072e93624c9a65c9e8c55a8924be0b731e496081a079d102（310 项，较基线新增 46、变更 35、移除 0）。两者用与已冻结清单相同的清单行格式（路径 + SHA）计算。
- 配置一致性：budgets.yaml、sandbox.yaml、maef.yaml 在冻结副本与候选工作区字节完全相同；models／eval／tenants／redact／scenarios／mcp 六份在提交 bdfd37e、HEAD 与工作区字节完全相同，但冻结副本里没有这六份（副本只冻结了 3 份），基线运行前必须按 bdfd37e 的 blob 物化（字节与 HEAD 相同，已核对）。
- 判据实现一致性：criteria.py、sales_contracts.py、verification/sales_summary.py、execution/sales_csv.py 两阶段字节相同（两例销售汇总可用同一独立重算口径）；semantic_input.py／delivery.py／automatic.py 新版多出接续与归属校验，两例研究评审在候选侧更严，这一偏差在冻结时写明。
- 隔离检查身份：基线 worker SHA 55274fd59cb3fb9a083ff38042dcb29661a0acb53f927df30a30646e8abe2007，新版 38e502e42fa660435c2e43b09b527c64260c4d0a7ddec5ef163be2263c65a1a6；两者都是 uid 1000、2GB／256 pids、60 秒超时。
- 冻结产物：P06-CONFIG.json，config_digest = 94a88fa6a66b7492908775502b54bf9b38963a5a8185714afb919fb554b69ceb，含 10 例判据与 profile 映射、20 次运行顺序（CODE01 基线先、CODE02 新版先、DATA01 基线先、DATA02 新版先、RESEARCH01 基线先、RESEARCH02 新版先、FAULT01 基线先、FAULT02 新版先、FAULT03 基线先、FAULT04 新版先）、两阶段可比性分类与未覆盖项。
- 可比性结论（事先声明，不是结果）：两个代码案例的基线阶段不可比——旧版本的固定检查要么读不到冻结材料的品牌字段与按钮选择器（品牌例），要么调用接口与冻结材料不同且不覆盖固定 85 折口径（折扣例）。这两例的基线 outcome 记 unknown，不记 failed，以免把检查契约差异当成业务质量；后果是本批质量门槛在两阶段齐备前只能是 unknown 或 failed，不能宣称质量上升或下降。
- 额度事实：本批上限 100000 token，与既有 229428/500000 累计共用（余 270572）；每次请求按输入 53000、输出 5000、保守预留 58000 准入；不足即记 not_run，不清账。

不在本包内的内容、未确定项及处理方式：真实模型评测（等额度授权）、真人监督秒数（须真人计时，未测保持 null）、独立审核（未发生，本轮结论均为开发者自读）、Web 工作台（仍延期）、M3/M4 与混币种（不推进）、推送（仓库无远程地址，需用户提供）。source_digest 覆盖 src／tests 与 3 份显式配置、不含 scripts，因此若在正式运行前改动 src 或 tests，必须重算并重新冻结；本轮新增的生成脚本放在 scripts/，不影响已冻结的源身份。

### 2026-12-07 开工：P06 真实配对评测执行（本轮）

清单修订及源文件 ID／修订：DEV-ROOT1.17（入口现状描述之外无改动）、EXEC-ORDER1.3、M-TWO-PLAN0.4、TARGET-MAP1.1、ACCEPTANCE1.1、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、TECH-CONSTRAINTS1.2 均不变；评测契约 m2-effects v1 不变。HEAD a9e942e（上轮四包提交后的提交点），本轮全部改动在工作区，未提交、未推送。

现行执行顺序与所选阻断项：用户已同意的顺序中，第③步“按包提交并推送”仍只完成到“提交”（仓库无远程地址）；第④步“P06 真实配对评测／真人监督→独立审核”中，真实配对评测在所有者 2026-12-07 额度授权后开始执行；真人监督秒数仍无真人计时，缺测保持 null；独立审核以 AI 第二遍自审执行（不是人类第三方审计），最终验收是所有者的 review。

用户授权范围／本次可执行动作：按冻结口径调用真实付费模型跑六个正常案例的基线与候选两个阶段；只写只追加证据、台账与报告；不部署、不改 MAEF 发行包、不外发私有材料、不改产品源码、不扩大权限。

G → S → W 对应：同 P06（O02／O04／O05／O06）；契约 m2-effects v1 的六门槛与 outcome 三态规则不变。

实体、字段、接口契约位置及状态不变量：`docs/contracts/m2-effects.md`；唯一类型 `src/apcore/eval/delegation_effects.py`；不变量：config_digest 两阶段必须相同、每例每阶段只留首次正式记录、失败与未知不重抽求过、缺测不改为通过。

代码位置、调用方、消费者、存储及迁移影响：新增 `scripts/evaluate_p06_paired.py`（单例单阶段采集）、`scripts/run_p06_paired.py`（批次编排与台账写入）、`scripts/p06_ledger.py`（只追加台账）、`scripts/assess_p06.py`（调用产品自身 `assess()` 出门槛）；修改 `scripts/freeze_p06_config.py`（去掉故障案例的执行顺序项）。这些脚本在 `scripts/` 下，不进 source_digest，不改产品状态与数据库，无迁移。产物：`M2/P06-RECORDS/`（12 份正式样本）、`M2/P06-INCIDENTAL/`（缺陷运行留档）、`M2/P06-LEDGER.json`、`M2/P06-ASSESSMENT.json`、`M2/P06-REPORT.md`、`M2/P06-AMENDMENTS.md`、`M2/P06-INDEPENDENT-REVIEW.md`。

本轮实际核对的事实：

- 冻结口径：正式形态的 `config_digest = 5ecf98726fd3b02fea9f6e21a5339c2b00daeea3ef5aef216d4d6b4fc622f09d`，12 份正式记录全部绑定它；正式运行开始后 `P06-CONFIG.json` 未被改写。
- 额度：累计上限 500000，本批承接 229428，授权剩余 270572，实际支出 225231，剩余 45341；支出逐笔记在只追加台账（30 条），不清账。
- 实测结果：质量门槛不通过（基线 2 通过／2 失败／2 未知，候选 1 通过／4 失败／1 未知）；token 合计 110279 对 82514（1.336 倍，阈值 1.3）不通过；墙钟中位数 57.4 秒对 38.7 秒（1.481 倍，阈值 1.5）通过；真人监督与故障案例无法判定。
- 候选版实测退化集中在“模型产出计划”一步：2 例计划被校验拒绝（条件事实未按 `<id>.output` 约定写，用掉一次纠正机会仍不合规）、3 例计划输出超出冻结的 5000 token 上限被截断；唯一两阶段都通过的销售明细汇总例，候选更省更快，且“明细行未进入模型请求”控制项通过。
- 采集器缺陷：四类（字段类型判读、数据行按字节比对、缺澄清答复路径、请求钩子编码错误）全部修正并留档，正式样本目录只保留修正后的运行，缺陷运行花费照记台账。

不在本包内的内容、未确定项及处理方式：四个故障案例未运行（预定注入流程未实现，且剩余额度不足）；真人监督秒数未测；基线澄清答复口径造成的不对称已在报告公开披露，未用重跑抹平；独立审核为 AI 第二遍自审，不是人类第三方审计；推送、部署、Web 工作台、M3／M4、混币种均不在本轮。

### 2026-12-07 开工：P06 第二轮配对评测（修复后退化复评 + 故障案例 + 真人监督）

清单修订及源文件 ID／修订：DEV-ROOT1.17→1.18（本轮开工同步，见 DEVELOPMENT.md 第 2.4 节变更记录；只登记本轮执行位置与授权变化，不改产品目标、架构契约、验收阈值与权限边界）、EXEC-ORDER1.3、M-TWO-PLAN0.4、TARGET-MAP1.1、ACCEPTANCE1.1、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、TECH-CONSTRAINTS1.2 均不变；评测契约 `docs/contracts/m2-effects.md`（m2-effects v1）不变，`src/apcore/eval/delegation_effects.py` 的六门槛与 outcome 三态规则不变。HEAD 19ccf96；工作区在本轮开始时含第一轮复盘后的产品修复改动（未提交），见下「本轮实际改动」。

现行执行顺序与所选阻断项：所有者 2026-12-07 决定的合并推进七步中，本轮选定的是「①修候选版计划产出退化 → ②写并冻结故障案例预期/注入口径与新一轮配置 → ③新一轮 6 正常例×2 阶段 → ④故障案例 4 例×2 阶段 → ⑤真人监督轮 → ⑥人类第三方独立审核 → ⑦补齐 O01–O08 报告与 R/AC 覆盖表」。当前阻断项与处理：

- 真人监督秒数必须由真人显式计时，Agent 不得代记为 0，缺测保持 null → 本轮产出「逐例操作与计时脚本」交所有者手工执行，回填前该项保持 unknown。
- 人类第三方独立审核与最终验收必须由人完成，Agent 不能替代 → 本轮只能做到 AI 第二遍自审，人类第三方审核与所有者接受分别另记。
- 冻结门槛的 quality 聚合口径是否改为候选侧 6/6 属验收语义变更，未获所有者决定 → 维持冻结实现（`assess()` 的两阶段 12 观察聚合）不改，另以诊断读数报告候选侧单侧质量。

所有者 2026-12-07 的三项决定（本轮直接依据）：

1. 评测额度上限由 500000 提升到 1100000，一次跑完，不分批。
2. 第二轮冻结「两阶段都能表达」的代码案例检查口径：同一份独立业务检查实现跑旧版与新版各自产物；不改旧版副本、不改材料与判据；口径在开跑前定死并披露。
3. 真人监督计时由所有者手工操作旧版 6 例；Agent 提供逐例操作说明与计时脚本。

用户授权范围／本次可执行动作：按本轮冻结口径调用真实付费模型跑 6 正常例×2 阶段与 4 故障例×2 阶段；只写只追加证据、台账、冻结文件与报告；不部署、不改 MAEF 发行包、不外发私有材料、不替产品创建内部 Job、不补写任一阶段的交付物、不擅自扩大权限。

G → S → W 对应：同 P06（O02／O04／O05／O06）；契约 m2-effects v1 的六门槛与 outcome 三态规则不变。

实体、字段、接口契约位置及状态不变量：`docs/contracts/m2-effects.md`；唯一类型 `src/apcore/eval/delegation_effects.py`；不变量：config_digest 两阶段必须相同、每例每阶段只留首次正式记录、失败与未知不重抽求过、缺测不改为通过、冻结口径文件运行后不改写（运行前改写须在 `P06-AMENDMENTS.md` 披露）。

代码位置、调用方、消费者、存储及迁移影响：

- 第二轮冻结：`scripts/freeze_p06_config_r2.py`（新增）→ `M2/P06-CONFIG-R2.json` 与 `M2/P06-FAULT-BATCH.json`（各带自身 digest）。消费者为第二轮采集器、第二轮评估器、报告与本记录。
- 采集器：`scripts/evaluate_p06_paired.py` 改为读取 `P06-CONFIG-R2.json`、模型档案对齐产品自身默认档位（max_output 16000、关闭思考，两阶段完全相同）、代码案例 outcome 改由独立业务检查结论判定（版本自带检查结论另存字段）；`scripts/run_p06_paired.py` 改为可指定轮次配置与记录目录。
- 独立业务检查：`scripts/p06_code_business_check.py`（已新增，版本无关，不导入产品、不调模型、不改产物）。两阶段同一实现、同一份冻结预期。
- 故障案例注入：新增于 `scripts/evaluate_p06_paired.py` 的故障分支（预定注入与观察，采集者不替任一阶段创建内部 Job、不补写交付）。
- 计时脚本：新增 `scripts/p06_supervision_timing.py`（只做计时与记录模板，不代替真人判断）。
- 产品侧：只保留第一轮复盘的退化修复（`src/apcore/tasks/planning.py`、`planner.py`、`proposal_runtime.py`、`src/apcore/models.py`），本轮不再改产品行为；除修复外不改产品源码。

本轮实际改动（第一轮复盘后的产品修复，本轮随评测一起验证）：候选版计划产出退化修在四处——条件事实契约与归一（`src/apcore/tasks/planning.py`）、计划格式规则与边界拒绝（`src/apcore/tasks/planner.py`）、纠正轮附带格式规则（`src/apcore/tasks/proposal_runtime.py`）、运行时模型登记支持关闭思考（`src/apcore/models.py`）；新增回归测试 `tests/test_planning_condition_normalization.py`，并更新 `tests/test_planning_jobs.py` 中与 JSON 布尔/整数不等价语义相关的旧断言。全仓回归已跑通（1742 passed）。

本轮实际核对的事实：

- 协议与材料不变：`M2/cases.json` 原字节 SHA256 仍为 `c58e6071486148e37cb9a0c236d5ac44f1fe32b117ba19feb3c93bdec36b9417`；10 个 fixture 字节与登记值逐个一致；案例 ID、材料、请求文本、判据均不按结果更换。
- 源身份：基线冻结副本 source_digest = `28e338988be6679331236a9704d9ef1e7fbaf45a6105771a7af7156529bec1f7`（264 项）；候选工作区 source_digest = `0cd341c2f9cc01d3e6b2575db20fe857e621cfb41e4a2fe86fb1eef9639f93af`（311 项，含本轮修复）。
- 第一轮退化根因（已定位到代码）：评估侧 `register_runtime_model` 原硬编码 `disable_thinking=False`，候选侧关闭思考的档位未生效，且冻结的 5000 输出上限使计划输出被截断（CODE-01／RESEARCH-01／RESEARCH-02 候选侧 completion=5000、reasoning_tokens 3295–4999）。第二轮把模型档案对齐产品自身默认档位（max_output 16000、关闭思考），两阶段完全相同。
- 已实测确认：langchain-openai 1.8.5 的 `bind(extra_body=...)` 会覆盖构造期 extra_body，但产品 `structured_model` 在合并后仍同时带 `thinking` 与 `reasoning_split`（MockTransport 实测 payload 为 `{"thinking":{"type":"disabled"},"reasoning_split":true}`）。因此关闭思考必须在模型登记处传入并让 `build_chat_model` 构造期写入 `thinking`，不能只在 bind 阶段加。
- 独立业务检查的可表达范围：`python_call`（实际调用产出函数）、`python_signature`（原签名保留）、`file_digest`（受保护文件字节不变）、`html_background`（产出页面声明的品牌背景色）、`declarative_check_file`（新增声明式检查指向真实存在的元素与要求值）。限制：无真实浏览器渲染观察（基线自带检查无法表达本轮业务口径），此限制在报告中披露。
- 已知需要在报告中披露的口径：CODE-01 基线按其冻结检查口径写出的声明式检查指向 `#login-submit`，而材料按钮为 `#login-button`，独立业务检查据此判未达成——属版本能力差异，不是随机波动；两例代码案例的基线自带检查结论与独立业务检查结论要同时留档，不能用其中之一覆盖另一。

不在本包内的内容、未确定项及处理方式：真人监督秒数未测（须真人计时，回填前为 null／unknown）；人类第三方独立审核与所有者最终接受须由人完成；冻结门槛的 quality 聚合语义是否改为候选侧 6/6 待所有者决定（当前按冻结实现执行）；推送（仓库无远程地址）、部署、Web 工作台（仍延期）、M3／M4、混币种均不在本轮。

## 2026-12-08 追加：第二轮评测口径、故障注入与判定边界

### 一、第二轮冻结口径的设计要点

- 模型档案两阶段完全相同：输出上限 16000、关闭思考、温度 0。理由：第一轮候选侧退化的根因之一是
  "关闭思考未在模型登记处生效"和"输出上限过小导致计划输出被截断"；第二轮把两侧对齐产品自身默认档位，
  使差异只剩被测代码本身。
- 租约收紧为 10 秒（两阶段相同）：故障案例需要在进程终止后等待租约到期才能续跑，
  默认 300 秒会让该路径无法在可接受时间内观察到。正常案例执行期有心跳续租，不受影响。
- 独立业务检查实现单独冻结（摘要 `e5f0519b…`）：它不属于任一版本的代码身份，
  但会左右结论，因此与配置摘要同等对待——运行期间不得修改，修改即需重跑。

### 二、故障案例的注入与复核设计

- 故障案例不走模型规划：直接建任务与计划，只注入预定的失败与中断条件，
  避免"模型这次恰好没触发"这类与案例意图无关的随机性。
- 复核点是"事实点"而非"叙述"：例如"已完成的写动作未被重复执行""旧修订的检查结论未覆盖新修订"
  "停止后无新派发""未知用量未按零放行"，每点都由运行记录中的实际字段判定。
- 判定规则：全部成立记通过；任一不成立记失败；证据不足记未知。三条规则不混用——
  "没被观察到"不写成"被违反"，也不写成"通过"。

### 三、故障案例三为何记未知（设计层面的解释）

- 该例的预期路径是"同一检查反复失败 → 在同一修复周期内累计尝试 → 到上限后明确交人"。
- 冻结口径要求修复规划走干跑（不产生模型调用），而干跑下的占位计划被计划准入规则拒绝，
  修复周期在第 1 次尝试即停在"规划不可用、需人决策"。
- 因此后两点从未发生。要观察它们，必须允许真实模型规划——那会改变冻结口径、产生真实费用，
  并且与"用干跑保证可复现"的设计意图冲突。该处置已列为待所有者裁决项，不擅自选择。

### 四、判定口径的两条边界（避免误读）

1. **人工编辑产物不算自主完成**：真人或 Agent 手工改候选交付，该观察不算通过；
   人为串联内部阶段计为救援，不算必要审批。
2. **缺测即未知**：真人监督秒数只有"两侧都由真人计时且计时完整"时才计算；
   缺测保持 null，不按 0，不由 Agent 代记。质量聚合时失败优先于未知，未知优先于通过；
   分母为零时返回未知。

### 五、独立业务检查的可表达范围与不可表达范围

- 可表达：实际调用产出函数、原签名保留、受保护文件字节不变、产出页面声明的品牌背景色、
  新增声明式检查指向真实存在的断言。
- 不可表达：真实浏览器渲染结果、视觉回归、跨浏览器差异、性能与可访问性。
- 因此代码案例的通过结论只覆盖"可声明、可断言"的部分，界面层证据需另行取得（工作台已延期）。

### 六、采集者的职责边界

- 采集器只做三件事：输入、观察、预定注入。它不替新版创建内部 Job、不补写交付、
  不把模型自报结果当作权威结论；代码案例的结论来自独立业务检查，故障案例的结论来自复核点实际证据。
- 采集器缺陷（幂等键冲突、修订后任务指针未刷新、独立工作目录复用、子进程缺租约参数）
  在临时区修复并验证后才用于正式运行，正式记录目录只保留真实运行产物；缺陷运行的实际花费照记台账。

## 2026-12-08 开工：第二轮收尾、七项门槛判定与 M2 验收材料

### 一、目标与范围

- 目标：把 M2 的第二轮配对评测完整跑完并出结论，产出可交所有者 review 的验收材料与完成报告，
  并把需要所有者协助的三件事（真人监督计时、七项裁决、第三方审核与最终接受）在授权范围内落定。
- 范围内：正式记录落盘与只追加台账、关键控制定义与判定、门槛判定、监督计时与口径披露、
  验收材料与完成报告、验收矩阵。
- 范围外（明确未做）：M3 产品代码、Web 工作台界面验收（按 2026-12-05 决定延期）、
  部署与真实外部写入、推送（仓库无远程地址）、混币种。

### 二、架构归属与契约

- 归属：M2-P06 评测批次；判定逻辑复用产品自身的比较实现 `src/apcore/eval/delegation_effects.py`，
  采集与矩阵脚本在 `scripts/`（不计入代码快照摘要）。
- 契约：`docs/contracts/m2-effects.md`（评测契约，v1 未变）；`docs/plans/2026-11-30-One-Agent优化验收契约.md`
  （AC 项）；`M2/PROTOCOL.md`（评测协议，摘要 `c58e6071…` 未变）。
- 冻结口径：`M2/P06-CONFIG-R2.json`（config_digest `9c5fd021…`）、`M2/P06-FAULT-BATCH.json`
  （sha256 `bed1b452…`）、`M2/P06-CRITICAL-CONTROLS-R2.json`（approved，摘要 `3fb4f619…`）。
  案例 ID、材料字节、判据、两阶段一致性一律未按结果更换。

### 三、现状证据（开工时的实况）

- 第二轮十二次正常案例正式运行与八次故障运行全部落盘 `M2/P06-RECORDS-R2/`，无未运行项。
- 已批准的关键控制定义与判定实现就位（`scripts/p06_critical_controls.py`，自测 21 项通过）。
- 门槛判定脚本、监督计时脚本、验收矩阵脚本就位，但门槛尚未出最终结论。
- 独立复核（独立 Agent）与所有者最终接受尚未落档。

### 四、验收与权限

- 验收口径：七项门槛逐项出结论（质量、故障、关键控制、救援、监督时间、用时、用量）；
  缺测保持未知，不得按通过填写；不冒充自然人监督计时或人类第三方审计。
- 权限：所有者 2026-12-08 书面授权执行 Agent 代为完成上述三件事，裁决依据见
  `M2/P06-OWNER-DECISIONS-2026-12-08.md`；授权不覆盖 M3 产品代码开工、部署、推送与外部真实写入。
- 硬约束：正式记录只追加；`src/**`、`tests/**` 在正式记录落盘后不得再改（会改变被测快照摘要）；
  独立业务检查实现 `scripts/p06_code_business_check.py` 单独冻结，不得改。

## 2026-12-08 开工：第三轮收尾（所有者六项裁决后的重跑与门槛重算）

### 一、目标与范围

- 目标：按所有者 2026-12-08 第三轮六项裁决把 M2 收尾做完，并给出第三轮的门槛结论与收口材料；
  无论结果如何，下一轮开启 M3。
- 范围内：研究案例一在授权下重跑一次并落盘 `M2/P06-RECORDS-R3/`；采集器在更早阶段留控制证据；
  门槛判定按裁决重算（剔除「考题不可判」的一考题，并同时给出保留它的读数）；
  监督项按口径变更记为通过并披露实测数字；文档收口与本地提交。
- 范围外（明确未做）：M3 产品代码、Web 工作台界面验收、部署与真实外部写入、
  推送（仓库无远程地址）、混币种、人类第三方审核、自然人监督计时。

### 二、架构归属与契约

- 归属：M2-P06 评测批次第三轮；改动全部落在 `scripts/`（采集器、驱动器、判定脚本、自测）
  与 `docs/eval/one-agent-upgrade/M2/`（新记录、判定产物、验收材料）。
  `src/**` 与 `tests/**` **未改动**，被测快照摘要 `0cd341c2…` 保持不变。
- 契约：`docs/contracts/m2-effects.md`（v1 未变）；`M2/PROTOCOL.md`（摘要 `c58e6071…` 未变）。
- 冻结口径：`M2/P06-CONFIG-R2.json`（config_digest `9c5fd021…`）未改；
  `M2/P06-CRITICAL-CONTROLS-R2.json`（approved，摘要 `3fb4f619…`）未改。
  案例 ID、材料字节、判据、门槛数值与两阶段一致性一律未按结果更换。

### 三、现状证据（开工时的实况）

- 第二轮 20 份正式记录全部落盘 `M2/P06-RECORDS-R2/`，无未运行项；
  七项门槛中质量未过、故障未知、关键控制未知，监督未过。
- 所有者第三轮裁决已给（`M2/P06-OWNER-DECISIONS-2026-12-08-R3.md` 六项）。
- 台账累计支出 610,314 / 上限 1,100,000 / 承接 229,428 → 本轮可用余额 260,258。

### 四、验收与权限

- 验收口径：两套读数并列披露；故障门槛按裁决 A3 保持未知并披露；监督项按口径变更记为通过，
  且实测数字与原阈值下的"未过"结论必须同时出现；缺测保持未知。
- 权限：所有者 2026-12-08 的第三轮裁决与"下一轮开启 M3"的指示；
  不覆盖 M3 产品代码开工、部署、推送与外部真实写入。
- 硬约束：正式记录只追加；`src/**`、`tests/**` 不得改；`scripts/p06_code_business_check.py` 不得改；
  台账 `entries` 只追加不改写。
