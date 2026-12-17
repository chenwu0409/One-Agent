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
