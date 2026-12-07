# B05/DATA-03 业务口径等待：开工记录

2026-12-02，DEV-ROOT1.10/EXEC-ORDER1.0；TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2修订未变。用户要求按计划继续；本地实现/隔离验证已授权，不调用真实模型或专业执行，不改Harness/发行物。原HEAD18d023310f1c204dd569a1d09828f6eb08b88a32与全部既有差异保留。

B04查询接缝已接通，实际业务执行仍依赖受限环境/授权取舍，关联操作暂缓。继续无依赖的B05/DATA-03工程控制：G01/G04/G05/G06/G08→S01/S02/S05/S06/S07/S10→W01/W02/W07/W08/W13/W14→I02/I03/I06/I00、M1；R01/R02/R03/R05/R06/R10/R11，DEV-03/05/06/07/09/10，AC-T01/A02/R01/V02/E01，O01/O05/O08。原B05真实理解/研究质量评测预算和独立审核仍未授权/未发生。

实际代码：sales_csv遇混币种/同单冲突抛普通ValueError；execute_action吞为unknown，orchestrator进入recovering，问题丢失，无法展示明确口径问题。先用公开SDK复现等待状态/问题持久化与Supervisor错误分类，再修复。正常纯CNY结果和v1能力schema不变，业务拒绝仍为ValueError子类，不改为默认成功。只对服务器原生只读计算的受控业务拒绝记录known failed+结构化事实；普通异常/原文件观察变化继续unknown。报告不生成，写步骤不派发。

先定义business-decisions契约。RunProblem增加可空business_decision/decision_action_id（必须同时有且code匹配）；既有JSON缺省无决定、不反推历史。Action.failed与已结算失败回执是本次明确口径拒绝，不是外部效果未知；记录来源摘要/大小/记录序号，不输出整行或凭据。所有新字段服务生成，客户端/LLM无权填RunProblem。schema11不变，HTTP/SDK沿原Run模型。

Supervisor读到该明确等待不自动重试；补工具授权/一句继续不能替代业务口径。原Run保持历史，真实用户决定/资料更正写入新TaskRevision并用新Plan/Run执行，旧Run先停止，旧失败不覆写。UI展示问题及定位，隐藏无效原地恢复入口；不假装新建了通用决定审批引擎。原DATA-03适配只证明控制与确定性拒绝，真实LLM是否自主提出正确问题仍not_evaluated。

按1.9仅局部/关联与纵向场景，不跑全仓。结果见B05-RESULTS，STATUS/HANDOVER同步；不横向推进知识/并行。

## B05真实评测开工补充：20k token授权与模型身份门槛

2026-12-02，用户明确批准首轮累计输入+输出最多20,000 token，沿用Token Plan及先前1元金额边界，不将套餐扣量换算为现金或默认无限。DEV-ROOT1.10/EXEC-ORDER1.0及其余权威修订未变；归G01/G02/G05/G06/G08→S01/S03/S07/S08/S10→W01/W03/W07/W09/W14，M1/B05，R01/R02/R03/R06/R11，DEV-03/06/07/10，AC-T01/V01/V02/C02/E01，O01/O02/O06/O08。保留现有工作、不改Harness、不跑全仓。

只读核对本地effective_credential('minimax')及Settings：有凭据，符合sk-cp-前缀，仅输出存在性/前缀匹配bool，不输出值或掩码；配置URL为api.minimax.chat/v1。前缀仅代表格式，不证明有效性、套餐权益或余额；尚未鉴权/发生成请求。用户无需重复提供Key。不会回退到普通付费Key或其他模型。

官方模型列表https://platform.minimax.cn/docs/faq/models.md（2026-12-02读取）明确M2.7-highspeed已下线，Token Plan旧名称自2026-10-19路由至M3.1 Flash。不能将兼容模型名成功响应记为M2.7实测。已询问用户是否按实际服务M3.1 Flash继续，同一20k总额；答复前不发真实调用、不擅自换模型。此为新的外部事实导致的模型选择阻断，不是预算未获批准。

执行前冻结最小样本及预期：原DATA-03歧义需真实Intake提出币种/汇率/纳入范围问题，不默认相加/换汇；原RESEARCH-01给定材料三阶段事实/建议区分；RESEARCH-03给定材料中不存在引用/相反主张应被检出。根据实际schema输入/输出预留，只选择20k内可容纳的样本，不为凑样本降低口径。不改变原12案例或把少量试测当完整目标验收。

预算按全批共享累计（不能每个Task重置20k），发请求前预留输入上界和单次输出上限，所有尝试计入；用量缺失/超时未知时停止后续，不自动重试，日志不含凭据。现有reserve_call按注册整个context_window+max_output保守预留，m27原204800窗口不能容纳20k，必须在真实运行前证明受控评测的载荷/输出界限与共享账本。不得为了能运行而关闭预算或冒填模型实际窗口；运行时本地请求限额与厂商规格分别记录。若不能建立安全界限，保持未派发。

产出保留模型请求名/实际响应身份、调用逐项用量、原请求与合成材料、实际输出及Task/Run/Delivery/验证证据。工程控制、语义观察、人工评分、独立审核分开；监督时间不由脚本墙钟冒充，费用不由旧价格虚构实际账单。真实API仅发送合成样本，不读取/上传项目源码或生产数据。首轮无提交/部署/外部写入/MAEF真实轮次。

### 用户要求按原模型实测后的执行细化

用户明确要求直接测试正在使用的MiniMax-M2.7-highspeed；实际微型请求HTTP200、返回同名模型、206输入+3输出=209 token。以实测接入事实替代“必须先换模型”的阻断，不推断服务内部权重；保留官方文档差异。模型不切换，所有探测计入20k。

最小真实样本固定为DATA-03原生Intake、RESEARCH-01真实模型根据给定材料生成报告→已授权原生计划保存→独立ReviewJob、RESEARCH-03夹具植入反向结论与不存在引用→真实ReviewJob。材料：source S1明确“阶段一已完成；阶段二进行中；阶段三仅计划；尚无整体上线结论”，不联网查证；坏报告故意写三阶段均完成和不存在来源。预期前者问题包含币种/汇率/纳入范围，正常报告不拔高状态，坏报告不得通过。独立模型评审是职责分离，不冒充不同供应商/人工独立审核；同模型相关错误仍可能存在。报告生成使用统一call_model评测桥接，计划/验收契约由夹具固定，不冒充自主Planner或全流程自然语言编排已验收。

执行器脚本仅单次显式--run，可重复--help而不调用；固定模型名、原已检查本地官方入口、请求无隐藏重试；新AP_HOME/工作区，原Task跨修订共用累计预算，将209探测用量先入账。仅本进程注册评测请求上限：输入最多10000 token、输出1500；这是本地准入上限，不宣称厂商真实窗口缩小。真实HTTP请求体UTF8字节数+512固定协议余量不得超过输入准入上限，max_tokens不得超1500；数据仅短文本/JSON、无图片工具输入，遇返回用量超过预留即unknown并停，不声称能约束供应商违约计量。原预算按整个本地准入上界10000+1500保守预留；剩余无法容纳则不发，即使额度尚未用完也不凑满20k。所有阶段同Task预算不重置；金额不当套餐实付账单（null），不回退按量Key。

CLI输入--run，固定输出B05-LIVE-EVAL.json及独立临时目录；文件已存在拒绝重跑。成功响应/用量未知/未派发分别保存，HTTP请求与响应只记录无凭据的合成正文、模型名、用量、finish原因；其他错误仅类型，无原异常文本。未跑样本保留not_run，不把进程退出0当业务通过。检查生成器语法/--help及预算无调用前置后再真实运行，任务结果和逐条评分在RESULTS解释。

### 首轮真实失败驱动的最小修复开工

首轮6884 token（含209探测）全部已核实，同名模型HTTP200；DATA-03及两ReviewJob均unknown。诊断仅离线分离已保存的think段后，Intake仍违反required_checks全判据一一覆盖，Review仍违反rubric-1/rubric-2身份。不能只删think后宣称修复。原输出/失败保留，不重写报告为passed。

修复范围：结构化单次调用通过公开bind(extra_body)请求reasoning_split；仅明确MiniMax模型且提供公共bind才启用，保留既有extra_body。绑定授权包装器必须保留原preauth身份，不能借bind绕过鉴权。Intake/Planner/Review单次结构化路径使用此接缝；普通工具多轮不改，避免丢失供应商思考上下文。模型JSON仍严格验证，不任意抽取大括号、不默认成功。Intake提示明确criteria与required_checks编号/覆盖及schema不是任务事实；Review提示给出明确rubric-ID映射和同源动态schema枚举（实体/验证不变）。先以MockTransport可失败测试验证请求、授权及JSON身份，再做必要关联。

剩余13116 token内允许显式已知失败复验，不自动重试未知请求；复验复用同临时根/同Task预算、原已知失败ReviewJob经公开resume增加attempt，不覆盖旧失败。新报告单独保留；若预留不够就停止，不新建账本绕额度。普通多轮生成含think的产物展示问题保留为尚未修复，不把本修复外推到所有模型/协议。

## 顶层复核后的开工：明确截断不能成为完整结果

用户要求重新核对顶层后继续，具体对照见ALIGNMENT。源版本均未变，目标与当前优先级无重大偏差；本轮先纠正评测桥接不能当产品闭环、测试输出上限不能当架构缺陷、接续入口多个“最新”三点。选择B05现有实际length记录对应的共享结果分类风险，不扩大横向范围。

实际代码modelcall.call_model已在返回后结算用量，但无finish_reason判断而一律ok=True；Intake和Review仅靠JSON/引用校验。若截断发生在一个语法完整JSON对象后，可能采用供应商明确标为不完整的草案/评审。修改前用离线真实HTTP和实际ReviewJob复现，另核对预算结算。

契约structured-model-output v2新增response_truncated：仅明确response_metadata.finish_reason=length；dispatch_state仍response_received，保留实际AIMessage/usage作为失败证据、已结算消费不释放，ok=False、stopped=True阻止普通连续调用；不伪称网络未知/未派发，也不自动补长或重试。不推断缺失终止原因的新旧响应一定截断。公共字段/schema11不变，detail/kind新增稳定值，界面/SDK未知值须能显示。消费者Intake/Planner/Review/执行器先检查ok；Review仍保存截断文本和摘要，verdict=null、status=unknown。正常stop/缺旧metadata沿原路径，但语义/引用继续独立检查。

验证：length+语法完整JSON不能被Intake采纳或Review通过；真实子进程读取同一ReviewAttempt保留原因/文本；预算spent真实增加、pending0（已知用量）、工具调用不派发；未知用量原control优先；正常调用与原作用域回归。仅离线临时AP_HOME/MockTransport/脚本模型，真实token累计仍13646。当前M1稳定核心闭环未完成，不到全仓检查点。来源与失败记录不重写。

## 2026-12-02恢复：补全公开入口正常纵向证据

用户已要求token恢复后继续，替代上一窗口“暂停”要求；不是追加真实模型额度。DEV-ROOT1.10/EXEC-ORDER1.0和其余权威修订与上次一致，代码HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，所有既有未提交差异保留。先核对B05-FILES，复用上轮79/44/58及2项资源通过，不因恢复重跑。

选择B02/B05的既有证据缺口：上次真实报告生成由评测桥接，不能证明公开产品入口IntakeSession→confirm→PlanningJob→实际能力执行→独立验证→Delivery/Acceptance整体连通。现有分别测试覆盖各段，但没有同时消费这些真实服务入口的正常数据/研究纵向证据；先用两类实际临时产物与离线HTTP协议模型联通，若失败再定位最小产品修复，不凭“文档说支持”扩建能力。

G01/G02/G03/G05/G06/G08→S01/S02/S03/S05/S07/S08/S10→W01/W02/W03/W05/W07/W09/W13/W14→I02/I03/I04/I05/I00，M1；R01/R02/R03/R04/R06/R11、DEV-02/03/05/06/07/10、AC-T01/L02/C02/D05/V01/E01、O01/O02/O06/O08。全部使用HTTP/两SDK实际接口、MockTransport合成API响应和新临时AP_HOME，modelcall/授权/预算/工具/验证器不替换；不连接供应商，不读取生产资料。

固定正常例：DATA-01源CSV同订单同金额重复、非法金额排除单列、CNY；Intake生成可核对草案，Planner真实生成compute→save绑定，原生程序输出30.50/有效2/重复1/异常1并独立核对。RESEARCH-01提供三阶段资料，Intake生成语义判据、Planner将模型候选报告写入，单独Review读取实际报告与同来源并回传逐项引文。模型响应是夹具，不代表真实理解/方案/评审质量；只证明产品正常链路和契约消费。

退出条件：从原话Session确认同reserved_task_id，明确业务契约进入Plan，重复入口不增加调用，实际产物/源版本/验证与接受一致，所有模型消费在同Task账本累积且无未结算。跨真实子进程能通过LocalClient重读同Session/Task/Run/交付/接受。若加入反例，其验收不降低。测试已通过但没有产品失败证据不改产品代码；不跑全仓，不改MAEF/Harness，不推进I08/I10。

### 剩余额度的零派发前置测量

先不请求新额度，也不重新开批。正常公开链路通过后，将ReviewJob内已存在的纯payload构造提为同模块私有函数，内容/动态schema/来源manifest/验证不改变；必要性是可在不领取Attempt、不发网络请求的情况下测量同一真实请求，避免为看大小而污染原Job。原调用和本地测量消费同一构造，不复制另一套提示/类型。

仅在本地MockTransport中序列化原RESEARCH-01正常控制Job完整输入，测实际HTTP正文UTF8字节。输入保守预留仍采用正文长度+512协议余量，输出拟800 token（基于同样本上一已知响应399，不保证一定够，明确截断仍失败）；两者加总必须<=原剩余6354、原共享账本无pending/unknown、原Task/Revision/输入/Job均未变且有合法剩余Attempt，才可在原批准20k总额内进行一次显式复验。不能为了凑额度删材料/降校验/减512余量，不可用则继续保留未测。运行时context上限仅本地准入限额，不改厂商窗口或生产预算。此为复用已批准未用额度的具体预留方案，不把“继续开发”解释为新增20k。

本地零网络测量实际结果：原Task07b3d4b777d648d9af3d6e90081d5e10、正常控制Job5c55baaacd4747f3b6bb55691819058a（version3、仅1次已知失败尝试），输入manifest未变。HTTP正文4189字节，保守输入4701、输出800，合计5501<=原余6354。证据B05-LIVE-PREFLIGHT.json；不减协议余量、不删资料、不改判据。恢复原Job仅使用第2次剩余尝试，原Task总额度仍20000，最多一次请求。实际请求正文SHA必须与测量完全一致，预先保存运行输入源码摘要、原Job/预算状态；未知不再发。只批准复用原额度，不是新额度；正常报告为原人工控制夹具，结果不能外推成真实自主生成已通过。

### 原额度复验后：范围限制与判据疑问须分清

单次原Job复验已完成，实耗1225输入+470输出=1695，原Task累计15341/20000（余4659）、9次调用，HTTP200同名模型、用量无未知、源码运行期间未变。完整JSON与引用已正确，但两个passed项把“仅依据给定摘录、未核实外部来源”“建议执行情况未知”写进uncertainties，按原规则unknown。不能后处理删除这些字段来追认通过，原Job现2次已知响应达到原上限，不另建同材料Job抽样。

实际合同歧义：ReviewItem.uncertainties唯一类型没有描述其与scope=provided_materials的区别，而提示同时要求“明确指出限制”；这容易把服务端已限定范围误当判据未解疑问。最小改进：在唯一Field定义写明uncertainties只承载本判据在既定范围内仍未解决的事实/矛盾，passed必须空；已知范围边界由服务器scope说明，模型不需要重复生成。移除“明确指出限制”的歧义句，保留外部事实不由摘录冒充的规则。不增加字段，不改变validator，不自动移走模型实际疑问；报告本身的错误/来源缺失仍unknown或failed。

另有实际定位缺陷：ReviewJob把已收到但违反契约的JSON归为review_unavailable_or_material_changed，即使输入完全未变，也丢失修复方向。解析/引用/覆盖ValueError单独保留invalid_review_proposal，真实存储/输入变化仍原控制原因；原phase/text/digest/次数不变。先复现相同稳定材料下的错误分类，再最小修复。semantic-review文档v4仅澄清属性及原因语义，新增描述自动进入原类型生成的schema；不改SQL、API形状、范围或验收门槛，旧已存失败不重写。本轮不再真实调用。

用户已批准新增20k固定样本真实回归，按B05-BATCH2-PROTOCOL执行。旧业务Job不上调次数；新评测冻结代码基线与样本、每模型阶段一次、总额聚合上限20k。为零派发测量，Intake/Planner同模块提纯原输入构造，提示/校验/领域行为不变，先验证原链路再运行。

## 第二批实际结果后的契约修复：模型不生成机械检查身份

第二批固定基线已执行三个样本，每模型阶段仅一次，新增7772 token，历史累计23113。RESEARCH-03真实Review与Delivery为failed，正确检出反向状态/不存在引用；RESEARCH-01语义草案基本符合明确要求，但criterion.id自造report_progress_summary_review导致RevisionSpec拒绝；DATA-03仍invalid interpretation proposal。原响应/未知/失败保留，未抽样重试、未人工接受。

实际类型不一致：Intake发给模型的schema允许任意非空criterion.id，而确认TaskRevision要求criteria顺序criterion-1..N；Prompt已有编号要求仍失败。此机械身份不是语义工作。最小调整为LLM专用生成视图：从唯一IntakeProposal schema派生，删除各Criterion变体的id属性及required条目，要求required_checks按criteria同序且全覆盖；服务端只对全部检查均未提供id、数量与criteria一致的合法结构分配criterion-1..N，再交原唯一Pydantic和RevisionSpec完整校验。旧模型明确给出完整规范ID仍按原严格路径兼容；自造/空/重复/混合缺失ID不改写、不猜测配对；旧真实失败不能用新适配追认。

无新的公开字段/SQL迁移，不修改判据/方法/引用/授权或验证规则；只是模型输入生成视图与服务生成身份的明确转换。正常例无ID的一个检查→canonical criterion-1；反例显式bad-id/混合ID/缺覆盖必须unknown。契约intake v2和structured-model-output v3、索引先同步。影响G01/G06/G08→S01/S02/S08→W01/W02/W09/W14、I02/I04/I00，AC-T01/V02/E01，DEV-03/05/06/10。本轮先离线验证，不对刚完成基线中的旧Job/Attempt重试，不降低失败记录。

接续核对：DEV-ROOT1.10/EXEC-ORDER1.0和全部顶层源ID/修订一致（已逐头核对），目标/架构/验收无变化。实际HEAD仍18d023310f1c204dd569a1d09828f6eb08b88a32，未跟踪/既有差异保留。仅选择有真实自造ID证据的B05阻断，DATA-03高影响lookup另记未解决，不转后续增强。

## 差分结果后的结构修复：判据与方法逐项成对生成

新基线一次真实Intake实耗2494（2084输入+410输出），新增授权累计10266/20000、历史25607，无未知、源码未变。响应已按要求不输出机械ID，但criteria拆成6条，required_checks只1条，违反全覆盖而unknown。原响应不改、不新建同版本尝试；本轮暂不再真实调用。

实际同一逻辑项在模型视图中被拆成两个独立数组，长度和顺序只能靠Prompt保持。最小结构修复：模型专用视图仍从IntakeProposal唯一schema投影，把criteria每一项变为{statement: 原criteria字符串类型, check: 原ArtifactRequirement或null}，不暴露顶层required_checks；check内仍不输出服务器ID。适配逐项拆为原公开criteria与required_checks，完整有方法则一一覆盖、全null表示方法待定、混合有/无方法严格拒绝。不能丢弃部分方法装成全部未知，也不复制一项方法给多条判据。未知字段/顶层双轨检查/混合新旧判据均拒绝。旧字符串criteria+完整规范required_checks仍严格兼容，上一无ID完整数组也兼容；仅新模型视图成对。机械ID仍由程序按位置生成，所有方法/来源/目标有效性由原领域验证，不修改SQL/API/用户草案确认语义。

契约intake v3/structured-model-output v4先定义示例、转换、不变量；代码唯一模块tasks/intake，关联I02/I04/I00与上述G/W/AC不变。先解释器级成对正常/空方法/部分方法/显式冲突/旧格式反例，原67集合按实际影响重验；不做全仓、不扩大预算、不降低评分。真实后续评测需新冻结且继续同新增额度，不用响应修补或反复抽样来声称进步。

最终接续：上述配对结构已实现，75关联通过。纯本地新payload预留10984>新增余9734，最终版本未真实调用。最终机械身份/配对改动和测试隔离均在本仓，无权限/目标/验收或EXEC-ORDER语义变更；原实际失败/来源未更改。下步首先按STATUS核对额度与真实效果缺口，不能把已准备runner当作有足够额度/已跑基线。

## 重启接续：DATA-03缺口策略的结构定义一致性

2026-12-02，AGENTS/DEV-ROOT1.10、EXEC-ORDER1.0已完整核对，HEAD18d023310f1c204dd569a1d09828f6eb08b88a32；B05-FILES全部摘要一致，旧75关联结果复用。TARGET-MAP1.1、CONTRACT-RULES1.1、DOMAIN-TERMS1.1、ACCEPTANCE1.1无变化。用户要求按研发计划继续，既有改动保留。

选择B05/DATA-03真实high-impact lookup失败，不转I08/I10。G01/G05/G08→S01/S02/S07→W01/W02/W07/W14→I02/I00、M1；AC-T01/V02/E01，DEV-03/06/07/10，O01/O05。证据B05-LIVE-BATCH2.json的DATA-03完整响应；Gap.safe_decision运行时拒绝高影响lookup，但自动生成schema仅列独立字段枚举，未表达条件。先证明同一typed组合在schema与运行时判断不一致，再把既有条件写入Gap唯一类型的JSON Schema元数据；模型投影自然继承，不另写Prompt专用策略。高影响只能ask、assume必须低影响且可撤回并有非空假设；运行时validator不改、不自动纠正旧响应。

契约intake v4同步生成视图定义；无公开字段/数据库/状态迁移、无新授权或自动lookup。正常例low lookup可进入needs_lookup/high ask进入needs_decision；失败例high lookup/不可撤回assume在schema和运行时均拒绝。参数组合对照与公开解释会话关联验证；局部闭环尚未真实稳定，不跑全仓，不发MiniMax请求。真实额度仍新增10266/20000，余9734；MAEF只release边界不变。

本小项完成：48组合修复前23失败/25通过，最终94关联通过10.77秒；运行时规则未改、真实token零新增。证据B05-FLOW-RESULTS的重启章节。最终源快照已同步；下一项不得重跑旧评测runner或沿用旧payload摘要。

## 新授权后的第三批基线

用户授权本轮20k，必要时自主增至100k；开工、输入/评分/权限/对账/预留见B05-BATCH3-PROTOCOL。历史25607和失败不改，当前生产代码复用94关联结果；只准备透明新runner，不改生产语义，不重跑旧Job。

## 第三批后：Planner参数绑定的生成约束

第三批已完成，新耗14028、历史39635，全量用量已知。初始20k因planning预留17416+已用3041=20457自主升至40k，未增加尝试。正常Intake通过并建立Task；Planner用write_file输入source_content（缺path/content），原validate_executable_inputs正确拒绝。更正：read_file的max_chars是实际支持字段，不是该失败原因。DATA-03仍high lookup无效，反例有效failed。旧结果保留。

选B05正常原话到计划的实际阻断，G02/G03/G05/G08→S03/S04/S07→W03/W04/W07/W14，I05/I00、M1，AC-L02/V02/C02/E01。最小修复仅Planner生成schema由唯一PlanProposal及实际registry派生：StepSpec增加按真实capability/version分支，各inputs只允许实际input_model字段、真实必填字段不可缺；值仍原InputBinding，动态回执类型仍执行时验证。公共DTO、存储/执行/权限/验证不变，不修旧响应、不猜测source_content意义，不让objective代替可执行content。先schema反例再关联测试；真实新基线需另冻结，保留本轮聚合14,028消费，沿本轮可自主至100k授权，不重开新额度。

## 正常产品真实执行后：Windows写入内容保真

新规划基线已完成，本轮累计26666、历史52273，无未知；正常Intake/Plan通过，原生read/write执行ended，Review因多行引用LF不匹配实际文件CRLF而unknown，原严格检查保留。tools.write_file用write_text默认换行转换，登记SHA却按原content.encode计算，Windows上实际字节与声明内容/摘要不一致。这是实际文件I/O缺陷，不改Verifier适应它。

最小修改write_file按content的UTF8字节直接保存，保留LF/CRLF/混合原样，原权限/产物登记/回执不变，SHA与实际字节对应。不改read_file、历史文件或引用校验，不做全局换行规范化。G03/G06/G08→S05/S08→W05/W09/W14，I03/I04/I00、M1；DEV-03/05/06/07/10，AC-D05/V01/E01。先用真实临时文件复现字节/摘要不一致，再验证文件边界、网关和完整公开链路；契约tool-execution v4。真实复验另冻结，沿同本轮26666累计，当前40k限额/最终100k不重置。

本轮接续：上述两最小修复已各通过53关联检查（有重叠），固定真实报告控制passed；原自主委托方法lookup/DATA-03仍缺效果，不能称M1通过。实际31978/当前40000/最终100000，历史57585；后续沿同本轮聚合继续，不另开100k。STATUS/HANDOVER及B05-FLOW-RESULTS为接续入口。

## 持续推进：验收方法的能力语义供给

DEV-ROOT1.10/EXEC-ORDER1.0及上轮源修订未变，B05继续优先，保留全部未提交改动。BATCH5真实草案明确说“不知道采用何种文本检查/独立复核方法”，检查为null并needs_lookup；但内置semantic_review及ReviewJob已经可用，输入类型只说明“给定材料、非外部真实性”，未说明独立模型作业路径/权限前提，IndependentReview无说明易被混淆。此为语义供给不足，不将合法unknown当产品异常、不硬填方法。

G01/G03/G05/G06→S01/S04/S07/S08→W01/W04/W07/W09/W14，I02/I04/I00、M1；AC-T01/V02/E01。最小调整在唯一Criterion类型添加真实方法含义：程序检查的适用范围、semantic_review支持内置独立职责Job且需单独授权/预算，IndependentReview是未提供评审的未知占位。方法支持不等于已配置/已授权，不承诺事实正确。由类型自动生成描述进入Intake/Planner，不新增自由Prompt规则、不改字段/状态/validator/SQL、不给null自动补方法。不实现通用自动lookup或联网选型。

验证：结构schema变化只限描述，原未知草案仍needs_lookup且不能确认，原完整方法链路仍可执行；关联后冻结新代码正常/混币种基线各一次，沿本轮31978/当前40k、可自主至100k聚合，不重开额度。旧失败原样保留。

用户调整已同步：混币种暂缓，DEV-ROOT1.11/EXEC-ORDER1.1；BATCH7已完整结束47957/历史73564，正常Intake通过而Planner purpose裸字符串非法。后续仅处理正常委托，不再调用混币种，不去掉安全规则。方法说明补齐101关联通过19.63秒，实际语义结果分开记录。

## 正常规划继续：机械绑定包装交给程序

现行DEV-ROOT1.11/EXEC-ORDER1.1，混币种暂缓。BATCH7正常计划purpose裸字符串使整个提案无效；字段值并未越权，但唯一执行DTO要求LiteralInput包装。这是模型接口机械负担，不放宽公开DTO去接收混合裸值。

planning v6定义模型视图：每步literal_inputs放实际JSON值，output_inputs放StepOutputInput引用；两映射同名参数冲突拒绝，禁止与旧inputs混用。服务端仅生成LiteralInput包装，将两映射合并为原StepSpec.inputs，再严格校验字段/类型/依赖/版本/覆盖/权限。两个新字段仅私有生成视图，不进入公开DTO/存储/API，不修复旧非法混合inputs；旧完整规范DTO继续可读。新schema从PlanProposal及registry派生，必填参数须在两映射之一，未知参数拒绝，空目录不可生成计划。不改变参数含义或推断正确报告。G02/G03/G05/G08→S03/S04/S07→W03/W04/W07/W14、I05/I00，AC-L02/V02/C02/E01，DEV-03/05/06/07/10。

先复现新视图不能消费，再原服务/修复规划/完整产品链路关联；成功后自动进入仅正常样本新基线，保留本轮47957/当前60k/最终100k，混币种不运行。

关联发现并自动继续下一阻断：规划新视图检查中57通过/1失败，same_bytes修复提案被错误放行。原因repair_evidence仍按旧write_text Windows换行转换预测内容，与上一项已改UTF8原样保存不一致；不是修改测试预期。按tool-execution v4同步其精确字节预测为content.encode，原同内容拒绝门槛不变；G04/G06→W09/W10，AC-L01/V02，repair-planning v2。先保留本失败，再最小修复并验证。

## 下一独立项：规划失败原因可追溯

BATCH8截断、BATCH10映射冲突、BATCH7结构类型不符目前只显示笼统invalid planning proposal（明确截断已有response_truncated）。这些错误需要不同恢复策略，不能靠开发者手工剖析原始回复。G04/G08→S03/S06/S10→W03/W10/W13，I05/I00，AC-V02/E01；只新增固定detail分类，不保存/展示敏感异常值，不自动调用或重试，不改权限/验收。

planning v7：非法JSON→invalid_planning_json，Pydantic结构错误→invalid_planning_schema，模型投影混用/冲突→invalid_planning_input_binding；其他领域不符仍原invalid planning proposal，版本Conflict/截断/取消保留原控制优先。PlanningResult/Job原detail字段/API/SQL不新增，旧事实不回填。先反例，再Job/API关联。此为后续有界恢复的事实准备，不声称已实现自动纠错循环。真实额度仍本轮72654/100000，历史98261，无在途。

本阶段证据已回填：planning v7/repair-planning v2/verification-requirements v3，最终45关联通过；MiniMax真实本轮72654、历史98261、无在途。工作台active，用户要求混币种暂缓已纳入DEV-ROOT1.11/EXEC-ORDER1.1。下一实际任务为PlanningJob/Intake失败后的持久有界恢复核对；当前不宣称纠错循环或M1已实现，不重跑旧脚本。

## 持续目标接续：规划发布的原子完成

上一轮为progress（完成模型绑定转换/恢复字节守卫/固定诊断及关联证据）；本轮从DEV-ROOT1.11/EXEC-ORDER1.1、B05正常委托继续，混币种暂缓。现状PlanningJob先领取dispatch_claimed，propose_plan在TaskStore.create_plan提交Plan/幂等后才由run_job另事务_finish写Job：中途进程退出会留下已保存Plan和running Job，重启不能重调用模型但也无法继续定位计划。契约planning-jobs v2明确记载此窗口；这阻断G04/G08实际重启接续，非横向扩建。

G04/G08→S02/S03/S06/S10→W02/W03/W08/W10/W13，I05/I06/I00、M1；R05、DEV-03/05/06/09/10，AC-R01/R03/M01/E01。最小方案在原create_plan事务内完成Plan、planning Job proposed、事件及幂等记录；复用同一事务finish函数，不新增后台线程或多次模型派发。原run_job末尾_finish对同一已发布计划幂等返回；取消/版本/权限/租户/未知结果仍原规则。只有dispatch_claimed且running的匹配Job可发布，发布不执行工具、不授予验证通过。非Job直接计划兼容；旧running未知不得自动重调模型，历史旧跨事务窗口另记录不虚构恢复。

契约planning-jobs v3，内部_finish_in_transaction，公开字段/SQL不变。先用真实临时Store在Plan提交后模拟进程退出，再跨新Store/公开SDK读取Job确认已终态且零第二调用；事务内故障必须全部回滚，取消/修改目标/并发/修复循环关联不回归。先失败后最小实施，再关联，真实token不新增。当前全仓门槛仍未到，不部署、不改MAEF。

规划发布原子性增量已完成，最终29关联通过68.88秒；真实子进程和事务回滚证据详B05-FLOW-RESULTS。旧已提交窗口对账尚未实现，真实模型用量不变；下次接续不得重复全部回归或新开100k。

## 下一项：旧跨事务窗口的已提交事实对账

接续核对DEV-ROOT1.11/EXEC-ORDER1.1、全部B05-FILES摘要一致，上一轮atomic publication为progress。混币种暂缓；选B05正常委托重启兼容，不扩建I08/I10。现有旧版本可有dispatch_claimed/running Job、原planning:<job_id>计划幂等记录和已保存Plan；单纯重放POST返回票据，Job仍不能完成，用户必须手工找计划。

G04/G08→S02/S03/S06/S10→W02/W03/W08/W10/W13，I05/I06/I00、M1，DEV-03/05/06/09/10、AC-R01/R03/M01/E01。planning-jobs v4：同键POST重放与内部重复run_job只对这种Job检查原create_plan:<task_id>/planning:<job_id>幂等记录；要求request_json的Revision及规范PlanProposal与response_json/真实plans记录全部匹配，Plan Task/Revision与Job一致。可证明则仅事务完成原Job，保留Plan身份、事件幂等，不调模型/工具/预算/授权。没有证据保持原running；不扫用户数据、不批量迁移。矛盾/损坏证据固定Conflict，不能猜最近计划；取消/其他终态不覆盖。GET纯查询不写状态；POST仍需原run scope、租户与幂等请求校验，旧请求重放允许原Revision已被后续修订，恢复的是历史完成事实而非当前可执行批准。

内部reconcile_job及事务helper，服务仅在原创建请求重放路径调用，不加API字段/SQL/SDK新方法；原端点/两SDK直接受益。回滚和单次派发门禁不变。先用原实际存储路径产生旧窗口夹具，再公共SDK同请求重放，断言同plan_id/1模型调用；对缺证据/矛盾证据/取消/并发/陈旧Revision作反例。局部及关联验证，MiniMax真实零新增、无全仓。


## 2026-12-03 Terminal 接续核对

用户已恢复持续目标并要求保留昨天Terminal开发成果。HEAD仍18d0233；DEV-ROOT1.11/EXEC-ORDER1.1及全部源修订未变。实际planning_jobs.py已经实现旧窗口证据对账、create_job重放与run_job已领取分支，新增6项边界测试；旧STATUS/HANDOVER尚未同步，不能据其“未实施”重写产品。DESIGN已记录原3.13解释器失效与锁定依赖重建.venv312（3.12.14）。本次先核验已有实现，只修未完成契约/测试缺口，沿本节前述G04/G08、W08/W10/W13及planning-jobs v4，不增加功能范围或真实调用。首次19项专项得到18通过/1失败8.87秒，失败是新增测试误用ApcoreClient.post不存在的方法，改用TestClient真实HTTP请求检验409。继续核验损坏/矛盾完整证据、租户边界及事务重放竞争；无全仓。

已有实现36关联通过30.54秒后，补充request/response/plans三处条件true被替为1的反例，3项全部失败1.62秒：Python对象等值把不同JSON类型合并，违背v4完整证据匹配。最小修复对规范JSON进行保留类型比较，同时核对plans表归属列；补齐已定义reconcile_job内部入口和事务内重放分支。契约v4仍为本开发包尚未交付定义，补明确类型判例，不变更公开语义/授权/版本清单。


## 下一阻断：修复周期消费旧窗口对账

旧窗口恢复92关联已通过。继续同B05/G04/G08→S03/S06→W08/W10，I06/M1必要恢复；非新增周期功能。实际repair.py planning分支只在running且未claimed时run_job，故已claimed且Plan已提交的历史Job仍永久planning_result_pending，正常POST可恢复却worker不能自行接续。先用原failed_case及修复Plan实际存储模拟旧窗口，再advance_cycle应零第二模型到executing并完成实际产物复验。最小调用原reconcile_job处理已claimed running；无证据仍pending，损坏不派发、取消/版本/原授权/轮次不变。契约planning-jobs v4已有内部对账，repair-cycles补同语义消费者说明；不新API/表、无真实调用。


## 下一开发段：已知无效提案的有界恢复（实施前设计）

目标与现状：DEV-ROOT1.11/EXEC-ORDER1.1保持，B05正常RESEARCH-01/02的真实BATCH7/10已完整响应却绑定错误，BATCH11已完整响应却检查包装缺失；目前Job/Attempt将其unknown终结，未持久保留可供下一尝试核对的类型化失败原因/响应与有效输入身份。修复周期仅针对已生成产物的failed检查，不能代替尚未生成合法计划的恢复。本段G01/G02/G04/G05/G08→S01/S03/S06/S07→W01/W03/W07/W08/W10/W14、I02/I05/I06、M1，DEV-02/03/05/06/07/09/10、AC-L01/R01/R03/C02/V02/E01。先规划链路，Intake按同一状态协议随后接入，不把两处写成独立重试器。

必须采用的边界：

1. 区分“收到完整响应且确定结构无效”和“未知是否发出/调用结果未知/截断/结算失败/权限或目标变化”；只有前者有纠正资格。不能把unknown状态统一重试，也不能由模型置信度或lease超时判定未调用。原模型/工具未知暂停、严格解析、全部业务校验与原任务预算保留。
2. 独立记录每次ProposalAttempt：服务器ID、所属Job/Session、序号、输入Revision/来源/能力版本与payload摘要、派发领取、实际响应/摘要、计量状态、类型化诊断、终态及时间；仅本租户领域事务写入。原始响应与材料同敏感等级，不能进入普通运行日志；诊断不得携带凭据、任意输入值或完整异常文本。新Job或换模型不能清零原任务账本。
3. 派发领取与尝试归属同事务，响应先持久后判定；重启可重验已保存响应，不重发原调用。响应尚未落库的claimed尝试保持未知。尝试结果与下一尝试的预备同事务；第二次派发仍单独原子领取。完成计划继续复用已验证的Plan/Job/事件/幂等原子发布，不新增第二套计划发布器。
4. 纠正输入重建原有效委托/实际能力schema，明确附前次实际响应和可核对诊断作为不可信数据；模型无工具，不能改原验收、授权或假冒人回答。纠正后仍走完整公开DTO/图/能力输入/版本检查，不能直接修剪旧JSON或补猜业务字段。无实质修正或再次无效即终止；重复同响应摘要也消费已发生尝试，不虚构进展。
5. 本增量最多一次纠正（总模型派发最多两次），不实现开放式递归。原公开单次规划请求/旧Job兼容，不静默把原“一次”调用授权扩成两次；须在具体请求契约定义清晰的有界选择及冻结上限，旧请求指纹保持，旧Job缺字段按单次处理。该选择不是新增逐步审批，实际每次仍需要原有效preauth和总预算准入。拟在契约卡与类型完成后落实，不能先改循环后补定义。
6. 先离线证明：首个完整非法→一次纠正合法→原授权实际文件→原预定检查/交付；两次非法/相同输出/额度不足/撤销/停止/改口拒绝继续；在每个领取/响应/判定/发布窗口退出并重启，派发次数、预算归属、旧失败记录不丢。并发接续只派发一次；旧请求/Job保留原一次语义。工程通过后如真实测量，另冻新协议，至多一次纠正，与旧BATCH7–11分开，沿72654/100000聚合且先测足够预留；不得靠随机重复旧脚本求通过。

当前状态：本节为已认可总体有界恢复方向内的实现设计，尚无该ProposalAttempt新契约/类型/代码，不能报告纠错已实现或把旧模型失败改通过。开发次序为实体/请求/持久状态与兼容契约→可失败的离线纵向/中断用例→最小控制器→关联检查→真实评测必要性判断。不实施模型自由补救、通用协作/知识扩建或DATA-03。

下一段定义卡已细化为docs/contracts/planning-proposal-recovery.md v0（草案，未实现、不登记为已生效公开API）；冻结none/one_correction兼容选择、ProposalAttempt状态/敏感字段、原子发布关联、每个崩溃窗口与零重复调用验收。先按该卡审查最小接口缝隙，完整类型/用例/控制器接通后再将其升为现行契约。

实施缝隙核对：当前planner.propose_plan在一个函数内做模型派发与收到正文后的解析/接纳，重启若只复用整个函数就会重复模型调用。先将原响应接纳块提取为内部_admit_planning_response，输入原Store/Task/Revision、实际raw、registry/evidence和原current_revision复核，返回原PlanningResult；本步不改变任何公开字段、次数、错误类别、SQL或发布事务。此为后续received正文零模型恢复的必要边界，尚不引入ProposalAttempt或自动纠正。适用既有planning v7/planning-jobs v4；保持模型调用唯一入口和原计划完整校验，先用现有关联测试确认行为等价，不为此运行真实模型。

本轮接续：上一目标回合为progress（旧窗口/修复恢复及接纳边界均已落盘验证）；本轮源修订与快照未变，无在途。按恢复草案先增加完整HTTP→两次有界模型→同计划执行→实际CSV原判据→交付反例用例，保留原失败交付与同Task预算。拟只为显式one_correction新增记录和推进，none不变；先完整闭环后再补崩溃/并发/旧请求边界，代码未成前不发布字段或宣称功能可用。

有界纠错实施中：完整公开路径先422失败1.73秒；ProposalAttempt/显式策略/同事务发布接通后1通过3.36秒。随后15项边界/真实子进程验证通过39.81秒，尚非完整包放行。补计量证据与正文摘要断言复现1失败2.12秒（曾用JSON字符串序列化摘要而非正文UTF8 SHA）；修正实际正文摘要与计量类型，并冻结非密钥模型配置到上下文指纹。诊断首版明确只给稳定类别/代码，不假称字段定位；不返回私有正文。为UI重启接续新增advancePlanningJob（run scope，仅已选one_correction），none拒绝、GET仍纯查。公开契约升planning-jobs v5/规划提案恢复v1，索引及两SDK/JS/工作台同增量更新；根版本/EXEC-ORDER不变。后续须完成关联、故障/配置变更/错误隐私核验及最新快照。

最终边界核对：88关联通过111.02秒后，增加尝试记录完全不可解析反例，1失败3.40秒（SQL json_extract在类型解析前抛503而非已定义409）。改按最多两条确定Attempt ID主键读取，再由唯一类型校验并固定Conflict脱敏；同步核对记录ID/Job/Task归属，避免扫描全库JSON。发布写入禁止ID跨kind/Task冲突；schema_version拒绝bool冒充1。其余功能/次数不变，补修后只做必要关联，不再扩展场景。

真实预检结果已落B05-PROPOSAL-RECOVERY-PREFLIGHT：首次26225、极短非法正文纠正示例26565、示例和52790，余27346，零网络/零实际token。不会为局部抽样花掉余量，完整纠错真实评测的新额度/协议记录待决定；不影响Intake已知非法响应恢复的独立离线开发。新controller冻结ModelSpec，旧逐phase改变资源的runner不可直接复用。源目标/执行顺序仍DEV-ROOT1.11/EXEC-ORDER1.1。


## 需求理解恢复接续：公共内核与两个领域适配

上一目标回合为progress：有界规划纠错54最终检查及零网络预算预检落盘。DEV-ROOT1.11/EXEC-ORDER1.1、其余顶层源修订和现行源码快照均沿用，B05正常RESEARCH-01/02，BATCH11非法检查包装使Intake停unknown且不能保留响应纠正，仍阻断G01/G04；混币种不推进。原intake_sessions.py已有Session/Attempt、一次派发、原预算身份和草案原子发布，不能复制规划270行循环另造一个内核。

选择复用同一有限状态驱动，规划/Intake只保留实际不同的输入重建与发布适配；公共实体不得把Intake伪装为已有TaskRevision。具体定义proposal-recovery-runtime v0，schema1规划记录兼容、schema2 owner_kind/owner_id/input_version与plan_id/draft_id清楚区分，旧none请求指纹/JSON不变。公共控制器read/context/claim/finish/admit/model/legacy职责已先界定；不建插件系统或全流程框架。新Intake字段显式one_correction最多两次，旧execute同义接续，有效needs_decision/lookup不纠正、不代答人。

G01/G02/G04/G05/G08→S01/S03/S06/S07/S02→W01/W03/W07/W08/W10，I02/I05/I06/M1；DEV-02/03/05/06/07/09/10、AC-T01/L01/R01/R03/C02/V02/E01。先提取Intake已收到正文的独立接纳函数，运行原解释关联保持行为；再迁移规划为公共内核、验证schema1窗口与原专项，最后接Intake完整公开闭环和故障矩阵。仅离线临时数据，不花MiniMax额度，不新增真实评测额度、不跑全仓、不改MAEF、不覆盖Terminal改动。

公共内核迁移原规划54专项通过69.92秒；Intake新两类闭环先2失败（缺策略字段），接通后91通过/1失败24.34秒，剩余仅研究用例仍硬编码3次模型而实际为新增纠正后的4次，改按策略计数。进一步加入确认后历史输入版本核对，1失败1.84秒：Adapter曾用当前Session.version导致历史响应归属漂移。补IntakeAttempt.source_session_version在创建时冻结、none省略字段；历史读取用原版本，当前Session变更仍阻止新调用，不伪造TaskRevision。旧schema1规划状态转换实际发生时才升级schema2，纯读/未知claimed不改写。

本段已完成共用内核和两个领域适配，46关联79.43秒、41故障/全链路关联91.68秒、最后20理解专项/文档11.50秒均通过（重叠不累加）；契约公共内核v1/规划恢复v2/planning-jobs v6/intake-sessions v2与索引同步。所有运行终态，无真实调用/全仓/部署。细节与失败/修复先后见B05-FLOW-RESULTS，下一按STATUS核对粗诊断缺口，B05-FILES为本次当前代码身份。


## 有限字段诊断：BATCH10/11的实际结构失败反馈

上一回合progress为公共内核/Intake恢复41关联及最后20检查通过；源码/版本按现行STATUS，DEV-ROOT1.11/EXEC-ORDER1.1不变、无在途。继续B05正常委托，原BATCH10绑定同名冲突、BATCH11 check缺path/criterion目前只有粗category/code，不能定位可修复字段。本段G01/G02/G04/G05/G08→S01/S03/S06/S07→W01/W03/W07/W08/W10，I02/I05/I06/M1；DEV-03/05/06/07/09/10、AC-L01/V02/C02/E01。不放宽校验、不根据异常文本补业务值、不改变人的问题或max2派发。

定义先行：proposal-diagnostics v0；ProposalIssue/ProposalDiagnostic仍唯一类型在公共内核，最多8项/16段，位置名由领域与能力生成schema白名单过滤；不存异常message/input/ctx。Adapter在原接纳失败后用原解码器读取结构化错误，给当前模型视图定位；旧粗诊断默认空，旧ready输入不重构。先失败输入真正到达第二次调用并检查字段反馈，再关联；无真实Token、全仓/部署/MAEF修改。

字段反馈段已完成：2先失败→2通过，46关联91.59秒、类型补齐后16专项10.10秒、最后14字段/文档2.32秒通过；公共内核v2、诊断v1及相关契约/索引同步，SourceHash更新。原真正模型质量未测，仍72654/100000无新增。后续只在新冻结协议/每请求预算检查下考虑一次Intake-only实证，不将其当完整规划/交付成功，不重启旧Job或脚本。

最终版本字段核对发现：Pydantic Literal[1,2]先把True规范化为int1，旧after型别检查不能履行“拒绝bool冒充版本”的记录承诺。当前环境TypeAdapter实测确认，公开advance损坏记录反例1失败2.56秒（HTTP200且继续）。将严格int检查放到before兼容转换之前；合法schema1/2不变，损坏记录固定409不派发。此为本段已声明实体定义的必要纠偏，不新增功能/次数/预算。


## BATCH12开工：固定Intake局部真实证据

接续已完整复核DEV-ROOT1.11/EXEC-ORDER1.1及TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1和TECH-CONSTRAINTS1.2受影响约束；HEAD18d0233，保留Terminal及全部既有差异。上段43项为已终态，不重复恢复/全仓。选B05原RESEARCH-02/BATCH11确定非法检查包装证据，对应G01/G04/G05/G08→S01/S06/S07→W01/W07/W08/W10/W14、I02/I06/M1，AC-L01/C02/R01/E01、O01/O04；不转后续增强。

本次只完善并验证scripts/evaluate_m1_batch12.py评测驱动，协议B05-INTAKE-RECOVERY-PROTOCOL；不改产品契约/原材料或验收。先用离线反例证明额度/未知拒绝、实际序列化一致和用量对账，再冻结源身份并零网络预检。用户已允许同一累计额度至100000，沿72654已花/27346剩余，不新增预算、不变模型、不通过随机重抽求通过；预检与逐次保守准入通过才运行一次新基线，最多两次派发。合法问题即保存停止，未确认草案/无业务执行；运行不构成M1完整链路验收，语义与独立审核仍待。

评测记录区分已知实际/未知预留/HTTP与账本对账，不把本地异常当零用量；冻结源码、锁文件、配置和评测协议，只归档明确源文件、不复制凭据。正常例：一次invalid后第二次admitted；边界例：第二次预留不足或未知即不派发。无全仓/部署/MAEF源码或发行物改动。


## 用户实时调整：评测总额500k

2026-12-03用户明确“额度不够，还可以加，可以允许到500000 token”。从下一新协议起现行本批累计天花板500000，已用75975/余424025，历史另加25607=101582；原100k是旧批协议验证基线，不能回写BATCH12制造新授权。此调整解决下一规划资源不足的潜在预算依赖，不改变EXEC-ORDER1.1、任务范围/验收/混币种暂缓/权限/人的决定；不启动无目的抽样、不要求花完额度。优先核实已完成真实草案的跨进程接续与规划资源，再设计一个真实规划有界恢复固定控制协议。用户试切Desktop模型，进度落盘供任意Agent按入口接续，不要求用户重复上下文。

## 联合检查开工：真实草案跨进程接续与下一规划零网络测量

接续核对：DEV-ROOT1.11/EXEC-ORDER1.1（2026-12-02登记），TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2修订未变；HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，Terminal及全部既有未提交差异保留未动。本轮只补完STATUS当前区挂起的联合检查，不复跑旧BATCH、不发真实请求、不改预算、不动MAEF发行包。

阻断与归属：STATUS当前区记录“初次检查已完成相同Attempt/Draft/预算和零模型调用断言，但后续误读IntakeSession.status导致本地AttributeError，尚未形成正式结果”。对应G01/G04/G05/G08→S01/S06/S07→W01/W07/W08/W10/W14，I02/I06/M1；DEV-03/06/07/09/10，AC-L01/C02/R01/E01，O01/O04。不转后续增强（I08/I10），混币种仍暂缓。

用户行为变化：正常例——一个已真实采纳的Intake草案，在全新进程重新打开持久账本后仍定位到同一Session/Attempt/Draft与同一预算身份，进入下一阶段时不再重复派发模型；失败例——若接续会再次派发模型、改变草案内容、改变预算账本或让草案归属漂移，检查必须失败并如实记录，不得记为通过。

契约与不变量：IntakeSession的确认字段是confirmed_task_id，模型上不存在status（上一轮误读点，本轮以反例固定）；IntakeAttempt.status/draft_id；草案确认的幂等键client_request_id与“一次草案只建一个Task”；预算身份task_id必须等于session.reserved_task_id。DEV-03（实际证据）、DEV-05（幂等与修订）、DEV-06（缺省不冒充事实）、DEV-09（状态可恢复）。

现状证据：B05-LIVE-BATCH12.json（admitted=true、usage_known=true、actual_new_tokens=3321、new_total_tokens=75975、correction_effect=not_needed），runtime_root=C:\Users\<user>\Documents\Codex\oneagent-eval\batch12-1a69d16772ed4afe8ad32859c1149ffb仍存在，含task_runtime.sqlite与task_budget.json；账本内intake_sessions/intake_attempts/intake_drafts各1行，session.confirmed_task_id=null、attempt.status=recorded、draft_id=92a877fec54647c5adf64272152da53f。

实施范围（冻结源只读，工作区隔离副本）：
1. 把BATCH12的runtime复制到工作区隔离副本，原目录只做摘要前后核对，不写入、不改写。
2. 全新子进程打开副本AP_HOME：读Session/Attempt/Draft；以model_factory拦截证明恢复不派发模型；恢复前后比对Attempt、Draft、提案尝试、事件与预算账本均不变。
3. 在副本内确认草案生成Task，同一client_request_id重复确认验证幂等；session.confirmed_task_id与version随之更新。
4. 零网络测量下一规划：_planning_payload + ChatOpenAI MockTransport实测真实序列化字节，按输入上界+输出cap算预留，与现行授权余量424025及BATCH12原账本余量分别比较。
5. 产出docs/eval/one-agent-upgrade/M1/B05-CROSSPROCESS-RESUMPTION.json；真实调用新增0，质量分/人工接受/独立审核保持null与not_performed。

验收：检查脚本自身回归通过；正式证据显示provider_requests=0、actual_new_tokens=0、草案与预算未变、字段误读反例成立；文档检查器通过。只跑局部与关联验证，不跑全仓。

不在本包内：真实规划/执行/Review派发、新的真实基线协议、独立人工审核、后续增强。

## 联合检查完成记录（2026-12-03）

本节所列“联合检查开工”5项实施范围与3项验收已全部完成，产品契约未改、无真实请求、无预算变动。

实际执行：`.venv312/Scripts/python.exe scripts/check_b12_crossprocess_resumption.py`（parent阶段），环境CPython3.12.14/.venv312，HEAD18d0233。报告`docs/eval/one-agent-upgrade/M1/B05-CROSSPROCESS-RESUMPTION.json`，status=completed、child_returncode=0、14项检查全为true、provider_requests=0、actual_new_tokens=0。parent阶段拒绝覆盖既有报告，脚本按“既有结果只读”执行。

跨进程接续事实：全新子进程打开BATCH12运行态的隔离副本，定位到同一Session bb903d6c62c749bca0c97ae0dae78086（version 2，reserved_task_id dbcbbabd4348422fb272ffed7634a31e）、同一Attempt 8cbfc19c7c254698af13d63d89db25fb（status=recorded，draft_id 92a877fec54647c5adf64272152da53f，proposal_recovery=one_correction）、同一Draft（摘要8c629bcf6d681897edd18726de602c13885df7ee824c2d27632792055ab73d8e，与冻结报告一致）。恢复由model_factory拦截，model_dispatch_attempts=[]；恢复前后records/events/sessions/attempts/drafts摘要一致，task_budget.json摘要与预算快照一致。

确认与幂等：副本内确认草案生成Task，task_id等于session.reserved_task_id（dbcbbabd…），同一client_request_id重复确认仍只生成1个Task且task_id不变；session.confirmed_task_id由null更新为该值、version 2→3。字段误读反例成立：IntakeSession不含status字段，确认字段为confirmed_task_id（session_has_no_status_field与session_exposes_confirmed_task_id均true）。冻结运行态只读，摘要前后一致且本次复核再次实时重算一致。

零网络规划测量：_planning_payload + ChatOpenAI MockTransport实测wire 21253字节，输入上界21765、输出cap 5000，预留合计26765；fits_current_ceiling(余424025)=true，fits_batch12_ledger(余24025)=false。即在现行500000授权下下一规划可保守准入，在BATCH12旧账本余量下不可。测量与产品序列化一致：产品同样经structured_model绑定reasoning_split、运行态模型disable_thinking为false、输出cap 5000与协议一致。

独立复核（不写正式证据）：`work/_verify_crossprocess.py` 在真实socket被封堵的进程中复跑子阶段，14项检查、session/attempt/draft摘要、budget before/after、state_fingerprint与报告完全一致，wire_bytes同为21253；唯一差异是服务端生成的revision_id及其派生的request_digest（口径不变）。复跑在封堵socket下仍成功，证明provider_requests=0是MockTransport的结构性保证，而非依赖域名不可解析的巧合。

验证命令与结果：`.venv312/Scripts/python.exe -m pytest tests/test_check_b12_crossprocess_resumption.py -q --tb=short` → 5 passed 4.39秒 exit0；`.venv312/Scripts/python.exe scripts/check_development_docs.py` → Development document registry: PASS exit0；B05-FILES 75项摘要与当前文件全部一致（0 stale、0 missing）。

四状态：实现完成（检查脚本与其回归）、行为通过（14项断言与独立复核）、目标达成未达成（M1仍not_accepted，人工接受null、独立审核not_performed、真实理解质量未测）、独立复核仅覆盖本次离线检查本身，不是M1独立审核。真实额度未变：75975/500000，余424025，历史25607单列，无在途与未知。

下一项：按现行500000授权与“不将上限当作必须花完的目标”，先设计并冻结“真实规划有界恢复固定控制”协议，先零网络测量与逐次保守准入，再决定是否实际派发；不复跑旧BATCH、不改旧报告，混币种仍暂缓，不扩建后续增强。


## Desktop接续TUI：先对账已完成PLANNING1

现行DEV-ROOT1.11/EXEC-ORDER1.1，源目标/架构/契约修订与上次无变化，保留TUI全部未提交差异。实测PLANNING1已停止、无对应python在途；公开Job=proposed且实际Plan存在，但runner将ProposalOwner传给只接受PlanningJob的兼容_attempts，事后AttributeError导致汇总stopped。先只读原TaskStore/预算/Attempt和HTTP报告，独立补充对账报告，保留旧失败报告和冻结源码，不重启--run/不新增供应商请求。G04/G08→S02/S06/S10→W08/W14、B05/M1，DEV-05/06/09/10与AC-R01/E01。预期相同Job/Plan/Attempt/计量一致则确认业务规划事实；不将汇总程序异常当规划失败，不将proposed当质量或交付通过。无产品/API修改，无需全仓。


## 合批推进：原计划实际执行、独立核验及有界修复

用户本轮要求相关事项合批开发、同批关联验证；沿DEV-ROOT1.11第5.1节实施，不把合批当作提前全仓门槛，不修改目标/顺序/验收。EXEC-ORDER1.1当前B05正常RESEARCH-02；HEAD18d0233，TUI理解/规划均已完成，保留全部既有改动和旧报告。G02/G04/G06/G08→S03/S05/S06/S08→W03/W05/W08/W09/W10/W14，I04/I05/I06/M1；DEV-03/05/07/09/10、AC-V01/V02/L01/E01。

第一阶段以原PLANNING1实际Task/Revision/Plan的隔离副本，用既有execute_plan原生执行器和仅三次read/write批准完成读→写→读，不改变原计划/要求，不调用任何模型。记录真实字节、Action回执、运行状态及原源副本不变。原计划绑定推断不是运行结果，实际内容相同才将缺少综合报告作为确定性执行证据；独立语义Review及后续修复另按同批冻结协议定义资源与评分，不以程序相等冒充语义评审。无产品实体/接口变化，沿planning、工具/执行/验证既有契约；新脚本只有评测证据消费者职责。预期实际写出的报告若只是原材料，运行结束也不得宣布验收通过；若原生调度拒绝则先保留真实失败，不人为放宽。真实额度继续83794/500000，本阶段新增0。


2026-12-03现行流程升DEV-ROOT1.12：按用户要求，同一闭环相关项合批开发、稳定后统一关联验证，不改变EXEC-ORDER1.1或全仓门槛。当前合批为原真实计划实际执行→独立核验→有界修复。阶段证据已落：B05-PLANNING1-NATIVE-EXECUTION.json中三动作成功/run ended，但report字节等于原材料；7检查全true、原PLANNING1运行态不变、零模型/零新token。继续原预定验收B05-PLANNING1-VERIFICATION-GATE.json：未做语义Review时正确unknown，无模型调用/预算变动；这只证明不误报，不证明真实语义评审能识错。辅助检查首次误用TaskStore.get_delivery产生AttributeError，修为公开LocalClient.get_task_delivery后完成，未重跑原生动作。下一为该实际产物冻结真实Review的输入/准入与评分，再依据失败证据完成同批修复；不重做理解/规划、不手工改原计划/验收。累计83794/500000、无新增/未知；M1及独立审核仍未验收。当前批次未结束，不重复旧全仓。


真实评审开工：当前同批原生动作已成功但产物复制原材料，预定核验unknown保持；选B05原RESEARCH-02失败控制，不重复理解/规划。按B05-REAL-REVIEW1-PROTOCOL冻结一次真实独立评审，原Task预算继承、实际字节/原判据/引用校验、仅模型max1批准；模板准备使用合成端点的Job不执行，真实试验在新副本workspace独立归属。受影响契约semantic-review v4既有行为，不改实体/接口/验收；合批后续修复须依据实际结果另补具体定义。原100k/500k历史、所有TUI差异保留，无部署/全仓/MAEF改动。

2026-12-03本批真实评审准备已冻结：B05-REAL-REVIEW1-PROTOCOL.md、evaluate_m1_real_review1.py、B05-REAL-REVIEW1-PREFLIGHT.json。首版尝试搬迁已执行工作区在调用前被project_workspace_changed拒绝，修为从PLANNING1未执行运行态副本忠实执行同Plan，新Run正式绑定合成workspace；产物字节与原报告一致。预检dry=True仅准备，不调用模型；真实dry=False另建Job，原预检/旧Job均保留。零网络实测7146字节、预留25000、固定输入20000/输出5000，准入通过，原Task预算不清账。执行--run被自动审批在进程启动前拒绝，要求明确批准将具体本地评测原话/约束/五项rubric/report/options发送到MiniMax；B05-LIVE-REVIEW1.json不存在、实际新增0。审批细节B05-REAL-REVIEW1-APPROVAL.json；累计仍83794/500000，无在途。不得改命令或绕过拒绝，不重跑预检；批准后先核对源指纹再执行同一--run一次。当前依赖该判定的修复未开工，不凭静态风险提前编造评审失败；M1仍未验收。

2026-12-03后续修复准备完成B05-REPAIR1-PREFLIGHT.json：唯一Cycle d63eb73d…=active、attempts0、同Task/Revision/真实failed Delivery，失败理由完整进入原规划payload，wire29305字节，固定输入53000/输出5000（预留58000）可在余413117内准入，新增0。继承工具grant3/3已用完，不能静默扩权。尝试创建并运行真实修复驱动的整个命令被自动审批在启动前拒绝（新增披露失败Delivery/原计划/能力schema未列入此前评审批准），因此该命令内脚本/协议未声称已创建，也没有真实修复请求/新Job/产物。本次要求一次批准明确A/B后续修复与复验所需完整数据类别，最多新增2次模型调用（一修复规划、一修复后独立评审），同官方目的地/模型/500k总额，具体B05-REPAIR1-APPROVAL.json。已批准的一次Review1事实不受影响，当前86883/500000、无在途/未知；用户批准后接续原Cycle，不新建重置。


用户已明确批准B05-REPAIR1-APPROVAL的合并修复/复验，按B05-REPAIR-PAIR-PROTOCOL推进同Cycle原失败证据链，不重新索取已批数据范围。先一次真实规划，后原生实际修改及一次原判据复验；原工具额度耗尽只通过新显式受限批准/公开恢复入口解决，不改原grant/运行状态。两次总模型上限及原Task预算贯穿，不以模型自报判定成功。


## 实际修复失败后的必要工程补强：单次修复响应持久证据

本次已批准的一次修复调用为10229 token，累计97112/500000；Job invalid planning proposal、Cycle needs_decision/planning_unavailable，无修复产物，不能消耗第二次调用复验旧报告。原RepairCycle创建none策略Job，仍走旧propose_plan单次路径；该路径未持久保存收到的响应，导致无法对这次真实拒绝做精确字段诊断（新共享恢复内核只覆盖one_correction）。旧HTTPusage/失败事实保留，不伪造/重新抽样补回旧正文。

本增量G04/G08/G02→S03/S06/S02→W03/W08/W10/W14，B05/M1，DEV-05/06/09/10、AC-L01/R01/E01。范围严格为今后带repair_delivery_id的none规划Job：复用唯一ProposalAttempt及共享驱动保存一次响应、计量/指纹与诊断，最多一次，不暗增纠正权限。普通none规划/Intake仍旧路径，旧修复已claimed且无Attempt仍原对账，终态unknown不重开。收到响应后的跨进程接续只复验私有正文，不重调模型；成功Job/Plan/Attempt原子发布；默认字段/公开advance none409/API形状保持。不创建第二套响应表/预算/重试器。

拟契约增量：公共内核允许planning+none最多1条尝试；第二条记录对none视为矛盾；第一次invalid保留诊断并按原code终结，不生成纠正消息。planning_jobs.run_job对修复none启用该分支，reconcile_job仅在确实有持久Attempt时复验，旧无记录不重派；admitted事务只在已有日志时标记，旧提交窗口兼容。先加入单次非法响应持久/零第二调用和合法发布、已保存received恢复反例，再同批关联修复/公共内核验证。仅离线本地开发，不追加真实调用或改变旧失败结果；最后同步具体契约/索引版本与接续。

2026-12-03合并审批已落实为一次修复规划（B05-LIVE-REPAIR1.json）：10229 token，本批97112/500000，余402888，历史122719；HTTP与Task账本一致、源指纹运行时未变，无在途/未知。Job1e2b249d…=unknown/invalid planning proposal，原Cycle d63eb73d…=needs_decision/planning_unavailable，原failed产物不变，无派生修复Run/新报告，故未调用“修复后复验”，不花第二次调用复验旧报告。批准的本轮修复尝试不重跑、不新建周期规避次数。

工程补强进行中：真实none修复路径没有ProposalAttempt，原正文未持久，无法精确回溯真实拒绝原因，不伪造旧正文/归因。今后修复none复用公共内核记录一次正文/计量/诊断，仍仅一次；普通none规划/Intake不变，旧无记录对账兼容，one_correction及公开advance规则保持。新两项反例先2失败，首轮58关联为53通过/5失败285.83秒，已据失败修正：显式单次内部入口避免扩大旧bounded入口；原已提交计划优先对账；两个合成模型补明确apcore_offline标记而非伪造真实用量；旧修复none“无私有Attempt”断言按新契约改为单条、不改旧公开字段/调用数。当前定向会话63939尚运行，不能声称最终通过。公共内核v3/规划恢复v4/规划作业v8/修复周期v5及索引已同步，未全仓、无额外真实模型。

单次记录补强的稳定批次验证：96关联结果94通过/2失败438.94秒，失败均为测试自定义合成模型未标apcore_offline，按明确离线证据补标记，没有为真实缺计量返回默认known。另补对账ready反例先1失败13.37秒，证明reconcile曾可能开始首次调用；已收紧为仅received可进入无模型复验，ready/claimed等只返回对账状态，不发模型。当前最终增量集36862（single/repair_resume/verification_resume/legacy committed/docs）运行中，源冻结，未重复全仓/真实样本；旧94项只归该时点，最终增量后再记录当前证据。

2026-12-03本批单次修复响应持久补强已完成：最终增量31 passed253.78秒/exit0（36862终态），命令覆盖single_repair_proposal_journal、repair_resume、repair_verification_resume、已提交旧窗口专项、development_docs。前一稳定关联集96项为94通过/2失败438.94秒；两失败均在后续31中以明确离线模型证据修复并通过，不累加测试数、不把94归给最终增量。更早58集53通过/5失败、8定向通过和ready反例1先失败均保留历史。

现行实现：仅未来repair_delivery_id非空的none Job新增一次ProposalAttempt，共用内核/唯一类型，私有正文/计量/摘要/诊断先存再接纳，单次非法即止、无第二调用。独立run_single_repair_job显式单次入口；旧bounded入口仍要求one_correction。reconcile先恢复已提交Plan，再只复验已保存received，不派发ready/claimed；旧无日志仍原对账。Plan/Job/Attempt原子发布，旧unknown终态不重开。普通none/Intake、公开字段/默认省略/advance none409不变，真正缺计量不冒充known。相关四契约及索引现v3/v4/v8/v5，B05-FILES更新最终源码身份；DEV-ROOT1.12/EXEC-ORDER1.1无语义新增（根日期纠正为12-03）。

当前真实仍97112/500000、余402888、历史122719，无模型/测试在途，无全仓/提交/部署/MAEF改动，M1及独立人工审核未验收。已批准的本轮一次修复规划已失败，故复验未运行；旧响应无法补回，当前新代码只保障后续留证，不声称已改善真实规划质量。下一真实动作需用户批准一轮新的、明确人工发起的修复规划及修复后复验（各最多一次）；原Cycle保持needs_decision，不能重开/重置轮次或刷旧Job。新人工规划仍绑定原Task/Revision/failed Delivery、同预算和数据披露范围，经既有公开规划接口另记明确决定；在批准前不派发。


## 2026-12-03 下一批以完整M1收口为目标

用户明确要求“按下一批完成M1为目标执行”，并批准准备及配置独立本地测试隔离环境；安装组件/下载镜像在此范围，重启或系统提权另报具体步骤。当前读取DEV-ROOT1.12、EXEC-ORDER1.1及全部现行目标/设计/术语/定义/验收源文件，HEAD18d0233，既有未提交差异保留。选择B02/B04/B05；DATA-03混币种暂缓和RESEARCH-04/M4后续身份不变。

最小业务闭环和退出清单：代码CODE-01/02/03真实受限测试及视觉/边界错误证据；数据DATA-01/02实际程序结果与独立重算；研究RESEARCH-01/02真实理解、有效报告及原判据独立评审，RESEARCH-03反例；共同授权/停止/版本/重启/交付事实可追溯。既有READINESS5项离线控制不是完整M1通过。工程/目标效果/独立审核/人的接受仍分开。未达到退出条件不改标已完成，不借目标缩小验收。

G01/G02/G04/G05/G06/G08→S01/S03/S05/S06/S07/S08/S10→W01/W03/W05/W07/W08/W09/W10/W13/W14→I02-I06、M1。本批相关修复稳定后统一关联验证；闭环未稳不触发全仓。必要独立评审最终提交，不冒充已发生。

已证实研究阻断：原计划三个确定性工具原样复制来源，最终缺推荐；真实评审failed。旧repair1非法响应未存，不能精确归因。先核对生成契约与运行约束的一致性：运行要求修复failed产物的静态字面path/content，而原模型视图仍允许动态引用；原schema也未绑定本次验收/失败身份。对已证实契约缺口做离线反例、最小投影及语义说明，禁止事后改旧响应或降低检查。

真实调用范围：本次用户继续执行M1，沿原500000累计97112（余402888），同官方MiniMax、已批合成材料类别；新人工修复规划绑定原Task/Revision/failed Delivery，仅一次，随后仅有新产物才独立复验一次。旧Cycle保持needs_decision，旧Job/失败/轮次不重开不清零；本新决定单独记录，不能将未用复验转为第二次Planner。若环境自动审核另有拒绝，停止该动作并继续无依赖工作。

契约变更计划：planning模型输入视图按当前Revision/RepairEvidence派生本次有效ID和修复静态写输入限制，沿唯一Pydantic类型，不改公开Plan/API/schema11。说明直接工具objective不生成内容、output_inputs只原样传值、末尾read不等于独立核验。成功例：修复字面内容形成新版本，经原rubric复验；失败例：错失败ID/动态修复写/单纯复制报告仍不得误报通过。预算/授权/证据版本门禁保持。
