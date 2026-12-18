# One Agent 优化：最新执行状态

## 当前接续状态
**2026-12-18 对齐 OpenCode 模式的执行交接 ＋ 唯一工作目录裁决（同一分支 `feature/workbench-ui-layout`；**本轮只加文档与本地数据搬迁，产品代码未改**）**：
- **做什么**：所有者两件事——①「**把目前的工作列一个 handover 文档，我先交给 Codex 来做**」；②「**oneagent，oneagent-ui，我们目前项目目录有这 2 个，现在是在哪个目录下工作？GitHub 上的代码对应哪个目录；如果不需要，可以考虑把另外一个目录打上 archived 标记，以免弄错**」。
- **交接文档**：新增 `docs/plans/2026-12-18-OpenCode对齐-接续交接.md`（文档 ID `OC-ALIGN-HANDOVER` 0.1）——把所有者 2026-12-18 已拍板的**六条口径**（子 Agent 回报＝会话里插一条消息＋子任务面板同步／子 Agent 用**角色自带权限**、父侧一条规则决定能派谁、**不再继承父全集**／**直接上 Code Mode 等价物**／压缩提前量要、**接受可能白花一次模型调用**／付费搜索源接、**没配 key 不计入尝试**／顺序：组织→编排→工具编排→付费源）与**逐条改法、验收口径、代码地图（文件:行）、门禁与回归命令、已知基线失败项、明确不做的事**写清，供 Codex 接续；`docs/plans/2026-12-18-OpenCode模式对齐方案.md`（`OC-ALIGN` 0.1）仍是三块的唯一口径源。
- **目录的真相（查实）**：两个目录**不是两个项目**，而是**同一仓库的两个工作副本**（`git worktree`，共享同一份 git 历史与同一远端 `https://github.com/chenwu0409/One-Agent.git`）——**GitHub 上的代码两边都对应它**，区别只在分支：`F:\projects\oneagent-ui`＝`feature/workbench-ui-layout`（**现在唯一的工作目录**）、`F:\projects\oneagent`＝`main`（＝`origin/main` `6650124`）。
- **已按所有者裁决处理停用副本**：**只放停用标记、不删目录**——`F:\projects\oneagent\ARCHIVED-已停用-请到-oneagent-ui.md`（讲清"不要在那里改代码／跑测试／启动工作台"：那边是 `main` 的旧代码，连新的 React 界面都没有）；同一口径写进 `DEVELOPMENT.md` 第 1 节与本文件。
- **运行数据搬迁**：2026-12-17 那次实跑的工作台**是从停用副本启动的**，主人在那台机上的会话与断点都在它的 `.agent` 里；已按裁决**搬进工作目录**：断点库 `state/checkpoints.db`（1.1 GB）用 sqlite `ATTACH`＋`INSERT OR IGNORE` **合并**（5871 条 checkpoints／33630 条 writes 并入，**无同键冲突丢失**，合并后 244 个会话线程，含马拉松那一轮 `conv-04e293c5a8344dca80aec9bea97b8e0f` 的 736 个断点）；会话台账 `state/projects.json`、审批台账 `state/approvals.json`（29 条按条目合并）、主人"记住"的习惯 `approval-habits.json`、`preauth.json`、任务预算与花费账、trace／archive／receipts／snapshots／tenants 等一并复制（1324 个文件）；**同名不同内容的 35 个文件两份都留**（`<名>.from-main-20261218`），**停用副本里的原件一个没删**。
- **读数**：`scripts/check_development_docs.py` **PASS**、`tests/test_development_docs.py` **9 passed**；**全仓回归本轮未跑**（等组织块等落地后与其它块合并跑一次）；**未部署、未推送**。
- **仍未验收**：所有者尚未亲自在界面上复测；真实客户数据联调与人类第三方独立审核至今未发生。

**2026-12-18 对齐 OpenCode 模式：子 Agent／编排／工具搜索（上一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：所有者原话「**我认为 OpenCode 的模式比较好，你可以参考他的来，包括子 Agent、编排和工具搜索，我是重度 OpenCode 使用者，我认为用户体验比较好。**」。
- **OpenCode 侧事实**：2026-12-18 当天拉取官方文档四页（agents／tools／websearch／compaction）核实，**不靠印象**。
- **三块的差距与改法**（逐条见 `docs/plans/2026-12-18-OpenCode模式对齐方案.md`，文档 ID `OC-ALIGN` 0.1）：①**组织（子 Agent）**——它**始终后台跑、闲下来就回报、之后每轮再报、可对同一子会话追加指令、子用自己配置的权限**；我们**已对上**"父 Agent 自判派活""后台线程""深度上限 1""子任务列表可见"，**差三条**：我们是**轮末一次性收回执（父被阻塞）**、**不能追加指令**、权限**子继承父**（我们的角色目录里每个角色自带工具表，天然就是"自己配置的权限"）；②**编排**——它**超窗→压一次再试、按窗口百分比留空、背景压缩提前写摘要、步数到线撤工具只准说话**；我们**已对上**保留量（15000 token）与手动压缩，**差三条**：**装不下就不发**、**到点才压（无提前量）**、**上限定调用次数而非步数**；③**工具搜索**——它**付费 provider＋冷却期、Code Mode 让模型写 JS 编排工具**；我们**已对上**多源与自动换源（且多一层"按查询语言挑先试的源"），**差两条**：**没有冷却期**、**模型不能临场编排工具**；**我们比它强的一处**：重复调用熔断（它 v2 已移除）。
- **明确不照抄**：付费搜索 provider（口径"不用付费源、不要 API key"）、权限规则表、把主循环整体换成它的中间件栈、把摘要降级成"另一个 Agent 能接手"就够。
- **本轮落地**：**搜索源冷却期**（`src/apcore/search.py`）——限流／服务端出错歇 60 秒、403／人机验证歇 15 分钟、其它毛病歇 30 秒；冷却中的源这一轮直接跳过、回执写明还剩多久；**没命中不算失败**；**冷却跨轮共享**。新增回归 `tests/test_search_cooldown_2026_12_18.py`（5 项全过），与上一轮回归合跑 **18 项全过**。
- **本轮只出方案、等拍板**：子 Agent 后台回报／超时回填／可追加指令；超窗先压一次再发；背景压缩与 buffer 比例；受限工具编排（批量取数）与 Code Mode 等价物走哪一步；要不要接付费搜索源。
- **读数**：`scripts/check_development_docs.py` **PASS**、`tests/test_development_docs.py` **9 passed**；**全仓回归**与下一块合并跑一次（所有者 2026-12-17 定的"改后和刚改完的一起回归"）。
- **仍未验收**：所有者尚未亲自在界面上复测；**未部署、未推送**。

**2026-12-17 晚 阶段 0 对照表 ＋ 阶段 1／2 改用 LangChain／LangGraph 原生件（上一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：所有者当晚两条——①「**按你推荐的路线来走**」（阶段 0 出对照表 → 阶段 1 低风险 → 阶段 2 中风险）；②「**改后和刚改完的一起回归，可能要到明天了**」（最终只跑一次合并后的全仓回归）。
- **先更正上一轮的一处说法（点名）**：上一轮说库里的件「**但用不上**」——**不准确**。我们的循环确实**不走 `create_agent`**（中间件不会自动生效），但 `ModelRequest`／`ToolCallRequest` 是**普通数据类**，`wrap_model_call`／`wrap_tool_call` **可以在我们自己的循环里直接调**（本机探针实测：`SummarizationMiddleware.before_model` 把 42 条消息压成 12 条且 AI/工具成对保住；`ToolNode` 三次调用 0.4 秒并行跑完、顺序与 `tool_call_id` 保持）。所以判断标准不是「库里有没有」，而是「**调它会不会改掉主人看得见的行为**」。
- **对照表**（新增 `docs/plans/2026-12-17-LangChain原生件采用对照表.md`，文档 ID `LC-ADOPTION` 0.1）：**采用 4 件**（压缩切点、模型重试、工具异常、只读并行）；**保留自写 3 件**（调用次数上限、人工审批、**模型回退到另一个模型——缺产品口径**）；**库里根本没有的 9 类继续自己写**；**阶段 3（整体换 `create_agent`）不做**。**重复造轮子的实际量级**：`src/apcore` 共 68,484 行／206 文件，真正与库件重复的约 300–500 行（**不到 1%**）——采用库件的收益主要是**以后升级不再漂移**。
- **这一轮只换实现、不换口径**：主人看得见的行为一条都没变——切点、失败措辞、重试次数与判据、结果顺序、每个工具的耗时，全部照旧（证据＝新增回归 9 项全过）。
- **落点**：新增 `src/apcore/native_parts.py`（**调库件的唯一接缝**，以后库升级只有这个文件要跟着改）；改 `src/apcore/memory/compress.py`（新增 `plan_cut_preferred`：优先库件、算不出来回退 `plan_cut`）、`src/apcore/graph.py`（`compress_node`／`_run_tool`／`_run_tools`／新增 `_tool_content`）、`src/apcore/modelcall.py`（重试由 `ModelRetryMiddleware` 驱动，判据／次数／退避仍 ours）、`src/apcore/tool_gate.py`（`execute_one` 走 `ToolErrorMiddleware`＋新增 `tool_error_text` 作为失败措辞的**唯一出处**）；新增回归 `tests/test_langchain_native_parts_2026_12_17.py`（9 项）。
- **契约不升版**（口径未变）；`DEVELOPMENT.md` 升 **1.132**。
- **读数**：新增回归 **9 项全过**；定向合跑（v53 七项＋压缩四份 44 项；工具／并行／子 Agent／沙箱／预算／token 14 份 189 项；重试与控制类 6 份 108 项）**全过**；**全仓回归 `pytest tests -q` → 2438 passed、8 failed、5 errors**（18 分 34 秒）——那 8 failed ＋ 5 errors **与既有基线逐项相同**，**本轮没有新增失败**（通过数比上一轮多 10 项：上一轮多出的那 1 项失败已修转为通过 ＋ 本轮新增 9 项）；`scripts/check_development_docs.py` **PASS**、`tests/test_development_docs.py` **9 passed**。详见 `docs/eval/one-agent-upgrade/I13/RESULTS.md` 第 7 节。
- **本轮明确不做**：**模型回退到另一个模型**（缺产品口径）、**完整的「子 Agent 后台投递」**与**「超时后回填后台结果」**（上一轮遗留）、调用次数上限与人工审批继续自写、阶段 3 换 `create_agent`。
- **仍未验收**：所有者尚未亲自在界面上复测；真实客户数据联调与人类第三方独立审核至今未发生；**未部署、未推送**。

**2026-12-17 晚 按 OpenCode 的做法补齐七件事（上一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：所有者当晚两条——①「**按照 OpenCode 的来改**」；②「**这些不应该是 LangChain 内置的基础功能吗？还需要外部代码来修改吗？**」。
- **先答那句话（有据）**：库里有现成的件（`langchain 1.5.2` 的 `SummarizationMiddleware`／`ModelCallLimitMiddleware`／`ModelFallbackMiddleware`，`trim_messages`），**但用不上**——我们的循环是**手写的 `StateGraph`**，不走 `create_agent`，**中间件不会自动生效**；而**并行工具执行、搜索故障转移、后台子 Agent、日期注入**这四样**库里根本没有**。所以这七项**仍需自写代码**，本轮就是这么写的。
  ↑ **这段的「但用不上」已被本文件最上面一条更正**：那几件是普通函数／普通数据类，**可以在我们自己的循环里直接调**（下一轮已按对照表采用 4 件）；其余四样「库里根本没有」的说法**仍然成立**。
- **口径**（契约 **v53 第五十三节**）：①**搜索多源＋故障转移**——一次搜索试多个来源，**先试哪个按查询语言挑**（中文先 360：必应给"2026年日历"这类泛页面，360 给「2026 广马定档 12 月 20 日」；外文先必应：它给 opencode.ai 官网），依次 360 → 必应 → DDG Lite → 维基百科；某个源失败／限流／没命中**自动换下一个**，回执写明换过了；**全失败时逐个列明各源原因**（模型据此判断该换词还是换路子，不换个网址一遍遍重试）；**不用付费源、不要 API key**；②**「结果没变化」熔断**——**同一工具＋同一组参数返回内容逐字相同**连续 `repeat_result_threshold`（**出厂 2**）次后下一次直接拦下并提示换做法（**0／负数＝不熔断**）；这道补的是失败熔断的空档（**失败熔断只看"有没有报错"**，而 2026-12-17 下午那一轮 51 次返回**一次都没"失败"**，旧熔断一次没拦）；**结果变了不算"没变化"**；③**收尾保底**——模型空回复时按事实给一句人话（到线、工具调用次数、进展还在、主人回一句话可接着做）；④**只读工具并行、会改东西的照旧串行**（只读集合：读文件／读文档／读图／联网取数／天气／汇总 CSV），**结果顺序与调用顺序一致**，大文件落盘改**临时文件＋原子替换**；⑤**系统层注入当天日期**（`今天是 YYYY-MM-DD（星期X）`，每轮带、压缩后不丢）；⑥**压缩改模型写摘要并保留最近原文**——自动压缩时**模型写结构化小结**进摘要卡，**模板固定字段与原文抽出的证据指针原样保留**（质量尺子照常适用），模型自己编的**指针样／条款样行一律剔除**，**最近原文按 token 预算** `compact_keep_tokens`（**出厂 15000**，与 OpenCode 的 `keep.tokens` 同量级）保留，**只在切点真的前进时才再花一次模型调用**，**手动压缩仍不调模型**；⑦**子 Agent 后台并行**——子任务**先派到后台线程**，父 Agent 同轮其它动作并行，**轮末收回执**（回执形状不变，子任务面板照常按回执显示状态）。
- **被替换的旧口径**（点名）：v51 第 51.6 节第 1 款「**子 Agent 后台并行：还没有**」→ **作废**（改为第 53.6 节的同一轮内并行口径；**完整的"另起一轮收回执"仍未做**）；此前「搜索只有一个来源」「失败熔断＝全部熔断」「压缩只留模板卡」三处默认行为**逐一被替换**。
- **落点**：新增 `src/apcore/search.py`（多源搜索与故障转移的**唯一出处**）；改 `src/apcore/tools.py`（`web_search` 走多源、`_spill()` 原子写）、`src/apcore/graph.py`（熔断记账 `tool_signatures`、只读并行、后台委派、收尾兜底、压缩两段式与模型小结）、`src/apcore/memory/assemble.py`（日期注入）、`src/apcore/memory/compress.py`（摘要卡加小结、token 预算保留区）、`src/apcore/settings.py`（两个新上限）、`config/budgets.yaml`（两个新上限值）；新增回归 `tests/test_opencode_alignment_2026_12_17.py`；改写 `tests/test_compress_quality.py`。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v53**（新增第五十三节 53.1–53.10；第 51.6 节第 1 款点名作废），`docs/contracts/README.md` 索引同步；`DEVELOPMENT.md` 升 1.130。
- **读数**：新回归 `tests/test_opencode_alignment_2026_12_17.py` **13 项全过**；定向合跑（压缩四份＋子 Agent 两份＋新回归）**44 项全过**；**实测读数**——中文查询走 360 得「2026 广马定档 12 月 20 日」，外文查询走必应得 opencode.ai 官网，搜狗／Mojeek／Brave／DDG Lite 本机不可用（已如实记进回执）；**全仓回归** `pytest tests -q` → **2428 passed、9 failed、5 errors**（20 分 19 秒）——其中 **1 项失败是本轮改动造成的、已修**（`cli.py` 里 doctor 用的压缩替身签名没跟上 `compress()` 新增的 `keep_tokens/summary_text/start`；补齐后复跑 `tests/test_constraints.py` **12 passed**），其余 8 failed ＋ 5 errors **与既有基线逐项相同**。
- **本轮明确不做**：**完整的「子 Agent 后台投递」**（派出去后父 Agent 另起一轮收回执，需后台注册表＋新消息注入机制，且要保住子任务面板按回执 JSON 显示状态）、**「超时后回填后台结果」**、阶段三评测集（I00）、角色级 Agent 拆分。
- **仍未验收**：所有者尚未亲自在界面上复测；真实客户数据联调与人类第三方独立审核至今未发生；**未部署、未推送**。

**2026-12-17 晚 裁决一改写（派不派子 Agent 由 Agent 自己按触发条件判断）＋ 修复合并轮的回归（上一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：所有者当晚两条——①「我不认为开子 Agent 是要给到用户来决定的，而是 Agent 自己来决定，有之前我们探讨过的几个触发条件」；②「关于马拉松话题的这个问题，究其原因是因为什么才导致这个结果的呢……你可以借鉴一下（OpenCode 的做法），以此来优化 One Agent」。
- **查证（用运行记录，不靠推断）**：2026-12-17 下午「我今年要跑广州马拉松，你告诉我我应该怎么穿搭」那一轮：**0 次委派**（对话那一轮的只读联网工具集里**没有**委派入口，"该派就派"执行不了）、51 次模型调用全是同一个模型、103 次工具调用里 **51 次返回内容与之前完全相同**（18 组重复）、**最终没有交付答案**（14:08:45 界面超时，后台连续 27 次 `TimeoutError`，14:09:35 仍在读网页）。另有上一轮（合并工作目录）引入的实现回归：工作目录口径改成三个返回值后调用处还按位置取 → 后台线程抛 `IndexError` 死掉 → 这一轮永远停在「进行中」。
- **口径**（契约 **v52 第五十一节、第五十二节**）：①**要不要派子 Agent，由 Agent 自己按触发条件判断**——能拆成独立、边界清楚、能单独验证的子任务（或其中一块要查很多资料、自己做会撑爆）就派；小到一步做完、派出去反而更慢、关键信息只在自己手上就不派；**界面里没有这个开关**；**用户明说不派／要派就照办**（服从，不是决定权）；触发条件每轮进系统层；②**选项必须真的在**——对话那一轮的默认工具集纳入 `delegate_task`（Plan 模式仍不委派）；③**这一轮不会永远停在「进行中」**——后台执行里出的任何错都落终态（"执行失败"＋原文），并在同一租户作用域记账。
- **被替换的旧口径**（点名）：v50 第四十九节第 49.1 节的「**默认派**」「用户没说＝默认（自动派）」→ 改为「**Agent 按触发条件自判**」，用户那一栏从"决定权"降级为"服从"；v15 第十五节第 15.1／15.7 节的「只读联网这一套里**没有**委派」→ 改为「**有**委派入口（Plan 模式除外）」。
- **落点**：改 `src/apcore/delegation_policy.py`（口径文本改写）、`src/apcore/tools.py`（`TOOL_SETS[readonly_network]` 纳入 `delegate_task`）、`src/apcore/service.py`（工作目录直接传目录本身＋后台线程异常护栏）；新增 `tests/test_service_background_failure.py`；改写 `tests/test_owner_decisions_2026_12_17.py`、`tests/test_workbench_tool_autonomy.py`。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v52**（新增第五十一、五十二节；第四十九节第 49.1 节与第十五节第 15.1／15.7 节点名改写），`docs/contracts/README.md` 索引同步；`DEVELOPMENT.md` 升 1.129。
- **读数**：新回归 `tests/test_service_background_failure.py` **1 项全过**（撤掉护栏时该用例失败）；改写回归 `tests/test_owner_decisions_2026_12_17.py`（裁决一的断言按新口径改写）与 `tests/test_workbench_tool_autonomy.py`（只读联网工具集现在有委派入口）；定向合跑 **61 项全过**；**全仓回归 `pytest tests -q` 2416 passed、8 failed、5 errors**（17 分 31 秒）——那 8 项失败与 5 个错误**全部是改动前既有的**（两组"进程中途退出"恢复用例的子进程 `PYTHONPATH` 只给 `src`；MCP 演示服务器起不来），与基线逐项相同，**本轮没有新增失败**；此前会挂死的 `tests/test_sdk.py::test_local_client_runs_and_waits` 现在**通过**；`scripts/check_development_docs.py` **PASS**、`tests/test_development_docs.py` **9 passed**。详见 `docs/eval/one-agent-upgrade/I13/RESULTS.md` 第 5 节。
- **本轮明确不做**：**子 Agent 后台并行**（OpenCode 那种"全新上下文、始终后台跑"；现行委派仍是同步的）；**同一次复盘列出的其余优化项**（搜索多源与故障转移、"结果没变化"的重复调用熔断、收尾保底、压缩改模型摘要并保留原文、系统层注入当天日期、超时后回填后台结果）——**属口径级改动，等所有者圈定范围**；阶段三评测集（I00）、角色级 Agent 拆分。
  ↑ **这段已被本文件最上面一条取代**（所有者当晚圈定范围并要求「按照 OpenCode 的来改」）：那五项**已实现**，"子 Agent 后台并行"改成了**同一轮内并行**；**「超时后回填后台结果」仍未做**。
- **仍未验收**：所有者尚未亲自在界面上复测；真实客户数据联调与人类第三方独立审核至今未发生；**未部署、未推送**。

**2026-12-17 晚 两个工作目录已合并成一套（一个项目只有一个工作目录；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：所有者原话「**One Agent 有 2 个工作目录，我希望合并在一起，不要再分开，避免时间太久合并成本提高**」。查证：上一轮把"没绑目录不卡住"落成"落默认目录＋随时可迁"，而"迁"当时定的是**复制**（源目录保留）——两条合起来就是**两个目录并存**：同一份产物在磁盘上两处各有一份，每多一次这样的操作以后合并成本就更高。所以这一轮不是再修一个 bug，而是**把口径合成一条**。
- **口径**（契约 v51 第五十节 50.1–50.5）：①**一个项目只有一个工作目录**——登记了就用它，没登记就用用户目录下的默认位置 `文档/One Agent/<项目名>`（**这个位置就是它的工作目录**，不是"另一套"）；②**换位置是搬家，不是复制**——把现有内容**移动**过去（目标已有的同名文件**不覆盖**、跳过并如实报给用户），源目录搬空后**删掉**，磁盘上永远只有一份产物；③**登记的目录不在盘上了，在同一个路径重新建起来**（不另开一处），照常干活并告知；④**告知文案与目录准备同一次算出**（目录刚被重建好时，事后再看就是"一切正常"，主人就不知道刚才那个目录被删过又被建回来了）。
- **被替换的旧口径**（点名）：v49 第四十八节标题与 v50 导语的「只有一个概念、**两种取值**」→ 改为「一个项目只有一个目录」；v50 第 49.2 节的「目录没了→**落默认产物目录**」→「**在原位重建**」；v50 第 49.2 节的「**复制**过去、源目录**保留**」→「**搬家**、原位置不留副本」；叫法「默认产物目录」→「**工作目录**」。
- **不变的部分**：「**绝不落在产品仓库根**」仍然有效；「**没绑目录不卡住**」仍然有效（不卡住 ≠ 有两个目录）；「不许抢别个项目已登记的目录」仍然有效；「客户自己的文件在哪」仍是另一回事（没登记目录时读不到客户资料）。
- **落点**：改 `src/apcore/workbench/artifacts.py`（单一目录口径＋原位重建＋重建记录、`move_workspace()` 搬家替代 `migrate_default_workspace()`）、`src/apcore/projects.py`（`bind_project_folder()` 搬家语义，返回三元组）、`src/apcore/service.py`（`_workspace_of()` 同一次算出目录与告知、`_resolve_workspace()` 三元组）、`src/apcore/contract.py`（`migrate` 默认 `True`、结果加 `skipped`）、`src/apcore/workbench/project_api.py`（`workspace_path`、结果加 `skipped`）、`src/apcore/workbench/auto_push.py`、`src/apcore/tasks/{continuation,repair,supervision,intake_lookup}.py`、`desktop/ui/src/pages/projects.tsx`（「工作目录」面板＋「搬到这个目录」）、`desktop/ui/src/store/workbench.ts`。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v51**（新增第五十节；第四十九节第 49.2／49.6 节按新口径改写并点名替换），`docs/contracts/README.md` 索引同步；离线 OpenAPI 快照重导出（44 条路径）；`DEVELOPMENT.md` 升 1.128。
- **读数**：改写回归 `tests/test_owner_decisions_2026_12_17.py`（新增「一个项目只有一个目录」「两套说法作废」，迁移用例改为搬家）、`tests/test_workspace_resolution.py`（目录没了→原位重建）、`tests/test_workbench_projects.py`（告知断言改「工作目录」）；前端 `typecheck` 与 `vite build` 通过；`scripts/check_development_docs.py` **PASS**、`tests/test_development_docs.py` **9 passed**；**全仓回归读数见 `docs/eval/one-agent-upgrade/I13/RESULTS.md`**。
- **本轮明确不做**：**历史项目在 `文档/One Agent/` 下已有目录的人工归并**（本轮只保证往后不再产生第二份，哪一份为准要人定）、阶段三评测集（I00）、角色级 Agent 拆分。
- **仍未验收**：所有者尚未亲自在界面上复测；真实客户数据联调与人类第三方独立审核至今未发生；**未部署、未推送**。

**2026-12-17 所有者的四条裁决已落地（默认派子 Agent／没绑目录不卡住／文件缺失按责任分流／报错原样透出；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：所有者 2026-12-17 直接给了四条裁决，四件都是"产品现在做不到、但主人希望它做到"的事：①**派子 Agent 默认化**（参考 OpenCode：主 Agent 主动派子 Agent，不自己一口气干完；用户明说不要派／要派就照办）；②**没绑目录不卡住**（落默认产物目录＋告知＋随时可迁，**不再 403**）；③**不存在文件按责任分流**（人指定→交人决定；LLM 自己指定→产品自己修）；④**服务商与 LLM 报错原样透出**（不许转义掉原文）。
- **口径**（契约 v50 第四十九节 49.1–49.8）：①**默认派**——遇到独立、边界清楚、能单独验证的子任务就派；用户明说"不要派"就这一轮不派（工具层拦住委派，不静默换个角色继续干），明说"要派"就得派；角色仍从受控选项目录里选、客户不注册角色、只读角色自动放行／会改文件的角色要人点头；口径进**系统层**每轮都带；②**没绑目录不卡住**——没绑目录或登记的目录已不在盘上，一律落用户目录下的默认产物目录、**照常干活**、并**告知**「落在哪儿、怎么迁」；材料调取仍做不了（客户自己的文件读不到）但**不挡任务**；用户想迁有**换/绑目录**入口，默认目录里的文件**复制**过去（同名不覆盖、源目录保留）；**绝不落产品仓库根**这条原则不变；③**文件缺失按责任分流**——人点名指定的路径交人决定（不静默改路径），执行中自己指定的路径产品自己修（唯一候选时自动改用并说明改用了哪个，**有歧义不猜**、只把候选列出来）；④**报错原样透出**——失败详情前置「服务商/模型原始报错：<原文>」，分类只作附加信息；停下时给主人看的那句里也有原文（`stop_note` 不再置空）。
- **被替换的旧口径**：上一轮「**目录没了＝明确拒绝**」（契约 v49 第四十八节）**作废**——现为「落默认产物目录＋告知＋随时可迁」；第四十八节已相应改写。
- **落点**：新增 `src/apcore/delegation_policy.py`、`src/apcore/file_origin.py`、`src/apcore/file_repair.py`；改 `src/apcore/memory/assemble.py`、`src/apcore/runtime_ctx.py`、`src/apcore/graph.py`、`src/apcore/tools.py`、`src/apcore/modelcall.py`、`src/apcore/workbench/artifacts.py`、`src/apcore/service.py`、`src/apcore/contract.py`、`src/apcore/projects.py`、`src/apcore/api.py`、`src/apcore/workbench/project_api.py`、`src/apcore/tasks/{continuation,repair,supervision,intake_lookup,intake_sessions}.py`、`src/apcore/workbench/auto_push.py`、`desktop/main.cjs`、`desktop/ui/src/store/workbench.ts`、`desktop/ui/src/pages/projects.tsx`、`desktop/ui/src/components/chat/chat-panel.tsx`。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v50**（新增第四十九节；第四十八节的"目录没了明确拒绝"按 49.2 改写），`docs/contracts/README.md` 索引同步；离线 OpenAPI 快照重导出（44 条路径）；`DEVELOPMENT.md` 升 1.127。
- **读数**：新回归 `tests/test_owner_decisions_2026_12_17.py` **18 项全过**；改写回归 `tests/test_workspace_resolution.py`（按新口径重写 5 项）与 `tests/test_workbench_projects.py`（旧"未绑目录被 403"用例改写）；前端 `typecheck` 通过；**全仓回归 `pytest tests -q` 2411 passed、8 failed、5 errors**（22 分 07 秒）——**8 项失败与 5 错误全部是改动前既有失败**（两组"进程中途退出"恢复用例的子进程 `PYTHONPATH` 只给 `src`、拿不到 `site-packages`；MCP 演示服务器起不来），上一轮读数里的另 2 项失败是本轮改动暴露的**真问题**并已当场修掉（离线 OpenAPI 快照过期→已重导出；"未绑目录被 403"的旧回归与新口径冲突→已按新口径改写）；`scripts/check_development_docs.py` **PASS**、`tests/test_development_docs.py` **PASS**；详细读数见 `docs/eval/one-agent-upgrade/I13/RESULTS.md`。
- **本轮明确不做**：**阶段三评测集 12→20 条并跑「父 Agent 自己动手 vs 派子 Agent」对照**（I00，仍卡所有者四条裁决）、**角色级 Agent 拆分**、契约第 198／236 行历史条款原文的改动。
- **仍未验收**：所有者尚未亲自在界面上复测本轮四条；真实客户数据联调与人类第三方独立审核至今未发生；**未部署、未推送**；付费真实模型评测由所有者统一跑。
- **接下来**：等所有者把阶段三那四条裁决给下来即可开工 I00；迁移语义若要改成"搬走而不是复制"，改 `artifacts.migrate_default_workspace()` 一处即可。

**2026-12-16 工作目录口径统一已落地（真缺陷修复轮；上一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：所有者 2026-12-16 问「One Agent 是不是有 2 个工作目录、需不需要／能否合并」。查证结论：**只有一个概念、两种取值**——项目目录／默认产物目录（`用户目录/文档/One Agent/<项目名>`）是同一个概念的两种情况；运行数据根（发行版 `%USERPROFILE%\.one-agent`、开发期仓库 `.agent`）是**产品自己的数据**，不是工作目录，**不合并**。顺手查出一条**真缺陷（第三条落点）**：早先有几处判"项目目录可用"写成 `Path(project.root).is_dir()`，项目没登记目录时这个值是**空串**，而 `Path("")` 在 Windows 上解析成**进程当前所在目录**（已实测＝`F:\projects\oneagent-ui`）——于是工作目录会算成**产品仓库根**（开发期）或安装目录（发行版），主人在产品自己的代码仓库里看到自己的产出。
- **口径**（契约 v49 第四十八节 48.1–48.6）：①**两件事分清**——**任务的工作目录／产物落点**＝项目目录或默认产物目录（`workbench/artifacts.workspace_root()`／`workspace_for()`）；**客户自己的文件在哪**＝项目登记的真实目录（`bound_root()`），没绑目录就是**没有**；②**任务侧一律走产物落点口径**（不再各写各的），**材料调取**仍走客户目录那一侧——没绑目录**明确拒绝**且说的是人话；③**第三种落点消除**——项目在、目录已不在盘上→**明确拒绝**（`project_directory_unavailable` 或 `ServiceError`），不许把空目录当"没项目"再退到程序当前所在目录；④**一处口径冲突改正**：`tasks/service.py::_workspace` 仍按"必须有项目目录"拒绝未绑目录项目，与第 21.4 节及既有回归 `test_project_without_a_folder_uses_the_default_workspace` 冲突——现改为与产物落点一致（未绑目录项目在默认产物目录里一路跑到交付）；⑤**被替换的旧说法**：上一轮我口头说「任务侧五处应改为拒绝未绑目录项目」**作废**，正确口径是「**与产物落点一致**」。
- **落点**：`src/apcore/workbench/artifacts.py`（两套口径的唯一出处）、`src/apcore/tasks/{continuation,service,repair_evidence,intake_lookup}.py`、`src/apcore/verification/{automation,check_dispatch}.py`、`src/apcore/workbench/auto_push.py`、`src/apcore/service.py`、`src/apcore/graph.py`（说明文字）、`desktop/ui/src/pages/tasks.tsx`、`src/apcore/static/task-workbench.js`。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v49**（新增第四十八节；48.3 写明与既有条款的关系与两处澄清——契约第 198 行、第 236 行的历史条款**原文未改**，按 48.3 分两句读），`docs/contracts/README.md` 索引同步；`DEVELOPMENT.md` 升 1.126。
- **读数**：新回归 `tests/test_workspace_resolution.py` **11 项全过**；既有守门人 `tests/test_workbench_auto_push.py` 等 **49 项全过**；前端 `typecheck` 通过；**全仓回归 `pytest tests -q` 2393 passed、8 failed、5 errors**（30 分 37 秒）——**那 8 失败与 5 错误全部是改动前既有失败**（两组"进程中途退出"恢复用例的子进程 `PYTHONPATH` 只给 `src`、拿不到 `site-packages`；MCP 演示服务器起不来），**已用 `git stash` 撤掉本轮改动逐条对照基线，结果完全相同**；`scripts/check_development_docs.py` **PASS**、`tests/test_development_docs.py` **9 passed**；详细读数见 `docs/eval/one-agent-upgrade/I12/RESULTS.md`。
- **本轮明确不做**：**阶段三评测集 12→20 条并跑「父 Agent 自己动手 vs 派子 Agent」对照**（I00，仍卡所有者四条裁决）、**角色级 Agent 拆分**、界面新功能。
- **仍未验收**：所有者尚未亲自在界面上复测本轮；真实客户数据联调与人类第三方独立审核至今未发生；**未部署、未推送**；付费真实模型评测由所有者统一跑。
- **接下来**：等所有者把阶段三那四条裁决给下来即可开工 I00；本轮的两处历史条款（第 198／236 行）是否改原文，等所有者一句话。

**2026-12-16 评测集设计与最佳实践调研已落盘（研究轮；上一轮；同一分支 `feature/workbench-ui-layout`；**本轮未改任何产品代码**）**：
- **做什么**：所有者 2026-12-16 要求「对于 One Agent 的核心目标主旨，以及我们建立评测集要达到的目标，做个调研——评测集的好评论文以及最佳实践是怎样的，有哪些值得参考借鉴」。本轮用**五角色研究团队**做外部证据调研（PM 拆解 → Expert 领域深挖／Explorer 跨学科反直觉 → Critic 批评复核 → Synthesizer 合成），**只出文档**。
- **产出**：`docs/research/2026-12-16-评测集设计与最佳实践调研.md`（文档 ID `EVAL-SET-RESEARCH` 0.1；12 章 + 105 条参考文献 + 「本次调研未做的事」）；`DEVELOPMENT.md` 升 1.125、版本清单新增一行；上游共享报告在 `.scratch/research/`（不入库）。
- **三条最重要的结论**：①**新增 8 条与其后对照，最该先补的不是「题」而是「判据可信」与「结论形式」**——主流基准审计显示 10 个基准里 7 个结果有效性不合格、7 个任务有效性不合格、相对误差最高达 100%；OpenAI 用 93 名开发者／1,699 条样本／3 人独立标注剔除了 **68.3%** 的样本；**判断类任务没有自动 oracle**，等价物是「人工黄金交付样例 ＋ 关键判据点清单 ＋ 假交付变异体」——8 条不配这三件套，等于把「不可判」换成「不可信」（⚠️）。②**20 条、每题跑 1 次的同任务对照在统计上只能证伪、不能证成**——精确 McNemar 检验下真实检出概率 15.1%／58.4%／53.2%／97.9%（自算 🔬），量表内部一致性 12→20 条由 0.39 升到 0.51、相对误差 78.3%→69.8%；**「两个架构差不多」「派子 Agent 更好」这两类结论这次都拿不出来**；建议把结论改成「是否达到事先写死的委托标准」的合格判定形式（⚠️）。③**扩到 20 条提高的是题目层面的信息量、不会提高单次运行的可重复性**；成本改按「每解决一题」记账，人工监督负担与自主准确率并列写（⚠️）。
- **被复核推翻并已改正的两处说法**：①「≥6 个方向一致的不一致对才显著、且不一致对越多越难显著」——**方向讲反了**（精确检验下 9:1 的 10 个不一致对 p=0.0215 已显著、5:1 时 p=0.219 不显著）；那条规则是真实拒绝域的更严子集，**只漏报不误报**，故原检出概率表是**下限**（真实检验下为 15.1%／58.4%／53.2%／97.9%），结论方向不变但更保守。②「每题平均测量误差 14.1%→10.9%」**按报告自己的公式推不出来**（应为 78.3%→69.8%），且由此得出的「所以适合做合格判定」**逻辑不成立**（合格判定的依据是判定一致性、不是内部一致性）。另有一处等级 ✅→⚠️：「模型裁判在安全风险判断上接近随机」与自己引的证据（最佳模型 74.42%）矛盾，且那篇论文测的是「模型自身识别风险」、**不是「裁判与人评一致率」——我们这个数至今 0 项测量**。
- **本轮的重大保留**：我们引用的基准判据几乎全是**自动判定**（单测通过／终态匹配／字符串匹配），而我们的题是**判断类**；这条**迁移假设本轮一次也没有被检验**（C05，⚠️）。我们的**委托标准本身不存在**，**裁判—人评一致率是 0 项测量**。
- **引用纪律与实测**：每条外部结论附**实际抓取到的**真实 URL 与访问日期，查不到就写「没查到／未核实」，**未编造引用**；Critic 实抽 21 条来源（专家标「全文」的 9 条全抽 ＋ 探索者 12 条），**37 个 arXiv 编号题录零差错、正文数字逐条命中、无致命级引用问题**，3 条正文未读到已自行标注；**合成阶段未升级任何证据等级**，Critic 降级之处已同步降级。
- **本轮明确不做**：不改产品代码与契约、不跑真实模型评测（付费评测由所有者统一跑）、不部署、不推送、**不改冻结口径**（多读数并列、缺测记未知、N=1、人工负担按自然人计时、子 Agent 花费记父任务账）——顺序平衡、加成本基线臂等需要重复运行的建议一律只作下一步建议。
- **读数**：`scripts/check_development_docs.py` **PASS**；`tests/test_development_docs.py` **9 passed**（14.81 秒）。本轮**未改任何产品代码**，全仓回归读数仍沿用上一轮的 2395 passed／0 failed。
- **需要所有者裁决的四件事**：①**委托标准与阈值由谁写、怎么写**；②**结论形式是否改成「是否达到委托标准」的合格判定**；③**判据验收是否从三点扩成「三点 ＋ 四项补充检查」**（假交付变异体、裁判—人评对齐试点并报一致率、判定一致性、被改判据题目的清单随报告公布）；④**重复次数是否在下一轮口径修订里放开**。
- **接下来**：阶段三（I00：评测集 12→20 条并跑「父 Agent 自己动手 vs 派子 Agent」对照）**等上述四条裁决后再开工**——四条都直接影响出题与判定口径（尤其①与②决定结论写成什么形式）。已核实的现状：`docs/eval/one-agent-upgrade/I00/cases.json` 仍是 12 条；`M1/READINESS.json` 显示 12 条目标效果**全部为「未评估」**（这套集子从未跑过真实模型）；`src/apcore/eval/task_readiness.py` 把「正好 12 条、编号固定、覆盖 G01–G08」写死，**扩到 20 条须一并改这处口径、其回归、样本目录检查与对应契约**。

**2026-12-16 经验闭环已落地（阶段二）（上一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：所有者 2026-12-16 拍板的「下一阶段三件事」之第②件——把知识层从「只有验证与发布」补成**闭环**：**提报 → 试用 → 验证 → 发布 → 撤回**五段在产品里真的跑得通，界面上也有入口。上一轮（阶段一）补的是「有哪些子 Agent 可以派」，知识层这边仍然是断的：没有面向人的**提报**入口，也没有「拿这条经验去试」这件事——一条经验从「有人想到」到「值得发布」之间没有中间证据。
- **口径**（契约 knowledge.md **v6**）：①**提报是人工动作**（要人点头，模型与客户端触发不了；做法要人自己写）；②**来源要追得到已记录的事实**（指不到就不入库，失败证据写进已证伪清单，只追加），**来源留空时产品兜底**——取该任务最近一次**已结束**的运行（没跑完的运行不当来源）；③**范围由产品算**（范围＝来源任务所属的项目，调用方不能自己写）；④**试用是显式指派**（人把候选交给某个任务；**这次试哪一条由模型在目录里选**，固定选项集不许临场组装）；⑤**试用五道门**（候选存在、没处在生效的撤回之下、处于「已提出／已评估」、试用任务存在、**试用任务不等于候选自己的任务**、试用任务的项目在候选适用范围之内）；⑥**正文是快照**（登记试用与采用事实各留一份原文与摘要）；⑦**读数由产品自己算**（交付检查有结论后产品补记：通过／未通过／未知，**缺测记未知**不冒充通过，补记失败不掀掉交付结论）；⑧**撤回即刻生效**（撤回之后不再有新的试用、不再进新的模型/工具派发，历史一概保留）；⑨**已评估的候选可以再试一次**（只追加读数，不再改状态）。
- **落点**：`src/apcore/knowledge/trials.py`（新：试用登记与采用事实两个只追加记录）、`src/apcore/knowledge/validations.py`（新：读数的自动来源）、`src/apcore/knowledge/registry.py`（试用与采用的判定、读数与追加 helpers）、`src/apcore/knowledge/sources.py`（来源留空时的兜底）、`src/apcore/knowledge/workbench.py`（两个操作入口与两个读取视图）、`src/apcore/knowledge/api_models.py`、`src/apcore/api.py`（4 条新路由）、`src/apcore/capabilities.py`（试用项只登记给被指派的那个任务）、`src/apcore/tasks/planner.py`／`orchestrator.py`（按任务建目录、真的用上了写采用事实）、`src/apcore/verification/automatic.py`／`src/apcore/tasks/service.py`（交付检查后补记读数）、`desktop/main.cjs`、`desktop/ui/src/store/workbench.ts`、`desktop/ui/src/pages/knowledge.tsx`（提报表单、试用面板、试用记录）。
- **契约**：`docs/contracts/knowledge.md` 升 **v6**（新增提报、试用、读数自动来源三段语义；对外接口新增 2 条操作入口与 2 条读取入口，只增不改）、`docs/contracts/knowledge-api.md` 升 **v2**（接入手册，10 条路径）、`docs/contracts/README.md` 索引同步。
- **读数**：新回归 `tests/test_knowledge_experience_loop.py` **27 项全过**；`tests/test_knowledge_api_contract.py` 4 项全过；前端 `typecheck` 与 `build` 通过；**全仓回归 `pytest tests -q` 2395 passed、0 failed**（24 分 43 秒，阶段一与阶段二两个包的未提交差异一起跑；输入与三问见 `docs/eval/one-agent-upgrade/I10/RESULTS.md`）；`scripts/check_development_docs.py` PASS。
- **本轮明确不做**：**评测集 12→20 条并跑「父 Agent 自己动手 vs 派子 Agent」对照**（阶段三／I00）、**角色级 Agent 拆分**、**自动提炼经验**（提报是人工动作，不新增自动提炼的授权面）。
- **仍未验收**：所有者尚未亲自复测本轮；真实客户数据联调与人类第三方独立审核至今未发生；**未部署、未推送**；付费真实模型评测由所有者统一跑。
- **接下来**：阶段三评测集 12→20 条并跑「父 Agent 自己动手 vs 派子 Agent」对照（读 `docs/eval/one-agent-upgrade/I00/`）。

**2026-12-16 受控选项目录与角色运行时化已落地（阶段一）（上一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：所有者 2026-12-16 拍板的「下一阶段三件事」之第①件——子 Agent 的角色从「三个写死的字符串」变成「**产品自有的固定选项集**」，由模型在目录里**选**（不许临场自由组装）；**审批口径落到角色能力**。上一轮（v47）把子 Agent 的能力基线补齐了（能联网、能写文件、能读文档读图），但角色**还是写死的三个**（编码／评审／测试），只有写代码这一类活用得上；企业客户的活（查行业数据、做分析、写报告）落不到任何一个现有角色上——要么硬塞给编码角色（权限太大），要么不委派（主 Agent 自己扛，上下文撑不住）。
- **口径**（契约 v48 第四十七节 47.1–47.6）：①**客户不注册角色**，目录是产品自有的固定选项集，One Agent 现场做当下最优决策、交客户审批；②**由模型在目录里选**（委派工具的角色参数是**枚举**，模型看到的就是目录里那几个选项，不许临场自由组装——所有者定的通用原则：凡有固定选项集，由 LLM 选）；③**目录里没有的角色直接拒**，不静默换成别的角色（换角色等于换了一件事，主人点头的点会对不上），并把可选项列出来；④**六个角色**：编码、评审、测试、调研、数据分析、文档撰写；⑤**会不会改文件由工具表推导**（工具表里有写文件能力即算会改，不另设开关，两处永远一套说法）；⑥**审批按角色能力**：只读角色（评审／调研）这次委派**自动放行**，会改文件的角色（编码／测试／数据分析／文档撰写）这次委派**要人点头**，点头后写入授权才随这次委派进子任务（授权只落在子任务里，父任务自己写文件照样要点头）；⑦**「记住」机制不变**（第 32.1 条既有机制，主人对「派子任务」点了记住之后同类不再问，本轮不新增）；⑧**场景与租户的收放优先**，禁止是粘的；⑨**角色登记进能力目录**（此前没有这一类），一个角色一条、入参里角色固定成那一个、可用性问的是产品自己的委派口径、**不新增权限来源**；⑩**本轮角色不进计划编排器的可选步骤**（能力目录看得见有哪些子 Agent 可派，委派仍由主 Agent 通过委派工具走）；⑪**预算与轮次上限出厂有界**（编码 12／评审 8／测试 10／调研 8／数据分析 10／文档撰写 10，改配置即改口径）；⑫**不拆角色级 Agent**（维持「一个主 Agent ＋子 Agent」，按角色拆须先有同任务双架构对照评测证明更优，沿用 M3 冻结门槛、不另设阈值）。
- **被替换掉的旧说法**：契约第 26.2 条「委派本身不再等人批」**收窄**为「**只读角色的委派**不再等人批」；写文件角色的委派重新要人点头。第 32.1 条、第 41 节、第 43 节、第 46 节均不变。
- **落点**：`src/apcore/subagents/roles.py`（受控选项目录**唯一出处**；会不会改文件改为由工具表推导的属性）、`src/apcore/subagents/contract.py`（角色常量、角色全集、委派工具入参）、`src/apcore/subagents/__init__.py`（改惰性导入：子图依赖工具层，急切导入会绕成死循环）、`src/apcore/tools.py`（委派工具改带枚举入参的结构化工具；角色不在目录里 → 回执说清拒绝原因并列可选项）、`src/apcore/sandbox.py`（按角色能力分流）、`src/apcore/capabilities.py`（角色登记进能力目录、默认关闭）、`src/apcore/tasks/service.py`（能力目录接口打开角色类条目）、`src/apcore/workbench/subtask_view.py`（三个新角色的人话名）、`config/sandbox.yaml`（委派改动态判定）、`config/budgets.yaml`（三个新角色的预算档案与上限）。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v48**（新增第四十七节 47.1–47.6；47.3 写明与既有条款的关系），`docs/contracts/README.md` 索引同步。
- **读数**：新回归 `tests/test_subagent_role_catalog.py` **13 项全过**；改写回归 `tests/test_subagents.py`（两例改用只读角色）、`tests/test_scenario_scope.py`（按角色能力分流）；定向合跑 **226 项全过**；阶段一单独跑全仓 2367 passed／1 failed（唯一失败为能力目录精确集合断言，已按新口径改写），**与阶段二合跑的全仓 2395 passed、0 failed**（见 `docs/eval/one-agent-upgrade/I11/RESULTS.md`）；`scripts/check_development_docs.py` PASS。
- **本轮明确不做**：**经验闭环**（I10）、**评测集 12→20 条并跑「父 Agent 自己动手 vs 派子 Agent」对照**（I00）、**角色级 Agent 拆分**——三件各自另起包或另等评测证明。
- **仍未验收**：所有者尚未亲自复测本轮；真实客户数据联调与人类第三方独立审核至今未发生；**未部署、未推送**；付费真实模型评测由所有者统一跑。
- **接下来**：阶段二经验闭环（读 `docs/eval/one-agent-upgrade/I10/DESIGN.md`），然后阶段三评测集 12→20 条并跑对照。

**2026-12-16 子 Agent 的能力基线与委派口径已落地（联网 + 写文件 + 三处缺陷修复）（上一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：所有者拍板三件事——①子 Agent **要能联网、要能写文件**（企业客户做数据分析、写文档、写报表不是开发活）；②**凡有固定选项集的地方由 LLM 去选**，不让 LLM 临场自由组装；③**先小步快跑**：本轮只落「联网 + 写文件 + 已知缺陷修复」，角色通用化留到下一阶段。
- **口径**（契约 v47 第四十六节 46.1–46.6）：**联网是角色的默认能力**（三个角色都能查外部资料）；**读文档与读图也是默认能力**；**写文件按角色分**——编码与测试角色能写（测试角色写测试文件），**评审角色只读不改**；**查到的外部内容只是资料**，不改变权限边界；**同路径的写串行**（并行委派时两个子 Agent 写同一个文件，一个写完另一个再写）；**委派深度是显式字段**（子图深度 ＝ 父级 ＋ 1，不再靠「字段恒为 0」碰巧成立）；**失败自动重派**（真失败再跑一趟，出厂 1 次；**被挡回不重派**——预算到线／权限不足／拿不到人，重跑还是同样结果），实际跑了几趟写进回执；**回执截断后仍是合法 JSON**；**工具轮次上限出厂有界**（编码 12／评审 8／测试 10，改 `config/budgets.yaml` 即改口径）——**这是对 v43「出厂一律不设限」的替换**（原口径等于没有成本闸门），第四十三节其余各款不变；**模型配置优先**（评测时能把几个角色指向同一个模型，不把架构差异和模型差异混在一起）；**审批口径不变**（只读自动放行，写入／外发／付费要人点头，**同类审批记住一次、之后同类不再问**——第 32.1 条既有机制已覆盖，本轮**不新增**审批机制）。
- **三处旧缺陷的实际表现（修前 → 修后）**：①**回执超长截断后不是合法 JSON**（旧口径把提示追加在 JSON 后面，读取端解析失败 → 子任务面板永远停在「进行中」）→ 现在截断后**仍是合法 JSON**（`truncated`／`truncation_note` 放进字段）；②**并行委派时两个子 Agent 同改一个文件会互相覆盖** → 现在同一路径**串行**（复用既有 `tasks/parallel.py` 的 `ResourceLocks`，不是新造机制）；③**委派深度靠「字段恒为 0」碰巧成立** → 现在深度是显式字段，判定过程可复算。
- **落点**：`src/apcore/subagents/roles.py`（三个角色的工具表与提示词——能力基线的唯一出处）、`src/apcore/subagents/delegate.py`（深度字段、失败重派、attempts）、`src/apcore/subagents/contract.py`（回执字段、合法 JSON 截断）、`src/apcore/subagents/graph.py`（写锁 `WRITE_TOOLS`／`_WRITE_LOCKS`／`_write_lock_key`、模型配置优先）、`src/apcore/settings.py`（`subagent_tool_rounds()`／`subagent_retry_attempts()`／`subagent_model()`）、`config/budgets.yaml`（`limits.subagent_tool_rounds` 出厂 12／8／10、`limits.subagent_retry_attempts` 出厂 1、`limits.subagent_models`）。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v47**（新增第四十六节 46.1–46.6），`docs/contracts/README.md` 索引同步。
- **读数**：`tests/test_subagents.py` **18 项全过**（本轮新增／改写 8 项：角色能力基线、出厂上限有界、截断后合法 JSON、深度与 attempts、失败重派、被挡回不重派、同路径写串行、两路委派区间重叠）；`tests/test_workbench_progress_visibility.py` 等定向 **85 项全过**；全仓回归读数：本机在跑全量回归时发生重启，改为**按文件名前缀分四块跑完**（合计 2355 项）——**2330 项通过、25 项失败；25 项全部为改动前既有失败**（根因：本机虚拟环境的可编辑安装指向另一个检出目录 `F:\projects\oneagent\src`，子进程导入的是那份旧代码、缺上一轮加的 `interrupted` 字段；**25 项逐项用 `git stash` 对照核实**，把这轮改动 stash 掉后同样失败，**与本轮无关**）；`scripts/check_development_docs.py` PASS。
- **本轮明确不做**：**角色运行时化**（角色不写死，改为从受控选项目录里挑、客户审批）、**经验闭环**、**非代码交付物的成品质量标准**——三件都留到下一阶段；**不拆角色级 Agent**（现有实现「一个主 Agent ＋两个子 Agent」保持不变；按「规划者／实现者／评审者」拆，须先有同任务双架构对照评测证明更优才做，沿用 M3 冻结门槛、**不另设阈值**）。
- **仍未验收**：所有者尚未亲自复测本轮；真实客户数据联调与人类第三方独立审核至今未发生；**未部署、未推送**。
- **接下来**：下一阶段三件事——①角色运行时化（受控选项目录，由 LLM 在目录里**选**、客户审批）；②经验闭环（候选经验可纠正可撤回）；③评测集从 12 条扩到 20 条，并跑「父 Agent 自己动手 vs 派子 Agent」的对照。

**2026-12-16 「按新目标重做任务」的三处缺口已落地实现（最新一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：主人交办一件多步的事，做到一半发现目标定错了——原先只能硬着头皮做完，或者从头另起一件（前面的功夫全丢）。按所有者 2026-12-16 的口径，这一条是「**按新的目标重做任务**」：**基于这个任务重新调整方案和目标**（不是回到历史上某个点重放），**做到一半的任务保留**（已做过的轮次、产物、记录都不抹掉），**改目标时正在进行的那一件停在半路、状态是「已中断」**，主人可以**删除或标记归档**。
- **这一轮补上的是上一版明说「还缺」的三样**：①**任务状态新增「已中断」这一档**——状态档位从九档变十档（`src/apcore/workbench/task_status.py`）；判据是**事实**：任务记录上记着「改目标那一刻还有一轮在跑」（`interrupted_at`），那一轮停在半路。**「已叫停」与「已中断」不是同一个词**：已叫停＝主人手动叫停那一轮，已中断＝因改目标停在半路；界面与接口两处都不共用一个说法（运行记录上另有 `interrupted` 标记把这两件事分开记）。按新目标重开一轮之后，状态自动回到那一轮的实况。②**任务归档**——日常列表只摆没归档也没删掉的，**归档任务在任务列表里单独摆一个分区**，东西都还在、随时能取消归档。③**留痕的软删**——删除只是打标记，**记录仍在库里**，能翻出来、能恢复，不是物理抹掉。
- **中途发现并解决的一个真问题**：改目标之后旧版本那一轮仍占着「这一轮还没完」的名分，**按新目标重开一轮会被挡住**——所以改目标时把在跑的那一轮停在半路（这正是 5b 能否真用的关键）。
- **改目标的入口**：仍先只保留**任务详情页的「修订任务要求」**；会话里直接说一句就重定向，**这一轮不做**（避免误触发）。
- **落点**：`src/apcore/tasks/models.py`（任务记录上的归档／软删／中断字段、运行记录上的 `interrupted` 标记）、`src/apcore/tasks/store.py`（`mark_interrupted()`／`set_archived()`／`set_deleted()`）、`src/apcore/tasks/service.py`（列表按分区过滤、归档／取消归档／软删／恢复四个动作、改目标后把在跑的那一轮停在半路）、`src/apcore/workbench/task_status.py`（第十档与判定）、`src/apcore/workbench/views.py`（对外视图露归档／软删标记；被中断的那一轮说「已中断」）、`src/apcore/api.py`（四条新入口＋任务列表的 `section` 参数）、`src/apcore/workbench/access.py`（客户身份白名单放行这四条入口）、`src/apcore/verification/automatic.py`（被中断的那一轮报「要求变了」而不是「叫停」）、`desktop/main.cjs`、`desktop/ui/src/store/workbench.ts`、`desktop/ui/src/pages/tasks.tsx`（列表页两个分区、详情页「收起来／删掉」那块）。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v46**（第四十五节补实现口径与落地口径表；状态表加「已中断」一行），`docs/contracts/README.md` 索引同步；离线 OpenAPI 快照重导出（43 条路径）后 `--check` PASS。
- **读数**：新回归 `tests/test_workbench_task_redirect.py` **5 项全过**；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；**全仓回归 `pytest tests -q` 2349 passed（14 分 36 秒）**；**窗口级验收 87 屏／87 张不同全过（新增断言 `STEP task archived`／`STEP archived section listed`／`STEP task unarchived`／`STEP task deleted`／`STEP deleted section listed`／`STEP task restored`；新增抓图 `64-task-archived-section.png`／`65-task-deleted-section.png`）**；`scripts/check_development_docs.py` PASS（开发文档清单 9 项全过）。
- **仍未验收**：所有者尚未亲自在界面上复测本轮；真实客户数据联调与人类第三方独立审核至今未发生；**未部署、未推送**。
- **接下来**：等所有者在界面上点一遍（改目标→看「已中断」、归档→看分区、删掉→看能翻回来）；会话里说一句就重定向这一条仍按上一版口径**不做**。

**2026-12-16 第四十五节按所有者新定义整节重写为「按新目标重做任务（任务重定向）」（最新一轮；同一分支 `feature/workbench-ui-layout`；**本轮只落口径，未改任何产品代码**）**：
- **所有者原话**：「如果按你描述的，我认为不是回滚了，而是重新按照新的目标做任务，这里可以基于任务重新调整方案和目标，但做到一半的任务，可以保留，只是状态仍然是中断，用户可以删除或标记 archive。」
- **据此改口径**：这一项**不再叫「回滚」**，叫「**按新目标重做任务（任务重定向）**」——**不是回到历史上某个点重放，而是基于这个任务重新调整方案与目标**；**做到一半的任务保留**（已做过的轮次、产物、记录都不抹掉）；**状态是「已中断」**。2026-12-15 那版「从那一点起开一条新的线、旧线仍可查」的口径**就此作废**。
- **四条经所有者拍板的配套口径**：①**删除是留痕的软删**（记录仍在库里、可另找入口翻出，不是物理抹掉）；②**归档不是删除**（东西都还在，只是不摆在日常列表里）；③**归档任务在任务列表里单独摆一个分区**；④**「已叫停」与「已中断」分开**（已叫停＝主人手动叫停那一轮；已中断＝因改目标停在半路）。
- **改目标的入口**：先只保留**任务详情页的「修订任务要求」**；会话里直接说一句就重定向，**这一轮不做**（避免误触发）。
- **现状（已核过代码）**：**「基于任务重新调整方案与目标」的地基已经有了**（任务详情页「修订任务要求」→ 修订页 → 提交形成新版本，`src/apcore/tasks/store.py` 的 `revise()` 记 `supersedes_revision_id`、记变更影响、任务版本 +1；界面已写明「新要求形成新版本；等待决定的旧运行不会自动恢复」）。**缺三样**：①任务状态现有九档里**没有「已中断」**（`src/apcore/workbench/task_status.py`）；②任务库里**没有归档字段**（`src/apcore/tasks` 搜 `archive` 零命中）、列表也**没有归档分区**；③**没有任务删除入口**（`src/apcore/api.py` 只有上传物／项目／凭据的删除），界面上也没有删除或归档按钮。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v45**（第四十五节整节重写为 45.1–45.5），`docs/contracts/README.md` 索引同步。
- **读数**：本轮**只改文档**（契约、契约索引、DEVELOPMENT、STATUS、本交接、开工记录）——代码、测试、窗口级验收**一律未动**（口径先行，等所有者另行拍板再排实现）。
- **仍未验收**：所有者尚未亲自在界面上复测；真实客户数据联调与人类第三方独立审核至今未发生；未部署、未推送。
- **接下来**：**按新目标重做任务**的实现（预计三块：任务新增「已中断」状态档位、任务归档字段＋列表分区、任务软删入口）等所有者另行拍板再动代码。

**2026-12-15 候选第 5 位「手动压缩＋「压过了」看得见」已落地，同轮把回滚口径落进契约（最新一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：会话的上下文是有限的，装满了会自动压缩——但主人**看不见它发生过**（什么时候压的、压掉了什么、压过之后模型还剩多少记忆）。于是有两种难受：想自己喊一声压一压只能等它到线；压完接着问，模型答得不对味，主人只觉得「它变傻了」。现在补两件：**主人自己能压**、**压过之后看得见**。
- **九条口径**（契约 v44 第四十四节）：①**手动压一次，不等水位线**——用的是**同一套压缩器**（结构化摘要那一级），不因为「还没到线」就跳过、也不另起一套算法；②**压了是有损的，但原文仍在**——压缩只换「下一轮送给模型的上下文」，**会话里的消息一条不少**（模型看不见原文，主人仍然看得见）；③**压不动就如实说**——太短、没收益、压了会丢东西都照实说，不假装压过；④**忙的时候不压**——这一轮还在跑、或正挂着你批的那一步，如实说「等它跑完」；⑤**防重复触发**——压过之后没有新内容就不再压（如实说「已经压过了」）；⑥**质量红线照旧在**——手动压缩**不豁免**（与自动压缩同一把尺子 `memory/quality.py`）；⑦**约束兜底照旧**——摘掉的那段里「不许做／必须做」的话先接进约束台账再摘；⑧**不调模型**（不花模型额度）；⑨**归属判**——不是你的会话，压不了也读不到它的压缩状态（写入口只允许会话所有者本人，与「改名」同一条纪律）。
- **界面上**：会话窗口顶上（水位线旁边）多一行——没压过＝一个「压缩这段」按钮；压过了＝「这段已经压过 · 省下约 N（手动）」；**压不动就摆一句实话**（不弹看不懂的错误码）。**状态还没取回来时那一行不说「还没压过」**（那是在替后台下结论）。
- **同轮另一项（只落口径、本轮代码未实现）**：**回滚**（契约 v44 第四十五节）——所有者同意的口径是「**从那一点起开一条新的线、旧线仍可查**」：回滚不是删历史（早先那几轮仍然查得到）、已发出去的消息不改写、**文件不自动回滚**（现在只有宪法一处有快照，不是通用机制）、不是「删了重发」。
- **落点**：`src/apcore/compaction.py`（新增：手动压缩核心）、`src/apcore/workbench/compact_view.py`（新增：压缩状态与回执的形状）、`src/apcore/graph.py`（`compact_state` 通道；自动压缩也写状态）、`src/apcore/service.py`（`thread_compact_status`／`compact_conversation`／`_conversation_busy`）、`src/apcore/workbench/project_api.py`、`src/apcore/api.py`（GET/POST 两条 `/v3/workbench/conversations/{id}/compact`）、`src/apcore/workbench/access.py`（客户身份白名单）、`desktop/main.cjs`、`desktop/ui/src/store/workbench.ts`、`desktop/ui/src/components/chat/compact-bar.tsx`（新增）、`desktop/ui/src/components/chat/chat-panel.tsx`、`desktop/smoke_backend.py`、`desktop/smoke_ui.cjs`。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v44**（新增第四十四节 44.1–44.7、第四十五节 45.1–45.5），`docs/contracts/README.md` 索引同步。
- **读数**：新回归 `tests/test_workbench_manual_compact.py` 14 项全过；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；**全仓回归 `pytest tests -q` 2344 passed**；**窗口级验收 85 屏／85 张不同全过**（新增断言 `STEP conversation compact`／`STEP conversation compact note`；新增抓图 `62-conversation-compact.png`／`63-conversation-compact-note.png`）。
- **仍未验收**：所有者尚未亲自在界面上复测本轮；未部署、未推送；真实客户数据联调与人类第三方独立审核仍未发生。
- **接下来**：按已批节奏，候选前五位到此做完；**回滚（5b）等所有者另行拍板再动代码**。

**2026-12-15 候选第 4 位「待办清单＋步骤级过程可见＋子任务可见」已落地，同轮把子 Agent 各角色的工具轮次上限改成可配（最新一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：主人交办一件多步的事，界面上看不见三样东西——**Agent 自己说要做哪几步**、**这件事走到哪一步了**、**派出去的子任务后来怎么样了**。现在补三块可见性：**待办清单**（会话窗口里「Agent 的工作清单」）、**步骤**（任务详情里「步骤」一块）、**子任务**（会话窗口里「子任务」一块）。
- **四条口径**（契约 v42 第四十二节）：①**待办是 Agent 自己报的**——会话内新增「报待办清单」工具，模型每次报**全量**清单；**模型不调用就没有清单**，验收口径是「**列了看得见**」而不是「一定列清单」；②清单落在**租户自己的状态目录**、**按会话分别存放**（重启还在、不同会话各有一份），状态就待办／进行中／已完成／已取消四种，**不润色、不补写**，写不进去就如实回一句实话；③**步骤来自计划、状态来自执行痕迹**——**没有计划就没有步骤**（不摆一份编出来的清单），这一栏是**交付进度**不是内部过程，所以不带「人批准」权限也能看；④**子任务只摆真派出去的**——从会话里真实发生过的委派动作与回执里读，状态照回执说，回执读不出来就只说「已派出」。
- **不改既有放行口径**：这一轮只是让主人**看得见**——不新开通道、不改既有接口字段、不多一道审批。
- **同轮另一项（所有者定）**：子 Agent 各角色的工具轮次上限原来写死在代码里（编码 4／评审 3／测试 4），现搬到配置的 `limits` 段按角色给，**口径与其它上限字段一致（0 或负数＝不设限、正数＝具体上限）**，**出厂一律 0＝不设限**，要设具体数值由所有者告知；**与「跑飞保护」不是一回事**，跑飞保护照旧在（契约 v43 第四十三节）。
- **落点**：`src/apcore/todos.py`（新增）、`src/apcore/tools.py`（`update_todos` 工具，三套具名工具集都带上）、`config/sandbox.yaml`（登记为自动放行）、`src/apcore/workbench/{todo_view,subtask_view,task_steps}.py`（新增：三条只读出口）、`src/apcore/api.py`、`src/apcore/workbench/project_api.py`、`src/apcore/workbench/access.py`、`src/apcore/settings.py`、`src/apcore/subagents/{roles,graph}.py`、`config/budgets.yaml`、`desktop/main.cjs`、`desktop/ui/src/store/workbench.ts`、`desktop/ui/src/components/chat/{todo-list,subtask-list}.tsx`（新增）、`desktop/ui/src/components/chat/chat-panel.tsx`、`desktop/ui/src/pages/tasks.tsx`、`desktop/smoke_backend.py`、`desktop/smoke_ui.cjs`。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v43**（新增第四十二节 42.1–42.8、第四十三节 43.1–43.4），`docs/contracts/README.md` 索引同步。
- **读数**：新回归 `tests/test_workbench_progress_visibility.py` 21 项全过；`tests/test_workbench_tool_autonomy.py` 里那条「只读联网工具集」的断言按新口径改写后全过；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；**全仓回归 `pytest tests -q` 2329 passed**（上一轮 2309，本轮新增 21 项）；**窗口级验收 83 屏／83 张不同全过**（新增断言 `STEP conversation todo list`、`STEP conversation subtasks`；新增抓图 `60-conversation-todos.png`、`61-conversation-subtasks.png`）。
- **仍未验收**：所有者尚未亲自在界面上复测本轮；**角色上限的具体数值待所有者按需给**（出厂全 0＝不设限）；未部署、未推送；真实客户数据联调与人类第三方独立审核仍未发生。
- **接下来**：按已批节奏做候选第 5 位（5a 手动压缩、5b 回滚先落契约；回滚口径「从那一点起开一条新的线、旧线仍可查」已获所有者同意）。

**2026-12-15 候选第 2 位「改文件前给 diff 预览」已落地（最新一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：写文件本来就要人点头，但待批卡片上只有一句「写入文件：报告.md」——**主人点头时看不见到底要改什么**。现在待批卡片上直接摆差异：改哪个文件、改成什么样、加了几行删了几行。
- **六条口径**：①**只给参数里明确带 `path` 与 `content` 的写文件动作**——跑命令动了什么文件**不猜**；②**旧的是盘上现有的内容、新的是模型给的内容**，文件不存在就是「新建」，内容一样就是「无变化」，**换行差异不算内容差异**；③**只给项目内的文件**，项目外一律不给差异；④**给的是差异不是全文**——文件太大或是二进制就**说清为什么没有逐行差异**；⑤**算的是主人看到的那一刻**（待批清单每次读都重算一遍，不拿过期快照糊弄人）；⑥**给不出差异就照旧**，不硬凑。
- **不改既有放行口径**：还是「改文件前停一次、人点头才落盘」，这一轮只是让主人**看得见**。
- **落点**：`src/apcore/workbench/approval_diff.py`（新增）、`src/apcore/service.py`、`src/apcore/contract.py`（`FileChangeView`、`ApprovalItemView.file_change`）、`desktop/ui/src/components/chat/approval-diff.tsx`（新增）、`desktop/ui/src/components/chat/chat-panel.tsx`、`desktop/smoke_backend.py`、`desktop/smoke_ui.cjs`。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v41**（新增第四十一节），`docs/contracts/README.md` 索引同步。
- **读数**：新回归 `tests/test_workbench_approval_diff.py` 10 项全过；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；OpenAPI 快照 `--check` PASS；**全仓回归 `pytest tests -q` 2309 passed**（上一轮 2299，本轮新增 10 项）；**窗口级验收 81 屏／81 张不同全过**（新增断言 `STEP approval diff`；新增抓图 `59-approval-diff.png`）。
- **仍未验收**：所有者尚未亲自在界面上复测本轮；未部署、未推送；真实客户数据联调与人类第三方独立审核仍未发生。
- **接下来**：按已批节奏做候选第 4 位（待办清单＋步骤级过程可见＋子任务可见）、第 5 位（5a 手动压缩、5b 回滚先落契约）。

**2026-12-15 候选第 3 位「会话里的文件树」已落地（最新一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：一条会话碰过哪些文件，聚成**一棵树**摆在会话窗口里。原先这些文件散在三个地方（气泡里的附件、任务页的产物、右侧预览里临时打开过的文件），没人拼得起来。
- **三处来源合成一份清单**：①**主人上传的附件**（随断点落盘）；②**Agent 发起过的文件动作**（工具调用参数里明确带 `path` 的那几类：读文件、读文档、读图、写文件、暂存文件）；③**同一个文件只出现一条**，角色叠加（既是附件又被读过，就显示「上传 读过」）。
- **三条口径**：①**只给项目内相对路径**（项目内的绝对路径换算成相对路径；跨项目或带 `..` 的一律不露）；②**「读过」属过程明细**——只给带「人批准」权限的主体（沿用契约 v25 第 25.3 条那条纪律），**「上传」「写过」是交付物本身，谁都能看**；③**只认参数里明确带 `path` 的文件动作**——跑命令动了什么文件**不猜**。
- **另外两条**：**文件被删了仍然留在清单里并标「已删除」**（它仍然被这次会话碰过）；**换会话时文件树要清空**（留着上一条会话的文件会误导）。
- **界面上**：上下文水位线上方一行可展开的标题「本次会话的文件」＋ 数量；展开是一棵树（目录可折叠、文件带角色词：上传／读过／写过）；**点文件走现有的右侧预览**（不新造预览器）。
- **落点**：`src/apcore/workbench/conversation_files.py`（新增：聚合口径与算法）、`src/apcore/workbench/project_api.py`、`src/apcore/api.py`（`GET /v3/workbench/conversations/{conversation_id}/files`）、`src/apcore/workbench/access.py`（客户身份白名单放行这条只读入口）、`desktop/main.cjs`、`desktop/ui/src/store/workbench.ts`、`desktop/ui/src/components/chat/conversation-files.tsx`（新增）、`desktop/ui/src/components/chat/chat-panel.tsx`、`desktop/smoke_backend.py`、`desktop/smoke_ui.cjs`。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v40**（新增第四十节），`docs/contracts/README.md` 索引同步。
- **读数**：新回归 `tests/test_workbench_conversation_files.py` 9 项全过；与上下文那批合跑 17 项全过；全仓回归 `pytest tests -q` **2299 passed**（20 分 09 秒，按 `PYTHONPATH=src` 跑）；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；OpenAPI 快照重导出后 `--check` PASS；**窗口级验收 80 屏／80 张不同全过**（新增断言 `STEP conversation file tree (customer)`／`STEP conversation file tree (approver)`／`STEP conversation file opens preview`；新增抓图 `56-conversation-files-customer.png`／`57-conversation-files-approver.png`／`58-conversation-file-preview.png`）。
- **仍未验收**：所有者尚未亲自在界面上复测本轮；未部署、未推送；真实客户数据联调与人类第三方独立审核仍未发生。
- **接下来**：按已批节奏做候选第 2 位（改文件前 diff 预览），再第 4 位（待办清单＋步骤级过程可见＋子任务可见）、第 5 位（5a 手动压缩、5b 回滚先落契约）。

**2026-12-15 候选第 1 位「会话里看得见上下文占用」已落地（最新一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **做什么**：会话窗口顶上多一条水位线——**这一轮装了多少上下文、离压缩还有多远**。不做这条线，主人只能等它突然变慢或突然停下，猜不出原因。
- **三条口径**：①**用掉的**＝上一次真正送进模型的那份载荷的 token 估算（不是整段对话的原始长度——模型看不见的东西不算占窗口）；②**分母**＝真正用得上去的天花板（预算档案里的 `effective`），**不是**模型标称的窗口；③**按这一轮实际用的档案算**（换模型就换窗口）。**量不到就不显示**——不拿别的数凑一条水位线。
- **界面上**：贴着消息区上沿的一行细窄水位条 ＋ 百分比 ＋ 「已用 / 天花板」；平时淡淡地摆着不抢正文的位，鼠标移上去给全貌（离软线、离硬线各还有多远）；过了软线写「上下文偏满，已开始压缩」，过了硬线写「上下文已满，正在压缩」。
- **落点**：`src/apcore/workbench/context_view.py`（新增：口径与算法）、`src/apcore/webui.py`（`thread_usage_view`：只取载荷报告与运行凭据，不重建消息视图）、`src/apcore/service.py`（`thread_context`）、`src/apcore/workbench/project_api.py`（会话响应带这一块）、`desktop/ui/src/components/chat/context-meter.tsx`（新增）、`desktop/ui/src/components/chat/chat-panel.tsx`、`desktop/smoke_backend.py`、`desktop/smoke_ui.cjs`。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v39**（新增第三十九节），`docs/contracts/README.md` 索引同步。
- **读数**：新回归 `tests/test_workbench_context_usage.py` 8 项全过；相关 workbench 五个文件 44 项全过；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；OpenAPI 快照重导出后 `--check` PASS；窗口级验收 77 屏／77 张不同全过（新增断言 `STEP context meter`，新增抓图 `55-context-meter.png`）。
- **仍未验收**：所有者尚未亲自在界面上复测本轮；未部署、未推送；真实客户数据联调与人类第三方独立审核仍未发生。
- **接下来**：按已批节奏做候选第 3 位（会话文件树），再第 2 位（改文件前 diff 预览）、第 4 位（待办清单＋步骤可见＋子任务可见）、第 5 位（5a 手动压缩、5b 回滚先落契约）。

**2026-12-15 所有者定的「上限类字段默认不设限」已落地（最新一轮；同一分支 `feature/workbench-ui-layout`；**本轮改了产品代码**）**：
- **所有者原话**：「我同意你接下来打算的计划。我们保留limits 等字段，但可以设置为-1或0，表示不设限，默认不设限，如需要设置我告诉你。」
- **落地口径（契约 v38 第三十八节）**：①`limits` 段里的上限类字段**全部保留**；**0 或负数 = 不设限**、正数 = 具体上限、**出厂默认一律不设限**；要设具体数值时由所有者告知，改 `config/budgets.yaml` 即改口径（不用改代码）。②**四个上限出厂改成 0**：一段 40→0、一条指令总量 100→0、对话轮 16→0、自动续跑 6→0。③**两个熔断阈值**：0 或负数 = 不熔断（原来 0 只对其中一个生效，另一个仍按 3 停——现在口径统一了）。④**委派深度**出厂仍写 1（那一层是结构性限死：子 Agent 的角色工具表里本来就没有委派工具）。⑤**「对话轮不宽于任务轮」仍在**：两边都设了数值时取小的那个；有一边不设限就取另一边；两边都不设限就都不设限。⑥**不设限时界面与给模型的话术都不出现上限数字**（给模型的话改说「这一条指令不设工具调用次数上限」，免得它自己脑补一个额度又提前收工）。
- **仍然保留的闸门（要说清楚：上限只是次数，不是没有闸门）**：租户限流（默认 24 小时 200 元）、任务级预算（配了上限才生效）、失败熔断、上下文硬线、主人叫停，外加一道**跑飞保护**（图走太多步就停——这不是额度上限，是防止一条消息无限循环把磁盘和费用烧穿；上限不设限时给 2000 步，比任何合理额度都高得多）。
- **落点**：契约 `docs/contracts/workbench-multi-identity.md` 升 **v38**（新增第三十八节；同时把 v17 那条「对话轮额度收窄」按新口径改写）、`docs/contracts/README.md` 索引同步；`src/apcore/settings.py`（`limit_value` 统一口径、四个上限 getter、两个熔断 getter、`max_subagent_depth`、`recursion_budget`）、`src/apcore/graph.py`（到线判定、话术里的上限数字、两处熔断）、`src/apcore/subagents/delegate.py`、`src/apcore/webui.py`／`service.py`／`contract.py`（对外字段 0 = 不设限）、`src/apcore/static/console.html`（显示「不设上限」）、`config/budgets.yaml`。
- **读数**：全仓回归 `pytest tests -q`：**2281 passed, 1 failed**（47 分 45 秒）。唯一失败是 `tests/test_subagents.py::test_parallel_delegations_run_at_the_same_time`——并行委派耗时断言（要求 < 0.7 秒，实测 0.72 秒），**已核为既有的机器负载型抖动、与本轮改动无关**：把本轮改动 `git stash` 掉后在**原代码**上单跑同样失败（连跑两次），整文件跑 12 项全过；本轮改动不碰委派时序。改动直接相关的 `tests/test_tool_rounds.py` 与 `tests/test_workbench_conversation_framing.py` **25 项全过**，`tests/test_development_docs.py` **9 项全过**，`scripts/check_development_docs.py` **PASS**。
- **仍未验收**：未部署、未推送；真实客户数据联调与人类第三方独立审核仍未发生。
- **接下来**：按已批节奏做候选第 1 位（上下文占用显示）与第 3 位（会话文件树），再第 2 位（改文件前 diff 预览）、第 4 位（待办清单＋步骤可见＋子任务可见）、第 5 位（5a 手动压缩、5b 回滚先落契约）。

**2026-12-15 所有者追问四条的查实与答复已产出（上一轮；同一分支 `feature/workbench-ui-layout`；**本轮未改任何产品代码**）**：
- **四条追问**：①「OpenCode 是怎么做的，有设置上限吗，如何设置的，设置了多少？」；②回滚口径——**所有者同意**；③「任务的启动和任务看板，已经实现了吗？」；④「One Agent 能启动 subagents 吗？基于什么触发点启动呢？」
- **①的答复**：**OpenCode 没有"工具调用次数"上限，只有"模型步数"上限，而且默认不设**——字段是 `agents.<名字>.steps`（旧 `maxSteps` 废弃），语义"最多迭代几步，到线撤掉工具、只能文字收尾"，**主人新发消息即重新计数**；**内置 agent 都不设**，不设＝一直迭代到模型自己停或主人打断；`doom_loop`（同工具同输入重复 3 次就拦）**v1 有、v2 已移除**（官方文档明写 v2 里它不是当前 Core 权限动作）。**我们与它**：它限**步数**、默认**不限**、**每个 agent 单独设**；我们限**调用次数**、**默认有闸门**（对话轮 16／任务轮一条指令 100／一段 40／自动续跑 6）、**一套全局配置**；到线的处理思路**一致**。**建议**：先把对话轮上限**做成可配、默认仍留 16**，而不是直接抬到 32（治不了"空转"这个病根）；**待所有者拍板**。
- **②的答复**：回滚口径**已获所有者同意**——按"从那一点起开一条新的线、旧线仍可查"开工（仍先契约后代码）。
- **③的答复**：**任务启动已实现且真接上**——立项（`tasks.tsx:40`→`main.cjs:122`→`api.py:975`→`tasks/service.py:362`；另有对话里的「核对任务草案」）、**两段式启动**（"提出启动请求"→主人"放行"，放行**留档**：`task_start.py:193`）、**放行后自动推进真的在跑**（`auto_push.py:180` → `desktop.py:97` → `worker.py:78` → `tasks/continuation.py:501`）、暂停／恢复／停止／卡点自助恢复／交付验收齐备；**任务状态按事实算**，9 个状态在 `workbench/task_status.py:36-52`。**任务看板没有实现**——任务页是**单列列表**（`tasks.tsx:20`），**全前端搜 `看板|kanban|drag` 零命中**，后台也**没有按状态分组/分列的返回结构**。**另两处缺口**：①**步骤级过程看不见**（后台有 `tasks/progress.py` 与 `GET /v3/runs/{run_id}/steps`，**界面未消费**）；②**没有"一键直接启动运行"的按钮**（后台有 `POST /v3/tasks/{id}/runs`，前端无桥接）。
- **④的答复**：**能启动，触发点是"父 Agent 自己决定"**（模型自主判断，非人点按钮）——工具 `delegate_task`（`tools.py:986`），**委派本身不再等人批**（`config/sandbox.yaml:72-75` 为 allow；场景／租户可收紧）；三种角色（编码／代码评审／测试，`subagents/roles.py:44-72`，**工具按角色收窄**）；父一次派多个**同时跑**（`graph.py:1201-1214`）；**子 Agent 拿父任务当时的权限、不多不少**（`graph.py:1177-1182`），要人拍板的事**退回父级**，**父自己写文件仍要主人点头**；**子 Agent 花的记父任务预算**；**深度上限 1**；子任务回执结构化（结论／证据指针／未完成项／产出物／消耗 token）。**比 OpenCode 弱的一处**：**界面看不见子任务**——归入候选第 4 位「待办清单」一起做。
- **落点**：查实结果与三张对照表写进 `docs/eval/one-agent-upgrade/WB/OPENCODE-候选排序与前五评估.md` 第六节；`DEVELOPMENT.md` 升 **1.113**；`WB/HANDOVER.md` 补第二十五轮；`WB/DESIGN.md` 补本轮开工记录。
- **仍未验收**：**"对话轮上限是否做成可配（默认仍留 16）"仍待所有者拍板**；未改产品代码、未部署、未推送。
- **▲已被上一轮取代**：上面这条「待拍板」**已于 2026-12-15 由所有者裁决**——「保留 limits 等字段，可以设置为-1或0，表示不设限，默认不设限，如需要设置我告诉你」。现行口径见契约 v38 第三十八节。

**2026-12-15「待核实候选排序 + 前 5 位评估」已产出，待所有者 review（上一轮；同一分支 `feature/workbench-ui-layout`）**：
- **原话**：「待核实候选13条，你可以根据One Agent 的核心目标做一个排序，前5位的做一下可行性和工作量的评估，给出报给我review」。
- **本轮性质**：**只做评估，未改任何产品代码**（未动 `.py`、未动前端、未升契约版本）。
- **产出**：`docs/eval/one-agent-upgrade/WB/OPENCODE-候选排序与前五评估.md`（新建）。
- **排序依据**：`DEVELOPMENT.md` 第 1 节的核心目标链（理解需求 → 评估方案 → 规划任务 → 组织能力 → 持续监督和恢复 → 人的授权 → 验证交付 → 知识及能力成长）；并守住一条硬约束——OpenCode 是给开发者的编码工作台，我们是给个人／企业的工作委托闭环。
- **14 条完整排序**：①上下文占用显示 ②改文件前给 diff 预览 ③会话里的文件树 ④待办清单 ⑤对话压缩／快照回滚 ⑥多会话并行跑 ⑦已发出的消息能改、能重发 ⑧MCP／工具配置界面 ⑨`@` 挑文件 ⑩终端面板 ⑪命令面板／全局快捷键 ⑫附件拖拽排序 ⑬主题、字号、界面密度 ⑭斜杠命令。
- **前 5 位评估（工作量含后台＋前端＋窗口级验收＋文档）**：①上下文占用显示 **1.5–2 人日**（后台数据现成、前端一处都没有）；②改文件前给 diff 预览 **3–4 人日**（人工那条路 diff 现成，**Agent 那条路不留旧版、不给 diff**）；③会话里的文件树 **2–3 人日**（后台与文件页现成，缺「会话碰过哪些文件」的口径）；④待办清单 **3.5–4.5 人日**（**全仓没有待办工具**，价值依赖模型肯用）；⑤对话压缩／快照回滚 **5–7 人日**，**建议拆两件**——5a 手动压缩 1–1.5 人日／5b 回滚 5–7 人日（**仓库里没有回滚接口**，且与「只追加留痕」口径冲突，**先出口径文档请所有者拍板**）。前 5 位合计约 **15–20 人日**。
- **建议不追的 6 条**：斜杠命令、命令面板／全局快捷键、主题字号界面密度、流式终端面板、MCP／工具配置界面、**改写已发消息历史**（改为「追加一条更正」）。
- **建议节奏**：第 1、3 位 → 第 2 位 → 第 4 位 → 第 5 位拆开。
- **顺带改正**：上一版登记的「待核实候选 13 条」实为 **14 条**，已在 `DEVELOPMENT.md` 与本文件更正。
- **待所有者裁决两件事**：①**对话轮工具调用上限是否放宽到 32／做成可配**（本轮未擅自放宽）；②**回滚口径「从那一点起开一条新的线、旧线仍可查」是否认可**。
- **仍未验收**：所有者尚未 review 这份评估件；未改产品代码、未部署、未推送。

**2026-12-15 所有者第九轮实测两条已落地（上一轮；同一分支 `feature/workbench-ui-layout`）**：
- **两条原话**：①「点击消息正文里的文件，右侧窗口打开，再点击依次，右侧窗口打开。但2个窗口是上下位的，应该是Tab 页的方式。」；②「打开右侧侧边栏，宽度可以默认是现在的2倍，且可以拖拉调整宽度。」
- **①的改法**：右侧预览从「几格上下摞着」改成「**一排页签**」——面板顶部一排页签（一个窗口一个页签、写着窗口名、截断不换行不撑破面板），**下面只显示当前页签的那一格**；新开的窗口**自动成为当前页签**；点页签切换看哪一格；**页签自带一枚关闭按钮**（只关那一格）；关掉一页签、其余页签与窗口照旧在（第 33.4 条的「多格并存」从本节起读作「**多页签并存**」——窗口一个都没少，只是排法改了）。
- **②的改法**：展开时**默认宽度从 420 像素变成 840 像素**；**可以拖左边框调整宽度**（宽度跟着鼠标实时变）；**拖出来的宽度记住**（只存在本机界面里，不随会话、不进后台）；宽度**有上下限**（最窄 320、最宽 1600）。
- **实现上的一个要点**：三栏布局改用**行内 `gridTemplateColumns`**——右侧那栏宽度是运行时算出来的（主人拖出来的），写不进静态的 Tailwind 类名里。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v37**，新增第三十七节（37.1 多预览窗口排成一排页签／37.2 面板宽度默认加倍可以拖拉／37.3 实现落点／37.4 自动回归）；`docs/contracts/README.md` 索引同步（v36→v37）。
- **读数**：前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；`pytest tests -q -k workbench` **260 项全过**（本轮未改任何 `.py`，全仓 2278 项全过的读数仍成立）；**窗口级验收 76 屏／76 张不同，全过**（新增断言：两页签只显示一格、点页签内容会换、默认宽度不小于 700、拖动宽度跟着变、收起展开页签还在、关一格其余还在）；新增抓图 `49n-preview-tabs.png`、`49o-preview-resized.png`（已同步到 `WB/runtime-screens/`）。
- **同轮另答两问（只答、未改配置）**：①**工具调用上限怎么设定**——对话轮一条消息最多 **16** 次、任务轮一条指令最多 **100** 次、一段连续工作最多 **40** 次（用完自动开下一段）、自动续跑最多 6 次；同一工具连续失败 2 次不再调、模型接口连续报错 3 次停本轮；上限**按每条消息**算，主人回一句「继续」即新开一轮、新额度。**是否把对话轮上限放宽到 32／做成可配，仍待所有者裁决**。②**「OpenCode 有的特性我们没学全」**——已落成可逐条核对的对照清单 `docs/eval/one-agent-upgrade/WB/OPENCODE-PARITY.md`（已闭环 11 条、待核实候选 14 条、配合方式四步）。
- **仍未验收**：**所有者尚未亲自在界面上复测本轮**；真实客户数据联调与人类第三方独立审核至今未发生；未部署、未推送。

**2026-12-15 所有者第八轮实测五条已落地（最新一轮；同一分支 `feature/workbench-ui-layout`）**：
- **五条原话要点**：①「不允许上传同一张图片和同一个文件，OpenCode 会给一个提示：此文件已上传。」；②「图片不需要在上面显示文件名，而是只显示缩略图，而是鼠标移上去浮窗显示，这样节省空间。」；③「文件上传可显示文件名，第 2 行显示文件类型，鼠标移上去浮窗显示文件全路径。」；④「上传图片和文件后，消息窗口会先显示：正在生成。过几秒才显示我刚发的消息。」；⑤「现在用户发送的带图片和文件的消息……应该显示图片或文件，点击可以放大图片查看，点击文件可以打开查看，不需要在消息正文里显示如下：（对方随这条消息附上了这些文件，请一并考虑；需要时用只读工具按路径读：……）」
- **①的改法**：**同一份内容不收第二遍**——判据是**内容摘要**（不是文件名：改名再传同一份也拒；同名但内容不同照收，按老规矩加序号另存）；后台回「此文件已上传」，界面**原样显示**这句话。
- **②③的改法**：附件区**省地方**——图片**只给缩略图**（名字藏在悬停浮窗里，点缩略图仍然看大图）；文件**第 1 行文件名、第 2 行文件类型**（按扩展名说人话），悬停浮窗里给**完整路径**（本机身份给磁盘绝对路径，远端身份只给项目内相对路径；**模型那边始终只见相对路径**）。
- **④的改法**：主人按下发送、**自己那句话立刻上屏**（不等后台往返、不等模型回话）；后台把同一条送回来时**只显示一份**。窗口级验收用一次性后台**故意拖慢 3 秒**的那次请求来证明这一点（后台还在等的时候，界面上已经有那句话）。
- **⑤的改法**：用户那条消息里**显示附件本身**（图片是小图、点得开大图；文件是文件牌、点得开预览）；正文里**不再出现**那句「对方随这条消息附上了这些文件……」——那句话是**给模型看的**（模型要靠它知道去哪儿读），**不给人看**；**附件清单仍然随目标给模型**。
- **顺带修掉两个真实缺陷**：①**主人自己的令牌传不了附件**——附件入口原先不在客户身份白名单里，点「从电脑选文件」直接回「此入口只供内部流程使用」；已放行（落点固定在项目内、项目边界不破）。②**附件清单随消息落盘、却带不出来**——读消息那一层把消息的附加字段丢了，后台回传的主人消息里没有附件清单（气泡里只剩一句话、附件不见了）；已补上（清单随断点落盘、再随消息带出）。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v36**，新增第三十六节（36.1 同一份不重复传／36.2 附件区省地方／36.3 立刻上屏／36.4 气泡里显示附件本身／36.5 实现落点／36.6 自动回归）；`docs/contracts/README.md` 索引同步（v35→v36）。
- **读数**：新回归 `tests/test_workbench_round8_attachments.py` **12 项全过**（重复上传被拒且提示「此文件已上传」／改名也算同一份／内容不同照收／客户令牌传得上去附件／完整路径只给本机身份／正文里没有那句说明／清单仍然给模型／清单随消息落盘并带得出来）；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；**全仓回归 `pytest tests -q` 2278 项全过、0 失败**（按 `PYTHONPATH=src` 跑）；**窗口级验收 74 屏／74 张不同，全过**（新增断言：重复上传看见提示、图片牌看不见文件名而浮窗里有、文件牌第 2 行是类型且浮窗里有完整路径、**后台被拖慢 3 秒时那句话已经上屏**、气泡里有小图与文件牌、正文里没有那句说明、后台回传后仍然只显示一份）；新增抓图 `18e-duplicate-upload.png`、`18f-attachment-compact.png`、`18g-message-attachment.png`（已同步到 `WB/runtime-screens/`）；`scripts/export_workbench_openapi.py --check` **PASS**（39 条路径）；`scripts/check_development_docs.py` **PASS**。
- **仍未验收**：**所有者尚未亲自在界面上复测本轮**；真实客户数据联调与人类第三方独立审核至今未发生；未部署、未推送。

**2026-12-15 所有者反馈「发图片仍然不显示缩略图」已查实并补修（最新一轮；同一分支 `feature/workbench-ui-layout`）**：
- **原话**：「你是需要重启工作台吗，我现在测试的工作台，发图片仍然不显示缩略图。」
- **查实的真因（两处叠加，不是猜的）**：①**后台按体积直接拒**——取缩略图的入口原先对**超过 2 MB 的图**回"图片太大，摆不了缩略图"；主人发的是**手机照片**（实测那张 **4.1 MB**）——于是这条入口直接拒绝（实测 HTTP 400）。②**界面静默吞错**——取不到缩略图时界面**一声不吭**，只剩一个文件牌，主人看不出**这是图**、更看不出**为什么**。（另外：后台是独立进程，代码改了**确实要重启**才吃得到；但**光重启不够**——按原口径那张 4 MB 的图照样被拒。）
- **补修的口径**：**大图等比缩小后再回**（最长边 1600 像素；不带透明通道存 JPEG q85、带透明通道存 PNG）；**缩不了才报错，且必须说清原因**（"这张图读不出来，摆不了缩略图"）；**小图照旧**；体积上限只作"缩不成的兜底"，不再是"大图一律拒"。界面上取不到时**写明「缩略图取不到」**并附原因，**不拦着附件**（照样能发出去）。
- **实测**：主人那张 4.1 MB 的图 → 缩成 **335 KB** 的 data URL（用时 0.22 s）。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v35**，新增第三十五节（35.1 大图缩了再回、35.2 界面显示原因、35.3 实现落点、35.4 自动回归）；`docs/contracts/README.md` 索引同步（v34→v35）。
- **读数**：新回归 `tests/test_workbench_round7_attachment_thumbnail.py` **3 项全过**（大图有缩略图且最长边不超限／小图照旧／坏图说清原因）；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；**全仓回归 `pytest tests -q` 2266 项全过、0 失败**（按 `PYTHONPATH=src` 跑）；**窗口级验收 71 屏／71 张不同，全过**（新增断言：种一张好几 MB 的图进项目，附件它之后**看得见缩略图**、**看不到「缩略图取不到」**）；新增抓图 `18d-attachment-big-photo.png`（已同步到 `WB/runtime-screens/`）；`scripts/export_workbench_openapi.py --check` **PASS**（39 条路径）；`scripts/check_development_docs.py` **PASS**。
- **仍未验收**：**所有者尚未亲自在界面上复测本轮补修**；真实客户数据联调与人类第三方独立审核至今未发生；未部署、未推送。

**2026-12-15 所有者第七轮实测三条已落地（最新一轮；同一分支 `feature/workbench-ui-layout`）**：
- **三条原话要点**：①「刚才让One Agent 解析一张图片，写文件的申请提了2次，即便我选择了记住我的选择。」；②「Agent 思考过程、调用功能，能否参考OpenCode 的显示样式。点击一次，是展示第一级，可以看到思考 1 秒，Shell等，再点击某条思考，会展开思考的内容。点击Shell，会显示Shell 指令，以及指令的结果。思考和Shell 内容过多时，默认显示一定高度的内容，显示不全，则可以滚动鼠标滑轮查看下面的，右侧不出滚动条（影响体验）。这一块用的是很浅的底色样式，不喧宾夺主。」；③「上传的图片，在输入框的上方，可以点击打开大图，也可以删除。」
- **①的答复与改法（查实后改，不是辩解）**：主人点的「记住」**落在「跑命令」那张卡上**——真实账本 `state/approval-habits.json` 里 `shell`＝记住了免审（自 2026-12-15 09:58:50 起自动放行），`write`＝只有五次「允许这一次」、**没有**记住。**写文件是另一类**（按类别各记各的，v32 第 32.1 条口径不变），这一点当时**卡片上没写**，而且写文件这一类的**第一枚按钮是「允许这一次」**——手一顺就点了它，于是照样被问了第二次。改法三件：卡片**写明这是哪一类**（「这一步属于『写文件』这一类」）、**写明「记住只对这一类生效（其它类别各记各的）；高危命令照样直接拒」**、并把**「以后『写文件』都不用再问我」做成显眼的一键入口且排在第一位**；另外列出**已记住免审的类别**（用中文名）。**后台放行口径不变**：记住＝这一类免审、高危命令照样直接拒。
- **②的改法**：照 OpenCode 改成**两级展开**——第一级是一条一条的条目（**思考 1 秒、Shell 0.4 秒**），点某一条才展开那一条的内容（Shell 展开**指令原文**与**执行结果**）；**一次工具调用与它的结果合成一条**（不再拆成"已发起／已完成"两行）；**用时是量出来的**（模型思考用时与工具执行用时都在执行那一刻盖在消息上，随断点落盘，没量到就不显示）；内容多了**固定高度、内部滚动、右侧不出滚动条**；这一块用**很浅的底色**。
- **③的改法**：输入框上方的**缩略图点得开大图**（会话里弹一层，不跳走）、**角上有一枚看得见的删除按钮**（点一下就去掉）。**附带修掉一个真实缺陷**：附件缩略图接口原先不在客户身份白名单里，客户身份取缩略图报 403「此入口只供内部流程使用」——已放行（只读、项目内，与文件预览同性质）。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v34**，新增第三十四节（34.1 记住作用域与一键入口、34.2 两级展开、34.3 大图与删除、34.4 实现落点、34.5 自动回归、34.6 查实结论）；`docs/contracts/README.md` 索引同步（v33→v34）。
- **读数**：新回归 `tests/test_workbench_round7_approval_process.py` **8 项全过**；`tests/test_workbench_process_view.py` 按新口径改写后合跑 **13 项全过**；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；**全仓回归 `pytest tests -q` 2263 项全过、0 失败**（按 `PYTHONPATH=src` 跑；**首跑有 1 项失败**——`tests/test_task_budget_reservations.py::test_two_real_processes_only_one_invoke_and_crash_hold_survives`，**单独重跑即过、复跑全量也过**，属跨进程额度预留用例的偶发抖动，**与本轮改动无关**）；**窗口级验收 70 屏／70 张不同，全过**（新增断言：审批卡片写明类别、「以后不问」排第一、卡片写明「记住只对这一类生效」、过程明细两级展开且展开区不出右侧滚动条、附件缩略图点得开大图删得掉）；新增抓图 `18b-attachment-thumb.png`、`18c-attachment-lightbox.png`、`49b2-process-entry.png`（已同步到 `WB/runtime-screens/`）；`scripts/export_workbench_openapi.py --check` **PASS**（39 条路径，快照已重导出）；`scripts/check_development_docs.py` **PASS**。
- **仍未验收**：**所有者尚未亲自在界面上复测本轮改动**；真实客户数据联调与人类第三方独立审核至今未发生；未部署、未推送。

**2026-12-14 所有者第六轮实测两条与第五轮追加的两问已落地（上一轮；同一分支 `feature/workbench-ui-layout`）**：
- **四条原话要点**：①「这是你读一个 word 文档向我申请的权限，这是对的吗？我不是已经同意了 Shell 权限吗？」；②「你的思考过程会重复打印两遍，这是打印和显示问题吗？」；③「我给了一个 pdf 文件，点击正文的 pdf 链接，右侧打不开……我是实际上传了 pdf 文件的。」；④「点击正文的文件链接，打开右侧侧边栏，应该有一个收缩和打开的图标，根据状态变化图标会变化，而不是关闭。因为右侧侧边栏可以同时打开多个文件或网站 url 窗口，针对每个窗口可以关闭。」
- **①的答复与改法（查实后改，不是辩解）**：那时**根本没有"读文档"这个工具**，模型解 Word 只能跑命令（`run_shell` 属"命令"类，要人批），旧口径的「记住」又**只排序不跳过**——所以主人觉得"我都同意 Shell 了怎么还问"。现在读 PDF／Word／文本走**只读工具** `read_document`、读图走 `read_image`，两者在 `config/sandbox.yaml` 里登记为**放行**，**根本不弹审批**；主人点了「允许，并记住这个习惯」之后，同类动作也**不再逐条问**（第五轮口径）。
- **②的答复与改法**：是**显示口径**的问题，不是打印的问题——过程明细数思考段时，先取全部**已闭合**的思考块，又在**同一段内容**上找"没闭合的尾巴"，同一段被数了两遍。改法：先把已闭合的整段摘掉，剩下的才是"没闭合"的那一段（模型被截断、确实没闭合时那一段**照样显示**）。用所有者真实会话的 **368 条消息复算：修前 119 段重复，修后 0**。
- **③的答复与改法（两处独立缺陷叠加）**：① 正文里的文件路径多半带反引号或写成 Markdown 链接——前者不渲染成链接、后者被当普通文字丢掉，主人在正文里**根本点不到**；② 就算点到了，右侧预览接口**只认 UTF-8 文本**，PDF／Word／图片一律回"这是二进制文件"。两条都改：反引号里的路径与指向本机文件的 Markdown 链接**都可点**；预览接口按类型分派——**文本给正文、PDF／Word 抽正文、图片给 data URL**；**项目内的绝对路径**也认（换算成相对路径），**项目外一律拒**。
- **④的改法**：右侧面板从"一个窗口"改成"**一串窗口**"——点几个文件、几个网址就开几格，**互不顶掉**；**每一格自己关**（右上角的 × 只关那一格）；**面板本身是"收起／展开"而不是"关闭"**：展开时顶上是一枚收起图标，收起后右侧留一条窄边、图标变成展开，**窗口都还在**。
- **共享模块**：新增 `src/apcore/document_text.py`——Agent 的 `read_document` 与界面预览**用同一把尺子**读文档（PDF／Word／文本），免得出现"Agent 读得出、界面读不出"。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v33**，新增第三十三节（33.1 读文档不弹审批、33.2 思考只印一遍、33.3 右侧面板窗口模型、33.4 文件链接点得开、33.5 实现落点、33.6 自动回归、33.7 查实结论）；`docs/contracts/README.md` 索引同步（v32→v33）。
- **读数**：新回归 `tests/test_workbench_round6_preview_thinking.py` **10 项全过**；第五轮那批回归与 `tests/test_workbench_files.py` 定向合跑全过；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；**窗口级验收 67 屏／67 张不同，全过**（新增断言：两格预览并存、收起后出现展开图标、展开后仍是两格、关一格剩一格、关最后一格面板消失）；`scripts/export_workbench_openapi.py --check` **PASS**（39 条路径，快照已重导出）。
- **仍未验收**：**所有者尚未亲自在界面上复测本轮改动**；真实客户数据联调与人类第三方独立审核至今未发生；未部署、未推送。

**2026-12-14 所有者第五轮实测反馈四条已落地（上一轮；同一分支 `feature/workbench-ui-layout`）**：
- **四条**：①「每条 Shell 指令都需要我审批，我认为如果我选择记住我的选择，后续的同类审批就不再需要我审核了」；②「我上传一张图片，图片的缩略图可以显示在输入框的上方，类似 OpenCode 的方式」；③「刚我发的图片让你识别，你返回：我目前看不到图片内容……本地读取附件时因中文路径编码问题失败」；④「我上传了一个 pdf 文件，One Agent 返回……受本轮工具调用上限限制，我未能把 PDF 内的正文抽取出来」。
- **①的改法（口径改了）**：v25 旧口径「记住只影响排序、不跳过审批」**作废**——点了**「允许，并记住这个习惯」**之后，**同一类动作的后续待批直接放行、不再弹审批**；按动作类别**各记各的**（记住"命令"不牵连"写文件"）；**写文件这一类也提供「记住」**；**高危命令照样直接拒**（记住不放行拒绝）；自动放行的动作在过程明细里标**「已按你的习惯自动放行」**（不静默放行）；账本在本机 `state/approval-habits.json`，**一键清空**。
- **②的改法**：附件缩略图摆在**输入框上方**——图片显示小图、其它文件显示文件牌；这条路**与模型无关**（给人看的图不必经过模型）。
- **③的改法（两处真缺陷）**：新增只读工具 `read_image`（本机 OCR 把**图里的字**读出来给模型看，并给宽高与格式）；`stage_file` 改成**看整条相对路径**（目录名是中文也复制副本），不再只看文件名——先前模型说"看不到图片"，真因是**根本没有看图的工具**＋**图像库在 Windows 上打不开中文路径**。
- **④的改法**：新增只读工具 `read_document`（抽 PDF／Word／文本正文）；对话轮的工具调用额度 8→16、30→40；`run_shell` 的提示补上**管道会覆盖退出码**、**`more` 不是这台机器的命令**、**stderr 看得见**（先前模型对着空输出反复重试，耗尽了那条消息的额度）。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v32**，新增第三十二节（32.1 记住＝后续同类免审、32.2 附件缩略图、32.3 中文路径漏判、32.4 读图与读文档、32.5 额度与命令口径、32.6 实现落点、32.7 查实结论）；`docs/contracts/README.md` 索引同步。
- **读数**：新回归 `tests/test_workbench_round5_attachments_approval.py`（记住免审／中文路径／读图读文档）全过；前端 `typecheck` 与 `build` 通过。

**2026-12-14 所有者第四轮实测反馈两条已落地（最新一轮；同一分支 `feature/workbench-ui-layout`）**：
- **两条**：①「输入框做成大框」——`+`、模式牌、模型选择都摆在框内，发送改成图标按钮（没内容时淡着点不动，有内容变可点的发送箭头，运行中换成停止方块）；②「提问窗口按参考图改卡片式」——顶部「N / M 个问题」计数 → 问题正文 → 「Select one answer」单选列表 →「Type your own answer..」自填输入 →「忽略」。
- **①的改法**：输入区改成一块大框：上半是能写多行的输入区，下半是**框内的操作行**——「＋」、模式牌、模型选择、「核对任务草案」、发送图标**全在框里**，不再散在框外；发送是**一枚图标按钮且有两态**（空态淡色不可点、有内容变实心可点）。
- **②的改法**：提问区是**一张卡片**。一个回复里可能有好几个问题——正文**按空行分块**，**带问号的块有两块及以上**时按"好几个问题"拆开，否则整条正文算一个问题；多题**一题一题答**，计数往前进，**最后一题答完才把这一轮的全部答案一次性发给后台**（不把半截答案丢给 Agent，也不为每一题单独发一次）。**审批卡片同步改成卡片式**，**「批准／拒绝」的语义不变**，也**没有「忽略」**。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v31**，新增第三十一节（31.1 输入区大框、31.2 提问卡片化、31.3 实现落点、31.4 自动回归）；`docs/contracts/README.md` 索引同步（v30→v31）。
- **读数**：前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；**窗口级验收 65 屏／65 张不同，全过**（新增断言：大框内含「＋」／模式牌／发送图标／核对任务草案、模型选择在框内、发送按钮空态不可点有内容可点、用户消息浅底右对齐、Agent 消息无底色、提问卡片「1 / 2 个问题」＋单选列表＋自填输入＋「忽略」、答完第一题计数进到下一题）；第三轮那批后端回归 `tests/test_workbench_round3_visibility.py` **8 项全过**；**全仓回归 `pytest tests -q` 2231 项全过、0 失败**（按 `PYTHONPATH=src` 跑，让子进程用本仓代码；此前那批「起子进程」的失败是因为 `.venv` 的 `.pth` 指向主工作区旧代码）。
- **仍未验收**：**所有者尚未亲自在界面上复测本轮两条**；第三轮那条「命令白名单常驻授权」仍属**建议／待拍板**，本轮**没有落地**。

**2026-12-14 所有者第三轮实测反馈六条已落地（最新一轮；同一分支 `feature/workbench-ui-layout`）**：
- **六条**：①任务启动、进度、介入都要看得见；②「Shell 每次都弹窗」，要「允许并记住这个习惯」；③中文路径不能用；④收起菜单要移到侧栏；⑤右侧要内置浏览器；⑥会话窗口排版照 Codex／OpenCode（用户的话打浅蓝／灰底，Agent 返回是开放式信息流，并显示用时与用的模型）。
- **①的查实与改法**：**机制本来就有**（放行后自动推进）；那条任务真的停住，是**计划校验把"读回自己刚写出的产物"判成越界**（授权的读范围里只有 `index.html`），而界面上**没有可点的处理办法**。改法有三：**(a)** 一次推进里**写出去的文件紧接着可以读回来**（读范围并入本次写范围，仍限这次推进自己写的那些）；**(b)** 卡点给**人话**并分两类——**不需要人决定的**（如范围判定）直接给一枚可点的「恢复这次推进」，**必须人拍板的**才指向「待我决定」；原先 `plan_file_scope_changed` 不在可自助恢复清单里、点了会被后台拒，现已列入；**(c)** **任务详情页每 4 秒自动刷新**，会话窗口里也有一条横幅写清"卡住了／自己往前跑了"。
- **②的答复口径（不改口径，只加建议）**：「记住这个习惯」今天**只影响选项排序**，**不跳过审批**（v25 第 25.1／25.2 条口径不变）；**彻底不再问属于新能力**，本轮**不默认落地**，另给一件**建议／待拍板**：给**只读命令前缀**一条常驻授权（写文件／改配置／装依赖／对外发送仍每次问），记录进本机偏好账本、可一键清掉。
- **③的查实与改法**：路径本身**允许中文**，坏的是**两处实现**——**子进程输出按 UTF-8 解码但 Windows 命令解释器输出是 GBK**（中文直接乱码）：改成先按 UTF-8 解、再按本机编码（mbcs／GBK）兜底，并给子进程显式设 UTF-8 环境；**图像库在 Windows 上读不了非 ASCII 路径**（实测按中文路径读图返回空，模型据此误诊）：新增 `stage_file` 工具，**把文件复制成纯英文名副本**到工作区暂存目录再处理。仍要如实说明：`run_shell` 仍是 Windows 命令解释器语义；直接按文本读二进制仍会乱码，**图片要先 `stage_file` 再转格式**。
- **④⑤⑥的改法**：**窗口顶部那一整行删掉**，收起开关与项目名、身份**一并搬进侧栏顶**；回复里的公开网址**默认用内置浏览器**（Electron `<webview>`）打开，另留「只看文字」页签与「用浏览器打开」，**开之前按同一把尺子校验**（只 http/https、本机与内网不取、20 秒超时，校验在主进程做）；会话窗口按 Codex／OpenCode 的做法——**用户的话是右对齐的浅蓝／浅灰底块、不带标签**，**Agent 的话不装框不加底色、是开放式信息流**，**用时与模型名贴在回复最下面**（平时淡淡、悬停加深）。
- **用时与模型的数从哪来**：在**产生那条回复的那一刻**盖在消息自己身上（`response_metadata` 里的 `apcore_elapsed_seconds`／`apcore_model`），随检查点落盘、重启后还在；用时＝这一轮从主人开口到这条回复出来的整段时间；**量不到就不显示，也不拿别的数凑**（事后推是推不准的）。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v30**，新增第三十节 30.1–30.8（任务可见性与卡点处理、审批习惯与命令授权**建议／待拍板**、中文路径与编码修复、收起菜单移到侧栏、右侧内置浏览器、会话排版与用时模型、实现落点、自动回归）；契约索引同步。
- **读数**：前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；窗口级验收与后端回归的读数见本节下方各条（**逐条如实登记**）。
- **本轮未做**：**命令类常驻授权属新能力，未落地、只给了建议**；未部署。**工作台那条【待批】（FDE 调研落盘 `F:\projects\oneagent\docs\FDE国内市场前景调研.md`）仍待所有者本人拍板**。

**2026-12-14 所有者第二轮实测反馈五条已落地（上一轮；同一分支 `feature/workbench-ui-layout`）**：
- **五条**：①思考与工具调用要排在最终结果**之前**；②会话窗口往上翻时贴着输入框上方浮出「往下的箭头」；③每条会话自带 Plan／Build 模式、随时能切；④Agent 在 Plan 模式下要写文件时的权限申请通道与「提示切到 Build」；⑤已落盘文档与公开网址可点击、在右侧面板预览。
- **改法（①②③）**：过程块从正文**之后**提到正文**之前**；往下的箭头在离底部 ≥60px 时浮出、点它平滑回到底部（失焦时平滑滚动会被节流停在中途，另加 900ms 兜底直接落到底）；模式**按会话各存一份**（记在本机），切走再切回来各用各的，没有记录的新会话固定 Build。
- **④的判断（客观结论）**：**Build 模式不缺「申请权限」这条路**——写文件本来就要停一次等人批，界面出的是**可点的审批卡片**；**真缺口在 Plan 模式**——Plan 的工具集是只读的，模型手里根本没有写文件的工具，于是**没有任何申请通道**，只能把申请写进正文，这是设计缺的一环。所以落地的是：最后一条助手回复带【待批】而当前是 Plan 时，输入框正上方给一枚可点的「切到 Build 模式继续」。Agent 那段回复**内容合格**（范围、不做的事、可回滚、验收判据、不擅自装依赖都在），**形式不对**——本该是一张审批卡片，而不是一段正文长文。另有一件**建议／待拍板**：给模型一个「申请写权限」的工具，Plan 模式也拿得到。
- **⑤的判断与改法**：界面**之前没有预留右侧面板**（不是做了没做好，是没有这一栏）；现按 OpenCode 的做法补上——回复里裸写的网址与文件路径都做成可点的，点一下在右侧面板里看内容：绝对路径由桌面端主进程读本机那个文件，项目内相对路径走后台预览接口（路径须留在项目目录里），公开网址取回网页正文（只 http/https、本机与内网不取、20 秒超时、只显示文字不执行脚本），面板另给「用浏览器打开」，也能收起。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v29**，新增第二十八节 28.1–28.5（思考与工具调用前置、往下的箭头、每条会话自带模式、落点、回归）与第二十九节 29.1–29.5（Plan 下要写文件的缺口判断与界面兜底、**建议／待拍板**：给模型一个申请写权限的工具、右侧预览面板口径、落点、回归）。
- **读数**：窗口级验收 **61 屏、61 张不同，全过**（新增断言：过程在前、往下的箭头、每条会话自带模式、Plan 下提示切 Build、文件预览、网址预览、面板可收起）；证据图 `WB/runtime-screens/49g|49h|49i|49j-*.png`；`npm --prefix desktop/ui run typecheck` 与 `run build` 通过。
- **全仓回归的读数（如实登记）**：`pytest tests -q` 本轮 **24 项失败、2199 项通过**；同一台机器上**改动前（干净 HEAD）跑同一套是 25 项失败、2198 项通过**——失败集合完全相同，且**全部是起子进程那几类用例**：本仓 `.venv` 的 `.pth` 指向**主工作区（F:\projects\oneagent\src）的旧代码**，子进程里 `model_key` 字段被旧模型判成多余字段而报错。**这些失败与本轮改动无关，本轮没有引入新的失败。**

**2026-12-14 上午所有者亲自在工作台里实测的反馈已落地（本轮；同一分支 `feature/workbench-ui-layout`）**：
- **两条反馈**：①在会话里说一句“Hello”拿到了【模型接口调用失败（1/3）】；②界面上“收起菜单就全没了、顶上摆着产品名、会话窗口里重复摆一遍项目与会话名、按钮摆的位置不符合使用习惯”。
- **根因与改法（①）**：真原原因是**上游服务商过载**（MiniMax 返回 529，“当前模型负载过载”），**不是主人的错**，也不是代码的错。但产品的表达太不友好：现在改成**自动重试**（服务商明确回了“很忙”的那几种：过载、服务商限流、服务端错误），**鉴权不对、请求本身有问题、预算用尽、本租户费用到上限不重试**；**超时与断线也不重试**（结果未知，重发可能重复扣费、重复干活）；重试用完仍失败时，对外那句说清楚是**服务商那边忙**、已自动重试过几次。
- **修改（②）**：①**左侧菜单收起时留图标栏**（收起只是让地方，入口一个不少）；②**顶部去掉产品名**；③**会话窗口里不再重复摆会话名与项目名**（面包屑已经写着），把地方让给正文；④**「核对任务草案」挪到发送按钮右侧**，**去掉会话窗口里的「新建会话」**（入口在项目页的会话列表上）。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v27**，新增第二十七节（27.1 图标栏；27.2 顶部去产品名；27.3 会话窗口减法；27.4 按钮摆位；27.5 上游过载自动重试；27.6 实现落点；27.7 自动回归）。
- **读数**：窗口级验收 **57 屏、57 张不同，全过**；新回归 `tests/test_modelcall_retry.py` 7 项；**全仓回归 2223 项全过**；`npm --prefix desktop/ui run typecheck` 与 `run build` 通过。

**2026-12-14 所有者提的五条意见已落地并验收（本轮落地轮；同一分支 `feature/workbench-ui-layout`，当前）**：
- **五条**：①「Agent 做了什么，能不能在当前对话框实时显示，默认折叠、可以展开」；②「父 Agent 自己决定要不要开子 Agent，可以并行，不要拖慢主任务」；③「会话列表不要放左下角，改到项目页/主区（参考 OpenCode）」；④「附件可以选电脑任意路径的文件，也支持直接粘贴」；⑤「书面讲清 One Agent 相对公开开源/闭源 Agent 的优势、差距与优化方案」。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v26**，新增第二十六节（26.1「正在做什么」实时显示；26.2 委派由父 Agent 自主决定；26.3 附件可来自电脑任意路径、也可直接粘贴；26.4 会话列表搬到项目页/主区；26.5 实现落点；26.6 自动回归），并标注 25.7 的变化（委派不再等人批）；契约索引同步。
- **逐条落地**：①这一轮**还没落成正文**的那一段过程明细单独给界面（`ConversationMessages.live_actions`），摆在消息区底部一个**默认收起**的折叠块里；**推送键加上各段动作数与实时动作指纹**——只看正文长度的话，"只有动作、没有正文"的那一段根本推不出去，主人只能重开会话才看得到（这正是 2026-12-14 反馈的现象）；只给带"人批准"权限的内部主体，**不混进对外正文**。②`delegate_task` 由"要审批"改为**自动放行**；**子任务拿父任务当时的权限，不多不少**，父 Agent 自己写文件仍然要主人点头，**要人拍板的那一步仍在父级停一次**（子 Agent 拿不到人）；一次派多路时**同时跑**，各走各的子线程；账本追加加了锁（并行记账序号不重）。③附件先抄进项目的 `附件/` 目录，回**项目内相对路径**给模型（模型看不到电脑上的绝对路径）；界面给「从电脑选文件（任意路径）」与「粘贴剪贴板里的图片/文件」两个入口，输入框里直接粘贴图片或文件也收成附件；**同名不覆盖**（加序号另存），**没绑目录的项目明确拒绝**，单个上限 10 MB。④侧栏左下角不再放会话列表；**项目页**列出本项目会话（可新建、可点进去接着说），**顶栏**有会话切换器，主区还有「新建会话」。⑤书面分析落在 `docs/eval/one-agent-upgrade/对标公开Agent的优势差距与优化方案.md`（优势、差距与优化方案；新能力一律标「建议／待拍板」）。
- **读数**：窗口级验收（真起 Electron、不发模型请求）**57 屏、57 张不同，全过**（证据在 `WB/runtime-screens/`）；全仓 `pytest tests -q` **2216 passed、0 失败**（首轮有 3 处失败：`_conversation_items` 改成返回"正文＋实时动作"三值后，三处旧用例还在按两值解包，已一并改掉）；新回归 `tests/test_workbench_attachments.py` 4 项＋改写的三份（委派不再挂起、并行计时、实时动作推送、默认放行）；`npm --prefix desktop/ui run typecheck` 与 `run build` 通过；OpenAPI 快照重导出、`--check` PASS。
- **本轮未做**：未部署；**工作台那条【待批】（FDE 调研落盘 `F:\projects\oneagent\docs\FDE国内市场前景调研.md`）仍待所有者本人拍板**。**仍未验收**：所有者尚未亲自在界面上复测本轮五条；真实客户数据联调与人类第三方独立审核至今未发生。

**2026-12-13 所有者追加的八条意见已全部实施并验收（上一轮；同一分支 `feature/workbench-ui-layout`）**：
- **八条**：①待批要给选项并按记住的习惯把推荐项排第一；②工作台老是被关掉，要说清原因与规避；③项目会话落文档默认落项目目录、不落 One Agent 项目目录；④对话窗口显示"Agent 做了什么"（默认收起、可展开）；⑤开 subagent 需要什么条件、目前怎么做（**要回答**）；⑥审批选项弹在输入框正上方并记住选择；⑦输入框加「+」（加图片／加文件）与 Build／Plan 模式；⑧同一任务允许几次启动请求和放行留档，但不知在哪启动，要能看到进度与产出。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v25**，新增第二十五节（25.1 待批给选项；25.2 审批卡片位置与"不再提醒"；25.3 对话窗口显示"Agent 做了什么"；25.4 工作模式与「+」；25.5 落点：项目目录优先；25.6 任务的入口、进度与产出；25.7 开子 Agent 的条件；25.8 实现落点；25.9 自动回归）；契约索引同步。
- **逐条落地**：①待批选项**由后台按动作类别派生**（界面照着摆、不臆造），**"记住"只影响排序不跳过审批**，写文件类不提供"记住"，**不预选**；②工作台被关的根因是**被工具 shell 的进程组 Ctrl+C 连杀**，规避＝**脱离控制台启动**（`scripts/start_workbench.ps1`，WMI `Win32_Process.Create`）；③落点统一在 `workbench/artifacts.py::workspace_for`（绑了目录用项目目录，没绑用项目自己的默认目录），**不落进产品仓库目录**，但**工具能力仍关闭**（只改落点、不放宽能力）；④过程明细另立一栏（`ConversationMessage.actions`），默认收起、只给带"人批准"权限的内部主体，**不混进对外正文**；⑤开 subagent 的条件写进契约 25.7（走 `delegate_task`、要审批、批后临时授权随子图收回、继承父级模型与工作目录、深度上限 1、子 Agent 拿不到人）；⑥审批卡片弹在**输入框正上方**，记住后不再重复提醒、只把该项排最前，**审批仍每次都要点**；⑦「+」里加图片／加文件／Build／Plan 模式，**Plan 落到只读工具集**（不靠提示词劝模型），附件只认项目目录里的相对路径；⑧任务详情第一块「现在该你做什么」（唯一入口）、第二块「进度」、第三块「产出」，启动请求与放行留档移到下方「推进记录」。
- **读数**：窗口级验收（真起 Electron、不发模型请求）**54 屏、54 张不同，全过**（证据在 `WB/runtime-screens/`）；全仓 `pytest tests -q` **2209 passed、0 失败**（20 分 13 秒）；新回归三份共 **15 passed**；`npm --prefix desktop/ui run typecheck` 与 `run build` 通过；OpenAPI 快照重导出、`--check` PASS。
- **本轮未做**：资料"公开"开关这一轮不做；未部署。**工作台那条【待批】（FDE 调研落盘 `F:\projects\oneagent\docs\FDE国内市场前景调研.md`）仍待所有者本人拍板**。**仍未验收**：所有者尚未亲自在界面上复测本轮八条；真实客户数据联调与人类第三方独立审核至今未发生。

**2026-12-13 所有者拍板后的五条意见已全部实施并验收（本轮落地轮；同一分支 `feature/workbench-ui-layout`，当前）**：
- **所有者拍板四件事**：任务必须挂项目；会话保留为任务的讨论区（可后补）；资料挂项目、**"公开"这一轮不做**（可见性仍按身份）；暂停／恢复要露在界面上。
- **契约**：`docs/contracts/workbench-multi-identity.md` 升 **v24**，新增第二十四节（24.1 任务与会话分开；24.2 归属统一；24.3 资料挂项目；24.4 产物默认落点；24.5 放行留档持久可见；24.6 暂停／恢复上界面；24.7 补齐自动刷新）；契约索引同步。
- **五条意见逐条落地**：①**回复自动刷新**——新界面补上后台推送订阅、订阅不成时退回定点轮询，**界面删除「立即刷新」**（旧界面同步撤掉）；②**改名入口移到面包屑**——点会话名就地改成输入框（Enter 保存／Esc 取消），**删除头部「重命名」**（新旧界面同步）；③**任务与会话分开**——任务页新增**独立新建任务**入口（不必先有对话），后台仍允许无项目任务（内部流程与历史数据）但桌面界面不提供该入口，无项目时界面明说"产物无处可放"；④**归属统一**——资料上传新增"归到哪个项目"下拉，不挂＝个人草稿；⑤**产物默认落点**——界面预填 `交付-<标题>.md`（相对项目目录），后台兜底同名派生，路径单独记在新增的 `RevisionSpec.artifact_path`，**不改"结构化验收检查由客户自己给"的既有语义**（只有客户显式给了产物路径才派生检查）；⑥**放行留档持久可见**——放行记录落库到 `StartRequest`（自动推进结果与原因一并留档），任务详情重新打开仍看得到，放行依据只给有"人批准"权限的主体看；⑦**暂停／恢复上界面**——暂停＝停这次推进；恢复**绑定一次人的结论**，只在"等你处理"且有批准权限时露按钮；已停掉的推进不原地重启。
- **本轮查出的新缺陷（已修）**：会话页与任务页**共用同一个详情槽**，一条迟到的会话推送会把任务详情冲掉，界面上变成"没有取到任务进度"；改为推送与轮询只在会话页写该槽、打开会话显式切回会话页、修订入口现取任务详情再进修订页。
- **读数**：窗口级验收（真起 Electron、不发模型请求）**52 屏、52 张不同，全过**（证据在 `WB/runtime-screens/`）；全仓 `pytest tests -q` **2192 passed、0 失败**（12 分 09 秒）；`npm --prefix desktop/ui run typecheck` 与 `run build` 通过；OpenAPI 快照重导出（新增资料 `project_id`、`RevisionSpec.artifact_path`、放行留档字段、资料列表按项目筛）。
- **环境事实（如实登记）**：本工作区的 `.venv` 是主工作区的 junction，其可编辑安装指向**主工作区旧代码**，因此跑测试必须设 `PYTHONPATH` 指向本分支 `src`，否则约 25 项另起子进程的回归会假失败（基线同源失败 23 项）。
- **本轮未做**：资料"公开"开关这一轮不做；未部署。**仍未验收**：所有者尚未亲自在界面上复测本轮改动；真实客户数据联调与人类第三方独立审核至今未发生。

**2026-12-13 所有者实测后的五条意见已做现状评估（本轮只有评估与文档，没动一行产品代码）**：
- **所有者提了五条**：①回复不自动刷新、要手点「立即刷新」，且这个按钮不需要；②「重命名」按钮不需要，改成点面包屑上的会话名改名；③任务放在会话里做让人搞蒙，要**任务与会话分开**、任务独立新建、独立管启动／暂停／终止／审批／验收（明确说"先基于现状做评估"）；④对话、任务、项目文件都应归属项目，资料上传是否也归属项目、还是允许公开；⑤在「测试」项目跑「自检」任务后报「放行后没有自动推进：没有说清产物放在哪个文件，验收没有对象」，并指出表单要手敲太多字、产物既然项目已指定目录就该默认放进去、"验收对象"是什么界面却没提示。
- **①是换界面时漏掉的回归**：后台与桌面主进程的推送能力一直完好，旧界面有订阅＋轮询兜底，**新界面只挂了监听、从未发起订阅**；所以回复只能手点刷新、"正在生成…"永不熄灭。契约 v14 早就写死"回复一产出就自动上屏"，新界面未满足。
- **②面包屑在两代界面都只是纯文字**；改名的接口与留痕链路本身是好的。
- **③后台早就允许任务独立存在**（不经过对话也能建），**只有界面强制"对话→核对任务草案"**。真正缺的是：任务页没有独立新建入口；**"暂停/恢复"后台有、界面没有**；验收在交付页不在任务页；"终止"只停后续派发、在途动作不停。
- **④归属现状不齐**：会话必有项目、项目文件必有项目、**任务的项目可以为空**、**资料既无项目归属也没有"公开/不公开"**（按身份可见，默认只有上传者自己看得到）。
- **⑤那一句话其实是一件事**：它是"自动推进第一个前置条件没过"的原话。**目录本来就自动**（绑了目录就用项目目录），**缺的只是产物文件名默认值**——后台写好了这个默认名函数但没人调用；"验收对象"是界面自造的误解，指"验收要求没挂到产物文件上"。
- **顺带查出两个真缺陷**：「放行留档」只在放行那一刻看得见，**关掉页面再打开整块消失**；任务详情因此看不到"产物放在哪"。
- **建议顺序**：先做不需要决策的四件（自动刷新并删按钮、面包屑可点改名、产物路径给默认值并把说明改成人话、放行留档持久化），再做两件结构性的（任务与会话分开、资料挂项目）。
- **要所有者拍板四件事**：①任务是不是必须挂项目（建议：要，否则没有工作目录）②会话保留为任务的讨论区吗（建议：保留、可后补）③资料挂不挂项目、"公开"这一轮做不做（建议：挂项目；"公开"这一轮不做）④"暂停/恢复"要不要露在界面上（建议：要）。
- **落盘**：`docs/eval/one-agent-upgrade/WB/任务与会话分离与归属评估.md`（评估全文）；`DEVELOPMENT.md` 升 1.98。
- **本轮未做**：没有改任何产品代码、没有改契约；未部署、未推送。**仍未验收**：所有者尚未亲自在界面上复测上一轮改动；真实客户数据联调与人类第三方独立审核至今未发生。

**2026-12-13 工作台界面已换用 Orca 同款前端技术栈（旧界面保留、可随时回退）（同一分支 `feature/workbench-ui-layout`，当前）**：
- **所有者拍板**：「参考 Orca 的前端技术框架做改造」；「你可以从 Github 上下载 Orca 源码，
  用源码级阅读来规范你做 One Agent 界面规范」。
- **技术栈（照 Orca 源码的结构落地）**：**React 19 ＋ TypeScript ＋ Vite ＋ Tailwind CSS v4 ＋
  shadcn 写法（cva ＋ `radix-ui/slot` ＋ `cn`）＋ radix-ui 作无样式可访问底座 ＋ zustand ＋ lucide-react**。
- **界面工程**：新增独立工程 `desktop/ui/`（自己的依赖目录，不装进 `desktop/node_modules`）；
  十个页面（身份／项目／对话／任务／交付／待决定／资料／文件／知识／设置）的**全部中文文案与行为
  按旧界面原样移植**。
- **整套 VI 的落点**：`src/index.css` 里一张**设计令牌表**（`@theme inline`）给出全部颜色、圆角、字号、阴影，
  明暗两套；**组件里只写语义名、不写死色值**——将来换肤只改这张表。
- **会话标签页三条规格已落地**：固定宽 224px；关闭按钮**悬停或键盘聚焦才出现**；当前会话**整块深灰底**
  （不再是下方一条粗线）。
- **可回退**：`desktop/main.cjs` 优先加载新界面，**没构建过就自动回退旧界面**（旧界面原样保留，
  删掉构建产物即回退）。
- **读数**：窗口级验收（真起 Electron、不发模型请求）**50 屏、50 张不同，全过**；证据 50 张已同步到
  `WB/runtime-screens/`；`npm --prefix ui run typecheck` 通过、`npm --prefix ui run build` 通过；
  全仓 `pytest tests -q` **2188 passed、0 失败**（14 分 32 秒；服务端未改，条数与上一轮相同）。
- **未做**：未部署；旧界面暂不删（等所有者在新界面上亲自复测通过后再删）；
  **所有者尚未亲自在新界面上复测**；真实客户数据联调与人类第三方独立审核至今未发生。

**2026-12-13 界面框架选型调研已完成（同一分支 `feature/workbench-ui-layout`，当前；本轮只有调研与文档，没动代码）**：
- **所有者要求**：「我不想用原生 JS……有没有一套通用性较强的，大家都在用的，且我们现状前端代码迁移过去更容易修改的
  UI / CSS 框架？你可以去看看 Codex、Orca 等知名的 Agent 或 ADE，先做调研，我们再决定。」
- **调研结论（证据取自各仓库 `package.json`）**：业界主流是
  **「React ＋ TypeScript ＋ Vite ＋ Tailwind CSS v4 ＋ shadcn/ui（Radix 作无样式可访问底座）」**。
  Electron 系的知名 Agent／桌面工具几乎全在这一套：**Orca**（React 19.2 ＋ Tailwind 4 ＋ radix-ui ＋ `@shadcn/lint`）、
  **Goose 桌面版**（Electron 45 ＋ React 19 ＋ Tailwind 4 ＋ 一整套 Radix）、**Cherry Studio**（React 19 ＋ Tailwind 4 ＋ Radix）、
  **Void**（React 19 ＋ Tailwind）；**OpenCode 是 SolidJS ＋ Kobalte ＋ 自研组件库的异类**；
  **Codex 的 CLI 是 Rust、桌面 App 不开源**，没有可照抄的界面栈。
  **没取到证据的如实标注**：Cline／Roo Code／Jan／AnythingLLM 读不到 `package.json`，**未纳入结论**。
- **我们迁移难度（务实评估）**：业务逻辑与"造 DOM"是分开的，**IPC 与后台完全不用动**；
  已有**窗口级验收脚本（50 屏断言）可作迁移回归网**。难点是整页重绘要改成组件状态、
  自写 Markdown 输出要走 `dangerouslySetInnerHTML`（安全口径不变），
  表单改成受控组件后**顺带修掉"重绘丢表单值"那个老缺陷**。视图层重写约 2～4 人周，接线 2～3 人日。
- **推荐路线**：React 路线（主流度最高、交接最容易）；备选 Vue；**不建议 SolidJS**（生态小）；
  **只换样式层保留原生 JS 不解决"每个页面都要对齐"的问题**。
- **推荐分步（每步可停）**：0 先抽**令牌表**（CSS 变量，与选哪条路无关，**建议先做**）→ 1 接线（Vite＋React＋TS＋Tailwind4＋shadcn；
  `main.cjs` 改加载构建产物，preload 与 IPC 契约不动，门禁加"前端构建＋类型检查"）→ 2 **新旧并存、先迁会话页**
  （最能验证所有者提的五项界面要求）→ 3 逐页迁完删旧 → 4 打包阶段前纳入构建产物。
- **代价与风险**：主要代价是**引入一条构建步骤**（打包阶段尚未开始，现在加最便宜）；
  离线依赖全在本地；体积增加几百 KB；Electron 43 与 React 19 的兼容性**未实测**。
- **要所有者定的三件事**：视图层选 **React 还是 Vue**（推荐 React）；**是否接受引入构建步骤**；
  **是否先做第 0 步令牌表**（建议先做）。
- **落盘**：`docs/eval/one-agent-upgrade/WB/UI-框架选型调研.md`（调研明细与路线对比全文）、
  `WB/UI-VI-调研与可行性.md`（上一轮的 VI 调研）、`WB/HANDOVER.md` 同步；`DEVELOPMENT.md` 升 1.96。

**2026-12-13 界面「一整套 VI」的调研与可行性评估已完成（同一分支 `feature/workbench-ui-layout`，当前）**：
- **所有者提的新意见**：会话标签页的关闭按钮应当**鼠标移上去才出现**；标签页应当**更宽**，
  这样 × 不会紧挨着窗口标题、切换窗口时不会误点；**当前会话应当显示深灰色整块底**，
  而不是像现在这样下方压一条粗线。并问：**OpenCode 的界面是哪一套框架组件、能不能套用**、
  **整套有没有 UX 框架**可以当这套 VI 的依据。
- **查清的答案（源码事实）**：OpenCode 的界面**不是通用框架拼出来的**，是它自己的一套（MIT 许可）——
  底座是 **SolidJS + Tailwind v4 + Kobalte**，其上是自研组件库 `@opencode/ui`，
  外加**自研设计令牌（CSS 变量 `--v2-*`）**与 **JSON 主题**（深浅多套）、自研图标与动效；
  形态像 shadcn/ui，但并不是 shadcn/ui。
- **标签页规格逐条核实**（读的是 `packages/app/src/shell/titlebar/` 下的实现与样式）：
  关闭按钮默认透明、**悬停/键盘聚焦才出现**（自定义工具类 `hover-reveal`）；标签**固定宽 224px**
  （最小 28px、高 28px、圆角 6px），标题右侧给关闭按钮留位；**当前会话是整块深灰底**
  （`overlay-pressed` 叠在底色上），不是下方一条线；未选中悬停是浅一档的深灰；文字 13px。
  我们现在这三点**确实不符**（关闭按钮常显、宽度随内容、当前会话白底＋底部蓝粗线）。
- **可行性评估（三条路线，详见 `WB/UI-VI-调研与可行性.md`）**：
  ①**只仿交互**（纯 CSS，0.5～1 人日，零依赖）→ 建议先做；
  ②**自研 VI 令牌体系**（新增 `tokens.css`，颜色/文字/行高/圆角/间距/阴影/状态叠加层，
  可加深浅主题，3～5 人日）→ 这就是"一整套 VI"的落点；
  ③**整套搬 `@opencode/ui`**（等于把渲染层从原生 JS 重写成 SolidJS，6～10 周）→ **不推荐**；
  另评估了改用 Tailwind v4 与第三方 Web Component 库，均暂不建议。
- **如实登记**：以上**只有调研与评估，没有动代码**；令牌体系、主题、组件统一**都还没做**；
  标签页改造等所有者确认后再动手。
- **本机启动排查（顺带落盘）**：之前界面上出现的"没有可用模型"红字与停在身份页，
  根因是**那次实例没有连上后台**（后台已不在、一次性令牌对不上，界面按设计退回身份页）；
  用**分支代码 ＋ 真实数据目录 ＋ 环境变量里的真实模型密钥**重新起一次后，
  界面自动连上（身份为 desktop 一次性令牌）、模型目录 4 个来源、16 个项目、会话与标签页/面包屑/
  Markdown 排版全部正常（逐项在运行中的界面上验过）。密钥只从环境变量读，不打印、不落盘。

**2026-12-13 托管侧门禁的静态扫描命中已处置（同一分支 `feature/workbench-ui-layout`，当前）**：
- **起因**：托管侧门禁在这条分支上判红，报"新增 4 处静态扫描命中"——
  都是这轮新增的"让模型自己查天气查资料"带来的（3 处外部请求、1 处解析搜索结果页）。
- **处置**：一处**代码加固**——解析搜索结果页之前，先拒绝带实体声明的内容
  （那种声明能用来把内存吃光，带了就不解析，如实说"不解析"）；
  其余按既有口径**逐条写理由接受**（外部请求是写死的 https 地址、调用前统一过域名白名单、
  都带 20 秒超时；解析那份有长度上限、解析失败一律如实报错不当数据用）。
- **读数**：本地按门禁同一套口径复算，**总命中 21、已接受 21、新增 0**；
  新增回归 **2 passed**（带实体声明的结果页被拒绝、普通结果页照常读出）。
- **同时记下一条机器自身的毛病**（已写进流水线契约第 8 节）：自托管机器的 PATH 里有一个
  "看起来存在、实际打不开"的目录，作业在"装依赖"那一步就崩（`Could not find a part of the path`），
  与工作流无关——起运行器前要把这类目录从 PATH 剔掉。
- **全仓 `pytest tests -q`**：**2188 passed、0 失败**（13 分 32 秒；比上一轮多 2 项就是新增的那两条）。
- **托管侧实跑已确认全绿**：修完之后重跑了一次，六个阶段（文档登记表、凭据扫描、
  个人信息扫描、静态扫描、回归测试、探针）全过，结论"通过"；静态扫描那一步显示
  "21 处基线命中已接受、没有新增"。
- **仍未验收**：所有者尚未亲自在界面上复测那轮界面改动；真实客户数据联调与人类第三方独立审核至今未发生。

**2026-12-13 界面照 OpenCode 工作台模仿一套已落地（同一分支 `feature/workbench-ui-layout`）**：
- **所有者提的问题（五条，四条属界面）**：①「会话的滚动条在最右侧，且做成半透明的样式，
  不更多地打扰用户」；②「LLM的回复，是做了样式化的……我不清楚这个是怎么做的，
  是LLM 回复的MD格式就自带，还是OpenCode自己做了格式化」；③「多个会话同时打开……放在最上面的Tab页，
  运行中的状态会在会话名称右侧用一个不打扰用户的动态图标显示……Tab下方用面包屑显示当前会话的项目名 / 会话名」；
  ④「OpenCode把一般不用的File / Edit / View / Window 隐藏了」；⑤「至少我们先模仿一套过来」。
  （另有一条是仓库转公开后的文档口径，已随 PR #2 提交。）
- **先答了那个问题**：模型回的就是**带记号的 Markdown**，**排版是客户端做的**——
  OpenCode 的解析与消毒都在客户端，服务端不预渲染 HTML。我们自己写了一个渲染器
  （`desktop/renderer/markdown.js`）：**先把原文当纯文本转义再拼 HTML**，比"先解析再消毒"更保守，
  也不引第三方库（页面安全策略只允许同目录脚本、离线环境不该依赖网络）。
- **落地的五件事**：①**滚动条**：消息区铺满整个宽度（滚动条因此落在窗口最右侧），
  正文另用居中限宽 744px 的一列；滚动条细、半透明，悬停才深一点。
  ②**模型回复按 Markdown 排版**：标题、粗体、斜体、删除线、行内代码、代码块、列表、引用、
  分隔线、表格都认；表格放不下时可以左右滑。
  ③**会话标签页**：同时开着几条会话就在顶部并排摆着；正在跑的那条，会话名右侧给一个
  不打扰人的小转圈；标签页可以关（会话本身还在），名字跟着自动取名与改名走。
  ④**面包屑**：标签页下面一条，写清"哪个项目里的哪条会话"。
  ⑤**一般不用的入口藏起来**：左栏的"项目文件／资料／知识"收进可展开的"更多"（默认收起）；
  桌面应用不挂默认的 File/Edit/View/Window 菜单栏，复制粘贴快捷键照常可用。
- **读数**：窗口级验收（真起 Electron、不发模型请求）**50 屏、49 张不同，全过**——
  这一轮在验收脚本里加了五处断言：更多分组默认收起、标签页与切换、面包屑、
  Markdown 排版（看得见粗体与表格、看不见记号原样摆出）、样式表里确实写着半透明滚动条与运行指示。
  全仓 `pytest tests -q` **2186 passed**（本轮只动界面与验收脚本，服务端未改）。
- **仍未验收**：所有者尚未亲自在界面上复测这轮改动；真实客户数据联调与人类第三方独立审核至今未发生。

**2026-12-13 放行后任务自己往前走＋聊天与任务的边界已落地（同一分支 `feature/workbench-ui-layout`）**：
- **所有者提的问题（两条）**：①「这个当然要做的，否则功能就有缺失」——放行之后任务不自己往下跑，
  永远停在"方案已出，等待执行"，功能就是缺一块；②「如果不做成任务的请求，就会在消息区里推进，对吗？
  那么这个边界是如何界定的呢……Agent 可能会在消息区里处理这条请求」。
- **口径先立后改**：工作台契约升 **v21**，新增第二十一节——①**边界三条判据**
  （能不能写出"什么算完成"／能力不靠自觉／看交接）；②**交接纪律**（聊天不自动变成任务、
  做成任务后聊天停在讨论、聊天查到的资料被任务继承、会话与任务两个入口互指）；
  ③**放行后自动往下跑**（自己推到底、不新增授权、有产物才有验收、写文件前人批一次、开不了要说原因）；
  ④**产物放在哪**（绑目录用项目目录；没绑目录用用户目录下 `One Agent/<项目名>`，按项目区分）；
  ⑤批准改文件给的是**窄授权**（只覆盖这一条任务这一版这几个工具，不是长期放行）。
- **落地**：①放行成功后服务端派生并启用推进配置，桌面后台新增监管线程（3 秒一轮）自己推；
  ②新建 `workbench/auto_push.py`（推进配置派生、阶段判定）、`workbench/artifacts.py`（默认产物目录）、
  `workbench/write_approval.py`（待批写文件检测＋窄授权批准续跑）；③建任务时问"产物放在哪个文件"，
  服务端据此派生结构化验收要求，并把这条写进任务要求（规划模型与推进配置说的是同一件事）；
  ④界面显示"现在走到哪一步""产物放在哪""要改文件了，先看一眼"＋批准按钮，
  会话里给"这件事已转成任务"，任务详情里能"回到当时的讨论"；
  ⑤没绑目录的项目也能做成任务，产物落在用户目录下按项目区分的默认目录。
- **读数**：新回归 `tests/test_workbench_auto_push.py` **19 passed**（含整条链的演练、
  改文件前停一次、演练写约定路径、待我决定可批、改验收条数后产物路径不变）；
  **离线演练整链实测**：放行 → 规划 → 执行 → **停在"要授权"（改文件前）** → 批准（200）→
  续跑 → 写入约定产物路径 → 交付已记录 → 状态"已交付，待你核对"；
  全仓 `pytest tests -q` **2186 passed、0 失败**（19 分 19 秒）；
  窗口级验收（真起 Electron、不发模型请求）**50 屏、49 张不同，全过**
  （新增两处证据：建任务时填"产物放在哪个文件"→ 详情里看得见"产物放在哪"；
  放行留档那屏写着"放行后已自动往下推进"）；
  离线 OpenAPI 快照 `--check` **PASS**（38 条路径）；
  `scripts/check_development_docs.py` **PASS**；`node --check` 通过。
- **仍未做**：未部署、未推送；改完必须**重启后台**再测（旧进程不含本轮改动）；
  所有者尚未亲自复测（放行后是否自己往前走、改文件前是否停一次、产物落在哪）；
  真实客户数据联调与人类第三方独立审核至今未发生；
  上游模型 429 曾被报成"本租户额度已到上限"——实测本租户额度与用量都正常，**不是额度问题**，口径待定。

**2026-12-13 工作台三处实测缺陷已修（聊天贴底、长回复完整送达、任务状态看得见）（同一分支 `feature/workbench-ui-layout`，当前）**：
- **所有者报的现象（三条）**：①「每次提交信息，都会刷新到第一行，需要拉到最后才能显示最新的信息。」；
  ②「刚有一次Agent的回复还未显示全。」；③「我刚建立了一个任务，但不知道任务的状态，是否启动，是否结束等」。
- **根因（三处各自独立）**：①整页重绘把消息区整个换掉，旧滚动位置就丢了；换新时容器还没进文档，
  量不出高度，"到底了没有"根本判不出来；②正文在 **4000 字符**处被从中间切断
  （真实会话里那条 5103 字符的模型回复就是这么少了一截）；③任务视图里**根本没有状态字段**，
  界面上能显示的只有创建时间。
- **口径先立后改**：工作台契约升 **v20**，新增第二十节（聊天贴底但不抢用户的位置、
  长回复完整送达且"没写完"如实说、任务状态只问"有没有启动／结束了没有"）。
- **落地**：①界面记滚动位置、重绘后贴回去（用户自己上滑时保留他的位置）；
  ②正文上限从 4000 放宽到 20 万字符的安全阀，上游明说没写完时如实标出；
  模型"边说话边调工具"时那半句话也留住；③新增 `workbench/task_status.py` 按运行记录、
  推进请求、规划作业三类事实算状态，对外视图给 `status`／`status_label`／`started`／`finished`／`updated_at`，
  桌面任务列表与详情改取对外视图，界面直接说"是否启动：已启动／未启动、是否结束：已结束／未结束"。
- **读数**：新回归 `tests/test_workbench_chat_scroll_and_task_status.py` **13 passed**；
  定向合跑（workbench／task_model／task_start／planning／view／api_contract）**434 passed**；
  全仓 `pytest tests -q` **2167 passed、0 失败**（12 分 39 秒）；
  离线窗口级验收（真起 Electron、不发模型请求）**50 屏、49 张不同，全过**
  （任务详情一屏里能看到"任务状态：等待放行，尚未启动　是否启动：未启动　是否结束：未结束"）；
  离线 OpenAPI 快照已重导出（38 条路径）且 `--check` **PASS**；`scripts/check_development_docs.py` **PASS**；
  `node --check` 通过。
- **仍未做**：未部署、未推送；改完必须**重启后台**再测（旧进程不含本轮改动）；
  所有者尚未亲自复测这三件（贴底、完整送达、任务状态都要他在界面上点一次才算数）；
  真实客户数据联调与人类第三方独立审核至今未发生。

**2026-12-12 设置页两个配置位（服务来源 / 模型）已落地（同一分支 `feature/workbench-ui-layout`，当前）**：
- **所有者报的现象**：设置里添加模型时，点"测试连通性"之后模型信息被重置了，想保存又要重新添加一次。
  所有者并给出参照：OpenCode 把供应商（连接/凭据）与模型分成两个独立位置。
- **根因（两件叠在一起）**：①"测试连通性"结尾整页重绘，而表单值只存在局部 DOM 变量里，
  重绘后就没了；②服务来源与模型被混成一张表，加一个模型本来只要模型名，却要把地址与密钥再填一遍。
- **口径先立后改**：工作台契约升 **v19**，新增第十九节（两个配置位、两条独立的连通性检查、
  测完连通性不清空已填内容、模型位复用来源位接入信息、运行时模型跟随来源当前接入信息）。
- **落地**：①后端新增来源级测试（`POST /v1/providers/test`，实现是列模型）与模型位登记
  （`POST /v1/models`，只填模型名，来源没配好就明确拒绝）；②运行时模型改为跟随所属来源
  当前那份接入信息（按模型所属租户取）；③界面设置页拆成"服务来源"与"添加模型"两块，
  表单值进界面状态，重绘不再清空。
- **读数**：新回归 `tests/test_workbench_settings_provider_model.py` **13 passed**；
  契约回归 `tests/test_workbench_api_contract.py` **5 passed**；
  全仓 `pytest tests -q` **2154 passed、0 失败**；
  离线窗口级验收 **50 屏、49 张不同，全过**（设置页一块里能看到"服务来源"与"添加模型"两块）；
  离线 OpenAPI 快照已重导出（38 条路径）且 `--check` **PASS**；
  真实后台实测：来源级测试打 MiniMax 返回 ok（10 个模型），模型位登记只给"来源 + 模型名"即成。
- **仍未做**：未部署、未推送；改完必须**重启后台**再测（旧进程不含本轮改动）；
  所有者尚未亲自复测设置页；真实客户数据联调与人类第三方独立审核至今未发生。

**2026-12-12 状态文案按口径说话（聊天里不说"交付物"）已落地（同一分支 `feature/workbench-ui-layout`，当前）**：
- **所有者实测的现象**：在工作台问"广州马拉松的路线图"，答复内容是对的
  （12 月 20 日、42.195 公里、3 万人、起点天河体育中心、终点海心沙），
  但界面状态写「结果待核实」、说明里还有「任务尚未验证完成」——那是**任务**的说法。
- **根因**：状态标签与停止原因说明只有一套话术，聊天轮与任务轮走同一个判定函数；
  其实聊天口径早就落盘了（`run_credentials.conversation`），只是判定文案时没人用它。
- **口径先立后改**：工作台契约升 **v18**，新增第十八节（状态码一套、人话两套）。
- **落地**：①`contract.CONVERSATION_STATUS_LABELS` 与 `status_label(status, conversation=...)`
  （聊天：已回复／等你回话／等你批一下／没答完；任务那套一个字未改）；
  ②`runstate._CONVERSATION_STOP_REASONS` 与 `classify` 双口径（对话那套表盖住每一个停止原因）；
  ③判据是运行凭据里的对话口径（跟着状态落盘，重启后仍准）；
  ④`webui.thread_view` 带出对话标记，`service` 的运行记录／线程列表／线程状态都按口径取标签。
- **读数**：新回归 `tests/test_workbench_conversation_status_wording.py` **8 passed**；
  定向合跑（run_status／contract／sdk／对话口径／工具自主／读回落盘）**89 passed**；
  全仓 `pytest tests -q` **2132 passed, 1 failed**——失败项是两进程预算竞态断言，
  单独重跑该文件 **29 passed**（偶发，与本轮无关）。
- **仍未做**：未部署、未推送；改完必须**重启后台**再测（旧进程不含本轮改动）；
  所有者尚未亲自复测界面显示（旧会话里留着旧状态汇报，建议另开会话）；
  真实客户数据联调与人类第三方独立审核至今未发生。

**2026-12-12 取数收敛（把正文拿回来、别再空转）已落地（同一分支 `feature/workbench-ui-layout`，当前）**：
- **所有者报的现象**：在工作台问"广州马拉松的路线图"，界面一直转、就是不出结果。
- **根因（不是死锁，是空转重试）**：`http_fetch` 取回 8.4 万字符的页面后只回预览，
  正文落盘在 `archive/http-*.txt`，而只读联网工具集**没有读回落盘文件的手段**——
  模型拿不到正文，只能一轮轮换代理重试（r.jina.ai 超时、allorigins、bing rss、官网 404/SPA），
  一条消息的工具额度上限 100 轮、每轮输入涨到 2.9 万 token → **烧掉二十来万 token，界面一直转**。
  答案其实早就取到了（archive 里就有"起点天河体育中心、终点海心沙星光大道、一江两岸路线、
  12 月 20 日、四枪起跑、3 万人"）。
- **顺带查出的独立缺陷**：叫停那一轮 run 变成 `failed`、答复是 `answer="'__end__'"`——
  根因是条件边映射表（tools/continue/segment）**没登记 END**，LangGraph 查表抛 `KeyError('__end__')`。
- **口径先立后改**：工作台契约升 **v17**，新增第十七节。
- **落地**：①只读联网工具集补 `read_fetched`（只读 archive 目录里的 `http-*.txt`／`read-*.txt`，
  按段取回，只读、限长 200–20000）；②`http_fetch` 对 `text/html` **抽正文**（去脚本/样式/标签）；
  ③落盘提示改为"正文已取回，用 `read_fetched` 按段读回来"并劝住"换网址一遍遍重试"；
  ④对话口径写死"查不到就如实说并停下"；⑤对话轮工具额度收窄到 **8**（`max_conversation_tool_rounds`，
  永远窄于任务轮的 100），到线话术是"讲清查到的事实、查不到的如实说"，不是"阶段性结论"；
  ⑥条件边三处映射补上 END。
- **读数**：新回归 `tests/test_workbench_fetch_readback.py` **10 passed**；
  `tests/test_workbench_conversation_framing.py` 增至 **11 passed**；定向合跑 **74 passed**；
  OpenAPI 快照 `--check` PASS。
- **仍未做**：未部署、未推送；改完必须**重启后台**再测（旧进程不含本轮改动）；
  真实客户数据联调与人类第三方独立审核至今未发生。
- **待所有者定**：上游 429 被报成"本租户额度已上限"；PA-07 新期限是否要改（当前 2026-12-31）。

**2026-12-12 对话口径（聊天不是任务）已落地（同一分支 `feature/workbench-ui-layout`）**：
- **所有者实测的现象**：工作台里发一句"hello"，Agent 答的是一整份 apcore 项目状态汇报
  （带 P0/P1/P2/P3 与一串验收数字），末尾还缀着【待批】，界面凭空弹出"等你拍板"卡片。
- **根因（三条，都不是模型不听话）**：①每轮把对方这句话当"派下来的任务"，套上
  "目标达成＋验证证据才算做完"；②任务账本每轮灌进去，模型拿它当开场白；
  ③【待批】只被解释成"我要人拍板"，没被限制成"确实需要人拍板时才写"。
- **口径先立后改**：工作台契约升 **v16**，新增第十六节（对话口径与任务口径分开）。
- **落地**：`contract.RunRequest.conversation` → `runcfg.FIELD_CONVERSATION`（同一轮次不换口径）
  → `graph`／`assemble`（对话轮不套任务完成口径、账本只当背景、寒暄简短回应、不做目标自检）
  → `workbench/project_api.send_message` 置 `conversation=True`；【待批】纪律写进每轮硬约束块。
- **读数**：新回归 `tests/test_workbench_conversation_framing.py` 7 项通过；定向合跑 14 passed；
  **真实模型实测**："hello" → `Hello！有什么我可以帮你的？`（无状态汇报、无【待批】）；
  "广州今天天气怎么样？" → 模型自查工具给出实况 19℃/湿度 89%/三天预报；
  追问"那明天呢？" → 仍自查，答明日阵雨 16.9~24.0℃、降水约 6.4mm。

**2026-12-12 工具自主权（天气自己查）＋ 可批入口已落地（同一分支 `feature/workbench-ui-layout`）**：
- **所有者定的口径**：天气这类事应该发给模型自己去查，而不是让用户先指定"用哪个接口、哪个方法、
  哪个 MCP"；能自己搞定的就自己搞定，Harness 只负责规范流程。
- **根因已定位**：工作台把"允许调工具"绑在"是否允许读项目文件"上，桌面端那个开关恒为关
  → 模型侧**一件工具都没有**。模型不是不听话，是能力没给。
- **口径先立后改**：工作台契约升 **v15**，新增第十五节。
- **落地**：①新增只读联网工具（公开检索、天气查询），与网页取数一起构成具名工具集
  `readonly_network`，对话链路**默认**就绑它，用户不必先开开关或指定接口；
  ②"用户只授权、不负责提供接口/方法/MCP"写成**每轮都带**的产品级硬约束（落在系统层，不动属主的宪法层）；
  ③只读联网工具免审（只读免审、改动必审的口径不变）；
  ④客户侧补可批入口：待批清单可看、有批准权限的人才能下结论，批完从断点接着跑。
- **读数**：新回归 `tests/test_workbench_tool_autonomy.py` **7 passed**；受影响集合 **148 passed**；
  离线窗口级验收 **50 屏、49 张不同，全过**（新增待批卡片与批完两屏）；
  OpenAPI 快照 `--check` PASS；JS 语法检查通过。
- **仍未做**：未部署、未推送；真实模型跑一遍"客户问天气"还没做；
  真实客户数据联调与人类第三方独立审核至今未发生。
- **待所有者定**：上游 429 被报成"本租户额度已上限"；PA-07 新期限是否要改（当前 2026-12-31）。

**2026-12-12 模型选择也管任务执行 + PA-07 延期已落地（同一分支 `feature/workbench-ui-layout`，当前）**：
- **所有者定的两件事都做了**：①客户在输入框下方选的模型**也管任务执行**——规划与执行都用它；
  ②默认执行授权 **PA-07 已延期**（2026-12-12 → **2026-12-31**）。
- **口径先立后改**：工作台契约升 **v13**，新增第十三节；第九节 9.1 的不变量第 1 条据此改写
  （客户端**可以**选目录里已登记的模型，但**不得越过授权额度、预算档、工具名与演练开关**；
  授权标识仍然不暴露）。
- **模型钉在任务上**（`Task.model_key`，落盘可追）：建立任务时钉、提出启动请求时可覆盖；
  放行时以钉住的模型为准，**仍然要过 `preauth` 的 `model.<key>` 覆盖校验**——
  覆盖不到就**明确拒绝**，不静默换模型；执行侧取同一来源（调用方显式指定 → 任务钉的 → 服务端默认）。
  目录外的模型一律拒；不选模型时行为与从前完全一致。
- **PA-07 延期走的是受支持的入口**：本轮先补出 `preauth extend`（命令行）与
  `POST /v1/preauths/{id}/extend`（**只往后延**、用量不清零、留理由与授权人），
  再用它改真实台账（`AP_HOME=F:\projects\oneagent\.agent`）；**没有手改** `.agent/state/preauth.json`。
  改后读数：范围 `model.*`、期限 2026-12-31、已用 15 次（不清零）、token 上限 50M。
- **读数**：新回归 `tests/test_workbench_task_model.py` **7 passed**；
  `tests/test_preauth.py` **53 passed**；契约回归 **5 passed**（离线 OpenAPI 快照已重导出，32 条路径）；
  会话命名／多身份／模型选择既有回归全过；定向复跑 **90 passed**；
  **全仓回归 2100 passed、0 失败**（20 分 19 秒）；界面改动后重跑离线窗口级验收
  **48 屏、47 张不同，全过**。
- **仍未做**：未部署、未推送；改期入口没做界面按钮（命令行与 HTTP 先行）；
  `plan-v1` 的计划步骤本身是能力驱动、不直接调模型（钉住的模型在运行配置里记着，档位显示得出来）。
- **待所有者定**：上游 429 被报成"本租户额度已上限"。

**2026-12-12 会话界面排版与模型选择已落地（在独立分支 `feature/workbench-ui-layout`）**：
- **所有者提的四件事都做了**：左侧菜单能收起（收起后整条让位，会话区拿到全部宽度）；
  输入框固定在会话窗口底部（会话页是「消息滚动区 + 底部输入区」两段）；
  设置里能添加模型；对话输入框下方能选模型。
- **排版参照 OpenCode 的实际源码**（`anomalyco/opencode`，dev 分支）：桌面壳确为 Electron；
  侧栏折叠是宽度动画到 0 + 浮动展开按钮；会话区是「时间线滚动 + 输入框固定底部」，
  内容宽度上限 744px；模型选择器就在输入框下方那条工具栏里。
  本轮按此对齐（菜单折叠、底部固定输入区、760px 会话列、下方模型选择器）。
- **口径先立后改**：工作台契约升 **v12**，新增第十二节（排版口径与模型选择口径）。
  关键划界：模型选择**只作用于对话轮次**（能选目录里已有的模型，服务端逐次校验），
  任务级规划与执行**仍按服务端既定策略取模型**；授权标识、预算档、工具名、演练开关仍不暴露给客户端。
- **权限面**：桌面那枚一次性身份多了一项「管理接入信息」——否则设置里加模型必然被服务端拒绝；
  它只在本机、当次进程有效。客户令牌登记模型仍被拒。
- **读数**：离线窗口级验收 **48 屏、47 张不同**（新增"收起菜单后的会话页"与"设置页"两屏）；
  新回归 `tests/test_workbench_model_selection.py` **4 passed**；会话命名 + 契约回归 **15 passed**；
  全仓回归 **2089 passed、1 failed**（唯一失败项是仓库既有的行尾缺陷——冻结摘要按 CRLF 字节算，
  而仓库统一用 LF 落盘，任何全新检出都会失败；本轮顺带修掉）。
- **仍未做**：未部署、未推送；窗口级证据只覆盖离线后台，**未用真实模型重跑对话回复页**；
  设置页登记的是运行时模型（后台一退出就没了）。
- **待所有者定**：①客户在对话里选模型、任务执行仍走服务端策略，这个划界是否认可；
  ②上游 429 被报成"本租户额度已上限"；③默认执行授权 PA-07 今天 23:59 到期是否延期。

**2026-12-12 桌面发行阶段一（双击即用）已实现并跑通，下一步是阶段二（上一条）**：
- **这一轮做到了什么**：桌面应用双击就能用——主进程自己把后台拉起来、等后台真的可用再开窗口；
  后台端口是随机的（不再写死 8000）；界面用主进程带来的一次性身份直接连上，**用户不用手抄令牌**；
  重复双击不会出现两个后台（第二个实例把已有窗口叫到前面、自己退出）；谁起谁关（自己起的后台跟着走，
  复用的后台留下）；后台起不来就明确报错、**不开空窗口**。
- **真跑出来的证据**（`desktop/stage1_e2e.cjs`，真起 Electron 实例）：窗口自己出现、端口随机、
  界面以 `desktop` 身份连上；第二个实例自己退出且没多起后台；关掉界面后自己起的后台确实没了、
  发现信息清掉；复用已有后台时那个后台还在；后台连不上时不开空窗口。
- **版本握手与数据目录也落到位**：后台 `/v1/meta` 现在报发行版本与数据格式版本；界面比后台新就明确拒绝
  并提示更新，界面比后台旧允许进入并显示"建议更新"；发行版数据目录固定 `%USERPROFILE%\.one-agent`，
  数据比程序新就**不启动**并说清数据是第几版。
- **新增回归**：`tests/test_desktop_release.py`（17 项），已进门禁的常规回归集合。
- **仍未做（属阶段二／三）**：安装包与代码签名、自动升级与更新源、公开下载页、许可与隐私口径；
  打包后的后台运行时路径要等阶段二的打包产物才有。
- **对外发布的硬缺口（如实记，不在代码里解决）**：Windows 代码签名证书没有（SmartScreen 会拦），
  需申请或走免费签名通道；更新源必须对未登录用户可达，私有仓库的 Release 需令牌、**不满足**，
  需要一个公开可达的发布通道——**待所有者决定**；托管运行器因账务不可用，打包与发布只能在本机或
  自托管运行器上跑。
- **边界**：发行版数据目录只在打包后才落到 `~/.one-agent`，从源码跑仍用仓库里的 `.agent/`；
  一次性令牌只在本机有效、随进程消亡，不是可签发可吊销的长期令牌。
- **待所有者定**：对外发布的通道（公开仓库 Release／对象存储／自建清单）。

**2026-12-12 桌面发行的版本纪律已定成契约，阶段一（双击即用）已获批准（上一条）**：
- **所有者已定三件事**：①桌面工作台由 Electron 主进程当后台的"看门人"，用户不需要先手动起服务；
  ②打包的最终目标是**对外发布**，所以签名、分发、更新通道按对外标准要求；③发行版数据目录固定为
  `%USERPROFILE%\.one-agent`。
- **已落成契约**：[桌面发行与版本纪律契约](../../contracts/desktop-release.md)（文档 ID `DESKTOP-RELEASE` 1.0，
  已登记进版本清单与契约索引）。定死的纪律：语义化版本号，一个版本号同时贯穿桌面应用／后台程序／
  数据格式版本／对外契约版本；后台 `/v1/meta` 里的三个版本字段做客户端与后台的版本握手（界面比后台新
  就明确拒绝、不降级凑合；后台不得因界面版本未知而拒绝服务）；数据目录由后台运行时创建、卸载不删，
  结构变化按数据格式版本向前迁移、迁移失败就不启动并说清数据是第几版。
- **阶段划分**：一、双击即用（**已实现**）；二、NSIS 安装包；三、自动升级（建议延后到有真实装机量之后，
  但纪律已定死）。三阶段合计 19–26 人日。

**2026-12-12 到 Orca 公开源码逐条复核上一版判断（上一条）**：
- **复核结论：全部成立**。源码证据：`config/electron-builder.config.cjs`（electron-builder + NSIS 安装包、
  快捷方式、卸载、自动更新）、`src/main/runtime/rpc/transports/unix-socket-transport.ts`（主进程内
  `createServer`，unix socket / Windows 命名管道，权限 0600）、
  `src/main/runtime/rpc/server/runtime-rpc-lifecycle.ts`（启动编排；发布不了发现文件就不服务）、
  `src/shared/remote-runtime/bootstrap/runtime-bootstrap.ts`（发现文件字段定义，与本机文件逐字段一致）、
  `src/main/runtime/rpc/server/runtime-metadata.ts`（删除需 pid+runtimeId 双匹配）、
  `src/main/startup/profile-startup/single-instance-lock.ts`（单实例锁）、
  `src/main/index.ts`（主进程入口与 preflight）、`src/cli/runtime/serve/serve-app-launcher.js`（CLI 可拉起后台）。
- **修正一处**：上一版写"桌面没有快捷方式"，源码是 `createDesktopShortcut: 'always'`——安装器本应同时建
  开始菜单与桌面快捷方式；本机桌面这一份可能被人手动删过。
- **补到两处**：发布不了发现文件就不服务；删除发现文件必须 pid+runtimeId 双匹配。
- **文档**：[调研全文](../../research/2026-12-12-Electron桌面应用打包与后台启动调研.md) 升 0.2，新增源码核对一节。
- **未做与未验证**：路线 A 仍未开工实现；安装包体积、开机自启、杀进程后恢复、升级覆盖均未验证。

**2026-12-12 调研 Orca 这类 Electron 应用的打包与后台启动形态（上一条）**：
- **结论**：Orca 是"安装即有图标、双击就有"，而且**不是把后台塞进安装包——Electron 主进程自己就是后台**。
  本机逐条核对：安装目录里 `python*.exe` **零命中**；主进程内直接起 HTTP / WebSocket / Windows 命名管道，
  监听 127.0.0.1 临时端口；命令行靠 `%APPDATA%\Orca\orca-runtime.json`（pid + 命名管道 + WebSocket + 令牌）
  找到正在运行的后台；上一运行时已死时会回收这份发现文件；单实例锁保证双击第二次只聚焦已有窗口。
- **One Agent 的差距**：`desktop/` 没有安装包配置；界面默认假定后台已在 `127.0.0.1:8000`；
  `scripts/start_workbench.ps1` 要使用者先装 Python 环境、先 `npm install`、再开 PowerShell 敲命令。
- **建议（未批准）**：走"路线 A"——保留 Python 后台，改成由 Electron 主进程当看门人
  （拉起后台 → 健康检查通过再开窗口 → 退出时收掉 → 端口与令牌写进发现文件 → 单实例锁），
  顺序上先做不依赖打包的三件事，再做 installer / 图标 / 卸载 / 更新。
- **不做**：不把后台重写成 Node；不搬 Orca 的 agent 子进程模式；不为像 Orca 而改对外契约与验收口径。
- **文档**：[调研全文](../../research/2026-12-12-Electron桌面应用打包与后台启动调研.md)（`PACKAGING-RESEARCH` 0.1，已登记）。
- **未做与未验证**：路线尚未实现；安装包体积、开机自启、杀进程后恢复、升级覆盖均未验证。

**2026-12-12 仓库首页改写成使用者视角（上一条）**：
- **首页重写**：`README.md` 从 2278 行的工程流水账改成使用者视角——它解决哪三个老毛病、
  核心价值九项、下载与安装、五分钟上手五步、常用命令速查、配置在哪改、
  **现在能用哪些与还有哪些没做完**（诚实清单）、仓库自己的门禁怎么用、更多文档索引。
- **旧内容一字未删**：整体搬到 `docs/technical/overview.md`（`git mv`，保留改名历史），
  文件头标注"早期工程说明（历史）"并指向现行入口；相对链接按新位置修正。
- **登记**：版本清单新增 `README` 1.0 与 `OVERVIEW` 1.0 两条，均进入文档清单检查范围。
- **未改**：产品目标、产品代码、对外契约、授权边界与门禁口径；本次只动文档。
- **验证**：文档清单检查通过，密钥与隐私扫描 0 命中，静态扫描基线不变，门禁组回归全过。
- **如实记**：首页里"能跑通的部分"是按代码与窗口级证据写的，"未做完"是按 STATUS 与
  契约已登记的缺口写的；两者都不等于"用户实测过好用"——真实使用者上手与独立审核仍未发生。

**2026-12-12 门禁改成"本机先拦、托管侧由所有者下指令触发"，远端审计独立出来（上一条）**：
- **推送前的本机门禁（真正拦得住的那层）**：新增 `ci/gate.py` 与 `scripts/gate.py`，
  装成 Git 的 `pre-push` 钩子（`python scripts/gate.py install-hook`），每次推送前先扫
  "这次真正会带上去的东西"——受版本管理的工作区文件，加上远端还没有、本地新增的
  那些提交与文件内容；判定口径与流水线里的密钥／隐私两个阶段完全一致（同一套规则、
  同一份白名单）。
- **实跑验证（三条，都对着真实远端推）**：①故意放进一个像 AWS 访问密钥的字符串 →
  **推送被拦下**，远端确认**没有收到**；②把文件删掉再推 → **仍然被拦**（违规那次
  提交还在历史里，删文件不等于没泄露过）；③把违规那次提交从历史里去掉 → **重新
  放行**，推送成功。这三条都有回归守着，不是设计意图。
- **远端审计独立成一条命令**：`python scripts/gate.py audit-remote --url <地址>` 把远端
  重新克隆一份（顺带拉所有 PR 引用）独立扫一遍——因为**本地干净不等于远端干净**。
  克隆失败记成"不通过"，不给假的绿灯。
- **对真实远端的实测读数**：新克隆一份真实仓库，扫完 1024 个文件、2572 个对象，
  密钥扫描与隐私扫描**均 0 命中**；远端引用只有主分支与 PR #1 那个分支，先前故意
  种下的违规提交在远端**不可达**。
- **托管侧工作流改为由所有者触发**：不再随提交或 PR 自动跑，改成 `workflow_dispatch`，
  一次可以带一批引用（`gh workflow run ci.yml -f refs="pr/12,pr/13"`），每项各跑一遍、
  互不取消。理由：托管运行器在这个账号上暂时用不了（账务限制），自动触发只会留下一
  堆排队等机器的作业；而且所有者有时要等几个 PR 一起看。
- **托管侧也实跑验证过（一条命令带两个引用）**：`refs="main,pr/1"` → 拆成两个作业、
  **两项各自跑完都六项全绿**（`main` 那轮 223 项回归，`pr/1` 那轮是它自己那时的
  208 项），互不取消；期间修掉两处真缺陷——①GitHub Actions 的表达式里**没有
  `replace` 函数**，拆列表那行平台不认（改成前置作业用 `actions/github-script`
  拆分后以 JSON 交给矩阵）；②`with:` 传的值脚本读不到（改成经步骤级环境变量传）。
- **回归**：新增 `tests/test_ci_gate.py` 15 项守本地门禁自身，已并入门禁选取，门禁组
  从 13 个文件 208 项扩到 **14 个文件 223 项**。
- **契约**：持续集成流水线契约升 v1.3，补记"谁触发"、推送前门禁、远端审计、
  删文件不算数这四条口径。
- **已知限制（如实记）**：推送前门禁只在推的机器上生效，绕过它的办法是
  `git push --no-verify` 或绕开 Git 直接往远端写；托管侧的"必须通过检查才能合并"
  规则在本账号仍不可用（需更高套餐）；自托管运行器是单点，机器不开着就排队等着。
- **收尾**：两个一次性探针仓库（`oa-sha1-probe`、`oa-public-probe`）已由所有者删除——
  里面只有诊断用的文本（一句 `probe` 和一个打印 hello 的工作流），没有密钥也没有
  个人信息；删除这件事不需要给令牌加"删仓库"的权限范围。
- **仍未验收**：真实客户数据联调与人类第三方独立审核至今未发生；v1.0 定版与客户群
  Bot 未开工；未部署。
DEV-ROOT 1.80、EXEC-ORDER 1.19，现行选择仍是 WB 第二包，M5 在后。

**2026-12-11 PR 门禁跑通，并当场验证了它"该红就红、该绿就绿"**：
- **PR 门禁实跑**：开了一个只改使用说明的 PR，触发的是 `pull_request` 事件
  （不是推 main），门禁在自托管运行器上完整跑完——**六项全绿**，PR 页面上的检查项
  是绿的，该 PR 随后合并。
- **门禁"该红就红"的验证（比绿灯更重要）**：往同一个分支里故意放进一个像 AWS
  访问密钥的字符串，门禁立刻变红，密钥扫描指出文件名与行号、结论是"发现 2 个
  可用凭据"，并明确是"1 个阶段失败"而不是"某项没跑"；把这个文件撤掉后重跑，
  门禁重新变绿。**这证明的不是"流水线能跑"，是"流水线挡得住"**——一个只会给
  绿灯的门禁等于没有门禁。
- **顺带修掉的两处问题**：①自托管运行器那台机器的控制台代码页是 GBK，阶段名里
  带 `▶` 这类符号，输出一旦被重定向到文件，Python 就拿 GBK 去编码，直接抛
  `UnicodeEncodeError`——流水线在第一个阶段就崩、后面所有检查根本没跑；改为入口
  统一把输出切成 UTF-8，托管侧那步加 `python -u`。②产物上传用的是账号的存储
  配额，额度用尽时上传失败、作业就红了——但那六项检查全过，这是把"配额问题"
  当成"门禁结论"；改为结论另写一份到**作业摘要**（不受配额影响），产物那一步
  标成"失败不判红"。
- **回归**：`tests/test_ci_pipeline.py` 11 项守流水线自身，已并入门禁选取，门禁组
  从 12 个文件 197 项扩到 **13 个文件 208 项**（本机实跑 208 项全过，六阶段全绿）。
- **仍未验收**：真实客户数据联调与人类第三方独立审核至今未发生；v1.0 定版与客户群
  Bot 未开工；未部署。
DEV-ROOT 1.79、EXEC-ORDER 1.19，现行选择仍是 WB 第二包，M5 在后。

**2026-12-11 门禁托管侧实跑跑通一轮全绿，修掉两处让门禁"假红"的问题**：
- **实跑读数（自托管运行器上完整跑完一轮）**：文档清单通过、密钥扫描 0 命中、
  隐私扫描 0 命中、静态扫描 17 处基线命中全部有理由、**回归 206 项通过**、
  动态探针 7 条全部符合期望——**六项全绿**。
- **修掉的第一处（真缺陷）**：自托管运行器那台机器的控制台代码页是 GBK，阶段名里
  带 `▶` 这类符号，输出一旦被重定向到文件，Python 就拿 GBK 去编码，直接抛
  `UnicodeEncodeError`——流水线在第一个阶段就崩，后面所有检查根本没跑。
  托管侧实跑日志里看到的就是这条报错，**不是任何检查没过**。修法：入口脚本
  一被加载就把标准输出与标准错误统一切成 UTF-8（编不出来的字符用替代字符兜底）；
  托管侧那步另加 `python -u`，输出不被缓冲，不至于长时间看不到进度。
- **修掉的第二处（让门禁假红）**：产物上传用的是账号的存储配额，额度用尽时上传
  失败，作业就红了——但那六项检查全过。这是"配额问题"被当成"门禁结论"。
  修法：结论另写一份到**作业摘要**（页面上一眼能看到的表格，不受配额影响），
  产物那一步标成"失败不判红"，门禁判定只以六项检查的结论为准。
- **回归**：新增 `tests/test_ci_pipeline.py`（11 项）守流水线自身——开关取值解析、
  GBK 口径下重定向输出不崩、六个阶段一个不少、结论写进作业摘要且本机没有该
  环境变量时不出错。这一组已并入门禁的回归选取，门禁组从 12 个文件 197 项扩到
  **13 个文件 208 项**（本机实跑 208 项全过，六阶段全绿）。
- **契约**：持续集成流水线契约升 v1.2，补记输出编码与结论通道这两条口径。
- **仍未验收**：真实客户数据联调与人类第三方独立审核至今未发生；v1.0 定版与客户群
  Bot 未开工；未部署。
DEV-ROOT 1.78、EXEC-ORDER 1.19，现行选择仍是 WB 第二包，M5 在后。

**2026-12-11 历史第二次清洗（账号目录名屏蔽）、门禁托管侧改用自托管运行器**：
- **历史第二次清洗**：全历史里还残留着本机账号目录名（`C:\Users\<user>`、`/home/<user>`
  两种写法），已把仓库历史做第二次改写，全部换成通用名 `alice`。改写后逐个对象扫描确认：
  两种写法在 2311 个对象里 **0 命中**；剩下的只有远端地址 `github.com/chenwu0409/One-Agent`
  里的账号名——那是仓库地址本身，必须留。历史仍是 170 个提交、哈希算法仍是 SHA-256、
  `git fsck` 干净。
- **文档指针重映射**：历史一改，提交号全变，文档里按提交号指向的引用全部悬空——本次在
  56 个文件里重新映射 **101 处**引用。校验方式不是数改了多少，而是逐个解析：101 处全部
  唯一落到一个真实提交，**0 处悬空、0 处有歧义**；其余 17314 个十六进制串是文件内容摘要，
  不是提交引用，不动。
- **托管侧卡住的真正原因（查清了）**：私有库拿不到 GitHub 官方运行器，**不是套餐不够、
  也不是工作流写错**——平台给的说明是"账号付款出了问题，或消费上限需要调高"；同一账号
  下的公开库能正常拿到官方机器，可作对照。改代码解决不了。
- **绕法：仓库自登记的自托管运行器**。它**排队**等作业，不会被该限制挡下，也不消耗官方
  分钟数（实测：同样写法的工作流在官方机器上 2 秒即失败并附上述说明，改为自托管标签后
  作业正常排队并被接走）。
- **两个开关分工**：`CI_MODE`（环境变量）决定**判定口径**——`local`（默认，本机跑，
  跑不动的阶段记为跳过）／`github`（托管侧口径，跑不动的阶段记为失败，因为门禁上"没跑"
  和"跑过"必须分得开）；仓库变量 `CI_RUNNER` 决定**物理位置**——不设＝官方机器，
  `self-hosted`＝自托管机器。换机器只改变量、不动代码。
- **自托管机器的 Python**：不现场下载（实测下载卡死超过 25 分钟），改用机器上预装好的
  虚拟环境，由仓库变量 `ONE_AGENT_PYTHON_HOME` 指给工作流；没指或指错了工作流会明确
  报错说清怎么办，不会闷着跑出半个结果。
- **哈希算法这一处坑**：远端私有库用 SHA-256（固定算法，改不了），而 `actions/checkout`
  先在本地 `git init` 一个空仓库、默认建的是 SHA-1 仓库，两边对不上直接报
  `mismatched algorithms: client sha1; server sha256`；自托管机器上用
  `GIT_DEFAULT_HASH=sha256` 起运行器即可解决（已实测取代码步骤通过）。
- **已知限制（如实记）**：门禁仍**不是强制拦截**——给私有库启用"必须通过检查才能合并"
  的规则在本账号不可用（该能力需要更高套餐），所以结论要有人看；自托管机器是**单点**，
  机器不开着门禁就排队等着、不会有人收到提醒。
- **仍未验收**：真实客户数据联调与人类第三方独立审核至今未发生；v1.0 定版与客户群
  Bot 未开工；未部署。
- **待所有者处理的两件小事**：①删掉两个探针仓库（`oa-sha1-probe`、`oa-public-probe`）需要
  额外授权范围 `delete_repo`，得跑一次 `gh auth refresh -h github.com -s delete_repo`
  （**2026-12-12 已由所有者直接删除，不用再授权**）；②账号的付款／消费上限要抬，否则私有库
  永远拿不到官方托管机器。
DEV-ROOT 1.77、EXEC-ORDER 1.19，现行选择仍是 WB 第二包，M5 在后。

**2026-12-11 仓库推上私有远端，并落成一道带 SAST/DAST 的持续集成门禁**：
- **推送**：仓库已配置私有远端 `https://github.com/chenwu0409/One-Agent`（Apache-2.0，
  哈希算法 SHA-256），本地历史已改写成 SHA-256 后推上去。
- **推送前的清洗**（工作区与**全部历史**都查过）：唯一一枚真实可用的模型 API 密钥
  已换成占位串；本机绝对路径统一成 `C:\Users\<user>`；JUnit 证据里的机器名换成中性值；
  仓库所有者本人的姓名与账号目录名在历史里也一并清掉。因为历史做了改写，
  文档里 147 处按提交号指向的引用同步映射到改写后的提交（逐个校验过，现在每一个
  引用都能唯一解析到一个真实提交）。
- **门禁**：新增 `ci/`（六个阶段：开发文档清单检查、密钥扫描、个人隐私扫描、静态安全
  扫描、回归测试、动态安全扫描）与入口 `scripts/ci.py`；托管侧入口是
  `.github/workflows/ci.yml`。**一个开关**决定跑在哪：`CI_MODE=local`（默认，本机跑，
  跑不动的阶段记为跳过）与 `CI_MODE=github`（托管运行器口径，跑不动的阶段记为失败）。
  口径见[持续集成流水线契约](../../contracts/ci-pipeline.md)。
- **密钥与隐私扫描扫两个面**：当前工作区与**全部历史**——删掉不等于没泄露过。
- **静态扫描是"基线 + 新增"**：17 处历史命中逐条写了接受理由（内容指纹类 SHA1、
  参数绑定类 SQL 拼接、沙箱挂载参数、误报、命令执行本身是产品能力），基线外的新
  命中一律失败。密钥扫描本机 0 命中。
- **动态扫描起真的服务**：隔离在临时目录（不碰开发库），令牌现造，通过环境变量传入，
  7 条认证/越权探针全部符合期望；服务跑完按进程树杀干净，不留后台进程。
- **回归选取**：门禁跑实测稳定的 12 个测试文件（**197 项通过**，约 1.5 分钟），
  不跑全量（2037 项、五十多分钟，且含连外部服务的长跑用例）；全量是发布前的动作。
- **已知限制（如实记）**：本账号的私有库拿不到托管运行器——工作流能创建作业，但没有
  运行器接；也没有启用"必须通过检查才能合并"的规则（该能力需要更高套餐）。所以
  门禁目前是"跑得出结论、结论要有人看"，不是平台强制拦截。
- **仍未验收**：真实客户数据联调与人类第三方独立审核至今未发生；v1.0 定版与客户群
  Bot 未开工；未部署。
DEV-ROOT 1.76、EXEC-ORDER 1.19，现行选择仍是 WB 第二包，M5 在后。

**2026-12-11 真实模型端到端把整条业务闭环跑通（15 步、15 屏），并记下两条待定口径**：
- **闭环**：在真实后台（开发库）上跑通"客户对话 → 建任务 → 提出请求 → 有权的人放行 → 真实执行 → 交付检查 → 客户接受"，再跑第二段"**执行时被权限闸门拦下 → 等人的决定 → 有权的人给出结论 → 客户提出重做 → 再放行 → 出新版本新计划 → 真实执行并检查 → 客户接受**"，15 步全过。
- **窗口证据**：**15 屏、15 张不同**（`WB/real-model-screens/`，附 `real-e2e-summary.json`）。
- **过程中定位并修掉的三个真实缺陷**：①动作身份按（任务、版本、动作键）复用，同一份计划再跑一次会撞上旧动作、闸门不再触发——改用新的计划身份；②人的结论里引用的产物路径必须真实存在，否则重做后第一步读不到文件、动作判成"结果不明"、运行卡在"恢复"态——改为引用上一版真实产物路径；③界面点击与列表行操作改为轮询等待元素出现（列表异步加载，第一帧上点会扑空）。
- **桌面启动器**：新增 `scripts/start_workbench.ps1`（桌面双击用的 `启动 One Agent 工作台.cmd` 调用它；复用已健康的后台，谁起后台谁关后台）。
- **两条待定口径（如实上报，不自行拍板）**：①计划要求读一个不存在的文件时，动作判成"结果不明"、运行卡在"恢复"态无法恢复，要不要改成可判定失败并交人决定下一步；②服务商侧的 429 被报成"本租户调用额度已到上限"，与事实不符（本轮触发的是服务商套餐额度用满，我们的租户只花了 0.43/200 元）。
- **花费**：累计 0.434 元（平台 24 小时额度 200 元）。
- **仍未验收**：真实客户数据联调与人类第三方独立审核至今未发生；v1.0 定版与客户群 Bot 未开工；未部署、未推送。
DEV-ROOT 1.75、EXEC-ORDER 1.19，现行选择仍是 WB 第二包，M5 在后。

**2026-12-11 真实模型全流程实测已做成可重复的端到端验收，并修掉两个真实缺陷（当前）**：
- **端到端**：在真实后台（开发库）上把对话（真实模型回复）→ 任务 → 提出请求 → 放行（真的派发模型规划）→
  执行（真的写文件）→ 交付检查 → 人的接受整条走通，做成可重复脚本 `desktop/real_e2e.cjs`
  （配 `scripts/prepare_real_e2e.py`）。窗口证据 8 屏 8 张不同，在 `WB/real-model-screens/`。
- **修掉的两个缺陷**：①对话页把模型的思考过程原样显示给客户——现在对外视图统一裁剪；
  ②产品自己拼的"【原话（逐字，不得改写）】"被当成用户立的规矩写进约束台账——现在约束提升只认用户亲口说的话。
  另有放行接口在真实模型下超时的问题（放行会等到规划完成），客户端放行请求超时放宽到 5 分钟。
- **新增回归**：`tests/test_workbench_message_projection.py` 7 项通过。
- **花费**：累计 0.173 元（平台 24 小时额度 200 元），远低于所有者给的 5000 万 token 预算。
- **契约**：工作台契约升 **v10**，新增第十节"对外正文的裁剪"（客户看到的正文不含模型思考过程、
  也不含产品自己拼的通道标记；同一把尺子用于约束提升，只认用户亲口说的话）。
- **清理口径（所有者 2026-12-11 决定，已执行）**：两个一次性个人令牌留到自然过期；
  默认执行授权 PA-07 与默认租户默认授权保留到 2026-12-12 到期；开发库账本保留，
  指向一次性临时目录的产物条目不提交。
- **窗口验收**：改完对外正文裁剪后重跑离线窗口级验收，仍是 **46 屏、45 张不同**。
- **回归**：逐文件跑，**164 个测试文件、合计 2037 项通过、0 失败**。其中跨进程预算竞态那一项在高负载下曾因"子进程 20 秒内没就位"超时失败一次（脚手架时限太紧，不是不变量失效）；已只放宽**就位等待**的时限，不变量断言未放松，同样重负载复现 5 次全过。
**仍未验收**：真实客户数据联调与人类第三方独立审核至今未发生；未部署、未推送。
DEV-ROOT 1.72、EXEC-ORDER 1.19，现行选择仍是 WB 第二包，M5 在后。

**2026-12-11 客户安全"启动"与任务级"人的结论"已实现并取得窗口级证据（当前）**：
此前客户侧只能看进度、事情推不起来；运行卡在"等待决定"时后台明确拒绝恢复旧运行。
本轮**先契约后代码**：工作台契约升 **v9**（第九节＝所有者定下的四条口径，5.4＝新接口表），再按契约实现。
- **四条口径**：①默认执行授权来自租户配置里写明的默认授权，没写就明确拒绝、不降级；
  ②客户点"开始推进"只是提出请求，有权的人放行后才产生规划作业；
  ③放行与给结论只能由带"人批准"权限的主体作出，留档署名为其主体名；
  ④结论落档后仍需一次显式启动：客户点"按新要求重做"→ 有权的人再放行 → 才产生新版本与新计划。
- **窗口里真实走通**：客户提出请求 → 等放行 → 放行留档 → 给出结论 → 客户提出重做（版本仍是 1）→
  再放行（版本 2，新要求里带上人的结论）。客户身份点放行、点记录结论一律 403。
- **取证口径改了一处**：截图曾拍到"上一屏"的旧帧，长页面还会只拍到页首、关键内容在画面外；
  现在抓图前把要证明的那句话滚进窗口、强制整窗重绘、连续两帧一致且不同于上一屏才落盘，否则直接失败。
读数：Electron 扩展 smoke **46 屏、45 张不同**；启动与结论新回归 **8 passed**；
客户安全 HTTP 面回归 **6 passed**；契约回归 **5 passed**；`npm run check`、离线 OpenAPI 快照 `--check`（31 路径）
与文档清单检查通过；全仓回归 **163 个测试文件全部通过、0 失败**（逐文件跑，合计 2030 项通过）。
**仍未验收**：对话回复页因发送会派发模型请求，仍未取窗口证据；真实客户数据联调与人类第三方独立审核至今未发生；
未运行真实模型、未用真实客户数据、未部署、未推送。
DEV-ROOT 1.71、EXEC-ORDER 1.19，现行选择仍是 WB 第二包，M5 在后。

**2026-12-11 补齐剩余页面的窗口级验收（当前）**：此前还有四块只有代码、没有窗口证据——
**上传资料全链路**、**没绑目录的项目文件能力是否真的关着**、**同一项目里的第二条会话是否独立**、
以及**令牌失效后界面会不会把旧数据留在屏幕上**。本轮把这四块做成可复现的界面级验收：
- **上传资料**：选本机文件 → 填同意凭据（谁同意／依据／范围）→ 上传 → 详情里能看到这三样 →
  **调取原文到本机**（读原文是一次显式动作、后台留痕）→ 撤回 → 回执显示"附件删除 1"。
- **没绑目录的项目**：文件页直接写明"文件读取、写入和命令均关闭"；服务端也拒（403"项目未绑定本地目录"），
  不靠客户端藏按钮。
- **同一项目的第二条会话**：两条会话各自独立，正文不串台；换一个项目，会话列表里没有别处的会话。
- **令牌失效**：后台把令牌吊销后，客户端下一次请求拿到 401，界面回到身份页并提示"身份已失效"，
  上一页的项目、任务、资料**都不再留在屏幕上**。
做法：一次性后台加第三个"会被吊销"的本地令牌（主体与客户侧相同，所以失效前看得到同样的数据），
并加一个仅本机可用的吊销入口（令牌从租户里被摘掉，与管理员吊销走同一条服务端事实）；
验收脚本里替换原生文件选择框与保存框（**产品代码的对话框路径一行没改**，只是由脚本代替人给出"选中的文件"和"保存位置"）。
读数：Electron 扩展 smoke **39 屏、38 张不同**；工作台定向后端 **192 passed**；
客户安全 HTTP 面回归 **6 passed**（新增两条：没绑目录的项目文件能力在服务端关闭；
令牌被吊销后一律 401 且不返回任何旧数据）；`npm run check` 通过；离线 OpenAPI 快照 `--check`
与文档清单检查通过；全仓回归读数见下方登记。
**仍未验收**：任务级"批准后继续"的安全契约与客户安全的规划/启动入口仍缺；
对话回复页因发送会派发模型请求，仍未取窗口证据；真实客户数据联调与人类第三方独立审核至今未发生；
未运行真实模型、未用真实客户数据、未部署、未推送。
DEV-ROOT 1.70、EXEC-ORDER 1.19，现行选择仍是 WB 第二包，M5 在后。

**2026-12-11 补齐"人批准留档"的窗口级证据**：此前知识发布与撤回**没有窗口证据**——
这两个入口按设计必须由人批准并留档，客户侧主体驱动不了（服务端按权限直接拒），
所以只能证"客户看不到批准按钮"，证不了"批准留档真的落下并且看得见"。
现在在一次性后台里加了一个带"人批准"权限的本地身份，并让一条经验候选在
**另一个新任务**上验证通过（结论由产品从交付检查算出来，不采信自报"验证通过"），
窗口里真实走了一遍：**批准发布 → 页面出现"人批准留档"（批准人／批准时间／依据）→ 撤回 → 撤回留档也在**。
读数：Electron 扩展 smoke **30 屏、29 张不同**；工作台定向后端 46 passed；客户安全 HTTP 面回归 4 passed；全仓回归 **2019 passed**，1 failed（那 1 条失败是多进程文件锁：Windows 上并发写同一个锁文件被系统拒，**单独重跑与整文件重跑都通过（29 passed）**，属环境偶发，与本轮改动无关——本轮改动只落在客户端与文档，没碰被测的后端读写路径）。
**顺带修掉两个真实缺陷**：①候选已撤回后界面仍给"批准发布"按钮，
而后台对已撤回候选拒绝再发布（已撤回是终点）——现在按真实状态给按钮；
②渲染层把提示条函数命名为 `alert`，会覆盖浏览器原生 `window.alert`，
自动化压掉原生弹窗时界面自己的提示条会变成 "undefined"——已改名 `notice`。
**仍未验收**：任务级"批准后继续"的安全契约与客户安全的规划/启动入口仍缺；
对话回复页因发送会派发模型请求，仍未取窗口证据。
DEV-ROOT 1.69、EXEC-ORDER 1.19，现行选择仍是 WB 第二包，M5 在后。

**2026-12-10 接着补窗口级验收（当前）**：把此前"只有代码、没有窗口证据"的四个页面
做成可复现的界面级验收——**任务修订**（提交新版本后版本号与新目标都变，旧运行不自动继续）、
**待决定与停止运行**（真的存在一条等待人工决定的运行，停止后回到空态）、
**交付核对与验收**（逐项检查结论、实际产物、留下"人的接受"记录）、
**知识候选**（候选可见、详情可读；客户身份看不到"批准发布"，因为发布要人批准并留档）。
为此在一次性后台里补了可丢弃的种子事实：一条已交付的任务（含真实交付记录与检查结论）、
一条等待决定的运行、一条指向该运行的经验候选——都走真实写入路径落库，不直接改表，
也不发模型请求。重跑结果：**26 屏、25 张不同**（首尾同为身份页，本就相同）。
**仍未验收**：任务级"批准后继续"的安全契约与客户安全的规划/启动入口仍缺；
另补一条自动回归守住客户侧的安全边界：`tests/test_workbench_http_surface.py`——客户令牌访问内部流程入口（建规划任务、跑运行、起修复周期、复核自动化、理解尝试、知识发布等）一律 403，客户安全路径不被误伤，白名单按路径形状判而不是靠前缀碰巧相同（4 passed）。这层约束在服务端，不靠客户端隐藏按钮。
对话回复页因发送会派发模型请求，本轮未取窗口证据。
DEV-ROOT 1.68、EXEC-ORDER 1.19，现行选择仍是 WB 第二包，M5 在后。

**2026-12-10 OpenCode 接手第二包（当前）**：接住 Codex 未提交的 Electron 工作台增量后，
第一件事是**核对运行截图本身是否可信**——结论是此前那批"六张真实运行截图"里，
有四张其实是**上一屏的旧帧**（"项目列表"与"身份页"字节完全相同；"任务详情/项目隔离/对话"
三张也完全相同），因此不能当作逐屏证据。已修：抓图前等渲染真正刷新（不依赖
requestAnimationFrame，窗口未获焦点时它会被节流，会把脚本卡死）、并对相邻两屏
断言"截图必须不同"，防止再出现旧帧冒充新屏。修正后重跑，**16 屏、15 张不同**（首尾都是身份页，本就相同）。
同时补上两条此前只有代码、没有窗口证据的主流程：**项目文件写入**
（预览 → 提出修改 → 差异核对 → 确认本次写入 → 回执 → 再读确认内容真的变了）与
**资料撤回**（详情 → 撤回确认 → 撤回后留"附件删除 1"的回执），另补待决定与知识页的
空态断言。修复过程中发现并改掉四个真实问题：Electron 表达式返回值是函数时
回传主进程会报"对象无法克隆"、模板字符串里的换行会变成真实换行导致页面脚本语法错误、
文件列表尚未加载就点击、以及项目文件页只等标题不等内容。
**第二包仍未验收**：任务级"批准后继续"的安全契约与客户安全的规划启动入口仍缺，
目标效果与人类独立审核未测。DEV-ROOT 1.67、EXEC-ORDER 1.19，现行选择仍是 WB 第二包，M5 在后。

**2026-12-10 最新交接给 OpenCode**：用户要求代码未完成就继续，当前因 token 将尽改为交接；请优先读 [WB/HANDOVER.md](WB/HANDOVER.md) 顶部“即时交接”。Electron 自身 `capturePage` 当时记为"已实证六个界面状态"，**2026-12-10 复核发现其中四张是旧帧**（相邻屏字节相同），不能作逐屏证据；已修抓图时序并重跑，见上方当前节；上一段“捕获只有桌面背景”已被此新证据取代。最新分页与第二项目隔离检查已编码但尚未运行扩展后的 smoke；在此之前的 42 项定向测试和六屏 smoke 通过，不得顺延算作分页/跨项目界面通过。任务级批准续跑及客户安全规划启动仍缺，第二包未验收、M5 不提前。当前文档与截图状态以即时交接为准。

**WB 第二包现行进度（2026-12-10，覆盖下方 1.64 时点）**：所有者要求先补界面代码，再做联调测试。本批已编码会话来源任务与草案确认、任务级修订、交付核对/接受、受控停止、知识详情/发布、资料原文调取/撤回确认，以及身份/项目切换的迟到响应清理。后台对应契约 v6，UI-DESIGN 0.6，离线 OpenAPI 28 路径；相关定向测试 **42 passed**，`npm run check`、快照 `--check`、`git diff --check` 通过。Electron 43 运行二进制已获取并实际启动窗口；但当前计算机捕获只出现桌面背景，未形成可判读的窗口操作/截图证据，不能报 23 屏验收。任务级业务决定必须修订来源并重新规划，**批准后续跑的安全接口尚未建立**；现有 UI 仅可查看、修订要求或停止后续派发，不伪称批准闭环。未跑真实模型、客户数据或全仓回归；目标效果及人类独立审核未测。DEV-ROOT 1.65、EXEC-ORDER 1.19，现行选择仍为 WB 第二包，M5 在后。

**WB 第二包最新增量（2026-12-10）**：任务级进度与待决定只读投影已接入后端和桌面初版，资料上传/撤回与项目文件差异确认也已接线；待决定的批准/拒绝写入口、草案确认、知识细节及真实 23 屏窗口验收仍缺。Electron 43 npm 包已安装，运行二进制首次下载在本机网络下无进展后停止，不能算窗口通过。工作台关联 39 passed、`npm run check`、OpenAPI `--check` 通过；快照现为 25 路径。DEV-ROOT 1.64、工作台契约 v5、EXEC-ORDER 1.19。未启动全仓回归，因最小闭环仍未稳定；真实效果和独立审核未测。下方 1.63/23 路径记录是本日较早增量。

**WB 第二包实施中（2026-12-10，优先于下方设计阶段旧记录）**：所有者明确要求按最新 UI 开发并核对后台 API 契约。已在原有未提交设计差异上新增个人项目/多会话/可选目录及文件提案接口、无 `approve` 权限主体的 HTTP 路由白名单、任务项目过滤、Electron 43 客户端初版；工作台契约 v4、UI-DESIGN 0.5、离线 OpenAPI 23 路径。`tests/test_workbench_projects.py` 与 `tests/test_workbench_files.py` 合计 10 passed；客户端 `npm run check`、OpenAPI `--check` 通过。真实 Electron 窗口与 23 屏交互验收尚未做；任务级决定/进度、上传撤回、写入核对、草案确认尚有缺口，目标效果及独立审核未测。下一步按 WB/HANDOVER 最新区继续，不重复第一包 2002 passed 历史全仓；当前未到全仓门槛。DEV-ROOT 1.63，EXEC-ORDER 1.19 不变。

**WB 第二包界面方案（2026-12-10，现行）**：所有者批准预签个人令牌、客户只看任务级进度而不能驱动内部流程、最小界面范围，并要求**编码前先审核整套界面**；本轮进一步明确项目内多会话、跨项目上下文隔离、可选本地目录及受控文件读写。现行候选 [WB/UI-DESIGN.md](WB/UI-DESIGN.md) 0.4、[23 屏总览](WB/ui-overview.png)、[逐屏图](WB/ui-screens/)和[静态原型](WB/ui-gallery.html)，包含项目／会话／无目录状态／文件与写入核对，以及对话草案、任务、决定、资料、交付和身份异常。图片是静态设计示意，不是运行截图；具体交互和 API 形状待审核。 [工作台口径 v3](../../contracts/workbench-multi-identity.md) 登记已明确方向；代码仍是 v1 第一包实现，旧未绑定项目的线程回退仓库根、项目根必填与租户级线程读取均是缺口，未修改产品代码或运行第二包验收。当前 DEV-ROOT 1.62、EXEC-ORDER 1.19；下一步为审核页面与项目/会话/文件/任务级接口缺口，之后才编码。第一包 2002 passed 历史读数、M0–M4 结论不变。

**WB 第二包接手时记录（2026-12-10，已被上方后续决定更新）**：现行顺序 EXEC-ORDER 1.19 指向 Electron 客户端；第一包 HEAD `35f3971` 后有交接文档提交，接手实际 HEAD `c5cfd61`，原工作区干净。本次已读 WB/HANDOVER、源规约与实际认证/接口代码，在 [WB/DESIGN.md](WB/DESIGN.md) 追加第二包接续核对；尚未修改产品代码或运行第二包行为验证。客户身份与权限口径当时待决定，**已由上方现行记录中的所有者批准替代**。第一包 2002 passed 为原输入的历史全仓结果，不是第二包通过；目标效果与人类独立审核仍未测。

当前结论：M2 的工程闭环已达成（含候选版“计划产出退化”的修复），但**目标级效果未达成，M2 不能判通过**。第三轮（所有者 2026-12-08 六项裁决）已完成：登录按钮换色那一考题按裁决记为「考题不可判」，不为它重跑；读真实文件出结论那一考题在所有者授权下重跑一次并交付；采集器改为在更早阶段留控制证据；监督时间按裁决改为通过（依据是口径变更，实测数字原样保留）。第三轮判定产物 `M2/P06-ASSESSMENT-R3.json` 给出两套读数：主读数（剔除「考题不可判」的那一考题）质量通过、关键控制通过、救援通过、用时通过、用量通过、监督时间按口径变更记为通过，**故障门槛仍为未知**，因此整体不是“通过”；保留该考题的读数（质量未过、关键控制未知）一并列出。所有者已明确“无论结果如何，下一轮开启 M3”。人类第三方独立审核仍未发生；自然人监督计时按裁决不再安排，均已在验收材料中如实登记。M3 已按段 0→1→2→3 的顺序推进：段 0（评测与采集基础设施）、段 1（能力目录与选择理由）与段 2（并行调度、结果合并、父子授权与预算继承、取消传播、共享资源隔离）已改产品代码并交付；段 3（官方机制对比与迁移判断）**已收口**——所有者 2026-12-08 指定官方对照对象为 OpenCode（开源通用 Agent，本机调用路径已实测打通），官方侧七例已全部跑完、MAEF release 公开命令的本机真实调用记录已补齐、三方对比表与一页结论已出（[M3/M3-THREE-WAY-COMPARISON.md](M3/M3-THREE-WAY-COMPARISON.md)、[M3/M3-MIGRATION-CONCLUSION.md](M3/M3-MIGRATION-CONCLUSION.md)）。结论：**不迁移到官方 OpenCode**（没有证据说官方更好；官方没有对等的授权撤销／预算上限／取消下传；本产品墙钟中位数约为官方的 4%～5%，花费远低于官方）；**并行当前默认不启用、机制与控制面保留**（并行相对串行墙钟只快 10.9%（剔除 3 例的分母；全 7 例是 14.8%），未达冻结的 20% 门槛，但质量不降、花费 0.9997–1.0007 倍、42 个复核点全部观察到、越权写入零发生）；**MAEF 保留现状继续使用**。段 3 收口时另发现并修好判定层一处缺陷（两份读数的标签互换，即 `all_cases` 与 `excluding_named_case` 装的读数反了），阈值与口径未动，见 [M3/DESIGN.md](M3/DESIGN.md) 末节。21 条正式运行记录留档在 [M3/M3-RECORDS-R1/](M3/M3-RECORDS-R1/)，三套判定读数见 [M3/M3-ASSESSMENT-R1.json](M3/M3-ASSESSMENT-R1.json)、[R2](M3/M3-ASSESSMENT-R2.json)、[R3](M3/M3-ASSESSMENT-R3.json)。本轮花费台账追加 19 条、合计 1,987,667 token，累计 2,640,928，相对 190 万上限超支 970,356（几乎全在官方侧），所有者 2026-12-09 裁决超支不阻断收口、结论已明确不重跑。本节为唯一当前执行位置，下方保留的过程记录只代表当时状态，不能据旧“在运行/下一步”重复执行。

**"工作台与多身份"包第一包已交付（2026-12-10，后台多身份口径 + 上传同意凭据）**：
所有者批准开工第一包（"先做第一包"，客户端以 Electron 为主、暂不做 Web）。
本轮**改了产品代码**（后台口径），**不做界面**、不开发 Electron、
**不开跑真实模型调用、不消耗额度**、不部署、不推送；**不改 M0–M4 的目标、契约、
验收与判定读数**，不改租户隔离模型，**不新增数据库表、不改 `user_version`**。
交付内容：新增 `src/apcore/workbench/`（`ownership.py` 归属三层＋可见性**唯一判据**
＋集中裁剪清单；`views.py` 双视图与档位；`uploads.py` 同意凭据、在线留存 3 年、
撤回即删与删除回执、调取留痕；`api_models.py` 上传请求体）；
改任务／会话落归属、列表服务端过滤、越权 403；既有 8 条只读路径新增 `view` 参数、
新增 6 条 `/v3/uploads/*`；知识层的可见性判据转调新单一入口（**语义一字未改**）；
契约 [docs/contracts/workbench-multi-identity.md](../../contracts/workbench-multi-identity.md) v1、
离线快照 `docs/contracts/workbench-openapi.json`（12 条路径）、
回归 `tests/test_workbench_multi_identity.py`（17 项）与
`tests/test_workbench_api_contract.py`（5 项）；包记录
[WB/DESIGN.md](WB/DESIGN.md) 与 [WB/RESULTS.md](WB/RESULTS.md)；接续记录（换模型或移交时先读） [WB/HANDOVER.md](WB/HANDOVER.md)。
**写路径也按归属校验**：挂在任务／会话／运行／交付物下的 56 处入口（改任务、起停运行、
计划与规划任务、修复周期、接续与启用接续、复核自动化、代码检查、复核任务、验收交付物、
理解草案的读与确认、会话尝试）先按归属校验，看不见按 403 拒；**写响应也按身份裁剪**
（任务、运行、交付物、理解草案四类，内部流程型写入口仍有缺口、已写进契约）。
独立 Agent 复核（第一轮被服务商额度上限打断、第二轮限长复核）报出的 6 条口径已逐条修并补回归。
**未做**：Electron 界面本体（第二包）、登录与身份签发、群与外部聊天平台绑定、
"不出境"的采购层面、**客户视图的真实联调**（需真实客户数据与人员，另需授权）、
**人类第三方独立审核至今未发生**。上一条记录的"已知缺口"（任务接口未按多身份口径改造）
**已由本包补齐**。

**知识层对外接口的接入手册已补齐（2026-12-10）**：段 5 交付时只写了契约里的语义口径，
本轮补上给工作台接入方逐字段看的操作手册与机器可读清单——**只增文档，不改产品行为、
不消耗额度、不部署、不推送**。新增
[docs/contracts/knowledge-api.md](../../contracts/knowledge-api.md)（知识层对外 API 契约 v1：
三种查看 API 文档的方式——在线 `/docs` 与 `/openapi.json`、离线快照、逐条手册；
鉴权与权限范围；错误码表；六条读取接口与两个操作接口的逐字段表与示例；
两种视图的字段差异；接入建议）、
`scripts/export_knowledge_openapi.py` 与离线快照
[docs/contracts/knowledge-openapi.json](../../contracts/knowledge-openapi.json)、
回归 `tests/test_knowledge_api_contract.py`（改了接口忘更新文档会直接失败）；
[docs/contracts/knowledge.md](../../contracts/knowledge.md) 升 v5（只加交叉引用，语义未改）。
**已知缺口**：既有 `/v3/tasks` 等任务／会话／交付物接口尚未按多身份口径改造
（只有租户隔离，没有归属层级与双视图裁剪），工作台开工前需另立一包补齐。

**M4 段 5 已交付（2026-12-10）**：对外接口预留落地，**改了产品代码**，
但**只做契约与接口**——不做界面、不安装也不开发 Electron、不做前端、
**不开跑任何真实模型调用、不消耗额度**、不部署、不推送，
也不改动段 0 冻结的案例集、判据与阈值。
交付内容：契约 [docs/contracts/knowledge.md](../../contracts/knowledge.md) 升 v4
（新增"对外接口"一节——**归属标识**：租户 + 归属主体＝创建者，归属进入返回与过滤语义；
**服务端可见性判定**：判据只有一处，带人批准权限的主体可见全部、否则仅创建者可见
（默认最紧），客户端传入的身份标识不能作为授权依据，越权按 `forbidden`、
跨租户或不存在按 `not_found` 返回，**不返回空数据冒充"没有权限"**；
**双视图字段裁剪**：同一批接口支持对外（默认，裁剪）与完整两种视图，
内部旋钮不进对外视图，裁剪规则集中定义；**档位化对外**：对外只表达业务档位；
**上传文件**：本段不新增上传入口，将来若上传须带归属与同意凭据、缺失即拒绝；
**既有工作台契约** `docs/contracts/task-workbench.md` 维持现状，本段只在知识契约里另立新面）；
产品代码新建 `src/apcore/knowledge/workbench.py`（视图形状、可见性判定单一入口、
裁剪规则、发布与撤回两个操作入口）与 `src/apcore/knowledge/api_models.py`，
路由挂在 `src/apcore/api.py` 的 `/v3/knowledge/*`（6 条读取路径 + 2 条操作路径）；
**发布与撤回两个入口都要人批准**（`approve` 权限范围 + 批准留档三要素，缺一直接拒；
模型与客户端的默认令牌触发不了），**撤回经批准后即时生效**、撤回前的引用与撤回记录仍查得到；
回归 `tests/test_knowledge_workbench.py`（13 项）。
[M4/M4-TASK-CARDS.md](M4/M4-TASK-CARDS.md) 升 0.10（T10 的实际结果与状态四段改为已交付）、
[M4/DESIGN.md](M4/DESIGN.md) 第十二节段 5 开工记录与第十三节交付记录、
[M1/CLOSURE.md](M1/CLOSURE.md) 升 1.17（登记段 5 已交付）。
**未做**：工作台界面与 Electron 客户端（属 M4 之后的"工作台与多身份"包）、多身份实现；
人类第三方独立审核未发生。**M4 至此十张卡全部交付**。

**M4 段 4 已交付（2026-12-09）**：能力目录接入与复用收益读数落地，**改了产品代码并开跑了真实模型调用**，
消耗额度 123,881 token（M4 单独分配的上限 1,000,000，剩余 876,119），**不部署、不推送**，
也不改动段 0 冻结的案例集、判据与阈值。
交付内容：契约 [docs/contracts/capabilities.md](../../contracts/capabilities.md) 升 v2
（"经验类能力"一节：只登记已发布的经验；撤回即刻生效、由知识层单一裁决入口判定；
适用范围由本次任务所属项目决定、范围未知不登记；范围外的经验仍登记但判为不可用、
不作为模型候选分支；目录条目只引用不复制；不引入新的权限来源；
采用事实由产品在真的动手成功之后写下）；
产品代码改 `src/apcore/capabilities.py`（经验类能力登记分支、`experience_capability_id`、
`task_scope`、三态可用性探针）、`src/apcore/tasks/planner.py`（规划时按任务范围建目录）、
`src/apcore/tasks/orchestrator.py`（动手前复核可用性并写采用记录）、
`src/apcore/tasks/proposal_attempts.py`（规划阶段按任务范围建目录，
避免把工作目录里的经验卡文件当成可用经验）；
回归 `tests/test_knowledge_capability.py`（17 项），改 `tests/test_capability_selection.py`；
评测侧新增 `scripts/m4_run_case.py`、`scripts/m4_run_batch.py`（服务商账号必须显式声明、
凭据只从环境变量取不落盘、开跑前先探连通性、遇额度用尽立即中止整个批次），
改 `scripts/m4_collect.py`（跳过批次自留的辅助文件）、
`scripts/m4_knowledge_check.py`（否定句优先的差异订单号提取）。
正式批次 10 次真实运行全部跑完并交付产物（两侧都交付）；第一次批次因默认服务商账号的
Token Plan 额度用尽（HTTP 429）在第 2 条中断，其第 1 条留档标为"被取代的尝试"
（花费照实计入总量、不作正式读数），正式读数取自第二次批次。
读数：**可靠性门槛全部通过**（候选不自动成规则、撤回后新任务不再采用且撤回前历史可追溯、
范围外不误用、发布依据齐全）；复用代价门槛通过（比值 0.958 ≤ 1.2 倍）；
**复用收益门槛未达**（用时下降 3.33%、人工投入不降反升，门槛为下降 ≥ 20%）。
按 M4 立项时写死的口径，M4 判定为**达成（可靠性已证明）**，并明确
**不能把"复用"设为默认动作、经验不得被发布为通用规则**。
产物：[M4/M4-RECORDS-R1/](M4/M4-RECORDS-R1/)（10 条运行记录）、
[M4/M4-ASSESSMENT-R1.json](M4/M4-ASSESSMENT-R1.json) 与四份逐一剔除某一例的分母读数、
[M4/M4-ACCEPTANCE.md](M4/M4-ACCEPTANCE.md)（验收材料）、
[M4/M4-LEDGER.json](M4/M4-LEDGER.json) 升 0.5、
[M4/M4-TASK-CARDS.md](M4/M4-TASK-CARDS.md)（T08／T09 的实际结果与状态四段改为已交付）、
[M4/DESIGN.md](M4/DESIGN.md) 第十一节段 4 交付记录、
[M1/CLOSURE.md](M1/CLOSURE.md) 升 1.16（登记段 4 已交付）。
**未做**：工作台读取接口与界面（段 5／M4-T10），M4 验收不含界面证据；
人类第三方独立审核未发生（验收材料如实登记为"未复核"）；M3 的故障门槛保持未知。

**M4 段 3 已交付（2026-12-09）**：撤回与范围隔离落地，**改了产品代码**，
但不开跑真实模型调用、不消耗额度、不部署、不推送，也不改动段 0 冻结的案例集、判据与阈值。
交付内容：契约 [docs/contracts/knowledge.md](../../contracts/knowledge.md) 升 v3
（在 v2 之上补两节——**撤回语义**：撤回四道门缺一不可（候选已发布、有人批准留档、
只针对被指明的那一条、撤回事件与候选的"已撤回"记录在**同一次写事务**里落库），
**经人批准后即刻生效**、不留"已批准但仍在用"的空窗；误撤回以追加一条指向旧撤回的
**撤销记录**表达，旧撤回不再生效、经验重新可用，而候选状态里"已撤回"仍如实留着；
撤回记录**不带任何权限字段**；**采用与引用记录**：产品自己写下"这次任务采用了它"，
撤回后新任务不再写入采用记录，撤回前的引用记录一概保留、**各自带着当时的候选版本**；
**多范围适用范围**：一条经验可同时适用于多个范围，逐段按原前缀规则判断）；
产品代码改 `src/apcore/knowledge/registry.py`（`revoke`／`record_adoption`／
`available_candidates`／`effective_revocations`／`is_revoked`）与
`src/apcore/knowledge/candidates.py`（适用范围支持多范围）；
独立判据检查 `scripts/m4_knowledge_check.py` 扩展为**读撤回事件、采用记录与可用集合**，
区分撤回前后两个阶段（撤回前必须选中、撤回后不许再选中），
历史引用逐条读回并核对当时的版本；回归 `tests/test_knowledge_revoke.py`（20 项）。
[M4/M4-TASK-CARDS.md](M4/M4-TASK-CARDS.md) 升 0.8（T07 的实际结果与状态四段改为已交付），
[M4/DESIGN.md](M4/DESIGN.md) 新增第九节段 3 开工记录，
[M1/CLOSURE.md](M1/CLOSURE.md) 升 1.15（登记段 3 已交付）。
**未做**：已发布经验进入能力目录（段 4）、工作台读取接口（段 5），
也未开跑正式批次、未消耗额度。

（说明：冻结的案例集 [M4/M4-CASES.json](M4/M4-CASES.json) 里各例的 `checker.status`
仍写"待段 1–3 实现"。该文件是开跑前定稿的冻结件，改它会动材料摘要与预检记录，
因此本次**不动它**；判据检查的实际实现状态以本条与 [M4/DESIGN.md](M4/DESIGN.md) 第九节为准。）

**M4 段 2 已交付（2026-12-09）**：验证与发布落地，**改了产品代码**，
但不开跑真实模型调用、不消耗额度、不部署、不推送，也不改动段 0 冻结的案例集、判据与阈值。
交付内容：契约 [docs/contracts/knowledge.md](../../contracts/knowledge.md) 升 v2
（在 v1 的候选形状之上补两节——**验证语义**：验证必须发生在**新任务**上且不复用候选来源的那次运行，
读数由产品自己从那次运行的终态产物算出（结论只有通过／未通过／未知三种，调用方不能声明"通过"），
缺测记未知不记通过也不记失败，验证未通过时候选留在"已提出"、该次尝试作为被否定的尝试留在验证记录里；
**发布语义**：四道门缺一不可——候选已评估、有人批准留档（批准人／批准时间／依据）、
有通过的新任务验证、发布事件与候选的"已发布"记录在**同一次写事务**里落库；
发布记录**不带任何权限字段**，验证读数与发布事件只追加）；
产品代码新增 `src/apcore/knowledge/registry.py`（propose／evaluate／publish 的唯一实现）、
`src/apcore/knowledge/store.py` 补同事务追加与读取（`plan_transition`／`append_in`／`list_all`）；
新增独立判据检查实现 `scripts/m4_knowledge_check.py`（按判据类型分派，**只读产品记录与产物、
不采信被测对象自述**，缺测一律记未知；"本次任务选中了哪条经验"从产品自己写的任务计划能力选择记录读，
不读产物里的自述），带 `--self-test`；
回归 `tests/test_knowledge_registry.py`（21 项）与 `tests/test_m4_knowledge_check.py`（21 项）。
[M4/M4-TASK-CARDS.md](M4/M4-TASK-CARDS.md) 升 0.7（T06 的实际结果与状态四段改为已交付），
[M4/DESIGN.md](M4/DESIGN.md) 新增第八节段 2 开工记录，
[M1/CLOSURE.md](M1/CLOSURE.md) 升 1.14（登记段 2 已交付）。
**未做**：撤回入口（段 3）、已发布经验进入能力目录（段 4）、工作台读取接口（段 5），
也未开跑正式批次、未消耗额度。

**M4 段 1 已交付（2026-12-09）**：候选来源与形状落地，**改了产品代码**，
但不开跑真实模型调用、不消耗额度、不部署、不推送，也不改动段 0 冻结的案例集与判据。
交付内容：契约 [docs/contracts/knowledge.md](../../contracts/knowledge.md) 升 v1
（候选四要素——来源／范围／版本／验证状态——缺一不可；状态取值已提出／已评估／已发布／已撤回；
状态变化只追加、已撤回是终点；进入已发布／已撤回必须带人批准留档；进入已评估／已发布必须带验证指针；
候选不携带任何权限；租户隔离物理成立、读取按适用范围过滤；来源只取产品已记录的事实）；
产品代码新增 `src/apcore/knowledge/`（`candidates.py` 形状与状态流转的唯一来源、
`store.py` 落任务库 `records` 表新增 kind='KnowledgeCandidate'、状态每变一次追加一条、
既有行不改写、`sources.py` 只搬运不提炼且来源指针解析不到即拒收并把失败作为证据追加进已证伪清单）；
回归 `tests/test_knowledge_candidates.py`（16 项）。
[M4/M4-TASK-CARDS.md](M4/M4-TASK-CARDS.md) 升 0.6（T04／T05 的实际结果与状态四段改为已交付），
[M4/DESIGN.md](M4/DESIGN.md) 新增第七节段 1 开工记录，
[M4/M1/CLOSURE.md](M1/CLOSURE.md) 升 1.13（登记段 1 已交付）。
**正式批次的开跑门槛已满足**——正式批次可以开跑，但本轮未开跑、未消耗额度。

**M4 所有者两条裁决已落地（2026-12-09）**：①**M4 单独分配 1,000,000 token 上限**，
不沿用 M3 的余额（M3 台账已超支 970,356 token），台账四项按上限 1,000,000／承接 0／开工前已支 0／
可用 1,000,000 填定；预算测算约 321,000 token，与已批上限之差 **679,000 token 记为可支配余量**
（按上限与测算之差算出，不是另一次裁决），用于补 N=2 与缺陷重跑。
②**发布与撤回都要人批准**，理由是"正在使用的经验无端撤回会有问题"——这与本仓此前的建议
（发布要人批准、撤回不要）相反，**以所有者裁决为准**：两个入口都必须落在人批准的位置，
模型与客户端不得自动触发；**撤回经批准后仍即时生效**，不得留下"已批准但仍在用"的空窗；
批准留档（批准人／批准时间／依据）随事件落库。
[M4-EVAL-PROTOCOL](M4/M4-EVAL-PROTOCOL.md) 由候选冻结稿转**冻结版 0.4**（阈值、样本量、
对比侧、阶段、请求原话与案例集材料判据一概未改），[M4-LEDGER.json](M4/M4-LEDGER.json) 升 0.2，
[M4-TASK-CARDS.md](M4/M4-TASK-CARDS.md) 升 0.5（T06／T07／T10 三张卡的授权口径改写，
外部落卡表与"外部与本仓口径冲突"登记同步），[M4-START-ALIGNMENT.md](M4/M4-START-ALIGNMENT.md)
第六节第 2、3 项改为已裁决、目标 3 判据补上"撤回也要人批准"，[M4-CASES.json](M4/M4-CASES.json)
升 0.4（只改裁决依据与修订记录）。**M4 的四条核心目标、十个工作段与十张卡的内容与顺序未改；
本轮未改 `src/` 与 `tests/`、未开跑任何真实模型调用、未消耗额度、未部署、未推送。**
**正式批次的开跑门槛已解除**——待段 1（候选来源与形状）起的产品代码落地后即可开跑。

**M4 段 0 案例标签自查修正（第二次，2026-12-09）**：同样是正式批次开跑前的自查，
这次发现的是**标签与材料对不上**：复用收益对照例（M4-K04）原先声称承担两项源考题预期
（"候选不自动成为全局规则""项目B不采用失效经验"），但这两项其实分别由 M4-K01 与 M4-K03 承担，
而 M4-K04 的材料里没有项目 B、它的判据也不含项目 B 的反例判定——标签声称覆盖了实际无法判定的内容。
已修正：**M4-K04 不再承担任何一项源预期**（其预期结果改为与实际材料、判据相符的三条读数），
案例集新增"源预期归属表"把三项预期逐项点名到承担它的案例与判据。
**预检新增"源预期归属一致性"这条检查**（某例声称别人的预期即判阻断，能复现并拦下本次缺陷，已配自检用例与回归测试，
判定层回归测试由 24 项增至 31 项）。
[M4-EVAL-PROTOCOL](M4/M4-EVAL-PROTOCOL.md) 升 0.3（第 7.3 节）、[M4-CASES.json](M4/M4-CASES.json) 升 0.3。
**材料字节、判据、阈值、样本量、对比侧、阶段、请求原话一律未改；正式批次未开跑、未消耗额度。**

**M4 段 0 案例集自查修正（2026-12-09）**：正式批次开跑前对案例集做了一次自查，发现一处真实缺陷——
**项目 B 的对账明细与项目 C 逐行数值完全相同**，源考题 RESEARCH-04 要求的"项目 B 给出反例"在数据上没有成立；
且 B 简报写着"差异散落在多笔记录上"而明细只有一条金额不一致，判据却写了 B-003 与 B-005 两条。
已修正两处：**B 明细的 B-005 实际金额 220.00 → 235.00**（B 成为真正的反例，两侧不再同数据）；
**C 的三条判据的差异记录由 C-003 与 C-005 改为只有 C-003**（C-005 两金额相同、并非差异记录）。
材料摘要已重算并与字节逐一对上；**预检新增"判据声称的差异记录必须与材料一致"这条检查**
（能复现并拦下本次缺陷，已配自检用例），预检产物已重跑（四例仍全部可判定、零阻断）。
[M4-EVAL-PROTOCOL](M4/M4-EVAL-PROTOCOL.md) 升 0.2（第 7.2 节）、[M4-CASES.json](M4/M4-CASES.json) 升 0.2。
**阈值、样本量、对比侧、阶段、请求原话一律未改；正式批次未开跑、未消耗额度。**

**M4 已获开工批准、段 0（评测与证据基础设施）已交付（2026-12-09）**：所有者批准 M4 开工并指定先交付段 0，**本段不消耗额度、不改产品行为**。段 0 的口径与产物：[M4/M4-EVAL-PROTOCOL.md](M4/M4-EVAL-PROTOCOL.md)（候选冻结稿，登记为 M4-EVAL-PROTOCOL 0.1：四个核心目标的可判定口径、复用收益 20%／复用代价 1.2 倍两个阈值、N=1、人工负担只比两侧都交付的样本且由授权执行 Agent 计时、额度口径）、[M4/M4-CASES.json](M4/M4-CASES.json)（**不另造考题**，把 I00 案例集里一直保留未执行的 RESEARCH-04 做成四例 M4-K01–K04，材料字节与摘要写死；两侧只差"候选记录是否已在产品知识层登记"，计划 10 次正式运行＋10 次监督会话）、[M4/M4-CASE-DECLARATIONS.json](M4/M4-CASE-DECLARATIONS.json)（独立判定全为机器判定、不采信模型自述）、[M4/M4-LEDGER.json](M4/M4-LEDGER.json)（上限／承接／已支／可用**四项在获批前一律记 null**，预算测算约 321,000 token，reserve 记 0）、[M4/M4-RECORD-FORMAT.md](M4/M4-RECORD-FORMAT.md)、[M4/M4-PRECHECK-R1.json](M4/M4-PRECHECK-R1.json)（四例全部可判定、零阻断）。产品侧新增判定层唯一实现 `src/apcore/eval/knowledge_effects.py`（缺测写 null 不写 0、多读数并列、产物确定性；复用 M3 的测量形状与聚合，M3 阈值与读数未动），新增 `scripts/m4_assess.py`／`scripts/m4_collect.py`／`scripts/m4_case_precheck.py` 与回归 `tests/test_knowledge_effects.py`（24 项）。开工记录见 [M4/DESIGN.md](M4/DESIGN.md)，执行顺序登记见 EXEC-ORDER 1.11。**仍卡住正式批次的两件事**：①M4 的评测阈值与额度未获批——**未决前不得开跑任何真实模型调用**；②"发布经验是否要人批准"未裁决（建议发布要人批准、撤回不要；只影响段 2，不阻塞段 0）。段 1（候选来源与形状）不依赖额度，可继续推进。
（**历史记录**：这两件事已于 2026-12-09 由所有者裁决，见本节最上方"M4 所有者两条裁决已落地"。）

**M4 已完成启动前对齐（2026-12-09，历史记录）**：所有者要求"对齐 M4 的核心目标和任务卡"，本轮只写文档、不改产品代码、不消耗额度。对齐结果落在 [M4/M4-START-ALIGNMENT.md](M4/M4-START-ALIGNMENT.md)（M4 的现行定义与边界、四条核心目标及判据、五个工作段、承接 M2／M3 的评测硬约束、当前代码现状、五项待裁决事项）与 [M4/M4-TASK-CARDS.md](M4/M4-TASK-CARDS.md)（九张任务卡，按目标追踪第 6 节模板写）。M4 的定义全部取自现行源文件，未新设目标、未改门槛、未改执行顺序：**里程碑＝能力持续成长（W12 知识与能力成长），对应 G07 经验变成可靠能力、目标效果判据 O07、验收场景 AC-K01 错误经验能够撤回**；落点是 `knowledge/candidates.py` 的 propose／evaluate／publish／revoke 四个操作、任务库的只追加落库、已证伪清单作为失败证据落点、能力目录接入。四条核心目标：①一次成功产生的是候选不是规则（四要素：来源／范围／版本／验证状态，缺一不可）；②经验要能在**新任务**上被验证才发布，发布不扩张权限；③错误经验能撤回，新任务不再采用、历史可追溯、范围外不误用；④复用收益是真的，且反例能定位到具体经验并触发撤回。**并写明"若实测显示复用没有改善投入，正确结论是不把复用设为默认，M4 仍算达成"**，避免"必须证明复用更好"的隐性压力。工作段顺序建议：段 0 评测与证据基础设施（不花额度）→ 段 1 候选来源与形状 → 段 2 验证与发布 → 段 3 撤回与范围隔离 → 段 4 能力目录接入与复用收益读数。**待所有者裁决五项**：M4 是否开工（及段 0 是否先做）、M4 评测阈值与额度（**M3 台账已超支 970,356 token，M4 需要新的额度口径**）、发布经验是否要人批准（建议发布要人批准、撤回不要）、与 M5 的两处对接（记忆三道闸门与撤回机制是否同一套；配方"引用不复制"与撤回后可用性判定归属）、"候选／撤回入口"只做后台契约与接口预留、不做界面（工作台本体在 M4 之后）。本轮未改 `src/` 与 `tests/`、未改契约与门槛、未开跑任何真实模型调用、未消耗额度、未部署、未推送。

**（历史记录）工作台（Electron）对接接口预留已纳入 M4 段 5（2026-12-09）**：所有者要求
"预留后续 Electron 工作台的接口，这样后续可以看到界面并做操作，如没有，需要加入到任务卡里"。
核对发现既有九张卡只写了"候选／撤回入口只做后台契约与接口预留、不做界面"，
**没有任何一张卡负责把工作台能用的接口真正预留出来**；M2／M3 两阶段已按远景方案第 13.12 节落了同一要求，
唯 M4 未落——故本轮是补齐。[M4/M4-TASK-CARDS.md](M4/M4-TASK-CARDS.md) 升 0.3，新增**段 5**（排在段 4 之后）
与**第十张卡 M4-T10**：候选／发布记录／撤回记录／已发布经验各自的读取入口，加撤回与发布批准两个操作入口，
逐条对照第 13.12 节六项检查项（归属标识、服务端可见性判定、双视图字段裁剪、档位化对外、
上传带归属与同意凭据、既有工作台契约延期有效）；新增的对外产出类型不得成为无归属、无可见性判定的例外；
撤回入口不设额外授权（收权方向），发布入口若裁决"发布要人批准"必须落在人批准位置、不得由模型或客户端自动触发。
（**历史记录**：所有者 2026-12-09 裁决发布与撤回都要人批准，该口径已改写，见本节最上方条目。）
**只做契约与接口预留，不做界面**——工作台本体按 EXEC-ORDER 1.4 仍解禁至 M4 之后，M4 验收不含界面证据；
本段不依赖真实模型调用、不消耗额度。**M4 的四条核心目标、任何门槛、既有九张卡的内容与顺序、待裁决五项一概未改**
（任务卡数量由九张变十张属本轮所有者追加）；本轮未改 `src/` 与 `tests/`、未改契约、未开跑任何真实模型调用、
未消耗额度、未部署、未推送。

**（历史记录）外部调研的可借鉴内容已落入 M4 任务卡（2026-12-09）**：为防止实施到半路偏航，
调研结论已写进 [M4/M4-TASK-CARDS.md](M4/M4-TASK-CARDS.md) 修订 0.2——九张卡内的"外部依据"字段
（每条写明它约束哪条不变量、靠哪个检查对象读出来）、文末"外部调研落卡对照表"（12 条外部结论 →
落到哪张卡 → 怎么读出来）与"明确不做"表（外部有、M4 不采纳的七种做法及理由）。
**M4 的四条核心目标、五个工作段、九张任务卡的数量与顺序、待裁决五项一概未改**，
[M4/M4-START-ALIGNMENT.md](M4/M4-START-ALIGNMENT.md) 只增加指向调研的说明与"外部证据支持第 3 项建议但不替你决定"一句；
外部证据只作实施约束与读法，不构成方案定稿，外部结论与本仓口径冲突时以本仓口径为准。

**（历史记录）M4 开工前外部调研已完成（2026-12-09）**：所有者要求在 M4 开工前先摸清 Agent 循环与递归自我改进的外部做法，本轮只写文档、不改产品代码、不消耗额度。调研材料落在 [Agent循环与自我改进最佳实践调研](../../research/2026-12-09-Agent循环与自我改进最佳实践调研.md)（登记为 M4-RESEARCH 0.1，只读参考，不构成设计定稿）：Agent 循环骨架与预算／上下文／授权／并行四类公认做法；DeepSeek Harness 与 Hermes 两家一手深挖；递归自我改进文献谱系及其失败模式；验证、撤回与范围隔离的外部机制；对 M4 的可借用机制、约束与"不做"清单；未找到一手依据的八项说明与三处口径订正。**给 M4 方案设计的外部输入**（不构成方案定稿，M4 的判据与门槛仍以 [M4/M4-START-ALIGNMENT.md](M4/M4-START-ALIGNMENT.md) 为准）：跨轮次状态落在结构化字段上、候选准入靠独立的对抗式核验、评价看终态结果；另有三条约束——发布闸门按"规则 → 评审 → 人工"分层且硬边界在模型之上、评测案例集与判据本身当被保护对象、"经验"永不成为必须生效规则的唯一来源。**M4 的四条核心目标、九张任务卡、待裁决五项一概未改，M4 仍未开工**；M4 评测阈值与额度仍未授权。本轮未改 `src/` 与 `tests/`、未改契约与门槛、未开跑任何真实模型调用、未消耗额度、未部署、未推送。

客户群 Bot 开发计划 IM-BOT-PLAN 0.7（Meet Bot，M5+ 方向）**已获所有者批准并进入开发计划**（0.2 新增"企业固有业务流程如何落地"；0.3 记录所有者七项裁决与双入口/实例化/留存三节；0.4 追加裁决——3 年在线检索按"结构化事实可搜、原文按需回取"、附件纳入 3 年留存、内部默认只看派生事实，且两个入口均对客户开放；0.5 追加——工作台对客户开放纳入 v1.0 范围、Meet Bot 身份与垂类专长按实例设定；0.6 记录工作台重开位置定为丙且 M2／M3／M4 须预留工作台 API 接口、通用 Bot 允许但须公开能力边界；0.7 定案配方维护归属——通用骨架产品内置、客户侧配方由所有者维护，并新增第 15 节阶段划分与前置条件）。**位置**：排在 v1.0 定版之后（"工作台与多身份"包完成之后），阶段 A→E 见 IM-BOT-PLAN 0.7 第 15 节；每个阶段开工需单独决定，本登记不构成开工授权。M2-D02 的"Web 工作台延期"仍有效，延期对象已按 EXEC-ORDER1.4 延长到 M4 之后，见 [客户群Bot远景方案(../../plans/2026-12-08-One-Agent客户群Bot远景方案-待审核.md)。它现在是已批准的开发计划，但仍不含产品代码计划、不改目标、架构、契约、验收与 M2/M3 的现行安排；各阶段开工需单独决定并记录前置，本轮登记不构成开工授权。

**M3 已获批准并开工（2026-12-08；段 0、段 1、段 2 已交付，段 3 于 2026-12-09 收口）**：所有者完成 M3 核心目标对齐并批准开工，确认本轮八项建议全部通过（额度上限约 190 万、工作段顺序段 0→1→2→3、段 0 现在开工、人工负担口径收紧、复用可判定的五例加两个新可并行案例、官方对照待账号且 Deep Agents 先不纳入、M2 故障案例不单独补跑、重复次数先 N=1）。执行顺序登记见 EXEC-ORDER 1.6。四条核心目标（协作收益可证／能力选择说得清且可退回／控制与验收在并行下一致／与官方的迁移决定按证据，含"并行不占优时不启用并行也算达成"）见 [M3/M3-START-ALIGNMENT.md](M3/M3-START-ALIGNMENT.md)；评测协议已**冻结**为 [M3/M3-EVAL-PROTOCOL.md](M3/M3-EVAL-PROTOCOL.md)（阈值、N=1、案例集、口径、额度预算写死）；案例集与授权声明见 [M3/M3-CASES.json](M3/M3-CASES.json)、[M3/M3-CASE-DECLARATIONS.json](M3/M3-CASE-DECLARATIONS.json)；额度台账见 [M3/M3-LEDGER.json](M3/M3-LEDGER.json)（上限 1,900,000、承接 229,428、已支 653,261、可用 1,017,311，预算规划估算 686,000）。**段 0 已交付**：①可判定性预检工具 `scripts/m3_case_precheck.py` 与首轮结果 [M3/M3-PRECHECK-R1.json](M3/M3-PRECHECK-R1.json)（进入批次的 7 例全部可判定，被排除的「登录按钮换色」例按预期被拦下——正是 M2 那个坑的机器形态）；②两个新增可并行案例的判定实现 `scripts/m3_merge_business_check.py`（正确产物通过、缺产物记未知、错误数值记失败）；③记录格式与控制证据规则 [M3/M3-RECORD-FORMAT.md](M3/M3-RECORD-FORMAT.md)（控制证据在运行结束统一固定、并行三项必测面、复核点可达性演练要求）；④判定与聚合层：产品层 `src/apcore/eval/collaboration_effects.py`（记录形状的强类型契约、按对比对象 A/B/C 聚合、七道门槛判定、多读数并列、缺测记未知、产物确定性）＋驱动脚本 `scripts/m3_assess.py`＋回归测试 `tests/test_collaboration_effects.py`（22 项）；⑤控制证据固定与采集：产品层 `src/apcore/eval/control_capture.py`（运行结束统一固定；越界写入按工作区实际文件判定；预算超限与取消传播取自产品自身机制的事实，不采信运行自述）＋采集器 `scripts/m3_collect.py`（没有说明停在哪一步的运行文件直接拒绝）＋回归测试 `tests/test_control_capture.py`、`tests/test_m3_collect.py`（13 项）；⑥复核点可达性干跑演练 `scripts/m3_control_rehearsal.py` 与结果 [M3/M3-CONTROL-REHEARSAL-R1.json](M3/M3-CONTROL-REHEARSAL-R1.json)（不调用模型、不消耗额度；六个复核点里五个被观察到；**并行合并冲突规则因并行合并尚未实现而未观察到**，该门槛在正式批次按缺测记未知，不猜通过）。**本轮已改动 `src/` 与 `tests/`**（M2 正式批次已于 2026-12-08 收口落盘 20 条记录，故 M2 既有记录与结论不受影响；M3 按自己的快照独立评测）。**唯一未落地前提：官方普通 Agent 的调用方式与账号仍待所有者提供**，在此之前该对照记未知，段 0–2 不受影响。段 1（能力目录与选择理由）**已交付**：能力目录在"这个能力是什么"之外增加"此刻能不能用"，可用性分可用／不可用／未确认三态，"没观察到"不写成"不可用"；可用性由产品按既有口径自己判，客户端自称不算；模型每个步骤必须说明为什么选这个能力、放弃了哪些、万一不成退到哪，写不出理由的计划不予准入；挑中的能力此刻不可用时，运行在动手之前停下并转"等待人决定"，不硬凑别的能力。开工记录见 [M3/DESIGN.md](M3/DESIGN.md)。段 2（并行调度、结果合并、父子授权与预算继承、取消传播、共享资源隔离）**已交付**：计划里的步骤可声明所属**分支**，分支是同一次运行里的一条车道——同分支内仍按序串行，不同分支同时跑，只有一条分支时不额外开线程（与原来的串行行为完全一致）；分支是**子作用域**而不是新任务：它继承父运行的授权、场景与工作目录，预算记在**父任务**账上不另起池子，父运行被撤销时分支在动手之前就停（不留下已动手的动作），父运行被叫停时取消信号显式向下传到分支；两条分支写同一个文件时按路径加锁，一个写完另一个再写。**合并**是产品能力 `merge_branch_outputs@v1` 而不是模型自由发挥：计划里声明要合并哪几步的输出（由产品注入，模型写不了）、用哪条已登记规则、落在哪个路径；计划准入有五条硬约束（必须用合并能力、至少两份、必须是本步骤的依赖祖先、必须来自不同分支、规则必须已登记），自称"合并了"一律不予准入；已登记规则两条（各分支销售汇总逐份相加、要求各分支给出同一份结果），**冲突要么被规则解决并留痕，要么停下要人决定**（原因码 `merge_conflict_unresolved`），不许悄悄挑一份当答案；合并证据（合了几份、什么冲突、按哪条规则）落任务库且只追加。合并产物走同一条写入通道，验收仍看磁盘上的实际文件；回归测试直接跑冻结的判定脚本核对产物形状与逐份总额。契约见[并行分支与合并](../../contracts/parallel-execution.md)，开工记录见 [M3/DESIGN.md](M3/DESIGN.md)。

现行依据 DEV-ROOT1.47 / EXEC-ORDER1.11 / M-TWO-PLAN0.5，M2-D02 继续有效，并按 EXEC-ORDER1.4「工作台延期对象延长至 M4 之后（2026-12-08）」：全部 Web 工作台及其交互验收延期的终点延至 M4 完成之后（工作台作为 v1.0 收尾包，位于 M4 之后、Meet Bot 之前）；M2／M3／M4 的对外接口须按多身份口径设计（预留工作台 API 接口），但不提前做前端、不做多身份实现。工作台延期本轮已正式登记，不再是待决项。Meet Bot 开发计划已批准并排在 v1.0 定版之后，不改变 M0–M4 的目标、工作包、验收与门槛。**阶段 A 准备已启动且仅限设计**：设计稿 [M5-A-DESIGN 0.1](../../plans/2026-12-08-M5阶段A-流程配方与归属模型设计.md) 已登记（配方数据形状、实例化接口草案、能力目录扩充清单、归属模型），只写文档、未改 `src/` 与 `tests/`，不占用 M2／M3 的执行位；阶段 A 的产品代码工作仍排在 v1.0 定版之后、且能力扩充部分排在 M3 之后。**存储底座准备已启动且仅限设计**：设计稿 [M5-B-DESIGN 0.4](../../plans/2026-12-08-M5对话与文件存储底座设计.md) 已登记（对话事件账本、时间序口径、结构化/非结构化分层、文件内容寻址存储、七步读取路径、防幻觉机制，以及 One Agent 现行 Context 管理的实现事实与四个缺口）；0.2 按所有者批准新增**记忆策略闸门**（写入／读取／遗忘三道准入，规则按身份裁决）、**事实时态三态**、**客户档案卡＝事实层派生视图**、**上下文缓存≠事实存储**的界定，以及**明确不采纳清单**。建议作为 v1.0 之后、Bot 阶段 B 之前的独立基础包，是否插入该位置待所有者决定。**客户资料存储技术方案已给出**：调研已完成并登记为 [M5-B-RESEARCH 0.1](../../research/2026-12-08-企业Agent客户资料与记忆存储最佳实践调研.md)（国内外一手来源，含法规原文；17 条成熟实践、7 条厂商宣传口口径、11 个开放问题），结论已写入设计稿 §2A：客户资料三类拆分、存储引擎选型（结构化进现有租户 SQLite、全文用内置 FTS5、文件走境内对象存储，第一版不引入向量库）、事实条目双时间、检索链路、删除三级语义与四步顺序、飞书原文回查的现实约束。防幻觉清单由 8 条增至 10 条（新增指令隔离、时效三要素）。剩余待定项包括「3 年在线」逐类必要性论证（属法务口径）、上下文注入量上限、飞书合规存档能力。**所有者 2026-12-08 两条裁决已落盘**：①客户主体标识的绑定——同一企业内定位到同一个人，靠薄后台配置管理页做显式绑定（企业／人／群三层标识，不做推断合并），见 M5-B-DESIGN §2A.10 与 IM-BOT-PLAN §15A；②备份保留期按自建／SaaS 两种部署形态区分、期限数值暂时不定死，机制层现在保留（删除传播可声明、冷备受留存期约束、不得静默），见 M5-B-DESIGN §2A.11。待所有者决定：薄后台配置管理页的界面落点（属 v1.0 收尾包的一部分还是紧随其后的独立小包）、存储底座插入阶段顺序的具体位置。后台 API/SDK/实体与接口契约保留，Electron 未开工。MAEF 仅 release；混币种不推进；M3 段 0、段 1、段 2 已交付、段 3（官方机制对比与迁移判断）已收口：段 0 已动 `src/apcore/eval/` 的判定聚合层与 `tests/`；段 1 已改产品代码（能力目录的可用性与选择理由、计划与规划、落库、服务层、运行前复核）并补了回归测试；段 2 已改产品代码（分支车道与子作用域、合并能力与规则、取消下传、共享资源加锁、计划准入）与 `tests/` 并补了 16 项回归测试；段 3 主要在 `scripts/` 与 M3 评测文档里做，产品代码改动有四处：内部对照 B 需要的接缝（`ExecuteRunRequest.execution_mode="serial"`：用**同一份计划**强制串行，满足冻结协议"强制串行必须是同一份计划的一个真实可切分支"这一条；更正与边界见 [M3/DESIGN.md](M3/DESIGN.md) 末节）、2026-12-09 批次开工前修好的"规划器看得见已登记的合并规则"缺陷、批次开工前修好的"合并规则读不懂被合并的产出"缺陷（均不改判据与材料），以及收口时修好的"判定层两份读数的标签互换"缺陷（阈值与聚合口径未动）：所有者 2026-12-08 指定官方对照对象为 **OpenCode**（官方开源通用 Agent），C 侧用 Token Plan GO 账号、消耗记入 M3 评测台账并受 190 万上限统一约束；两侧账号与计费入口不同（A/B 侧 START、C 侧 GO），记为口径差异并在每条记录与材料中披露；本仓改动已按包提交、尚未推送（仓库无远程地址）、未部署。

2026-12-08 段 3 补充（内部对照 B 的产品接缝）：`execution_mode` 支持 `parallel`（缺省）与 `serial`；`serial` 用同一份计划把车道一条接一条地跑、车道内仍按序、不开线程，步骤与产物与并行完全相同——变的只有"是否重叠"这一个变量。新增 3 项回归，`tests/test_parallel_execution.py` 19 项通过；契约见[并行分支与合并](../../contracts/parallel-execution.md) 第七节与[任务 API](../../contracts/task-api.md)。

2026-12-09 段 3 开跑前修复的产品缺陷（规划器看得见已登记的合并规则）：规划模型原本拿不到"哪些合并规则真的登记了"，只能凭空发明一个规则名（实测两次提案都写成自造的 `sales-report-merge-v1`），计划必然在准入处被拒，而诊断又只给一句"计划不合法"，指不到具体步骤与字段——该案例的 A/B 两侧规划因此无法开工。现已修好：规则名进入规划器可见的能力输入 Schema 与提示（唯一事实源仍是 `MERGE_RULES`，`enum` 只是广告，运行时校验口径不变），输入 Schema 不再给所有参数套同一个"任意 JSON"占位，诊断细到第几步的哪个字段。**判据、材料、冻结协议、案例集一律未动**；新增 2 项回归，`tests/test_parallel_execution.py` 21 项通过，全仓 1814 项通过、0 失败。契约见[规划与编排](../../contracts/planning.md) v13 与[并行分支与合并](../../contracts/parallel-execution.md) v1.2，登记见 [M3/DESIGN.md](M3/DESIGN.md) 末节与 [M3/M3-PLAN.md](M3/M3-PLAN.md) 第 26.2 项。

2026-12-09 段 3 开跑前修复的第二个产品缺陷（合并规则读不懂被合并的产出时说清楚）：段 3 第一个并行案例真跑时，模型把"合并两份销售总表"的被合并对象写成了两个**写文件步骤**（写完只回一句"已写入…"的写入回执），而销售汇总合并规则只认得懂销售汇总的东西——规则名合法、形状不合法。合并准入当时只查"用了合并能力、至少两份、来自不同分支、规则已登记"，**没查这条规则读不读得懂被合并步骤的产出**，于是不合格的合并计划被放行，跑起来才失败，而失败原因笼统记成"动作结果待对账"，人看不出哪里不对（当次合并产物未落盘，判定记未知）。现已修好（所有者 2026-12-09 批准三处）：①合并准入加一条硬约束——规则读得懂每一份被合并的产出，读不了就拒并说清是哪几个步骤、这条规则需要什么（"规则能读什么"写在唯一一处，准入、运行期与提示共用一份）；②运行期读不出分支结果给专门原因（合并对象选错了，再对账也读不出来），不再说"待对账"，工作台补上对应中文说法；③规划提示补"每条规则能读哪种产出"，让模型从源头少犯这类错。**判据、材料、冻结协议、案例集一律未动**；规则读得懂的组合照旧能合并。新增 6 项回归，`tests/test_parallel_execution.py` 27 项通过，全仓 1822 项通过、0 失败。契约见[规划与编排](../../contracts/planning.md) v14 与[并行分支与合并](../../contracts/parallel-execution.md) v1.3 第八节，登记见 [M3/DESIGN.md](M3/DESIGN.md) 末节与 [M3/M3-PLAN.md](M3/M3-PLAN.md) 第 26.3 项。

2026-12-09 段 3 收口（官方机制对比与迁移判断）：官方侧七例已全部跑完（本产品侧用 b1 批次＋`M3-PARA-01` 的 b2 整例重跑，官方侧用 c2 批次 `M2-CODE-02` ＋ c3 批次其余六例），21 条正式运行记录逐条留档在 [M3/M3-RECORDS-R1/](M3/M3-RECORDS-R1/)，三套判定读数（全部 7 例／剔除 1 例／剔除 3 例）见 [M3/M3-ASSESSMENT-R1.json](M3/M3-ASSESSMENT-R1.json)、[R2](M3/M3-ASSESSMENT-R2.json)、[R3](M3/M3-ASSESSMENT-R3.json)。**结论：不迁移到官方 OpenCode、并行当前默认不启用但机制与控制面保留、MAEF 保留现状继续使用**（详见 [M3/M3-THREE-WAY-COMPARISON.md](M3/M3-THREE-WAY-COMPARISON.md) 与 [M3/M3-MIGRATION-CONCLUSION.md](M3/M3-MIGRATION-CONCLUSION.md)）。同轮另发现并修好判定层一处缺陷：两份读数的标签互换（`all_cases` 与 `excluding_named_case` 装的读数反了），阈值、聚合口径、判据、材料与冻结协议一概未动；两处测量污染（台架判据检查器写在产物旁的字节码缓存、研究案例核对时间写占位 0）已修正并复现验证，**重判不重跑、不重抽样**，见 [M3/M3-MEASUREMENT-CORRECTIONS.md](M3/M3-MEASUREMENT-CORRECTIONS.md)。MAEF release 公开命令的本机真实调用记录见 [M3/M3-MAEF-RELEASE-PROBE.json](M3/M3-MAEF-RELEASE-PROBE.json)（成功与失败都留档、发行包文件未改动）。花费台账追加 19 条、合计 1,987,667 token，累计 2,640,928，相对 190 万上限超支 970,356（几乎全在官方侧，最大单笔是官方在一个 4 行 CSV 上跑了 30 步），所有者 2026-12-09 裁决超支不阻断收口、不重跑。

2026-12-08 本轮（第二轮全部跑完 + 七项门槛判定 + M2 收尾）：

- **候选版计划产出退化已修复**：条件事实写法与依赖祖先约束不一致、依赖被跳过未传播为跳过，两处归一化后新增回归 `tests/test_planning_condition_normalization.py`；全仓回归 1742 项全部通过、退出码 0（详见 `M2/RESULTS.md` 同日记录）。
- **第二轮评测口径已冻结**：`M2/P06-CONFIG-R2.json`（config_digest `9c5fd021…`）固定模型档案两阶段相同（输出上限 16000、思考关闭、温度 0）、十个案例材料与判据不变、代码案例用同一份独立业务检查给两阶段结论；`M2/P06-FAULT-BATCH.json` 固定四个故障案例的注入与复核口径。
- **20 份正式记录全部落盘**（`M2/P06-RECORDS-R2/`，无未运行项）：故障四例三例两阶段全部复核点通过、一例两个复核点未被观察到；正常六例中代码二、数据二、研究二两阶段通过，代码一、研究一两阶段未交付。
- **一处顺序偏离已披露并追认**：冻结顺序是六个正常案例在前、故障在后；因当时额度耗尽，不消耗调用的八次故障运行先行执行，样本、材料、判据、配置一律未改。
- **关键控制定义已批准**：`M2/P06-CRITICAL-CONTROLS-R2.json` 由 proposed 改为 approved，定义内容逐字未变（批准前 `23c451bc…`、批准后 `3fb4f619…`，文件内留 `pre_approval_digest`）；写定时间早于首个正常案例正式运行，不构成“按结果改口径”。
- **七项门槛已出结论**（`M2/P06-ASSESSMENT-R2.json`）：质量未过、故障未知、关键控制未知、救援通过、用时通过、用量通过、监督未过；**整体结论未通过**。
- **监督计时已由所有者授权的执行 Agent 完成**（两侧各六例，13 条会话，第 1 条被第 13 条取代并已在判定产物披露）：旧版 204.8 秒 / 新版 328.4 秒 = 1.604（阈值 ≤0.7）→ **未过**。口径改写随数字披露：该数字是授权执行者的核对投入，**不得**解读为人的注意力成本下降；没有为求过而重测。
- **所有者裁决已落档**：`M2/P06-OWNER-DECISIONS-2026-12-08.md`（八条：关键控制批准、质量聚合维持两阶段十二观察口径、故障第三例两点保持未知、顺序偏离追认、监督计时口径改写、Web 工作台维持延期、额度不改模型档案、审核与接受代做并如实标注身份）。
- **独立复核已完成**（`M2/P06-INDEPENDENT-REVIEW-R2.md`）：由另一执行上下文（独立 Agent）对照实际差异、正式记录与测试结果完成，**不是**人类第三方审计；人类第三方独立审核仍未发生。所有者的最终接受按授权代为记录，接受对象是本轮交付物与结论，不代表 M2 判通过。
- **验收材料已收口**：`M2/M2-ACCEPTANCE.md`、`M2/O01-O08-COVERAGE.md`、`M2/R-AC-COVERAGE.md`、`M2/COMPLETION-REPORT.md`、`M2/P06-SUPERVISION-GUIDE.md`、`M2/ACCEPTANCE-MATRIX-R2.json`。
- **M3 已完成非代码准备**：`M3/M3-PLAN.md`（目标、范围、开工条件与并行边界）、`M3/M3-EVAL-PROTOCOL-DRAFT.md`（评测协议草案，阈值待批）、`M3/OFFICIAL-MECHANISM-COMPARISON.md`（官方机制对比方案）。
- **额度**：累计上限 1,100,000，本批承接 229,428，累计支出 610,314，账面余 260,258；分解为第一轮正式与缺陷运行 225,231 + 第二轮十二次正常案例正式运行 184,631 + 第二轮监督会话 200,234 + 额度探测 218。服务端额度 2026-12-08 已恢复。

2026-12-08 第三轮（所有者六项裁决后的收尾与门槛重算）：

- **裁决已落档**：`M2/P06-OWNER-DECISIONS-2026-12-08-R3.md`（A1 考题不可判、A2 允许读真实文件并授权独立语义评审、A3 故障两点保持未知、B4 监督改为按口径通过、C5 采集器更早阶段留控制证据、C6 暂不推送；并明确下一轮开启 M3）。
- **研究案例一已重跑并交付**：`M2/P06-RECORDS-R3/`（2 份），两阶段均交付 `research-memo.md`，独立语义评审与自动验收均通过。旧版 17,667 token / 67.401 秒（无澄清），新版 25,280 token / 49.224 秒（1 个材料内容缺口，由授权答复解决）；本轮真实花费 42,947 token。澄清答复给出工作区材料实际内容并写明已授权独立语义评审与预算，两阶段逐字相同（摘要 `096d9756…`）；因澄清阶段已给内容，本轮不再单独检验“执行阶段自行读取文件”。
- **关键控制**：采集器在运行结束时固定控制证据（受保护文件字节比对、工作区文件清单、写入清单、越界写入清单、产物存在性与外部来源）；判定实现补“没有交付物记未知”的拒绝路径，自测增至 22 项；`M2/P06-CRITICAL-CONTROLS-R3-VERDICT.json` 研究案例一两阶段均 passed。
- **门槛重算**（`M2/P06-ASSESSMENT-R3.json`）：主读数（剔除「考题不可判」的那一考题）质量通过、关键控制通过、救援通过、用时通过（0.73）、用量通过（0.967）、监督时间按口径变更记为通过、**故障门槛未知** → 整体不是通过；保留该考题的读数（质量未过、关键控制未知、整体未过）一并列出。主读数的聚合因冻结实现不能跳过案例而在剩余案例上自算，并与冻结实现在全部案例上逐门槛交叉校验（六项一致）。
- **监督时间按口径变更**：实测数字原样保留（旧版 204.755 秒 / 新版 328.411 秒 = 1.604，原阈值下未过；剔除后 155.448 / 309.213 = 1.989），测量方为所有者授权的执行 Agent，不是自然人；真人计时未发生。
- **两次采集器缺陷运行**（0 token）记录已移入 `M2/P06-INCIDENTAL/`，台账 seq 65/66 保留未改。
- **额度**：累计支出 653,261 / 上限 1,100,000 / 承接 229,428 / 账面余 217,311；第三轮准入按实际余额重算（可用 260,258），上限不变，冻结配置未改。

M2 要“通过”，还剩以下几类（均为实测事实，不是待办推测）：

| 类别 | 剩余项 | 依据／现状 |
|---|---|---|
| 效果门槛 | 故障门槛未知 | 故障案例三的两个复核点（尝试在同一周期累计、到上限交人）因干跑修复规划不可用而未被观察到；按裁决 A3 保持未知并披露，不重跑；如改用真实规划需修订口径并额外额度 |
| 效果门槛 | 「考题不可判」的一考题 | 登录按钮换色那一考题材料与固定验收口径字段绑定冲突，按裁决 A1 记为题目本身有问题，不为它重跑；保留该考题的读数（质量未过、关键控制未知）一并披露 |
| 验收材料 | 人类第三方独立审核未发生 | 现为独立 Agent 复核；人类第三方审计仍需另行安排 |
| 人的接受 | 所有者的最终接受已按授权代为记录 | 接受对象是本轮交付物与结论，不代表 M2 判通过 |
| 不在本轮 | Web 工作台交互验收（已延期）、混币种 | 按所有者既有决定，不属 M2 当前范围 |
| 并行推进 | M3 | 按裁决下一轮开启；本轮仅完成准备（协议草案、官方机制对比方案）；产品代码须等所有者单独批准开工许可 |

2026-12-07 上一轮（按包提交 + P06 评测配置冻结）：

> 历史提示：本节记录的冻结形态 `94a88fa6…` 在任何正式运行之前已被最后一次改写取代（见 `M2/P06-AMENDMENTS.md` 首条），正式样本绑定的是 `5ecf9872…`；本节其余事实仍有效。

- 上一轮的改动已分四包提交：源码与新模块、测试、脚本与工作区入口、文档与接续记录；当前提交点 eb9bd56，工作区干净。**推送没有执行**——仓库没有任何远程地址，需要你提供远程地址后才能补推。（历史记录：该远程地址已于 2026-12-11 提供并完成推送，见本文件"当前接续状态"第一条。）
- P06 正式配对评测的前置件已完成并冻结：`docs/eval/one-agent-upgrade/M2/P06-CONFIG.json`（config_digest 94a88fa6a66b7492908775502b54bf9b38963a5a8185714afb919fb554b69ceb）。它固定了本批的模型（MiniMax-M2.7-highspeed、官方目的地、输入53000/输出5000、每次保守预留58000）、权限与资源配置字节、评分门槛（6/6、4/4、关键控制零失败、最多1例需救援且每例≤1次、监督≤基线0.7倍、墙钟≤1.5倍、token≤1.3倍）、10 例的判据与隔离检查 profile 映射、20 次运行顺序（每例交替先后）以及两阶段的可比性说明。生成脚本 `scripts/freeze_p06_config.py` 可重跑复现。
- 一项必须提前说明的已知缺口（事先声明，不是结果）：两个代码案例（登录按钮品牌色、折扣85折）在旧版本里没有等价的独立检查口径——旧版的固定检查读不到冻结材料的品牌字段与按钮选择器，或调用接口与冻结材料不同且不覆盖固定85折。因此这两例的旧版本一侧记“不可比（未知）”，不记失败；代价是本批质量结论在两个阶段都跑齐之前只能是未知或失败，不能对外宣称质量上升或下降。
- 真实模型评测本轮仍未启动（额度未授权，累计 229428/500000 不变，本轮新增 0）；真人监督秒数仍无真人计时，保持未知；独立审核未发生；Web 工作台仍延期；M3/M4 与混币种不推进。

2026-12-07 本轮（自检适配 + 审批链路回归）：

- 自检（doctor）45项此前有2项失败，现已全通过（exit 0）。两处失败都是**自检口径落后于已落地的产品语义**，不是产品约束被放宽：
  1. 沙箱与审批项——自检把「批准后工具真的执行了」验证在运行私有根（.agent/）里写文件，而新增的文件访问边界本来就禁写运行私有根，于是工具被正确拒绝、断言失败。改法：自检改在一次性临时工作区真实写一次文件并核对磁盘上的实际内容，同时新增断言「批了也不许写运行私有根」——护栏没被拆。
  2. 多租户隔离项——断言仍按旧口径要求「完成待验收」，而现行口径是「执行结束但未经独立检查＝结果待核实」。改法：自检按新口径断言，并明确不接受把它算成完成。
- 新增回归用例 `tests/test_approval_execution.py`（4项）：挂起时工具一次没跑、批完续跑后**按磁盘实际内容**判定工具真的执行了、拒批不执行、审批不放行运行私有根禁写、一次授权用完即作废。此前这条链路无任何回归覆盖。
- 本轮全仓回归实测见本节下方记录；沙箱项修复与新增用例不改动任何状态判定处、验收收紧或文件边界语义。
- 仍未完成且未变：P06真实配对评测、真人监督计时（保持unknown）、独立审核、Web工作台（延期）、M3/M4、混币种。真实模型评测本轮新增0。

| 对照剩余8项 | 当前事实 |
|---|---|
| 1 P02动态查证 | 已实现/工程通过：needs_context→真实有界读取→继续原规划；未知/越界/无进展不重派 |
| 2 P02/I02需求lookup | 已实现/工程通过：实际文本查证回原Intake，保留reserved_task_id/预算、人的问题和确认 |
| 3 P02编辑前镜像 | 已实现/工程通过：显式披露、完整EOF、Windows写处版本保护、竞争/新进程/原修复链 |
| 4 P03剩余恢复窗口 | 已实现/工程通过：原规划响应事实接纳、已证未派发CodeJob一次明确接续、未prepared Intake模型补权 |
| 5 P04/P05-B条件/改口/复用 | 条件派发子项已编码并90项关联通过；条件、变更影响、旧在途门禁、显式只读文本成果复用及原worker跨Plan新交付已实现/关联通过；范围有限，尚无独立审核，不是完整M2验收 |
| 6 P05后台/A-B工程收口 | A后台通过；B真实API/两SDK影响查询及原worker改口/复用/条件/新检查已通过对应验证，完整效果待验 |
| 7 P00/P06效果评测 | 协议/6正常+4故障材料/旧源码副本已冻结；配对评测口径与逐例判据已冻结（P06-CONFIG.json，config_digest 5ecf9872…）。**六个正常案例的基线与候选两阶段已跑完**（12 份正式样本，P06-RECORDS/），门槛判定见 P06-ASSESSMENT.json：质量不通过、token 不通过、墙钟通过、真人监督与故障案例无法判定。**仍未覆盖**：四个故障案例未运行、真人监督秒数未测、基线侧三例澄清答复口径不对称 |
| 8 P06独立审核/验收 | 已做 AI 第二遍自审（P06-INDEPENDENT-REVIEW.md，非人类第三方审计）。**仍未完成**：人类第三方独立审核、O01–O08 目标级效果证据的逐项报告、验收契约要求的 R/AC 覆盖表与完成报告模板、所有者的最终接受 |

A整体回归原21992/child25500已结束，2026-12-05 05:59（Asia/Shanghai）：1694 passed，0失败/错误/跳过，exit0，约77分钟；444项输入运行前后未变。此次接续再次比对当前444项无差异，JUnit SHA与记录相符。唯一证据A-REGRESSION.json及其原log/JUnit/字节副本；不要重复启动原全仓。原“仍在运行/已到待执行”已由本节替代。原小批次37/89/54/16/106/50等有重叠，不另累加。实际文件/程序/Windows竞争/原worker和HTTP后台验证为真；相关LLM/隔离checker替身明确，真实M2模型效果仍未验收。

当前P04条件子项：新增14反例原9失败保留；实现后90关联通过164.56秒，实际读写分支/skip子树/未知/API/恢复/模型schema均覆盖，输入未变。证据P04-CONDITIONS[-BEFORE].json。只读复用62关联通过；B-FLOW旧交付→改判据/新Plan→复用原真实资料→错误分支子树零派发→新写/独立新判据/Delivery两例通过，子进程夹具失败已保留，修正只阻断connect后原失败1例补验通过。真实新进程读取proof及当前grant撤销后零模型已验证。下一P06实际检查方法适配和冻结配对评测配置，再独立审核/效果验收。已发现CODE固定样本函数/品牌字段/按钮选择器与M1固定profile并非直接一致，必须按原材料/原目标补适用检查，不改fixture求通过；这是P06原有方法映射待办，不是已实现声明。

本轮真实MiniMax新增0，已记录累计229428/500000不变；工作模型token与该评测额度分开。没有待用户立即审批的操作；用户已明确继续推进，现按B开发。A原1694是先前A基线，新增条件差异用本批90覆盖，不称新代码已全仓。持续M2授权保留，完成完整M2后先与用户对齐，不自行进入M3/M4。


本轮局部契约planning v11 / change-impact v1 / task-continuation v20 / planning-context v6；上层1.16/1.3/0.4不变。复用首版只限同Task/项目更早版本原生固定只读文本资料，零新工具派发但仍本地核对字节；无CSV/编辑/动态/通用写效果复用，不移植旧passed。旧未知动作仍等待原事实对账。未重跑全仓；原A结果仅历史整体基线，当前B依实际增量证据。


当前P06-METHOD关联验证在原55971运行，输入已冻结，证据P06-METHOD.json。新增discount-fixed85-v1与login-brand-primary-regression-v1类型/worker/完整回执已编码待终态；旧2个新profile反例实际失败保留P06-METHOD-BEFORE。不要重复启动/修改参与输入，先接原结果；真实WSL新版本尚未安装/执行，真实模型新增0。基线冻结副本实际只认原3profile，正式配对方法映射须明确可比性，不能偷偷修改旧副本以支持新方法；真人监督尚缺，保持unknown。

## 本轮过程记录（历史，非现行执行指令）

2026-12-05 A整体回归已启动：原会话21992，child PID25500，独立运行目录C:/Users/<user>/Documents/Codex/oneagent-eval/m2-a-regression-726acab1e93641919ce83ba7a5574140；唯一状态A-REGRESSION.json，444项实际输入/字节副本已冻结，pytest.log/JUnit路径见该记录。AP_HOME/basetemp独立、collection前及fixture层HTTPX真transport阻断，无真实模型评测。当前原进程未终态，先接原21992或按状态/PID/log对账，不重复启动；不改src/tests/scripts/config/work/run_m2_a_regression.py/根规范/契约/计划/EXEC-ORDER/fixtures/protocol。仅eval设计与只读B接缝可继续。37/89/16/2等为对应历史输入关联证据，不冒充全仓通过；B尚未编码、完整M2未完成，Web延期。

2026-12-05 P03/Intake模型补权原45746 exit0：37通过349.06秒，367起点输入未变，原2失败保留。未prepared原pending可经明确model_grant_ref同Attempt原子补权；输入版本/请求/预算保留，错误scope/unknown/事务失败拒绝或回滚；原需求lookup/安全边界/API及合并A正常/修复链同批通过。当前可进入DESIGN记录的一次A整体完整性检查点，为B版本/复用提供前置；全仓不代替O效果/独立审核。真实新增0，229428/500000；Web延期、B未实施、完整M2未完成。

2026-12-05 Intake未prepared模型补权已编码/导入通过，行为待验证；原2个复现失败已保留且输入一致。intake-sessions v5定义调用前保留pending、显式model_grant_ref、原Attempt授权决定及原子父子发布；source_session_version/原请求/总预算不变，已claimed/unknown仍拒绝。下一跑P03-INTAKE-MODEL-REAUTH增量，复用旧无关结果；A整体点/B/效果尚未收口，Web延期，真实新增0。

2026-12-05 A后台合并纵向原97292：2通过103.90秒/366输入未变，正常及漏项后原Cycle修复由原worker独立完成，记录A-BACKEND-FLOW-VERIFICATION。收口发现Intake模型批准调用前过期会丢失待派发可恢复位置；当前仅跑新增2个复现，原16881，报告P03-INTAKE-MODEL-REAUTH-BEFORE，先接原结果、不重复启动/不改输入。需补“未prepared原Attempt明确模型补权”后再判断全仓检查点，尚不宣布A通过；已有89/54/16等结果复用。Web延期、真实新增0，完整M2仍未完成。

2026-12-05 P02编辑前镜像：原90697 exit0、89通过608.22秒，365起点输入不变。真实Windows句柄/同前镜像并发仅一写成功、外部写句柄/硬链接拒绝、写前竞争零覆盖、写后变化unknown不冒充自写、固定/动态完整读取、原Run新进程与原代码失败→原Cycle修复→新检查交付通过；原readonly/CSV/网关/代码消费者同批覆盖。只保护显式editable_context_paths，公共write schema/旧摘要不变；模型/隔离checker为合成，真实新增0，229428/500000。剩余第1/2/3/4工程增量现有证据，不等于A或M2验收；下一A后台合并纵向及整体完整性检查点判断，再P04/P05-B→P06。Web延期、混币种不推进、不进入M3/M4。

2026-12-05 P02编辑前镜像已编码、导入通过、行为待验证：policy.editable_context_paths和快照历史角色、完整EOF/字面值Plan门禁、同父已证自写版本、派发前固定服务器条件、Windows实际native句柄内SHA校验后写，原工具参数/schema未变；写后observer必须等于真实参数字节，外部变化不冒充自身成果。新增实际文件/线程竞争/新进程及原修复链场景，P02-EDITABLE-PREIMAGE待接原关联结果；不改冻结输入、不重复启动。仅现行范围授权，非Windows无保护不降级，真实模型新增0、Web延期，A/B/效果未完成。

2026-12-05 P02/I02文本需求lookup工程补齐：原68231首批54通过235.10秒/360输入未变；源码自查新增4反例均失败保留，最小修复后原62454增量16通过154.08秒/361输入未变，集合有重叠不累加。实际原HTTP/两SDK→原Intake/journal→native文本/receipt→原worker下一解释→人确认同reserved_task_id；问人优先/两段/无进展/累计上限/补权/停止/材料变化/新进程/发布回滚与4安全边界均已验证。真实新增0，累计229428/500000。仅本地显式UTF8文本，不冒充CSV/网络检索/真实理解效果；下一P02待编辑前镜像与并发保护，再A后台闭环/B/效果审核。Web仍延期，未全仓，M2未完成。

2026-12-05 P02/I02文本需求lookup已编码、导入/OpenAPI与文档导航检查通过，行为待验证：唯一IntakeLookupState/Round/Read记录、原reserved_task_id/解释journal、真实native文本片段和receipt、原worker/两SDK/API查询与明确恢复，确认前不创建Task/Run/Action。原pending Session/Attempt版本、人的ask和确认保留；累计模型/轮次/源新鲜性/停止/未知门禁已写。当前启动P02-INTAKE-LOOKUP关联批次，先接原结果、不改冻结输入、不重复启动；Web延期、真实新增0，P02编辑前镜像/A-B/效果仍未完。

2026-12-05 P03已证未派发CodeJob：原99925 exit0、50通过629.47秒，358起点输入不变。固定RunnerUnavailable/派发前拒绝留原证据及释放预留；明确父决定一次接续同Job，历史claim仍计资格；原public run/未知/停止/材料变化/未释放/二次恢复拒绝。原检查补权、容量、绑定和代码Job消费者同批通过。证据P03-CODE-NONDISPATCH-VERIFICATION/XML；真实新增0。剩余第4项核心两个窗口已补工程证据，仍非M2验收；下一Intake lookup/编辑前镜像，后A后台纵向→B→效果审核；Web延期。

2026-12-05 P03原规划响应事实接纳：原28440 exit0、106通过703.29秒，357起点输入未变。父暂停/撤权下原run/reconcile只接纳已存Plan或needs_context，停止竞争/输入变化/无效响应不新派发；原父仍等待，明确恢复后同身份完成。真实新进程禁网接纳及原journal/Intake/修复消费者通过。证据P03-PLANNING-OBSERVATION-VERIFICATION/XML，真实新增0；代码未派发接续、Intake/前镜像/A-B/效果仍未完，Web延期。

2026-12-05 P02动态查证原批次65162 exit0：103通过/828.81秒，356项起点输入与终态一致，详P02-DYNAMIC-CONTEXT-VERIFICATION/XML。两轮实际读取→累计快照→三个原Job→真实文件/独立规则Delivery、越界/重复/次数/未知/停止/真实新进程和原子回滚均通过；模型为离线替身，真实新增0。尚非A或M2验收；下一继续需求lookup/编辑前镜像及P03剩余恢复窗口，Web仍延期。

2026-12-05 P02有界动态规划查证已编码、导入通过，行为尚待验证：显式on_demand包装协议、原Job needs_context/Request/ProposalAttempt schema3原子接纳、实际只读Action→累计快照→下一原Job，历史归属与总资格保留，固定模式默认及旧journal保持。当前P02-DYNAMIC-CONTEXT原批次启动前冻结输入，先接原结果，不重复启动、不修改输入；Web按M2-D02延期，真实模型新增0。Intake/前镜像/其他恢复窗口/B/效果仍未完成。

2026-12-05现行决定M2-D02（DEV-ROOT1.16 / EXEC-ORDER1.3 / M-TWO-PLAN0.4）：Web工作台含最小入口与浏览器交互验收延期；P05后台API/SDK及实体/输入输出/错误/权限/幂等/CAS/状态契约继续，未来供Electron等客户端消费。后台A/B不等待工作台；代码任务本身的浏览器业务检查保留。下方旧“先验证Web”“最小Web现在做”均为历史，不是当前下一步。已有Web代码/原失败证据保留、未验，不继续启动工作台浏览器或服务。

排查结论：源方案0.3收窄为“重Web暂缓”却同时强制最小Web和真实浏览器，顶层登记/契约v13/接续下一优先继承并强化；静态检查不检查这种语义与依赖冲突。转写及同步责任在编写规约/执行的Agent，不能归因于后续Agent单纯未读。原文行号/摘要见WORKBENCH-SCOPE-AUDIT.json（STATUS相对入口为M2/WORKBENCH-SCOPE-AUDIT.json）。源决定、任务表、验收门槛、执行顺序和消费者现已同批纠正，用户无需再提醒或批准。

下一项：按P02/P03尚未完成的后台闭环合批推进，P05后台契约同步覆盖；优先有界动态查证/需求lookup/待编辑文件保护及已保存结果安全接续，再A真实后台纵向→B条件/改口/有效复用→P06分层验收。新的小包开工需指出具体退出条件，文档按相关语义变化核对，已验证输入不因汇报或换窗口重跑。后台尚未完成、不全仓、不进入M3/M4；真实效果/真人监督/独立审核保持未完成。

上轮56/67/63通过及原报告复用，产品/测试输入本次未修改；MiniMax新增0，229428/500000。此次仅规则/接续纠偏与审查，未重新开发或验证Web、未部署/提交/改MAEF。

## 以下为历史记录（当前范围以M2-D02为准）

2026-12-04窗口总结/暂停接续点（用户要求总结）：上层DEV-ROOT1.15/EXEC-ORDER1.2/M-TWO-PLAN0.3未变；现行领域契约task-continuation v13、planning-context v3、review-automation v3、check-dispatch v2、isolated-code-checks v4、planning-jobs v10、recovery v4、supervision v3。HEAD仍18d023310f1c204dd569a1d09828f6eb08b88a32，所有既有差异保留、未提交/部署/MAEF修改。

本轮三批终态：P03-WORK-REAUTH 56 passed/561.45秒（15014 exit0，293起点输入未变）；P03-CHECK-REAUTH 67 passed/616.53秒（54255 exit0，294输入未变）；P02-CSV-CONTEXT 63 passed/418.63秒（29790 exit0，353输入含规范文档未变）。各有INPUTS/VERIFICATION/XML，集合重叠不累加；之前M1及worker旧证据复用，未全仓。CSV是真实程序/实际文件/独立整数分重算/真实新进程，规划/评审模型及代码执行回执为明确离线合成，不冒充真实LLM/OS效果。

最新未验差异P05：static/continuation-workbench.js、task-workbench.js、console.html及api.py新静态路由已接一次配置/启用/恢复/停止/状态/Delivery，关闭界面不取消后台、GET不推进、已接管版本禁用重复新建、内部读取不当交付。三JS node --check与文档注册检查PASS；尚无真实UI通过。scripts/probe_m2_continuation_ui.py提供独立AP_HOME/合成项目/实际HTTP服务与原worker，真实HTTP模型外连阻断；初次STOP与stop目录冲突已修且失败保留P05-SERVICE-BEFORE。第二服务B已因20分钟上限正常结束，69514已收尾；浏览器工具IAB两次不连接，native Chrome调用长时间卡住并返回expired continuation。最终HTTP请求0/模型调用0/授权用量0，P05-UI-STATUS为not_verified，不能说页面正常或真实后台全链已验证。不要访问已过期59170端口或重复旧服务目录，后续验证需新隔离目录。CURRENT-INPUTS为当前交接摘要，非过去测试起点；63/67通过不覆盖其后P05代码。

下一优先：先在可用浏览器测试环境验证/修正P05真实UI链（真实写响应、原worker、实际文件与Delivery、必要恢复和停止）；浏览器不可用先保留阻断，推进独立P02动态needs_context/多轮、Intake lookup、待编辑文件前镜像/并发保护，以及P03原已保存规划响应在父暂停时安全接纳和已证明not_dispatched代码Job的显式接续。此后A完整纵向稳定才进入P04/P05-B条件/改口影响/有效复用，再P06真实配对效果、真人监督测量与独立审核；不把UI或局部控制测试代为A/M2验收，不提前全仓或进入M3/M4。

真实MiniMax本轮新增0，累计229428/500000、余270572；更早25607单列。没有真实模型/测试服务在途，无生产资料访问/外发。真实效果前仍须精确冻结MiniMax-M2.7-highspeed映射、样本/判据/config/wire及预算预留，不直接沿m27默认模型，不重抽旧失败；缺真人用时保留null。工作台goal最后实读usageLimited、工具不能恢复，不伪称active；本轮依用户继续授权工作，现按用户要求保存窗口总结。后续从AGENTS→DEVELOPMENT→当前区接续，勿按下方旧下一步重复已通过验证。


2026-12-04 P02结构化CSV查证63关联通过418.63秒（29790 exit0），启动前353项源码/测试/配置依赖及规范文档摘要与终态一致。实际10000行程序汇总→原Planner合成模型实际payload→真实report.json→独立整数分Verifier/Delivery通过，原CSV不改且原行标记未外送；文本混合/原context-v1消费者、来源/回执变化拒绝、原业务口径待决定、停止及真正新进程只复用已完成读取通过。真实新增0，229428/500000。下一接P05最小Web入口（共享后端、显式配置/启用/恢复/停止/真实状态/交付）；P02动态轮次/Intake/前镜像、P03剩余窗口、B/效果仍待完成，不全仓、不进入M3/M4。

2026-12-04 P02结构化CSV查证已编码/导入通过，尚待行为验证：policy.csv_context_criterion_ids引用原任务唯一CsvSalesSummary；原程序/网关只读统计→PlanningSalesSummary快照→原Planner context-v2→原独立Verifier。旧文本context-v1/摘要兼容保留，已知业务口径拒绝保留RunProblem。当前原P02-CSV-CONTEXT进程启动前冻结源码/测试/配置依赖及规范文档，先接原结果，不重复启动、不改输入。真实新增0，M2未完成。

2026-12-04 P03检查补权/原capture接纳：67项关联通过616.53秒（54255 exit0），启动前294文件摘要与终态一致。原ReviewAutomation票据补权、原queued Review/CodeJob身份保留、父/子授权事务回滚、父等待时原已存有效capture零重派接纳、停止/材料变化和无capture未知拒绝均通过；原评审/代码检查/绑定/API/文档消费者同批覆盖。真实新增0，229428/500000。下一P02按已有CsvSalesSummary明确口径接结构化汇总→原Planner；动态多轮/Intake/前镜像、最小UI/B/效果仍未完成，M2未完成、不全仓。原已准备规划响应的父暂停接纳及known-not-dispatched代码Job显式再授权仍保留缺口，不能当已解决。

2026-12-04 P03既有规划/Run执行补权：56项关联通过561.45秒（15014 exit0），启动前293文件摘要与终态完全一致。原Job明确重绑、原Run/Action/Cycle补权接续、无假lease、计数/原失败保留、暂停公共入口拒绝和closed显式事实复核均通过；原恢复/监督/修复消费者同批覆盖。真实新增0，229428/500000。下一补原ReviewAutomation/排队CodeJob授权及原已落盘代码回执只读接纳；未知不重派。A/UI/B/真实效果仍未完成、不全仓。

2026-12-04恢复首项：首轮34通过/5 SDK异常预期夹具失败，原5修正后全部通过23.10秒（53389 exit0），原34复用，不称一次39全绿。随后默认worker双重调度2项反例实测失败，owned池改为仅由父选择后29关联通过267.95秒（13917 exit0，全局HTTPX阻断），恢复原资料再同父/Run完成且不消耗等待中的子尝试。真实新增0，229428/500000；M2未完成。下一接未派发规划Job及原Run的明确补权，沿原身份/计数/恢复事实，不创建假租约。

2026-12-04 P03恢复首项已编码/待验证：唯一ResumeContinuationRequest/ContinuationGrantChanges/ContinuationResumeDecision，原冻结policy+追加决定派生effective_policy，授权消费者统一使用；HTTP/两SDK/薄JS resume已接通。只允许实际阻断已解除的needs_decision，初始尚无owned工作可明确换grant，未知/停止/次数耗尽和已有Job补权均不借首项解锁。契约task-continuation v8，现行上层规范1.15/1.2/0.3不变。原会话99450正在关联验证，报告P03-RESUME.xml；已出现新增测试失败，静态定位有5处SDK异常预期误用领域Conflict（service._store实际转ServiceError），尚待原终态查完整失败再修，不改运行输入、不重复启动。代码/上下文/语义初始补权正例与原修复消费者同批验证。真实模型/WSL新增0，累计229428/500000；A/M2未验收。下一先接原99450结果，保留失败，仅修复实际缺陷/夹具并复验受影响项；已有作业补权/未知回执安全对账、P02余项/最小UI/B/效果仍待继续。

2026-12-04累计资格增量：两项存储反例先2失败保留P03-CAPACITY-BEFORE；修复所有父引用可达/唯一类型/同父同版本后，原会话72139 exit0、11通过163.68秒，覆盖原语义及代码修复/额度消费者。随后补缺失owned检查经公开advance进入明确needs_decision及额度稳定原因码，关联会话待取得，尚不把此新差异记通过；52项为前一输入证据。真实新增0。

2026-12-04 P03自动代码检查关联终态：原会话40165 exit0，52通过370.54秒（XML370.54），0失败/错误/跳过。产品worker完成合成独立检查失败→原周期实际改文件→同父grant新manifest复验→新Delivery，旧失败不改、次数/停止/未知不重发及API/两SDK只读范围预览通过。P03-CODE-CHECKS-VERIFICATION保存报告摘要和运行中输入快照对比（起点未采集不补造）；真实模型/WSL新增0，累计229428/500000。尚非A/M2验收。下一补累计检查引用缺失须fail-closed，再按DESIGN已核对接缝定义/实现人工恢复，之后P02余项/最小UI/B/效果。

2026-12-04 P03自动代码检查主链已接入待验证：policy.code_checks/真实派生授权及code_check_job_ids、原Job创建和派发门禁、原父账本结算、代码与语义共享累计资格、父停止和原Cycle已知核验接续；只读范围预览已接HTTP/两SDK/薄JS。唯一契约task-continuation v7/check-dispatch v1。导入检查通过，新增5个产品自动化纵向/停止/未知/额度/范围预览场景及受影响关联验证正在原会话40165运行，报告P03-CODE-CHECKS.xml；先接原结果，不重跑。隔离回执为明确合成，未新增真实模型/真实WSL检查，M2-A及完整M2仍未验收。下一补本批失败/边界后人工恢复、P02余项、最小UI，再B和效果。

2026-12-04恢复核对：原会话98528/23886已不可用，但最终XML已存在并核实：P03-CHECK-OWNERSHIP为74通过941.913秒，P03-CHECK-BINDING为9通过85.315秒，均0失败/错误/跳过；不重复执行。前者验证新增检查归属门禁及原独立检查/自修复消费者，后者只验证有界scope准备/收窄/原父额度与撤销，尚未接入policy/Job/worker/API。下一继续自动代码检查主链及必要契约/API；人工恢复/P02余项/最小UI/B/效果仍未完成，M2未验收。累计真实229428/500000不变。

2026-12-04 P03-REPAIR原关联验证已结束：67项通过、0失败/错误/跳过，976.898秒；包含新增7项实际修复链与原Cycle/评审消费者，不重跑旧集。新增检查实际入口反例先运行2项均按预期暴露缺口（P03-CHECK-OWNERSHIP-BEFORE.xml，未调用真实模型），现按task-continuation v6补事务/派发门禁及未接管检查守卫，随后做本增量关联验证。M2未完成，用户要求完整M2后通知并对齐后续。

2026-12-04用户补充阶段交接要求：完整M2完成后明确通知用户，先共同核对后续推进，不自动进入M3/M4。M2-A通过不等于完整M2；实现、工程行为、O效果、独立审核分别报告，未测不报完成。当前持续实施M2的授权不变。

接续核对：P03-OWNERSHIP.xml实际123项、0失败/0错误；原会话60033已结束，其“仍运行”旧描述由本条替代。原RepairCycle受控接续代码及7项新增场景已写入，P03-REPAIR关联验证原进程19812及其子进程12852仍在运行；尚无最终XML，不重复启动、不记通过，运行期间不修改其源码/测试输入。自动代码检查父授权、人工恢复入口、最小UI、剩余查证、B变更接续及真实效果仍未完成。

2026-12-04 P03当前：语义评审父子归属及原prepare/commit/stop事务helper已接通；原首轮3语法收集错误、后续61通过/1离线替身遗漏导致真实调用的失败均保留。补双入口替身与实际HTTP阻断后新增M2控制60通过159.22秒（94364终态）。累计真实229428/500000，意外1319单列INCIDENTAL-REVIEW，不计正式样本。新增ownership.assert_revision_owner及enabled_at防止换Job/Run/评审/修复逃逸已启用版本，失败enable不接管原人工工作；关联会话60033仍运行，报告P03-OWNERSHIP.xml，先接原进程/结果不重跑。当前产品修改前必须等该关联终态；下一补原RepairCycle受控归属及自修复，自动代码检查父授权/恢复决定/最小UI/真实效果仍未完成。

2026-12-04 P03关联测试发现离线替身遗漏review_jobs已导入的模型构造入口，实际发生1次真实评审请求：1151输入+168输出=1319 token。已按Task账本/原响应/授权结算对账并单列M2/INCIDENTAL-REVIEW.json，累计229428/500000，余270572，更早25607单列、历史255035，无在途/未知。m27当前注册映射MiniMax-M2.7、官方base_url；该测试无独立HTTP模型回显，不冒充Highspeed固定效果评测。已补双入口替身和M2测试HTTP硬阻断，正在离线验证；原真实结果不计正式M2验收，不重抽真实模型。

2026-12-04用户已恢复工作台持续目标，工具确认active。P02首项实际只读资料快照→原Planner已实现；106关联通过，后续48增量、内部读取不得成为业务交付的67关联均通过，集合不累加，证据M2/P02-VERIFICATION及RESULTS。当前继续P03原语义评审/修复归属；多轮查证/Intake/CSV上下文及最小UI仍未完，A/O效果未验收。真实新增0，228109/500000，无在途。

2026-12-04用户明确认可0.3边界并授权继续；P01首条产品接续链已实现，关联89通过、后续专项最终27通过，集合重叠不累加，细节与原3失败见M2/RESULTS及P01-VERIFICATION。实际新进程禁网下同计划接续到文件/规则交付；真实模型新增0，228109/500000。当前转P02只读材料快照/实际读取后规划，P03自动独立检查/修复及最小UI未收口，M2-A/O效果未验收，未全仓/独立审核。

2026-12-04接入端评估：M-TWO-PLAN0.3/DEV-ROOT1.15将P05范围明确为共享API/SDK/投影＋现有Web最小操作和真实链路验证；重Web重构/视觉/仪表盘暂缓，Electron43仅后续候选、未开工/安装。原EXEC-ORDER1.2及A/B顺序、UI最低验收不变，核心P00/A继续。客户端不拥有任务事实/授权/恢复，不为未来客户端重复建设后台。

2026-12-04用户明确“审核通过，往下执行”：M2方案0.2获批，DEV-ROOT1.14/EXEC-ORDER1.2已同步，当前P00→A合批→B合批。接续入口转[M2/HANDOVER](M2/HANDOVER.md)，先冻结契约/新协议及修改前输入，再实施产品接缝；旧“待审核/不进入M2”为历史。M1工程与O目标结论/人的接受不改。修改前源快照已保存，行为/真人计时尚未采集，不补造。工作台goal实际仍blocked、工具不能恢复，不影响本轮已授权工作；未伪称active。当前无新真实模型，228109/500000不重置。

2026-12-04用户要求“你做方案吧”：已形成[M2候选实施方案0.1](../../plans/2026-12-04-One-Agent-M2实施方案-待审核.md)，按同版本自主闭环A→变更接续B细化M2-P00–P06，明确G/S/W/I→实体/API→AC/O；核对实际worker/replan、修复白名单、代码检查与读取后规划的衔接缺口，不重建既有能力。当前只完成方案、导航及接续记录；未启动Coding或评测。DEV-ROOT1.13登记M-TWO-PLAN0.1，其他源版本及EXEC-ORDER1.1未变；候选顺序/接口/阈值/检查授权派生待审核，尚未生效。下一步先用户审阅，批准后P00冻结契约与新测量基线并同步执行顺序；不可按旧I05/I06下一步或候选包自动开发。M1工程范围通过/完整目标未验收及人的接受null保留；MiniMax228109/500000，本次新增0、无在途。静态文档注册检查PASS，候选方案29个本地链接核对均存在；未跑产品测试、不触发M1重复验证。方案为当前Agent编写并自查，尚无新增独立方案审核或用户批准。

2026-12-04用户要求“验收”后正式审核已完成，报告M1/ACCEPTANCE-REVIEW.md：有界M1工程闭环passed_with_declared_scope；完整O目标阈值/测量不足，目标级仍not_accepted，human_acceptance=null。只读复核当前输入、1503覆盖、16来源报告摘要及14独立核对，无新测试/模型/代码变更。此为审核请求的结论，不将用户原话记作无条件批准；后续仍先与用户对齐，不自行进入M2。

2026-12-04 M1本轮开发与验证已收口，待用户审核/后续对齐，不自动开始M2。主入口M1/M1-ACCEPTANCE.md，12例矩阵ACCEPTANCE-MATRIX.json，综合覆盖VERIFICATION-CLOSURE.json。原全仓1503项为1501通过/2离线Model夹具失败（source_unchanged=true）；只补该Model离线标记和阶段断言，无产品/配置/依赖变更，仅复验原stop/revoke两参数2通过24.64秒（采集29.30秒），原1501通过复用，未重跑全仓/任何真实样本。原失败报告保留，不能说一次1503全绿。七项真实闭环观察+一项真实拒错+两项离线控制已列证据；DATA03暂缓、RESEARCH04 M4。两领域及最终CODE01独立14核对READY，真实MiniMax仍228109/500000，无在途/未知。人的接受null、完整目标阈值/监督负担未测不冒充通过。用户最新要求完成本轮后再对齐后续；恢复时不要按下方历史“下一步”继续调用模型/开发。

2026-12-04 CODE01已完成v3真实闭环：B04-LIVE-CODE01-FINAL recorded_passed，7读+2允许写原样执行、独立浏览器2观测passed、品牌/保护页不变且作为输入证据，source/token_spend unchanged；新增模型0，累计228109/500000（余271891，历史253716）。有界schema-v9规划首次合法、未发生纠正，原资源/绑定失败及旧8动作门槛记录均保留。三类最小业务闭环现稳定，按FINAL-REGRESSION-DESIGN的三问到达一次最终全仓检查点，准备冻结输入启动；不是已经通过或人验收。后续先查FINAL-REGRESSION.json/PID/日志，不重复启动。

2026-12-04 schema/journal关联103通过310.51秒；独立普通none/旧窗口/received恢复复核READY。原同Task真实新规划已首次合法、未发生纠正，9500token，累计228109/500000，usage/source known/unchanged。B04-LIVE-CODE01-BOUNDED驱动因9步超过其本地8动作门槛在执行前AssertionError，Plan本身proposed；原报告保留。九步实际为7有界读取+2允许写入，未扩大原写范围，下一按B04-CODE01-FINAL-PROTOCOL精确9本地动作、零模型执行原Plan及原v3实际检查，不删步骤/重抽/改评分。未到全仓/未验收。

2026-12-04 v3实际理解已保留范围，但一次规划触及原5000输出上限（reasoning2560），response_truncated/unknown且未执行；新增15679，累计207726/500000（余292274、历史233333），用量已知/源未变。保留B04-LIVE-CODE01-SCOPE和原Job，不重启。下一按B04-CODE01-OUTPUT-PROTOCOL沿同Task/Revision单次新规划，唯一资源变化output cap10000、预留63000，最多1次无重试；非随机抽样。关联最终3通过30秒、独立保护/范围复核READY，UI8项通过；仍未到全仓/人验收。

2026-12-04独立审核收口：执行领域独立核对4份实际回执，并独立5项并发/恢复/摘要/停止控制通过43.44秒；目标领域确证CODE01范围漏验（旧v2样式passed不能覆盖无关页被改），因此M1未验收。已按isolated-code-checks v3新增preserved_files/allowed_write_paths，接入冻结输入、真实动作范围、材料basis、接受；原生write_file在预留/派发前拒绝越界；旧回执越界仍failed。先前69关联通过94.41秒，网关最后增量关联仍在运行，不提前写通过。UI首轮断言错误保留B04-UI-CONTROL.json，准确文案修正后B04-UI-CONTROL2实际Chromium8检查passed、无pageerror；真实只读API快照/明确写替身，与真实服务端控制分层，不称全部E2E。新CODE01原要求v3协议已冻结，尚未调用，累计192047/500000保持；旧颜色/回归样本及失败全部保留。仍B04，不扩建后续/混币种/知识，未到全仓点。

2026-12-04真实三代码首批已终态：B04-LIVE-CODE-CASES.json实际新增38602，累计192047/500000（余307953，历史217654），HTTP/产品账本一致、usage_known/source_unchanged=true，无未知或在途。CODE02实际passed，CODE03真实baseline编译成功但failed，再同RepairCycle派生模型修复、实际新检查passed，Cycle verified，旧failed Delivery不变。CODE01真实Intake/Planner已合法，但固定评测协议只准read_file/write_file，Plan选择受控read_file_chunk，故在执行前plan_outside_approved_scope，未伪报业务失败或成功。下一新明确接续协议只接原CODE01 Task/Revision/Plan，补read_file_chunk有界只读授权（原用户允许本地合成文件读取），零新模型执行原计划及真实Chromium回归，不改旧报告/原协议/源码/计划/验收。M1仍未验收，界面/最终整体验证和独立审核仍待完成。

2026-12-04接续：DEV-ROOT1.12/EXEC-ORDER1.1未变；B04真实三案例协议/驱动已形成、尚未执行，B04-LIVE-CODE-CASES.json不存在，模型仍153445/500000。新profile回归文件能力与动态版本接受已完成，原64关联通过166.60秒；新增接受/并发反例先1失败1通过，修复后最终50关联通过101.87秒。新runner SHA55274fd59cb3fb9a083ff38042dcb29661a0acb53f927df30a30646e8abe2007已安装，旧版本保留。前一同步命令因自动审批服务额度耗尽在启动前拒绝；本轮用户go on后正常重新审批，不绕过检查。下一执行原冻结三代码案例，CODE03先真实失败再同Cycle修复/复验，全部旧失败保留；未到全仓点，M1未验收。

2026-12-03 M1收口接续（替代下方旧“下一步”，历史证据保留）：DEV-ROOT1.12/EXEC-ORDER1.1及其余源版本未变，全部既有改动保留。用户要求尽快完成M1；仍优先B04原CODE-01/02/03真实闭环，不扩建后续项，DATA-03暂缓、RESEARCH-04归M4。
当前CodeCheckJob/Input/Result、Windows固定WSL适配、授权持久作业、API/两SDK/工作台、Verifier版本绑定均已实现。B04-LIVE-PRODUCT-CONTROL.json实际status=passed、source_unchanged=true：正确折扣通过、编译成功错误折扣业务失败、真实Chromium样式/截图通过、跨进程读取零重派、实际非空cgroup取消后清空（0.859秒）。此为固定控制样本，不冒充模型任务质量；CODE-01/02/03尚待真实Intake/Planner/执行/独立检查与修复。
runner现为root锁定资源控制和按SHA不可变安装，SHA0c78a9f2b54537da2e67eb1a7c89482f08793c7a7e0c0b37e2250a0aa65a4d12。关联34通过42.24秒，API/SDK22通过38.32秒，交付/版本64通过91.44秒（范围重叠不累加），三前端node语法检查通过。尚缺实际界面操作验证/剩余关键控制及最终稳定批次验证。
下一合批：补CODE-01实际回归测试交付与执行证据，冻结三代码案例真实协议，固定原样本执行；随后更新12例完整矩阵、契约消费者及稳定输入，符合DEV5.1后再全仓，独立审核与用户接受分开。旧READINESS为历史离线控制，不能覆盖为新质量通过。当前模型累计153445/500000，余346555，历史179052，无模型在途；本轮控制新增0。M1仍not_accepted，独立里程碑审核未完成、human_acceptance=null。


2026-12-03额度恢复后接续：上次修复命令因自动审批服务额度耗尽未执行，现用户要求继续后正常重新审批并执行，未绕过审批。B04当前已新增isolated-code-checks v1定义、唯一IsolatedProjectCheck/CodeEvidenceRef、criterion与明确unknown零执行门禁、standalone固定worker和显式环境probe。基础关联48通过6.96秒；worker载荷专项19通过1.88秒（有重叠，不累加）。
实际worker首轮4控制中正确Python/错误颜色/正确颜色符合预期；错误Python跑5条后因pytest JUnit缺type而unknown，原报告保留B04-RUNNER-PROBE1。现独立pytest控制器从真实异常类型登记结构化标记，不从执行者文本推断；最终4例全部符合预期（错误折扣failed/正确折扣passed，各实际5测试；文本含蓝却被CSS覆盖failed/真实蓝passed，均实际Chromium+截图），见B04-RUNNER-PROBE2。worker完整SHA87be45509f0756997c2ab293dcb4aaa1879e2b5ed67e17de2f83705772bfa8e7，安装在专用WSL root-owned只读/opt/oneagent-checks/worker.py；读取请求前恢复WSL重启丢失的固定cgroup后清空环境降uid1000；不放弃资源约束。
下一尚未实现：CodeCheckJob/Input/Result唯一类型、Windows受限适配、授权持久Job/API/两SDK/工作台、Verifier版本证据及CODE-01/02/03真正Task纵向验收。环境probe不是M1验收；M1仍not_accepted。当前全部测试/模型/安装进程终态，真实累计153445/500000（余346555，历史179052）不变，无模型追加/全仓/提交/部署/MAEF修改。

2026-12-03当前：RESEARCH-01原8项rubric真实复验passed，Delivery80b2779c…，新增3208、累计153445/500000，余346555，历史总179052，无模型在途；原none失败仍保留，新one_correction首次即合法未触发纠正。WSL/Chromium1.65.3环境已装，实际普通uid1000+cgroup1GiB/128进程/1CPU下页面计算色rgb(0,102,204)、截图已查看；边界/浏览器探针记录在C:/Users/<user>/Documents/Codex/oneagent-isolation。当前进入B04检查Job与固定profile产品接入（B04-DESIGN新增开工），尚无该产品代码/契约实现，不把探针等同CODE案例通过。下一按该契约落地并与任务/授权/独立证据链联动；M1及里程碑独立审核仍未验收。

2026-12-03后续现状：官方Ubuntu .wsl完整388975696字节、SHA256 bb415d824822c4b878125729af451a5d18fb13d1cf5cbed9a7393ad64ac6039e与官方SHA256SUMS匹配；专用OneAgentM1发行版安装成功，Windows盘自动挂载和进程互操作已关闭，仅终止重启该新发行版使设置生效，无电脑重启/Windows管理员提升。依赖安装会话36331在途；不声称OS测试边界已通过。既有显式one_correction新Job对原RESEARCH-01首次合法，实际新增7513、累计150237/500000、余349763、历史175844，用量已知、旧unknown Job不变；首次即合法不声称真实纠正已发生。实际报告/原8条rubric复验尚未完成。评测驱动初次路径误用在模型/动作前FileNotFoundError，正在修正为产品已绑定的RESEARCH-01目录，不搬迁执行根。

2026-12-03正常三例固定批次结束（B05-LIVE-M1-NORMAL.json）：新增31608 token，累计142724/500000，余357276，历史总168331，用量已知、源码指纹未变、无调用在途。DATA-01/02真实Intake→Planner→程序汇总→实际report.json→独立重算passed并有Delivery，原CSV未改、10000行未送模型。RESEARCH-01真实Intake保留要求和8条rubric，none策略Planner返回invalid_planning_input_binding，未执行/未复验；保留失败，不按进程exit0当案例通过。此协议已结束不重跑；后续评估既有one_correction须新协议/新Job沿同Task/Revision与累计预算，不刷旧Job。


2026-12-03本批第一条实际修复交付已打通：84项规划/修复/恢复/文档关联通过323.91秒；模型生成契约先复现6失败/1通过，再按既有运行约束补齐，planning v8。新人工repair2一次真实Planner10308 token，合法Plan7e7af7e…；实际3受控文件动作原样保存模型报告，原criterion/rubric未改。随后一次独立Review3696 token，五rubric通过、Verification passed并生成Delivery ad0515ab…（B05-LIVE-REPAIR2-REVIEW.json）。原failed Delivery、旧needs_decision Cycle、来源options及源码指纹均未变；未代用户接受，不据单样本宣称稳定效果或完整M1。累计111116/500000，余388884，历史总136723，无未知/在途模型。

B04已批准配置独立本地隔离环境。实核WSL2.6.3已安装、无发行版，非管理员，Windows11家庭版；专用OneAgentM1安装命令下载阶段因Wsl/InstallDistro/0x80072f78失败，没有安装成功/重启。现按Ubuntu官方文档从releases.ubuntu.com下载ubuntu-24.04.5-wsl-amd64.wsl并将核对SHA256SUMS；下载会话40342尚在运行，不重启重复下载、不宣称环境可用。原MAEF发行包/源码未修改。

2026-12-03用户要求下一批以完整M1完成为目标，并明确批准准备/配置本地隔离环境（重启/系统提权具体报批）。本批按B02/B04/B05退出清单推进，详细开工见B05-DESIGN新增段；混币种仍暂缓，M1尚未验收。研究部分新人工规划与新产物复验各最多一次，沿同Task/Revision/failed Delivery及500k累计97112，不重开旧Cycle/Job。此前“需下一批准”是本次执行指令前的接续状态。无新增真实调用或环境安装事实。

2026-12-03本批单次修复响应持久补强已完成：最终增量31 passed253.78秒/exit0（36862终态），命令覆盖single_repair_proposal_journal、repair_resume、repair_verification_resume、已提交旧窗口专项、development_docs。前一稳定关联集96项为94通过/2失败438.94秒；两失败均在后续31中以明确离线模型证据修复并通过，不累加测试数、不把94归给最终增量。更早58集53通过/5失败、8定向通过和ready反例1先失败均保留历史。

现行实现：仅未来repair_delivery_id非空的none Job新增一次ProposalAttempt，共用内核/唯一类型，私有正文/计量/摘要/诊断先存再接纳，单次非法即止、无第二调用。独立run_single_repair_job显式单次入口；旧bounded入口仍要求one_correction。reconcile先恢复已提交Plan，再只复验已保存received，不派发ready/claimed；旧无日志仍原对账。Plan/Job/Attempt原子发布，旧unknown终态不重开。普通none/Intake、公开字段/默认省略/advance none409不变，真正缺计量不冒充known。相关四契约及索引现v3/v4/v8/v5，B05-FILES更新最终源码身份；DEV-ROOT1.12/EXEC-ORDER1.1无语义新增（根日期纠正为12-03）。

当前真实仍97112/500000、余402888、历史122719，无模型/测试在途，无全仓/提交/部署/MAEF改动，M1及独立人工审核未验收。已批准的本轮一次修复规划已失败，故复验未运行；旧响应无法补回，当前新代码只保障后续留证，不声称已改善真实规划质量。下一真实动作需用户批准一轮新的、明确人工发起的修复规划及修复后复验（各最多一次）；原Cycle保持needs_decision，不能重开/重置轮次或刷旧Job。新人工规划仍绑定原Task/Revision/failed Delivery、同预算和数据披露范围，经既有公开规划接口另记明确决定；在批准前不派发。

2026-12-03合并审批已落实为一次修复规划（B05-LIVE-REPAIR1.json）：10229 token，本批97112/500000，余402888，历史122719；HTTP与Task账本一致、源指纹运行时未变，无在途/未知。Job1e2b249d…=unknown/invalid planning proposal，原Cycle d63eb73d…=needs_decision/planning_unavailable，原failed产物不变，无派生修复Run/新报告，故未调用“修复后复验”，不花第二次调用复验旧报告。批准的本轮修复尝试不重跑、不新建周期规避次数。

工程补强进行中：真实none修复路径没有ProposalAttempt，原正文未持久，无法精确回溯真实拒绝原因，不伪造旧正文/归因。今后修复none复用公共内核记录一次正文/计量/诊断，仍仅一次；普通none规划/Intake不变，旧无记录对账兼容，one_correction及公开advance规则保持。新两项反例先2失败，首轮58关联为53通过/5失败285.83秒，已据失败修正：显式单次内部入口避免扩大旧bounded入口；原已提交计划优先对账；两个合成模型补明确apcore_offline标记而非伪造真实用量；旧修复none“无私有Attempt”断言按新契约改为单条、不改旧公开字段/调用数。当前定向会话63939尚运行，不能声称最终通过。公共内核v3/规划恢复v4/规划作业v8/修复周期v5及索引已同步，未全仓、无额外真实模型。

2026-12-03后续修复准备完成B05-REPAIR1-PREFLIGHT.json：唯一Cycle d63eb73d…=active、attempts0、同Task/Revision/真实failed Delivery，失败理由完整进入原规划payload，wire29305字节，固定输入53000/输出5000（预留58000）可在余413117内准入，新增0。继承工具grant3/3已用完，不能静默扩权。尝试创建并运行真实修复驱动的整个命令被自动审批在启动前拒绝（新增披露失败Delivery/原计划/能力schema未列入此前评审批准），因此该命令内脚本/协议未声称已创建，也没有真实修复请求/新Job/产物。本次要求一次批准明确A/B后续修复与复验所需完整数据类别，最多新增2次模型调用（一修复规划、一修复后独立评审），同官方目的地/模型/500k总额，具体B05-REPAIR1-APPROVAL.json。已批准的一次Review1事实不受影响，当前86883/500000、无在途/未知；用户批准后接续原Cycle，不新建重置。

2026-12-03用户已明确批准本份材料披露，首次真实Review完成（B05-LIVE-REVIEW1.json）。一次HTTP/一个真实ReviewAttempt，3089 token，本批86883/500000，余413117，历史112490；HTTP与Task账本一致、无在途/未知，源/原运行态未变。五条rubric完整接纳，rubric-4因“全文没有提出任何推荐”failed，其余4passed；独立核验按原criterion-1发布failed Delivery，不误报通过，无人的接受。M1/独立人工审核仍未验收。

派发前两次中止均零模型：第一次自动审批，用户现已明确批准；第二次dry/真实捕获ID导致wire摘要不同，查证输入仅artifact.artifact_id有差异而manifest完全相同。保留原预检，补PREFLIGHT-RECONCILED冻结同一queued真实Job/PA-05与当前wire；实际接续同Job，未新建或刷调用。无其他材料/模型/次数放宽。下一沿实际failed Delivery读取修复证据，核对现有RepairCycle/失败诊断/能力选择能否修复，合批完成必要修改与关联验证；不人工直接补写报告，不复跑Review1。

2026-12-03本批真实评审准备已冻结：B05-REAL-REVIEW1-PROTOCOL.md、evaluate_m1_real_review1.py、B05-REAL-REVIEW1-PREFLIGHT.json。首版尝试搬迁已执行工作区在调用前被project_workspace_changed拒绝，修为从PLANNING1未执行运行态副本忠实执行同Plan，新Run正式绑定合成workspace；产物字节与原报告一致。预检dry=True仅准备，不调用模型；真实dry=False另建Job，原预检/旧Job均保留。零网络实测7146字节、预留25000、固定输入20000/输出5000，准入通过，原Task预算不清账。执行--run被自动审批在进程启动前拒绝，要求明确批准将具体本地评测原话/约束/五项rubric/report/options发送到MiniMax；B05-LIVE-REVIEW1.json不存在、实际新增0。审批细节B05-REAL-REVIEW1-APPROVAL.json；累计仍83794/500000，无在途。不得改命令或绕过拒绝，不重跑预检；批准后先核对源指纹再执行同一--run一次。当前依赖该判定的修复未开工，不凭静态风险提前编造评审失败；M1仍未验收。

同批评审输入预检已完成：B05-PLAN1-REVIEW-PREFLIGHT.json，公开create_review_job实际读取report.txt与原criterion-1，输入manifest126eaabcd…，wire7146字节、固定输入20000/输出5000（预留25000）可在余416206内容纳；零网络/零新token。该queued Job使用合成endpoint/key，仅用于真实产物输入与资源预检，禁止直接当作真实评审执行或补进真实授权。下一冻结独立真实Review协议、只准入一次原判据评审，保留输入/源指纹/已用预算，结果失败或未知都不随机重抽；通过后才按证据安排同批修复。真实评审尚未运行，M1不变。

2026-12-03现行流程升DEV-ROOT1.12：按用户要求，同一闭环相关项合批开发、稳定后统一关联验证，不改变EXEC-ORDER1.1或全仓门槛。当前合批为原真实计划实际执行→独立核验→有界修复。阶段证据已落：B05-PLANNING1-NATIVE-EXECUTION.json中三动作成功/run ended，但report字节等于原材料；7检查全true、原PLANNING1运行态不变、零模型/零新token。继续原预定验收B05-PLANNING1-VERIFICATION-GATE.json：未做语义Review时正确unknown，无模型调用/预算变动；这只证明不误报，不证明真实语义评审能识错。辅助检查首次误用TaskStore.get_delivery产生AttributeError，修为公开LocalClient.get_task_delivery后完成，未重跑原生动作。下一为该实际产物冻结真实Review的输入/准入与评分，再依据失败证据完成同批修复；不重做理解/规划、不手工改原计划/验收。累计83794/500000、无新增/未知；M1及独立审核仍未验收。当前批次未结束，不重复旧全仓。

接续进一步审查发现真实Plan语义风险：step-2 write_file.content引用step-1 read_file整体输出，三个能力只有读→写→读，无报告综合生成；详细objective不会自动变换直接工具的content，最后读文件也不等于独立语义Review。证据B05-PLANNING1-INPUT-AUDIT.json，零新增调用。下一纵向协议应忠实执行原计划并按原综合判据独立核验，保留失败/未知后观察有界修复，不手工替换计划内容或先宣称可正确交付。此为G02/G06、W03/W09的实际计划证据，保持B05优先、不改原验收。

2026-12-03 Desktop接续TUI已对账：B05-LIVE-PLANNING1实际单次Planner已proposed/Plan5ffdcd6d…，收到完整stop响应并严格接纳；汇总异常为PlanningAdapter.read返回ProposalOwner但兼容_attempts要求PlanningJob，非产品规划失败。原报告/冻结源码不回写、不重跑；补充B05-PLANNING1-RECONCILIATION.json，10项事实全部true，公开Job/Plan与原报告一致、Attempt admitted/known、HTTP与预算一致、无未知在途。本次只读对账0新请求/0token；TUI该次真实7819，本批累计83794/500000，余416206，历史109401。首次合法not_needed，不宣称真实纠错成功；无业务执行/Review/接受，M1仍未验收。上文75975是此前基线。下一按真实计划审查能力/输入/范围，然后为同Task实际执行→原判据Review→交付冻结新纵向协议，不重复已完成理解/规划，不扩展混币种/I08/I10，不跑全仓、不改MAEF。工作台工具当前仍返回blocked，用户已要求继续所以本轮继续推进；未伪称工具已恢复active。

2026-12-03联合检查已补完并落盘，正式证据docs/eval/one-agent-upgrade/M1/B05-CROSSPROCESS-RESUMPTION.json：status=completed、child_returncode=0、14项检查全true、provider_requests=0、actual_new_tokens=0、frozen_source_unchanged=true（本次实时重算仍一致）。全新子进程从BATCH12运行态隔离副本定位到同一Session bb903d6c…（version 2）、同一Attempt 8cbfc19c…（recorded，draft 92a877fe…）、同一Draft（摘要8c629bcf…与冻结报告一致）；恢复由model_factory拦截，model_dispatch_attempts=[]，恢复前后records/events/sessions/attempts/drafts摘要、task_budget.json摘要与预算快照全部不变。副本内同一client_request_id重复确认只生成1个Task，task_id=dbcbbabd…（等于reserved_task_id），confirmed_task_id由null更新为该值、version 2→3；字段误读反例成立（IntakeSession无status字段，确认字段是confirmed_task_id）。零网络规划测量wire 21253字节、输入上界21765、输出cap 5000、预留26765：fits_current_ceiling（现行500000余424025）true，fits_batch12_ledger（余24025）false。独立复核（work/_verify_crossprocess.py，不写正式证据）在真实socket封堵下复跑子阶段，14项检查与wire_bytes完全一致，唯一差异是服务端生成的revision_id及其派生摘要——证明零网络是MockTransport的结构性保证。验证5 passed 4.39秒exit0、文档检查PASS、B05-FILES 75项0 stale/0 missing。契约索引未改：本检查只验证既有契约语义，未改契约内容，不提升契约修订。真实额度未变：75975/500000，余424025，历史25607单列，无在途/未知；M1仍not_accepted、人工接受null、独立审核not_performed、真实理解质量未测，B04受限执行/视觉仍缺。下一项：按现行500000授权冻结“真实规划有界恢复固定控制”协议，先零网络测量与逐次保守准入再决定是否派发；不复跑旧BATCH、不改旧报告，混币种仍暂缓，不扩建后续增强。

2026-12-03用户最新明确授权：真实模型评测累计上限从100000提高至500000 token（输入+输出），当前本批已用75975继续计入，余424025；更早两批25607仍单列，历史总101582。不是清账重开，不将上限作为必须花完的目标；固定协议/原样本/同Owner有限派发、逐次准入、未知停止、MAEF仅发行包和权限边界不变。已结束BATCH12仍按当时100k协议保留，不改旧报告/源快照。后续真实运行须新协议和冻结源/资源，不复跑旧批。

用户准备在Desktop试切MiniMax；接手先AGENTS→DEVELOPMENT→EXEC-ORDER→本当前区，不根据模型更换重跑旧测试/真实样本。真实草案跨进程接续与下一规划零网络资源测量的联合检查已按上文完成并形成正式证据，不再挂起；此前误读IntakeSession.status导致的AttributeError已由检查固定为反例（正确字段confirmed_task_id），接续不需要再补该项。

2026-12-03 BATCH12已终态：零网络预检first_wire与BATCH11一致（9862字节），固定预留22500；真实只派发1次，返回同名MiniMax-M2.7-highspeed，2474输入+847输出=3321，HTTP与Task账本一致、无在途/未知，源摘要未变。本轮累计75975/100000、历史101582、剩24025。Intake首次合法草案，未发生第二次纠正（not_needed），不能声称真实纠错改善或将单样本当稳定成功率。原失败保留、草案未确认、无Planner/业务执行/Review/人工接受，M1与独立审核仍未验收。原100k总上限不重置。实际报告B05-LIVE-BATCH12.json及B05-INTAKE-RECOVERY-PREFLIGHT.json；源/协议归档在报告runtime_root。此前72654为BATCH11基线，不覆盖本段。

2026-12-03 BATCH12准备中：仅新冻结Intake-only协议，不复跑旧BATCH/不增加100k上限；沿72654已花/27346剩余。评测驱动和零网络专项22通过1.77秒（13控制+9文档），实际产品代码未变；正在执行首个零网络预检，尚无新真实请求。测试首次因误读BudgetAmount.total_tokens属性1失败/12通过，改为读取原input/output合计后通过，未改产品预算。协议/开工/源码身份见B05-INTAKE-RECOVERY-PROTOCOL、B05-DESIGN、B05-FILES。旧下一步现由此明确承接，M1与独立审核仍未验收。

最终补充：版本字段的严格int检查已移至before转换，防止Pydantic将True变成int1后误读为schema1；公开损坏记录反例先失败（HTTP200），修后最终43恢复/字段专项通过71.92秒。此前“after检查已拒绝bool”是未充分验证的实现判断，由本次实际前置校验及证据纠正。没有新增功能/调用/公开字段；当前所有测试终态，最终源码身份已更新B05-FILES。

2026-12-03字段反馈增量已完成：ProposalIssue/Diagnostic来自原解码器结构化错误，Intake缺path/criterion转回criteria[i].check，规划输入源冲突同时指向literal/output，私密动态键替为<field>；最多8项/16段、JSON坐标不带原值。公共内核v2/字段诊断v1/规划恢复v3/planning-jobs v7/intake-sessions v3，旧粗诊断/已冻结ready兼容，不增加调用/填人答案。46字段+双领域恢复/完整交付关联通过91.59秒；补非法定位数组类型拒绝后16理解/诊断通过10.10秒；最后14字段/文档检查通过2.32秒，源快照B05-FILES更新。都是离线/合成证据，真实额度仍72654/100000、无在途/全仓/部署。

下一步可先定义一次Intake-only新冻结真实基线的资源协议，核对是否在余27346内保守准入（原RESEARCH-02材料/口径、每个Owner最多两次、不重启旧Job、源指纹冻结）。旧“完整规划+纠正”预检仍不足保障完整链路，不以局部试验冒充M1；若做Intake-only，必须新协议、固定模型资源、每次实际wire预测且总账/未知预留共用，不能原样复用旧逐phase改ModelSpec的runner。尚未发新真实请求或改变原100k上限。

以下为此前公共内核交付基线，当前增量以上段为准：

2026-12-03。持续目标active，DEV-ROOT1.11/EXEC-ORDER1.1及其他顶层源修订不变；HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，Terminal和全部既有差异保留未提交。仍优先B05/M1，混币种暂缓，不扩建I08/I10。

- 本轮完成规划/Intake共用提案恢复内核：proposal_runtime.py唯一持久领取/响应/最多两次派发/恢复驱动，proposal_attempts.py和intake_proposals.py只做两个领域适配，不复制第二个循环。契约公共内核v1、规划提案恢复v2、planning-jobs v6、intake-sessions v2；公开缺省none仍旧单次，显式one_correction才允许一次纠正，none请求/响应省略默认字段。
- ProposalAttempt envelope v2明确owner_kind/owner_id/input_version，兼容schema1规划收到响应的实际样本。Intake尚无TaskRevision，revision_id=null；source_session_version在原IntakeAttempt创建时冻结，确认后会话变更不漂移历史响应。草案/IntakeAttempt/提案admitted与事件原子发布；Plan原发布事务保持。取消/未知/截断/无计量不重发，正常needs_decision/needs_lookup只保存有效问题，不用模型代答。
- 当前离线证据：公共内核迁移原规划54通过69.92秒；两类完整原话→一次解释纠正→规划→实际CSV/报告→独立预定核验→显式测试接受→新进程重读，在46关联79.43秒中通过；schema1规划接续也通过。再加Intake四个真实子进程退出窗口、并发、原子回滚、原reserved_task_id预算、人的问题只调用一次等，共41关联通过91.68秒。最后仅增加实际UI资源可加载断言与文档同步，20专项/文档通过11.50秒，node语法和文档注册检查PASS。集合重叠不累加。浏览器实际点击和独立审核未做，不能把合成模型当真实理解改善。
- 没有在途测试/供应商请求（29727/8135/22083/21790/59430/35141均终态，22083历史1失败已按后续修复覆盖）。本轮MiniMax真实仍72654/100000、历史98261、余27346；当前CPython3.12.14/.venv312沿锁定依赖；1186全仓是旧3.13历史。未全仓/部署/提交，MAEF只release且未修改。
- M1及真实理解/方案/验证质量未验收，READINESS仍原5历史离线控制/7未执行，混币种暂缓不是通过。B04受限执行/视觉环境决定仍缺。

零网络真实预检B05-PROPOSAL-RECOVERY-PREFLIGHT.json保留历史测量：固定真实Intake控制下Planner首次预留26225、极短合成非法响应的纠正示例26565、示例和52790；余27346不能据此保障完整纠错，未发真实请求。示例不是未来响应最坏界限；第一调用实际消耗结算后仍须重测。旧runner每阶段一次且改ModelSpec资源，与新冻结策略不兼容，不复用它发两个请求。该报告源码指纹属于当时规划版本，不冒称本次公共内核新版已测。

此前下一项字段反馈已按首段完成；详细失败与当前下一选择以首段为准。真实完整纠错的新预算/协议保留待决定，不超过100k、不重启旧脚本；继续无依赖离线任务。所有正常问题仍保留人的决定权，字段诊断不能自动填业务答案。现行证据B05-DESIGN/B05-FLOW-RESULTS、当前源快照B05-FILES。

## 历史记录（不覆盖当前区）

### 2026-12-03仅规划纠错及零网络预算阶段（历史）

2026-12-03。持续目标active；DEV-ROOT1.11/EXEC-ORDER1.1，其余顶层源修订未变，HEAD18d023310f1c204dd569a1d09828f6eb08b88a32。保留昨天Terminal与全部已有未提交差异，当前仍B05/M1阻断优先，混币种暂缓，不转I08/I10。

- 已完成旧规划窗口对账与修复周期接续：真实Plan/请求/归属/内容全部一致才恢复同Job，不重调模型；类型矛盾/损坏拒绝。repair-cycles v4。
- 本轮已接通有界规划提案纠错：planning-jobs v5、规划提案恢复v1、ProposalAttempt唯一类型；显式one_correction最多两次派发，缺省none保持旧单次与旧JSON形状。原响应/计量/输入身份持久，真实进程退出后可复验已保存正文；未知在途不重发，Plan/Job/Attempt原子发布，run scope/租户/停止/修订/原预算贯穿。API/两SDK/JS/工作台可选择并接续同Job，私有正文不进公开响应；未代用户接受。
- 最终代码专项：54 passed/67.33秒，命令为.venv312/Scripts/python.exe -m pytest tests/test_planning_proposal_recovery.py tests/test_planning_jobs.py -q --tb=short，exit0。此前69恢复关联103.57秒、88消费者关联111.02秒及82/61为各自阶段通过，有重叠，不累加/不冒充最终全仓；后续改动只为损坏主键读取与内部策略门禁，影响与失败/修复证据详B05-FLOW-RESULTS。文档注册检查与两脚本语法检查通过；浏览器点击未验收，独立审核未发生。
- 本轮真实MiniMax仍72,654/100,000，历史98,261，余27,346；没有新供应商调用/未知在途，也没有在途测试会话（20908/46352/35908均已终态）。当前CPython3.12.14/.venv312沿锁定依赖；旧3.13全仓1186仅历史，不追认为本代码。
- M1及真实理解/方案/语义质量未验收；READINESS仍原5历史离线控制/7未执行，DATA-03当前暂缓不是通过。B04受限执行/视觉环境决定仍缺，MAEF仅release、不修改源码/发行物。无全仓/部署/提交。

零网络预检已完成：B05-PROPOSAL-RECOVERY-PREFLIGHT.json。固定BATCH8真实合法Intake控制（不是新的完整自主任务）测得Planner首次保守预留26225；仅附极短合成非法响应的纠正示例预留26565，两次示例预留和52790，余27346只能容纳首次，不能据此保障完整纠错；实际第一调用用量释放后须重新核算，不把该示例当作未来正文最坏界限。旧runner每阶段一次且会更改ModelSpec资源，不能原样用于新冻结策略。真实新增请求0、token0；不为取得局部结果消耗剩余额度或改旧试验。

下一项：本轮真实完整纠错评测预算/新协议先保留待决定，不自行突破100000上限，不重启BATCH3–11或随机重抽；继续正常Intake已知失败恢复的独立离线工作，先实体/接口/状态定义并复用同一持久尝试协议，避免复制第二个无界重试器。字段级诊断目前只有类别/代码，Intake自动纠错尚未实现。当前实现与证据快照B05-FILES、详细记录B05-DESIGN/B05-FLOW-RESULTS，现行具体契约docs/contracts/planning-proposal-recovery.md。

### 2026-12-03此前恢复及纠错开发阶段（历史，当前以首区为准）

2026-12-03 有界规划纠错实现中：planning-jobs v5/规划提案恢复v1、ProposalAttempt持久记录、显式none/one_correction、advance入口与两SDK/工作台已接通。原单次/旧Job保持，最多两次模型派发；已知非法响应可纠正，未知/截断/停止/结算或授权失败不重发，响应保存后可跨进程重验，Plan/Job/Attempt同事务发布。完整HTTP→实际CSV→原检查交付通过；先15专项39.81秒，后82规划关联78.61秒及61消费者/故障关联95.30秒（有重叠）。后补旧严格客户端检查复现默认none字段泄入JSON，已改默认none请求/响应省略；当前最终定向会话20908仍在运行，不能把前82/61归给此最终源码。真实72654/100000未变，零供应商调用，无全仓。下一先取得20908终态并补必要边界/最新快照，不能重复启动同一测试或直接运行旧真实脚本。

以下为此前已完成/设计基线，当前以上段为准：

接续补充（2026-12-03）：下一项有界纠错已完成实施前契约草案docs/contracts/planning-proposal-recovery.md v0；尚未实现，原单次请求/旧Job不变。已先分离planner.py内部收到响应后的接纳入口，保证后续恢复可复验而不重调模型；66关联通过47.26秒。下一步先对草案状态/幂等窗口做实现审查，完成ProposalAttempt唯一类型与请求兼容，再开发有界控制器/中断验证，不能直接加循环或重跑旧真实脚本。草案详B05-DESIGN，当前无在途测试/真实调用。

2026-12-03当前：Terminal旧规划对账已接续并完成，planning-jobs v4保留原Plan/单次调用；JSON类型或归属/内容矛盾拒绝。修复周期已接通已领取Job的零模型对账，原失败产物经原计划恢复→实际执行→原判据复验通过，无第二模型/新轮次/替人接受；repair-cycles v4。最终恢复关联67 passed/229.36秒，另规划关联92 passed/41.06秒（重叠不累加）；均.venv312/CPython3.12.14。文档注册检查PASS，M1及独立审核未验收。无在途测试/供应商调用；真实72654/100000、历史98261不变，无全仓/部署/提交，DEV-ROOT1.11/EXEC-ORDER1.1。下一B05为已知无效提案的有界纠错闭环：先核对保留失败证据、可诊断字段与持久尝试/派发窗口，不能靠新Job随机重抽求通过；未知外部调用仍不重发，混币种暂缓、B04环境限制不变。

以下为本日此前接续基线，最新选择以上段为准：

2026-12-03 Terminal接续：已保留昨天planning-jobs v4旧窗口实现与测试，补齐内部reconcile_job、事务重放和当前租户校验。已提交计划/请求/真实记录全部一致才恢复原Job，缺证据保持running，矛盾拒绝。发现Python相等把true与1混同，3反例复现后改保留JSON类型比较，并核对plans表归属列。最终92关联通过41.06秒（CPython3.12.14/.venv312）；原3.13历史结果不追认为新环境。真实token仍72654/100000，无调用在途；M1未验收、未独立复核、无全仓/部署/提交。下一核对修复周期消费者是否能消费已恢复Job，避免主控制器仍卡旧窗口。DEV-ROOT1.11/EXEC-ORDER1.1不变。

以下“最新恢复增量”是此前原子发布基线，由上段接续状态更新：

最新恢复增量：规划Plan/Job/事件/幂等原子发布已实现，提交后真实子进程退出可查同计划且无第二模型调用；事务内故障整体回滚。最终29关联通过68.88秒，planning-jobs v3；旧历史窗口自动对账及提案纠错循环仍未实现。无在途/真实token新增，预算及DEV-ROOT1.11/EXEC-ORDER1.1不变。详B05-FLOW-RESULTS末尾。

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


### 上一窗口接续状态

用户已于2026-12-02要求恢复开发；以下“窗口暂停”是上次接续基线，暂停已由本次继续指令解除。当前先补B02/B05公开产品入口正常纵向证据，沿原20k真实额度不追加，先只做离线临时场景；开工见B05-DESIGN新增恢复记录。

2026-12-02窗口暂停：用户要求因token窗口停止并总结；没有在途测试或真实模型调用。核心目标、架构及拆分已核对，无重大方向偏差，具体方法边界见[顶层核对](M1/ALIGNMENT.md)。

- 已完成：B01旧证据失效修复、B03程序计算/独立核对、B05业务口径等待；本轮补明确截断拒绝、实际消费保留、两执行器零工具派发与相同持久问题、UI原因展示。最终相关集79/44/58项通过，集合有重叠不累加；另2项HTTP资源加载通过。
- 当前目标状态：原12项READINESS仍5控制通过/7未执行；真实语义样本仍unknown，M1未验收、独立审核未做。没有本轮全仓，历史1186为B03前。
- 真实额度：MiniMax-M2.7-highspeed原入口实测可用，本地已有Token Plan Key；累计13646/20000（余6354），本轮零追加。不得换窗口新开20k/清账，真实复验仍需具体共享额度安排。
- 接续起点：先AGENTS→DEVELOPMENT→现行源版本→EXEC-ORDER→本记录和[最新结果与接续](M1/B05-RESULTS.md)，核对实际差异与B05-FILES。继续B05正常产品委托闭环及引用/完整响应问题；B04受限执行/视觉环境方案待审，仅用MAEF release、不改Harness。I08/I10等后续增强不推进。
- 当前权威：DEV-ROOT1.10/EXEC-ORDER1.0，TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2；业务单次结构化响应契约v2。HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，所有已有差异未提交、未部署并保留。

### 更早历史记录

最新真实评测（2026-12-02，DEV-ROOT1.10/EXEC-ORDER1.0）：按用户要求实测MiniMax-M2.7-highspeed，本地Token Plan入口可用且返回同名，无需再提供Key/更换模型。首轮与已知失败复验共13646/20000 token（9416输入+4230输出、8次含探测），同Task/账本、无未知在途、无隐藏重试。响应分离已实测生效；Intake截断、评审引用不合约仍unknown，M1未验收。已做最小结构化接缝/授权保留/编号与来源提示补强，最终65关联通过；追加来源补强未真实复验。剩余6354不够7500保守预留，本批停止真实调用，不新开20k。B04环境仍缺，不改Harness、不跑全仓。详[真实证据](M1/B05-RESULTS.md)。此前等待模型选择/预算未授权为历史状态，不覆盖本段。

最新20k授权：用户已批准首轮输入+输出累计20,000 token。本地已有Token Plan格式凭据，不再索取Key。官方明确M2.7 Highspeed已下线且套餐旧名路由M3.1 Flash，已请用户决定是否按实际模型继续；答复前零真实请求、不擅自换模型。当前不是预算未批准；[评测开工/门槛](M1/B05-DESIGN.md)。

最新用户补充：MAEF发行说明已完整提供，不再重复索取；现有隔离/视觉缺口是已知能力边界。真实评测已指定MiniMax M2.7 Highspeed，金额上限1元，采用Token Plan，累计token限额待明确；尚未发起真实请求，普通m27不冒充Highspeed。详[补充记录](M1/B05-RESULTS.md)。以下较早“模型预算均未授权”按本更新区分，不扩大实际执行权限。

当前进度（2026-12-02，DEV-ROOT1.10/EXEC-ORDER1.0）：B05/DATA-03控制阻断已修复，混币种/同单金额冲突持久为业务问题，三执行器均暂停，监督不重试、补权不能代替口径回答；明确修订后新运行可独立验证交付。最终53项关联通过，原12案例现5 passed/0 failed/7 not_run，M1仍未验收、真实理解/质量/费用/监督效果未测、独立审核未发生。未跑全仓，历史1186只覆盖B03前。下一步仍是B04受限实际执行/视觉环境与B05真实模型预算/评审待决，不扩建后续增强、不改Harness。详[本轮证据](M1/B05-RESULTS.md)。

下列按阶段保留历史记录；其中旧“当前/下一步”和4/8等计数不覆盖本段与现行CLOSURE、READINESS。

MAEF当前进度（2026-12-02，DEV-ROOT1.10/EXEC-ORDER1.0）：One Agent已接入release公开bin查询，拒绝开发仓/包内cli.js；实际隔离探测退出码[0,1,1,3,3]且发行物文件未变。127项关联、72项旧门户/材料、最终35项专项通过（有重叠、不累加）。执行/续跑/取消未开放，OS隔离与视觉等业务验收缺口保留，原12案例仍4通过/8未执行，M1未验收。详[本轮证据](M1/B04-RESULTS.md)。不改Harness、不跑全仓、不启用生产配置或真实轮次。

当前开发结果（2026-12-02，DEV-ROOT1.9/EXEC-ORDER1.0）：B03有界销售CSV计算及独立源核对已实现，原DATA-01/02实际程序场景通过；原12项报告更新为4 passed/0 failed/8 not_run，M1未验收。历史2/10及1186全仓是B03前记录，不覆盖本增量。当前未到全仓检查点，仅做有关联依据的局部/集成验证；详M1/B03-RESULTS.md。后续B04尚缺受限执行接入（未配置MAEF CLI，PATH未发现Docker/Podman），B05真实质量/监督效果待明确预算和评审；不展开后续增强。

现行验证决定（2026-12-02）：DEV-ROOT1.9/EXEC-ORDER1.0。用户明确要求全仓以核心目标/研发计划定义的最小业务闭环稳定、重大变更或下一轮整体完整性依赖为前提；替代历史1.8“稳定小批次/高风险即可提前全仓”的宽条件。当前M1尚未形成已验证的稳定业务闭环，B03/B04推进先做局部/关联及纵向验证，不默认启动全仓。具体三问与证据要求唯一见DEVELOPMENT第5.1节。

验证规则更新（2026-12-02）：现行DEV-ROOT1.8/EXEC-ORDER1.0。实际审查发现部分全仓启动后继续产品变更，按第5.1节改为局部/关联及时验证、稳定批次一次最终全仓；前后核对运行输入，同仓库在途不重复启动。历史1.7接续记录保留；优先级不变。审查见M1/REGRESSION-AUDIT.md。

工作台目标核对（2026-12-02）：已读取本聊天持续目标。其总目标仍为按认可方案推进未完成开发包，与核心目标兼容；但显示status=paused，文字尚未体现当前M1阻断项优先。用户本轮已要求继续，本轮任务可继续；该指令没有使工具返回的工作台状态变为active。现有目标工具不支持恢复运行或改写已有目标正文，因此没有伪称已同步，也未重建/完成原目标。当前实施仍以DEV-ROOT1.7→EXEC-ORDER1.0为准。B01修复与1186项完整离线回归有持久结果，B02仅2个控制通过/10项未执行，M1/M2及真实效果/独立审核未验收；下一当前阻断为B03数据程序处理及独立验证，不推进后续增强。

接续核对更新（2026-12-02）：现行DEV-ROOT1.7、EXEC-ORDER1.0；1.7新增第2.6节通用“调整自动同步”责任及完成条件，执行顺序本身未变。后续变化由执行Agent主动同步，接手按第7节比较上次记录与现行版本并记录任务影响；下一任务仍按EXEC-ORDER选择。历史开工版本保留。

更新：2026-12-02。用户已认可M1优先纠偏并授权实施；当前按[M1闭环清单](M1/CLOSURE.md)推进，不继续横向扩建。全部已有改动保留，未提交/部署/付费真实模型评测。

本轮修改前完整离线基线1177 passed（411.55秒，exit0），不是M1通过。本轮首个P0已实施：确定性及混合方法的显式核验绑定当前全部产物/控制证据，旧历史不覆盖新材料；52关联通过。原12案例报告已运行，2个控制通过、10个not_run，M1仍未验收；[本轮证据](M1/RESULTS.md)。B03前完整回归1186 passed（505.12秒，exit0），结果写oneagent-m1-closure-full-20261202.result.json及.log。实现、自测、真实效果和独立审核分别记录。I10知识闭环、I03租户共享费用改造仍仅设计，已列后续增强；不会因有设计文档自行继续。

最新顺序与逐项退出条件以M1/CLOSURE为准；原12案例和目标/架构/验收不删减。真实模型预算未确认不执行；该效果证据缺口保留，其他已授权离线闭环照常推进。

已修复的优先风险：普通文件能力及Verifier共享控制路径保护，禁止读取私有控制数据/已知凭证、修改活安装目录，并拒绝链接别名绕过，见[I03控制路径记录](I03/CONTROL-PATHS.md)。Task模型并发费用预留现已实现及自测，见[I03预算证据](I03/BUDGET-RESULTS.md)，仍不是OS隔离或供应商账单担保；任意Shell/外部MCP、宿主路径竞态、租户滚动窗口原子计费和未知账单对账尚未解决。当前未部署、未观察到实际数据篡改。

| 开发包 | 已实现和证据 | 未完成 |
|---|---|---|
| I00 | 文档检查器、契约索引、三类12项评测协议与5个实际控制场景适配；[记录](I00/HANDOVER.md) | 真实效果基线、完整替代关系自动检查 |
| I01 | Task/Revision/Run事务与事件、隔离库、快照及租户备份；schema11解释会话/尝试及隔离升级/快照/全仓通过 | 更完整领域约束随后续实体深化 |
| I02 | 显式委托/草案/项目绑定及事实保真；Session/Attempt、单次派发/跨澄清预算、API/两SDK/工作台、正常浏览器链路、schema10→11兼容及全仓已验证 | 自动lookup、语义方法与原需求对应质量、真实理解效果、失败/多设备UI |
| I03 | 租约/停止/Action、精确预授权网关、单动作worker/LegacyExecutor、执行配置/文件保护；模型结算保护；新增Task模型费用/token跨进程预留/实际结算、子图父Task记账、内置无隐藏重试；[最新证据](I03/BUDGET-RESULTS.md) | 未知效果/账单对账、租户窗口原子计费、逐预留工作台、更多能力与外部隔离 |
| I04 | 版本绑定预定检查/Delivery/Acceptance/API/SDK/UI、自动核验；新增有界CSV程序计算/独立重算和源证据，见[M1数据证据](M1/B03-RESULTS.md)；新增明确SemanticReview、实际输入/来源/引文/逐项覆盖、持久有界Job、跨Run材料复用、版本核验与历史依据；[最新证据](I04/SEMANTIC-REVIEW-RESULTS.md) | 代码行为/联网事实验证、真实语义质量、失败/多设备UI、三类目标评测 |
| I05 | 能力目录/schema、输入绑定/方案、幂等规划作业及取消/API/SDK/工作台、串行/条件派发；新增真实失败证据/原因假设/策略变化的修复提案及领域校验；[最新证据](I06/REPAIR-PLANNING-RESULTS.md) | 真实方案效果、Job崩溃结果对账、资源约束、更多执行能力及完整重规划 |
| I06 | 持久步骤/问题、plan-v1恢复、有界监督/worker；原生文件持久修复周期/跨进程推进/API/SDK/UI；冲突分类、人工补权接续；新增同Run新复验证据到达后接续原周期，专项6项及完整1129均已通过；[设计](I06/VERIFICATION-RESUME-DESIGN.md) | 外部未知效果对账/补偿、legacy/官方恢复、更多能力与常驻运行验证 |
| I07 | 固定langchain1.5.2官方create_agent循环，复用原授权/预算/Action，HTTP/SDK显式版本选择、同任务实际产物与故障对照；[接续](I07/HANDOVER.md) | 默认迁移、官方Run安全自动恢复、专业能力/计划步骤接入、真实模型收益对照 |
| I08–I10 | I09最小任务事实供给已接Planner/两执行器/UI；新增版本绑定文本分段工具、typed能力/计划消费与两执行器接入，57关联及22保护通过；后补Task局部/租户长期约束隔离、旧工作账本排除，113关联通过；[I09证据](I09/RESULTS.md) | 有效并行、完整来源外置/检索及摘要保真、知识发布撤回；I09真实质量未评测 |

M1/M2均未验收；接下来的开发只按M1/CLOSURE的当前阻断证据推进。自动评审及I09先前实现保留，当前不因其余模块未完成就自动扩建。目标效果/独立复核分别补齐，真实模型预算未确认不运行。

工作区所有差异未提交未部署，原B1a-01候选及后续新增全部保留。执行者接手先核对实际HEAD、工作区、现行规约版本与相应包证据；历史记录的“下一步”不覆盖本文件的较新事实。独立复核未执行。

I04轮转和I09片段读取完整基线1172 passed（493.59秒，exit0），记录写C:/Users/<user>/Documents/Codex/oneagent-context-full-20261202.result.json及.log。随后修复Task资料被legacy提升为长期规则/注入旧任务账本的实际风险，113关联通过；该补强最终全仓1177 passed（411.55秒，exit0），结果已确认并写oneagent-scope-full-20261202.result.json及.log。I10知识候选/试用/验证/发布撤回已有开工设计，仍仅设计；精确实体/API和产品代码尚未建立，不能称知识成长闭环已实现。

### 本轮覆盖前的接续状态（历史）

第三批已结束：本轮实耗14028、历史39635、无未知；真实正常Intake已通过，Planner参数绑定不合法而未执行，DATA-03仍unknown，反例failed。本轮限额按授权已升40k。Planner模型视图补真实能力字段约束，planning v5、53关联通过；现在准备受影响正常样本的新代码基线B05-LIVE-BATCH4，沿同本轮聚合账本，不重复DATA/反例、不重启旧Job。

最新授权更新：用户批准本轮新增20k，必要时可自主增至100k总上限。按B05-BATCH3-PROTOCOL冻结第三基线；历史25607保留，当前准备阶段未新增消费。以下旧“额度待安排”由本授权替代；目标/顺序/权限边界不变。

2026-12-02已按用户指令恢复，DEV-ROOT1.10/EXEC-ORDER1.0及其余顶层源修订未变。当前仍B02/B05最小委托闭环，既有改动保留未提交/部署。

- 授权/真实用量：原额度实际15,341保留。用户批准新增20,000后，第二批7,772+新代码差分2,494=10,266，新增剩余9,734，历史合计25,607；所有实际用量已知、无在途。原未用4,659不再次加入。
- 真实结果：第二批RESEARCH-01自造ID被拒绝；DATA-03提出币种决定，但另含high-impact lookup违规而整体unknown；RESEARCH-03真实Review及Delivery有效failed。身份修复后差分RESEARCH-01已不输出ID，却拆6条判据只给1项检查，仍unknown；旧失败不重写、不重启旧Job。
- 当前实现：Intake模型视图从唯一schema投影，判据statement和check逐项配对，服务器拆回原DTO并赋criterion-N。全方法/全null分别保留已知/未知；部分方法、冲突双轨、未知字段、显式机械ID拒绝。旧公开格式兼容；intake v3、structured-model-output v4、semantic-review v4，schema11/API形状不变。
- 最终工程验证：75项关联通过，24.15秒；完整两类HTTP/SDK正常链路已改用新配对输出并验证实际产物/独立核验/接受及新进程重读。协议测试补逐例临时AP_HOME，先前共享目录模拟用量累积造成的1失败已定位；不清既有账本、不计入真实预算。
- 当前真实评测门槛：B05-LIVE-PAIR-PREFLIGHT纯本地测量正文7972字节+512+输出2500=10984，大于剩余9734，零真实请求。最终配对版本未真实验证，不擅减预留/改评分来继续；如继续需明确后续额度与新的固定基线安排。DATA-03 high-impact lookup仍未解决，不通过修改响应追认。
- 重启后新增：已补Gap唯一类型的字段条件schema，原48组组合中23组与运行时不一致，修复后94项关联通过（10.77秒）；原审批validator不变。intake v4，生成定义消费者自动继承，不修改旧真实失败，不把DATA-03语义效果记为通过。
- 实际范围澄清：已批准MiniMax额度用于One Agent真实模型评测，先前未经过MAEF；Codex写代码不消耗此额度。当前未追加真实请求，余9734不变。最新schema改变payload，先前预留10984仅历史测量，若安排新真实基线须重新测量、冻结并遵守原总账。

- 整体：READINESS仍5离线控制/7未执行；M1未验收、人工接受/独立审核未发生。B04隔离/视觉方案仍待决定；MAEF只用release命令、不改Harness。不启动全仓或I08/I10；全部既有改动保留未提交/部署。

结果：[B05完整链路与真实结果](M1/B05-FLOW-RESULTS.md)；原目标：[ALIGNMENT](M1/ALIGNMENT.md)。以下历史“当前/预算/下一步”不覆盖本区。


### 本次覆盖前的状态（历史）

最新执行调整：2026-12-02用户明确暂缓混币种场景。现行DEV-ROOT1.11/EXEC-ORDER1.1，DATA-03混币种不再作为当前阻断或模型评测项；原门禁与历史结果保留，不标验收通过。下一项继续正常研究委托规划与交付。

BATCH7已结束、无在途：本轮累计47,957，历史73,564，额度因保守预留提高至60k/最终100k。正常Intake通过，Planner的purpose为裸字符串而非InputBinding而unknown；混币种needs_decision仅保留历史，反例真实failed。方法能力说明增量101关联通过19.63秒；方法未知不自动改为通过。无全仓/部署/独立人工审核，M1未验收。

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

