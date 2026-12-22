# I12 工作目录口径统一：读数与证据

> 对应契约 `docs/contracts/workbench-multi-identity.md` **v49 第四十八节**。
> 开工记录见同目录 `DESIGN.md`，交接口径见同目录 `HANDOVER.md`。

## 1. 本轮改了什么（代码差异）

| 文件 | 改动 |
|---|---|
| `src/apcore/workbench/artifacts.py` | 两套口径的**唯一出处**：`workspace_root()`／`workspace_for()`＝产物落点与任务工作目录；`bound_root()`＝客户自己文件在哪；文档字符串改写为两套口径的对照表 |
| `src/apcore/tasks/continuation.py` | `_guard_facts`、`create_continuation`、`assert_owned_dispatch` 改用产物落点口径；目录不可用抛 `project_directory_unavailable` |
| `src/apcore/tasks/service.py` | `_workspace` 改用产物落点口径（未绑目录项目不再一律拒绝；消息改成人话） |
| `src/apcore/tasks/repair_evidence.py` | 改用产物落点口径（不再直接读 `project.root`） |
| `src/apcore/verification/automation.py` | 改用产物落点口径 |
| `src/apcore/verification/check_dispatch.py` | 改用产物落点口径 |
| `src/apcore/tasks/intake_lookup.py` | 走 `bound_root()`（客户自己的文件）；错误文案改成人话（「材料调取需要项目绑定了目录（这个项目没绑定目录）」） |
| `src/apcore/workbench/auto_push.py` | 开不了自动推进时给出**分得清的人话原因**：没项目／目录已经不在本机 |
| `src/apcore/service.py` | 对话那条路：目录不可用时**明确拒绝**（不再返回空串退到产品仓库根） |
| `src/apcore/graph.py` | 说明文字补一句：默认根只在"这一轮根本没有项目"时出现 |
| `desktop/ui/src/pages/tasks.tsx`、`src/apcore/static/task-workbench.js` | `project_directory_unavailable` 的人话文案 |
| `tests/test_workspace_resolution.py`（新） | 11 项回归，守住两套口径与"不退到程序当前目录" |

## 2. 关键事实的实测依据

- **`Path("")` 会变成程序当前所在目录**：项目没登记目录时 `project.root` 是空串，
  `Path("")` 在 Windows 上解析为 `.`，`resolve()` 后等于进程当前工作目录
  （本机实测＝`F:\projects\oneagent-ui`，即产品仓库根）。
  因此 `Path(project.root).is_dir()` 在**未绑目录**时恒为真——这是"落到产品仓库根"的技术根因。
- **旧口径下未绑目录项目会半路被拒**：`tasks/service.py::_workspace` 要求 `project.root` 非空且存在，
  与契约第 21.4 节及既有回归 `test_project_without_a_folder_uses_the_default_workspace`
  （未绑目录项目用默认产物目录开自动推进）冲突。本轮改正为与产物落点一致。
- **`tests/test_intake_proposal_recovery.py` 的 4 项失败与本轮无关**：用 `git stash` 对照基线，
  **同样 4 项失败**——子进程 `PYTHONPATH` 只给了 `src`、拿不到 `site-packages`（本机环境问题）。
  `tests/test_planning_proposal_recovery.py` 的 4 项与 `tests/test_mcp.py` 的 5 项错误同理，
  基线逐条复现。

## 3. 读数

| 项目 | 读数 |
|---|---|
| 新回归 `tests/test_workspace_resolution.py` | **11 passed**（4.29 秒） |
| 既有守门人 `tests/test_workbench_auto_push.py` ＋ `test_workbench_task_start.py` ＋ `test_automatic_verification.py` | **49 passed**（33.40 秒） |
| 前端 `npm --prefix desktop/ui run typecheck` | **通过**（`tsc --noEmit` 无输出） |
| 全仓回归 `pytest tests -q` | **2393 passed、8 failed、5 errors**（30 分 37 秒）——**8 失败与 5 错误全部是改动前既有失败**，见下 |
| `scripts/check_development_docs.py` | **PASS** |
| `tests/test_development_docs.py` | **9 passed**（30.55 秒） |

**全仓回归里那 13 项非通过，逐条核过基线**（用 `git stash` 把本轮改动全部撤掉后重跑，
结果**完全相同**）：

- `tests/test_intake_proposal_recovery.py` **4 项失败**、
  `tests/test_planning_proposal_recovery.py` **4 项失败**：这两组都要起一个**真子进程**跑
  "进程中途退出"的恢复路径，子进程的 `PYTHONPATH` 只给了 `src`、拿不到 `site-packages`，
  于是 `ModuleNotFoundError: No module named 'langchain_core'`——**本机环境问题，与本轮无关**。
- `tests/test_mcp.py` **5 项 error**：演示用的 MCP 服务器起不来（同样在基线上复现）。
- 本轮改动直接相关的全部回归（新回归 11 项＋既有守门人 49 项＋文档回归 9 项）**全过**。

## 4. 本轮没有发生的事（如实记）

- **未部署、未推送**：三个本地提交（`849213f` → `bca82f3` → `3061717`）与本轮改动都只在本地。
- **所有者尚未亲自在界面上复测**：阶段一（I11）、阶段二（I10）与本轮（I12）都没有主人亲自点过一遍。
- **真实客户数据联调与人类第三方独立审核至今 0 次**。
- **未跑付费真实模型评测**（由所有者统一跑）。
- 阶段三评测集（I00）**当时仍卡所有者四条裁决**：委托标准与阈值由谁写／结论形式是否改成合格判定／
  判据验收是否从三点扩成四点／重复次数是否在下一轮口径修订里放开。
  **（后续：所有者 2026-12-22 已把这四条全部拍板，现行口径见
  [价值主线与优先级纠偏记录](../../../plans/2026-12-22-One-Agent价值主线与优先级纠偏.md) 第 5.3 节。）**

## 5. 待所有者一句话的两件事

1. 契约第 198 行与第 236 行的**历史条款原文要不要改**（本轮按第 48.3 节分两句读，原文未动）。
2. 阶段三那四条裁决（见上）。**（所有者 2026-12-22 已全部拍板。）**
