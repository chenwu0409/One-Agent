# I13 交付记录（读数）

> 契约：`docs/contracts/workbench-multi-identity.md` **v50 第四十九节**（四条裁决）
> 与 **v51 第五十节**（两个工作目录合并成一套，2026-12-17 晚追加轮）。
> 开工记录见同目录 `DESIGN.md`，交接见同目录 `HANDOVER.md`。

## 1. 改了什么

| 裁决 | 落点 |
| --- | --- |
| ①默认派子 Agent | 新增 `src/apcore/delegation_policy.py`（`detect()`／`note()`；三档 auto／off／on）；`memory/assemble.py` 的 `build_payload` 新增 `delegation_note` 参数并**缺省自动补默认口径**；`runtime_ctx.py` 登记（thread 作用域＋ContextVar 两套）；`graph.py` 检测并登记；`tools.py::_delegate_task` 在 `off` 时**拒绝委派** |
| ②没绑目录不卡住 | `workbench/artifacts.py` 新增 `WorkspaceState`／`workspace_state()`（落点＋告知文案），`workspace_root()` 对"目录不在盘上"**回落默认目录**；新增 `migrate_default_workspace()`（复制、不覆盖同名、源目录保留）；`service.py` 不再抛错、不再 403、`RunResponse.workspace_note`；`tasks/intake_lookup.py` 无 bound_root 时返回 None（不挡路）＋会话 `lookup_note`；`tasks/{continuation,repair,supervision}.py`、`workbench/auto_push.py` 改用新口径；迁移入口 `projects.bind_project_folder`＋`POST /v1/projects/{id}/folder`＋`POST /v3/workbench/projects/{id}/folder`；桌面端项目页有告知条与"绑定并迁过去"按钮、会话面板有告知条 |
| ③文件缺失按责任分流 | 新增 `src/apcore/file_origin.py`（`extract_paths()`／`looks_human_specified()`）与 `src/apcore/file_repair.py`（`candidates()`／`auto_fix()`，**有歧义不猜**）；`graph.py` 登记人点名路径；`tools.py` 的 `read_file`／`read_file_chunk` 按责任分流（人点名→交人；自己挑→唯一候选时自动改用并说明；有歧义列候选） |
| ④报错原样透出 | `modelcall.py` 失败详情前置「服务商/模型原始报错：<原文>」；`graph.py::_stop_patch` 的 `stop_note` 改为原文（不再置空），分类只作附加信息 |

## 2. 读数

- 新回归 `tests/test_owner_decisions_2026_12_17.py`：**18 项全过**（默认派／说不派／说要派／
  口径进系统层／不挡路／告知／可迁移／同名不覆盖／人点名交人／自己挑自动修／有歧义不猜／
  原文透出／停下的话带原文）。
- 改写回归 `tests/test_workspace_resolution.py`：**按新口径重写 5 项**（目录没了落默认目录并告知／
  对话那条路照常推进／材料调取不挡路／续跑用默认目录／自动推进不再拿"目录"当理由）；
  连 `tests/test_workbench_auto_push.py` 合跑 **31 项全过**。
- 改写回归 `tests/test_workbench_projects.py::test_unbound_project_works_in_the_default_directory`
  （旧用例断言"未绑目录项目被 403 拒绝"，按裁决二改写）。
- 前端 `npm --prefix desktop/ui run typecheck`：**通过**。
- 全仓回归 `pytest tests -q`：**2411 passed、8 failed、5 errors**（22 分 07 秒）；
  失败的 8 项与 5 个错误**全部是改动前就有的既有失败**（两组"进程中途退出"恢复用例的子进程
  `PYTHONPATH` 只给 `src`、拿不到 `site-packages`；MCP 演示服务器起不来），**本轮没有新增失败**。
  上一轮读数里的 10 项失败中，有 2 项是本轮改动暴露的**真问题**，已当场修掉（复跑后从失败里消失、
  变成通过的那 2 项）：①离线 OpenAPI 快照过期（新增了接口与字段）→ 已重导出（44 条路径）；
  ②"未绑目录项目被 403 拒绝"的旧回归与新口径冲突 → 已按新口径改写。
- `scripts/check_development_docs.py`：**PASS**；`tests/test_development_docs.py`：**PASS**。

## 3. 未做（如实记）

- **未部署、未推送**；本轮只做本地代码与文档改动。
- **所有者尚未亲自在界面上复测**这四条（阶段一／阶段二同样没有）。
- **真实客户数据联调与人类第三方独立审核至今未发生**。
- **付费真实模型评测**由所有者统一跑，本轮不跑。
- **阶段三评测集（I00）当时仍卡所有者四条裁决**（**所有者 2026-12-22 已全部拍板**，见
  [价值主线与优先级纠偏记录](../../../plans/2026-12-22-One-Agent价值主线与优先级纠偏.md) 第 5.3 节）；
  **角色级 Agent 拆分**本轮不夹带。

## 4. 追加轮（2026-12-17 晚）：两个工作目录合并成一套

**触发**：所有者原话「**One Agent 有 2 个工作目录，我希望合并在一起，不要再分开，
避免时间太久合并成本提高**」。契约：`docs/contracts/workbench-multi-identity.md` **v51 第五十节**。

### 4.1 改了什么

| 事项 | 落点 |
| --- | --- |
| 单一目录口径 | `workbench/artifacts.py` 的 `workspace_state()`：**登记了就用它**；没登记用默认位置 `文档/One Agent/<项目名>`（这个位置**就是**它的工作目录）；**登记的目录不在盘上了，在原位重建**（不另开一处） |
| 重建要被如实告知 | `artifacts.py` 的 `_REBUILT` 重建记录（目录刚被重建好时，事后再看仍是"一切正常"，主人就不知道刚被删过）＋`service.py` 的 `_workspace_of()`（目录与告知**同一次算出**） |
| 换位置＝搬家 | `artifacts.py` 的 `move_workspace()`（逐项 `shutil.move`，同名不覆盖并如实报"跳过"，源目录搬空后删除）；`projects.py` 的 `bind_project_folder()` 返回 `(项目, 搬过去的清单, 跳过的同名清单)`；旧函数 `migrate_default_workspace()`（复制式）**已删除** |
| 对外契约 | `contract.py`：`ProjectBindFolderRequest.migrate` 默认 `True`、`ProjectFolderBoundView` 加 `skipped`；`workbench/project_api.py`：`BindProjectFolder.migrate` 默认 `True`、结果加 `skipped`、`WorkbenchProject` 加 `workspace_path` |
| 任务侧跟随同一口径 | `workbench/auto_push.py`、`tasks/{continuation,repair,supervision,intake_lookup}.py` |
| 桌面端 | `desktop/ui/src/pages/projects.tsx`：项目首页改成「**工作目录**」面板（显示那唯一一个目录 ＋「搬到这个目录」按钮）；`desktop/ui/src/store/workbench.ts` 加 `workspace_path` |

### 4.2 读数

- 改写回归 `tests/test_owner_decisions_2026_12_17.py`：新增「**一个项目只有一个工作目录**」
  （目录没了在原位重建）与「**两套说法作废**」两例；迁移用例改为**搬家**
  （原位置不留副本、源目录被删掉）；合跑 `tests/test_workspace_resolution.py`、
  `tests/test_workbench_projects.py`、`tests/test_workbench_auto_push.py`、`tests/test_projects.py`
  **85 项全过**。
- 前端 `npm --prefix desktop/ui run typecheck`：**通过**；`run build`（vite build）：**通过**。
- 离线 OpenAPI 快照重导出：**44 条路径**（`scripts/export_workbench_openapi.py`）。
- `scripts/check_development_docs.py`：**PASS**；`tests/test_development_docs.py`：**9 passed**。
- 全仓回归 `pytest tests -q`：**见下方第 4.3 节的读数**。

### 4.3 全仓回归读数

见本文件第 2 节同一次运行的对照（基线：2411 passed、8 failed、5 errors）。

### 4.4 未做（如实记）

- **历史项目在 `文档/One Agent/` 下已有的目录尚未人工归并**——本轮只保证**往后不再产生第二份**，
  哪一份为准需要人定。
- **未部署、未推送**。
- 所有者尚未亲自在界面上复测本轮口径。

## 5. 追加轮二：裁决一改写（派不派由 Agent 自判）＋ 修复合并轮的回归

**触发**：所有者 2026-12-17 晚的两条——
①「我不认为开子 Agent 是要给到用户来决定的，而是 Agent 自己来决定，
有之前我们探讨过的几个触发条件」；
②「关于马拉松话题的这个问题，究其原因是因为什么才导致这个结果的呢……
如何和 LLM 协作，你可以借鉴一下，以此来优化 One Agent」。
契约：`docs/contracts/workbench-multi-identity.md` **v52 第五十一节、第五十二节**
（第四十九节第 49.1 节与第十五节第 15.1／15.7 节点名改写）。

### 5.1 那天为什么没答出来（查证结论）

用**运行记录**查的，不是推断：

| 观测项 | 读数 |
| --- | --- |
| 子 Agent 参与 | **0 次委派**（trace 里没有一条委派事件；工具集里也没有委派入口） |
| 模型调用 | 51 次，**全是同一个模型**（m27） |
| 工具调用 | 103 次：web_search 27／http_fetch 36／read_fetched 29／weather_forecast 11 |
| 其中**返回内容与之前完全相同**的 | **51 次**（18 组重复：同一份必应结果 11 次、同一份天气 9 次、同一类 DNS 失败 3 次） |
| 收尾 | **没有交付答案**：14:08:45 界面超时（后台连续 27 次 `TimeoutError`），14:09:35 仍在读网页 |
| 原因一（结构性） | 对话那一轮用的只读联网工具集**里没有委派入口**——"该派就派"这条口径在对话轮里执行不了 |
| 原因二（实现回归） | 上一轮把工作目录口径改成三个返回值，调用处还按位置取 → 后台线程抛 `IndexError` 死掉 → 这一轮永远停在「进行中」 |

### 5.2 改了什么

| 事项 | 落点 |
| --- | --- |
| 委派口径改写为「**由 Agent 自己按触发条件判断**」 | `src/apcore/delegation_policy.py`（`note()`：写明该派／不该派的触发条件、"这不是一个交给用户的开关"、"服从用户的要求"） |
| **对话这一轮也要有委派入口** | `src/apcore/tools.py`（`TOOL_SETS[readonly_network]` 纳入 `delegate_task`；Plan 模式仍不委派） |
| 后台线程异常护栏（出错就落终态） | `src/apcore/service.py`（工作目录按三元组解包后直接传目录本身；线程入口加护栏，任何错都记成"执行失败"并回到同一租户作用域） |
| 对外保证 | 契约 v52 第五十二节：这一轮不会永远停在「进行中」 |

### 5.3 读数

- 新回归 `tests/test_service_background_failure.py`：**1 项全过**
  （后台线程出错 → 这一轮落到终态"执行失败"＋原文；撤掉护栏时该用例**失败**，
  证明它真的能挡住这次回归）。
- 改写回归 `tests/test_owner_decisions_2026_12_17.py`：裁决一的断言按新口径改写
  （"Agent 自己按触发条件判断"、"用户的话是服从不是决定权"、"对话这一轮也有委派入口"）；
  `tests/test_workbench_tool_autonomy.py`：只读联网工具集现在**有**委派入口
  （但仍没有写文件与跑命令）；`tests/test_workbench_conversation_mode.py`：Plan 模式**仍无**委派入口。
- 定向合跑（上述三份＋`tests/test_subagents.py`＋`tests/test_subagent_role_catalog.py`）：**61 项全过**。
- 全仓回归 `pytest tests -q`：**见第 5.4 节的读数**。
- `scripts/check_development_docs.py` 与 `tests/test_development_docs.py`：**见第 5.4 节**。

### 5.4 全仓回归读数

- **命令**：`pytest tests -q`（输入：HEAD `dfede1e` ＋本轮未提交改动
  ＝`src/apcore/service.py`、`src/apcore/delegation_policy.py`、`src/apcore/tools.py`、
  `src/apcore/graph.py`、`src/apcore/memory/assemble.py`、`src/apcore/runtime_ctx.py`、
  `tests/test_owner_decisions_2026_12_17.py`、`tests/test_workbench_tool_autonomy.py`、
  新增 `tests/test_service_background_failure.py`；文档改动在回归之后补记，
  只影响文档检查器，已单独复跑）。
- **结果**：**2416 passed、8 failed、5 errors**（17 分 31 秒）。
- **那 8 项失败与 5 个错误是改动前就有的既有失败**（两组"进程中途退出"恢复用例的子进程
  `PYTHONPATH` 只给 `src`、拿不到 `site-packages`；MCP 演示服务器起不来），
  与基线（2411 passed、8 failed、5 errors）**逐项相同**，**本轮没有新增失败**。
- **之前会挂死的那一条现在通过**：`tests/test_sdk.py::test_local_client_runs_and_waits` PASSED
  （此前在这一步挂住 > 300 秒，界面与 SDK 一直等到超时）。
- `scripts/check_development_docs.py`：**PASS**；`tests/test_development_docs.py`：**9 passed**
  （在文档补记之后复跑）。

### 5.5 未做（如实记）

- **子 Agent 后台并行**（OpenCode 那种"全新上下文、始终后台跑、父 Agent 接着做"）本轮**未做**：
  现行委派是**同步**的（父 Agent 等子 Agent 跑完才继续）。
- **同一次复盘列出的其余优化项未动**（等所有者圈定范围）：搜索多源与故障转移、
  "结果没变化"的重复调用熔断、收尾保底（撤工具强制给文字结论）、
  压缩改用模型摘要并保留原文、系统层注入当天日期、超时后回填后台结果。
  ↑ **这段已被第 6 节取代**（所有者当晚圈定范围并要求「按照 OpenCode 的来改」，
  上述优化项已在本轮实现；「超时后回填后台结果」**仍未做**，见第 6.5 节）。
- **未部署、未推送**；本轮只做本地代码与文档改动。
- **所有者尚未亲自在界面上复测**本轮口径。

## 6. 追加轮三：按 OpenCode 的做法补齐七件事

**触发**：所有者 2026-12-17 晚的两条——
①「**按照 OpenCode 的来改**」；
②「**这些不应该是 LangChain 内置的基础功能吗？还需要外部代码来修改吗？**」。
契约：`docs/contracts/workbench-multi-identity.md` **v53 第五十三节**。

### 6.1 先答那句「LangChain 内置吗」（有据）

| 问题 | 核实结果 |
| --- | --- |
| 库里有没有现成的件 | **有**：`langchain 1.5.2` 的 `langchain.agents.middleware` 提供 `SummarizationMiddleware`、`ModelCallLimitMiddleware`、`ModelFallbackMiddleware`、`ModelRetryMiddleware`；`langchain.messages.trim_messages` 也可用 |
| 为什么用不上 | **我们的循环是手写的 `StateGraph`（`src/apcore/graph.py`），不走 `create_agent`**——中间件**不会自动生效**；要让它们生效得把整个循环重写成 `create_agent`，那不是"改一处" |
| 库里有没有另外四样 | **没有**：并行工具执行、搜索故障转移、后台子 Agent、日期注入，**LangChain 与 LangGraph 都没有** |
| 结论 | 这七项**仍需自写代码**——本轮就是这么写的 |

### 6.2 改了什么

| 事项 | 落点 |
| --- | --- |
| **搜索多源＋故障转移** | 新增 `src/apcore/search.py`（**唯一出处**）：`source_order()` 按查询语言挑先试的源（中文先 360、外文先必应）；`search()` 逐级换源（360 → 必应 → DDG Lite → 维基百科）；`render()` 如实列出各源原因。`tools.py` 的 `web_search` 改走它 |
| **「结果没变化」熔断** | `graph.py`：`AgentState.tool_signatures` 通道、`_tool_signature()`（工具名＋参数指纹）、`_content_digest()`、`_remember_signature()`（连续相同计数）；`settings.py::repeat_result_threshold()`；`config/budgets.yaml`：`limits.repeat_result_threshold: 2` |
| **收尾保底** | `graph.py::finalize_node`：模型空回复时按事实给一句人话（到线、工具调用次数、已完成的进展还在、主人回一句话可接着做） |
| **只读工具并行** | `graph.py`：`_PARALLEL_SAFE_TOOLS`（读文件／读文档／读图／联网取数／天气／汇总 CSV）、`_is_readonly_tool()`、`_run_tools()`（结果顺序不变）；会改东西的照旧串行。`tools.py::_spill()` 改**临时文件＋原子替换** |
| **系统层注入当天日期** | `memory/assemble.py::_today_line()`（`今天是 YYYY-MM-DD（星期X）`，每轮带、压缩后不丢） |
| **压缩：模型写小结＋按 token 留原文** | `graph.py`：`compress_node` 改两段式（先 `plan_cut()` 算切点 → 再 `_model_summary()` 让模型写小结），**只在切点真的前进时才再花一次模型调用**；`memory/compress.py`：`make_digest(summary_text=)`、`_clean_model_summary()`（剔指针样／条款样行）、`_count_by_tokens()`、`plan_cut()`、`compress(keep_tokens/summary_text/start)`；`settings.py::compact_keep_tokens()`；`config/budgets.yaml`：`limits.compact_keep_tokens: 15000` |
| **子 Agent 后台并行** | `graph.py::tools_node` 改为「**子任务先派到后台线程 → 父 Agent 同一轮里其它动作并行 → 轮末收回执**」；回执 JSON 形状不变，子任务面板照常按回执显示状态 |

### 6.3 读数

- 新回归 `tests/test_opencode_alignment_2026_12_17.py`：**13 项全过**
  （多源与故障转移／全失败时逐个列原因／中文查询先试中文源／同样内容第 3 次被拦下／
  结果变了不拦／阈值配 0 不熔断／只读并行且顺序不变／会改的照旧串行／
  系统层有当天日期／按 token 预算留原文／模型小结进摘要卡且指针样条款样被剔掉／
  太短的小结不要／收尾空回复给一句人话）。
- 改写回归 `tests/test_compress_quality.py`：假压缩器签名跟新参数（`keep_tokens`／
  `summary_text`／`start`）；连 `tests/test_compress_fixes.py`、`tests/test_memory.py`、
  `tests/test_eval.py` 合跑 **59 项全过**；
  `tests/test_subagents.py`＋`tests/test_subagent_role_catalog.py`＋新回归合跑 **44 项全过**。
- **实测读数（本机真联网）**：
  - 中文查询「2026 广州马拉松 时间」→ **先走 360 搜索**，得到
    「2026 广马定档 12 月 20 日」「2026 广州马拉松怎么报名(入口+时间+流程+费用)」
    这类**正面回答**的页面；
  - 外文查询「opencode agent steps limit」→ **先走必应 RSS**，得到 opencode.ai 官网；
  - **实测不可用**（已如实记进回执、不作首选）：搜狗＝人机验证页、Mojeek＝HTTP 403、
    Brave＝HTTP 429、DuckDuckGo Lite＝人机验证页；
  - 对照：只走必应 RSS 时，同一个中文查询给的是"2026年日历""放假安排"这类**泛页面**——
    这就是"按语言挑先试的源"这条口径的由来。
- 全仓回归 `pytest tests -q`：**见第 6.4 节**。

### 6.4 全仓回归读数

- **命令**：`pytest tests -q`（输入：HEAD `268be12` ＋本轮未提交改动
  ＝新增 `src/apcore/search.py`、`tests/test_opencode_alignment_2026_12_17.py`，
  以及 `src/apcore/graph.py`、`src/apcore/tools.py`、`src/apcore/memory/assemble.py`、
  `src/apcore/memory/compress.py`、`src/apcore/settings.py`、`config/budgets.yaml`、
  `tests/test_compress_quality.py` 的改动；文档改动在回归之后补记）。
- **首跑结果**：**2428 passed、9 failed、5 errors**（20 分 19 秒）。
- **多出来的那 1 项失败是本轮改动造成的，已修**：
  `tests/test_constraints.py::test_self_check_does_not_pollute_ledger`——
  `cli.py` 里 doctor 用的压缩替身（`_fake_compress`）签名没跟上 `compress()` 新增的
  `keep_tokens/summary_text/start`，跑 doctor 自检时抛 `TypeError`。
  已把替身签名补齐（并留 `**_ignored` 兜住以后新增的键），
  **复跑 `tests/test_constraints.py`：12 passed**。
  这是**代码漏改**，不是产品行为问题：doctor 自检本来就该跑得通。
- **其余 8 项失败与 5 个错误是改动前就有的既有失败**（两组"进程中途退出"恢复用例的
  子进程 `PYTHONPATH` 只给 `src`、拿不到 `site-packages`；MCP 演示服务器起不来），
  与基线（2411 passed、8 failed、5 errors）**逐项相同**。
- 修完那 1 项后的全仓读数：**并入阶段 1/2 之后的那一次合并回归**（见第 7 节），
  本节不再单独再跑一遍——所有者 2026-12-17 晚的决定是「改后和刚改完的一起回归」。
- `scripts/check_development_docs.py`：**PASS**；`tests/test_development_docs.py`：**9 passed**。

### 6.5 未做（如实记）

- **完整的「子 Agent 后台投递」未做**（派出去后父 Agent **另起一轮**收回执）：
  那需要后台注册表＋新消息注入机制，且要保住子任务面板按回执 JSON 显示状态
  （回执必须留在原 `tool_call_id` 上）。本轮落地的是**同一轮内并行**。
- **「超时后回填后台结果」未做**（第 5.5 节列出的那一项，OpenCode 的超时后回填）。
- **未部署、未推送**；本轮只做本地代码与文档改动。
- **所有者尚未亲自在界面上复测**本轮七项。

## 7. 追加轮四：阶段 0 对照表 ＋ 阶段 1／2 改用 LangChain／LangGraph 原生件

**触发**：所有者 2026-12-17 晚「**按你推荐的路线来走**」
（阶段 0 对照表 → 阶段 1 低风险 → 阶段 2 中风险），
并说「**改后和刚改完的一起回归，可能要到明天了**」。

### 7.1 先更正上一轮的一处说法（点名）

上一轮（6.1 节）说库里的件「**但用不上**」——**不准确**。
我们的循环确实**不走 `create_agent`**（中间件不会自动生效），
但那几件是**普通函数／普通数据类**，**可以在我们自己的循环里直接调**。
本机探针实测（`langchain 1.5.2`／`langchain-core 1.8.5`／`langgraph 1.2.24`）：

- `SummarizationMiddleware.before_model(state, runtime)` → 42 条消息压成 12 条
  （RemoveMessage＋摘要＋保留），**AI 调用与工具结果成对保住**，摘要器被调 1 次；
- `ModelRetryMiddleware.wrap_model_call(request, handler)` → 可直接调；
- `ToolErrorMiddleware` → 必须给 `on_error`（我们给了，措辞不变）；
- `ToolNode.invoke({"messages": [ai]}, runtime=Runtime(...))` → 可用，
  输出 `{"messages": [...]}`，**顺序与 `tool_call_id` 保持**；
- `ToolNode` 不带 `runtime=` 会报 `Missing required config key 'N/A' for 'tools'`。

### 7.2 阶段 0：对照表（`docs/plans/2026-12-17-LangChain原生件采用对照表.md`）

- **采用 4 件**：压缩切点、模型重试、工具异常、只读并行；
- **保留自写 3 件**：调用次数上限（按轮／指令 vs thread／run）、
  人工审批（类别记忆＋自动放行）、**模型回退到另一个模型**（缺产品口径）；
- **库里根本没有的 9 类继续自己写**：搜索多源与故障转移、日期注入、
  子 Agent 后台投递、沙箱授权策略、租户／任务作用域与预算账本、
  证据归档与质量红线、运行状态机、工作目录与文件责任、任务／工作台层；
- **阶段 3（整体换 `create_agent`）建议不做**；
- **重复造轮子的实际量级**：`src/apcore` 共 68,484 行／206 文件，
  真正与库件重复的约 300–500 行（**不到 1%**）——
  采用库件的收益主要是**以后升级不再漂移**。

### 7.3 阶段 1／2 改了什么

- **新增 `src/apcore/native_parts.py`**：调库件的**唯一接缝**
  （切点、重试中间件、工具错误中间件、工具调用请求）——
  以后库升级只有这个文件要跟着改。
- **压缩**：`memory/compress.py` 新增 `plan_cut_preferred()`
  （优先库件、**算不出来回退 `plan_cut`**）；`graph.py::compress_node` 改调它。
  **归档、摘要卡、证据指针、质量红线、掩码语义仍然归我们**（库是替换式，我们是掩码式）。
- **模型重试**：`modelcall.py::call_model` 的重试循环改由
  `ModelRetryMiddleware` 驱动；**判据、次数、退避基数仍 ours**
  （超时／断线不重试；退避仍是"基数 × 2^(第几次)"，与从前一致）。
- **工具异常**：`tool_gate.py::execute_one` 与 `graph.py::_run_tool`
  的异常交给 `ToolErrorMiddleware`；失败措辞的**唯一出处**
  `tool_gate.tool_error_text`（「工具执行失败：{类型}: {原文}」，一字未改）。
- **只读并行**：`graph.py::_run_tools` 的只读那一段交给 `ToolNode`
  （给每个调用配一个只认"调用 id"的内部小工具，真正要跑的东西藏在闭包里，
  **我们的执行逻辑一点没改**）；**写工具照旧串行**。

### 7.4 读数

- **新增回归 `tests/test_langchain_native_parts_2026_12_17.py`：9 项全过**
  （切点由库件算且成对、库件炸了回退、保留区无落单的工具结果、
  归档与摘要卡照旧、超时仍然不重试且过载重试 3 次、工具失败措辞一字不变、
  只读仍然并行且顺序不变且**每个工具的耗时仍然盖在结果上**、
  只读失败仍然算失败、写工具仍然串行）。
- **定向合跑**：v53 七项回归＋压缩四份 **44 项全过**；
  工具／并行／子 Agent／沙箱／预算／token 校准等 **14 份 189 项全过**；
  重试与控制类 **6 份 108 项全过**。
- **全仓回归**：见第 7.5 节（所有者定的"合并后一起跑"那一次）。

### 7.5 全仓回归读数

- **命令**：`pytest tests -q`（输入：HEAD `1894f04` ＋本轮未提交改动
  ＝新增 `src/apcore/native_parts.py`、`tests/test_langchain_native_parts_2026_12_17.py`、
  `docs/plans/2026-12-17-LangChain原生件采用对照表.md`，
  以及 `src/apcore/graph.py`、`src/apcore/memory/compress.py`、`src/apcore/modelcall.py`、
  `src/apcore/tool_gate.py` 的改动；文档改动在回归之后补记）。
- **结果**：**2438 passed、8 failed、5 errors**（18 分 34 秒）。
- **那 8 项失败与 5 个错误与既有基线逐项相同**（两组"进程中途退出"恢复用例的
  子进程 `PYTHONPATH` 只给 `src`、拿不到 `site-packages`；MCP 演示服务器起不来），
  **本轮没有新增失败**。
- **通过数比上一轮多 10 项**：上一轮多出来的那 1 项失败
  （`tests/test_constraints.py::test_self_check_does_not_pollute_ledger`，
  doctor 压缩替身签名漏改，已修）**转为通过**（+1），加上本轮新增回归 9 项（+9）。
- `scripts/check_development_docs.py`：**PASS**；`tests/test_development_docs.py`：**9 passed**
  （在阶段 1／2 改动与文档补记之后复跑）。

### 7.6 未做（如实记）

- **模型回退到另一个模型未做**（库里有 `ModelFallbackMiddleware`，
  但"回退到哪个／是否额外计费／要不要告诉主人"缺产品口径）。
- **调用次数上限与人工审批仍自写**（理由见对照表）。
- **完整的「子 Agent 后台投递」与「超时后回填后台结果」仍未做**（上一轮遗留）。
- **未部署、未推送**；所有者尚未亲自在界面上复测。

## 8. 追加轮五：对齐 OpenCode 模式（子 Agent／编排／工具搜索）

**触发**：所有者 2026-12-18「**我认为 OpenCode 的模式比较好，你可以参考他的来，
包括子 Agent、编排和工具搜索，我是重度 OpenCode 使用者，我认为用户体验比较好。**」

### 8.1 三块的差距与改法（逐条见 `docs/plans/2026-12-18-OpenCode模式对齐方案.md`）

| 块 | 已对上 | 仍有差别 | 本轮做了 |
|---|---|---|---|
| **组织（子 Agent）** | 父 Agent 自判派活、后台线程、深度上限 1、子任务列表可见 | 我们是**轮末一次性收回执**（父被阻塞）、**不能追加指令**、权限是子继承父 | 只出方案，**等拍板** |
| **编排** | 保留量 15000 token、手动压缩、模型自己写小结 | 我们**装不下就不发**、**到点才压（无提前量）**、上限定调用次数而非步数 | 只出方案，**等拍板** |
| **工具搜索** | 多源与自动换源（且比它多一层"按查询语言挑先试的源"） | **没有冷却期**、**模型不能临场编排工具** | **冷却期已落地** |

**明确不照抄的**：付费搜索 provider（我们口径"不用付费源、不要 API key"）、
权限规则表（我们是企业多身份的分层口径）、把主循环整体换成它的中间件栈、
把摘要降级成"另一个 Agent 能接手"就够（我们的证据指针与质量红线更严）。

### 8.2 本轮落地的：搜索源冷却期

- **改了什么**：`src/apcore/search.py` 新增来源冷却——
  限流（HTTP 429）与服务端出错歇 **60 秒**、被挡住（403／人机验证）歇 **15 分钟**、
  其它毛病（网络抖动、页面结构变了）歇 **30 秒**；
  **冷却中的源这一轮直接跳过**（不浪费一次请求），回执写明"冷却中，还有 N 秒"；
  **没命中不算失败**（源没被冷却）；**冷却跨轮共享**（同一台机器上的会话共享，
  与 OpenCode 一致，重启即失效）。
- **主人看得见的变化**：只有一个——**刚被拒的源不再被反复去撞**。
  搜索顺序、返回内容、回执形状、"全失败逐个列原因"都没变。

### 8.3 读数

- **新增回归 `tests/test_search_cooldown_2026_12_18.py`：5 项全过**
  （限流后下一轮跳过、人机验证歇更久、没命中不冷却、全冷却说清各源冷却到什么时候、
  冷却到期照常用）。
- **与上一轮回归合跑**：18 项全过（`test_search_cooldown_2026_12_18.py` ＋
  `test_opencode_alignment_2026_12_17.py`）。
- **全仓回归**：按所有者 2026-12-17 的口径「**改后和刚改完的一起回归**」，
  与下一块（子 Agent）落地后**合并跑一次**。
- `scripts/check_development_docs.py`：**PASS**；`tests/test_development_docs.py`：**9 passed**。

### 8.4 未做（如实记）

- **子 Agent 后台回报／超时回填／可追加指令**：只出方案，**等所有者拍板**。
- **超窗先压一次再发、背景压缩、buffer 比例**：只出方案，**等所有者拍板**。
- **受限工具编排（批量取数）与 Code Mode 等价物**：只出方案，**等拍板走哪一步**。
- **付费搜索 provider**：不接（现行口径不用付费源、不要 API key）。
- **未部署、未推送**；所有者尚未亲自在界面上复测。

## 9. 组织块定向验证（2026-12-18）

基线 5ba4c40。现行 DEV-ROOT 1.135、EXEC-ORDER 1.19、OC-ALIGN 0.1、OC-ALIGN-HANDOVER 0.1、工作台与多身份 v54。G02／G05／G08，W09／W13，I13。

| 变更 | 契约与实现 | 证据 |
|---|---|---|
| 父不等待子任务 | v54 第 54 节，主图工具节点与后台登记 | 同轮读取文件并结束，子任务仍被测试闩锁持住 |
| 完成回报和超时回填 | v54 第 54 节，原 ToolMessage ID 保留，父图与工作台读同源 | 假时钟验证超时、完成、去重及原调用号 |
| 子任务面板 | 工作台消息投影及子任务视图，桌面会话回报气泡与轮询 | 原始回执到面板状态回归，前端类型及构建通过 |
| 同一会话追加 | 角色和父会话校验，子图复用断点 | 同线程保留先前回复，收到追加内容；拒绝陌生子会话 |
| 角色权限 | v54 第 26.2 节第 2 款及第 47 节，委派执行器 | 只读角色不取得父写授权，获批写角色和场景回归通过 |

- 交接第 7 节解释器和 PYTHONPATH 环境。九份产品定向测试 **127 passed**（含新增五项），文档测试 **9 passed**，文档登记检查 **PASS**，前端 typecheck 与 build 通过。
- 文档测试使用短临时路径以排除 Windows 默认临时路径过长。产品权限测试使用系统临时目录，因为产品会保护安装目录内的文件。
- 尚未进行真实模型、桌面窗口或独立审核。后台登记随服务进程存续，未写入父图断点的回报无法在重启后恢复。追加指令适用于已结束的子任务。
- 全仓合并回归尚未开始。编排、工具编排与付费搜索源全部落地之后执行一次。交接中的 8 failed＋5 errors 仅是历史基线。
- 本地提交受共享 Git 元数据写权限阻止，暂存锁创建失败，权限请求未获授权。工作区保留实现与记录，未部署、未推送。

### 9.1 复核轮（2026-12-18，只看代码，没改产品代码、没跑测试）

所有者指示本轮只做复核，因此**没有新的测试读数**；下述结论逐条来自读代码。

| 复核点 | 结论 | 证据 |
|---|---|---|
| 父不等待子任务 | 成立 | 工具节点把委派放进待办队列，先占位后返回；后台登记模块把活丢进线程池 |
| 回报进会话 | 成立 | 后台登记造回报消息，网页视图标成子任务类型，工作台正文放行并映射角色 |
| 面板与会话同源 | 成立 | 面板从工具回执读状态；会话读取路径也调同一份登记，两边不会各说各话 |
| 回报去重 | 成立 | 按原调用号加阶段去重 |
| 权限方向 | 成立 | 沙箱按角色分流；委派执行器只在本次获准且角色会写时给写授权；父全集继承已移除 |
| 追加指令 | 成立 | 要求同父会话、同角色、上一轮已结束 |

- **更正一条**：此前担心"按记住的审批习惯自动放行时子任务拿不到写能力"，**不成立**——
  写能力来自沙箱判定，人工点头与按习惯自动放行走同一条路。
- **读出来的遗留五条**：阈值写死在代码里没进配置；后台登记只在内存且只涨不落；
  超时后才完成时回报顺序先"还在跑"后"已完成"；工具层追加指令的说法含混；缺一条
  "服务重启后仍在运行"的说明回归。
- **待所有者拍板两条**：追加指令要不要并进正在跑的那一轮；子任务完成后要不要自动叫醒父 Agent。
- 详细清单见 `docs/plans/2026-12-18-OpenCode对齐-接续交接.md` 0.2 第 3.5／3.6 节；
  下一棒是编排块（第 4.1 节）。未部署、未推送。

### 9.2 所有者补拍两条口径（2026-12-18，只改文档）

复核后所有者拍板两条子 Agent 口径，**口径变了 → 契约升 v55**（第五十四节第 4 款改写、新增第 5／6 款）：

| 拍板 | 内容 | 落点与验收 |
|---|---|---|
| 追加指令并进正在跑的那一轮 | 子任务正在跑时追加指令不再拒绝，追加内容并进那个正在跑的子任务、它下一轮动作就能看到，**不新起一条子任务**；替掉 v54「正在跑就拒绝」 | 登记表加待追加指令队列；子图每轮开头取走新指令注入消息；验收＝不被拒＋下一轮看得到＋已结束时的续接不受影响 |
| 子任务完成后自动叫醒父 Agent | 回报一到父会话自动再跑一轮，父模型读得到回报并据此继续；父会话正跑、正等人拍板或已被叫停时不叫醒；叫醒有次数上限（配置项，0 表示不设限），每次叫醒是一次真实模型调用、花费照记父任务 | 复用现有续跑通道（主图自动续跑分支／任务续跑），复用不了才新开入口并说明；验收＝父自动多跑一轮且用上结果＋忙时叫不醒＋上限生效＋花费记父账 |

- 实现口径与验收细则写在 `docs/plans/2026-12-18-OpenCode对齐-接续交接.md` 0.3 第 3.7 节；
  本轮**没有改产品代码、没有跑测试**，这两条待下一棒实现。
- 文档门禁 PASS、文档测试 9 项全过；**未部署、未推送**。

## 10. 组织块收口（2026-12-18）

基线 5ba4c40（工作区未提交）。现行 DEV-ROOT 1.138、EXEC-ORDER 1.19、OC-ALIGN 0.1、
OC-ALIGN-HANDOVER 0.4、工作台与多身份 **v55（口径未变，不升版）**。G02／G05／G08，W09／W13，I13。

### 10.1 两条新口径的实现

| 口径 | 做成什么样 | 落点 | 回归 |
|---|---|---|---|
| 追加指令并进正在跑的那一轮 | 子任务正在跑时追加指令不再拒绝；追加内容进到那个正在跑的子任务，它下一轮动作就能看到；**不新起一条子任务**；上一轮已结束时的续接路径不受影响 | 登记表加待追加指令队列、子图每轮开头取走注入、工具层措辞改自洽 | 对齐回归 |
| 子任务完成后自动叫醒父 Agent | 回报一到父会话自动再跑一轮、父模型读得到回报并据此继续，主人不必再说话；父正跑／等人拍板／被叫停／等人回话时**不叫醒**；次数到上限不叫；**不冒充主人**（不注入假主人消息）；花费照记父任务 | **新增 `src/apcore/subagents/wake.py`**（判定／起线程／按原凭据重建图再跑一轮）＋ 登记表完成回调 | 对齐回归（本轮新增六项） |

**为什么新开叫醒入口**：`graph.resume_task` 只处理"挂在等人审批的断点"，父会话没挂起时
它**不会再跑一轮**；`service.submit_run` 是"起一轮"的后台线程但**会注入一条主人消息**
（把任务文本当主人说的话），叫醒不是主人说话；`tasks/continuation.advance_continuation`
是受控任务（有监督台账）的续跑通道，子任务回报不经过那条台账。

### 10.2 复核遗留五条已清零

阈值从写死改成可配（`limits.subagent_wait_seconds`，出厂仍 120）；后台登记表加回收
（TTL 与条数上限，不再只涨不落）；超时后才完成时回报顺序改成先"已完成"；
工具层追加指令的说法改自洽；补上"服务重启后它不会自动继续"的占位文案与回归。

### 10.3 两处实现判断（写清楚免得后来漂）

1. 叫醒线程与后台子任务线程**不继承主线程的租户作用域**——登记表条目记 `tenant_id`，
   后台收口与叫醒都显式切回该租户作用域（否则会读别的租户的断点库、把花费记错账）。
2. "此刻父会话是否正在跑"**不能拿状态快照凑**（快照只说明上一轮结束时的处境）——
   新增 `service.is_running(run_id)`：只看进程内运行记录与待批申请，答不上来就说没有。

### 10.4 读数

- 对齐回归 `tests/test_opencode_alignment_2026_12_18.py`：**20 项全过**；
- 子 Agent／委派／预算六份：**87 项全过**；工作台面板：**21 项全过**；
- 文档门禁 **PASS**、文档测试 **9 passed**；
- **全仓合并回归本轮未跑**（按口径等编排块、Code Mode 等价物、付费搜索源全部落地后跑一次；
  **已于 2026-12-18 四块落地后跑过，读数见第 13.3 节**）。

### 10.5 未做（如实记）

- **编排块**（超窗先压一次再发、背景压缩提前量、buffer 按窗口百分比、手动压缩重复请求合并、
  步数到线撤工具只准说话）：**未做**，下一棒。
- **Code Mode 等价物**、**付费搜索源**（缺所有者的 API key）：未做，排在编排块之后。
- **已知限制**：后台登记表只在进程内存里，服务重启后没回填的回报与"还在跑"状态都没了
  （v55 第 54.3 条已写明）；叫醒次数计数同样只在本进程内。
- 未部署、未推送；所有者尚未亲自在界面上复测。

## 11. 编排块收口（2026-12-18）

基线 5ba4c40（工作区未提交）。现行 DEV-ROOT 1.139、EXEC-ORDER 1.19、OC-ALIGN 0.1、
OC-ALIGN-HANDOVER 0.5、工作台与多身份 **v56（口径变了 → 升版：新增第五十五节、改写第四十四节第 5 款）**。
G02／G05／G08，W09／W13，I13。

### 11.1 五条口径的实现

| 口径 | 做成什么样 | 落点 | 回归 |
|---|---|---|---|
| 装不下先压一次再发 | 本地按窗口判定装不下（`modelcall.window_status` 是唯一判定处）→ 这一轮不发请求，改成路由到压缩（**被迫**，压到最狠的一级）；压完回模型节点**重建载荷再发**；压完还装不下才照旧不发；压完把"要去压缩"的标记清掉 | `graph.py::agent_node`（判定＋路由）、`compress_node`（被迫 L4、清标记）、`after_agent`（多一条 `compress` 边） | 编排回归 |
| 压缩有提前量 | 上下文涨到**该压的线的七成**就在后台线程预写摘要；会话不中断；到点**对上指纹**才用，对不上就当没预写过、照常写一次新的；写不出来／用不上只是"没命中"，不报错不挡路 | 新增 `src/apcore/memory/prewarm.py`；`graph.py::_maybe_prewarm`（何时起预写）、`compress_node`（取用） | 编排回归 |
| 压缩起点按窗口留空比例算 | 留空＝窗口×15%（至少 16k），再扣这次要预留的输出位置 → "最晚开压点"；两条水位线（预算档软／硬线 ＋ 窗口线）谁先到谁开压；**最近保留的原文仍按 token 预算 15000** | `compress.py::window_trigger`／`decide_level`／`compression_start_point`；`settings.py` 两个 getter；`config/budgets.yaml` 两项 | 编排回归 |
| 手动压缩重复请求合并 | 正在压时再喊一声 → 不另起一次压缩，**等在途那次压完**、返回同一次的结果 | `compaction.py::compact_thread` | 编排回归 |
| 步数到线撤工具、只准说话 | 工具总量到线 → 走新节点 `speak`：那一轮**不绑工具**、**不套"阶段性结论"模板**，让模型按自己的话讲清楚 | `graph.py::after_tools`（路由）、`speak_node`（新增）、`build_graph` | 编排回归 |

### 11.2 两处实现判断（写清楚免得后来漂）

1. **`compact_prewarm_ratio` 量的是"离该压的线还差多少"，不是"离窗口还剩多少"**——
   按离窗口算，预写会比压缩本身早太多，写出来的那份多半用不上；
   现在是"上下文涨到该压的线的七成就开写"。
2. **后台预写线程要把调用方的上下文带过去**（`contextvars.copy_context()`）——
   线程默认不继承租户作用域，不带过去这次预写会记到默认租户的账上。

### 11.3 读数

- 新增回归 `tests/test_opencode_orchestration_2026_12_18.py`：**7 项全过**；
- 定向回归（工具／状态／工作台／图／子 Agent／压缩／窗口）：**541 项全过**；
- 已知基线失败项照旧：**5 个 MCP 演示服务器用例**（本机缺 MCP 依赖）、
  **1 个搜索源用例**（搜索源在冷却中），与本轮改动无关；
- 文档门禁 **PASS**、文档测试 **9 passed**；
- **全仓合并回归本轮未跑**（按口径等三块全部落地后跑一次；
  **已于 2026-12-18 四块落地后跑过，读数见第 13.3 节**）。

### 11.4 未做（如实记）

- **Code Mode 等价物**（工具编排）：未做，下一棒。
- **付费搜索源**：未做，**缺所有者的 API key**（Exa／Firecrawl／Parallel／Tavily／TinyFish）。
- **已知限制**：预写与压缩之间靠指纹对齐，中间隔着新消息就多半对不上
  （对不上就当没预写过，浪费一次调用，不影响正确性）；
  窗口大小取不到时窗口那条线不参与判定，只剩预算档自己的软／硬线。
- 未部署、未推送；所有者尚未亲自在界面上复测。

## 12. 工具编排块收口（2026-12-18）

基线 5ba4c40（工作区未提交）。现行 DEV-ROOT 1.140、EXEC-ORDER 1.19、OC-ALIGN 0.1、
OC-ALIGN-HANDOVER 0.6、工作台与多身份 **v57（口径变了 → 升版：新增第五十六节）**。
G02／G05／G08，W09／W13，I13。

### 12.1 Code Mode 等价物的实现

| 口径 | 做成什么样 | 落点 | 回归 |
|---|---|---|---|
| 能编排的就是这一轮已绑的那些工具（授权面不扩大） | 工具目录按这一轮实际绑定的工具现生成（带说明与参数）；**编排工具自己不开放**（不许递归）、**委派也不开放**（委派在主图里有专门的后台编排，放进脚本里回报接不回来） | `codemode.py::build_catalog`／`BLOCKED_IN_CODEMODE`、`graph.py::make_nodes`、`tools.py::code_mode_tool` | Code Mode 回归 |
| 沙箱里没有文件系统／网络／定时器，也不能 eval | 脚本跑在**独立进程**的受限运行时里（`vm` 沙箱）；全局对象原型链置空 ＋ `Object.prototype` 上的成员被遮蔽（`this.constructor.constructor` 这条逃逸路断掉）；**代码生成被关掉**（`eval`／`new Function` 构造不出函数）；权限模型只放行读那一个脚本文件（纵深防御） | 新增 `src/apcore/codemode_runner.mjs`、`codemode.py::launcher` | Code Mode 回归 |
| 权限不由脚本说了算 | 脚本里**每一次**调用都回后台过一遍现有的沙箱闸门（`sandbox.classify`）：放行的才真跑；**要人批准的在脚本里调不了**（明确告诉模型「请作为一次普通的工具调用单独调」）；被拒的照旧拒 | `codemode.py::run_script`（`handle_call`） | Code Mode 回归 |
| 中间值不进上下文 | 工具的原始返回只在脚本里流转；**只有脚本 `return` 的那一份**给模型；**只读的并行调**、**会改东西的照旧串行**（与第 53.3 节同一把尺子，名单只有一份） | `codemode.py::run_script`、`codemode.py::PARALLEL_SAFE_TOOLS`（主图改从这里取） | Code Mode 回归 |

**三条限额与如实说话**（都走配置 `config/budgets.yaml`）：最多跑多久（30 秒）、
最多调几次工具（12 次）、结果最多多少字（20000 字）——超了**如实说**（超时／超次数／已截断）；
**这台机器上没有能跑脚本的运行时** → 如实说做不了、请模型改用普通工具调用，**不降级凑合**
（找不到运行时就**根本不绑**这个工具，模型看不到它）。

### 12.2 四处实现判断（写清楚免得后来漂）

1. **子进程必须带整份环境变量**——空环境会让 Node 起不来
   （连随机数种子都读不到，启动即断言失败）。
2. **读子进程输出必须放后台线程 ＋ 队列**——在主线程里直接读会死等，
   死循环脚本永远读不到消息，超时也管不住。
3. **`vm` 沙箱默认会漏**：全局对象的原型链指着外层 realm 的 `Object.prototype`，
   `this.constructor.constructor` 能逃到外层拿到 `process`／`require`。
   修法＝`Object.setPrototypeOf(globalThis, null)` ＋ 在全局对象上 own 出并置 `undefined`：
   `constructor`／`hasOwnProperty`／`toString`／`valueOf`／`__proto__` 等。
   **主防线仍是代码生成被关掉**，这一层是纵深防御。
4. **脚本交回来的字符串不再套一层引号**——`return` 的是文字就给文字，
   `return` 的是对象才序列化成 JSON。

### 12.3 读数

- 新增回归 `tests/test_codemode_2026_12_18.py`：**24 项全过**；
- 定向回归（工具／沙箱／作用域／状态／工作台／令牌／并行／子 Agent／压缩／窗口／对齐回归）：**310 项全过**；
- 文档门禁 **PASS**、文档测试 **9 passed**；
- **全仓合并回归本轮未跑**（按口径等付费搜索源落地后跑一次；
  **已于 2026-12-18 四块落地后跑过，读数见第 13.3 节**）。

### 12.4 未做（如实记）

- **付费搜索源**：未做，**缺所有者的 API key**（Exa／Firecrawl／Parallel／Tavily／TinyFish）；
  口径是"配了 key 才用、没配不计入尝试"，下一棒。
- **MCP 工具按需列出**（OpenCode 那一侧的做法）：未做——我们工具集小，
  这一轮只把"目录按这一轮生成"做实，不改工具集本身的裁剪口径。
- **已知限制**：**这台机器上没有能跑 JS 的运行时时，编排工具根本不绑**
  （模型看不到它，退回普通工具调用）——这是有意的"不假装能做"，
  但意味着**装好后端但没装 Node 的机器上没有这个能力**（桌面端自带 Electron 可当退路）；
  **工具签名多一个**，模型每次调用的工具签名成本略增。
- 未部署、未推送；所有者尚未亲自在界面上复测。

## 13. 付费搜索源收口（2026-12-18）

基线 5ba4c40（工作区未提交）。现行 DEV-ROOT 1.141、EXEC-ORDER 1.19、OC-ALIGN 0.1、
OC-ALIGN-HANDOVER 0.7、工作台与多身份 **v58（口径变了 → 升版：新增第五十七节、
改写第五十三节第 53.1 节第 6 款）**。G02／G05／G08，W09／W13，I13。

### 13.1 做了什么

| 口径 | 做成什么样 | 落点 |
|---|---|---|
| 配了 API key 才用 | 五个源各自读自己的 key（环境变量／`.env`）：`EXA_API_KEY`／`TAVILY_API_KEY`／`FIRECRAWL_API_KEY`／`PARALLEL_API_KEY`／`TINYFISH_API_KEY`；**没配的源根本不进这一轮的尝试表**（不算失败、不进回执的"试过的来源"里） | `search_paid.py::configured_providers`、`search.py::paid_sources`／`source_order` |
| 免费源是主力，付费源作补充 | 故障转移次序＝**免费源（原次序）→ 配了 key 的付费源**；免费源全都不行（或都在冷却）时付费源才顶上 | `search.py::source_order` |
| 付费源照样吃冷却期，分档更狠 | 限流（429）→ 等它自己的 `Retry-After`（没给就 60 秒）；**配额用尽（402）／服务商报错（5xx）／坏 key → 15 分钟**（别再白花钱）；**没命中不算失败** | `search_paid.py::cooldown_seconds_for`、`search.py::_cooldown_for`（按源选档） |
| 只读 | 付费源只回标题／链接／摘要，不改任何东西，也不带任何身份信息 | `search_paid.py` 各家 `parse` |

**接的五个源与接口**（照各家官方文档核实）：

| 源 | 接口 | 回包形状 |
|---|---|---|
| Tavily | `POST https://api.tavily.com/search`（Bearer） | `results[].title/url/content` |
| Exa | `POST https://api.exa.ai/search`（`x-api-key`） | `results[].title/url/highlights[]` |
| Firecrawl | `POST https://api.firecrawl.dev/v2/search`（Bearer） | `data.web[].title/url/description` |
| Parallel | `POST https://api.parallel.ai/v1/search`（`x-api-key`） | `results[].title/url/excerpts[]` |
| TinyFish | `GET https://api.search.tinyfish.ai/`（`X-API-Key`） | `results[].title/url/snippet` |

### 13.2 三处实现判断（写清楚免得后来漂）

1. **"不计入尝试"是真的不算**：没配 key 的源**连 key 都不去查**
   （`configured_providers` 直接把它滤掉），也**不出现在回执里**——
   免得模型以为自己已经查过那个源（那正是当初不接付费源的原因）。
2. **付费源的冷却分档单独一套**，不套免费源那一档：
   免费源限流歇 60 秒，付费源配额用尽歇 **15 分钟**——
   白花钱重试比白等一次更贵。
3. **`Retry-After` 只对限流生效**，且封顶 15 分钟
   （免得服务端给一个极大的值把会话卡住）。

### 13.3 读数

- 新增回归 `tests/test_search_paid_2026_12_18.py`：**13 项全过**；
- 定向回归（工具／沙箱／作用域／状态／工作台／令牌／并行／子 Agent／压缩／窗口／
  编排对齐／搜索冷却／付费源）：**323 项全过**；
- 文档门禁 **PASS**、文档测试 **9 passed**；
- **全仓合并回归（2026-12-18，四块全部落地后第一次）**：
  `pytest tests -q` → **2517 passed、3 failed**（约 60 分钟）。
  3 项失败**全是本机 venv 坏了造成的假失败**，不是产品问题：
  - 失败原因 1：**venv 的可编辑安装指向了已停用的副本** `F:\projects\oneagent\src`
    （旧 main 分支代码）——拉子进程的用例因此用**旧模型**去校验**新数据**，
    报"Run 多了一个 `interrupted` 字段"。改指工作目录
    `F:\projects\oneagent-ui\src` 后全过。
  - 失败原因 2：`.venv\pyvenv.cfg` 的 base 路径失效（中文路径被写成 `??`），
    子进程起不来、缺 `langchain_core`——**"进程中途退出"恢复用例
    （intake 4 ＋ planning 4）**因此假失败。修好后 **38 项全过**。
  - 复核读数：那 3 项**单独重跑 → 3 passed**；两份相关文件整跑
    （`tests/test_m1_delegation_flow.py`＋`tests/test_subagents.py`）→ **22 passed**；
    另复核此前的 MCP 用例 **15 passed**、并发预算用例 **29 passed**、
    隐私门禁 **15 passed**、文档测试 **9 passed**。
  - **这两处环境修复都不进仓库**（`.venv` 在 `.gitignore` 里）；
    **别的机器要各自检查自己的 venv 指向**（可编辑安装可能还指着已停用的副本）。
- **这一轮修的三处真问题**（都在测试侧，**产品口径零变更**）：
  - 收尾兜底断言：`speak`（编排块新节点，步数到线走它）与 `finalize`（收尾节点）
    **都有"空回复兜底"**，只是措辞不同。**不改产品措辞**，把旧断言改成认共同点
    （"没有产出文字"＋"主人回一句话"），并在测试里写明"到线走 `speak` 不是 `finalize`"。
  - 隐私门禁命中：接续交接文档里那行本机绝对路径＋所有者姓名是**历史遗留**
    （HEAD 上就有）。工作区改成占位符 ＋ **用 git plumbing 重写待推送的那个 tip 提交**
    （作者／时间／说明／父提交全部照抄，只换那一个文件的 blob），**不推远端**。
  - 搜索冷却用例污染：搜索源的冷却期是**跨轮共享**的（产品口径），
    同一进程里上一条用例的余波把下一条带崩（HEAD 上同样复现）。
    加 autouse fixture 清冷却，**不动产品冷却口径**。

### 13.4 未做（如实记）

- **主人还没配 key**：本轮实现的是"**配了才用**"——**一个 key 都没配时，
  行为与从前一模一样**（一个付费源都不试，回执里也看不到它们）。
  要真正用起来，主人需要自己在 `.env` 里配至少一个 key。
- **付费源的额度与花费**由服务商那边算，**我们不替主人记账**；
  额度用尽时的表现是"HTTP 402／报错 → 歇 15 分钟"。
- **手动指定某个源**（OpenCode 那一侧的做法）未做：我们没有"主人先选源"的入口。
- **MCP 工具按需列出**（OpenCode 那一侧的做法）未做（与第五十六节同一条）。
- 未部署、未推送；所有者尚未亲自在界面上复测。

### 13.5 付费源的钱是谁出（所有者 2026-12-18 问，已核实官方文档）

**结论：使用者自己出。OpenCode 自己不垫钱，也没有内建免费额度。**

- 五个 provider **全部要使用者自己的 API key**：界面里 `/connect` 连账号，
  或启动前设好环境变量（`EXA_API_KEY`／`FIRECRAWL_API_KEY`／`PARALLEL_API_KEY`／
  `TAVILY_API_KEY`／`TINYFISH_API_KEY`）。
- 另有 **Claude Agent** provider 走本机 Claude Code 的 WebSearch：
  **不需要搜索 API key**，但**搜索算进使用者自己的 Claude 套餐**，
  且**永不自动选中**，要显式配置。
- 各家自带免费额度（照官方定价页，2026-12-18）：
  Tavily 每月 1000 credits（basic 搜索 1 credit／次，超额 $0.008／credit）；
  Exa 每月重置 $10 额度（约 2500 次 lite 搜索，lite $4／1k 次）；
  Firecrawl 每月 1000 credits（搜索每 10 条结果 2 credits，Hobby $19／月起）；
  Parallel Search $1–5／1k 次；TinyFish TinySearch 每小时 500 次免费
  （Builder $0.005／次）。
- **我们的口径不变**：默认不用；**配了 key 才用**；**没配 key 的源不计入尝试**；
  **不替主人配 key、不替主人记账**——额度与花费都发生在主人自己的账户上。

## 14. 免 key 的公共免费额度搜索源（2026-12-18）

### 14.1 更正：OpenCode 的搜索源不配 key 也能用

此前记的结论（RESULTS.md 第 13.5 节）："五个 provider 全要使用者自己的 API key、
OpenCode 自己不垫钱、也没有内建免费额度"——**这条不成立，已更正**。

核对 OpenCode 源码（`packages/core/src/plugin/websearch/`）后确认：

- **只有 Perplexity 声明 `requiresKey: true`**（没配 key 压根不列出来）；
- **Exa／Firecrawl／Parallel／Tavily／TinyFish 在没配 key 时照样能调**——
  走厂商给的**公共免费额度**通道（不是使用者的账单）。

也就是说 OpenCode 的口径是「**有 key 用自己的额度，没 key 走厂商的公共额度**」，
**两种都不花主人的钱**。所有者看到的"没配过 Key 也能用"就是这个。

### 14.2 本机实测（2026-12-18，只读探测）

| 源 | 免 key 通道 | 实测 |
|---|---|---|
| Exa | `POST https://mcp.exa.ai/mcp`（MCP 工具 `web_search_exa`），不带认证 | ✅ 通 |
| Parallel | `POST https://search.parallel.ai/mcp`（MCP 工具 `web_search`），不带认证 | ✅ 通 |
| Tavily | `POST https://api.tavily.com/search`，头部 `X-Tavily-Access-Mode: keyless` | ✅ 通（本机偶发 429 `ip_rate_limit_exceeded`） |
| TinyFish | `POST https://agent.tinyfish.ai/mcp`（MCP 工具 `search`），头部 `X-TinyFish-Access-Mode: keyless` | ✅ 通 |
| Firecrawl | `POST https://mcp.firecrawl.dev/v2/mcp` | ❌ 服务端明确回「匿名免 key 不可用」 |

另核实：Tavily 的 keyless 通道**不要求** `X-Client-Name` 头
（只带 `X-Tavily-Access-Mode: keyless` 与带 `opencode2`／`one-agent` 回包一致）；
**MCP 工具失败回 HTTP 200 且 `result.isError: true`**——必须当失败处理。
另补一条边界：**沙箱的联网白名单不放行某个免 key 源的域名时，那个源不进名单**
（不是源的问题，每轮白撞一次只是浪费一次请求）。

### 14.3 质量对照读数（同一条查询，不同来源）

查询「2026 广州马拉松 时间」：

| 来源 | 给出的结果 |
|---|---|
| **Exa（公共额度）** | 广州市人民政府门户网站（"广马下周日鸣枪：线路微调 四枪起跑"）、广州市体育局（赛事规程与奖牌）、中新网（赛事规模 3 万人） |
| Parallel（公共额度） | 广州马拉松赛官网竞赛规程 |
| 360 搜索（自建） | 广州本地宝（报名入口）、南方网、微博 |
| 必应 RSS（自建） | 百度百科「2026 年」、国务院办公厅节假日安排、放假日历 |

**读数**：免 key 公共额度源给的是**政府门户与赛事官网这类正面回答的权威页面**，
自建源给的是二手转述与泛泛页面 —— **免 key 源质量更高**，
故按所有者"默认用如 OpenCode 一样的免费源"的要求**排在最前**。

### 14.4 联网搜索实测（走产品自己的 web_search 入口，主人不配任何 key）

**所有者 2026-12-18 拍板**：本轮**不跑全仓**，做一次联网搜索实测通过即可。

```text
=== 免 key 公共额度源在名单里：
    ['Exa（公共额度）', 'Parallel（公共额度）', 'Tavily（公共额度）', 'TinyFish（公共额度）']
=== 顺序表：
    ['Exa（公共额度）', 'Parallel（公共额度）', 'Tavily（公共额度）', 'TinyFish（公共额度）',
     '360 搜索', '必应 RSS', 'DuckDuckGo Lite', '维基百科检索']

--- 查询：2026 广州马拉松 时间
    命中来源：Exa（公共额度）（3 条）
      · 广马下周日鸣枪：线路微调 四枪起跑 服务升级 - 广州市人民政府门户网站
      · 广州市体育局网站-2026广州马拉松赛9月2日启动报名，新增破全国马拉松纪录奖
      · 2026广州马拉松12月20日鸣枪开跑 赛事规模3万人-中新网
--- 查询：opencode websearch provider keyless
    命中来源：Exa（公共额度）（3 条）
      · websearch: V2 keyless search is undocumented and "random" ca…（GitHub issue）
      · Web search（opencode.ai 官网文档）
      · You.com | OpenCode Web Search: MCP Setup Guide
--- 查询：Python 3.13 新特性
    命中来源：Exa（公共额度）（3 条）
      · What's New In Python 3.13（python.org 官方文档）
      · Python Release Python 3.13.0 | Python.org
      · Python 3.13.0 (final) released | Python Insider

=== 模拟免 key 源全部不可用（清名单）→ 应自动换到自建源
    命中来源：360 搜索
    试过的来源：[('360 搜索', True, '有结果')]

ALL OK
```

**读数**：三条查询（中文／外文／技术）**全部命中免 key 公共额度源**，
且给的都是**权威页面**（政府门户／官网文档／官方发布说明）；
免 key 源不可用时**自动换到自建源**（故障转移照旧）。

### 14.5 回归读数

- 新增 `tests/test_search_keyless_2026_12_18.py`：**23 passed**
  （免 key 源默认进顺序表、配了 key 的那家不走免 key、排位免 key 最前、
  冷却分档、`isError` 当失败、SSE 回包读得出、Firecrawl／Perplexity 不在名单里）。
- 定向回归（免 key 23 ＋ 付费源 13 ＋ 冷却 ＋ 工具 XML 安全 ＋ OpenCode 对齐 13）：**56 passed**。
- 改了三条既有用例（`tests/test_opencode_alignment_2026_12_17.py`）：
  免 key 源会插到自建源前面，**用 `_no_keyless_sources()` 把免 key 源拿掉**，
  让这三条继续守"自建源之间"的原意（**产品口径零变更**）。
- 文档门禁 `scripts/check_development_docs.py`：**PASS**；`tests/test_development_docs.py`：**9 passed**。
- **全仓合并回归本轮未跑**（本轮改动落在搜索主流程＝共享模块，按 DEVELOPMENT.md 第 5.1 节第 ②种例外本应跑全仓；**所有者 2026-12-18 拍板：不跑全仓，做一次联网搜索实测通过即可**）。

### 14.6 未做（如实记）

- **Firecrawl 与 Perplexity 不支持免 key**（服务端如此），不在免 key 名单里。
- **公共额度的水位由服务商算**，我们不替主人记账；用完时按冷却分档歇着。
- **打包形态下 `.env` 不在后台 CWD 内**（`resources/backend`）——
  要打包后也能配 key 需另做读取路径，**等所有者点头**。
- **手动指定某个源**未做。
- 所有者尚未亲自在界面上复测；未部署、未推送。

## 15. 工具调用配对：修「续跑报 400」（2026-12-19）

### 15.1 根因（查实，不是压缩切点的问题）

界面报的错是：
`400 invalid params, tool call result does not follow tool call (2013)`。

从 `.agent/state/checkpoints.db` 复原出错那场会话
（`conv-04e293c5a8344dca80aec9bea97b8e0f`，629 条消息、`mask_before=610`）后看到：

| 位置 | 内容 |
|---|---|
| 保留区第 626 条 | AI 消息，带两个调用（`call_Bhn7A5NpPXrTGuzm8WT8UwdV`／`web_search`、`call_r6lo1bSA1j4xnEwIXOKqfc4r`／`http_fetch`），**没有对应的工具结果** |
| 保留区第 627 条 | 主人的新问题「我要跑2026年广州马拉松，要怎么穿搭」 |
| 保留区第 628 条 | 报错的那条 AI 消息 |

全量扫描：**只有这两个调用缺结果，没有孤立结果**。
trace 末三条＝`code_mode_bound` → `compress`（L4，541251 → 19789 token，压缩成功）
→ `model_error`（upstream，400）。

**结论**：模型接口要求**每个工具结果必须紧跟在对应的工具调用后面**。
上一轮跑一半被中断，历史里留下了悬空调用；主人再问一句，它被原样带进载荷 → 接口拒。
**压缩本身是好的**（此前怀疑切点，不是）。

### 15.2 修法（口径见契约 v60 第五十九节）

1. **对话历史是事实，不改**——那次调用确实没跑完，历史里就留着这件事。
2. **载荷是视图，发出去前必修**（新增 `src/apcore/memory/pairing.py`）：
   - 有调用、缺结果 → 在这条 AI 消息**后面**补一条占位结果，
     写明"这次调用没跑完，需要的话请重新调用一次"；
   - 孤立结果（没有对应调用，或结果排在调用前面）→ 丢掉。
3. **压缩切点不许拆散配对**（`compress.py::_align_cut`）：
   找不到调用者时**整段**孤儿结果一起丢——只丢一条会留下新的孤儿，载荷照样 400。
4. **更正一条此前的错判**（`eval/judge.py`）：
   此前记的"有调用、没有对应结果——无害"**不成立**（接口同样 400）；
   但悬空未必是压缩造成的（原始历史本来就可能以"调用已发出、结果还没回来"结尾），
   所以只有"原来是配对的、被压缩拆散的"才判成问题。

### 15.3 用真实消息复刻验证（只读，没碰主人数据）

```text
保留区条数 19
修复前配对问题：
    调用 call_Bhn7A5NpPXrTGuzm8WT8UwdV 没有对应结果
    调用 call_r6lo1bSA1j4xnEwIXOKqfc4r 没有对应结果

载荷条数 26
补了占位结果 2 条；丢了孤立结果 0 条
载荷配对问题：无

载荷尾部 8 条：
   tool | tcid= call_107264b340d7c7f8d2547c5d | 搜索结果…
   tool | tcid= call_0bc1db9bc67745e93577555f | 搜索结果…
   tool | tcid= call_95f175d9c227c007ec4bc7ae | 搜索结果…
   ai   | calls= ['call_Bhn7A5NpPXrTGuzm8WT8UwdV', 'call_r6lo1bSA1j4xnEwIXOKqfc4r'] | …
   tool | tcid= call_Bhn7A5NpPXrTGuzm8WT8UwdV | （这次工具调用没有跑完：上一轮被中断，工具没返回结果。需要的话请重新调用一次。）
   tool | tcid= call_r6lo1bSA1j4xnEwIXOKqfc4r | （这次工具调用没有跑完：上一轮被中断，工具没返回结果。需要的话请重新调用一次。）
   human | 我要跑2026年广州马拉松，要怎么穿搭
   ai    | [系统] 模型接口调用失败…
```

**读数**：主人在续跑时发的那句新问题，现在**前面紧跟着一组配平的调用与结果**，
载荷不会再被接口拒。

### 15.4 真实续跑（后台接口跑的，走的就是界面那条路）

在起好的工作台后台（端口 53418）上，对那场会话重新发了一次主人那句
「我要跑2026年广州马拉松，要怎么穿搭」——**这次没再报 400**，
模型直接给出了完整答复（结论先行：12 月 20 日周日开跑、天河体育中心起、海心沙终、
当天 5~13℃有阵雨；穿搭是参赛服＋薄长袖＋轻薄防风防泼水外套＋速干短裤＋压缩腿套＋薄款跑鞋袜）。

trace 上那一轮的读数：

```text
行 1086 compress        level=L4  before=541374  after=19912  quality=ok
行 1087 usage           model=m3  input=14353  output=1787  cost_cny=0.089874
行 1089 model_call      tokens=17885
     report: {"filled_tool_calls": 2, "dropped_tool_results": 0,
              "notes": ["补齐 2 条未完成的工具调用结果（上一轮被中断）"], ...}
     tool_calls: []
```

**读数**：`filled_tool_calls=2` 说明**护栏在真实链路里生效了**——
那两条悬空调用被补成占位结果，载荷才被接口收下；
上一轮同一位置的 `model_error`（400）**不再出现**。

这一轮**没有新的搜索调用**（`tool_calls: []`）：
主人这一问的天气与赛事信息在保留区里已经有了（`weather_forecast` ＋早前取回的
360 搜索结果），模型直接据已有材料作答——**免 key 源（`Exa（公共额度）`）的能力
在上一轮已单独实测通过**（见第 14.4 节），两者是不同的事，不混着说。

### 15.5 回归读数

- 新增 `tests/test_tool_pairing_repair_2026_12_18.py`：**12 passed**
  （补占位、占位紧跟自己的调用、孤立结果丢弃、结果排在调用前丢弃、重复结果丢弃、
  载荷层复刻事故形状、压缩切点不留孤儿、切点找不到调用者时整段丢弃、体检工具）。
- 定向回归（压缩 2 份 ＋ 记忆 ＋ 评测 ＋ 子 Agent ＋ 上下文 ＋ 工作台上下文用量
  ＋ 新增配对 ＋ 搜索三份）：**151 passed**。
- 文档门禁 `scripts/check_development_docs.py`：**PASS**；`tests/test_development_docs.py`：**9 passed**。
- **全仓合并回归本轮未跑**（所有者 2026-12-18 拍板：不擅自重跑全仓，全仓一次约 1 小时）。

### 15.6 未做（如实记）

- **中断本身没有新机制**：只保证"中断之后还能接着跑"，
  不做工具级断点续接（已发出的工具不重跑，靠占位结果说明没跑完）。
- **界面上的复测由主人自己做**：本轮是用后台接口发的同一句话、同一场会话；
  界面路径与它同一条，但主人仍可在工作台里自己再点一次。
- 未部署、未推送。

## 16. 工作台「没反应」：四件事拆开查、逐件修、真机跑通（2026-12-19）

### 16.1 现象与查实结论

所有者 2026-12-19 上午在工作台发：

> 我要跑2026年广州马拉松，要怎么穿搭
> 你启动1个子Agent去查日期，启动1个子Agent去查天气，最后汇总成主Agent 合并穿搭方案。

消息区**没反应**：既没有过程进展，也没有最终答复。

**查实结论：这不是一件事，是四件互不相干的事叠在一起**
（另有一件仓库里早就存在、此前没人踩到的崩溃）：

| # | 是什么 | 证据 |
|---|---|---|
| ① | **状态库查询拖死界面**：检查点表取"最新一条"的排序字段没走索引，每次取最新都要把整场历史读出来排；库已长到 1.2 GB | 会话列表 7.44s、messages >30s、subtasks 13.17s、compact 6.02s |
| ② | **仓库里已有的崩溃**：预热取片段那一处调用用位置传参，签名却是仅限关键字 | `TypeError`（`prewarm.take` 传了 4 个位置参数） |
| ③ | **旧账当新账**：上一轮（2026-12-18 22:32:40）的 400 错误留在跨轮保留的状态里，本轮真跑成了，对外仍报那个错 | 复测前 `GET /v1/runs/{cid}` → `status=failed`／"没答完"／`OpenAIInvalidRequestError 400` |
| ④ | **子 Agent 零产出**：子图载荷从不做"旧工具结果遮蔽"（主图早就有，子图漏了），几轮下来顶穿它自己的预算硬水位 | 载荷 9332→14038→16912→**33120／35334**，researcher 硬水位 32000 |

④ 里还有一条**更隐蔽的问题**：子图那道软水位"裁剪历史"**实际无效**——
消息状态是**追加型**归约器，返回裁剪后的列表**不会删掉**旧消息。
裁了等于没裁，载荷照样顶穿硬水位，最后被判零产出。

### 16.2 四件事各自的修法（口径见契约 v61 第六十节）

1. **跨轮不清旧账**（`graph.py::_cleared_stop`）：模型调用成功时清掉上一轮的
   `stop_reason`／`stop_note`。**"主人叫停"不清**——那是主人自己的动作。
   为什么必须在"这一轮成功"的地方清：状态判定那一层（`runstate.classify`）
   的顺序是停止原因 → 等人回话 → 完成，**停止原因排在最前**，
   不清就一定先报那个旧错。
2. **子 Agent 载荷按预算装下**（`subagents/graph.py`）：
   - 旧工具结果按角色预算遮蔽（`tool_mask_keep`，researcher＝3）；
   - **在载荷层**（不是状态层）按 `target=hard`／`effective` 丢早期消息；
   - 丢消息时在载荷末尾附一句"因预算上限，本次上下文里已移出 N 条早期消息，
     不要重复已经查过的事"；
   - prepare／agent／finalize 三处统一走 `_payload_for`；
   - 收口（出回执）那一步再压到硬水位 90%，免得最后一步被自己的护栏拒掉。
3. **检查点建索引**（`checkpoint/store.py`）：`_INDEX_SQL`／`_ensure_indexes`，
   建库与开连接时都确保索引在位。
4. **预热取片段改关键字传参**：修 ② 的 `TypeError`。
5. **配对护栏补到三条**（`memory/pairing.py`）：接口的硬要求是**邻接**（结果必须紧跟调用）、**顺序**（结果顺序必须与调用一致）、**数量**（条数相等）——此前只查了"找得到调用"这一条，载荷能过自检、接口仍会拒。现在配对修复改成**按"组"重建**：一条带调用的 AI 消息后面紧跟它自己那组的结果、顺序与调用一致，少的补占位、多的丢掉、位置不对的挪回来；体检工具 `check_tool_pairs` 同步补到三条。

### 16.3 索引读数（同一台机、同一个库）

| 查询 | 修前 | 修后 |
|---|---|---|
| 会话列表 | 7.44s | **0.014s** |
| messages | >30s | **0.2s** |
| subtasks | 13.17s | **0.061s** |
| compact | 6.02s | **0.059s** |
| 取最新一条 | 3.17s | **0.007s** |

建索引本身耗时 0.04 秒。**只加索引，不删任何历史。**

### 16.4 真机复测（本地工作台后台，与界面同一条路）

重启工作台（后台 pid 2200／14020，端口 52568）后，在**同一场会话**
（标题「自检1」，`conv-04e293c5a8344dca80aec9bea97b8e0f`）重发主人那句提问。

**三个子 Agent 全部真出结论**：

| 子任务 | 角色 | 载荷（修后） | 结论 |
|---|---|---|---|
| T1 | researcher | — | 装备规定：是否必须穿官方参赛服、号码布佩戴位置、能否自穿外套／雨衣 |
| T2 | researcher | 16663 | 天气：逐小时气温／降水／风力，并交叉验证 |
| T3 | researcher | 20621 | 发枪时间与关门时间 |

载荷 16663／20621，**远低于 32000 的硬水位**（修前是 33120／35334 被拒）。

**主 Agent 合出完整方案**：《2026 广州马拉松（12/20）穿搭方案·最终版》——
冷＋湿＋有风的三层穿衣、号码布不得遮挡、赛前保暖用存衣包厚衣＋应急毯、
持续降雨版、今日三件事；并按每个子 Agent 的回报增量修订。

**运行状态**：复测前 `status=failed`／"没答完"／
`OpenAIInvalidRequestError 400`；复测后 `status=unverified`／
`status_label="已回复"`／`detail="这一条已经答复完了。"`。

### 16.5 回归读数

- 新增 `tests/test_turn_state_and_subagent_budget_2026_12_19.py`：**9 passed**
  （旧错会判 failed→清后判 unverified、主图实跑一轮清 `stop_reason`、
  旧工具结果被遮蔽、载荷装得下硬水位、丢消息会提示模型、装下后配对仍合法）。
- 新增 `tests/test_workbench_response_2026_12_19.py`：**6 passed**。
- 新增 `tests/test_tool_pairing_order_2026_12_19.py`：**9 passed**
  （顺序不对被挪回来、结果没紧跟被挪上来、两条调用被隔开各归各位、少一条补占位、体检工具报出顺序与邻接问题、健康历史原样不动）。
- 配对护栏升级后**再跑一轮 169 项全过**
  （配对两份＋记忆＋压缩两份＋上下文＋评测＋子 Agent 三份＋编排＋工作台响应＋本轮两份新增）。
- `-k "workbench or graph or payload or tool_pair or delegation or subagent"`：**457 passed**。
- 定向回归（子 Agent／角色目录／委派效果／委派流程／配对护栏／OpenCode 编排／
  工作台响应）：**71 passed**。
- `-k "runstate or stop_reason or status or conversation"`：**124 passed**。
- 文档门禁 `scripts/check_development_docs.py`：**PASS**；
  `tests/test_development_docs.py`：**9 passed**。
- **全仓合并回归本轮未跑**（所有者 2026-12-18 拍板：不擅自重跑全仓，
  全仓一次约 1 小时）。

### 16.6 未做（如实记）

- **状态库 1.2 GB 的历史没有裁**：本轮只让它读得快。**裁剪是破坏性操作，
  等所有者点头**再做（仓库里已有按会话保留最近若干条的能力）。
- **配对护栏补到三条已做完**（见 16.2 第 5 条），但**只覆盖载荷层**：
  压缩切点那侧仍只防"留下孤立结果"，不防"顺序错乱"。
- **界面上的复测由主人自己做**：本轮是在工作台后台对同一场会话重新发
  主人那句提问（与界面同一条路），已跑通。
- **打包形态下 `.env` 不在后台 CWD 内**——与本轮无关，仍等所有者点头。
- 未部署、未推送。

## 17. 工作台布局重排：主窗口空出来了，子 Agent 的信息摆到了该摆的地方（2026-12-19）

### 17.1 所有者的话与判断

所有者 2026-12-19 看着工作台说：

> 消息窗口是和用户交互的主窗口，不能被挤占，以后也是一样。

并要求把三样东西挪位置：**子 Agent 提示移到输入框左上方**（可展开、点开进右侧抽屉页签）、
**「本次会话文件」移到右侧抽屉做节点树**、**「Agent 工作清单」进子 Agent 页签**；
同时问「**子任务**」这个概念该怎么展示。

**本轮的判断**（写在这里，便于以后核对）：

1. **「子任务」与「子 Agent」对用户是同一件事**——子任务＝子 Agent 干的那件活。
   原先界面同时摆着「子任务清单」「工作清单」和一块运行提示，
   等于同一层意思说了三遍。→ **合并成一处展示，界面只说「子 Agent」**，
   原独立的子任务清单块不再单独存在（数据与轮询并进输入框左上角那块提示）。
2. **主窗口只摆消息区与输入区**。其它信息一律不占主窗口的纵向空间。
3. **「Agent 的工作清单」进子 Agent 页签**：主人交代的是一件事，
   Agent 把它拆成哪几步——两件事摆在一起看。
   **没有子 Agent 时清单也得有地方看**（抽屉里另开一格只摆清单）。

### 17.2 挪完之后是什么样

| 原来在哪 | 现在在哪 | 说明 |
|---|---|---|
| 消息区上方「本次会话的文件」树 | **右侧抽屉顶部**（可展开的节点树） | 目录能展开；点文件在抽屉里另开一格看内容 |
| 消息区上方「Agent 的工作清单」 | **子 Agent 页签**（清单可独立开一格） | 清单是主 Agent 自己列的，跟有没有子 Agent 无关，所以能单开 |
| 消息区上方「子任务」清单 | **输入框左上方**「派出 N 个子 Agent」 | 可展开列各子 Agent（接的活＋现在什么状态）；点一行进抽屉页签 |

另外三处：

- **抽屉页签扩到三种**：文件、网址、子 Agent。一个窗口一个页签，互不顶掉。
- **抽屉可以一个窗口都没开时也开着**——里面还有文件树。
  拉抽屉的入口按钮摆在**会话名那一行右边**（「会话文件 N」「工作清单 N」），不占消息区。
- **回执透出三样东西**：**证据**（它凭什么这么说）、**没做完的**（还差什么）、
  **产出物**（东西在哪）。原先界面只摆一句结论，等于把话又说一遍。

### 17.3 后端：回执字段透出

`src/apcore/workbench/subtask_view.py`：`SubtaskItem` 增三个字段
（`evidence`／`open_issues`／`artifacts`），`collect()` 从回执里解析，
**各限 20 条**，只摆回执里真有的，**缺就是缺、不补写**。
对外接口**只增不改**：其余读出口与既有字段一律不动。

### 17.4 前端：落点

| 内容 | 位置 |
|---|---|
| 输入框左上角的子 Agent 提示（展开列表、轮询） | `desktop/ui/src/components/chat/agent-badge.tsx`（新增） |
| 子 Agent 页签内容与工作清单 | `desktop/ui/src/components/layout/agent-pane.tsx`（新增） |
| 抽屉里的会话文件节点树 | `desktop/ui/src/components/layout/drawer-files.tsx`（新增） |
| 抽屉页签类型扩为文件／网址／子 Agent；抽屉自身开关 | `desktop/ui/src/store/workbench.ts` |
| 抽屉布局（文件树 ＋ 页签条 ＋ 内容区） | `desktop/ui/src/components/layout/preview-pane.tsx` |
| 主窗口只留消息区与输入区 | `desktop/ui/src/components/chat/chat-panel.tsx` |
| 抽屉入口按钮（会话名那一行右侧） | `desktop/ui/src/pages/chat.tsx` |
| 三栏宽度随抽屉开合 | `desktop/ui/src/app.tsx` |
| 删除的旧块 | `desktop/ui/src/components/chat/{conversation-files,todo-list,subtask-list}.tsx` |

### 17.5 读数

- 前端 `npm run typecheck`：**通过**。
- 前端 `npm run build`（vite build）：**通过**
  （1850 modules transformed，产物 `index-8daWgmZA.js` 480.09 kB／gzip 147.27 kB）。
- 定向后端回归 `pytest tests -q -k "subtask or workbench or todo"`：**337 passed**。
- 新回归四份（`test_turn_state_and_subagent_budget_2026_12_19` 9 项／
  `test_workbench_response_2026_12_19` 6 项／`test_tool_pairing_order_2026_12_19` 9 项／
  `test_tool_pairing_repair_2026_12_18` 12 项）：**36 passed**。
- **窗口级验收（Electron 冒烟，假后台 8765）：`npm run smoke:ui` 通过——
  87 屏抓到、87 屏互不相同**（证据图 `.scratch/smoke-screens-layout/`，已目视确认）。
  本轮新增／改位置的四个步骤全过：
  - `conversation file tree (customer)`：客户身份在右侧抽屉里看到会话文件树，
    只看到「上传」与「写出」，看不到「读过」；
  - `conversation file tree (approver)`：审批身份能看到「读过」的文件与子目录；
  - `conversation todo list`：Agent 的工作清单在抽屉里那一格，三条清单与状态正确；
  - `agent badge`：输入框左上角「派出 N 个子 Agent」提示能展开、能点开一格。
- **验收查出并修掉三处真问题**（都是"窗口级"才暴露出来的，构建与单测看不出来）：
  1. **抽屉把消息区压到 186 像素**——挤占主窗口，违反所有者"消息窗口不能被挤占"。
     改为三栏宽度钳制：消息区**不得低于 560 像素**，窗口不够宽时**抽屉让路**。
  2. **子 Agent 提示占输入区的高度**，把提问卡片挤出可视区。
     改为**浮在输入框左上角**（叠在输入框上，不占高度），并且**常挂载**——
     否则后台刷新一下就会把主人展开的列表收掉。
  3. **抽屉不随窗口收走**——最后一格预览窗口关掉，抽屉也收走。
- **基线对照**：把工作区改动全部暂存，只跑 HEAD 版界面 + 冒烟脚本
  （仅补两处 2026-12-17 改名后没同步的文案），**同样是 87 屏全过**——
  说明本轮中途出现的失败确由本轮改动引起，不是脚本老账。
- 冒烟脚本 `desktop/smoke_ui.cjs` 的旧断言已改到新位置与新 testid
  （`conversation-files-toggle` 现在在抽屉内、`conversation-todos-toggle` →
  `agent-pane-todos`、子任务块 → `agent-badge`），新增 `domClick`／`realClick`
  两个点法（抽屉里的按钮用 DOM click，Radix 下拉仍用合成指针事件），
  `reveal()` 兼容锚点落在抽屉里的情形，`node --check` **语法通过**。
- **全仓合并回归本轮未跑**（所有者 2026-12-18 拍板：不擅自重跑全仓，
  全仓一次约 1 小时）。

### 17.6 未做（如实记）

- **真实工作台上的复测还没做**：主人自己那条广马提问没在工作台里跑过
  （常驻工作台那轮没运行着）。本轮拿到的是**窗口级自动验收**的读数，
  界面效果仍然要主人在工作台上看一眼：
  输入框左上角的提示、点开后的抽屉页签、抽屉顶部的文件树、
  以及消息区上方确实空出来了。
- **状态库 1.2 GB 的历史仍然没裁**——等所有者点头。
- **「子任务」这个词的口径按"与子 Agent 合并"落的**，最终口径待主人口头认可。
- 未部署、未推送、未提交。

## 18. 子 Agent 提示收工就收走、子 Agent 开成顶部页签、认对子 Agent（2026-12-20）

### 18.1 所有者的话与查实

所有者 2026-12-20 说三句：

> 派出子Agent，会停留在用户输入框的上方，即便任务已经结束。
> 用户和 One Agent 某次会话结束，子Agent 也已完成任务，就应该不继续停留在输入框上方。

> 点击子Agent 打开窗口，应该打开一个和会话一样的Tab 窗口，而不是在右侧侧边栏打开。

> 我点击某个Agent 打开的窗口，好像还有让你查广州马拉松的内容，这里是不对的。

**查实三条**：

1. **串台根因＝按编号认人**。界面认子 Agent 靠 `task_id`（"T1"），
   而**编号会重复**：真实会话 `conv-04e293c5a8344dca80aec9bea97b8e0f`
   的 314 条消息里多轮都用过 "T1"——按编号找，找到的可能是另一个子 Agent。
2. **提示不消失**：只要这条会话派过子 Agent 就一直挂着。
3. **打开位置不对**：子 Agent 开在右侧抽屉里，不是顶部页签。

### 18.2 后端：轮次与唯一身份（只加字段，不改既有字段）

`src/apcore/workbench/subtask_view.py`：

- `SubtaskItem` 增 `round`（它被派出的那一轮）与 `item_key`（**唯一身份**）；
- `ConversationSubtasks` 增 `current_round`（用户消息的条数）；
- `collect()` 数轮次、给唯一键（有子会话号用子会话号，没有用 `call:<调用号>`）；
- 新增 `current_round()`；`build()` 一并给出。

对外读出口 `GET /v3/workbench/conversations/{id}/subtasks` **只增三个字段**，
既有字段一律不动。

### 18.3 前端：落点

| 内容 | 位置 |
|---|---|
| 提示只摆这一轮、收工整块收走、点一行开页签 | `desktop/ui/src/components/chat/agent-badge.tsx` |
| 抽屉顶部「本次会话的子 Agent」清单 | `desktop/ui/src/components/layout/drawer-agents.tsx`（新增） |
| 页签模型（`id`／`kind`／`agent_key`／`activeTabId`）、`openAgentTab()`、`activateTab()` | `desktop/ui/src/store/workbench.ts` |
| 页签条支持子 Agent 页签 | `desktop/ui/src/components/chat/tab-strip.tsx` |
| 主窗口摆子 Agent 的结果 | `desktop/ui/src/components/chat/agent-tab.tsx`（新增） |
| 按 `item_key` 认人；抽屉里只留工作清单 | `desktop/ui/src/components/layout/agent-pane.tsx` |
| 按当前页签切换主窗口；「子 Agent N」入口 | `desktop/ui/src/pages/chat.tsx` |
| 假后台种子（「进度会话」加一个在跑的子 Agent；新增「收工了的会话」） | `desktop/smoke_backend.py` |
| 窗口级断言（提示说清派了几个／收工后消失／开成页签／页签内容不是别的子 Agent） | `desktop/smoke_ui.cjs` |

### 18.4 读数

- 前端 `npm run typecheck`：**通过**；`npm run build`：**通过**
  （1852 modules transformed，产物 `index-qcVeDf7k.js` 484.32 kB／gzip 148.01 kB）。
- 定向后端回归 `pytest tests -q -k "subtask or workbench or todo"`：**343 passed**。
- 新回归 `tests/test_subtask_round_2026_12_20.py`：**6 passed**
  （轮次归属／会话当前轮次／没有用户消息就没有轮次／读出口给出清单与当前轮次／
  每个子 Agent 有自己的身份（**编号相同也分得开**）／接口这一层也带上当前轮次）。
- 文档门禁 `scripts/check_development_docs.py`：**PASS**；
  `pytest tests/test_development_docs.py`：**9 passed**。
- **窗口级验收（Electron 冒烟，假后台 8765）：`npm run smoke:ui` 通过——88 屏抓到、88 屏互不相同**（证据图 `.scratch/smoke-screens-layout/`）。本轮新增的两步全过：①`agent badge`——「进度会话」这一轮还有一个子 Agent 在跑，输入框左上角写着「派出 1 个子 Agent／进行中 1」，展开后点它**顶部开出一个子 Agent 页签**，页签标题是它接的活，主窗口摆的是**它**的结果、**不是**上一轮那个子 Agent 的内容；②`agent badge gone after the round ended`——「收工了的会话」这一轮干完了，输入框左上角那块提示**整块消失**，但「子 Agent N」入口还在、抽屉里「本次会话的子 Agent」列得到、点开仍看得见它的结论。

**可重复性修正**：验收脚本原先按**名字**找会话与标签页、并断言标签页恰好两枚。同一台假后台连着跑第二遍时，上一遍留下的同名会话会多开一枚标签页，脚本因此报「等不到会话标签页」——**是验收脚本的记账问题，不是产品回归**（同一份产品代码在新后台与旧后台上都跑通了）。现已改成：切会话、找标签页、关标签页**一律按会话号**；标签页数断言放宽为「至少两枚」；关标签页后断言「另一枚还在、这一枚没了」。改完在**带上一遍残留数据**的假后台上再跑一遍：**88 屏抓到、88 屏互不相同**，全过。

**真实会话上的读数**（会话 `conv-04e293c5a8344dca80aec9bea97b8e0f`，后台读出口实读）：该会话现在处在**第 56 轮**，共有 11 条子 Agent 记录——**广马那两条在第 50／51 轮**，FDE 那几条在第 56 轮。所以界面上那块提示**只摆第 56 轮那几条**，广马的内容不会再冒出来；同时这个会话里 **「T1」这个编号出现过 4 次**（第 51、56 轮各有多个），每条的唯一身份都不同——这正是原先按编号认人必然串台的现场证据。

### 18.5 未做与待拍板

1. **状态库 1.2–1.4 GB 的历史裁剪**——破坏性操作，仍未动，等所有者点头；
2. **后台崩溃的根因归属**——是否把 `.venv` 迁到 `C:\Python314`（3.14.2）重建、
   是否补「后台运行期退出 → 消息区提示 ＋ 自动拉起」，本轮未动；
3. **真实会话上的界面复测由主人自己做**——本轮做到窗口级自动验收；
   主人在那条多轮都用过 "T1" 的真实会话上再点一遍，才算最终确认；
4. **全仓合并回归本轮未跑**（所有者 2026-12-18 拍板：不擅自重跑全仓，全仓一次约 1 小时）；
5. **未部署、未推送**。

## 19. 版面照 OpenCode 重排：左＝导航、中＝对话、右＝内容（2026-12-20）

### 19.1 所有者的话与查实

所有者 2026-12-20 在工作台说：

> 我还是认为现在的版面排布不够友好，包括子Agent 清单、会话文件树、
> 右侧侧边栏的文件Tab 页，你可以看看OpenCode 这一块是怎么做的，完全可以参考他的

**查实 OpenCode 的实际做法**（仓库 `anomalyco/opencode`，dev 分支）：

| 东西 | OpenCode 放哪 | 出处 |
|---|---|---|
| 子 Agent 清单 | **左栏会话列表里、父会话下面的缩进子项**（缩进 22pt ＋ 导轨线；父行直显最多 3 个，超出折成「更多」；状态用活动环／蓝点／黄点／红点；点子项在主区打开该子会话） | `packages/desktop/apps/desktop/src/shell/navigation/{view_model.rs,row/nesting.rs,row.rs,model.rs,subagents.rs}` |
| 会话里的文件 | **没有独立面板**，做成右栏两个页签：`Review`（本会话改动：左目录树＋右 diff）、`Files`（工作区树＋文件预览，树上标改动徽标） | `packages/desktop/plugins/{review,file}/panel.js` |
| 右侧面板 | **「页签条 ＋ 内容」**（页签带图标、标题、徽标，最小 72pt，可拖动重排） | `packages/desktop/features/panels/src/view/strip/widths.rs`（`TAB_MIN_W=72`） |
| 宽度规矩 | **聊天区保底 600pt（最小 400）、右侧吃剩余、最小 320pt**；左栏默认 240pt（可拖 136–640） | `packages/desktop/features/panels/src/width.rs`、`shell/view/sidebar.rs` |

**我们原先不合的三处**：①子 Agent 清单／文件树／内容预览**堆在同一列**，
视线要在三样东西之间来回跳；②右栏默认 840 像素，聊天区只剩约 500 像素——
**实际已经挤占主窗口**；③会话名那行右边挤着三枚按钮（会话文件 N／工作清单 N／子 Agent N）。

### 19.2 前端落点

| 内容 | 位置 |
|---|---|
| 左栏会话清单 ＋ 子 Agent 缩进子项 | `desktop/ui/src/components/layout/sidebar-sessions.tsx`（新增） |
| 左栏挂载 | `desktop/ui/src/components/layout/sidebar.tsx` |
| 右栏「页签条 ＋ 内容」重写、拖动把手 | `desktop/ui/src/components/layout/preview-pane.tsx` |
| 「会话文件」页签（左树右内容） | `desktop/ui/src/components/layout/session-files-pane.tsx`（新增） |
| 页签类型增 `session-files`、`openSessionFilesPane()`、`autoPreviewWidth()`／`CHAT_MIN_WIDTH=600`、撤除 `rightDrawerOpen`／`setRightDrawer` | `desktop/ui/src/store/workbench.ts` |
| 三栏宽度规则 | `desktop/ui/src/app.tsx` |
| 会话名那行的入口（去掉「子 Agent N」） | `desktop/ui/src/pages/chat.tsx` |
| 删除的旧块 | `desktop/ui/src/components/layout/{drawer-files,drawer-agents}.tsx` |
| 窗口级断言 | `desktop/smoke_ui.cjs` |

**后端一个字没动**：本轮是纯界面重排，**读出口的字段一律未变**
（`round`／`item_key`／`current_round` 仍是第六十二节那三个）。

**左栏的子 Agent 只挂当前会话**：界面只读当前这条会话的委派记录，
别的会话的子 Agent 要看就切到那条会话（切过去那一行的子 Agent 就挂出来了）。

### 19.3 读数

- 前端 `npm run typecheck`：**通过**；`npm run build`：**通过**
  （产物 `index-DMPIIRFD.js` 488.18 kB／gzip 149.02 kB）。
- **窗口级验收（Electron 冒烟，假后台 8765）：`npm run smoke:ui` 通过——
  88 屏抓到、88 屏互不相同**（证据图 `.scratch/smoke-screens-layout/`）。
  本轮改到/新增的断言全过：
  ①`conversation file tree (customer)`——点「会话文件」→ **右栏开一页**，
  左边目录树列得到上传／写过的文件（客户看不到"读过"），点文件**就在同一页右边看到内容**；
  ②`conversation file tree (approver)` 同上（审批人这一侧）；
  ③`preview windows`／`preview tab switched`／`preview width dragged`——
  右栏几格窗口排成一排页签、按种类切换、**宽度按窗口自动算**
  （断言：面板 ≥320 **且聊天区 ≥600**）、拖左边框能调宽、每格自己关、
  全部关掉面板才收走；
  ④`agent badge gone after the round ended`——这一轮收工后输入框左上角的提示整块收走，
  但**子 Agent 的结果在左栏会话下面查得到**（断言里另外查了这一块**看得见**：
  盒子高度 >0、行有宽有高），点一行开成顶部页签。

**验收脚本的连带改动**（都是跟着新界面改的记账口径，不是放宽产品要求）：
①「会话文件」不再需要先展开树（页签里直接摆树）；
②右栏页签断言从「恰好两枚」改成「**至少两枚**」，并改成**按种类**点页签
（右栏可能还留着先前开的那几格，按位置点会点错）；
③宽度拖动从 200 像素改成 100 像素（右栏最窄 320，拖过头也不会更窄），
拖完把本机记住的宽度清掉，下一轮仍走"按窗口宽度自动算"。

### 19.4 效果对照（主人看的就是这一段）

| 东西 | 改之前 | 改之后 |
|---|---|---|
| 子 Agent 清单 | 右栏顶上的一块（跟目录树、内容预览混在一列） | **左栏会话下面缩进挂着**（状态点＋接的活＋状态，直显最多 3 个、超出折成「更多」） |
| 本次会话的文件 | 右栏顶上、可展开的目录树 | **右栏的一个页签**，左边目录树、右边看内容 |
| 右栏 | 默认 840 像素，聊天区只剩约 500 | **按窗口宽度自动算**（聊天区保底 600、右栏吃剩余、最小 320） |
| 会话名那行 | 挤着三枚按钮 | 只剩「会话文件 N」「工作清单 N」两枚；子 Agent 在左栏 |

### 19.5 未做与待拍板

1. **状态库 1.2–1.4 GB 的历史裁剪**——破坏性操作，仍未动，等所有者点头；
2. **后台崩溃的根因归属**——是否把 `.venv` 迁到 `C:\Python314`（3.14.2）重建、
   是否补「后台运行期退出 → 消息区提示 ＋ 自动拉起」，本轮未动；
3. **打包形态下 `.env` 的读取路径**未定——等所有者点头；
4. **真实会话上的版面复测由主人自己做**——本轮做到窗口级自动验收；
   主人在自己那条会话上看一眼三栏的摆法，才算最终确认；
5. **全仓合并回归本轮未跑**（所有者 2026-12-18 拍板：不擅自重跑全仓，全仓一次约 1 小时）；
6. **未部署、未推送**。


## 20. 输入框左上角只摆还没干完的子 Agent（2026-12-20）

### 20.1 所有者的话与查实的根因

所有者 2026-12-20 在工作台说：

> 已完成的子Agent 不应该还停留在用户输入框左上角

**查实根因**（读实现，不凭印象改）：

| 位置 | 原来的写法 | 造成什么 |
|---|---|---|
| `agent-badge.tsx` 可见条件 | `current.length > 0 && (running.length > 0 \|\| busy)` | 主 Agent 这一轮还在忙时，**已经收工**的子 Agent 照样列在那块提示里 |
| `agent-badge.tsx` 列表渲染 | `current.map(...)`（整轮全摆） | 收工了的照样占一行，看着像"还在跑" |
| `agent-badge.tsx` 轮询 | `if (!conversationId \|\| busy \|\| !pending) return` | 主 Agent 忙时**轮询直接停**，子 Agent 收工后提示收不走 |
| `subtask_view.py` 状态 | `running`／`timeout` 在跑；`done`／`blocked`／`failed`／`merged` 收工 | 状态本来就分得清，是界面没按它筛 |

**关键一点**：收工了的子 Agent **有地方可查**（左栏会话清单的子项，契约 v64 第 63.3 节），
所以本轮是"挪位置"，不是"删掉"。

### 20.2 前端落点

| 内容 | 位置 |
|---|---|
| "还在跑"的状态口径（统一一处判） | `desktop/ui/src/lib/subtask-status.ts`（新增） |
| 提示只摆没干完的、收工就走开、轮询不因主 Agent 忙而停 | `desktop/ui/src/components/chat/agent-badge.tsx` |
| 输入框为提示让出的留白只跟"没干完"走 | `desktop/ui/src/components/chat/chat-panel.tsx` |
| 对照种子（同一轮里一个在跑、一个收工） | `desktop/smoke_backend.py`（「进度会话」） |
| 窗口级断言 | `desktop/smoke_ui.cjs` |

**后端一个字没动**：读出口的字段与状态口径一律未变（`round`／`item_key`／`current_round`
仍是第六十二节那三个），本轮纯界面。

### 20.3 读数

- 前端 `npm run typecheck`：**通过**；`npm run build`：**通过**
  （产物 `index-TGSqnDD0.js` 488.38 kB／gzip 149.12 kB）。
- **窗口级验收（Electron 冒烟，假后台 8765）：`npm run smoke:ui` 通过——
  88 屏抓到、88 屏互不相同**（证据图 `.scratch/smoke-screens-layout/`）。
  本轮改到的断言全过：
  ①`agent badge`——提示写「派出 2 个子 Agent／进行中 1」，
  展开后**只有 1 行**（还在跑的那个：测试 Agent／把回归跑一遍／进行中），
  **同一轮里已收工的那个不在列表里**（断言里另外查了：文本不含它、状态不含 `done`）；
  ②`agent badge gone after the round ended`——子 Agent 全收工后**整块提示收走**，
  收工了的子 Agent 仍在**左栏会话清单**里查得到、点开照样是顶部页签。

**真机读数**（所有者自己的那条真实会话，2026-12-20 在开着的窗口上点）：
会话「自检1」（第 56 轮）这一轮派出 4 个子 Agent——**3 个已收工**（2 个已卡住、1 个已完成）、
1 个还在跑（文档撰写 Agent）。
新界面里输入框左上角写「**派出 4 个子 Agent　进行中 1**」，
展开后**只有 1 行**（那个还在跑的文档撰写 Agent，状态"进行中"）；
**那 3 个已完成的子 Agent 不再出现在这块提示里**，
但仍**列在左栏会话清单的子项里**（看得见、点得开）。

**验收脚本与假后台的连带改动**（跟着新界面改的记账口径，不是放宽产品要求）：
①「进度会话」这轮**同一轮里加了一个已收工的子 Agent**作对照（原来一个在跑、一个在上一轮，
  轮次过滤本身就把它挡掉了，测不出本轮的毛病）；
②断言从"列表里有一个"改成"**列表里只有还在跑的那一个，收工的那个不许出现**"。

### 20.4 效果对照（主人看的就是这一段）

| 东西 | 改之前 | 改之后 |
|---|---|---|
| 输入框左上角那块提示 | 主 Agent 一忙就一直挂着，里面混着"已完成" | **只摆还没干完的**；收工了的走开，全收工就整块收走 |
| 提示里的计数 | 只有"派出 N 个" | "派出 N 个"＋"进行中 M"（两个数不等是正常的） |
| 收工了的子 Agent | 只在那块提示里（已完成的也占一行） | **左栏会话清单的子项**里查得到，点开照旧开成顶部页签 |
| 输入框上方的留白 | 派过子 Agent 就一直让着 | **跟着"还没干完的"走**，收工了不留空当 |

### 20.5 未做与待拍板

1. **状态库 1.2–1.4 GB 的历史裁剪**——破坏性操作，仍未动，等所有者点头；
2. **后台崩溃的根因归属**——是否把 `.venv` 迁到 `C:\Python314`（3.14.2）重建、
   是否补「后台运行期退出 → 消息区提示 ＋ 自动拉起」，本轮未动；
3. **打包形态下 `.env` 的读取路径**未定——等所有者点头；
4. **真实会话上的复测由主人自己做**——本轮做到窗口级自动验收；
   主人在自己那条会话上发一条活、看一眼输入框左上角，才算最终确认；
5. **全仓合并回归本轮未跑**（所有者 2026-12-18 拍板：不擅自重跑全仓，全仓一次约 1 小时）；
6. **未部署、未推送、未提交**。

## 21. 子 Agent 失联兜底 ＋ 过程明细出淡滚动条（2026-12-20）

### 21.1 所有者的话与查实的根因

所有者 2026-12-20 在工作台说了两件事：

> 那个进行中的子Agent 一直卡住：文档撰写 Agent：把已经核实好的 FDE（前沿部署工程师）
> 调研结论写成一份可交付给团队的战略参考文档，并落盘为 Markdown 文件。
> 那么应该有一个兜底的方案，不能一直让他进行中。

> 思考和工具调用等内容，点击展开看不到全貌，可以出滚动条，
> 滚动条样式要很淡，类似于会话窗口的样式，不要打扰用户

**查实根因**（读实现与真实数据，不凭印象改）：

| 位置 | 原来的写法 | 造成什么 |
|---|---|---|
| `subagents/registry.py` | 后台执行**在服务进程内**（占位回执里自己写着"服务重启后它不会自动继续"） | 服务一重启，父会话里那条 `status: running` 的占位回执**永远留着** |
| `subtask_view.py` | 只按回执里的 `status` 说话，没有第二道判据 | 界面永远读到「进行中」——主人对着一块永远不动的状态干等 |
| 真实会话「自检1」 | 那条委派的回执是占位 `{"status":"running",…}`，而线程 `done=True, awaiting_user=True` | 父轮早已结束，子 Agent 随服务重启没了，状态永远停在"进行中" |
| `index.css` 的 `.noscrollbar` | `::-webkit-scrollbar { display: none }` | 展开区内容超出时，**主人看不见"下面还有"** |

### 21.2 后端落点：读出口按三态判

| 内容 | 位置 |
|---|---|
| 这次委派现在的下落（查登记表） | `src/apcore/subagents/registry.py`（`lookup()`） |
| 三态判据与兜底状态 `abandoned` | `src/apcore/workbench/subtask_view.py`（`_apply_aliveness()` 等） |
| 读出口接上"查下落" | `src/apcore/workbench/project_api.py`（`_subtask_aliveness()`） |

三态：**在跑**（登记表还挂着）→ 照旧「进行中」；
**跑完了** → 用它的**真实回执**（会话里那条占位回执不作为准）；
**查不到**（服务重启过／登记表已回收）→ 兜底「**没有回音**」。

**兜底只动读出口**：后台执行流程、模型调用、委派协议一个字没改。

### 21.3 前端落点

| 内容 | 位置 |
|---|---|
| 淡滚动条的样式 | `desktop/ui/src/index.css`（`.faint-scrollbar`） |
| 第二级内容区、第一级整份清单改用它 | `desktop/ui/src/components/chat/chat-panel.tsx` |
| 失联的状态点（黄点虚线） | `desktop/ui/src/components/layout/sidebar-sessions.tsx`（`StatusDot`） |
| 失联的不进输入框左上角 | `desktop/ui/src/lib/subtask-status.ts`、`agent-badge.tsx`（`abandoned` 不在 live 集合） |

### 21.4 读数

- 后端回归：`tests/test_subtask_abandoned_2026_12_20.py`（5 例）＋
  `tests/test_subtask_round_2026_12_20.py`（6 例）→ **11 passed**。
- 前端 `npm run typecheck`：**通过**；`npm run build`：**通过**
  （产物 `index-DAsMknUO.js` 488.45 kB／gzip 149.14 kB）。
- **窗口级验收（Electron 冒烟，假后台 8765）：`npm run smoke:ui` 通过——
  88 屏抓到、88 屏互不相同**（证据图 `.scratch/smoke-screens-layout/`）。
  本轮改到的断言全过：
  ①`process entry`——展开的内容区**带淡滚动条**（`faint-scrollbar`）、
    `scrollbar-width` 不是 `none`、滚动条**很薄**（≤ 8px）、
    整份清单**限高**（`max-height` 不是 `none`）；
  ②`agent badge gone after the round ended`——失联的那个子 Agent
    在左栏里写「**没有回音**」、状态是 `abandoned`，**没有一条还说"进行中"**。
- **真实工作台实测**（用新构建＋新后台代码重启后，在主人那条真实会话
  「自检1」上跑的窗口探针，端口 49993）：
  ①**后台接口**：那个卡住的 writer 子 Agent 现在读出来是
    `status=abandoned`、标签「**没有回音**」，
    摘要说清"这次子 Agent 在后台跑着跑着就没了（后台执行在服务进程内，
    服务重启后它不会自动继续），没拿到结果。要的话可以再派一次"；
    这一轮全部 11 个子 Agent 的状态是
    「已完成 7／已卡住 2／失败 1／**没有回音 1**」——**没有一条还说"进行中"**；
  ②**界面**：左栏会话清单里那一行写的正是「……落盘为 Markdown 文件**没有回音**」，
    状态点归到黄点虚线那一组；输入框左上角**没有**那块"派出 N 个子 Agent"的提示
    （失联是终态，不再占着主人打字的地方）；
  ③**过程明细**：整份清单带淡滚动条、限高 420px（55% 视口）、滚动条 6px；
    单条内容区同样带淡滚动条、限高 240px。

**验收脚本与假后台的连带改动**（跟着新口径改的记账口径，不是放宽产品要求）：
①「进度会话」里那个**在跑的**子 Agent 现在**在登记表里真的登记着**
   （此前只是手写的会话消息，新口径按登记表判，它会被判成"失联"——
   这恰恰说明兜底在工作）；
②「收工了的会话」另加**一个真失联的**子 Agent（只有占位回执、登记表里查不到）
   作对照，用来断言"没有回音"。

### 21.5 效果对照（主人看的就是这一段）

| 东西 | 改之前 | 改之后 |
|---|---|---|
| 卡住的子 Agent | 永远「进行中」（服务重启后也是） | **「没有回音」**，并说清楚它怎么了；要的话可以再派一次 |
| 失联的子 Agent占着输入框左上角 | 占着 | **走开**（终态），左栏仍查得到、状态点黄点虚线 |
| 过程明细展开区 | 内容超出看不见"下面还有"（滚动条整个藏了） | **出很淡的滚动条**（细、半透明），整份清单限高 55% 视口，**不挤掉消息窗口** |

### 21.6 未做与待拍板

1. **后台崩溃的根因归属**——是否把 `.venv` 迁到 `C:\Python314`（3.14.2）重建、
   是否补「后台运行期退出 → 消息区提示 ＋ 自动拉起」，本轮未动；
   本轮只保证**界面不骗人**，不保证后台不死；
2. **状态库 1.2–1.4 GB 的历史裁剪**——破坏性操作，仍未动，等所有者点头；
3. **打包形态下 `.env` 的读取路径**未定——等所有者点头；
4. **真实会话上的复测**——已用新构建＋新后台代码在真实工作台上跑过：
   会话「自检1」里那个卡住的 writer 子 Agent 显示「**没有回音**」，
   这一轮 11 个子 Agent 没有一条还说"进行中"；过程明细的淡滚动条也在。
   **主人在自己那条会话上再看一眼**，即可最终确认；
5. **全仓合并回归本轮未跑**（所有者 2026-12-18 拍板：不擅自重跑全仓，全仓一次约 1 小时）；
6. **未部署、未推送、未提交**。

## 22. 运行环境迁移 ＋ 后台运行期退出「提示 ＋ 自动拉起」（2026-12-21）

### 22.1 所有者的话与查实的根因

所有者 2026-12-21 看了上一轮列的三件待拍板，点了两件：

1. **把运行环境迁到 `C:\Python314` 重建**；
2. **补「后台运行期退出 → 消息区提示 ＋ 自动拉起」**。

第三件（打包形态下 `.env` 的读写路径）所有者说「我没懂这条是什么意思」——
**尚未决定**，本轮只解释、不改。

**查实根因**（读运行记录与实现，不凭印象改）：

| 位置 | 原来的样子 | 造成什么 |
|---|---|---|
| `.venv\pyvenv.cfg` 的 `home` | 指向**豆包沙箱运行时的解释器**（`...\Doubao\User Data\sandbox_runtime\bases\<hash>\python`，3.13.16） | 项目环境建在一台**会被换掉**的运行时上 |
| 那个解释器本身 | 2026-12-20 20:35、2026-12-21 09:46 两次**原生访问冲突**（Application Error Id=1000，`0xc0000005`，故障模块 `python313.dll`／`VCRUNTIME140.dll`） | **进程直接崩掉**，工作台跟着一起死 |
| `desktop/main.cjs` | 退出监听**只管启动期**（`child.once('exit')` 只在后台没起来就退出时报错） | 后台**起来之后**再退出：**既不提示也不拉起**，界面干等 |
| 界面错误提示 | 「请确认后台已启动」只在主栏顶部 | 消息区看不见，主人不知道出了什么事 |

### 22.2 运行环境：迁到 `C:\Python314`（3.14.2）

- 虚拟环境在 **`C:\Python314`**（**Python 3.14.2**）上重建，
  `requirements.lock.txt` 的依赖**全部装上**（含 cp314 的 wheel：pywin32／pillow／
  tiktoken／pydantic-core／zstandard 等）。
- **目录名 `.venv` 不变**——`desktop/main.cjs` 与 `scripts/*` 里那些
  `.venv\Scripts\python.exe` 的引用**一个字都不用改**。
- 旧环境改名 **`.venv313-sandbox` 保留未删**（可回退）。
- 产品代码在 3.14 上**导入正常**（`apcore.desktop`／`workbench.project_api`／
  `subagents.registry`／`graph`／`checkpoint.store` 全部 import 通过）。
- **踩到一个坑并已补上**：重建环境时只装了 `requirements.lock.txt`（第三方依赖），
  **项目自身没装**——锁文件按设计不含它（`scripts/make_lock.py` 明确剔掉 `-e` 那一行）。
  后果是**另起的进程 import 不到 `apcore`**：本轮一次全仓回归里 **28 项**因此失败
  （报「No module named 'apcore'」，与产品代码无关；同样的坑 2026-12-18 也踩过一次，
  见第 13.3 节）。
  已补 `.venv\Scripts\python.exe -m pip install -e .`，
  并把这条写进**锁文件抬头**与 **`make_lock.py` 的抬头**（刷新锁文件也不会丢）。

### 22.3 桌面端落点

| 内容 | 位置 |
|---|---|
| 后台看门人：退出监听、有界重试、状态推送、令牌续接 | `desktop/main.cjs`（`handleBackendExit()`、`beginRecovery()`、`recoverBackend()`、`notifyBackendStatus()`） |
| 重试的节奏与上限（纯流程、可单测） | `desktop/backend_recovery.cjs`（`recoverBackend()`） |
| 状态通道暴露给界面 | `desktop/preload.cjs`（`onBackendStatus`）、`desktop/ui/src/lib/bridge.ts`（`BackendStatusPayload`） |
| 界面的提示与自动接回 | `desktop/ui/src/store/workbench.ts`（`backendNotice`、`backendState`） |
| 消息区的浮层提示条 | `desktop/ui/src/components/chat/chat-panel.tsx`（`chat-backend-notice`） |

口径（契约 v67 第六十七节）：

1. 崩了消息区要有一句人话；提示**浮在消息区上方，不占布局高度**。
2. 主人自己停的不算故障——不提示、不拉起。
3. 退出的是启动器、但服务还活着 → **不打扰主人**（先问一句服务答不答话）。
4. 自动拉起**有界**：最多 3 次，间隔 800／2000／5000 毫秒；试完不行就**如实说**。
5. 拉起来了界面**自己接回去**（重新订阅、重新取数），主人不用重新登。
6. 后台正在拉起时，不再弹那句自相矛盾的「请确认后台已启动」。

### 22.4 读数

- 新回归 `tests/test_backend_recovery_2026_12_21.py` → **8 passed**
  （重试到恢复／有界放弃／退出时不拉起／主进程看门人接线／桥与预加载暴露／
  store 反应／浮层不挤占／`.venv` 不再指向沙箱解释器）。
- 前端 `npm run typecheck`：**通过**；`npm run build`：**通过**
  （产物 `index-AF_05LY6.js` 489.69 kB／gzip 149.56 kB）。
- 3.14 上产品代码导入正常（见 22.2）。
- **窗口级验收（Electron 冒烟，假后台 8765）：`npm run smoke:ui` 通过——
  89 屏抓到、89 屏互不相同**（证据图 `desktop/smoke-output/`）。
  本轮新增的两步全过：
  ①`backend notice`——主进程推来「后台已停止」后，消息区**顶部浮出一条提示**
    （写着「后台服务已停止（退出码 …），正在自动重新拉起…」），且**消息区高度一像素没变**
    （提示是浮着的一层，不占布局高度）；
  ②`backend notice cleared`——主进程推来「已重新拉起」后，
    那句提示**自己收走**，界面自己接回去。
- **真实工作台实测**（新构建 ＋ 新环境真后台，主人那条真实会话「自检1」，CDP 9333 探针取证）：
  ①**杀掉后台进程**（原进程 32592／端口 59033，10:14:50 强杀）→
  消息区**浮出提示**「后台服务已停止（退出码 4294967295），正在自动重新拉起…」；
  ②**约 4 秒后后台自己起来了**（新进程 35356／新端口 49682，`/v1/meta` 200，
  旧端口已无人应答），提示换成「后台服务已重新拉起，正在恢复连接…」；
  ③**提示随后自己收走**，会话窗口照旧在、消息照旧在、**没有弹出任何错误条**。
- 顺带修了一处**验收脚本的竞态**（不是产品缺陷）：抓图前找锚点时，
  压缩状态在后台推送到达的瞬间会短暂变成「正在看这段压过没有…」，
  锚点因此"找不到"。现在抓图助手会**等锚点回来**（最多 8 秒）再判。

### 22.5 效果对照（主人看的就是这一段）

| 东西 | 改之前 | 改之后 |
|---|---|---|
| 后台崩了 | **静默死掉**，界面干等 | 消息区**浮出一句人话**（「正在自动重新拉起…」），**不挤占消息窗口** |
| 崩了之后 | 什么都不做 | **自己爬起来**（最多 3 次、间隔 800／2000／5000 毫秒），拉起来了界面自己接回去 |
| 拉不起来 | 没有下文 | **如实说**「没能自动拉起，请重启工作台」，不无限重试 |
| 主人自己退出应用 | —— | 后台跟着走，**不提示、不拉起** |
| 环境 | 建在**会被换掉的沙箱解释器**上（两次原生崩溃） | 建在 `C:\Python314`（**3.14.2**）上 |

### 22.6 未做与待拍板

1. **打包形态下 `.env` 的读取与写回路径未改**——所有者说「我没懂这条是什么意思」，
   本轮只**用一句人话解释**（读的时候按**后台进程的工作目录**找相对路径的 `.env`，
   打包后工作目录变了就读不到；写「记住的 Key」时写回**仓库根**的 `.env`，
   装在 Program Files 下可能没有写权限），**等所有者点头再动**；
2. **状态库 1.5 GB 的历史裁剪**——所有者 2026-12-21 决定**暂时不动**；
3. **真实会话上的复测**——本轮做到窗口级自动验收、构建与类型检查；
   **主人在自己那条会话上再看一眼**，即可最终确认；
4. **全仓合并回归本轮未跑**（所有者 2026-12-18 拍板：不擅自重跑全仓，全仓一次约 1 小时）；
5. **未部署、未推送、未提交**。

## 23. 接入信息（Key）的存放位置：发行版放用户数据目录（2026-12-21）

### 23.1 所有者的话与查实的问题

所有者 2026-12-21 听了人话解释后拍板：「**现在顺手改**」。

**查实的问题**（读实现，不凭印象改）：

| 位置 | 原来的样子 | 打包后会发生什么 |
|---|---|---|
| `src/apcore/settings.py` 的配置读取 | `env_file=".env"`（**相对路径**） | 相对的是**后台进程的工作目录**；打包后是安装目录，那里**没有这个文件** → 主人在设置页配的 Key **读不回来** |
| `src/apcore/credentials.py` 的「记住」 | 写 `project_root/.env`（**代码所在目录**） | 打包后落在**安装目录**里 → 升级被覆盖、卸载被删掉；密钥混在程序目录里也不合发行纪律 |
| `desktop/main.cjs` 的 `backendCwd()` | 开发期＝仓库根；打包后＝`resources/backend` | 工作目录会变——以前"碰巧能用"靠的正是开发期工作目录恰好是仓库根 |
| 《桌面发行与版本纪律契约》第 4 节 | 早就写着「模型接入信息（密钥） → `.one-agent/credentials`」 | **契约早就有规矩，是代码没对上**——本轮是补齐 |

### 23.2 做了什么

1. **接入信息文件的位置只有一个来源**
   （`src/apcore/settings.py::settings_env_path()`）——
   读配置与写「记住的 Key」都走它，不许一个读仓库、一个写别处。
2. **开发期**：仍是**仓库根的 `.env`**（行为一个字没变，已有的文件原地继续有效）。
3. **发行版（打包后）**：**用户数据目录**下的 `credentials`
   （`%USERPROFILE%\.one-agent\credentials`）——**绝不进程序安装目录**。
4. **一律绝对路径**：不再靠「相对路径 ＋ 工作目录」去猜。
5. **环境变量照旧压过文件**；写的时候目录不存在会自己建。
6. 顺带把「文件访问策略里的当前接入信息文件」也改成同一个位置
   （原先是 `Path.cwd()/".env"`）。

### 23.3 效果对照（主人看的就是这一段）

| 东西 | 改之前 | 改之后 |
|---|---|---|
| 打包后填的 Key | **读不回来**（按相对路径找，找不到） | **读得到**（按绝对路径去用户数据目录找） |
| 勾「记住」写到哪 | **程序目录**（安装目录）里 | **主人自己的数据目录**里 |
| 升级 / 卸载 | 可能把 Key 冲掉 / 删掉 | **碰不到**（程序目录里没有它了） |
| 开发期 | 仓库根的 `.env` | **一个字没变** |

### 23.4 读数

- 新回归 `tests/test_env_path_2026_12_21.py` → **8 passed**
  （开发期路径／开发期读写同一个文件／发行版路径／发行版读得到／
  发行版写得到（目录自建）／不在安装目录底下／发行标志变了换配置／
  环境变量压过文件）。
- 定向回归（settings／credential／file_access／desktop／env_path／model 关键字）→
  **273 passed**。
- 更早一轮的 22 个文件定向回归 → **285 passed**
  （补装项目自身的可编辑安装后，之前 28 项「No module named 'apcore'」的假失败全部消失）。
- 文档门禁 **PASS**、文档测试 **9 passed**、隐私门禁无输出。
- **窗口级验收（Electron 冒烟，假后台 8765）：`npm run smoke:ui` 通过——**89 屏抓到、89 屏互不相同**（证据图 `desktop/smoke-output/`）。本轮后台代码动过（接入信息落位），跑一遍确认工作台整体没坏。

### 23.5 未做与待拍板

1. **打包本身仍未做**（阶段二：NSIS 安装包与签名）——
   本轮只把落位定死、把代码改好；装上真机后还要再验一次
   「填 Key → 重开应用 → Key 还在」。
2. **状态库 1.5 GB 的历史裁剪**——所有者 2026-12-21 决定**暂时不动**。
3. **全仓合并回归本轮未跑**（所有者 2026-12-18 拍板：不擅自重跑全仓，全仓一次约 1 小时）。
4. **未部署、未推送、未提交**。
