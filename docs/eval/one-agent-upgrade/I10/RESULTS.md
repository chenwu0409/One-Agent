# I10 经验闭环（提报 → 试用 → 验证 → 发布 → 撤回）：读数

> 阶段二交付读数。口径见 `docs/contracts/knowledge.md` **v6** 与
> `docs/contracts/knowledge-api.md` **v2**；开工记录见同目录 `DESIGN.md`。

## 改了什么（业务口径）

- 知识层从「只有验证与发布」补成**闭环**：**提报 → 试用 → 验证 → 发布 → 撤回**
  五段在产品里真的跑得通，界面上也有入口。
- **提报是人工动作**：要人点头（模型与客户端触发不了），做法要人自己写；
  来源要追得到已记录的事实，追不到就不入库（失败证据写进已证伪清单）。
  **来源留空时产品兜底**——取该任务最近一次**已结束**的运行。
- **范围由产品算**：范围＝来源任务所属的项目，调用方不能自己写。
- **试用是显式指派**：人把候选交给某个任务去试；**这次试哪一条由模型在目录里选**。
- **试用五道门**：候选存在、没被撤回、处于「已提出／已评估」、试用任务存在、
  **试用任务不等于候选自己的任务**、范围要覆盖目标任务。
- **真的用上了就留快照**：建议原文与摘要随记录留档。
- **读数由产品自己算**：交付检查有结论之后自动补记（通过／未通过／未知），
  **缺测记未知**，不冒充通过；补记失败不掀掉交付结论。
- **撤回即刻生效**：撤回之后不再有新的试用、不再进新的模型/工具派发；历史一概保留。
- 界面上多了两块：**提报一条经验**（选来源任务＋写标题与做法）与
  **安排试用**（选目标任务＋写理由），详情页摆**试用记录**。

## 回归读数

- 新回归 `tests/test_knowledge_experience_loop.py`：**27 项全过**
  （提报要人批准；来源追不到就拒收并写已证伪清单；来源留空取最近一次已结束的运行；
  没有已结束的运行就拒收；没跑完的运行不当来源；范围由产品算；候选未发布不进目录；
  未登记试用不许用；不得在自身任务试用；范围外不试；没有项目任务不可试；
  试用登记要人批准；试用只进被指派任务的目录；正文是快照；进模型可选分支；
  执行后写采用事实；交付检查 → 通过／未通过／未知三种读数；读数每次运行只记一次；
  读数通过后可发布；发布仍需人批准；未发布发不了、未发布撤不了；
  撤回后不再进可选分支；撤回后不能再登记试用；两个入口在接口上调得通）。
- 接口契约回归 `tests/test_knowledge_api_contract.py`：**4 项全过**
  （实现里有 10 条路径；接入手册逐条提到；离线 OpenAPI 快照与实现一致）。
- 前端：`npm --prefix desktop/ui run typecheck` 与 `run build` 均通过。
- 全仓回归：见下方「全仓回归」一节。
- `scripts/check_development_docs.py`：**PASS**。

## 全仓回归

**读数：`pytest tests -q` → 2395 passed，0 failed，用时 1483.91 秒（24 分 43 秒）。**

- **命令与环境**：`$env:PYTHONPATH='src'; $env:PYTHONIOENCODING='utf-8'; .\.venv\Scripts\python.exe -m pytest tests -q`
  （本机 Windows，仓库根目录 `F:\projects\oneagent-ui`）。
- **开始／结束**：2026-12-16 14:22:16 开始，14:47:08 结束。
- **输入身份**：HEAD `849213f`（上一阶段提交，未推送未部署）＋本轮**未提交**的全部差异——
  阶段一（受控选项目录）与阶段二（经验闭环）两个包的源码、测试、配置与文档都在工作区里，
  **没有一处是提交后再跑的**。参与运行的文件清单见下方「本轮输入清单」。
- **运行期间是否改过输入**：**没有改任何参与 pytest 的源码、测试、配置或依赖**——
  运行期间只改了文档（`I10/`、`STATUS.md`、`WB/HANDOVER.md`、`DEVELOPMENT.md`）
  与前端一个界面文件（`desktop/ui/src/pages/knowledge.tsx`），两者都不参与 pytest。
  （如实记录一次操作失误：中途我误以为这次全仓没在跑、又起了一次同样的全仓，
  发现后立刻把后起的那次停掉；上面这个读数来自**先起的那一次**，它全程未被打断。）
- **与上一轮的对比**：阶段一那次全仓是 **2367 passed / 1 failed**
  （唯一失败 `tests/test_task_api.py::test_plan_api_uses_registered_capability_versions`
  已按新口径改写断言，单跑 11 项全过）；本轮 **2395 passed / 0 failed**。
- **三问（按 DEVELOPMENT.md 第 5.1 节）**：
  ①**对应哪项闭环**：经验闭环「提报 → 试用 → 验证 → 发布 → 撤回」五段已实现并稳定，
  证据是 `tests/test_knowledge_experience_loop.py` 27 项全过与接口契约回归 4 项全过；
  ②**下一轮依赖它什么**：阶段三（I00）要在**同一套执行器与委派口径**上跑
  「父 Agent 自己动手 vs 派子 Agent」对照——这轮改了能力目录、执行器与委派审批口径，
  不先确认整体没坏就开跑，对照读数会把本轮引入的问题算到阶段三头上；
  ③**为何局部检查不够**：本轮改动横跨知识层、能力目录、计划编排器、执行器、
  交付检查钩子与四条对外路由，单看任何一块都测不到「别的任务被顺带弄坏」。

### 本轮输入清单（未提交，全部参与本次运行）

- 源码：`src/apcore/{api,capabilities,sandbox,tools}.py`、
  `src/apcore/knowledge/{api_models,registry,sources,workbench}.py`、
  `src/apcore/knowledge/{trials,validations}.py`（新）、
  `src/apcore/subagents/{__init__,contract,roles}.py`、
  `src/apcore/tasks/{orchestrator,planner,service}.py`、
  `src/apcore/verification/automatic.py`、`src/apcore/workbench/subtask_view.py`。
- 测试：`tests/test_knowledge_experience_loop.py`（新，27 项）、
  `tests/test_subagent_role_catalog.py`（新，13 项）、
  `tests/test_knowledge_api_contract.py`、`tests/test_scenario_scope.py`、
  `tests/test_subagents.py`、`tests/test_task_api.py`（改写断言）。
- 配置：`config/{budgets,sandbox}.yaml`。
- 界面（不参与 pytest）：`desktop/main.cjs`、`desktop/ui/src/store/workbench.ts`、
  `desktop/ui/src/pages/knowledge.tsx`。
- 文档：契约三件（`knowledge.md` v6、`knowledge-api.md` v2、`knowledge-openapi.json` 重导出）、
  契约索引、`workbench-multi-identity.md` v48、`DEVELOPMENT.md` 1.124、`STATUS.md`、
  `WB/HANDOVER.md`、`I10/`、`I11/`。

## 契约与文档

- `docs/contracts/knowledge.md` 升 **v6**：新增**提报语义**、**试用语义**（含「真的用上了」
  与读数自动来源）、对外接口一节补 2 条读取入口与 2 条操作入口与六条硬约束；
  v1–v5 的候选形状、状态流转、验证、发布、撤回口径**一字未改**。
- `docs/contracts/knowledge-api.md` 升 **v2**：新增 3.7／3.8 两个读取接口、
  4.3 提报、4.4 试用登记、4.5 四条操作接口的硬约束；路径数 8 → 10。
- `docs/contracts/knowledge-openapi.json` 重新导出（10 条路径）。
- `docs/contracts/README.md` 索引同步。
- `DEVELOPMENT.md` 版本行 1.123 → **1.124**，登记本轮。
- `docs/eval/one-agent-upgrade/STATUS.md` 与 `WB/HANDOVER.md`（第三十六轮）同步。
- 新建本包：`I10/DESIGN.md`（含第 3 节开工记录）、`I10/HANDOVER.md`、`I10/RESULTS.md`。

## 实施／行为验证／真实效果／独立审核（分开报告）

- **实施**：完成（代码 + 契约 + 台账 + 回归 + 界面入口）。
- **行为验证**：完成（离线回归，见上）。
- **真实效果**：**未测**——本轮不做付费真实模型评测（由所有者统一跑）；
  「模型在目录里选哪一条试用、真实会话里这套闭环是不是顺手」要等真实模型评测的读数。
- **独立审核**：**未发生**（人类第三方独立审核至今未发生）。

## 本轮未做

- 评测集 12→20 条并跑「父 Agent 自己动手 vs 派子 Agent」对照（阶段三／I00）。
- 角色级 Agent 拆分（须先有同任务双架构对照评测证明更优，沿用 M3 冻结门槛）。
- 自动提炼经验（提报是人工动作，不新增自动提炼的授权面）。
- 未部署、未推送。
