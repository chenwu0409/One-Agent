# 规划与串行编排契约 v15（含只读能力失败的参数纠正）

PlanProposal.repair新增可空RepairBasis，业务与兼容要求见[修复规划](repair-planning.md)。普通旧计划默认null，并从旧幂等请求形状省略；修复计划在存储领域入口也核对真实失败、产物版本和实际内容变化，不能仅靠Prompt。已完成请求先重放，再做新请求的产物IO，后续产物修复不破坏旧响应重试。新增字段不表示跨计划危险动作去重或自动修复循环已完成。

StepSpec.inputs是参数名→绑定的映射，缺省空映射兼容已有结构计划，不代表参数满足执行条件。LiteralInput(kind=literal,value=任意有限JSON值)；StepOutputInput(kind=step_output,step_id,pointer=路径段元组，缺省空即完整输出)，路径字符串访问对象键，非负整数访问数组下标，不允许bool冒充下标。引用必须属于依赖祖先；缺失/失败输出不提供值。resolve_inputs(step,outputs,registry)由编排器提供成功回执输出，仅允许已注册版本，按实际输入模型校验必填字段/类型/未知字段后返回JSON参数；失败ValueError，无默认猜测、无工具调用。输出绑定不授予权限，任何真实调用仍经过Action网关。当前串行运行已持久化步骤和回执，尚未实现共享资源并行调度。

运行绑定：Run.plan_id可空（旧记录缺省null）；CreateRunRequest新增同名可空字段。null仍使用legacy-v1；非空只允许plan-v1。create_run同事务校验计划存在、同Task且同当前Revision，将不可变plan_id写入Run和幂等请求。旧幂等键payload在null时保持兼容。不存在404，跨任务/旧版本/执行器冲突409；不会静默交给LegacyExecutor忽略计划。排队不代表已执行或已授权。

串行执行：execute_plan接收Run、owner、lease秒、可信project workspace与preauth_id，能力目录由服务端创建。复核计划版本和能力，领取Run租约；每步先heartbeat，再解析/校验输入，经过原Action授权/预算网关；operation_key固定plan:<plan_id>:<step_id>，跨Run不得重复派发；跨不同plan_id的动作映射仍未实现，不能宣称跨重规划危险效果已去重。读取实际回执并按能力output_schema验证，才允许后置步骤消费。首版仅本地文件工具，按就绪顺序串行，不调用模型。条件事实仅从成功步骤生成<step_id>.succeeded=True及标量<step_id>.output；未知条件阻塞，不接受客户端自报审批事实。明确false跳过仍不等于要求已满足：每个验收ID必须有成功执行步骤覆盖才能ended；ended仍需独立交付检查。失败/未知/无可执行步骤进入recovering，缺授权进入waiting_decision。I06已加入StepAttempt、RunProblem和安全恢复，详见recovery.md；未知结果不自动重发。临时workspace作用域用ContextVar，仅在调用上下文生效，finally恢复，避免并发任务混用根目录。dry沿用“替代模型”含义，本执行器无模型，但仍可能产生已授权本地文件写入。

方案比较与模型提案：PlanProposal新增options（缺省空兼容旧候选）、selected_option_id（缺省null）。SolutionOption含id、approach、assumptions、risks、required_permissions、verification_method、fallback、estimated_cost_cny（可空，明确为估计非账单）；成本区间lower/upper均有限非负、upper≥lower。非空options要求唯一ID和有效选择，选择理由仍是rationale；空options要求选择null。简单任务允许一个方案，不强制编造第二条路径。计划绑定保留全部比较内容。

propose_plan(store,task_id,expected_revision_id,model,model_key,preauth_id,...)是内部模型接口，输入重建当前Revision和真实能力schema，不接收模型完成/批准状态。所有模型调用用同一授权包装和modelcall停止/预算入口，派发前及持久化时复核Revision；严格解析唯一PlanProposal schema，执行前检查图/能力/覆盖，无效输出返回PlanningResult(status=unknown,plan=null,detail=类别)，不生成“默认成功”计划。有效结果以新plan_id保存并返回status=proposed，不创建Run。选项是模型推断，尚未由独立评审证明最优；文字硬约束和估计成本不代表程序已验证。公共入口由[规划作业](planning-jobs.md)封装，同一作业仅领取一次模型派发权，取消与当前任务版本在计划事务中再次检查。函数本身不自动重试，调用方不得因失败盲目重发。开发验证只用离线替身，真实方案质量仍未评测。

G02/G03/G04→S03/S05→W03/W06→I05。Planner提出方案，Store校验并保存，plan-v1执行器通过现有控制网关串行消费；创建计划或排队均不自动执行。结构检查和模型提案不等于方案质量已通过评审。

StepSpec：id、objective、capability、capability_version（缺省v1）、depends_on、condition可空、acceptance_ids非空。Condition只表达fact与equals常量比较，不执行模型代码。PlanProposal由模型或可信调用方提出；validate_plan(proposal,revision,available_capabilities)按id@version校验唯一ID、已知依赖、无环、可用能力、无多余／遗漏验收ID，然后服务生成plan_id并绑定task/revision。不能以合法结构代替方案优劣判断。

ready_steps(plan,statuses,facts)返回ready/blocked/skipped三组ID；状态缺失按未执行pending；所有前置必须succeeded；缺失条件事实或类型不符不放行，条件明确false才skipped；任务目标变化后必须生成新绑定版本。事实与步骤状态只能由编排器从真实回执供给，不能由模型自称完成覆盖。

持久化增量：schema7保存不可变ValidatedPlan及plan.created事件，创建和幂等结果同事务。create_plan读取Task当前Revision与受信任能力版本集合，不允许客户端提交“已批准状态”。GET /v3/capabilities需read；POST /v3/tasks/{id}/plans需run，CreatePlanRequest(client_request_id,expected_revision_id,proposal)，201返回结构校验后的计划；过期409，结构/能力/覆盖错误422。GET /v3/plans/{id}及/tasks/{id}/plans需read，后者最多最近50项，未实现超过50的分页。租户隔离与旧接口兼容沿用Task API。

上述结构/持久接口本身不调LLM；显式propose_plan才调用受授权模型。I06已加入持久StepAttempt、程序阻塞原因和plan-v1公共恢复，执行/恢复以[恢复契约](recovery.md)为准；本文件早期“尚无Step状态/恢复”描述仅为I05当时边界。尚未管理共享资源锁。接口返回候选，还必须经过权限、预算与版本网关。保存旧计划不代表目标改变后仍可执行。模型方案质量、动态重新规划、完整自主监督仍需实现和验收。

## v5：Planner模型生成视图按能力约束参数名

公共PlanProposal/StepSpec字段不变。_planning_model_schema从PlanProposal.model_json_schema和实际registry输入类型派生StepSpec条件分支，每分支固定capability/version，inputs.properties按实际字段生成，required按字段is_required，additionalProperties=false；参数值继续原InputBinding定义，不假造工具。模型必须明确版本与输入，不同能力字段不能串用；新增注册能力自动进入视图。

这是模型输入schema约束补全，原validate_executable_inputs/validate_plan/resolve_inputs和真实Action权限仍全部执行；schema合法不是业务正确。write_file必须实际path/content，不支持用source_content或objective描述未来生成；read_file支持max_chars，字段范围以实际注册类型为准。依赖输出的类型和可达性由原运行时核对。不改API/SQL、幂等/重试/预算，不修改历史失败。

## v6：模型直接提供字面值，程序生成绑定包装

仅模型生成视图每步用literal_inputs和output_inputs代替inputs：前者参数名→原LiteralInput.value允许的有限JSON值，后者参数名→原StepOutputInput。程序将字面值包装成{kind:literal,value:原值}，引用不改变，合并后由原PlanProposal及全部领域/能力验证。两映射参数必须互斥，不得与旧inputs共存，不猜测字符串是不是引用；literal_inputs中的对象即使含kind也仍只是字面对象。

模型schema从唯一类型和registry派生，参数名限真实字段、必填字段必须在两个映射之一；版本明确。旧公开inputs规范格式兼容，旧裸值混合格式仍拒绝，不后处理旧失败。无SQL/API/执行格式迁移。示例：literal_inputs={"path":"report.txt","content":"facts"},output_inputs={}，转换后才保存原绑定类型。服务端只做机械转换，不生成业务内容、不授予授权、不将检查变通过。

## v7：固定失败分类

PlanningResult与持久PlanningJob原detail新增invalid_planning_json/invalid_planning_schema/invalid_planning_input_binding，分别表示非法JSON/结构不符/私有映射转换冲突；不回传原始材料或异常值。其他领域不符保留invalid planning proposal。原截断、版本变化、授权、预算优先级不变；未知绝不生成计划或自动重试，旧记录不改。


## v8：模型生成约束绑定当前任务与失败证据

规划输入视图从原PlanProposal及当前Revision/RepairEvidence派生：acceptance_ids仅允许本次criterion-N；修复basis绑定原delivery及全部failed criterion身份，不允许null或替换其他任务；steps至少含一个写入真实failed产物的字面path/content，额外动态步骤仍保留。没有修复证据时repair为null。公开PlanProposal、API、SQL及旧请求形状不变，领域校验仍独立执行，内容是否真正改变仍由字节摘要判定，语义质量仍按原产物检查。

Planner明确直接工具按输入原样运行，objective不会生成内容，输出引用不作综合；材料足够时字面content须给出实际报告；read_file不是独立验证。此说明不增加新能力，不由程序替模型写报告，也不将合法schema当成完成证明。旧非法repair1正文缺失，不能据本次修订推断其精确失败原因。

v9移除模型私有schema中未使用的LiteralInput包装定义，保留唯一公共类型和严格转换；增加直接literal_inputs/output_inputs示例，禁止同时给canonical inputs或同名两种来源。不放宽接纳。

## v10：有来源的只读规划上下文

可选planning_context只来自[实际只读快照](planning-context.md)，实际内容经原Action/授权/结算/文件版本证明，原Revision事实不改。PlanningAdapter按Job真实归属加载，不接受模型或外部请求直接填入权威快照。新Job使用context-v1后缀区分输入协议；旧无上下文Job仍planning-v9/admission-v1且payload结构不变。快照变化停止，不能补默认内容或把文件目标描述当综合。多轮needs_context/待编辑文件前镜像控制仍未实现，此增量不宣称通用动态规划完成。

## v11：真实结构化条件与未选择分支

Condition由S03提出、S05从成功Action原回执解释；唯一类型tasks/planning.py。新增output_pointer: tuple[str|int,...]，缺省空（旧完整标量），最多16段，字符串键或非负整数下标，拒绝bool/负数/小数。空指针序列化省略保持旧Plan请求/参数摘要，不改变数据库schema。非空仅可配<依赖祖先id>.output；<id>.succeeded不接受指针。equals严格str/bool/int，不转换数值字符串或小数。

validate_plan对可识别output/succeeded事实核对其源是传递依赖祖先，兄弟/自己/不存在的步骤拒绝ValueError（公共创建422，无记录/无派发）。旧未识别符号事实保留unknown兼容，编排器从不为其生成批准事实。ready_steps仅消费编排器回执事实；指针缺失、null、非标量、类型不同均blocked，不猜值。Planner公共/生成schema从同一Condition派生，说明同步；不新增通用条件表达式或模型调用。

依赖仍AND：只有所有前置succeeded才派发；任一前置skipped使本步骤skipped，Run中保存dependency_skipped，不调用工具；失败/运行/未知前置仍blocked。一轮仅发生skip时继续计算至不动点，不能提前报unresolved，也不能放行依赖未满足步骤。显式条件false仍condition_false。所有判据仍须成功步骤覆盖，否则requirements_uncovered；skip不等于业务验证。原Action/授权/停止/预算/新版本门禁及独立Delivery均不变。

兼容边界：旧祖先条件与无条件计划不变；此前可保存的非法可识别条件（无祖先）现在创建/执行复核时拒绝，不静默重写历史Plan，不重派旧Run。指针为空的旧JSON/幂等摘要不变。API/两SDK自动消费唯一Plan类型，无额外写接口。实际验证tests/test_plan_conditions.py及test_planning/test_orchestrator/test_recovery/test_planner/test_task_api。对应G02/G04/G05/G06/G08、W03/W06/W08/W09/W13、AC-L02/V02/R01/E01。

## v12：分支与合并声明

StepSpec新增branch（缺省空串，最长64字符）与merges（缺省空元组）。branch标明这个步骤属于哪条车道，merges只在该步骤声明合并时非空；部分步骤id必须互不重复、不留空。两者与既有depends_on/condition并存：分支不改变依赖语义，同分支内仍按计划顺序串行。

模型侧私有schema同步带branch字段，并隐藏parts（由产品注入，模型写不了）。合并步骤必须用merge_branch_outputs能力、至少两份、部分必须是本步骤的依赖祖先、部分必须来自不同分支、rule必须是已登记规则名；任一条不满足即validate_plan拒绝（ValueError，公共创建422），不静默改写计划。合并的运行时语义见[并行分支与合并](parallel-execution.md)。

旧计划不含这两个字段，缺省为空串与空元组，行为与原来一致，不迁移、不回填。

## v13：规划器看得见已登记的合并规则

规划模型原本拿不到"哪些合并规则真的登记了"，只能猜一个名字，结果必然被准入拒绝。现在规则名进入产品自己给模型的输入视图，来源唯一：

- 合并能力的输入 Schema 里，`rule` 字段带 `enum`，取值就是 `tasks/merge.py` 里 `MERGE_RULES` 已登记的全部规则名（`merge_rules()` 每次调用实时取值，不另抄一份名单）。
- 规划提示里同时附上同一份已登记规则名清单。

同时修掉一处输入 Schema 降级：每个能力给模型的参数 Schema 改成该能力**真实输入模型**的字段 Schema（引用随能力命名空间一起带入），不再给所有参数套同一个"任意 JSON"占位。运行时的准入口径不变：`enum` 只是广告，未登记的规则名仍在计划准入与执行时拒绝。

诊断从"计划不合法"细化到步骤级：合并声明不合法时（例如规则名未登记），反馈指出第几步的哪个字段（`steps[i].literal_inputs.rule`），而不是只给一句粗粒度的拒绝原因。准入与诊断共用同一处检查实现，不存在两套判断。

边界：不新增能力、不改数据库 schema、不改运行时校验口径、不放宽任何一条合并硬约束；判据与材料不受影响。

## v14：规划器看得见每条规则能读哪种产出

v13 让规划器看得见"有哪些规则名"，但没让它看得见"这条规则读得懂什么"：
模型可以把两个写文件步骤的**写入回执**当成销售汇总去合并——规则名合法，
形状不合法，准入放行，运行期才失败，而失败原因笼统说"待对账"。

现在三处说法共用一份来源（`tasks/merge.py` 的 `MERGE_RULE_READS`）：

- **规划提示**补一段"每条规则能读的分支结果"（例如"销售汇总规则要合并销售汇总步骤的
  结果，不能合并写文件步骤的写入回执"），让模型少犯这类错。
- **合并准入**新增第六条硬约束：规则读得懂每一份被合并的产出。读不了就不予准入，
  拒绝理由说清是哪几个步骤、这条规则需要什么；诊断把位置指到具体被合并的步骤
  （`steps[i].merges.<步骤id>`）。
- **运行期**读不出分支结果时给专门原因码 `merge_output_unreadable`，不再笼统说
  "动作结果待对账"（合并对象选错了，再对账也读不出来）。

边界：不新增能力、不改数据库 schema、不放宽任何一条合并硬约束；
规则读得懂的组合照旧能合并（`require_identical_parts` 仍可合并任意分支产出）；
判据、材料与冻结评测协议不受影响。运行时语义见
[并行分支与合并](parallel-execution.md) 第八节。

## v15：只读能力失败时让模型改这一步的参数

E2 真跑查出的缺陷：一次笔误（表头里根本没有那一列）把整次交付毁掉。plan-v1
原来没有纠正这一段——能力失败就「效果未知 → 要人核对」，一次可改回来的错毁掉整次运行。

**只读能力**（目录里 `side_effect="none"` 的能力，以及产品自己的只读工具名）
本体报错时确定什么都没发生，所以它是「已知失败」，不是 unknown：动作记 `failed`，
回执里带可操作的原因，原因回给模型让它改这一步的参数重调。处置细节见
[受控工具执行](tool-execution.md) v5；本节只写 plan-v1 这一条路径上的落法。

**三条口径**：

1. **写类能力一个都不放松**：效果可能已经发生的仍旧走「要人核对」；业务决定
   （等客户澄清口径）仍旧是业务决定，不改。
2. **纠正出来的参数按能力自己的输入模型校验**，过不了就是这次纠正不成立
   （不猜口径、不替模型补参数）。
3. **每次纠正用新的动作钥匙**：`plan:<plan_id>:<step_id>:c<n>`（n 从 1 起）。
   同一步的旧钥匙已经被用掉了，不能复用。步骤成功的校验因此接受这一族钥匙
   （纠正出来的结果也是这一步的结果）。

**锁死的一条**：上一步产出的值（`StepOutputInput`）是产品给的事实，模型改了
也不认——只放行这一步自己声明的字面量参数（`LiteralInput`）。

**纠正现场落库**：同一个运行同一步一份（可覆盖），记改了几回、现在用哪份参数、
失败原因是什么（`records` 表，kind=`StepArgumentCorrection`，id=`<run_id>:<step_id>`）。
运行停下来之后再恢复，**接着上回改到第几回接着改**，不从头再来。恢复闸不再因
这类已知失败把运行挡在「要人核对」外面；复用校验与交付验收同样跳过它——纠正过的
运行照样能出可验收交付。

**改不过来就停**：纠正额度用尽（默认3次，与入参不合法共用）仍改不动，把这次运行
停下，问题码 `tool_failed`，并带一句人看得懂的原因（`RunProblem.detail`，可选；
没有就一个字都不加）。**这不是**「效果未知 → 要人核对」——那里等的是核对，
这里等的是改口径。监督层仍按原口径接手（纠正用尽后走 reconcile），不因此产生
无限恢复循环。

不改的：既有 `executor_version` 语义、既有状态机、步骤与回执的落库形态、
Action 唯一键、M4 冻结资产与阈值；只读能力的判定只有一处事实源
（能力目录的 `side_effect="none"` 加固定只读工具名清单）。


