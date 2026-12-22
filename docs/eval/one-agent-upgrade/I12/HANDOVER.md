# I12 工作目录口径统一：交接记录

> 承接所有者 2026-12-16 末「你继续吧」授权的真缺陷修复轮。契约见
> `docs/contracts/workbench-multi-identity.md` **v49 第四十八节**。
> 接手的人先读这份，再读同目录 `DESIGN.md`（开工记录）与 `RESULTS.md`（读数）。

## 这一轮做了什么

**一句话**：把"东西落在哪"统一成**一个概念、两种取值**，并消灭**第三条落点**——
主人在 One Agent 自己的代码仓库（开发期）或安装目录（发行版）里看到自己的产出。

**上一轮留下的缺口**：所有者问「One Agent 是不是有 2 个工作目录、需不需要／能否合并」。
查下来**只有一个概念**（项目目录／默认产物目录是它的两种取值；运行数据根是产品自己的数据，
不是工作目录，不合并）。但顺手查出一个**真缺陷**：早先有几处判"项目目录可用"写成
`Path(project.root).is_dir()`——项目没登记目录时这个值是**空串**，而 `Path("")` 在 Windows 上
解析成**进程当前所在目录**（已实测：就是 `F:\projects\oneagent-ui`）。
于是工作目录会算成产品仓库根。第三条落点必须消灭。

## 现在的口径（接手的人按这个答）

- **产物落在哪**：绑了目录用项目目录；没绑目录用用户目录下按项目区分的默认目录
  （`用户目录/文档/One Agent/<项目名>`）。**任务就在这个目录里干活**——两者同源。
- **客户自己的文件是另一回事**：没绑目录的项目**读不到**客户目录里的文件
  （建任务时的"调取材料"就是这一类）→ **明确拒绝**，界面上说的是人话。
- **不许有第三种落点**：项目在、目录已经不在盘上（被删掉／被改名）→ **明确拒绝**，
  不许把空目录当成"没项目"再退到程序当前所在目录。
- **不许直接读 `project.root`**：任务侧一律走 `workbench/artifacts` 里的口径函数。

## 与既有口径的关系（一处冲突已改正，两处历史条款已澄清）

- **第 21.4 节、第 25.5 节（产物放在哪）不变**：本轮只把**实现口径统一**到一处。
- **改正的一处冲突**：`tasks/service.py::_workspace` 仍按"必须有项目目录"拒绝未绑目录项目，
  与第 21.4 节及既有回归 `test_project_without_a_folder_uses_the_default_workspace` 冲突——
  现改为与产物落点一致（未绑目录项目在默认产物目录里一路跑到交付）。
- **澄清的两处历史条款**：契约第 198 行「root 空表示无目录，不能读写文件或开工具」
  与第 236 行的说法，按 v49 第 48.3 节**分两句读**——
  「不能读写**客户自己目录里**的文件」仍然成立；「任务能不能推进」不再因为没绑目录而被否。
  **这两句原文未改**（历史条款要不要改由所有者拍板）。
- **被替换的旧说法**：上一轮我口头说「任务侧五处应改为拒绝未绑目录项目」**作废**，
  正确口径是「**与产物落点一致**」。

## 落点（改了哪些文件）

- `src/apcore/workbench/artifacts.py`：两套口径的**唯一出处**
  （`workspace_root()`／`workspace_for()`＝产物落点与任务工作目录；`bound_root()`＝客户自己文件在哪）。
- `src/apcore/tasks/continuation.py`：`_guard_facts`、`create_continuation`、`assert_owned_dispatch`
  改用产物落点口径；目录不可用抛 `project_directory_unavailable`。
- `src/apcore/tasks/service.py`：`_workspace` 改用产物落点口径（未绑目录不再一律拒绝）。
- `src/apcore/tasks/repair_evidence.py`、`src/apcore/verification/automation.py`、
  `src/apcore/verification/check_dispatch.py`：改用产物落点口径。
- `src/apcore/tasks/intake_lookup.py`：走 `bound_root()`（客户自己的文件）；错误文案改成人话。
- `src/apcore/workbench/auto_push.py`：开不了自动推进时给出**分得清的人话原因**
  （没项目／目录已经不在本机）。
- `src/apcore/service.py`：对话那条路目录不可用时**明确拒绝**，不再返回空串退到产品仓库根。
- `src/apcore/graph.py`：说明文字补一句（默认根只在"这一轮根本没有项目"时出现）。
- `desktop/ui/src/pages/tasks.tsx`、`src/apcore/static/task-workbench.js`：
  `project_directory_unavailable` 的人话文案。

## 读数

见同目录 `RESULTS.md`。

## 本轮明确不做

- **阶段三评测集 12→20 条并跑「父 Agent 自己动手 vs 派子 Agent」对照**（I00）：
  当时仍卡所有者四条裁决（委托标准由谁写／结论形式／判据验收是否扩四项／重复次数是否放开）；
  **（所有者 2026-12-22 已全部拍板，见
  [价值主线与优先级纠偏记录](../../../plans/2026-12-22-One-Agent价值主线与优先级纠偏.md) 第 5.3 节。）**
- **不拆角色级 Agent**：维持「一个主 Agent ＋子 Agent」。
- **不改界面功能**：这一轮只改文案与后台口径。

## 仍未验收

- 所有者尚未亲自在界面上复测本轮（阶段一／阶段二同样没有）。
- 真实客户数据联调与人类第三方独立审核至今未发生。
- **未部署、未推送**；本轮不做付费真实模型评测（由所有者统一跑）。
