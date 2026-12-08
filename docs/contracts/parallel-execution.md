# 并行分支与合并契约 v1.2

G03/G06→S03/S06→W06→I05（为协作收益可证与控制面一致提供接缝）。产品层实现分三块：
车道与子作用域（`tasks/parallel.py`）、合并规则与证据（`tasks/merge.py`）、
计划里的分支与合并声明（`tasks/planning.py`、`tasks/planner.py`）。
运行时（`tasks/orchestrator.py`）按车道派发，证据落 `tasks/store.py`。

v1.2 第三节补记：已登记规则名进入规划器可见的输入 Schema 与提示，
不合法合并声明的诊断细到步骤与字段。v1.1 新增第八节「强制串行对照」：
`ExecuteRunRequest.execution_mode` 提供 `serial`，用**同一份计划**强制串行执行，
作为协作收益的内部对照。v1.0 为段 2 交付版。

## 一、分支是车道，不是任务

`StepSpec.branch`（缺省空串）标明这个步骤属于哪条分支。**同一分支内按计划顺序串行，
不同分支并发**。一条计划只有一条分支时，编排器不额外开线程，行为与原来的串行执行完全一致。

分支**不另立任务账**：它不产生新的 Task、新的 Run、新的账本条目。分支是同一次运行里的
一条车道，因此分支的产物、授权、预算、验收都挂在父运行与父任务上。

计划里出现分支字段时，模型侧的私有 schema 同步带上 `branch`；模型只能声明分支名，
不能借此绕过依赖（`depends_on` 仍然只允许指向依赖祖先）。

## 二、子作用域：授权继承、预算同账、取消向下

每条分支是一个子作用域，标识为 `run:<run_id>:branch:<branch>`（无分支名的步骤用父运行本身）。
子作用域**继承父作用域的值，不是复制一份**：父运行的人工授权被撤销，子作用域下一次读到
的就是撤销后的状态，登记表里不留后门。

- **授权**：子作用域继承父运行的 `preauth_id`；分支动手之前复核 `preauth.get(preauth_id).active`，
  失效即以 `authorization_required` 停下，运行转"等待人决定"，且**不留下任何动作记录**
  （撤销发生在动手之前，不是事后追认）。
- **预算**：分支的花费记在**父任务**的账上（`runtime_ctx.register_budget_task`），
  不另起池子，也不让分支各自为政。父任务的额度上限对分支同样生效。
- **取消**：子作用域显式挂在父运行的取消信号上（`cancel.link_child`），
  父运行被叫停时分支一起看见停止信号。既有口径不变：取消只挡后续动作，不追回在途效果。
- **场景与工作目录**：子作用域继承父运行的可信工作目录；`execution_workspace` 是 ContextVar、
  线程不继承，因此每个分支线程自己再进一次工作目录作用域。

## 三、合并：产品能力 + 已登记规则 + 可核对证据

合并是**产品能力** `merge_branch_outputs@v1`（登记在能力目录里），不是模型自由发挥的动作。
计划里的合并步骤声明：

- `merges`：要合并哪几个步骤的输出（**产品注入**，规划 schema 里没有这个字段，模型写不了）；
- `rule`：字面量规则名，必须是 `MERGE_RULES` 里已登记的规则；
- `path`：合并产物落在工作目录里的路径。

计划准入（`validate_plan` / `_check_merge_declaration`）硬约束五条，缺一不予准入：

1. 必须用合并能力（不能用 `write_file` 之类冒充合并）；
2. 至少两份；
3. 每一份必须是本步骤的**依赖祖先**（不许合并还没跑出来的结果）；
4. 每一份来自**不同分支**（同分支的两份不算"并行合起来"）；
5. `rule` 必须是已登记规则名（不许临时发明一条规则）。

这五条的拒绝理由只有一处实现（`tasks/planning.py` 的 `MERGE_DECLARATION_MESSAGES`），
准入与诊断共用；诊断会指出第几步的哪个字段不合法（规则名错在
`steps[i].literal_inputs.rule`），不只给一句"计划不合法"。

已登记规则两条（唯一事实源是 `tasks/merge.py` 的 `MERGE_RULES`，下表只是它的说明）：

| 规则 | 做什么 | 冲突怎么处理 |
|---|---|---|
| `sales_summary_total` | 各分支销售汇总的 `total_cny` 逐份相加，产出 `{schema_version, parts:[{source_path,total_cny}], total_cny}` | 同一来源重复出现且金额相同 → 记一条冲突，按"同一来源只计一次"解决；同一来源重复出现但金额不同 → 这条规则解决不了，抛 `MergeConflictUnresolved`，运行停下要人决定 |
| `require_identical_parts` | 各分支必须给出同一份结果 | 不一致即冲突，规则不解决，停下要人决定 |

冲突解决不了时，合并步骤失败，运行转"等待人决定"，原因码 `merge_conflict_unresolved`——
人看到的是"这里有个业务冲突要决定"，不是"需要对账"这种查不出所以然的话。

## 四、合并证据

合并证据的形状（`MergeEvidence`：合了几份 `parts`、有什么冲突 `conflicts`、
按哪条规则合的 `conflict_rule_applied`）在**产品层** `tasks/merge.py` 定义，
评测层 `eval/collaboration_effects.py` 直接 import，避免出现两套"合并证据"。

证据落任务库的 `records` 表，种类 `RunMerge`，标识 `{run_id}:{merge_id}`，
写入用 INSERT OR IGNORE：**只追加**，不覆盖既有记录（记录只追加的口径不变）。

## 五、共享资源隔离

两条分支要写同一个文件时按**写入路径**加锁（`ResourceLocks`），一个写完另一个再写，
不互相覆盖，也不让后写的把先写的悄悄盖掉。锁只覆盖"本地写"能力的 `path` 参数；
无路径的步骤不加锁。

## 六、验收仍看磁盘上的实际文件

合并产物走**同一条写入通道**（授权 → 回执 → 产物登记 → `observe_files` 抓实际文件摘要），
合并步骤自己声称"合成了"不算数，验收仍然看工作目录里实际落盘的文件与摘要。
合并产物形状与冻结的判定口径（`scripts/m3_merge_business_check.py`）一致：
`parts` 按声明顺序排列，`total_cny` 是两位小数字符串。

## 七、强制串行对照（v1.1）

`ExecuteRunRequest.execution_mode` 有两个取值，缺省 `parallel`：

| 取值 | 含义 |
|---|---|
| `parallel`（缺省） | 常规方式：计划里声明的不同分支同时做，同分支内按序 |
| `serial` | **同一份计划**强制串行：车道一条接一条地跑，车道内仍按计划顺序 |

`serial` 的步骤、产物、判据与 `parallel` **完全相同**，变的只有"是否重叠"这一个变量。
它是**协作收益的内部对照**：冻结评测协议要求"强制串行必须是同一份计划的一个真实可切分支"，
不是把两次不同运行拿来比，因此这个开关是产品能力而不是评测脚本里的把戏。

- 传参路径：`ExecuteRunRequest.execution_mode` → `service.execute_run` → `orchestrator.execute_plan`
  → `parallel.run_lanes(serial=...)`；非法取值（如 `turbo`）在请求校验处拒绝（422）。
- `serial` 下**不开线程**：所有步骤在同一个调用线程里顺序执行，因此不存在分支重叠。
- 串行不改变控制面：授权复核、预算归属、取消传播、共享资源加锁、合并证据落库全都照旧生效。
- 恢复与接续（`continue_plan`）同样接受 `execution_mode`，缺省 `parallel`，旧运行行为不变。

## 八、不在本契约内

- 官方普通 Agent 的同口径对照（段 3，对照对象已由所有者 2026-12-08 指定为 OpenCode，
  口径见 [官方机制对比方案](../eval/one-agent-upgrade/M3/OFFICIAL-MECHANISM-COMPARISON.md) 第六节）；
- 企业能力扩充与 MCP 入册桥（M5 阶段 A，按 M5-A-DESIGN 0.2 的边界排在 M3 之后）；
- Web 工作台界面（M4 之后）、真实模型调用与额度消耗、部署与推送。

本契约不证明并行一定更快（收益要靠评测协议里的对照证明），也不证明合并规则覆盖所有业务场景：
规则只有已登记的两条，遇到没有规则能解决的冲突一律停下要人决定。
