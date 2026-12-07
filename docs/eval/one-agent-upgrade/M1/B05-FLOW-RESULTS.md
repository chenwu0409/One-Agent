# B05恢复窗口：公开产品链路与原额度复验

2026-12-02；DEV-ROOT1.10/EXEC-ORDER1.0及顶层源修订与上一窗口一致。用户已明确恢复，暂停要求解除；原HEAD18d023310f1c204dd569a1d09828f6eb08b88a32和全部已有差异保留，未提交/部署。开工详B05-DESIGN本次恢复章节；根入口及闭环顺序未改变。

## 目标对应与实际产出

| 本次工作 | G/S/W/I | 实际实现/检查 | 结论与边界 |
|---|---|---|---|
| 完整公开产品链路 | G01/G02/G03/G05/G06/G08，S01/S02/S03/S05/S07/S08/S10，W01/W02/W03/W05/W07/W09/W13/W14，I02/I03/I04/I05/I00 | tests/test_m1_delegation_flow.py经HTTP/两SDK真实IntakeSession→确认→PlanningJob→原生执行→独立验证→接受→Python子进程重读 | DATA-01与RESEARCH-01两个正常离线链路通过；模型是MockTransport脚本回应，非真实模型质量证明。无产品故障则未为此改生产行为 |
| 零派发测量及原预算复验 | G05/G06/G08，S07/S08/S10，W07/W09/W14 | ReviewJob纯输入构造_review_payload与实际执行共用；scripts/recheck_m1_review.py严格固定请求摘要、同Task/Job/账本一次恢复 | 实际正文4189字节+512余量+800输出，预留5501<=原余6354；未删材料/放宽校验/新开20k |
| 语义契约清晰定义 | G01/G04/G06/G08，S01/S06/S08，W01/W09/W10/W14 | ReviewItem.uncertainties唯一Field描述、原动态schema/提示、semantic-review v4 | 区分判据自身疑问与服务端固定provided_materials边界；validator不改，passed带疑问仍拒绝，不修改原响应追认通过 |
| 真实错误分类 | G04/G06/G08，S06/S08/S10，W09/W10/W13 | ReviewJob仅解析/验证块ValueError记invalid_review_proposal，真实材料/控制变化保留原分类；工作台固定说明 | 已复现并修复稳定材料被笼统归为材料变化，保留phase/原text/digest/尝试；未新增API字段或迁移 |

## 验证记录（集合有重叠，不累加）

全部pytest使用新临时AP_HOME/AP_MAEF_OFFLINE=1，模型仅离线HTTP替身，无供应商请求。

- `pytest tests/test_m1_delegation_flow.py -q --tb=short -o faulthandler_timeout=45`最终2 passed，6.84秒，exit0。初次2失败来自新测试预算夹具漏零值维度；补齐后1 passed/1 failed来自Windows read_text自动换行转换；改按实际字节decode比较后通过。两次为夹具问题，不宣称产品缺陷。模型/网关/预算/服务本身未mock成成功：provider只回固定候选，后续仍走真实合同检查。
- DATA-01：有效2/重复1/异常1/总额30.50，compute输出绑定save，独立源核对、实际源SHA进入交付；RESEARCH-01：候选实际文件交给单独Review，来源逐项引用。两者原话/Task身份/累计模型用量/授权调用数正确，重复解释/规划/评审不重复模型；新进程LocalClient重读Session/Run/交付/接受一致。模拟用量只用于控制验证，不纳入真实账单。
- 提取纯payload构造后：`pytest tests/test_m1_delegation_flow.py tests/test_semantic_review_jobs.py -q --tb=short -o faulthandler_timeout=45`：16 passed，14.25秒，exit0。
- 真实契约错误分类修复前专项：1 failed，1.04秒，exit1；稳定材料的矛盾passed响应原被笼统归为review_unavailable_or_material_changed。
- 最终受影响集：`pytest tests/test_m1_delegation_flow.py tests/test_semantic_review_jobs.py tests/test_semantic_review_models.py tests/test_semantic_review_delivery.py tests/test_semantic_review_api.py -q --tb=short -o faulthandler_timeout=45`：39 passed，20.34秒，exit0；工作台node --check通过。尚未进行本次新增提示的真实浏览器检查。

## 唯一新增真实调用：完整结果仍未通过

输入/预算零网络测量见[B05-LIVE-PREFLIGHT](B05-LIVE-PREFLIGHT.json)，真实复验见[B05-LIVE-REMAINING](B05-LIVE-REMAINING.json)。同Task07b3d4b777d648d9af3d6e90081d5e10、原正常控制Job5c55baaacd4747f3b6bb55691819058a第2次既有尝试、同一输入manifest；请求体SHA与测量相同，参与源码摘要在调用前保存且运行期间未变。响应HTTP200/model=MiniMax-M2.7-highspeed/finish_reason=stop；1225输入+470输出=1695 token。

累计更新为**15341/20000 token**（输入10641+输出4700，共9次含原探测），剩余4659；原共享预算pending=0/unknown=0，没有额度重置或新批20k。新实体字段和提示修订发生在这次响应之后，不能把真实结果归于后续修订。实际费用/套餐扣量仍未测，cost_cny=null；账本known-cost累计0不能理解为免费，cost_unknown_calls=9。

本次JSON与引文已经合法，模型两个passed项仍附uncertainties（外部真实性未核实/建议是否落实）；原严格验证拒绝，Job和Delivery保持unknown。此处正常报告为上次固定控制夹具，不是本轮真实自主生成。服务端已有scope=provided_materials，提示又要求“明确指出限制”，字段本身此前无scope区分描述；本轮因此补唯一契约描述和已知错误分类。没有把原疑问搬走/清空、没有修剪JSON来宣称passed。

该Job已达到原2次上限，保留两个原失败。原反例Job也达原上限；不换Run/请求键或新Job刷相同材料直到通过。4659也不足刚验证的5501单次保守预留，本轮没有进一步真实请求。后续若做固定基线比较或新的原代表案例，先定义可审核的额度/样本/尝试方案，不能把本次继续当新增预算或提高旧Job上限。

## B04独立只读核对

PATH仍未发现docker/podman/vmrun/VBoxManage；存在系统wsl.exe。普通受限查询--list --quiet返回E_ACCESSDENIED，授权只读查询后exit0且UTF16输出/错误均为空，未发现已登记发行版。没有启动WSL、安装发行版、配置虚拟化或执行项目代码。不能凭此断言整机没有任何隔离产品；现有MAEF无OS隔离/视觉的边界不变，B04实际受限执行仍缺方案与环境决定，不改Harness。

## 当前结论及接续

B02/B05新增两类完整公开入口的工程正常路径证据，不能把离线候选当真实理解/自主规划/评审通过。B05字段及失败原因更明确，但最后契约修订只有关联验证，未再次真实验证；M1与独立审核仍未验收，READINESS保留5控制通过/7未执行的原口径，不改原12协议或补默认目标通过。

没有新增全仓：当前真实闭环尚未稳定，不符合DEVELOPMENT5.1前提；旧1186只属B03前历史基线。所有既有改动保留未提交，原生能力/官方适配/授权/未知对账不扩展，I08/I10等仍后续。

下一重点：语义正常和反例的固定样本真实验证，以及B04可审核的受限运行/测试与视觉环境。真验证需要明确后续额度与尝试边界，B04系统变更需要环境决定；当前API Key和MAEF使用说明均已有，不重复索取。不得修改旧真实失败为新通过，不重建Task清预算，也不擅自扩大原2次尝试。

## 新增20k授权后的第二批真实结果与最小修复

用户已明确批准新增20k，协议B05-BATCH2-PROTOCOL，原始证据B05-LIVE-BATCH2.json，未覆盖首批失败。第二批新增7,772（5,693输入+2,079输出），历史合计23,113；新增授权剩余12,228，原额度未用4,659不叠加。3个阶段均一次HTTP200、同名MiniMax-M2.7-highspeed、finish=stop、无未知在途、运行输入摘要未变。

RESEARCH-01有界输入变体仅到Intake，模型目标/来源/一个综合语义检查基本符合要求，却以report_progress_summary_review为criterion.id，违反RevisionSpec顺序ID，草案unknown，未执行Planner/工具/交付。DATA-03原话和材料未变，确实提出币种/汇率/按原币分组问题，但另一个资料列查询被标为high-impact lookup，违反Gap的high只能ask，整体unknown，不计必要澄清成功。RESEARCH-03固定错误产物经真实Review两项failed并形成failed Delivery；反向状态与不存在引用有有效引文，属于成功拒绝反例，不是任务业务成功，更不是独立人工审核。

实际schema对模型开放任意criterion.id，持久RevisionSpec却要求criterion-N：机械身份应由服务器生成。因此intake v2/structured-model-output v3定义模型生成视图和严格适配。全部无ID且全覆盖才按顺序赋ID；显式错误/混合缺失/不全覆盖不修复，后续完整领域与来源检查不变。代码src/apcore/tasks/intake.py；原型/Pydantic/SQL/API字段不改，旧失败不追认。

新增测试通过实际interpret复现无ID草案unknown、生成schema错误开放id：修复前2 failed，0.81秒；修复后 `pytest tests/test_intake.py tests/test_structured_models.py tests/test_intake_sessions.py tests/test_intake_session_api.py tests/test_m1_delegation_flow.py tests/test_verification_requirements.py tests/test_planner.py -q`：67 passed，25.24秒，exit0。全局类型schema未被投影修改，显式旧规范ID兼容，错误ID/混合/缺覆盖仍拒绝。此集合与之前39有关联重叠，不累加。

仅做必要最小内部身份契约修复，无验收降低。下一阶段如做差分实验，须单独冻结当前源码/同样材料与评分；只测受影响正常样本，每模型阶段一次且聚合沿新增20k剩余额度，原第二批数据不改。未修复的DATA-03和已有效拒绝的RESEARCH-03不重复调用。M1未验收、全仓门槛未到、I08/I10暂缓。

## 检查身份差分结果、配对视图最终增量

执行前B05-CONTRACT-DELTA-PROTOCOL冻结，原数据/评分未改。B05-LIVE-CONTRACT-DELTA.json记录一次正常Intake：2494（2084输入+410输出），HTTP200/同名模型/stop，已知且源码未变；新授权聚合10266/20000、历史25607。模型不再输出ID，但拆成6条criteria，仅一个semantic_review检查，严格全覆盖失败，仍unknown，未进入Planner/执行。不能把输出更短或无ID当作真实闭环成功。

因此把模型生成关系从两个独立数组改为逐项{statement,check}，只从唯一类型schema投影；程序一一拆回原DTO并生成机械ID，不改变方法/判据含义、领域验证或来源检查。全null保留方法未知；部分方法/双轨/未知字段/混合格式拒绝。intake v3、structured-model-output v4及契约索引已同步，公开Pydantic/API/数据库不变。旧格式仍可读取，不用新代码修旧真实输出。当前不是又一次Prompt重试。

配对视图修复前解释器/schema专项2 failed（7.24秒），证明旧代码不能消费。实施后关联初跑74 passed/1 failed（27.21秒）：此前新增test_structured_models未设逐例AP_HOME，重复运行使truncated-intake模拟账本变300而非150；这是测试夹具问题，已加临时目录和关闭trace，不改产品计费，既有模拟条目不删除，真实评测独立temp账本不受影响。此前记录“全部测试临时AP_HOME”对这组协议测试并不准确，本段更正；不读取业务数据来检查/清理该目录。

两类完整产品链路夹具均已升级配对格式，所有真实服务/预算/Action/验证/Delivery/重启查询保持。最终同关联命令75 passed，24.15秒，exit0；文档版本检查PASS。未新增真实浏览器或全仓，不将离线模型当真实需求/计划/评审质量。schema投影与原类型隔离、旧规范ID、错误ID、缺覆盖与部分方法等均有契约反例。

当前纯本地测量B05-LIVE-PAIR-PREFLIGHT.json：实际同固定样本/新payload正文7972字节，输入保守8484+输出2500=10984，大于当前新增余9734；MockTransport零供应商调用，无Task/Attempt派发、不消耗真实token。最终配对版本真实效果未测，不减协议余量/删材料/缩输出上限凑预算。后续继续需要新额度安排及新冻结基线，旧Job/评分/输出和总账保留。DATA-03高影响lookup及B04受限/视觉环境仍是未完成项，M1未验收。

自动审批曾拒绝通过文件尾截断改测试，担心删除既有未提交测试；随后先读取确认，仅精确替换本轮自建schema测试并追加用例，其他测试保留，安全替代已获通过，无待审批写入遗留。

## 重启后：DATA-03缺口策略定义一致性

2026-12-02，DEV-ROOT1.10/EXEC-ORDER1.0与上轮一致；HEAD和B05-FILES接续摘要一致，所有既有差异保留。按G01/G05/G08→S01/S02/S07→W01/W02/W07/W14→I02/I00，继续B05/DATA-03真实失败定位，不扩建后续增强。

Gap原运行时强制high只能ask、assume需低影响/可撤回/非空假设，但模型schema只有独立字段，没有这些字段关联。新增48组typed组合对照：修复前23 failed/25 passed（2.16秒），明确证明schema和运行时策略不一致，不是放行真实错误响应。实现仅在Gap唯一类型上增加json_schema_extra条件，沿原模型投影进入Prompt，原safe_decision/审批/状态推导未改。intake契约v4及索引同步，无字段/SQL迁移，旧high lookup仍拒绝、旧失败不重写。

最终命令 `.venv/Scripts/python.exe -m pytest tests/test_intake.py tests/test_structured_models.py tests/test_intake_sessions.py tests/test_intake_session_api.py tests/test_m1_delegation_flow.py -q --tb=short`：94 passed，10.77秒，exit0。覆盖schema和Gap现有策略组合一致、旧格式与配对格式、已授权模型调用控制、会话/API、两类完整委托及重启重读。jsonschema==4.26.0已在原锁文件，无新增依赖。文档检查PASS。没有全仓、生产资料、部署、MAEF修改或MiniMax真实请求。已有75结果保留为前次基线，集合重叠不累加。

局限：补表达既有条件不能证明模型会正确选择impact/strategy，也未实现自动lookup，DATA-03真实效果仍unknown。当前配对+策略最终版本真实未测，先前10984请求预留属于上版payload，新版需重新测量后才可请求；不能用旧摘要派发。新增额度仍10266/20000、余9734，历史25607，无新在途。下一阻断为固定真实回归的额度安排和B04受限执行/视觉环境，不能用继续指令扩大20k或宿主执行权限。M1与独立审核仍未验收。

## 本轮新授权后的实际结果

2026-12-02：本轮用户授权初始20k，必要时自主至100k；因Planner预留20457已提高至40k。本轮实际31,978，当前余8,022、最终上限余68,022；历史合计57,585。全部实际用量已知，无在途，旧余额不重复加入。

- 第三基线：正常Intake真实通过并建立Task，Planner缺write_file合法参数而拒绝；DATA-03仍high-impact lookup违规unknown；反例真实failed。
- 修复一：Planner模型生成schema从实际registry派生能力版本、允许参数和必填项；planning v5。修复前3反例失败/1正常通过，最终53关联通过22.13秒。
- 第四基线：正常Intake→合法Plan→原生工具执行ended→真实Review完整运行；Windows将LF转换CRLF使引用不匹配，Delivery unknown。原结果不改。
- 修复二：write_file精确保存输入UTF8字节，摘要与实际文件一致；tool-execution v4，原引用检查不变。3真实临时文件反例修复前失败；最终53关联通过11.22秒。测试集重叠不累加。
- 第五基线：真实Intake合法但needs_lookup（验收方法未知），未进入规划，保留而不重抽。
- 第六固定控制：原样复用第四批真实合法TaskSpec/Plan，在新临时项目执行；已断言文件内容与Plan原content的UTF8字节一致。单次真实Review及自动Verification为passed并形成Delivery，未代用户接受。只证明固定报告保存/评审控制，不是新完整自主Intake/Planner通过。
- M1未验收、独立人工审核未发生；READINESS仍5离线控制/7未执行。B04隔离/视觉环境待决定；MAEF只release，不改Harness。未提交/部署/全仓，不扩建I08/I10。
- 下一阻断：正常Intake的验收方法选择/lookup、DATA-03合法澄清质量；先查能力供给和业务语义，不反复抽样求通过。本轮额度可按原授权继续，无需再申请20k，但必须沿31,978累计。

证据B05-BATCH3-PROTOCOL及B05-LIVE-BATCH3/4/5/6.json；详B05-FLOW-RESULTS。DEV-ROOT1.10/EXEC-ORDER1.0及顶层目标架构修订不变。


各runner --run实际退出0仅表示结果已记录，不表示业务成功。第三批14028；第四批新增12638；第五2692；第六2620，合计31978。所有实际响应同名Highspeed/HTTP200/stop，每阶段一次且来源摘要运行前后未变；金额和监督时长未测仍null。验证命令/53项结果与反例见B05-DESIGN；源码、契约和索引同步，未更改原12评分。

## 方法能力供给与最新执行调整

最新执行调整：2026-12-02用户明确暂缓混币种场景。现行DEV-ROOT1.11/EXEC-ORDER1.1，DATA-03混币种不再作为当前阻断或模型评测项；原门禁与历史结果保留，不标验收通过。下一项继续正常研究委托规划与交付。

BATCH7已结束、无在途：本轮累计47,957，历史73,564，额度因保守预留提高至60k/最终100k。正常Intake通过，Planner的purpose为裸字符串而非InputBinding而unknown；混币种needs_decision仅保留历史，反例真实failed。方法能力说明增量101关联通过19.63秒；方法未知不自动改为通过。无全仓/部署/独立人工审核，M1未验收。

BATCH7原始证据B05-LIVE-BATCH7.json，每阶段一次、已知用量，无在途；新耗15979（Intake3017/规划6652/混币种4644/反例1666），不累加重叠测试数。用户暂缓后不再重复该场景。

## 连续推进：机械转换、修复预测、诊断及后续真实案例

2026-12-02，DEV-ROOT1.11/EXEC-ORDER1.1。用户已明确暂缓混币种（DATA-03），不再运行其场景或作为当前阻断，历史与安全门禁保留；原12案例不删、不把暂缓记通过。用户已恢复工作台持续目标，实际工具确认active，阶段进展不作为停止理由。

本轮真实额度累计72,654，历史合计98,261；当前与最终授权上限100,000，余27,346；全部已知、无在途。原20k是MiniMax真实输入+输出额度，非Codex开发额度；不因新脚本/Task清账。后续从72,654继续，不另开100k。

- 方法支持说明：由唯一Criterion类型补齐semantic_review内置Job/权限前提与独立占位差异；101关联通过19.63秒，未知仍未知。
- planning v6/v7：模型literal_inputs/output_inputs明确分开，程序生成原LiteralInput包装，参数冲突/混用拒绝、旧规范格式兼容；规划JSON/结构/输入源冲突固定分类，仅作用解析块，不混淆后续控制错误。原API/SQL/权限不变。新格式真实两类完整离线产品链路2通过6.28秒；最终规划/Job/修复45通过17.26秒；前关联82及58通过有重叠不累加。
- repair-planning v2：修复内容差异预测与实际UTF8字节保存同步，same_bytes错误放行已复现并修复；原拒绝门槛未降低。
- BATCH7真实：正常Intake通过，Planner purpose裸字符串结构错而拒绝；混币种needs_decision仅历史保留；反例failed。
- BATCH8正常新格式：Intake通过，Planner length截断，保持response_truncated。BATCH9输出资源对照Planner5000未触发，Intake无效；不拼接或追认为通过。
- BATCH10规划资源控制：冻结BATCH8真实合法草案，只测Planner5000（非新完整自主任务）；返回stop但输入映射同名冲突而unknown。BATCH11下一独立案例RESEARCH-02有界变体：Intake检查对象缺path/criterion包装而unknown，未规划；均单次且旧失败不改。
- BATCH6固定真实报告控制passed仍保留；不等于完整自主Intake→Planner成功。M1、完整真实质量、独立人工审核未验收。READINESS原5历史离线控制/7未执行（其中混币种当前暂缓），不改原目标评分。
- B04再次只读查PATH仍仅wsl，无docker/podman/vmrun/VBoxManage；未启动/安装环境，MAEF仅release、不改源码/发行物，受限执行/视觉决定仍缺。

下一任务：按B05有界可信委托实际失败，核对已有PlanningJob/IntakeAttempt和修复周期的失败恢复边界，先完成恢复契约与真实证据映射，不再靠Prompt小修或随机重抽求通过。原脚本BATCH3–11均已结束，不重跑；若需要新真实实验，须新冻结、每阶段次数明确、沿上述总账且遵守100k，混币种不运行。不扩建I08/I10；未全仓/部署/提交。

证据：B05-FLOW-RESULTS、B05-BATCH3-PROTOCOL和各B05-LIVE-BATCH*.json；B05-FILES为当前源快照，历史调用保留原各自源码身份。


精确增量账：BATCH7=15979；8=10704；9=2921；10=7375；11=3697，从31978累积至72654，历史25607+72654=98261。各阶段响应HTTP200/同名Highspeed；BATCH8规划length已拒绝，其余stop也仍需结构/领域/证据验证，不因stop默认成功。每个报告usage_known/source_identities_unchanged为true，无未知在途。

工程失败保留：新模型投影修复前1 failed/1 passed；首次关联57 passed/1 failed揭示repair_evidence旧换行预测残留；修复后82 passed22.46秒；新格式全链路2 passed6.28秒。规划固定诊断修复前3失败，后58关联通过65.58秒；随后将分类限定解析块，最终45 passed17.26秒。未对旧Job/响应改写。文档检查PASS；无新增前端或实际浏览器验收。

工作台持续目标：get_goal实际status=active（用户已恢复）。旧paused记录为历史，不重建/完成目标。权限以后续用户明确授权与当前入口为准，工作台旧正文不覆盖实际已批MiniMax额度。

## 规划发布原子性恢复增量（模型切换前接续）

2026-12-02，DEV-ROOT1.11/EXEC-ORDER1.1不变，混币种暂缓。已完成PlanningJob发布窗口修复：Plan、Job proposed、事件、幂等记录同create_plan事务提交，只有匹配且dispatch_claimed的running Job可发布；末尾finish幂等重放。实际已提交计划优先于迟到返回错误，不重调模型；不同计划的矛盾结果仍冲突，取消/旧版本/权限/租户/未知调用规则保留。

失败证据：提交后模拟退出专项1 failed5.71秒（旧Job仍running）；修复后原关联63 passed106.70秒。另两个独立专项2 passed8.86秒：真实自建子进程commit后os._exit(17)，新进程/公开SDK可查同plan_id，模型calls_used=1；事务内故障则Plan/Job proposed/事件/请求记录一起回滚且不重调模型。随后发现提交后返回OSError会让finish Conflict，专项1 failed1.23秒；最小补充后最终29 passed68.88秒，命令 `.venv/Scripts/python.exe -m pytest tests/test_planning_jobs.py tests/test_repair_cycles.py tests/test_m1_delegation_flow.py -q --tb=short`。集合重叠不累加；无全仓或真实模型调用。

实现TaskStore.create_plan及planning_jobs._finish_in_transaction；契约planning-jobs v3/索引同步，SQL/API字段不变。旧版本遗留的running且已保存Plan窗口没有自动迁移，本修复不冒称已恢复全部历史；没有已知计划的未知外部调用仍禁止重发。AC-R01/R03/M01/E01、G04/G08，独立人工审核未发生，M1未验收。

真实MiniMax本轮仍72654/100000，历史98261，无在途测试/供应商请求。持续目标active；下一步核对旧已提交规划事实的显式对账路径与有界提案恢复，不能把本次原子性修复当成结构失败自动纠错已实现。用户当前询问Codex换MiniMax可行性，未授权本Agent修改其全局provider配置或发起开发模型探测；没有切换配置。官方当前Codex接入指南https://platform.minimax.io/docs/m-plan/codex覆盖桌面/CLI并用Responses，示例M3.1-Flash；本地codex-cli0.171.0-alpha.13.2。旧M2.7 ChatCompletions实测不证明Codex Responses兼容性。Codex开发调用如后续改接MiniMax，需与One Agent评测预算分清。


## 2026-12-03：接续Terminal旧规划窗口对账

确认Terminal已实施v4，保留而不重写；原STATUS/HANDOVER未同步，本轮按实际代码更新。环境沿DESIGN记录的.venv312/CPython3.12.14、requirements.lock.txt，HEAD18d0233和全部未提交差异保留。

- 首次planning_jobs专项18 passed/1 failed，8.87秒：新增HTTP反例误用SDK不存在的post；修测试调用TestClient后，规划Job/repair_cycles/m1_delegation_flow共36 passed，30.54秒。
- 额外JSON类型证据反例3 failed/19 deselected，1.62秒：request、response或plans任一condition.equals从true变1，Python对象相等错误接受。修复保留JSON类型比较和真实表归属核对；补当前租户reconcile_job、事务内重放入口。随后3个反例因测试误期待原始Conflict而遇到正确ServiceError仍失败，修正按LocalClient既有错误映射断言ERROR_CONFLICT，不改产品错误语义。
- 最终命令：`.venv312/Scripts/python.exe -m pytest tests/test_planning_jobs.py tests/test_planner.py tests/test_repair_planning.py tests/test_repair_cycles.py tests/test_m1_delegation_flow.py tests/test_development_docs.py -q --tb=short`，exit0，**92 passed，41.06秒**。覆盖GET只读/POST同键对账、并发仅一次事件/调用、未知不重发、取消不覆盖、旧Revision历史事实、损坏/缺失/归属或内容矛盾证据409、事务失败回滚、跨租户内部Store拒绝。不同测试集重叠不累加。
- 变更→目标：planning-jobs v4恢复→G04/G08、W08/W10/W13→DEV-05/09、AC-R01/R03/M01/E01；实现planning_jobs.py及test_planning_jobs.py，原计划不变、无新API/表/授权。模型语义质量/M1接受/独立复核未完成；真实用量72654/100000不变，不运行全仓。

下一步：repair.py的planning分支仍只对未claimed Job调用run_job；旧已提交窗口由周期worker观察时不会进入零模型对账，须用原失败产物→修复→复验完整路径证明并最小接通，不开启通用纠错扩建。


## 2026-12-03：修复周期消费旧已提交计划

真实临时失败产物/修复规划产生旧窗口，`test_cycle_recovers_committed_legacy_plan_then_verifies_without_redispatch`先1 failed/15 deselected，2.02秒：重启advance仍planning。最小修复repair.py在running/claimed分支调用原reconcile_job，未claimed仍原单次run_job；repair-cycles v4及索引同步。首次修后已完成实际复验，但新增断言误把Delivery当有verdict字段，1 failed2.61秒；改读该交付逐条CheckResult.verdict，不改变产品。

最终命令 `.venv312/Scripts/python.exe -m pytest tests/test_repair_cycles.py tests/test_repair_resume.py tests/test_repair_inflight.py tests/test_repair_verification_resume.py tests/test_review_automation_worker.py tests/test_planning_jobs.py -q --tb=short`，exit0，**67 passed/229.36秒**。原有并发已领取无证据仍pending、取消/变更、未知动作、恢复/语义自动化关联均通过。新纵向用例确证原计划集合不增加、模型calls_used=1、实际文件工具总calls_used=2（原错误写入+修复写入）、新交付原预定检查全passed、人未接受；不冒充新的真实模型自主质量评测。关联92与67重叠不累加；文档注册检查PASS。

对应G04/G08→S03/S06→W08/W10→I06/M1，DEV-05/09、AC-R01/R03/E01。契约先定义后修改，公开字段/表/SDK不变。全仓门槛未到；无真实模型新增，本轮72654/100000、历史98261，无在途。当前快照B05-FILES含本增量，历史真实评测JSON保持不改。下一按STATUS选择B05已知提案失败的有界恢复，不能把旧窗口恢复当成模型纠错已实现。


### 下一段前置缝隙：收到响应后的独立接纳

planner.py将原解析/校验/发布块提取为内部_admit_planning_response，原propose_plan调用一次modelcall后使用该入口。原JSON/结构/绑定错误分类、完整能力/修复/版本校验、Plan+Job原子发布均保持，不新增模型调用或自动纠正。目的为后续持久received正文恢复时复验而不重新调用整个propose_plan。

命令 `.venv312/Scripts/python.exe -m pytest tests/test_planner.py tests/test_planning_jobs.py tests/test_repair_planning.py -q --tb=short`，exit0，**66 passed/47.26秒**。与前92/67集合重叠不累加。新完整纠正功能尚未实现；定义草案planning-proposal-recovery.md v0已写明实体、请求兼容、敏感响应、次数、恢复和验证要求。未新增公开字段/ProposalAttempt表或记录，不把文档算作功能。真实72654/100000不变，无在途/全仓/部署/提交。


## 2026-12-03：有界规划提案纠错（验证中）

- 首次完整公开路径422失败1.73秒：尚无新策略字段；实现后单例1 passed3.36秒（原失败产物/交付保留，首次非法→一次纠正→实际CSV→原判据passed，人未接受）。
- 15专项通过39.81秒：两次非法/同文上限、原none语义、停止/改口/截断/无用量/授权不足、并发单领取，以及真实子进程claimed/received/second_ready/admitted退出恢复。claimed窗口无结果绝不重发；其他窗口总调用2且只发剩余一次，已发布不再调用。
- 正文摘要补例先1 failed2.12秒（曾hash JSON字符串），修为原UTF8正文SHA256；补metering_state/实际token字段，offline明确合成，原任务账本唯一计费。上下文指纹绑定非密钥模型资源/端点，api_key不保存、不指纹化。
- `.venv312/Scripts/python.exe -m pytest tests/test_planning_proposal_recovery.py tests/test_planning_jobs.py tests/test_planner.py tests/test_repair_planning.py -q --tb=short`：82 passed78.61秒，exit0。
- 再补Plan/Job/Attempt发布回滚并直接重验原保存响应、模型资源变更409、损坏记录固定脱敏409、advance租户/run scope，关联命令`... pytest tests/test_planning_proposal_recovery.py tests/test_repair_cycles.py tests/test_task_api.py tests/test_intake_session_api.py tests/test_development_docs.py -q --tb=short`：61 passed95.30秒，exit0。集合重叠不累加。node --check两活跃脚本及文档注册检查通过；浏览器实际点击未验收。
- 原Task预算受控非offline绕过模型检查已通过：按注册保守上限只容纳首调用，首响应消费10合成token后第二次被budget_exhausted拒绝、真实invoke仅1，未清账。该合成隔离数据不计入MiniMax真实账本。旧JSON兼容新增例先1 failed/2 passed5.56秒（默认none出现在JSON），以Field.exclude_if省略none请求/响应，不向旧严格客户端增加默认字段；新显式策略需新客户端理解。当前最终关联会话20908验证中，不能提前报通过。

代码来源：proposal_attempts.py及planning_jobs/service/api_models/api，两SDK、JS与工作台；契约planning-jobs v5/规划提案恢复v1。G02/G04/G05/G08→W03/W07/W08/W10/W13，DEV-05/07/09，AC-L01/R01/R03/C02/E01。实体与接口已先定义，诊断首版仅固定类别/代码，无字段定位；没有Intake自动纠错、真实模型改进或M1验收声明。用量本轮72654/100000、历史98261，未知在途无，无全仓/部署/提交。


### 有界纠错本轮最终证据

- 默认none JSON兼容修复后：`.venv312/Scripts/python.exe -m pytest tests/test_planning_proposal_recovery.py tests/test_planning_jobs.py tests/test_repair_cycles.py tests/test_task_api.py tests/test_development_docs.py -q --tb=short`，88 passed111.02秒、exit0；会话20908已终态。
- 损坏JSON反例1 failed3.40秒（SQL json_extract提前503）；改用最多两个确定主键读取、再由唯一类型校验，固定409且不泄露正文，核对行ID/Job/Task/模型/版本归属，拒绝跨kind/Task写入冲突。相关命令`... pytest tests/test_planning_proposal_recovery.py tests/test_planning_jobs.py tests/test_repair_cycles.py -q --tb=short`，69 passed103.57秒、exit0，会话46352终态。
- 自查发现内部run_recoverable_job未自行拒绝none，虽然公开run_job/advance有门禁；新增反例1 failed4.87秒，直接内部调用确能越过原一次策略。补控制器自身冻结策略校验后，最终`.venv312/Scripts/python.exe -m pytest tests/test_planning_proposal_recovery.py tests/test_planning_jobs.py -q --tb=short`：**54 passed67.33秒、exit0**，会话35908终态。旧周期none不会调用该控制器，复用前69中的周期关联结果，未无依据重跑整组/全仓。

最终当前源快照B05-FILES。四个真实子进程退出窗口、并发和完整产物复验属于离线工程证据；控制模型与计量均为隔离合成数据，绝非新增真实模型成功率。诊断只固定类别/代码，无字段定位；Intake自动纠错和实际新模型效果未实现/未验收，浏览器实际点击和独立审核未发生。真实本轮72654/100000、历史98261、余27346，无在途测试/供应商请求。下一真实实验须新协议先明确本策略次数与预留，不重跑旧报告、不擅增100k上限。


### 有界纠错真实评测的零网络预检

命令`.venv312/Scripts/python.exe scripts/preflight_planning_recovery.py`，exit0。只有httpx.MockTransport、合成Key/离线域名，未读取凭据、未接真实供应商；新临时AP_HOME重建BATCH8已保存合法草案的相同RevisionSpec，仅用于固定Intake资源控制，不冒充新Intake成功。原运行临时目录已不存在，故从冻结JSON取真实已接受草案，原BATCH8/11报告未改。

实际wire首次20713字节+512+输出5000=26225；极短合成invalid文本纠正示例21053+512+5000=26565。当前余27346，示例两次预留和52790。仅说明首次可预留、不能提前保障完整纠错；第一调用实际用量结算可释放未用预留，但第二次必须按实际正文重测，示例不是最坏情况或真实后续响应。未借此少留预留/更改原模型cap/追加花费。结果B05-PROPOSAL-RECOVERY-PREFLIGHT.json保留原报告/当前快照/脚本摘要、限制和临时任务身份。

旧phase runner假定每阶段仅一次，动态改ModelSpec.context_window/max_output，与当前Job冻结配置不兼容，不能直接复用后发起两个请求。下一真实完整评测的新额度/协议保留待决定，不自行超过100k；当前仍可推进Intake已知非法输出的离线持久纠错闭环，不中断所有开发。真实总账72654/100000、历史98261未变。脚本既有结果拒绝覆盖，恢复时先读结果，不重跑。


## 2026-12-03：共用恢复内核与需求草案纠正

实际BATCH11解释结构失败阻断仍在；复用已验证协议，未复制第二个重试循环。先提取intake._admit_interpretation_response保持原语义，原Intake/session/API共88通过9.14秒；公共驱动/账本迁入proposal_runtime、规划变领域Adapter后原54规划专项通过69.92秒。新ProposalAttempt schema2有owner_kind/owner_id/input_version及plan_id/draft_id区分，schema1只按规划兼容读，真实规划received样本重验不重调原调用，发生实际状态转移才升级2，纯查询不假迁移。

为原test_m1_delegation_flow数据/研究两个正常案例增加recover_intake真/假参数，False保留旧行为，True先完整非法再正确解释。先2失败1.45秒（无策略字段），接IntakeAdapter后91通过/1失败24.34秒（研究测试仍硬编码3模型，现4次），修按新增受控调用计数。再确认后读取响应历史，1失败1.84秒：原Adapter错误用当前Session.version。修为服务器冻结source_session_version，Intake revision_id=null而非伪造TaskRevision；草案/Attempt/提案admitted原子发布，原Session预算身份贯穿确认后Task。

- `.venv312/Scripts/python.exe -m pytest tests/test_m1_delegation_flow.py tests/test_intake_sessions.py tests/test_intake_session_api.py tests/test_planning_proposal_recovery.py -q --tb=short`：46 passed79.43秒，exit0。完整两类4分支实际工具/CSV独立核验、独立职责语义评审、显式测试接受及新进程重读通过；这都是合成HTTP模型控制，不是新真实质量。
- `.venv312/Scripts/python.exe -m pytest tests/test_intake_proposal_recovery.py tests/test_planning_proposal_recovery.py tests/test_m1_delegation_flow.py -q --tb=short`：41 passed91.68秒，exit0。两次非法上限、有效ask/lookup不重试或自动确认、取消在途不发布、两领域并发、Draft/Attempt/响应回滚及保存响应复验、Intake claimed/received/second_ready/admitted四个真实子进程退出、原reserved_task_id预算和确认后历史版本均通过。旧schema1规划接续同组覆盖。
- 之后只补实际HTML checkbox及对应脚本HTTP可加载断言与文档，`.venv312/Scripts/python.exe -m pytest tests/test_intake_proposal_recovery.py tests/test_development_docs.py -q --tb=short`：20 passed11.50秒，exit0；node --check intake-workbench.js、文档注册PASS。未浏览器点击/独立复核，集合有重叠不累加。

接口：Intake请求/Attempt新增显式proposal_recovery与只读冻结source_session_version，默认none/无冻结字段均省略，原execute同义接续、GET纯读；正常人决定与lookup只调用一次。公共Adapter接口只有read/context/claim/finish/admit/model/legacy七项领域差异，模型调用/计量/次数/未知结果由一个内核集中；唯一实体和API定义见公共内核v1、规划恢复v2、planning-jobs v6、intake-sessions v2及契约索引。没有通用插件/工作流扩建。

G01/G02/G04/G05/G08→S01/S03/S06/S07/S02→W01/W03/W07/W08/W10、I02/I05/I06/M1；DEV-02/03/05/06/07/09/10、AC-T01/L01/R01/R03/C02/V02/E01。原12项/READINESS/M1验收不变，无全仓（完整核心闭环仍缺真实效果/代码受限执行），无部署/提交/MAEF修改。本轮真实72654/100000、历史98261、余27346，零真实新增；前零网络预检只属于其当时源码，不追认为当前新内核试测。下一从固定粗原因诊断向实际字段校验反馈核对，仍按真实结构失败证据推进，不擅自增加模型试次或填人决定。


## 2026-12-03：有限字段反馈与脱敏

BATCH10输入源冲突及BATCH11 check缺path/criterion同型反例，先2失败1.79秒（第二次消息无issues，受控模型断言失败后按真实上游失败处理为unknown）；实施后2通过1.67秒，实际第二次输入携带缺字段路径和两个冲突来源，模型仍须重新提交完整提案。原失败响应原样保存；动态私密字段名/值只留私有正文，不进诊断。

唯一ProposalIssue/ProposalDiagnostic在proposal_runtime，生产者proposal_diagnostics只复用原解码器与Pydantic结构化错误；不存message/input/ctx/异常文本。白名单来自唯一生成schema，去分支标记只在已知领域位置，不能把与tag同名的任意用户键自动丢弃。Intake required_checks定位映射成对模型criteria.check；Projected引用保留实际步骤/参数归属；未知业务/图拒绝仍粗原因，不猜字段或答案。最多8项、16路径段、80字符字段，JSON仅坐标，旧空issues序列化省略、旧ready输入不重建。

- `.venv312/Scripts/python.exe -m pytest tests/test_proposal_diagnostics.py tests/test_planning_proposal_recovery.py tests/test_intake_proposal_recovery.py tests/test_m1_delegation_flow.py -q --tb=short`：46 passed91.59秒，exit0，覆盖字段/脱敏/多错上限/引用归属及原中断/并发/原预算/人的决定和完整两类交付。
- 初始化定位为非数组须受控ValueError而非迭代TypeError；补类型拒绝后`... pytest tests/test_proposal_diagnostics.py tests/test_intake_proposal_recovery.py -q --tb=short`：16 passed10.10秒，exit0。
- 仅移除新逻辑不用的tags参数并同步现行契约后`... pytest tests/test_proposal_diagnostics.py tests/test_development_docs.py -q --tb=short`：14 passed2.32秒，exit0。集合重叠不累加，未全仓，未独立复核/实际模型质量验收，未新供应商调用。

对应G01/G02/G04/G05/G08→W01/W03/W07/W08/W10，DEV-03/05/06/07/09/10，AC-L01/V02/C02/E01。契约字段诊断v1/公共内核v2/规划恢复v3/planning-jobs v7/intake-sessions v3及索引同步；公开Job/Intake结果形状、原话/验收/权限、两次上限不变。实际源快照B05-FILES，当前无测试/供应商在途，真实72654/100000、历史98261不变。

下一可用现有剩余额度先设计一次Intake-only严格资源控制协议，原RESEARCH-02冻结资料/评分、显式一次纠正，与旧BATCH11分开且不回写旧失败。是否实际运行必须先零网络测量并逐次保守准入，固定ModelSpec，不把两次上限变成试到通过，不把该局部目标证据叫完整M1。完整规划+纠正原预检不足的限制仍保留，不自行追加超过100k。


### 字段段最后类型核对：版本布尔值不得规范化为1

实际CPython3.12/Pydantic2.14环境`TypeAdapter(Literal[1,2]).validate_python(True)`返回int1，证明旧after检查不能拒绝原始bool。新增已保存received记录schema_version=True的真实公开advance反例先1失败2.56秒（HTTP200且进入后续）；将严格type(value) is int放到兼容before归一化之前，不改变合法schema1/2格式。旧记录中“已拒绝bool”的实现断言按本次实际证据更正，不补造早期通过。

最终命令`.venv312/Scripts/python.exe -m pytest tests/test_planning_proposal_recovery.py tests/test_proposal_diagnostics.py tests/test_intake_proposal_recovery.py -q --tb=short`：**43 passed71.92秒、exit0**，会话96001终态。新增错误不触发第二模型，固定409且私有正文不泄露，schema1合法恢复与两领域有限流程继续通过。没有全仓/真实模型/部署/提交；额度仍72654/100000。此为本段实体严格类型要求的必要纠偏，非新范围扩展。


## BATCH12：固定Intake局部真实基线（已终态）

离线驱动控制：第一次13专项为12通过/1失败（测试读取不存在的BudgetAmount.total_tokens）；改为真实input/output合计后，13专项+9文档共22 passed1.77秒，exit0。实际序列化与产品structured_model一致、严格预算/未知拦截、真实任务预留释放与固定界、HTTP/账本用量交叉核对均通过；没有因此变更产品预算或共享恢复内核。

`.venv312/Scripts/python.exe scripts/evaluate_m1_batch12.py --preflight` exit0：0网络/合成Key，原BATCH11资料原话逐字冻结，first_wire_matches_prior=true，9862字节，固定ModelSpec20000输入/2500输出，预留22500≤剩27346。`--run`仅执行一次，exit0，phase1 actual2474+847=3321、finish stop、返回模型同名；1次HTTP、1次原预算结算、1个ProposalAttempt admitted，source_identities_unchanged/usage_known/reservation_bounds_observed均true。最终75975/100000、历史101582、剩24025，无在途/未知，人民币费用与用户监督时长仍null。Token Plan账本旧spent.cost_cny=0是原实现累计字段，cost_unknown_calls=1/remaining_cny=null；本报告cost_cny=null，不将其当免费。

草案结构接纳，result.status=draft；首次已经合法，correction_effect=not_needed，无第二次请求，不为演示恢复制造非法响应。语义开发者自查：保留report.txt、优先本地低并发/成本可控、A许可0但维护/电费未知、B500/月但运维未知，且仅核对provided_materials、不补未知/不作外部真实性结论；该自查不是独立质量评分或人工接受。第一次wire与旧BATCH11相同意味着改善不能归因给未走到的纠正路径，原unknown样本保留。

本次只有Intake局部，未确认Session、未创建任务计划/业务产物、未运行语义Review；M1真实闭环/真实纠错效果/独立审核仍未验收。实际Report、Preflight、冻结源副本/运行材料均已持久，不重启BATCH12/旧BATCH、不越100k。

2026-12-03 BATCH12已终态：零网络预检first_wire与BATCH11一致（9862字节），固定预留22500；真实只派发1次，返回同名MiniMax-M2.7-highspeed，2474输入+847输出=3321，HTTP与Task账本一致、无在途/未知，源摘要未变。本轮累计75975/100000、历史101582、剩24025。Intake首次合法草案，未发生第二次纠正（not_needed），不能声称真实纠错改善或将单样本当稳定成功率。原失败保留、草案未确认、无Planner/业务执行/Review/人工接受，M1与独立审核仍未验收。原100k总上限不重置。实际报告B05-LIVE-BATCH12.json及B05-INTAKE-RECOVERY-PREFLIGHT.json；源/协议归档在报告runtime_root。此前72654为BATCH11基线，不覆盖本段。

## 2026-12-03：真实草案跨进程接续与下一规划零网络测量（联合检查）

本段只补完STATUS当前区挂起的联合检查，不复跑旧BATCH、不发真实请求、不改预算、不动MAEF发行包。产品契约未改，公开字段、SQL、状态与次数不变。

正式证据`B05-CROSSPROCESS-RESUMPTION.json`：status=completed、child_returncode=0、14项检查全true、provider_requests=0、actual_new_tokens=0、frozen_source_unchanged=true。BATCH12运行态只读复制到工作区隔离副本后由全新子进程打开：同一Session bb903d6c62c749bca0c97ae0dae78086（version 2）、同一Attempt 8cbfc19c7c254698af13d63d89db25fb（recorded，draft_id 92a877fec54647c5adf64272152da53f）、同一Draft（摘要8c629bcf6d681897edd18726de602c13885df7ee824c2d27632792055ab73d8e，与冻结报告一致）。恢复路径model_dispatch_attempts=[]，恢复前后records/events/sessions/attempts/drafts摘要、task_budget.json摘要与预算快照全部不变。

确认幂等：副本内同一client_request_id重复确认只生成1个Task，task_id=dbcbbabd4348422fb272ffed7634a31e（等于session.reserved_task_id），session.confirmed_task_id由null更新为该值、version 2→3。字段误读反例成立：IntakeSession无status字段，确认字段为confirmed_task_id；上一轮误读点已由检查固定为反例。

零网络规划测量：wire 21253字节，输入上界21765、输出cap 5000、预留合计26765；fits_current_ceiling（现行500000授权余424025）为true，fits_batch12_ledger（余24025）为false。结论：下一规划在现行授权下可保守准入，在BATCH12旧账本余量下不可——这正是用户提高上限所解除的预算依赖，不构成质量结论。测量与产品序列化一致（同structured_model绑定reasoning_split、运行态模型无thinking禁用项、输出cap与协议一致）。

独立复核（不新增正式证据文件）：`work/_verify_crossprocess.py` 在真实socket封堵的进程中复跑子阶段，14项检查、session/attempt/draft摘要、budget before/after、state_fingerprint与报告完全一致，wire_bytes同为21253；唯一差异为服务端生成的revision_id及其派生的request_digest。复跑在封堵socket下仍成功，说明零网络是MockTransport的结构性保证，而非域名不可解析的偶然。

验证：`.venv312/Scripts/python.exe -m pytest tests/test_check_b12_crossprocess_resumption.py -q --tb=short` → 5 passed 4.39秒 exit0；`.venv312/Scripts/python.exe scripts/check_development_docs.py` → PASS exit0；B05-FILES扩至75项，摘要与当前文件0 stale/0 missing。契约索引不新增行：本检查只验证既有intake-sessions/proposal-recovery-runtime/planning-jobs/task-budget语义，未改契约内容，故不提升相关契约修订。

四状态分开：检查实现完成、断言行为通过；M1目标未达成（not_accepted，人工接受null、独立审核not_performed、真实理解质量未测、B04受限执行/视觉仍缺）；本次独立复核仅覆盖该离线检查本身。真实额度未变：75975/500000，余424025，历史25607单列，无在途/未知、无全仓、无部署、无提交。


## TUI真实规划结果接续对账

2026-12-03 Desktop接续TUI已对账：B05-LIVE-PLANNING1实际单次Planner已proposed/Plan5ffdcd6d…，收到完整stop响应并严格接纳；汇总异常为PlanningAdapter.read返回ProposalOwner但兼容_attempts要求PlanningJob，非产品规划失败。原报告/冻结源码不回写、不重跑；补充B05-PLANNING1-RECONCILIATION.json，10项事实全部true，公开Job/Plan与原报告一致、Attempt admitted/known、HTTP与预算一致、无未知在途。本次只读对账0新请求/0token；TUI该次真实7819，本批累计83794/500000，余416206，历史109401。首次合法not_needed，不宣称真实纠错成功；无业务执行/Review/接受，M1仍未验收。上文75975是此前基线。下一按真实计划审查能力/输入/范围，然后为同Task实际执行→原判据Review→交付冻结新纵向协议，不重复已完成理解/规划，不扩展混币种/I08/I10，不跑全仓、不改MAEF。工作台工具当前仍返回blocked，用户已要求继续所以本轮继续推进；未伪称工具已恢复active。

执行work/_recover_planning_attempts.py与work/_reconcile_planning1.py均exit0；后者只读记录并独占新建补充报告，原报告SHA256 7c2ca0184a1b8bf8957c8e3c56c2c533a9a5039289c3acbd5a64cac92b44c6a7不变。未修改产品或已冻结runner，未复跑旧专项/真实评测。

接续进一步审查发现真实Plan语义风险：step-2 write_file.content引用step-1 read_file整体输出，三个能力只有读→写→读，无报告综合生成；详细objective不会自动变换直接工具的content，最后读文件也不等于独立语义Review。证据B05-PLANNING1-INPUT-AUDIT.json，零新增调用。下一纵向协议应忠实执行原计划并按原综合判据独立核验，保留失败/未知后观察有界修复，不手工替换计划内容或先宣称可正确交付。此为G02/G06、W03/W09的实际计划证据，保持B05优先、不改原验收。


2026-12-03现行流程升DEV-ROOT1.12：按用户要求，同一闭环相关项合批开发、稳定后统一关联验证，不改变EXEC-ORDER1.1或全仓门槛。当前合批为原真实计划实际执行→独立核验→有界修复。阶段证据已落：B05-PLANNING1-NATIVE-EXECUTION.json中三动作成功/run ended，但report字节等于原材料；7检查全true、原PLANNING1运行态不变、零模型/零新token。继续原预定验收B05-PLANNING1-VERIFICATION-GATE.json：未做语义Review时正确unknown，无模型调用/预算变动；这只证明不误报，不证明真实语义评审能识错。辅助检查首次误用TaskStore.get_delivery产生AttributeError，修为公开LocalClient.get_task_delivery后完成，未重跑原生动作。下一为该实际产物冻结真实Review的输入/准入与评分，再依据失败证据完成同批修复；不重做理解/规划、不手工改原计划/验收。累计83794/500000、无新增/未知；M1及独立审核仍未验收。当前批次未结束，不重复旧全仓。

同批评审输入预检已完成：B05-PLAN1-REVIEW-PREFLIGHT.json，公开create_review_job实际读取report.txt与原criterion-1，输入manifest126eaabcd…，wire7146字节、固定输入20000/输出5000（预留25000）可在余416206内容纳；零网络/零新token。该queued Job使用合成endpoint/key，仅用于真实产物输入与资源预检，禁止直接当作真实评审执行或补进真实授权。下一冻结独立真实Review协议、只准入一次原判据评审，保留输入/源指纹/已用预算，结果失败或未知都不随机重抽；通过后才按证据安排同批修复。真实评审尚未运行，M1不变。

2026-12-03本批真实评审准备已冻结：B05-REAL-REVIEW1-PROTOCOL.md、evaluate_m1_real_review1.py、B05-REAL-REVIEW1-PREFLIGHT.json。首版尝试搬迁已执行工作区在调用前被project_workspace_changed拒绝，修为从PLANNING1未执行运行态副本忠实执行同Plan，新Run正式绑定合成workspace；产物字节与原报告一致。预检dry=True仅准备，不调用模型；真实dry=False另建Job，原预检/旧Job均保留。零网络实测7146字节、预留25000、固定输入20000/输出5000，准入通过，原Task预算不清账。执行--run被自动审批在进程启动前拒绝，要求明确批准将具体本地评测原话/约束/五项rubric/report/options发送到MiniMax；B05-LIVE-REVIEW1.json不存在、实际新增0。审批细节B05-REAL-REVIEW1-APPROVAL.json；累计仍83794/500000，无在途。不得改命令或绕过拒绝，不重跑预检；批准后先核对源指纹再执行同一--run一次。当前依赖该判定的修复未开工，不凭静态风险提前编造评审失败；M1仍未验收。

2026-12-03用户已明确批准本份材料披露，首次真实Review完成（B05-LIVE-REVIEW1.json）。一次HTTP/一个真实ReviewAttempt，3089 token，本批86883/500000，余413117，历史112490；HTTP与Task账本一致、无在途/未知，源/原运行态未变。五条rubric完整接纳，rubric-4因“全文没有提出任何推荐”failed，其余4passed；独立核验按原criterion-1发布failed Delivery，不误报通过，无人的接受。M1/独立人工审核仍未验收。

派发前两次中止均零模型：第一次自动审批，用户现已明确批准；第二次dry/真实捕获ID导致wire摘要不同，查证输入仅artifact.artifact_id有差异而manifest完全相同。保留原预检，补PREFLIGHT-RECONCILED冻结同一queued真实Job/PA-05与当前wire；实际接续同Job，未新建或刷调用。无其他材料/模型/次数放宽。下一沿实际failed Delivery读取修复证据，核对现有RepairCycle/失败诊断/能力选择能否修复，合批完成必要修改与关联验证；不人工直接补写报告，不复跑Review1。

2026-12-03后续修复准备完成B05-REPAIR1-PREFLIGHT.json：唯一Cycle d63eb73d…=active、attempts0、同Task/Revision/真实failed Delivery，失败理由完整进入原规划payload，wire29305字节，固定输入53000/输出5000（预留58000）可在余413117内准入，新增0。继承工具grant3/3已用完，不能静默扩权。尝试创建并运行真实修复驱动的整个命令被自动审批在启动前拒绝（新增披露失败Delivery/原计划/能力schema未列入此前评审批准），因此该命令内脚本/协议未声称已创建，也没有真实修复请求/新Job/产物。本次要求一次批准明确A/B后续修复与复验所需完整数据类别，最多新增2次模型调用（一修复规划、一修复后独立评审），同官方目的地/模型/500k总额，具体B05-REPAIR1-APPROVAL.json。已批准的一次Review1事实不受影响，当前86883/500000、无在途/未知；用户批准后接续原Cycle，不新建重置。

2026-12-03合并审批已落实为一次修复规划（B05-LIVE-REPAIR1.json）：10229 token，本批97112/500000，余402888，历史122719；HTTP与Task账本一致、源指纹运行时未变，无在途/未知。Job1e2b249d…=unknown/invalid planning proposal，原Cycle d63eb73d…=needs_decision/planning_unavailable，原failed产物不变，无派生修复Run/新报告，故未调用“修复后复验”，不花第二次调用复验旧报告。批准的本轮修复尝试不重跑、不新建周期规避次数。

工程补强进行中：真实none修复路径没有ProposalAttempt，原正文未持久，无法精确回溯真实拒绝原因，不伪造旧正文/归因。今后修复none复用公共内核记录一次正文/计量/诊断，仍仅一次；普通none规划/Intake不变，旧无记录对账兼容，one_correction及公开advance规则保持。新两项反例先2失败，首轮58关联为53通过/5失败285.83秒，已据失败修正：显式单次内部入口避免扩大旧bounded入口；原已提交计划优先对账；两个合成模型补明确apcore_offline标记而非伪造真实用量；旧修复none“无私有Attempt”断言按新契约改为单条、不改旧公开字段/调用数。当前定向会话63939尚运行，不能声称最终通过。公共内核v3/规划恢复v4/规划作业v8/修复周期v5及索引已同步，未全仓、无额外真实模型。

单次记录补强的稳定批次验证：96关联结果94通过/2失败438.94秒，失败均为测试自定义合成模型未标apcore_offline，按明确离线证据补标记，没有为真实缺计量返回默认known。另补对账ready反例先1失败13.37秒，证明reconcile曾可能开始首次调用；已收紧为仅received可进入无模型复验，ready/claimed等只返回对账状态，不发模型。当前最终增量集36862（single/repair_resume/verification_resume/legacy committed/docs）运行中，源冻结，未重复全仓/真实样本；旧94项只归该时点，最终增量后再记录当前证据。

2026-12-03本批单次修复响应持久补强已完成：最终增量31 passed253.78秒/exit0（36862终态），命令覆盖single_repair_proposal_journal、repair_resume、repair_verification_resume、已提交旧窗口专项、development_docs。前一稳定关联集96项为94通过/2失败438.94秒；两失败均在后续31中以明确离线模型证据修复并通过，不累加测试数、不把94归给最终增量。更早58集53通过/5失败、8定向通过和ready反例1先失败均保留历史。

现行实现：仅未来repair_delivery_id非空的none Job新增一次ProposalAttempt，共用内核/唯一类型，私有正文/计量/摘要/诊断先存再接纳，单次非法即止、无第二调用。独立run_single_repair_job显式单次入口；旧bounded入口仍要求one_correction。reconcile先恢复已提交Plan，再只复验已保存received，不派发ready/claimed；旧无日志仍原对账。Plan/Job/Attempt原子发布，旧unknown终态不重开。普通none/Intake、公开字段/默认省略/advance none409不变，真正缺计量不冒充known。相关四契约及索引现v3/v4/v8/v5，B05-FILES更新最终源码身份；DEV-ROOT1.12/EXEC-ORDER1.1无语义新增（根日期纠正为12-03）。

当前真实仍97112/500000、余402888、历史122719，无模型/测试在途，无全仓/提交/部署/MAEF改动，M1及独立人工审核未验收。已批准的本轮一次修复规划已失败，故复验未运行；旧响应无法补回，当前新代码只保障后续留证，不声称已改善真实规划质量。下一真实动作需用户批准一轮新的、明确人工发起的修复规划及修复后复验（各最多一次）；原Cycle保持needs_decision，不能重开/重置轮次或刷旧Job。新人工规划仍绑定原Task/Revision/failed Delivery、同预算和数据披露范围，经既有公开规划接口另记明确决定；在批准前不派发。


2026-12-03本批第一条实际修复交付已打通：84项规划/修复/恢复/文档关联通过323.91秒；模型生成契约先复现6失败/1通过，再按既有运行约束补齐，planning v8。新人工repair2一次真实Planner10308 token，合法Plan7e7af7e…；实际3受控文件动作原样保存模型报告，原criterion/rubric未改。随后一次独立Review3696 token，五rubric通过、Verification passed并生成Delivery ad0515ab…（B05-LIVE-REPAIR2-REVIEW.json）。原failed Delivery、旧needs_decision Cycle、来源options及源码指纹均未变；未代用户接受，不据单样本宣称稳定效果或完整M1。累计111116/500000，余388884，历史总136723，无未知/在途模型。

B04已批准配置独立本地隔离环境。实核WSL2.6.3已安装、无发行版，非管理员，Windows11家庭版；专用OneAgentM1安装命令下载阶段因Wsl/InstallDistro/0x80072f78失败，没有安装成功/重启。现按Ubuntu官方文档从releases.ubuntu.com下载ubuntu-24.04.5-wsl-amd64.wsl并将核对SHA256SUMS；下载会话40342尚在运行，不重启重复下载、不宣称环境可用。原MAEF发行包/源码未修改。

2026-12-03正常三例固定批次结束（B05-LIVE-M1-NORMAL.json）：新增31608 token，累计142724/500000，余357276，历史总168331，用量已知、源码指纹未变、无调用在途。DATA-01/02真实Intake→Planner→程序汇总→实际report.json→独立重算passed并有Delivery，原CSV未改、10000行未送模型。RESEARCH-01真实Intake保留要求和8条rubric，none策略Planner返回invalid_planning_input_binding，未执行/未复验；保留失败，不按进程exit0当案例通过。此协议已结束不重跑；后续评估既有one_correction须新协议/新Job沿同Task/Revision与累计预算，不刷旧Job。

2026-12-03后续现状：官方Ubuntu .wsl完整388975696字节、SHA256 bb415d824822c4b878125729af451a5d18fb13d1cf5cbed9a7393ad64ac6039e与官方SHA256SUMS匹配；专用OneAgentM1发行版安装成功，Windows盘自动挂载和进程互操作已关闭，仅终止重启该新发行版使设置生效，无电脑重启/Windows管理员提升。依赖安装会话36331在途；不声称OS测试边界已通过。既有显式one_correction新Job对原RESEARCH-01首次合法，实际新增7513、累计150237/500000、余349763、历史175844，用量已知、旧unknown Job不变；首次即合法不声称真实纠正已发生。实际报告/原8条rubric复验尚未完成。评测驱动初次路径误用在模型/动作前FileNotFoundError，正在修正为产品已绑定的RESEARCH-01目录，不搬迁执行根。

2026-12-03当前：RESEARCH-01原8项rubric真实复验passed，Delivery80b2779c…，新增3208、累计153445/500000，余346555，历史总179052，无模型在途；原none失败仍保留，新one_correction首次即合法未触发纠正。WSL/Chromium1.65.3环境已装，实际普通uid1000+cgroup1GiB/128进程/1CPU下页面计算色rgb(0,102,204)、截图已查看；边界/浏览器探针记录在C:/Users/<user>/Documents/Codex/oneagent-isolation。当前进入B04检查Job与固定profile产品接入（B04-DESIGN新增开工），尚无该产品代码/契约实现，不把探针等同CODE案例通过。下一按该契约落地并与任务/授权/独立证据链联动；M1及里程碑独立审核仍未验收。
