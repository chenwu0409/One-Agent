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
- **阶段三评测集（I00）仍卡所有者四条裁决**；**角色级 Agent 拆分**本轮不夹带。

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
- **未部署、未推送**；本轮只做本地代码与文档改动。
- **所有者尚未亲自在界面上复测**本轮口径。
