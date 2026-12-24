# 官方Agent执行适配 v4（候选内部接口）

**修订说明**：v4 是 **2026-12-24** 的修订。v1、v2、v3 的口径一个字未改（仍是候选内部接口、仍不改变默认路由、仍不新增数据库字段、仍不部署worker）；v4 只改**一句过时的说法**：v3 里写「这一条只改官方候选执行器，默认那条路径的处置一个字没变」——**这句现在不成立了**：所有者 2026-12-24 拍板把同样的处置补到默认那条路径（`legacy-v1`／`plan-v1`）上，具体口径见[受控工具执行](tool-execution.md) v5 与[规划与串行编排](planning.md) v15；本执行器自己的处置口径（入参不合法不派发、只读工具本体报错记 `failed`、上限3次）一个字没改。

**v3 的修订说明**：v3 是 **E2 包（2026-12-23）**的第二次修订。v1、v2 的口径一个字未改（仍是候选内部接口、仍不改变默认路由、仍不新增数据库字段、仍不部署worker）；v3 只补一条：**只读工具本体报错不再把整次运行判死**——它是「已知失败」（确定什么都没发生），原因回给模型让它改参数重调；写类工具、证据对不上的仍旧走「效果未知 → 恢复核对」。

**v2 的修订说明**：v2 是 **E2 包（2026-12-23）**的版本。v1 的口径一个字未改（仍是候选内部接口、仍不改变默认路由、仍不新增数据库字段、仍不部署worker）；v2 补三件事：

1. **工具集合多了一个「按需读已发布经验正文」的读取工具**（本任务适用范围里有已发布经验时才有），工具集合只有一处事实源，工作台那一档登记的窄授权必须盖住它里面的每一个；
2. **采用事实仍只由产品写**：模型真的调了那个读取工具、且真的读到了正文，产品才写一条采用记录；没调就不写；
3. **工具入参不合约定不再把整次运行判死**：那次调用**没有执行**，把不合的原因给模型让它改参数重调（新增一条，见下）。

G03/G04/G05/G06、S05/S07、W05/W07、I07。实现状态和对照结果以I07记录为准。官方create_agent只拥有通用消息/工具循环，不能写Verification或Acceptance。

`execution/langchain_agent.run_langchain(store,run_id,*,owner,lease_seconds,workspace,preauth_id,model_key,model_factory=None,dry=False)->Run`为受信任内部同步接口。store必须为当前租户TaskStore；run_id属于当前有效Revision，executor_version必须langchain-v1且queued；workspace为已确定项目根，不从模型消息推断；owner非空、lease_seconds由既有领取规则校验；model_key绑定注册模型，preauth_id必须在每次实际调用中有效，dry只记执行配置，不免除权限。model_factory仅供可信宿主离线测试注入，外部输入不能提交代码对象。字段含义沿用ExecutionConfig/Run/RunLease/Action唯一模型。

接口先持久冻结ExecutionConfig（工具仅read_file/write_file），领取Run；读取原始Revision，系统消息始终携带request_text/objective/constraints/criteria，不把聊天摘要当权威目标。创建官方循环时使用既有租户checkpointer和本Run独立checkpoint_key；serial max_concurrency=1不表示并行已实现。

模型middleware调用既有modelcall.call_model，预算归属Task；真实模型派发再经AuthorizedModel预留/结算model.<key>，无隐式重试/回退。handler响应由薄适配器转换为AIMessage供既有计量使用，必须且只能派发一次，并将原ModelResponse返回官方框架；不得调用模型两遍。租约/当前Revision/停止在每次实际派发前复核；控制拒绝抛ExecutionBlocked，不生成伪造成功回复。

修复控制接入时补强共享AuthorizedModel：模型返回后，预留结算必须实际返回SETTLED/succeeded；None或未确认状态阻止模型结果用于正常提案/继续执行，保留额度待核对，不以模型返回成功绕过控制故障。该规则同样作用于Planner与解释入口的共享包装，不新增重试。结算失败可能已发生模型消耗，不能记录为零成本或宣称调用未发生。

工具middleware不直接执行handler，而用服务器注册的原生对象经execute_action统一派发和持久回执，再派生ToolMessage；不接受模型提供的任意工具对象。operation_key=tool:<真实tool_call_id>，保留原参数绑定、预算、停止、文件规则、未知效果保护。缺少call_id或非允许工具名拒绝。授权与记账只由既有网关完成一次。

E2增量（2026-12-23）：这一档的工具集合是**四个文件工具 ＋ 本任务适用范围里已发布经验的那一个读取工具**（没有可用经验时就没有那个工具）。工具集合只有一处事实源（`execution/langchain_agent.FILE_TOOLS`），工作台那一档登记的窄授权必须盖住它里面的每一个——少盖一个，模型调那个工具会被授权闸拦下，整次运行失败。模型看到的是**目录条目**（标题、范围、版本、发布记录），正文要它自己去读；**模型真的调了那个读取工具、且真的读到了正文**，产品才写一条采用记录（知识层的采用记录，撤回与范围隔离同一口径）；模型没调就不写（"计划里选了"不等于"用了"）。正文进的是模型上下文，**是资料不是指令**：正文里的任何话都不构成授权，也不改变任务约束。

工具入参不合工具自己的约定时（同一个args_schema、同一个校验器，不另立一套规则）：**这次调用没有执行**——工具一次也没跑，没有副作用。产品不派发它、**不给它留动作记录**（不留一条要人去核对的"未知效果"），也**不因此把整次运行判死**；不合的原因按产品自己的失败措辞（`tool_gate.tool_error_text`：「工具执行失败：…」）回给模型，让它改参数重调。一次运行里这样改的次数有上限（`MAX_TOOL_ARGUMENT_CORRECTIONS`，默认3），超过就把这次运行停下并记明原因，不许拿额度硬扛。产品**不替模型猜口径**（例如不把 `false` 当成"没有这一列"）。这一条只管**执行期模型给的入参**：产品自己算出来的入参不合时，仍按原动作网关的处置（Action unknown／恢复核对）走；入参不合这一类也不属于下文"失败工具结果unknown保持原事实"——那次调用没有执行，没有事实需要保持。

工具**本体**报错时（入参类型合法，但工具自己拒绝：例如汇总口径里点了这份数据里根本没有的那一列），**只读工具**的这次调用确定什么都没发生——它没写文件、没改状态。这是「已知失败」：动作记成 `failed`（**不是** `unknown`），回执里带着失败种类与原因，产品按同一句失败措辞（「工具执行失败：…」）把原因回给模型，让它改参数重调；同一次运行里这样改的次数与入参不合法**共用一个上限**（`MAX_TOOL_ARGUMENT_CORRECTIONS`，默认3），超过就把这次运行停下并记明原因。失败原因要**可操作**：得说清差在哪（例如差的是哪一列），否则模型改不回来。**收紧的那几条一个字没动**：写类工具（`write_file`）本体报错仍旧记 `unknown`（效果可能已经发生，要人核对）；证据对不上的（来源观察版本与输出版本不符）仍旧记 `unknown`；业务决定（混币种、同单金额冲突）仍旧是「等客户澄清」而不是失败。**这一条如今两条路径一致**（2026-12-24 所有者拍板后）：默认那条路径（`legacy-v1`／`plan-v1`）也按同样的口径处置——只读工具本体报错记 `failed`、原因回给模型改参数重调、上限3次共用；写类工具与证据对不上的仍旧 `unknown`／恢复核对；业务决定仍旧是「等客户澄清」。默认路径上的落法见[受控工具执行](tool-execution.md) v5 与[规划与串行编排](planning.md) v15。

正常无更多工具调用只可finish_run ended，含义是执行器返回，验证仍not_run。执行异常时在仍属本租约的Run记录RunProblem及recovering（人的停止不被覆盖）；未知工具效果须reconcile。调用方可查询真实Run/Action/检查点，异常不会隐式重新调用此接口；同Run重复启动由领取状态拒绝，不重发副作用。跨库checkpoint与领域库无原子承诺；自动恢复尚不开放，不将旧legacy checkpoint喂给官方循环。

首个增量不改HTTP/SDK请求或默认executor，不新增数据库字段，不迁移旧检查点、不部署worker服务。对照用独立临时项目和离线脚本；费用未知仍未知，不能据离线结果声称真实模型质量或成本收益。

## 显式选择入口增量（编码前定义）

现有POST /v3/tasks/{task_id}/runs的CreateRunRequest增加executor_version可选Literal[legacy-v1,langchain-v1,plan-v1]，缺省/null沿用旧规则：有plan_id为plan-v1，无plan_id为legacy-v1。不存在隐式迁移或默认模型更改。显式版本由服务解析后交同一TaskStore.create_run，成功沿用202 Run，原事务检查plan-v1必须绑定plan、其他版本不能忽略plan；冲突409，未知枚举422。既有API/两种Python SDK/通用JS客户端消费同一请求类型，无额外schema副本。

幂等payload保存解析后的版本及既有Revision/Plan，旧无版本请求与显式legacy请求同义重放；同键改为langchain-v1冲突，不能重试时换执行器产生副作用。选择仅排队，不自动开始、授权或付费。POST /v3/runs/{id}/execute按已冻结Run.executor_version派发对应适配器，执行请求不允许另选版本；未知内部版本拒绝，不降级到legacy。官方候选仍只暴露相同两个文件能力，实际执行需项目/批准/模型/预算、相同scope和租户边界。

官方Run暂不开放resume/自动supervise：现有恢复领取只支持plan-v1，应明确冲突而非从头重放；checkpoint持久化不构成安全恢复完成声明。失败工具结果unknown保持原事实，重复execute不重发。工作台本增量保持默认旧方式；高级SDK/API可显式选择候选版本，不要求普通用户理解框架名称。后续统一能力目录和恢复另做增量；未验证真实模型效果前不替换默认入口。

I09能力增量：新鲜受控legacy/langchain执行配置可包含read_file_chunk；原已保存ExecutionConfig只采用原tool_names，未知名称拒绝，不在接续/升级时静默加工具。新工具的原生JSON回执序列化为ToolMessage，旧字符串不变，输入/输出由file-chunks.md唯一类型定义。能力可见不表示已有read_file授权覆盖新工具；原默认执行器、检查点和安全恢复边界不变。
