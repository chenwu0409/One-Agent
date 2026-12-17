# I13 所有者的四条裁决：交接记录

> 承接所有者 2026-12-17 的四条裁决（派子 Agent 默认化／没绑目录不卡住／文件缺失按责任分流／
> 报错原样透出）。契约见 `docs/contracts/workbench-multi-identity.md` **v50 第四十九节**。
> 接手的人先读这份，再读同目录 `DESIGN.md`（开工记录）与 `RESULTS.md`（读数）。

## 这一轮做了什么

**一句话**：把所有者 2026-12-17 提的四件事，从"产品做不到"改成"产品照做"。

## 现在的口径（接手的人按这个答）

- **默认派子 Agent**（跟 OpenCode 一个做法）：遇到独立、边界清楚、能单独验证的子任务就派，
  不要自己一口气干完；**用户明说"这一轮不要派"就不派**（产品会拦住这次委派，不静默换个角色继续干），
  **明说"要派"就得派**；角色仍从受控选项目录里选（客户不注册角色）。
- **没绑目录不卡住**：产物落在用户目录下的默认产物目录（`用户目录/文档/One Agent/<项目名>`），
  **照常干活**，并**告知**用户「落在哪儿、怎么迁」；用户想迁的时候有**换/绑目录**入口，
  默认目录里的文件**复制**过去（同名不覆盖、源目录保留）。
- **文件缺失按责任分流**：**人点名指定的**路径读不到 → 说清"这是你指定的路径"，交人决定，
  不静默改路径；**执行中自己指定的**路径读不到 → 产品自己修（工作目录里**只有一个**像它的文件时
  自动改用并说明改用了哪个；**有歧义不猜**，把候选列出来让执行中的一方自己选）。
- **报错原样透出**：服务商与模型的**原始报错**必须出现，分类（限流／超时／过载……）只作附加说明。

## 被替换的旧口径（一处要点名）

- **上一轮的口径「目录没了＝明确拒绝」作废**：现在是「落默认产物目录＋告知＋随时可迁」。
  契约第四十八节里"目录登记了但不在盘上→明确拒绝"这一条已按第 49.2 节改写。
  仍然成立的原则只有一条：**绝不落在产品仓库根**（产品自己的代码不是主人的产出）。

## 落点（改了哪些文件）

- 新增：`src/apcore/delegation_policy.py`、`src/apcore/file_origin.py`、`src/apcore/file_repair.py`。
- 委派口径：`src/apcore/memory/assemble.py`（系统层）、`src/apcore/runtime_ctx.py`（两套登记）、
  `src/apcore/graph.py`（检测与登记）、`src/apcore/tools.py`（`off` 时拦下委派）。
- 工作目录：`src/apcore/workbench/artifacts.py`（`workspace_state()`／回落／`migrate_default_workspace()`）、
  `src/apcore/service.py`（不挡路＋`workspace_note`）、`src/apcore/tasks/{intake_lookup,intake_sessions,continuation,repair,supervision}.py`、
  `src/apcore/workbench/auto_push.py`、`src/apcore/projects.py`（`bind_project_folder`）、
  `src/apcore/contract.py`、`src/apcore/api.py`、`src/apcore/workbench/project_api.py`。
- 文件责任：`src/apcore/tools.py`（`read_file`／`read_file_chunk`）。
- 报错原文：`src/apcore/modelcall.py`、`src/apcore/graph.py`（`_stop_patch`）。
- 桌面端：`desktop/main.cjs`、`desktop/ui/src/store/workbench.ts`、`desktop/ui/src/pages/projects.tsx`、
  `desktop/ui/src/components/chat/chat-panel.tsx`。

## 读数

见同目录 `RESULTS.md`。

## 本轮明确不做

- **阶段三评测集 12→20 条并跑「父 Agent 自己动手 vs 派子 Agent」对照**（I00）：
  仍卡所有者四条裁决（委托标准由谁写／结论形式／判据验收是否扩四项／重复次数是否放开）。
- **不拆角色级 Agent**：维持「一个主 Agent ＋子 Agent」。
- **不改契约第 198／236 行的历史条款原文**（是否改由所有者拍板）。

## 仍未验收

- 所有者尚未亲自在界面上复测本轮四条（阶段一／阶段二同样没有）。
- 真实客户数据联调与人类第三方独立审核至今未发生。
- **未部署、未推送**；付费真实模型评测由所有者统一跑。
