# 工作台与多身份包：交接记录

## 2026-12-11 第四轮：人批准留档的窗口级证据 + 修掉两个真实缺陷（当前；先于下方各段）

**做了什么**：只补证据，不扩功能面。知识发布与撤回此前**没有窗口证据**——
这两个入口按设计必须由人批准并留档，客户侧主体驱动不了（服务端按权限直接拒），
所以只能证"客户看不到批准按钮"，证不了"批准留档真的落下并且看得见"。

**怎么做的**：
- 一次性后台里加了一个**带"人批准"权限的本地身份**（`desktop/smoke_backend.py`）；
- 让一条经验候选在**另一个新任务**上验证通过——验证结论由产品从那次运行的
  交付检查算出来，不采信调用方自报"验证通过"；
- 窗口里真实走一遍：**批准发布 → 页面出现"人批准留档"（批准人／批准时间／依据）
  → 撤回 → 撤回留档也在**，并断言"已撤回是终点"的提示在页面上。
- 这段放在整轮流程的**最后**：带批准权限的身份能看到租户内全部东西，不能用它做"跨项目隔离"那段验证。

**读数**：Electron 扩展 smoke **30 屏、29 张不同**；工作台定向后端 46 passed；客户安全 HTTP 面回归 4 passed；
`npm run check`、OpenAPI 快照 `--check`、开发文档清单检查通过；全仓回归 **2019 passed**，1 failed（那 1 条失败是多进程文件锁：Windows 上并发写同一个锁文件被系统拒，**单独重跑与整文件重跑都通过（29 passed）**，属环境偶发，与本轮改动无关——本轮改动只落在客户端与文档，没碰被测的后端读写路径）。

**修掉的两个真实缺陷**：
1. 候选**已撤回**后界面仍给"批准发布"按钮，而后台对已撤回候选拒绝再发布
   （已撤回是终点）——按钮现在按真实状态给，撤回后不再提供发布入口。
2. 渲染层把提示条函数命名为 `alert`，在普通脚本作用域下会**覆盖浏览器原生 `window.alert`**；
   自动化为了压掉原生弹窗把 `window.alert` 置空时，界面自己的提示条会变成 "undefined"
   （此前截图里的提示条因此不可信）——已改名 `notice`。

**仍未验收，别当成完成**：任务级"批准后继续"的安全契约、客户安全的规划/启动入口仍缺；
对话回复页因发送会派发模型请求，仍未取窗口证据；真实客户数据联调与人类第三方独立审核至今未发生。

**下一步建议顺序**：①先补"客户安全启动"与"任务级决定"两条契约（先契约后代码，服务端事实源）；
②再按 UI-DESIGN §6 补齐剩余页面的窗口级验收；③按 `DEVELOPMENT.md` 第 2.6 节同步契约/版本/STATUS/HANDOVER；
④全仓门槛满足后再跑全仓回归。**不要**为此运行真实模型、开真实客户数据或自行拍板授权口径。

**运行命令**：先 `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe desktop/smoke_backend.py`
（独立终端），再 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765`、
`ONE_AGENT_UI_EVIDENCE=<本仓 WB/runtime-screens>` 下 `cd desktop; npm run smoke:ui`。
**每轮跑之前要先重启一次性后台**：它复用同一个临时目录，
上一轮写入的文件与已撤回的资料会带进下一轮（曾表现为"写入核对"等不到）。
仓库无远程地址，只做本地提交不推送。

## 2026-12-10 第二轮：窗口级验收扩到 26 屏（当前；先于下方各段）

**做了什么**：只补证据，不改产品行为。把此前"只有代码、没有窗口证据"的四个页面
做成可复现的界面级验收——任务修订、待决定与受控停止运行、交付核对与人的接受、
知识候选（客户身份看不到批准发布入口）。

**为此补的种子事实**（`desktop/smoke_backend.py`，一次性临时目录，不发模型请求）：
一条已交付的任务（走真实的建任务→建运行→走状态流转→建交付路径，产出真实交付记录与
"literal text check"检查结论）、一条等待人工决定的运行、一条指向该运行的经验候选。
**都走后台写入路径落库，不直接改表**；目录与资料随进程结束销毁。

**读数**：Electron 扩展 smoke **26 屏、25 张不同**（首尾同为身份页，本就相同），
证据在 `WB/runtime-screens/01..26-*.png`；`npm run check`、OpenAPI 快照 `--check`、
开发文档清单检查通过；工作台定向后端测试 42 passed。
**全仓回归读数见 STATUS**。

**新增的自动回归**：`tests/test_workbench_http_surface.py`（4 passed）——客户令牌访问内部流程入口（建规划任务、跑运行、起修复周期、复核自动化、理解尝试、知识发布等）一律 403；客户安全路径（任务级进度、决定投影、项目会话、资料、文件提案）不被误伤；白名单按路径形状判，不靠前缀碰巧相同。

**新发现并修掉的问题**：只等页面标题就开始点行，导致列表尚未加载就找不到目标行
（"row not found"）；另有一次把输入框的"值"当成页面文字来断言（textarea 的值
不在 textContent 里），两处都改成等真实内容出现。

**仍未验收，别当成完成**：任务级"批准后继续"的安全契约、客户安全的规划/启动入口仍缺；
对话回复页因发送会派发模型请求，本轮未取窗口证据；真实客户数据联调与人类第三方独立审核至今未发生。

**下一步建议顺序**：①先补"客户安全启动"与"任务级决定"两条契约（先契约后代码，服务端事实源）；
②再按 UI-DESIGN §6 补齐剩余页面的窗口级验收；③按 `DEVELOPMENT.md` 第 2.6 节同步契约/版本/STATUS/HANDOVER；
④全仓门槛满足后再跑全仓回归。**不要**为此运行真实模型、开真实客户数据或自行拍板授权口径。

**运行命令**：先 `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe desktop/smoke_backend.py`
（独立终端），再 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765`、
`ONE_AGENT_UI_EVIDENCE=<本仓 WB/runtime-screens>` 下 `cd desktop; npm run smoke:ui`。
跑完停掉临时服务。仓库无远程地址，只做本地提交不推送。

## 2026-12-10 OpenCode 接手后的即时交接（当前；先于下方各段）

**基线**：HEAD 仍是 `6e5d271`，Codex 的第二包增量全部**未提交**（Electron 客户端、
`src/apcore/workbench/{access,project_api,file_api,task_projection}.py`、工作台契约 v7、
UI-DESIGN 0.7、23 屏图集）。本轮改动同样未提交，接手者需先 `git status` 核对。

**本轮做了什么**：只做"证据与验收"，不扩功能面——
1. 修好 Electron 运行截图的证据链：原抓图不等待渲染刷新，多张截图实际是**上一屏旧帧**
   （相邻屏字节完全相同），已改为等待刷新后再抓，并断言相邻两屏截图必须不同；
   顺带修掉四个真实问题（Electron 表达式返回函数导致"对象无法克隆"、模板字符串换行
   造成页面脚本语法错误、文件列表未加载就点击、文件页只等标题不等内容）。
2. 补两条此前没有窗口证据的主流程：**项目文件写入**（预览→修改→差异核对→写入→回执→
   再读确认内容确实变了）与**资料撤回**（详情→撤回确认→回执显示"附件删除 1"），
   另补待决定与知识页空态断言。重跑结果：**16 屏、15 张不同**，截图在
   `WB/runtime-screens/`（01～16）。
3. `desktop/smoke_backend.py` 增加可丢弃的种子数据（一个绑了临时目录的项目、一份已登记资料），
   便于上述两条流程被真实驱动；不发送任何模型请求，临时目录随进程结束销毁。

**读数**：工作台定向后端测试 `42 passed`（`test_workbench_projects`、
`test_workbench_files`、`test_workbench_multi_identity`、`test_workbench_api_contract`）；
`npm run check` 通过；OpenAPI 快照 `--check` 与开发文档清单检查通过；
Electron 扩展 smoke 通过（16 屏）。**全仓回归正在跑**，结果见 STATUS。

**仍需开发，不能标完成**：任务级"批准后继续"没有安全契约（业务歧义必须由人更正范围/
来源并生成新修订、新计划、新运行，不能接成旧运行恢复）；任务创建后没有客户安全的
规划/启动入口（内部 `CreatePlanningJobRequest` 强制 `preauth_id` 与当前修订 ID，
不能把内部旋钮交给客户）；23 屏中仍有页面未做窗口级验收（对话回复、任务修订、
交付验收、停止运行、知识发布）。

**下一步建议顺序**：①等全仓回归读数并写进交付记录；②先补"客户安全启动"与
"任务级决定"两条契约（先契约后代码，保持服务端事实源）；③再按 UI-DESIGN §6 补齐
剩余页面的窗口级验收（对话、修订、交付、停止、知识）；④按 `DEVELOPMENT.md` 第 2.6 节
同步契约/版本/STATUS/HANDOVER；⑤全仓门槛满足后再跑全仓回归。
**不要**为此运行真实模型、开真实客户数据或自行拍板授权口径。

**运行命令**：先 `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe desktop/smoke_backend.py`
（独立终端），再 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765`、
`ONE_AGENT_UI_EVIDENCE=<本仓 WB/runtime-screens>` 下 `cd desktop; npm run smoke:ui`。
跑完停掉临时服务。仓库无远程地址，只做本地提交不推送。

## 2026-12-10 给 OpenCode 的即时交接（最新；先于以下历史段落）

**用户最新指令**：One Agent 第二包代码没有完成就继续开发；因本轮 token 将尽，现要求总结并交接给 OpenCode。接手时先完整读取仓库根目录 `AGENTS.md`、`DEVELOPMENT.md`，依版本清单读源文档，并核对本节与实际 Git 差异。保留全部未提交改动，不重复第一包全仓回归。现行顺序：WB 第一包已完成 → **第二包 Electron 继续编码及验收** → M5；Web 工作台暂缓。当前 HEAD 仍是 `6e5d271`，本批改动均未提交、未推送。

**本轮可复现结果**：工作台定向后端测试 `42 passed`（`tests/test_workbench_projects.py`、`test_workbench_files.py`、`test_workbench_multi_identity.py`、`test_workbench_api_contract.py`）；OpenAPI 快照 `--check`、开发文档清单检查、`npm run check` 和 `git diff --check` 通过（这些结果在本轮后续分页改动**之前**，分页后仅重新跑了 `npm run check`）。Electron 43 真正启动并通过新建的 `desktop/smoke_ui.cjs` 走通测试令牌登录→无目录项目→项目会话→核对草案→建 Task→切身份；六张运行截图在 `WB/runtime-screens/01-identity.png` 至 `06-switched-identity.png`。这是临时本机服务 `desktop/smoke_backend.py`、租户 smoke、临时数据目录；无模型请求/真实客户数据/生产写入。前一轮 CUA 窗口捕获只得桌面背景，现已由 Electron 自身 `capturePage` 取得实际渲染证据；不能再声称“二进制未下载”或“窗口无法取图”。

**最新未复验改动**：`desktop/main.cjs` 列表路由新增白名单 `after` 查询；`desktop/renderer/app.js` 给项目、会话、任务、待决定、资料列表加“加载更多”；`desktop/smoke_ui.cjs` 扩展到第二项目并断言不显示第一项目任务，新增 `06-isolated-project.png`，切身份截图改名 `07-switched-identity.png`。本轮已跑 `npm run check` 通过，但**扩展后的 Electron smoke 尚未运行**；刚启动的临时后台已停止。下一步先用新临时后台跑扩展 smoke，检查截图与 UI 错误，再补定向回归。截图目录旧 `06-switched-identity.png` 属上一次通过的基线，不要误当新隔离验证。

**关键代码地图**：`desktop/{main.cjs,preload.cjs,renderer/app.js,smoke_backend.py,smoke_ui.cjs}`；`src/apcore/workbench/{project_api.py,file_api.py,task_projection.py,access.py,views.py}`；`src/apcore/api.py`；`src/apcore/tasks/{models.py,api_models.py,service.py,store.py}`；契约 `docs/contracts/workbench-multi-identity.md`、`workbench-openapi.json`，设计 `WB/UI-DESIGN.md` 23 屏。已编码会话来源 Task、任务修订、交付核对与接受、文件提案、资料调取/撤回、知识页。浏览器可见不等于后端权限通过；测试身份须 `auth_required=True`，仅用管理员预签个人令牌，不走本机免鉴权。

**仍需开发，不能标完成**：任务级待决定只有事实、修订和受控停止；“批准后继续”没有安全契约。实际 `BusinessDecision` 只有币种和重复订单两类；`TaskStore._recovery_run` 明确拒绝业务歧义直接续跑。正确路径需人明确更正范围/资料、当前来源摘要和要求，生成新修订、新计划和新运行；`tests/test_business_decisions.py` 给出反例/正常路径。现有任务修订 UI 只编辑原话、目标、验收、限制，服务端会保留未编辑的 `required_checks`/来源引用，遇源文件更换仍可能过期。不要把“修订任务”伪装为已解决决定。另一大缺口是任务创建后没有客户安全的规划/启动入口；内部 `CreatePlanningJobRequest` 强制 `preauth_id`、当前 revision ID，不能把内部旋钮直接给客户或绕过授权。先补任务级安全预览/授权与计划摘要契约，再实现后端和 UI，保持服务端事实源；这是第二包闭环阻断项。

**下一步顺序**：①重跑扩展 Electron smoke 与 42 项定向测试，修复真实失败；②核对 23 屏设计与代码状态，补安全的待决定和任务启动契约/实现，证据与权限先于按钮；③扩展窗口级操作到任务修订、资料、文件写入、交付及失败态，截图和后端记录双重核对；④按 `DEVELOPMENT.md` 同步契约/版本/STATUS/HANDOVER，不能复用本段旧数字；⑤满足全仓门槛才考虑全仓回归。运行命令：先在独立终端用 `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe desktop/smoke_backend.py`（PowerShell 按环境变量语法），再以 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765`、`ONE_AGENT_UI_EVIDENCE=<本仓 WB/runtime-screens>` 运行 `cd desktop; npm run smoke:ui`。服务使用 8765，8000 当时被其他进程占用。测试完成停掉临时服务。没有部署、推送、真实模型调用或 MAEF Harness 源码改动的授权。

## 2026-12-10 第二包现行接续（覆盖下方 1.64 时点）

现行 DEV-ROOT 1.65、工作台契约 v6、UI-DESIGN 0.6、EXEC-ORDER 1.19；第一包完成 → **第二包 Electron 实施中** → M5。本批按所有者“代码先完成一批，再联调测试”顺序完成：`Task.origin_conversation_id` 与跨项目会话校验、工作台 TaskProgress 的原要求/目标/验收、任务修订安全包装（保留未编辑的来源证据）、交付核对/接受包装、Electron 身份/项目切换状态清理、任务草案确认、任务修订/停止、知识详情、资料原文调取/撤回确认和文件差异确认。OpenAPI 快照 28 路径。相关 42 passed，`npm run check`、快照 `--check`、`git diff --check` 通过；这不是全仓或 UI 验收。

测试环境：`desktop/smoke_backend.py` 使用临时目录、个人令牌、`auth_required=True`，默认 loopback 8765（8000 当时被其他进程占用），未发送模型请求。Electron 43 用 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765` 启动，系统列出 One Agent 工作台窗口，但当前 CUA 窗口捕获是桌面背景且激活失败，无法证明登录及 23 屏实际交互。以前“Electron 二进制未下载”的记载是历史，不再作为现行阻断。

下一步：先解决真实窗口捕获/交互，按 UI-DESIGN §6 用隔离测试身份逐屏核对身份、项目隔离、任务建立、资料与文件操作及失败态。任务级待决定的批准续跑另需安全契约：`TaskStore._recovery_run` 对 business_decision 明确要求修订任务/来源和新计划，不能把单一批准按钮接成旧运行恢复；现有 UI 如实提供查看、修订、停止，第二包不得标为审批闭环。不要为此运行真实模型或重跑第一包 2002 项全仓历史验证。验收时分别报告目标—契约—代码—证据、未测项、独立审核状态。

## 2026-12-10 第二包最新增量（优先于下方 1.63 记录）

现行 DEV-ROOT 1.64、工作台契约 v5、UI-DESIGN 0.5、EXEC-ORDER 1.19。新增 `src/apcore/workbench/task_projection.py` 和 `/v3/workbench/tasks/{task_id}/progress`、`/v3/workbench/decisions` 两条只读投影，桌面端新增资料上传撤回、待决定事实、文件差异确认；OpenAPI 快照现为 25 路径。工作台关联 39 passed，`npm run check`、快照 `--check`、文档清单检查通过。Electron 运行二进制下载无进展，窗口级检查未执行；不能把静态语法检查当 UI 验收。

下一步：补待决定的批准/拒绝服务端动作契约与按钮、任务草案确认链路，核对跨项目迟到响应和上传/文件写入窗口交互，再做 Electron 真实窗口证据。需要继续完善客户端测试与真实操作证据；当前不做全仓回归。首包 2002 passed 是历史基线，非本包结论。

## 2026-12-10 第二包实施接续（最新）

用户已明确按最新 23 屏 UI 开发，覆盖项目、多会话、可选本机目录，并核对后端 API 契约。现行 DEV-ROOT 1.63、EXEC-ORDER 1.19、工作台契约 v4、UI-DESIGN 0.5；第一包完成 → 第二包 Electron 实施中 → M5，M0–M4 结论不变。下面旧“待审核/尚未编码”是历史时点，不是当前状态。

本次基线 HEAD `6e5d271`，保留已存在的设计文档和 23 屏图集未提交差异；新增 `src/apcore/workbench/{project_api,file_api,access}.py`、项目台账与任务服务修订、新 `/v3/workbench/*` 路由、项目过滤任务列表、`desktop/` Electron 43 初版。已更新 `scripts/export_workbench_openapi.py` 和 23 路径离线快照，测试 10 passed，`npm run check`、快照 `--check`、`git diff --check` 通过。Electron 依赖已在本地安装，`node_modules` 被 `desktop/.gitignore` 排除，尚未完成窗口级操作/截图。

下一步按 UI-DESIGN 页面 ID 对照真实接口：先补任务级进度和决定投影及资料上传撤回、文件差异确认；再验证身份切换、跨项目隔离、失败态与全部关键页面。当前客户端仅有身份、项目、会话、任务、资料清单、文件预览、交付列表的真实数据初版；待决定/知识/草案仍占位。旧项目/线程接口仅给有批准权限主体，个人令牌走新工作台入口。定向测试通过不等于第二包完成；目标效果、真实客户联调、独立审核均未测。当前不启动全仓回归，因最小闭环仍未稳定。

## 2026-12-10 接续核对（第二包准备中，优先于下方交接时点的“下一步”）

**后续同日决定（现行）**：所有者已批准管理员预签个人令牌、桌面端不签发或沿用本机免鉴权身份、客户不调用内部流程入口而看任务级进度、最小界面验收范围；要求**真正开工编码前先审核整套界面设计**，并进一步明确项目内多会话、跨项目上下文隔离、可选本地目录与受控文件读写。现行候选为 [UI-DESIGN.md](UI-DESIGN.md) 0.4、[23 屏总览](ui-overview.png)、[逐屏图](ui-screens/)与[静态原型](ui-gallery.html)，含项目列表／新建／首页／无目录状态、不同项目和同项目会话、项目文件与写入核对、对话到 Task 草案及原决定／资料／交付页面；旧[单张风格参考](electron-ui-concept.png)只作历史。工作台口径契约为 v3（方向明确，**未实现**）。现有代码 Project.root 必填、旧未绑定项目线程回退仓库根、线程读取只按租户授权，不能直接给客户用。当前下一步是审核整套页面与项目/会话/文件/任务级进度/决定 API 缺口，再开产品代码；不按下方历史“先补响应、再开第二包”直接编码。现行 DEV-ROOT 1.62，EXEC-ORDER 1.19 未变；M0–M4 无影响。

接手时入口 DEV-ROOT 1.58、EXEC-ORDER 1.19；已核对 STATUS、第一包 DESIGN/RESULTS、工作台契约 v1 与实际代码。接手时 HEAD 为 `6e5d271`（比下方第一包 HEAD 多一次仅文档交接提交），工作区干净；本次新增第二包接续核对在 [DESIGN.md](DESIGN.md)，尚未修改产品代码、尚未运行第二包行为验证。第一包的 2002 passed 仅是历史基线，不能算第二包结果。

现行选择仍是 WB 第二包（Electron）。现有 `tenancy.authenticate` 支持 Bearer 与本机默认租户免鉴权，`service.issue_token` 要 `manage_tokens` 且可签可吊销的租户令牌，Electron 客户端尚不存在。内部流程写响应仍返回 `IntakeAttempt`／`PlanningJob`／`RepairCycle`／`SupervisionObservation` 等完整对象；第一包契约已列为缺口，未误写为已修。只读路由模型探针实际发现 `executeIntakeAttempt` 含 `dry/model_key/preauth_id`、`advancePlanningJob` 含 `dry/model_key/plan_id/preauth_id/revision_id`，不能靠 Electron 隐藏字段解决。

本次无真实模型调用、无生产数据、无部署或推送；独立审核与真实客户联调仍未发生。交付前复核开发规约版本、实际差异与新证据。下方的“HEAD 应为 5bf4206 / 工作区干净”仅是交接提交前的历史基线。

> 写给接手本仓的下一个开发 Agent（当前是 Codex）。本文只作指针与约束，
> 事实以本文列出的源文档和实际代码为准；本文与代码冲突时以代码与源文档为准，
> 并按 `DEVELOPMENT.md` 第 2.6 节把差异同步回来。
> 记录时间：2026-12-10；对应提交：`5bf4206`（本地提交，**仓库无远程地址，未推送**）。

---

## 一、接手前必须做的三件事

1. **完整读根目录 `AGENTS.md` 和 `DEVELOPMENT.md`**（`DEVELOPMENT.md` 是顶层规约兼文档导航，
   现行版本 1.58）。`AGENTS.md` 里写明"先完整读取仓库根目录 AGENTS.md 并依其执行"，
   很多工具默认不读 `AGENTS.md`，**需要在工具的项目指令或初始任务里显式加上这一句**。
2. **按 `DEVELOPMENT.md` 第 2.1 节的现行版本清单打开源文档**，核对文档 ID 与修订号，
   不要凭文件名日期或"待审核"字样判断授权与状态。核心要读：
   - `docs/eval/one-agent-upgrade/M1/CLOSURE.md`（EXEC-ORDER 1.19）：**现行执行顺序**，优先于任何历史建议顺序。
   - `docs/eval/one-agent-upgrade/STATUS.md`：统一进展入口。
   - `docs/contracts/workbench-multi-identity.md`：**本包对外口径契约 v1**（业务语义以此为准）。
   - `docs/eval/one-agent-upgrade/WB/DESIGN.md`（开工记录）与 `WB/RESULTS.md`（交付记录）。
3. **看实际 git 状态**：`git status` 与 `git log --oneline -5`。当前应干净，HEAD=`5bf4206`。

## 二、基线与读数（可复现）

| 项 | 读数 |
|---|---|
| HEAD | `5bf4206 feat(workbench): 工作台与多身份包第一包（后台多身份口径 + 上传同意凭据）` |
| 工作区 | 干净，无未提交改动，无临时文件残留 |
| 全仓回归 | `.venv\Scripts\python.exe -m pytest -q` → **2002 passed in 972.57s**（一次干净运行，零失败零跳过） |
| 文档检查 | `.venv\Scripts\python.exe scripts\check_development_docs.py` → **PASS** |
| 接口快照防漂移 | `.venv\Scripts\python.exe scripts\export_workbench_openapi.py --check` → **PASS** |
| 本包新增回归 | `tests/test_workbench_multi_identity.py`（23 项）＋ `tests/test_workbench_api_contract.py`（5 项） |
| 模型调用 | 本包**未开跑任何真实模型调用、未消耗额度**、未部署、未推送、未访问生产数据 |

读数写在 `WB/RESULTS.md` 第四节。

## 三、第一包做成了什么（业务口径）

这一包只做**后台多身份口径 + 上传同意凭据**，**不含界面**。面向用户的可感知结果是：

1. **每件事都带归属**：任务、理解会话、上传材料从创建起就记着"哪个租户、哪家企业、哪个群、哪个人"。
2. **可见性只有一处口径**（`ownership.visible_to`）：
   - 带"人批准"权限的主体 → 同租户内**可见全部**；
   - 其他主体 → **只看得见自己创建的**；
   - 历史数据没标归属 → **只有带人批准权限的看得见**（不做猜测式放开）。
   - 显式要内部视图（`view=internal`）**也要人批准权限**，没有就 403；不传 `view` 则按身份自动判定；
     `view=client` 任何身份都能要。
3. **两种视图**：完整视图给内部专家；对外视图（瘦模型）只表达业务口径——**结论档位、执行档位**，
   内部旋钮（模型名、预算档、工具名、落盘路径、内容哈希、来源定位指针）**不进对外视图**。
   档位映射由平台维护（`config/budgets.yaml` 的 `tiers`），匹配不上显示"未标注档位"，**不猜**。
   **读响应和写响应都裁剪**（写响应已覆盖任务、运行、交付物、理解草案四类）。
4. **看不见的东西也动不了**：挂在任务／会话／运行／交付物下的 **56 处入口**都先按归属校验，
   看不见按 403 拒（改任务、起停运行、计划与规划任务、修复周期、接续与启用接续、复核自动化、
   代码检查、复核任务、验收交付物、理解草案的读与确认、会话尝试）。
5. **客户材料上传必须带同意凭据三要素**：谁同意、依据什么、范围多大。**缺一直接拒，文件不落盘、记录不落库**。
   附件在线留存 3 年；**撤回即删**并留删除回执（分别记正文数 0 与附件数；**撤几次留几张，互不覆盖**）；
   同意与撤回记录长期保留；调取原始内容留痕；上传挂任务时校验该任务可见。
6. **没有新增数据库表、没有改 `user_version`、没有改租户隔离模型**；任务与理解会话加了归属字段，
   运行与交付物从任务派生归属。

## 四、代码地图

新增：

- `src/apcore/workbench/ownership.py` — 归属三层（企业/群/人）、**可见性唯一判据** `visible_to`、
  集中裁剪清单 `INTERNAL_ONLY_FIELDS`、视图判定 `resolve_view`、`require_visible`。
- `src/apcore/workbench/views.py` — 双视图与档位（`task_view` / `run_view` / `delivery_view` / `session_view` /
  `draft_view`）。
- `src/apcore/workbench/uploads.py` — 同意凭据、留存、撤回即删与删除回执、调取留痕。
- `src/apcore/workbench/api_models.py` — 上传请求体与视图模型。
- `scripts/export_workbench_openapi.py` + `docs/contracts/workbench-openapi.json`（12 条路径离线快照，`--check` 只核对漂移）。

改动：

- `src/apcore/tasks/{models,store,service,api_models,intake_sessions}.py` — 归属写入、列表服务端过滤、越权 403、56 处写路径校验。
- `src/apcore/api.py` — 既有 8 条只读路径新增 `view` 参数；新增 6 条 `/v3/uploads/*`；写响应裁剪。
- `src/apcore/knowledge/workbench.py` — `visible_to` 转调新单一入口，**对外语义一字未改**。
- `src/apcore/tenancy.py`（`Tenant.company`）、`config/tenants.yaml`、`config/budgets.yaml`（`tiers`）。
- 4 项既有测试**只改读身份的权限范围**（补人批准权限），不改测试要验的那件事——依据见 `WB/RESULTS.md` 5.1。

## 五、必须守住的不变量（接手后别改坏）

- **可见性只有一处判据**。任何新入口的可见/不可见判断都走 `ownership.visible_to`／`require_visible`，
  不要另起一套（例如"同群就可见"这种放宽目前是**未决**，见第七节）。
- **写路径与读路径一样判**：新加的写入口必须先按归属校验，否则"我的事／客户的事"只在读时分开。
- **对外视图不得含内部旋钮**；新增对外字段要先对照 `INTERNAL_ONLY_FIELDS` 核对。
- **档位不猜**：映射不上就是"未标注档位"。
- **上传缺同意凭据 → 直接拒且不落盘不落库**；撤回回执**每张各留各的**，不得覆盖。
- **判定层不采信被测对象自评**；缺测写 `null`／未知，**不写 0**。
- **发布与撤回都要人批准**，批准人／时间／依据留档。
- **M4 边界不变**；冻结件 `M4-CASES.json` 不改。

## 六、环境与命令（含本机坑）

- Python 走仓库内 `.venv`：`F:\projects\oneagent\.venv\Scripts\python.exe`；设 `PYTHONDONTWRITEBYTECODE=1`。
- **凭据只从环境变量取，不落盘**；`.env` 已在仓库（勿提交、勿外传）。
- **PowerShell 下复杂引号（尤其含中文与嵌套引号）容易失败**：本轮多次因引号报错，
  改用**临时 `.py` 脚本文件**执行（放在 `C:\Users\<user>\AppData\Local\Temp\opencode\`），改完即删。
- **PowerShell 控制台显示中文会乱码，但文件内容正常**——用 `python -c` 以 `utf-8` 读文件核对，
  不要凭控制台输出判断文件是否损坏。写文件一律 `encoding="utf-8"`，**不带 BOM**。
- **提交信息**同样建议先用 `open(..., encoding='utf-8')` 写消息文件，再 `git commit -F <file>`。
- 仓库 `.gitattributes` 统一 `eol=lf`，`git status` 里的 CRLF 警告属正常。
- **跑全仓回归前先清掉残留 pytest 进程**（两个并发回归会互相干扰存储与临时目录，读数不可信）：
  `Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*pytest*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }`
- 全仓回归约 16 分钟，**放后台跑**，不要在前台等待。
- 仓库**无远程地址**：只做本地提交，**不推送**。

## 七、待所有者（用户）决定的事项——不要替用户拍板

按建议处理顺序：

1. **内部流程型写入口的响应裁剪**（规划任务、修复周期、理解尝试、监督观察）——**建议在开第二包前先补掉**，
   这些写响应目前仍带内部旋钮，已在契约里写明是已知缺口。
2. **Electron 客户端（第二包）**：多身份令牌怎么签发、怎么进工作台；界面验收口径。
3. **档位对应**："精细"档到底对应哪个模型与预算档案（现在只有快速／标准两档，无"精细"）。
4. **历史记录归属要不要补录**（现在标"归属未标注"，**没有认领入口**）。
5. **同群是否放宽可见性**（现在默认最紧，群只作归属与筛选维度）。
6. **撤回上传是否也要"批准人／批准时间／依据"三要素**（现在按"上传者本人可撤回"实现）。

用户明确说过：**不要用内部编号和术语回复，要用需求和业务口径回答，先给答案**。
回复与文档都按这个口径写。

## 八、明确没做的（如实登记，别当成已完成）

- Electron 界面本体（属第二包）、登录与身份签发、群与外部聊天平台绑定、派生事实采集。
- "不出境"不是代码能单独保证的：代码只保证不主动把内容发往境外地址，供应商是否留存与用于训练属采购与合同层面。
- **客户视图的真实联调**未做（需真实客户数据与真实人员，**另需授权**）。
- **人类第三方独立审核至今未发生**。
- **独立 Agent 复核**：第一轮（全面逐条对照）在运行途中被**服务商 Token Plan 额度上限**打断、未产出报告；
  第二轮限长复核报出 6 条口径（3 条不通过、1 条部分不通过），**已逐条修并补回归**（处理记录见 `WB/RESULTS.md` 5.2）。
- 目标效果（真实客户场景）**未测**——验收分层如实记为：实现完成／行为验证通过／目标效果未测／独立复核部分。

## 九、下一步的顺序与退出条件

现行顺序（EXEC-ORDER 1.19）：**第一包（已完成）→ Electron 工作台第二包 → M5（位置"丙"）**。

**第二包开工前**：

1. 先补第七节第 1 项（内部流程型写响应裁剪），补完跑相关回归并更新 `WB/RESULTS.md` 与契约的"已知缺口"一节。
2. 在 `WB/DESIGN.md` 追加第二包的**开工记录**（按 `DEVELOPMENT.md` 第 3 节模板：目标、架构归属、契约、
   现状证据、验收、权限；顺序版本与选中的执行项编号也要写）。
3. 开工记录写完再改代码。

**验收纪律（对所有后续包同样适用）**：

- 每包都要有**目标—契约—代码—验收证据**的映射；未验证项明确列出，不合并成"通过"。
- 行为验证只写**离线自建测试**的真实读数；目标效果没测就写"未测"，**不写 0、不写推测值**。
- 判定层不得采信被测对象自评。
- 交付前跑：`pytest -q`（后台）、`scripts\check_development_docs.py`、`scripts\export_workbench_openapi.py --check`
  （改过接口就必须重导快照，否则回归直接失败）。
- 文档同步按 `DEVELOPMENT.md` 第 2.6 节主动完成；**上下文将耗尽或移交前先落盘**（聊天总结只是指针）。

## 十、禁止事项

- **不擅自部署、不推送、不开跑真实模型调用（不消耗额度）、不做真实外部写入。**
- 不改 M0–M4 的目标、契约、验收与判定读数；不改租户隔离模型；不新增数据库表、不改 `user_version`。
- 不删既有测试来让回归变绿；旧测试与新口径冲突时**只改读身份的权限范围并登记依据**。
- 不把"没测"写成"通过"，不把"实现完成"写成"目标达成"。
