# 工作台与多身份包：交接记录

## 2026-12-17 晚 第四十轮：两个工作目录合并成一套（当前；先于下方各段）
**发生了什么**：所有者原话「**One Agent 有 2 个工作目录，我希望合并在一起，不要再分开，
避免时间太久合并成本提高**」。上一轮（第三十九轮）把"没绑目录不卡住"落成"落默认目录＋随时可迁"，
而"迁"当时定的是**复制**（源目录保留）——两条合起来就是**两个目录并存**：同一份产物在磁盘上
两处各有一份，每多一次这样的操作以后合并成本就更高。所以这一轮是**把口径合成一条**。
**本轮性质**：**改了产品代码**。

**接手的人按这个答（结论摘要）**：
- **一个项目只有一个工作目录**：登记了就用它；没登记就用用户目录下的默认位置
  （`文档/One Agent/<项目名>`）——**这个位置就是它的工作目录**，不是"另一套"。
- **换位置是搬家，不是复制**：把现有内容**移动**过去；目标已有的同名文件**不覆盖**、
  跳过并如实报给用户；源目录搬空后**删掉**——磁盘上永远只有一份产物。
- **登记的目录不在盘上了 → 在同一个路径重新建起来**（不另开一处），照常干活并告知用户。
- **告知与目录准备同一次算出**：目录刚被重建好时，事后再看就是"一切正常"，
  主人就不知道刚才那个目录被删过又被建回来了。
- **被替换的旧口径**：v49 第四十八节标题与 v50 导语的「只有一个概念、**两种取值**」→
  「一个项目只有一个目录」；v50 第 49.2 节的「目录没了→**落默认产物目录**」→
  「**在原位重建**」；v50 第 49.2 节的「**复制**过去、源目录**保留**」→「**搬家**、原位置不留副本」。
- **仍然成立**：「绝不落在产品仓库根」、「没绑目录不卡住」（不卡住 ≠ 有两个目录）、
  「不许抢别个项目已登记的目录」、「客户自己的文件在哪」是另一回事。

**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v51**（新增第五十节 50.1–50.5），
`docs/contracts/README.md` 索引同步；`DEVELOPMENT.md` 升 1.128；离线 OpenAPI 快照重导出（44 条路径）。

**读数**：改写回归 `tests/test_owner_decisions_2026_12_17.py`（新增「一个项目只有一个目录」
「两套说法作废」，迁移用例改为搬家）、`tests/test_workspace_resolution.py`（目录没了→原位重建）、
`tests/test_workbench_projects.py`（告知断言改「工作目录」）；前端 `typecheck` 与 `vite build` 通过；
`scripts/check_development_docs.py` **PASS**、`tests/test_development_docs.py` **9 passed**；
全仓回归读数见 `docs/eval/one-agent-upgrade/I13/RESULTS.md`。

**本轮明确不做**：历史项目在 `文档/One Agent/` 下已有目录的**人工归并**（本轮只保证往后不再产生
第二份，哪一份为准要人定）、阶段三评测集（I00）、角色级 Agent 拆分。

**未做**：**未部署、未推送**；所有者尚未亲自在界面上复测；真实客户数据联调与人类第三方独立审核至今未发生。



## 2026-12-17 第四十轮：裁决一改写（派不派由 Agent 自判）＋ 修复合并轮的回归（当前；先于下方各段）
**发生了什么**：所有者 2026-12-17 晚两条——①「我不认为开子 Agent 是要给到用户来决定的，
而是 Agent 自己来决定，有之前我们探讨过的几个触发条件」；②「关于马拉松话题的这个问题，
究其原因是因为什么才导致这个结果的呢……你可以借鉴一下（OpenCode 的做法），以此来优化 One Agent」。
**本轮性质**：**改了产品代码**（裁决一改写 ＋ 对话轮补上委派入口 ＋ 修复合并轮引入的回归）。

**查证（运行记录，不靠推断）**：2026-12-17 下午「我今年要跑广州马拉松，你告诉我我应该怎么穿搭」
那一轮：**0 次委派**；51 次模型调用全是同一个模型；103 次工具调用里 **51 次返回内容与之前完全相同**
（18 组重复）；**没有交付答案**（14:08:45 界面超时，后台连续 27 次 `TimeoutError`）。
原因一：对话那一轮的只读联网工具集**里没有委派入口**——"该派就派"执行不了。
原因二：上一轮（合并工作目录）把工作目录口径改成三个返回值，调用处还按位置取 →
后台线程抛 `IndexError` 死掉 → 这一轮永远停在「进行中」。

**接手的人按这个答（结论摘要）**：
- **要不要派子 Agent，由 Agent 自己按触发条件判断**：能拆成独立、边界清楚、能单独验证的子任务
  （或其中一块要查很多资料、自己做会撑爆）就派；小到一步做完、派出去更慢、关键信息只在手上就不派。
  **界面里没有这个开关**（决定权在 Agent，触发条件每轮进系统层）。
  **用户明说"不要派"就不派**、**明说"要派"就得派**——那是服从用户的要求，不是把决定权交出去。
- **对话那一轮也有委派入口**（Plan 模式仍然不委派）；角色仍从**受控选项目录**里选
  （只读角色自动放行，会改文件的角色要人点头）。
- **这一轮不会永远停在「进行中」**：后台执行里出的任何错都落到终态（"执行失败"＋原文）。

**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v52**（新增第五十一节"派不派由 Agent 自判"、
第五十二节"这一轮不会永远停在进行中"；第四十九节第 49.1 节与第十五节第 15.1／15.7 节点名改写），
`docs/contracts/README.md` 索引同步；`DEVELOPMENT.md` 升 1.129。

**读数**：新回归 `tests/test_service_background_failure.py` **1 项全过**（撤掉护栏时该用例失败）；
改写回归 `tests/test_owner_decisions_2026_12_17.py`、`tests/test_workbench_tool_autonomy.py`；
定向合跑 **61 项全过**；**全仓回归 `pytest tests -q` 2416 passed、8 failed、5 errors**（17 分 31 秒）——
那 8 项失败与 5 个错误**全部是改动前既有的**，与基线逐项相同，**本轮没有新增失败**；
此前会挂死的 `tests/test_sdk.py::test_local_client_runs_and_waits` 现在**通过**；
`scripts/check_development_docs.py` **PASS**、`tests/test_development_docs.py` **9 passed**；
详见 `docs/eval/one-agent-upgrade/I13/RESULTS.md` 第 5 节。

**本轮明确不做**：**子 Agent 后台并行**；同一次复盘列出的其余优化项（搜索多源与故障转移、
"结果没变化"的重复调用熔断、收尾保底、压缩改模型摘要、系统层注入当天日期、超时后回填后台结果）
——**等所有者圈定范围**；阶段三评测集（I00）、角色级 Agent 拆分。

**未做**：**未部署、未推送**；所有者尚未亲自在界面上复测；真实客户数据联调与人类第三方独立审核至今未发生。



## 2026-12-17 第三十九轮：所有者的四条裁决（上一轮）
**发生了什么**：所有者 2026-12-17 直接给了四条裁决，四件都是"产品现在做不到、但主人希望它做到"的事：
①**派子 Agent 默认化**（参考 OpenCode：主 Agent 主动派子 Agent，不自己一口气干完；用户明说"不要派"
就不派、明说"要派"就得派）；②**没绑目录不卡住**（落默认产物目录＋告知＋随时可迁）；③**不存在文件按责任分流**
（人指定→交人／LLM 指定→产品自修）；④**服务商与 LLM 报错原样透出**。
**本轮性质**：**改了产品代码**（四条各有落点）。

**接手的人按这个答（结论摘要）**：
- **默认派子 Agent**：默认按 OpenCode 口径主动派（独立、边界清楚、能单独验证的子任务就派）；
  **用户明说"这一轮不要派"就不派**（产品会拦住这次委派，不静默换个角色继续干），明说"要派"就得派；
  角色仍从**受控选项目录**里选（客户不注册角色；只读角色自动放行，会改文件的角色要人点头）。
- **没绑目录不卡住**：产物落在用户目录下的默认产物目录（`用户目录/文档/One Agent/<项目名>`），
  **照常干活**，并**告知**「落在哪儿、怎么迁」；用户想迁有**换/绑目录**入口，默认目录里的文件**复制**过去
  （同名不覆盖、源目录保留）；**绝不落产品仓库根**这条原则不变。
- **文件缺失按责任分流**：**人点名指定**的路径读不到 → 说清"这是你指定的路径"、交人决定，不静默改路径；
  **执行中自己指定**的路径读不到 → 产品自己修（唯一候选时自动改用并说明改用了哪个，**有歧义不猜**、
  只把候选列出来）。
- **报错原样透出**：服务商与模型的**原始报错**必须出现，分类只作附加信息；停下时给主人看的那句里也有原文。
- **被替换的旧口径**：上一轮（v49 第四十八节）「**目录没了＝明确拒绝**」**作废**——现为
  「落默认产物目录＋告知＋随时可迁」；契约第四十八节已相应改写并点名。

**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v50**（新增第四十九节 49.1–49.8），
`docs/contracts/README.md` 索引同步；`DEVELOPMENT.md` 升 1.127；离线 OpenAPI 快照重导出（44 条路径）。

**读数**：新回归 `tests/test_owner_decisions_2026_12_17.py` **18 项全过**；改写回归
`tests/test_workspace_resolution.py`（按新口径重写 5 项）与 `tests/test_workbench_projects.py`
（旧"未绑目录被 403"用例改写）；前端 `typecheck` 通过；**全仓回归 `pytest tests -q`
2411 passed、8 failed、5 errors**（22 分 07 秒）——**8 项失败与 5 错误全部是改动前既有失败**，
上一轮读数里的另 2 项失败是本轮暴露的真问题并已当场修掉（离线 OpenAPI 快照过期→已重导出；旧回归与新口径冲突→已改写）；
`scripts/check_development_docs.py` **PASS**；详见 `docs/eval/one-agent-upgrade/I13/RESULTS.md`。

**本轮明确不做**：阶段三评测集（I00，仍卡所有者四条裁决）、角色级 Agent 拆分、
契约第 198／236 行历史条款原文的改动。

**未做**：**未部署、未推送**；所有者尚未亲自在界面上复测这四条；真实客户数据联调与人类第三方
独立审核至今未发生。


## 2026-12-16 第三十八轮：工作目录口径统一，消灭"落到产品仓库根"这条落点（上一轮）
**发生了什么**：所有者 2026-12-16 问「One Agent 是不是有 2 个工作目录、需不需要／能否合并」。
查证结论：**只有一个概念、两种取值**（项目目录／默认产物目录 `用户目录/文档/One Agent/<项目名>`）；
运行数据根（发行版 `%USERPROFILE%\.one-agent`、开发期仓库 `.agent`）是**产品自己的数据**，
不是工作目录，**不合并**。顺手查出一条**真缺陷**：早先有几处判"项目目录可用"写成
`Path(project.root).is_dir()`——项目没登记目录时这个值是**空串**，而 `Path("")` 在 Windows 上
解析成**进程当前所在目录**（已实测＝`F:\projects\oneagent-ui`），于是工作目录会算成
**产品仓库根**（开发期）或安装目录（发行版）。
**本轮性质**：**改了产品代码**（口径统一 ＋ 第三条落点消除 ＋ 一处口径冲突改正）。

**接手的人按这个答（结论摘要）**：
- **产物落在哪**：绑了目录用项目目录；没绑目录用用户目录下按项目区分的默认目录。
  **任务就在这个目录里干活**——两者同源，不再各写各的。
- **客户自己的文件是另一回事**：没绑目录的项目**读不到**客户目录里的文件（建任务时的"调取材料"
  就是这一类）→ **明确拒绝**，界面说的是人话。
- **第三种落点消除**：项目在、目录已不在盘上（被删掉／被改名）→ **明确拒绝**，
  不许把空目录当"没项目"再退到程序当前所在目录（开发期那就是产品仓库根）。
- **改正的一处冲突**：`tasks/service.py::_workspace` 原按"必须有项目目录"拒绝未绑目录项目，
  与契约第 21.4 节及既有回归 `test_project_without_a_folder_uses_the_default_workspace` 冲突，
  现改为与产物落点一致（未绑目录项目在默认产物目录里一路跑到交付）。
- **被替换的旧说法**：上一轮我口头说「任务侧五处应改为拒绝未绑目录项目」**作废**，
  正确口径是「**与产物落点一致**」。
- **两处历史条款按 v49 第 48.3 节分两句读**（**原文未改**，要不要改由所有者拍板）：
  契约第 198 行「root 空表示无目录，不能读写文件或开工具」、第 236 行「未绑定时文件读取／写入／命令都禁用」。

**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v49**（新增第四十八节 48.1–48.6），
`docs/contracts/README.md` 索引同步；`DEVELOPMENT.md` 升 1.126。

**读数**：新回归 `tests/test_workspace_resolution.py` **11 项全过**；既有守门人
`tests/test_workbench_auto_push.py` 等 **49 项全过**；前端 `typecheck` 通过；
**全仓回归 `pytest tests -q` 2393 passed、8 failed、5 errors**（30 分 37 秒）——**那 8 失败与 5 错误
全部是改动前既有失败**（两组"进程中途退出"恢复用例的子进程 `PYTHONPATH` 只给 `src`、拿不到
`site-packages`；MCP 演示服务器起不来），**已用 `git stash` 撤掉本轮改动逐条对照基线，结果完全相同**；
`scripts/check_development_docs.py` **PASS**；详见 `docs/eval/one-agent-upgrade/I12/RESULTS.md`。

**本轮明确不做**：阶段三评测集（I00，仍卡所有者四条裁决）、角色级 Agent 拆分、界面新功能。

**仍未验收**：所有者尚未亲自在界面上复测；真实客户数据联调与人类第三方独立审核至今未发生；
**未部署、未推送**；付费真实模型评测由所有者统一跑。


## 2026-12-16 第三十七轮：评测集设计与最佳实践调研落盘（研究轮）（上一轮；先于下方各段）
**发生了什么**：所有者 2026-12-16 要求就「One Agent 的核心目标主旨 + 我们建立评测集要达到的
目标」做外部调研——评测集的好论文与最佳实践、哪些值得借鉴。本轮用**五角色研究团队**
（PM 拆解 → Expert 领域深挖／Explorer 跨学科反直觉 → Critic 批评复核 → Synthesizer 合成）
做完，**只出文档、没改一行产品代码**。
**本轮性质**：**未改产品代码**（外部证据调研 ＋ 文档落盘 ＋ 文档清单同步）。

**产出**：`docs/research/2026-12-16-评测集设计与最佳实践调研.md`（文档 ID `EVAL-SET-RESEARCH` 0.1；
12 章 ＋ 105 条参考文献 ＋ 「本次调研未做的事」）；`DEVELOPMENT.md` 升 1.125、版本清单新增一行；
`STATUS.md` 同步。**上游共享报告在 `.scratch/research/`（`.gitignore` 已排除，不入库）**。

**接手的人按这个答（结论摘要）**：
- **最该先补的不是「题」，是「判据可信」与「结论形式」**（⚠️）：主流基准审计 10 个里 7 个结果有效性
  不合格、7 个任务有效性不合格、相对误差最高 100%；OpenAI 用 93 名开发者／1,699 条样本剔除了
  **68.3%** 的样本；**判断类任务没有自动 oracle**，等价物是「人工黄金交付样例 ＋ 关键判据点清单 ＋
  假交付变异体」。
- **20 条、每题跑 1 次的同任务对照只能证伪、不能证成**（⚠️／🔬）：真实检出概率 15.1%／58.4%／53.2%／97.9%；
  量表内部一致性 0.39→0.51、相对误差 78.3%→69.8%；**「A 优于 B」「两者差不多」「拆子 Agent 更好」
  这三类结论这次都拿不出来**。建议改成「是否达到事先写死的委托标准」的合格判定形式。
- **扩到 20 条提高的是题目层面信息量，不提高单次运行可重复性**（⚠️）；成本改按「每解决一题」记账。
- **被复核推翻并已改正的两处**（原说法 → 替换后的说法）：①「≥6 个方向一致的不一致对才显著、且不一致对
  越多越难显著」→ **方向讲反了**（9:1 的 10 个不一致对 p=0.0215 已显著、5:1 时 p=0.219 不显著），
  那条规则是真实拒绝域的更严子集、**只漏报不误报**，故原检出概率表是**下限**；
  ②「每题平均测量误差 14.1%→10.9%」→ **推不出来**，应为 78.3%→69.8%，且「所以适合做合格判定」
  这一步逻辑不成立。
- **本轮重大保留**：引用的基准判据几乎全是**自动判定**，我们的题是**判断类**——这条迁移假设
  **一次也没被检验**；我们的**委托标准不存在**，**裁判—人评一致率是 0 项测量**。
- **引用纪律**：每条外部结论附**实际抓取到的** URL ＋ 访问日期；**实抽 21 条、37 个编号题录零差错、
  无致命级引用问题**；查不到的一律写「没查到／未核实」，**未编造引用**。

**待所有者裁决四件事**：①委托标准与阈值由谁写；②结论形式是否改成合格判定；③判据验收是否从三点
扩成「三点 ＋ 四项补充检查」；④重复次数是否在下一轮口径修订里放开。

**读数**：`scripts/check_development_docs.py` **PASS**；`tests/test_development_docs.py` **9 passed**
（14.81 秒）。本轮未改产品代码，全仓回归读数沿用上一轮 **2395 passed／0 failed**。

**下一步**：阶段三（I00：评测集 12→20 条并跑「父 Agent 自己动手 vs 派子 Agent」对照）**等上述四条
裁决后再开工**——①与②直接决定结论写成什么形式、③决定判据要多严、④决定能不能做顺序平衡。
已核实的现状：`I00/cases.json` 仍 12 条；`M1/READINESS.json` 显示 12 条目标效果**全部「未评估」**
（从未跑过真实模型）；`src/apcore/eval/task_readiness.py` 把「正好 12 条、编号固定、覆盖 G01–G08」写死，
**扩到 20 条须一并改这处口径、其回归、样本目录检查与对应契约**。

## 2026-12-16 第三十六轮：经验闭环（提报 → 试用 → 验证 → 发布 → 撤回）（阶段二）（上一轮；先于下方各段）
**发生了什么**：所有者 2026-12-16 拍板的「下一阶段三件事」之第②件落地——
知识层从「只有验证与发布」补成**闭环**：**提报 → 试用 → 验证 → 发布 → 撤回**五段
在产品里真的跑得通，界面上也有入口。
**本轮性质**：**改了产品代码**（知识层＋能力目录＋执行器＋交付检查钩子＋工作台界面
＋回归＋契约＋台账文档）。

**口径（接手的人按这个答）**：
- **提报是人工动作**：要人点头（`approve` 范围），模型与客户端触发不了；做法要人自己写。
- **来源要追得到已记录的事实**：指不到就不入库（失败证据写进已证伪清单，只追加）；
  **来源留空时产品兜底**——取该任务最近一次**已结束**的运行（没跑完的运行不当来源）。
- **范围由产品算**：范围＝来源任务所属的项目；调用方不能自己写范围。
- **试用是显式指派**：人把候选交给某个任务；**这次试哪一条由模型在目录里选**
  （固定选项集，不许临场组装）。
- **试用五道门**：候选存在、没处在生效的撤回之下、处于「已提出／已评估」、
  试用任务存在、**试用任务不等于候选自己的任务**、试用任务的项目在候选适用范围之内。
- **正文是快照**：登记试用与采用事实各留一份建议原文与摘要。
- **读数由产品自己算**：交付检查有结论之后由产品补记（通过／未通过／未知）；
  **缺测记未知**，不冒充通过；补记失败不掀掉交付结论。
- **撤回即刻生效**：撤回之后不再有新的试用、不再进新的模型/工具派发；历史一概保留。
- **已评估的候选可以再试一次**：只追加读数，不再改状态。

**落点**：`src/apcore/knowledge/{trials,validations}.py`（新）、
`src/apcore/knowledge/{registry,workbench,sources,api_models}.py`、
`src/apcore/api.py`、`src/apcore/capabilities.py`、
`src/apcore/tasks/{planner,orchestrator,service}.py`、`src/apcore/verification/automatic.py`、
`desktop/main.cjs`、`desktop/ui/src/store/workbench.ts`、`desktop/ui/src/pages/knowledge.tsx`。
**契约**：`docs/contracts/knowledge.md` 升 **v6**（新增提报、试用、读数自动来源三段语义；
对外接口新增 2 条操作入口与 2 条读取入口）、`docs/contracts/knowledge-api.md` 升 **v2**
（接入手册，10 条路径）、`docs/contracts/README.md` 索引同步。
**读数**：新回归 `tests/test_knowledge_experience_loop.py` **27 项全过**；
`tests/test_knowledge_api_contract.py` 4 项全过；前端 `typecheck` 与 `build` 通过；
**全仓回归 `pytest tests -q` 2395 passed、0 failed**（24 分 43 秒；阶段一与阶段二两个包的
未提交差异一起跑；输入清单与三问见 `I10/RESULTS.md`）；
`scripts/check_development_docs.py` PASS。
**本轮明确不做**：评测集 12→20 条并跑「父 Agent 自己动手 vs 派子 Agent」对照（I00）；
角色级 Agent 拆分（须先有双架构对照评测证明更优）；自动提炼经验（提报是人工动作）。
**仍未验收**：所有者尚未亲自复测本轮；真实客户数据联调与人类第三方独立审核至今未发生；
**未部署、未推送**；付费真实模型评测由所有者统一跑。


## 2026-12-16 第三十五轮：受控选项目录与角色运行时化（阶段一）（先于下方各段）
**发生了什么**：所有者 2026-12-16 拍板的「下一阶段三件事」之第①件落地——
子 Agent 的角色从「三个写死的字符串」变成「**产品自有的固定选项集**」，
由模型在目录里**选**（不许临场自由组装）；**审批口径落到角色能力**。
**本轮性质**：**改了产品代码**（后端子 Agent 线＋能力目录＋回归＋契约＋台账文档）；**未动工作台界面**。

**口径（接手的人按这个答）**：
- **客户不注册角色**：目录是产品自有的；One Agent 现场做当下最优决策，交客户审批。
- **由模型在目录里选**：委派工具的角色参数是**枚举**，模型看到的就是目录里那几个选项。
- **目录外直接拒**：不静默换成别的角色，并把可选项列出来。
- **六个角色**：编码、评审、测试、调研、数据分析、文档撰写。
- **会不会改文件由工具表推导**：不另设开关，两处永远一套说法。
- **审批按角色能力**：只读角色（评审／调研）这次委派**自动放行**；
  会改文件的角色（编码／测试／数据分析／文档撰写）这次委派**要人点头**，
  点头后写入授权才随这次委派进子任务。
- **「记住」不变**：主人对「派子任务」点了「记住」之后同类不再问（第 32.1 条既有机制）。
- **场景与租户的收放优先**，禁止是粘的。
- **不拆角色级 Agent**：维持「一个主 Agent ＋子 Agent」；按角色拆须先有双架构对照评测证明更优。

**被替换掉的旧说法**：「委派不再等人批」**收窄**为「**只读角色的委派**不再等人批」；
写文件角色的委派重新要人点头。这是替换，不是新增要求。

**落点**：`src/apcore/subagents/{roles,contract,__init__}.py`、`src/apcore/tools.py`、
`src/apcore/sandbox.py`、`src/apcore/capabilities.py`、`src/apcore/tasks/service.py`、
`src/apcore/workbench/subtask_view.py`、`config/{sandbox,budgets}.yaml`。
**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v48**（新增第四十七节 47.1–47.6），
`docs/contracts/README.md` 索引同步。
**读数**：新回归 `tests/test_subagent_role_catalog.py` **13 项全过**；定向合跑 **226 项全过**；
阶段一单独跑全仓 2367 passed／1 failed（唯一失败为能力目录精确集合断言，已按新口径改写），
**与阶段二合跑的全仓 2395 passed、0 failed**（见 `I11/RESULTS.md`）；
`scripts/check_development_docs.py` PASS。
**本轮明确不做**：经验闭环（I10）、评测集 12→20 条并跑「自己动手 vs 派子 Agent」对照（I00）。
**仍未验收**：所有者尚未亲自复测本轮；真实客户数据联调与人类第三方独立审核至今未发生；
**未部署、未推送**；付费真实模型评测由所有者统一跑。


## 2026-12-16 第三十四轮：子 Agent 的能力基线与委派口径（联网 + 写文件 + 三处缺陷修复）
**发生了什么**：所有者 2026-12-16 拍板三件事——①子 Agent **要能联网、要能写文件**（企业客户做数据分析、
写文档、写报表不是开发活）；②**凡有固定选项集的地方由 LLM 去选**，不让 LLM 临场自由组装
（角色不写死，但也不许现场捏角色）；③**先小步快跑**：本轮只落「联网 + 写文件 + 已知缺陷修复」，
角色通用化留到下一阶段。
**本轮性质**：**改了产品代码**（后端子 Agent 线＋回归＋契约＋台账文档）；**未动工作台界面**。

**口径（接手的人按这个答）**：
- **联网是角色的默认能力**：三个角色都能查外部资料；**读文档与读图**也是默认能力。
- **写文件按角色分**：编码与测试角色**能写**（测试角色写测试文件），**评审角色只读不改**。
- **外部内容只是资料**：查到的网页内容**不改变**子 Agent 的权限边界。
- **同路径的写串行**：并行委派时两个子 Agent 写同一个文件，一个写完另一个再写，不互相覆盖。
- **深度是显式字段**：交接单带父级深度，子图深度 ＝ 父级 ＋ 1；不再靠「字段恒为 0」碰巧成立。
- **失败自动重派**：真失败自动再跑一趟（出厂 1 次）；**被挡回不重派**（预算到线／权限不足／拿不到人）。
  实际跑了几趟写进回执（`attempts`）。
- **回执截断后仍是合法 JSON**：截断标记放进字段里，**不在 JSON 后面追加文字**。
- **工具轮次上限出厂有界**：编码 12／评审 8／测试 10（改 `config/budgets.yaml` 即改口径；改回 0 ＝ 不设限）。
  ——这是对 v43「出厂一律不设限」的**替换**（原口径等于没有成本闸门），第四十三节其余各款不变。
- **模型配置优先**：`limits.subagent_models` 能把几个角色指向同一个模型（评测时不能把架构差异
  和模型差异混在一起）。
- **审批口径不变**：只读自动放行；写入／外发／付费要人点头；**同类审批记住一次、之后同类不再问**
  （第 32.1 条既有机制，**本轮不新增**）。

**这一轮落点**：
- `src/apcore/subagents/roles.py`——三个角色的工具表与提示词（能力基线的唯一出处）。
- `src/apcore/subagents/delegate.py`——`build_request()` 带深度；`delegate()` 判深度、失败重派、attempts 落点。
- `src/apcore/subagents/contract.py`——回执多 `attempts`／`depth`；`render_result()` 截断后仍是合法 JSON。
- `src/apcore/subagents/graph.py`——`WRITE_TOOLS`／`_WRITE_LOCKS`／`_write_lock_key()`（同路径写串行）；
  `run_subagent()` 模型配置优先。
- `src/apcore/settings.py`——`subagent_retry_attempts()`、`subagent_model()`；`subagent_tool_rounds()` 口径说明更新。
- `config/budgets.yaml`——`limits.subagent_tool_rounds`（出厂 12／8／10）、`limits.subagent_retry_attempts`（1）、
  `limits.subagent_models`（空＝用角色默认）。
- 契约 `docs/contracts/workbench-multi-identity.md` 升 **v47**（新增第四十六节 46.1–46.6）。

**三处旧缺陷的实际表现（修前 → 修后）**：
- **回执截断后解析失败**（旧口径把「已截断」提示追加在 JSON 后面）→ 子任务面板永远停在「进行中」。
  现在截断后**仍是合法 JSON**（`truncated`／`truncation_note` 放进字段）。
- **并行委派同改一个文件会互相覆盖** → 现在同一路径**串行**（复用既有 `tasks/parallel.py` 的 `ResourceLocks`，
  不是新造机制）。
- **委派深度靠「字段恒为 0」碰巧成立** → 现在深度是显式字段，判定过程可复算。

**读数**：新回归与改写回归在 `tests/test_subagents.py`（18 项全过）；
`tests/test_workbench_progress_visibility.py` 的出厂上限断言按新口径改写后全过；
全仓回归：本机在跑全量回归时发生重启，改为**按文件名前缀分四块跑完**（合计 2355 项）——**2330 项通过、
25 项失败；25 项全部为改动前既有失败**（根因：本机虚拟环境的可编辑安装指向另一个检出目录
`F:\projects\oneagent\src`，子进程导入的是那份旧代码、缺上一轮加的 `interrupted` 字段；
**25 项逐项用 `git stash` 对照核实**，把这轮改动 stash 掉后同样失败，**与本轮无关**）；
`scripts/check_development_docs.py` PASS。

**仍未验收**：所有者尚未亲自复测本轮；真实客户数据联调与人类第三方独立审核至今未发生；
**未部署、未推送**。

**下一个（下一阶段，按所有者定的顺序）**：①**角色运行时化**——角色不写死，改为从**受控选项目录**里挑，
由 One Agent 现场做当下最优决策并交客户审批；目录是固定选项集，**由 LLM 在目录里选**，不许临场自由组装。
②**经验闭环**——决策与结果沉淀为候选经验、可纠正可撤回。③**评测集扩到 20 条**并跑
「父 Agent 自己动手 vs 派子 Agent」的对照（沿用 M3 冻结门槛，**不另设阈值**）。
**不拆角色级 Agent**：现有实现（一个主 Agent ＋两个子 Agent）保持不变；按「规划者／实现者／评审者」
拆成多角色多 Agent，**须先有同任务双架构对照评测证明更优**才做。
## 2026-12-16 第三十三轮：按新目标重做任务（任务重定向）——三处缺口实现落地（当前；先于下方各段）
**发生了什么**：上一轮（第三十二轮）把这条口径整节重写并**只落口径**；这一轮把上一版明说「还缺」的
三样**实现落地**——①任务状态新增「**已中断**」这一档（与主人手动叫停的「已叫停」分开）；
②任务**归档**（在任务列表里单独一个分区）；③任务**留痕的软删**（记录还在，能翻出来、能恢复）。
**本轮性质**：**改了产品代码**（后端＋桌面端＋回归＋契约＋台账文档）。

**口径（接手的人按这个答）**：
- **不是回滚，是重做**：不回到历史上某个点重放，而是**基于这个任务重新调整方案与目标**。
- **做到一半的任务保留**：已做过的轮次、产物、记录都留在原处，**不抹掉**。
- **改目标时正在进行的那一件停在半路**，任务状态是「**已中断**」。
- **「已叫停」与「已中断」是两回事**：**已叫停**＝主人手动叫停那一轮；
  **已中断**＝因改目标停在半路。两个词在界面与接口上分开，不共用一个说法。
- **删除是留痕的软删**：记录仍在库里、可另找入口翻出，**不是物理抹掉**。
- **归档不是删除**：东西都还在，只是不摆在日常列表里；**归档任务在列表里单独一个分区**。
- **改目标入口先只留一个**：任务详情页的「修订任务要求」；会话里直接说一句就重定向，
  **这一轮不做**（避免误触发）。

**这一轮落点**：
- `src/apcore/tasks/models.py`——任务记录上新增归档／软删／中断字段；运行记录上新增 `interrupted` 标记。
- `src/apcore/tasks/store.py`——`mark_interrupted()`（把在跑的那一轮停在半路）、`set_archived()`、`set_deleted()`。
- `src/apcore/tasks/service.py`——任务列表按分区过滤（日常／归档／已删除）；归档／取消归档／软删／恢复四个动作；
  `revise_task()` 改完目标后把在跑的那一轮停在半路。
- `src/apcore/workbench/task_status.py`——状态档位从九档变十档，新增「已中断」与其判定（判定顺序第 0 条）。
- `src/apcore/workbench/views.py`——对外视图露归档／软删标记；被中断的那一轮说「已中断」。
- `src/apcore/api.py`——四条新入口（归档／取消归档／软删／恢复）＋任务列表的 `section` 参数。
- `src/apcore/workbench/access.py`——客户身份白名单放行这四条入口（不然会回「此入口只供内部流程使用」）。
- `src/apcore/verification/automatic.py`——被中断的那一轮报「要求变了」而不是「主人叫停」。
- `desktop/main.cjs`、`desktop/ui/src/store/workbench.ts`（`archivedTasks`／`deletedTasks` 与四个动作）、
  `desktop/ui/src/pages/tasks.tsx`（列表页两个分区、详情页「收起来／删掉」那块）。

**中途发现的一个真问题（已解决）**：改目标之后，旧版本那一轮仍占着「这一轮还没完」的名分，
**按新目标重开一轮会被挡住**——所以改目标时必须把在跑的那一轮停在半路（这正是这一条能否真用的关键）。

**读数**：新回归 `tests/test_workbench_task_redirect.py` **5 项全过**；
前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；
**全仓回归 `pytest tests -q` 2349 passed（14 分 36 秒）**；**窗口级验收 87 屏／87 张不同全过（新增断言 `STEP task archived`／`STEP archived section listed`／`STEP task unarchived`／`STEP task deleted`／`STEP deleted section listed`／`STEP task restored`；新增抓图 `64-task-archived-section.png`／`65-task-deleted-section.png`）**；
离线 OpenAPI 快照重导出（43 条路径）后 `--check` PASS；`scripts/check_development_docs.py` PASS（9 项全过）。

**仍未验收**：所有者尚未亲自在界面上复测本轮；真实客户数据联调与人类第三方独立审核至今未发生；
**未部署、未推送**。

**下一个**：等所有者在界面上点一遍（改目标→看「已中断」；归档→看它进分区；删掉→看能翻回来）；
会话里说一句就重定向这一条仍按上一版口径**不做**；角色上限的具体数值仍待所有者按需给（出厂全 0＝不设限）。

## 2026-12-16 第三十二轮：按新目标重做任务（任务重定向）——口径整节重写，本轮不实现（当前；先于下方各段）
**发生了什么**：所有者把上一轮落下来的「回滚」口径**重新定义了**：
> 「如果按你描述的，我认为不是回滚了，而是重新按照新的目标做任务，这里可以基于任务重新调整方案和目标，
> 但做到一半的任务，可以保留，只是状态仍然是中断，用户可以删除或标记 archive。」

于是契约第四十五节**整节重写**：标题由「回滚（从那一点起开一条新的线）」改为
「**按新目标重做任务（任务重定向）**」；2026-12-15 那版「从那一点起开一条新的线、旧线仍可查」
的口径**就此作废**。
**本轮性质**：**只落口径**——契约、契约索引与台账文档动了，**产品代码一行没动**。

**现行口径（接手的人按这个答）**：
- **不是回滚，是重做**：不回到历史上某个点重放，而是**基于这个任务重新调整方案与目标**。
- **做到一半的任务保留**：已做过的轮次、产物、记录都留在原处，**不抹掉**。
- **状态是「已中断」**：改目标时正在进行的那一件**停在半路**。
- **「已叫停」与「已中断」是两回事**：**已叫停**＝主人手动叫停那一轮；
  **已中断**＝因改目标停在半路。两个词在界面与接口上分开。
- **删除是留痕的软删**：记录仍在库里、可另找入口翻出，**不是物理抹掉**。
- **归档不是删除**：东西都还在，只是不摆在日常列表里；**归档任务在列表里单独一个分区**。
- **改目标入口先只留一个**：任务详情页的「修订任务要求」；会话里直接说一句就重定向，
  **这一轮不做**（避免误触发）。
- **本轮只落口径**：什么时候做、做成什么样，等所有者另行拍板。

**现状（开工前逐项核过代码）**：
- **地基已经有了**：「基于任务重新调整方案与目标」这条链已存在——任务详情页「修订任务要求」按钮
  → 修订页（要求／目标／验收要求／限制）→ 提交形成**新版本**
  （`src/apcore/tasks/store.py` 的 `revise()`：记 `supersedes_revision_id`、记变更影响、
  任务版本 +1）；界面已写明「新要求形成新版本；等待决定的旧运行不会自动恢复」。
- **缺三样**：①**没有「已中断」这个状态档位**（`src/apcore/workbench/task_status.py` 现有九档，
  有「已叫停」，无「已中断」）；②**没有归档字段、没有归档分区**（`src/apcore/tasks` 搜 `archive` 零命中）；
  ③**没有任务删除入口**（`src/apcore/api.py` 只有上传物／项目／凭据的删除；界面上也没有删除或归档按钮）。

**文档**：`docs/contracts/workbench-multi-identity.md` 升 **v45**（第四十五节整节重写为 45.1–45.5）、
`docs/contracts/README.md` 索引同步；`DEVELOPMENT.md` 升 **1.120**；`STATUS.md` 补本轮条目；
`WB/DESIGN.md` 补本轮开工记录。

**读数**：本轮**只改文档**——代码、测试、窗口级验收一律未动。

**仍未验收**：所有者尚未亲自在界面上复测；真实客户数据联调与人类第三方独立审核至今未发生；未部署、未推送。

**下一个**：**按新目标重做任务**的实现等所有者另行拍板再动代码
（预计三块：任务新增「已中断」状态档位、任务归档字段＋列表分区、任务软删入口）。
## 2026-12-15 第三十一轮：手动压缩＋「压过了」看得见（候选第 5 位 5a）＋回滚口径落契约（5b，本轮不实现）（当前；先于下方各段）
**发生了什么**：按所有者已批的节奏，做候选第 5 位——**5a 手动压缩**与**「压过了」看得见**；
**5b 回滚**按所有者同意的口径（「从那一点起开一条新的线、旧线仍可查」）**先落契约，本轮代码未实现**。
会话的上下文是有限的，装满了会自动压缩——但主人**看不见它发生过**：什么时候压的、压掉了什么、
压过之后模型还剩多少记忆，界面上一点都看不出来。于是有两种难受：想自己喊一声压一压只能等它到线；
压完接着问，模型答得不对味，主人只觉得「它变傻了」。现在补两件：**主人自己能压**、**压过之后看得见**。
**本轮性质**：**改了产品代码**（先后台口径与两个出口、再界面、再契约与文档）；先落契约条款再动代码。

**现行口径（接手的人按这个答）**：
- **手动压一次，不等水位线**：用的是**同一套压缩器**（结构化摘要那一级）——不因为「还没到线」就跳过，
  也不另起一套算法；手动与自动**不会越走越偏**。
- **压了是有损的，但原文仍在**：压缩只换「下一轮送给模型的上下文」；**会话里的消息一条不少**
  （模型看不见原文，主人仍然看得见，随时能翻回去）。「模型看不见」与「人看不见」是两回事。
- **压不动就如实说**：太短、没收益、压了会丢东西——都**照实说**，不假装压过；
  界面上那句是后台给的**人话**，界面不自己翻译。
- **忙的时候不压**：这一轮还在跑、或正挂着你批的那一步 → 拒绝，并说清「等它跑完」。
- **防重复触发**：压过之后没有新内容 → 不再压一次（如实说「已经压过了」）。
- **质量红线照旧在**：手动压缩**不豁免**质量判定——证据指针被改写、宪法条款被改写、
  用户明确约束丢失，犯一条这次**不采用**（与自动压缩同一把尺子 `memory/quality.py`）。
- **约束兜底照旧**：摘掉的那段历史里「不许做／必须做」的话，先接进约束台账再摘。
- **不调模型**：手动压缩不花模型额度——它只是换一份下一轮送给模型的上下文。
- **归属判**：不是你的会话，压不了也读不到它的压缩状态；**写入口只允许会话所有者本人**
  （与「改名」同一条纪律）。
- **为什么不在图里加一个「手动」标志**：标志会留在检查点里，下一轮普通对话会被误读成手动
  （直接跳过模型调用）。所以这一层**不写标志进状态**，只写「压过没有」这个**给人看的状态**。
- **切点只往后走**：绝不把先前压掉的那一段又放回模型的视野里。
- **界面上**：会话窗口顶上（水位线旁边）多一行——没压过＝一个「压缩这段」按钮；
  压过了＝「这段已经压过 · 省下约 N（手动）」；压不动＝一句实话。
  **状态还没取回来时那一行不说「还没压过」**（那是在替后台下结论）。
- **回滚（本轮只落口径）**：回滚不是删历史，早先那几轮**仍然查得到**；从那一点起**另开一条线**、
  旧线保留可查；已发出去的消息**不改写**；**文件不自动回滚**（现在只有宪法一处有快照，
  不是通用机制——回滚对话 ≠ 把盘上的文件退回去）；不是「删了重发」。

**改动落点**：
- `src/apcore/compaction.py`（**新增**：手动压缩核心——`compact_thread`／`current_status`／`status_of`／
  `CompactOutcome`；per-thread 锁、已压过拦截、质量红线拦截、写回走 `app.update_state(as_node="compress")`）。
- `src/apcore/workbench/compact_view.py`（**新增**：`CompactStatus`／`CompactReceipt` 的形状）。
- `src/apcore/graph.py`（`AgentState` 加 `compact_state` 通道；**自动压缩也写状态**，
  否则界面会说「没压过」而实际压过）。
- `src/apcore/service.py`（`thread_compact_status`／`compact_conversation`／`_conversation_busy`
  ——**忙的判据另起一处**，与 `runstate.classify_view` 同纪律）。
- `src/apcore/workbench/project_api.py`（归属判的读写门面）、`src/apcore/api.py`
  （`GET`／`POST /v3/workbench/conversations/{conversation_id}/compact`）、
  `src/apcore/workbench/access.py`（客户身份白名单放行这两条）。
- `desktop/main.cjs`（`conversationCompact`／`compactConversation`）、
  `desktop/ui/src/store/workbench.ts`（`compactStatus`／`compacting`／`compactLoading`／`compactNote`
  ＋两个 action；**进会话、页面刷新、SSE 推送三处都刷新**）、
  `desktop/ui/src/components/chat/compact-bar.tsx`（**新增**）、`chat-panel.tsx`（挂载点）。
- `desktop/smoke_backend.py`（`seed_compact_conversation`：一条**真压过一次**的会话）、
  `desktop/smoke_ui.cjs`（第十四轮断言 `STEP conversation compact`／`STEP conversation compact note`）。

**文档**：`docs/contracts/workbench-multi-identity.md` 升 **v44**
（新增第四十四节 44.1–44.7、第四十五节 45.1–45.5）、`docs/contracts/README.md` 索引同步；
`DEVELOPMENT.md` 升 **1.119**；`STATUS.md` 补本轮条目；`WB/DESIGN.md` 补本轮开工记录。

**读数**：新回归 `tests/test_workbench_manual_compact.py` 14 项全过；
前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；
**全仓回归 `pytest tests -q` 2344 passed**；
**窗口级验收 85 屏／85 张不同全过**（新增断言 `STEP conversation compact`／`STEP conversation compact note`；
新增抓图 `62-conversation-compact.png`／`63-conversation-compact-note.png`）。

**改动过的测试**：`tests/test_workbench_manual_compact.py`（**新增 14 项**：压一次早期消息被摘要卡换掉但
消息一条没少、下一轮载荷只带摘要卡与尾部、压过之后读得出压缩状态、没压过就是没压过、
太短压不动且状态不变、质量红线拦下且状态不变、压过之后没有新内容不重复压、有新内容能再压、
这一轮还在跑不压、正挂着等人批不压、别人压不了你的会话、客户身份这条路由放行、
读出口给出状态、回执带着那句人话）。

**未做与待定**：未部署、未推送；真实客户数据联调与人类第三方独立审核仍未发生；
所有者尚未亲自在界面上复测本轮。
**下一个**：**回滚（5b）等所有者另行拍板**再动代码（口径已落契约第四十五节）。

## 2026-12-15 第三十轮：待办清单＋步骤级过程可见＋子任务可见（候选第 4 位）＋子 Agent 角色轮次上限可配（当前；先于下方各段）
**发生了什么**：按所有者已批的节奏，做候选第 4 位——**待办清单、步骤级过程可见、子任务可见**；
同轮把**子 Agent 各角色的工具轮次上限**做成可配（所有者原话：「要做成可配，但先都设定 0 或 -1，表示不设限」）。
主人交办一件多步的事，界面上看不见三样东西：**Agent 自己说要做哪几步**、**这件事走到哪一步了**、
**派出去的子任务后来怎么样了**。现在三块都补上。
**本轮性质**：**改了产品代码**（先后台口径与读出口、再界面、再契约与文档）；先落契约条款再动代码。

**现行口径（接手的人按这个答）**：
- **待办是 Agent 自己报的**：会话内新增「报待办清单」工具，模型每调一次就更新一次，
  **报的是全量清单**（整体替换，不做增量合并——合并就得猜"这一条对应哪一条"）。
- **模型不调用就没有清单**：**不假装 Agent 列过清单**。验收口径是
  「**Agent 列出清单时主人看得见**」，**不是**「Agent 一定列清单」（模型未必肯用这个工具）。
- **清单落在会话名下**：写进**当前租户自己的状态目录**、按会话分别存放——重启还在，不同会话各有一份。
- **状态就四种**：待办／进行中／已完成／已取消。界面照这四种显示，不自己翻译成别的说法。
- **不猜、不改写**：只摆模型写下的标题与状态，不润色、不补写；写不进去（拿不到会话上下文）就**如实回一句实话**。
- **步骤来自计划、状态来自执行痕迹**：**没有计划就没有步骤**（不摆一份编出来的清单）；
  这一栏是**交付进度**不是内部思考过程，所以**不带「人批准」权限也能看**（与「Agent 做了什么」那栏纪律不同）。
- **子任务只摆真派出去的**：从会话里**真实发生过的委派动作**与回执里读；状态照回执说
  （已完成／已卡住／失败），**回执读不出来就只说「已派出／进行中」**，不硬凑一个结论。
- **可见性按归属**：三条读出口都按会话／任务归属判——不是你的会话连清单都拿不到。
- **不改既有放行口径**：这一轮只是让主人**看得见**——不新开通道、不改既有接口字段、不多一道审批。
- **角色轮次上限可配**：口径与其它上限字段一致（契约 v38 第三十八节）——
  **0 或负数＝不设限、正数＝具体上限**；**出厂一律 0**（三个角色都不设限）；
  配置在 `config/budgets.yaml` 的 `limits.subagent_tool_rounds` 段下按角色给，**改配置即改口径，不用改代码**。
  **与「跑飞保护」不是一回事**：跑飞保护（`recursion_limit`）管的是「图走太多步就停」，
  防一条消息无限循环把磁盘和费用烧穿——**不因为额度不设限就撤掉跑飞保护**。
- **界面上**：会话窗口多两块——「Agent 的工作清单」（默认展开，一条一条带状态）与「子任务」（默认收起，主人点开才看）；
  **没有清单／没派过子任务就整块不出现**（不摆空框）。任务详情里多一块「步骤」（一步一行：目标、状态）。

**改动落点**：
- `src/apcore/todos.py`（**新增**：清单落盘与口径——`set_items`／`items`／`summary`／`STATUS_LABELS`／
  `current_thread_id`；落 `state/todos.json`，按会话分份）。
- `src/apcore/tools.py`（**新增** `update_todos` 工具；三套具名工具集——只读联网／plan／项目——**都带上它**，
  所以连项目文件都没开的会话也能报清单）、`config/sandbox.yaml`（`update_todos` 登记为**自动放行**）。
- `src/apcore/workbench/todo_view.py`、`subtask_view.py`、`task_steps.py`（**新增**：三条只读出口的口径与形状）、
  `src/apcore/workbench/project_api.py`（`conversation_todos`／`conversation_subtasks`）、
  `src/apcore/api.py`（三条 GET 路由）、`src/apcore/workbench/access.py`（客户身份白名单放行这三条只读入口）。
- `src/apcore/settings.py`（`subagent_tool_rounds(role)`）、`src/apcore/subagents/roles.py`
  （`RoleSpec.max_tool_rounds` 改可空、新增 `tool_round_cap()`）、`src/apcore/subagents/graph.py`
  （`after_tools` 到线判定改读配置）、`config/budgets.yaml`（`limits.subagent_tool_rounds` 出厂 coder/reviewer/tester 全 0）。
- `desktop/main.cjs`（`conversationTodos`／`conversationSubtasks`／`taskSteps`）、
  `desktop/ui/src/store/workbench.ts`（两个 state 与两个 action；**进会话、刷新、SSE 推送三处都刷新**；
  `loadTaskDetail` 带 `steps`）、
  `desktop/ui/src/components/chat/todo-list.tsx`（**新增**）、`subtask-list.tsx`（**新增**）、
  `chat-panel.tsx`（两块挂载）、`desktop/ui/src/pages/tasks.tsx`（进度面板里加「步骤」块）。
- `desktop/smoke_backend.py`（`seed_progress_conversation`：一条**报过清单、派过子任务**的会话；
  待办清单真走 `apcore.todos.set_items` 那条路写的，委派回执是会话里真实发生过的动作）、
  `desktop/smoke_ui.cjs`（第十三轮断言 `STEP conversation todo list`／`STEP conversation subtasks`）。

**文档**：`docs/contracts/workbench-multi-identity.md` 升 **v43**（新增第四十二节 42.1–42.8、第四十三节 43.1–43.4）、
`docs/contracts/README.md` 索引同步；`DEVELOPMENT.md` 升 **1.118**；`STATUS.md` 补本轮条目；
`WB/DESIGN.md` 补本轮开工记录。

**读数**：新回归 `tests/test_workbench_progress_visibility.py` 21 项全过；
`tests/test_workbench_tool_autonomy.py` 里那条「只读联网工具集」的断言按新口径改写（多了 `update_todos`）后全过；
前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；
**全仓回归 `pytest tests -q` 2329 passed**（上一轮 2309，本轮新增 21 项）；
**窗口级验收 83 屏／83 张不同全过**（新增断言 `STEP conversation todo list`／`STEP conversation subtasks`；
新增抓图 `60-conversation-todos.png`／`61-conversation-subtasks.png`）。

**改动过的测试**：`tests/test_workbench_progress_visibility.py`（**新增 21 项**：待办工具自动放行且三套工具集都带着它、
清单落在会话名下、换个会话读不到、重读还是那一份、没有会话就如实说、接口给得出清单、没清单就是空清单、
别人看不到、客户身份读得到这三条、子任务状态照回执说、回执读不出来只说「已派出」、没派过就是空清单、
步骤来自计划与执行痕迹、没有计划就没有步骤、角色上限出厂不设限、配置说了算、0 与负数都是不设限、
没配也按不设限、出厂配置三个角色一律 0）。

**未做与待定**：未部署、未推送；真实客户数据联调与人类第三方独立审核仍未发生；
所有者尚未亲自在界面上复测本轮。
**待所有者给一个数**：角色上限的**具体数值**（要设的时候改 `config/budgets.yaml` 的
`limits.subagent_tool_rounds.<角色>`；出厂全 0＝不设限）。
下一个按节奏是候选第 5 位（5a 手动压缩、5b 回滚先落契约；
回滚口径「从那一点起开一条新的线、旧线仍可查」已获所有者同意）。

## 2026-12-15 第二十九轮：改文件前给 diff 预览（候选第 2 位）（上一轮；先于下方各段）
**发生了什么**：按所有者已批的节奏，做候选第 2 位——**改文件前给 diff 预览**。
写文件本来就要人点头，但待批卡片上只有一句「写入文件：报告.md」——
**主人点头时看不见到底要改什么**，只剩「闭眼批」与「自己去翻文件对一遍」两条路。
现在**待批卡片上直接摆差异**：改哪个文件、改成什么样、加了几行删了几行。
**本轮性质**：**改了产品代码**（先后台口径与读出口、再界面、再契约与文档）；先落契约条款再动代码。

**现行口径（接手的人按这个答）**：
- **只给参数里明确带 `path` 与 `content` 的写文件动作**（`write_file`）——
  跑命令动了什么文件**不猜**（那条路给不出可信的差异）。
- **"旧"是盘上现有的内容，"新"是模型给的内容**：文件不存在就是「新建」，
  内容与现有文件一致就是「无变化」；**换行差异不算内容差异**
  （Windows 的 `\r\n` 与 `\n` 视为同一行——不然每行都算"改过"，差异一屏全是噪音）。
- **只给项目内的文件**：项目外的路径一律不给差异（不露别的目录里的内容）。
- **给的是差异不是全文**：只给改动的那几行 ＋ 行数统计；文件太大或是二进制，
  就**说清为什么没有逐行差异**，不硬凑。
- **算的是主人看到的那一刻**：待批清单每次读都重算一遍——盘上的文件若已经变了，
  差异跟着变（不拿过期快照糊弄人）。
- **给不出差异就照旧**：不是写文件动作、项目外的路径、读不到旧内容——
  那种情况卡片只显示原来那句说明。
- **不改既有放行口径**：还是「改文件前停一次、人点头才落盘」；
  这一节只是让主人**看得见**要改什么，不是多一道审批。
- **界面上**：待批卡片里，写文件那一项下面摆一块差异——抬头一行
  （项目内相对路径 ＋ 新建／修改 ＋ 「新增 N 行 · 删除 N 行」），下面是逐行差异
  （新增行与删除行分开着色），长差异内部滚动；给不出逐行差异时抬头下面写一句**为什么没有**。

**改动落点**：
- `src/apcore/workbench/approval_diff.py`（**新增**：`FileChange`／`preview`／`preview_for_thread`／
  `resolve_root`——差异的算法与口径；`_normalize` 统一换行）。
- `src/apcore/service.py`（`_file_change`：待批清单每一项都算一次差异；算不出来就空手回来，
  不拖垮整张卡片）、`src/apcore/contract.py`（**新增** `FileChangeView`；
  `ApprovalItemView.file_change` 是**可空**字段——老调用方读不到就当没有这一块）。
- `desktop/ui/src/components/chat/approval-diff.tsx`（**新增**：差异块；testid `approval-diff`／
  `approval-diff-path`／`approval-diff-kind`／`approval-diff-count`／`approval-diff-body`／
  `approval-diff-note`）、`desktop/ui/src/components/chat/chat-panel.tsx`（摆在待批卡片里）。
- `desktop/smoke_backend.py`（`seed_write_diff_conversation`：一条**改文件前停着**的会话，
  挂在带目录的项目上——差异要拿盘上现有的内容当"旧"才算得出来）、
  `desktop/smoke_ui.cjs`（第十二轮断言 `STEP approval diff`）。

**文档**：`docs/contracts/workbench-multi-identity.md` 升 **v41**（新增第四十一节 41.1–41.6）、
`docs/contracts/README.md` 索引同步；`DEVELOPMENT.md` 升 **1.117**；`STATUS.md` 补本轮条目；
`WB/DESIGN.md` 补本轮开工记录。

**读数**：新回归 `tests/test_workbench_approval_diff.py` 10 项全过；
前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；OpenAPI 快照 `--check` PASS；**全仓回归 `pytest tests -q` 2309 passed**（上一轮 2299，本轮新增 10 项）；
**窗口级验收 81 屏／81 张不同全过**（新增断言 `STEP approval diff`；新增抓图 `59-approval-diff.png`）。

**改动过的测试**：`tests/test_workbench_approval_diff.py`（**新增 10 项**：改已有文件看得见新旧两行、
新文件标「新建」、项目外的路径不给差异、不是写文件动作不给差异、二进制与过大文件说清为什么、
内容一样标「无变化」、待批清单带出差异、每次读都重算一遍、别的动作不带差异、远端身份看不到差异正文）。

**未做与待定**：未部署、未推送；真实客户数据联调与人类第三方独立审核仍未发生；
所有者尚未亲自在界面上复测本轮。
**本轮只做工作台那条路**：命令行的待批清单（`ap approvals`）**照旧只显示一句说明**，没摆差异——
那条路是旧路，主人平时在工作台里批，要不要把它也补上由所有者定。
下一个按节奏是候选第 4 位
（待办清单＋步骤级过程可见＋子任务可见）。

## 2026-12-15 第二十八轮：会话里的文件树（候选第 3 位）（当前；先于下方各段）
**发生了什么**：按所有者已批的节奏，做候选第 3 位——**会话里的文件树**。
一条会话碰过哪些文件，聚成**一棵树**摆在会话窗口里；原先这些文件散在三个地方
（气泡里的附件、任务页的产物、右侧预览里临时打开过的文件），没人拼得起来。
**本轮性质**：**改了产品代码**（先后台口径与读出口、再界面、再契约与文档）；先落契约条款再动代码。

**现行口径（接手的人按这个答）**：
- **三处来源合成一份清单**：①**主人上传的附件**（随断点落盘）；②**Agent 发起过的文件动作**
  （工具调用参数里明确带 `path` 的那几类：读文件、读文档、读图、写文件、暂存文件）；
  ③**同一个文件只出现一条**，角色叠加（既是附件又被读过，就显示「上传 读过」）。
- **只给项目内相对路径**：项目内的绝对路径换算成相对路径；跨项目或带 `..` 的一律不露。
- **「读过」属过程明细**：只给带「人批准」权限的主体（沿用契约 v25 第 25.3 条那条纪律）；
  **「上传」「写过」是交付物本身，谁都能看**。
- **只认参数里明确带 `path` 的文件动作**——跑命令动了什么文件**不猜**。
- **文件被删了仍然留在清单里并标「已删除」**（它仍然被这次会话碰过）。
- **换会话时文件树要清空**（留着上一条会话的文件会误导）。
- **角色用中文词**（上传／读过／写过）：后台给角色词，界面照着摆，不自己翻译。
- **界面**：上下文水位线上方一行可展开的标题「本次会话的文件」＋ 数量；展开是一棵树
  （目录可折叠、文件带角色词）；**点文件走现有的右侧预览**（不新造预览器）。

**改动落点**：
- `src/apcore/workbench/conversation_files.py`（**新增**：`ConversationFile`／`ConversationFiles`／
  `collect`／`_normalize`／`_stat`／`_tool_paths`——聚合口径与算法）。
- `src/apcore/workbench/project_api.py`（`conversation_files`；`_visible_conversation` 复用既有可见性判定）。
- `src/apcore/api.py`（`GET /v3/workbench/conversations/{conversation_id}/files`，
  `operation_id=listWorkbenchConversationFiles`）。
- `src/apcore/workbench/access.py`（**客户身份白名单放行这条只读入口**——不放行的话客户身份回
  「此入口只供内部流程使用」，那条路是给界面用的）。
- `desktop/main.cjs`（`conversationFiles` 路由映射）、`desktop/ui/src/store/workbench.ts`
  （`conversationFiles` state／`loadConversationFiles`／`openConversation` 与 `refresh` 调用；
  **`openConversation` 里清空上一条会话的文件树**）、`desktop/ui/src/components/chat/conversation-files.tsx`
  （**新增**：文件树；testid `conversation-files`／`conversation-files-toggle`／`conversation-files-tree`／
  `conversation-file`（带 `data-path`／`data-roles`）／`conversation-file-dir`）、
  `desktop/ui/src/components/chat/chat-panel.tsx`（挂在 `ContextMeter` 之上）。
- `desktop/smoke_backend.py`（`seed_file_tree_conversation`：附件 清单.txt／验收报告.md、
  读 子目录/明细.md、写 核对结论.md 与写完就删的 临时草稿.md）、`desktop/smoke_ui.cjs`（第十一轮断言）。

**文档**：`docs/contracts/workbench-multi-identity.md` 升 **v40**（新增第四十节 40.1–40.7）、
`docs/contracts/README.md` 索引同步；`DEVELOPMENT.md` 升 **1.116**；`STATUS.md` 补本轮条目；
`WB/DESIGN.md` 补本轮开工记录。

**读数**：新回归 `tests/test_workbench_conversation_files.py` 9 项全过；与上下文那批合跑 17 项全过；
全仓回归 `pytest tests -q` **2299 passed**（20 分 09 秒，按 `PYTHONPATH=src` 跑）；
前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；OpenAPI 快照重导出后 `--check` PASS；
**窗口级验收 80 屏／80 张不同全过**（新增断言 `STEP conversation file tree (customer)`／
`STEP conversation file tree (approver)`／`STEP conversation file opens preview`；
新增抓图 `56-conversation-files-customer.png`／`57-conversation-files-approver.png`／
`58-conversation-file-preview.png`）。

**改动过的测试**：`tests/test_workbench_conversation_files.py`（**新增 9 项**：三处来源合并成一条、
客户拿不到「读过」、项目外的路径不出现、项目内绝对路径换算成相对路径、跑命令动了什么文件不猜、
文件被删了仍留清单并标「已删除」、不是你的会话进不了门）。

**未做与待定**：未部署、未推送；真实客户数据联调与人类第三方独立审核仍未发生；
所有者尚未亲自在界面上复测本轮。下一个按节奏是候选第 2 位（改文件前 diff 预览）。

**本轮踩到并查实的一个坑（接手的人按这个跑）**：**每跑一轮窗口级验收，都要先重启一次性后台**。
后台的数据目录虽然建在临时目录里，但**只要不重启，同一个后台进程里跑过两轮，
会话台账就会累积**：第一轮建出来的「界面验收会话」还在，第二轮的会话切换器
按名字找会话就会**先撞上上一轮那一条**——于是切回去时拿到的是上一轮的会话与它的模式，
断言会以「模式不对」「标签页只有一枚」这种**看不出真相**的样子失败。
本轮连着跑了三轮没重启后台，就撞上了这个（第一次以为是自己改坏了前端，查了半天才定位到后台）。
**查实的判据**：后台重启后，同一份代码、同一轮验收就全过；不重启就必挂。
**跑法**：停掉 8765 端口的进程 → `Start-Process .\.venv\Scripts\python.exe desktop\smoke_backend.py`
→ 等十几秒探活 → 再跑 `npm run smoke:ui`。

## 2026-12-15 第二十七轮：会话里看得见上下文占用（候选第 1 位）（当前；先于下方各段）
**发生了什么**：按所有者已批的节奏，做候选第 1 位——**会话里看得见上下文占用**。
会话窗口顶上多一条水位线：**这一轮装了多少上下文、离压缩还有多远**。
**本轮性质**：**改了产品代码**（先后台口径与读出口、再界面、再契约与文档）；先落契约条款再动代码。

**现行口径（接手的人按这个答）**：
- **用掉的**＝上一次真正送进模型的那份载荷的 token 估算（`payload_report.total_tokens`），
  **不是**整段对话的原始长度——模型看不见的东西（被遮蔽的旧工具结果、被摘要换掉的历史）不算占窗口。
- **分母**＝预算档案里的 `effective`（真正用得上去的天花板），**不是**模型标称的
  `context_window`（标称值只作参考；拿它当分母会把占比算小）。
- **按这一轮实际用的档案算**——换模型就换窗口（`run_credentials.profile`）；拿默认档案顶替会算错。
- **量不到就不显示**（`available=False`）：新会话还没跑过时没有水位线，不拿别的数凑一条线。
- **不另开通道**：会话消息响应本来就带这份数据，前端直接用；SSE 推的键里带上了已用 token 数，
  会话跑起来时数字会跟着走。
- **界面**：贴着消息区上沿的一行细窄水位条 ＋ 百分比 ＋ 「已用 / 天花板」；平时淡淡地摆着不抢正文的位；
  悬停给全貌（离软线、离硬线各还有多远）；过了软线写「上下文偏满，已开始压缩」，
  过了硬线写「上下文已满，正在压缩」。

**改动落点**：
- `src/apcore/workbench/context_view.py`（**新增**：`ContextUsage`、`context_usage`——口径与算法）。
- `src/apcore/webui.py`（`thread_usage_view`：只取这一轮的载荷报告与运行凭据，**不重建消息视图**——
  水位线每次刷新都要看一眼，长对话时重建消息视图才是大头）。
- `src/apcore/service.py`（`thread_context`：服务层读出口）。
- `src/apcore/workbench/project_api.py`（`ConversationMessages.context`、`_conversation_context`；
  `_conversation_items` 的返回形状**没变**——水位线读不出来不许把正文一起带崩）。
- `desktop/ui/src/components/chat/context-meter.tsx`（**新增**：水位线）、`chat-panel.tsx`（摆上它）。
- `desktop/smoke_backend.py`（种子会话带上载荷报告）、`desktop/smoke_ui.cjs`（第十轮断言）。

**文档**：`docs/contracts/workbench-multi-identity.md` 升 **v39**（新增第三十九节 39.1–39.6）、
`docs/contracts/README.md` 索引同步；`DEVELOPMENT.md` 升 **1.115**；`STATUS.md` 补本轮条目；
`WB/DESIGN.md` 补本轮开工记录。

**读数**：新回归 `tests/test_workbench_context_usage.py` 8 项全过；相关 workbench 五个文件 44 项全过；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；OpenAPI 快照重导出后 `--check` PASS；窗口级验收 77 屏／77 张不同全过（新增断言 `STEP context meter`，新增抓图 `55-context-meter.png`）。

**改动过的测试**：`tests/test_workbench_context_usage.py`（**新增 8 项**：用掉的取载荷报告的数、
分母取 `effective` 而不是标称窗口、按这一轮实际用的档案算、两条压缩线与余量、量不到就不显示、
会话响应里带着这一块、新会话没有）。

**未做与待定**：未部署、未推送；真实客户数据联调与人类第三方独立审核仍未发生；
所有者尚未亲自在界面上复测本轮。下一个按节奏是候选第 3 位（会话文件树）。

## 2026-12-15 第二十六轮：上限类字段默认不设限（上一轮；先于下方各段）
**发生了什么**：所有者 2026-12-15 同意接下来的计划，并定下**上限类字段的语义**——原话：「我们保留limits 等字段，但可以设置为-1或0，表示不设限，默认不设限，如需要设置我告诉你。」
**本轮性质**：**改了产品代码**（先后台、再配置、再界面显示、再契约与文档）；先落契约条款再动代码。
**现行口径（接手的人按这个答，别再答「对话轮上限要不要抬到 32」）**：
- **一条语义**：`limits` 段里的上限类字段**全部保留**；**0 或负数 = 不设限**、正数 = 具体上限；**出厂默认一律不设限**。要设具体数值时由所有者告知，改 `config/budgets.yaml` 即改口径（不用改代码、不用改界面）。
- **出厂值**（`config/budgets.yaml` 的 `limits` 段）：`max_tool_iterations: 0`（原 40）、`max_tool_rounds_per_turn: 0`（原 100）、`max_conversation_tool_rounds: 0`（原 16）、`max_auto_continues: 0`（原 6）、`max_subagent_depth: 1`（保持 1——那一层是结构性限死：子 Agent 的角色工具表里本来就没有委派工具）。
- **两个熔断阈值**：0 或负数 = 不熔断（`tool_failure_threshold`、`model_error_threshold`；**原来 0 只对其中一个生效、另一个仍按 3 停，现在口径统一**）。
- **「对话轮不宽于任务轮」仍在**：两边都设了数值时取小的那个；有一边不设限就取另一边；两边都不设限就都不设限。
- **不设限时话术与界面都不出现上限数字**：给模型的话改说「这一条指令不设工具调用次数上限」（免得模型自己脑补一个额度又提前收工）；网页控制台显示「不设上限」而不是「0 次」。
- **仍然保留的闸门**（对外要说清楚：上限只是次数，不是没有闸门）：租户限流（默认 24 小时 200 元）、任务级预算（配了上限才生效）、失败熔断、上下文硬线、主人叫停，外加一道**跑飞保护**（`recursion_budget`：上限不设限时给 2000 步；这不是额度上限，是防止一条消息无限循环把磁盘与费用烧穿的最后一道闸）。
**改动落点**：
- `src/apcore/settings.py`：`limit_value`（统一口径，返回 `None`＝不设限）、`tool_cap`／`turn_round_cap`／`conversation_turn_round_cap`／`auto_continue_cap`、`tool_failure_threshold`／`model_error_threshold`、`max_subagent_depth`、`recursion_budget`（新增常量 `RUNAWAY_STEP_GUARD = 2000`）。
- `src/apcore/graph.py`：`total_round_cap`、`after_tools`、`_auto_continue_allowed`、`after_continue`（不设限时**不判到线**）；`_budget_note`（不设限时不说数字）、新增 `_cap_used_text`（收尾话术里不再出现「12/16」）；两处熔断判定（`None` = 不熔断）。
- `src/apcore/subagents/delegate.py`：委派深度按新口径读。
- `src/apcore/webui.py`／`src/apcore/service.py`／`src/apcore/contract.py`：对外字段 **0 = 不设限**。
- `src/apcore/static/console.html`：不设限时显示「不设上限」。
- `config/budgets.yaml`：四个上限出厂写 0，注释写清新口径。
**文档**：`docs/contracts/workbench-multi-identity.md` 升 **v38**（新增第三十八节；v17 那条「对话轮额度收窄」按新口径改写并注明取代关系）、`docs/contracts/README.md` 索引同步；`DEVELOPMENT.md` 升 **1.114**；`STATUS.md` 补本轮条目；`WB/DESIGN.md` 补本轮开工记录；`OPENCODE-候选排序与前五评估.md` 第六节 6.1 补「所有者裁决」提示（那里写的「默认仍留 16」已作废）。
**读数**：全仓回归 `pytest tests -q`：**2281 passed, 1 failed**（47 分 45 秒）。唯一失败是 `tests/test_subagents.py::test_parallel_delegations_run_at_the_same_time`——并行委派耗时断言（要求 < 0.7 秒，实测 0.72 秒），**已核为既有的机器负载型抖动、与本轮改动无关**：把本轮改动 `git stash` 掉后在**原代码**上单跑同样失败（连跑两次），整文件跑 12 项全过；本轮改动不碰委派时序。改动直接相关的 `tests/test_tool_rounds.py` 与 `tests/test_workbench_conversation_framing.py` **25 项全过**，`tests/test_development_docs.py` **9 项全过**，`scripts/check_development_docs.py` **PASS**。
**改动过的测试**：`tests/test_tool_rounds.py`（默认不设限、0／-1＝不设限、步数预算跟着上限走、对外字段为 0）、`tests/test_workbench_conversation_framing.py`（对话轮默认不设限、两边都设数值时取小的那个、0＝不设限）。
**未做与待定**：未部署、未推送；真实客户数据联调与人类第三方独立审核仍未发生；**要设具体数值时由所有者给数字**（改配置即可）；子 Agent 每个角色的工具轮次上限（4／3／4）**仍写死在代码里**（`src/apcore/subagents/roles.py`），不在 `limits` 段里，本轮未动——所有者若要一起改成可配，说一声。

## 2026-12-15 第二十五轮：所有者追问四条的查实与答复（上一轮；先于下方各段）
**发生了什么**：所有者 2026-12-15 追问四件事：①OpenCode 的工具调用上限是怎么设的；②回滚口径「从那一点起开一条新的线、旧线仍可查」——**同意**；③任务的启动与任务看板实现了吗；④One Agent 能不能启动 subagents、基于什么触发点。
**本轮性质**：**只做查实与答复，未改任何产品代码**——没动 `.py`、没动前端、没升契约版本、没跑窗口级验收。
**产出**：`docs/eval/one-agent-upgrade/WB/OPENCODE-候选排序与前五评估.md` **第六节**（三张对照表：上限、任务启动与看板、子 Agent 触发）。
**①上限：已核实的口径（接手的人按这个答）**：
- **OpenCode 没有"工具调用次数"上限，只有"模型步数"上限（`agents.<名字>.steps`，旧字段 `maxSteps` 废弃）**；**默认不设**——内置 agent（build／plan）都不设，不设就是"一直迭代到模型自己停或主人打断"；到线**撤掉工具**让模型文字收尾，**主人新发一条消息即重新计数**。
- **`doom_loop`**（同一工具调用以相同输入重复 3 次就拦）**v1 有这个检测、v2 已移除**（官方文档明写 v2 里它不是当前 Core 权限动作；issue #59339／#45442 记录"只剩配置项、没有代码路径触发"）。
- **我们的口径**：`config/budgets.yaml` 的 `limits` 段——对话轮 **16**（`max_conversation_tool_rounds`）、任务轮一条指令 **100**（`max_tool_rounds_per_turn`）、一段 **40**（`max_tool_iterations`）、自动续跑 **6**（`max_auto_continues`）；读取处 `src/apcore/settings.py:292/307/320/337`。
- **差别**：它限**步数**、默认**不限**、**每个 agent 单独设**；我们限**调用次数**、**默认有闸门**、**一套全局配置**；到线处理思路**一致**。
- **建议（未擅自改配置）**：先把对话轮上限**做成可配、默认仍留 16**，不直接抬到 32。
**③任务启动与看板：已核实的现状**：
- **任务启动已实现且真接上**：立项 `desktop/ui/src/pages/tasks.tsx:40`（表单 `:593`）→ `desktop/main.cjs:122` → `src/apcore/api.py:975` → `src/apcore/tasks/service.py:362`；另有对话里的「核对任务草案」（`chat-panel.tsx:1156`）。**两段式启动**：「提出启动请求」`tasks.tsx:253` → 主人「放行这次推进」`tasks.tsx:245`，放行**留档**在 `src/apcore/workbench/task_start.py:193`。**放行后自动推进真的在跑**：`task_start.py:193` → `src/apcore/workbench/auto_push.py:180 open_push` → `src/apcore/desktop.py:97` 监管线程 → `src/apcore/tasks/worker.py:78` → `src/apcore/tasks/continuation.py:501 advance_continuation`。
- **任务状态按事实算**，9 个状态在 `src/apcore/workbench/task_status.py:36-52`（`status_from_facts` 在 `:125`）；对外视图 `src/apcore/workbench/views.py:108` 带 `status/started/finished`。
- **任务看板没有实现**：`tasks.tsx:20 TasksPage` 是**单列列表**（只显示标题、创建时间、状态、是否启动、是否结束）；**全前端搜 `看板|kanban|drag|draggable` 零命中**；后台**没有按状态分组/分列的返回结构**（只有 `GET /v3/tasks`）。
- **两处相关缺口**：①**步骤级过程看不见**——`src/apcore/tasks/progress.py:8 begin_step`／`:30 finish_step`／`:69 latest_steps` 与接口 `GET /v3/runs/{run_id}/steps`（`api.py:623`）都有，**但界面未消费**（`desktop/main.cjs` 无 steps 桥接）；②**没有"一键直接启动运行"的按钮**——后台有 `POST /v3/tasks/{id}/runs`（`api.py:927`），前端无桥接。
**④子 Agent：已核实的口径**：
- **能启动，触发点是"父 Agent 自己决定"**（模型自主判断，人不能手动指定）：工具 `delegate_task`（`src/apcore/tools.py:986`，描述在 `:995-1010`）。
- **委派本身不再等人批**：`config/sandbox.yaml:72-75` 登记为 **allow**（契约 v26 第 26.2 条）；**场景／租户可收紧**成要审批或禁止。
- **三种角色、工具按角色收窄**：`src/apcore/subagents/roles.py:44-72`（coder 有 write_file／run_shell；reviewer、tester 只读）。
- **一次派多个同时跑**：`src/apcore/graph.py:1201-1214`（`ThreadPoolExecutor`），子线程名 `sub-<父线程>-<任务号>-<调用号>`（`subagents/delegate.py:116-122`）。
- **权限与钱**：**子 Agent 拿父任务当时的权限、不多不少**（`graph.py:1177-1182`、`delegate.py:130-135`）；要人拍板的事**退回父级**；**父自己写文件仍要主人点头**；**子 Agent 花的记父任务预算**（`delegate.py:144-145`）。
- **深度上限 1**（`config/budgets.yaml:132 max_subagent_depth`），且角色工具表里没有 `delegate_task`——**子 Agent 不能再往下派**。
- **我们比 OpenCode 弱的一处**：**界面看不见子任务**（只有回执几行，无独立视图）——归入候选第 4 位「待办清单」。
**待所有者拍板**：**对话轮上限是否做成可配（默认仍留 16）**。
**▲已被第二十六轮取代**：所有者 2026-12-15 直接定了口径——「保留 limits 等字段，可以设置为-1或0，表示不设限，默认不设限，如需要设置我告诉你」。现行口径见第二十六轮与契约 v38 第三十八节。
**建议节奏（待 owner 点头后执行）**：候选第 1、3 位 → 第 2 位 → 第 4 位（顺带把"步骤级过程可见"与"子任务可见"一起做）→ 第 5 位（回滚口径**已获同意**，先出口径条款再动代码）。

## 2026-12-15 第二十四轮：待核实候选排序 + 前 5 位评估（当前；先于下方各段）
**发生了什么**：所有者 2026-12-15 提了一个评估任务：「待核实候选13条，你可以根据One Agent 的核心目标做一个排序，前5位的做一下可行性和工作量的评估，给出报给我review」。
**本轮性质**：**只做评估，未改任何产品代码**——没动 `.py`、没动前端、没升契约版本、没跑窗口级验收。
**产出**：`docs/eval/one-agent-upgrade/WB/OPENCODE-候选排序与前五评估.md`（新建，本轮唯一新文件）。
**排序（14 条完整）**：①上下文占用显示 ②改文件前给 diff 预览 ③会话里的文件树 ④待办清单 ⑤对话压缩／快照回滚 ⑥多会话并行跑 ⑦已发出的消息能改、能重发 ⑧MCP／工具配置界面 ⑨`@` 挑文件 ⑩终端面板 ⑪命令面板／全局快捷键 ⑫附件拖拽排序 ⑬主题、字号、界面密度 ⑭斜杠命令。
**前 5 位与工作量**：①上下文占用显示 1.5–2 人日；②改文件前给 diff 预览 3–4 人日；③会话里的文件树 2–3 人日；④待办清单 3.5–4.5 人日；⑤对话压缩／快照回滚 5–7 人日（**建议拆成 5a 手动压缩 1–1.5 人日 ／ 5b 回滚 5–7 人日**）。合计约 15–20 人日。
**接手的人要知道的现状基础（都已核过，可直接引用）**：
1. **上下文占用**：后台数据现成（`/usage`→`src/apcore/api.py:2263`，`UsageView` 实现 `src/apcore/service.py:1079`；真实用量来自 `src/apcore/modelcall.py:108 record_usage`；压缩阈值口径 `src/apcore/memory/compress.py:41 decide_level`）；**前端全仓 grep `usage|quota|额度|用量` 零命中**——设置页只有模型凭据与审批习惯。
2. **diff 预览**：人工改文件那条路的 diff **现成**（`src/apcore/workbench/file_api.py:480 propose_write` 用 `difflib.unified_diff`，前端 `desktop/ui/src/pages/files.tsx:145 WriteReviewPage` 已能显示）；**Agent 那条路没有**——`src/apcore/tools.py:604 write_file` 直接写、不留旧版，`stage_file`（行 650）不是改动前快照；通用「旧版快照」机制**只在宪法一处**（`src/apcore/constitution.py:60`、`:178`）。
3. **文件树**：后台列文件现成（`src/apcore/workbench/file_api.py:157 list_files`、接口 `src/apcore/api.py:163`）；前端文件页现成（`desktop/ui/src/pages/files.tsx:10`）；**缺的是「这个会话碰过哪些文件」这个口径**。
4. **待办清单**：**全仓没有待办工具**（`src/apcore` grep `todo|update_plan|write_todos|todo_list` 零命中）；可复用的是任务制 plan（`src/apcore/tasks/planning.py:251`／`:269`）与其存储（`tasks/store.py:75`）和执行痕迹（`tasks/progress.py:8`／`:30`／`:69`）；前端任务页只显示 criteria 与 runs，**没有步骤清单视图**。
5. **压缩／回滚**：压缩现成（`src/apcore/memory/compress.py`，接入 `src/apcore/graph.py:525 compress_node`）；断点现成（`src/apcore/checkpoint/store.py:68`，只读回放 `checkpoint/replay.py:33`，接口 `api.py:2302`／`:2315`）；**回滚：全仓 grep `rollback|rewind|revert_to|回滚` 只命中注释，没有任何回滚接口或实现**。现有 `tasks/continuation*.py` 是接着往下做，不是回到过去。
**另两条通用事实（做界面功能都要用上）**：①**新界面功能必须三处同改**——后台路由 ＋ `desktop/main.cjs` 映射 ＋ `desktop/ui/src/store/workbench.ts` 的 action（通用调用链 `desktop/ui/src/lib/bridge.ts:47`）。②前端组件库 `desktop/ui/src/components/ui/` 有 15 件（badge/button/card/checkbox/dialog/dropdown-menu/input/label/progress/scroll-area/select/separator/switch/tabs/textarea/tooltip），**无 command/popover/context-menu/accordion/sheet/resizable**。
**待所有者裁决两件事**：①**对话轮工具调用上限是否放宽到 32／做成可配**（`config/budgets.yaml` 的 `max_conversation_tool_rounds` 现为 16；**本轮未擅自放宽**）；②**回滚口径「从那一点起开一条新的线、旧线仍可查」是否认可**（我们的审计是只追加的，照抄 OpenCode 的「真的还原掉」会毁掉「可核对」这条主线）。
**建议节奏（待 owner 点头后执行）**：第 1、3 位（成本低、交付感强）→ 第 2 位（审批闸门关键补齐）→ 第 4 位（价值高但依赖模型配合，验收口径要写宽）→ 第 5 位拆开，5b 先出口径文档。

## 2026-12-15 第二十三轮：所有者第九轮实测两条的落地（当前；先于下方各段）
**发生了什么**：所有者 2026-12-15 提了两条实测反馈（右侧预览的多个窗口应该是页签而不是上下摞着；右侧面板宽度默认加倍且可以拖拉）。
**口径（契约 v37 第三十七节）**：
1. **一排页签**：面板顶部一排页签，一个窗口一个页签；**下面只显示当前页签那一格**；新开的自动成为当前页签；页签自带关闭按钮；关掉一页签其余照旧在。
2. **宽度默认加倍且可拖**：默认 420 → **840 像素**；拖左边框实时改；拖出来的宽度**记住**（只存本机界面）；最窄 320、最宽 1600。
**落点（接手的人按这个找代码）**：
1. `desktop/ui/src/store/workbench.ts`——新增 `previewActiveId`（当前看哪一格）、`previewWidth`（面板宽度）、`setPreviewActive`、`setPreviewWidth`、`PREVIEW_WIDTH_DEFAULT/MIN/MAX`、`readPreviewWidth`；`addPreviewPane` 里新开的自动成为当前页签；`closePreviewPane` 里关掉的若是当前那一格，当前页签落到剩下的最后一格。
2. `desktop/ui/src/components/layout/preview-pane.tsx`——顶部页签条（`data-testid="preview-tab"`、`preview-tab-close`）、**只渲染当前页签那一格**、左侧拖动把手（`data-testid="preview-resize"`）、`aside` 上带 `data-preview-width`。
3. `desktop/ui/src/app.tsx`——三栏布局改用**行内 `gridTemplateColumns`**（宽度是运行时值，写不进静态 Tailwind 类名）。
4. `desktop/smoke_ui.cjs`——第九轮断言（页签只显示一格／点页签内容换／默认宽度 ≥ 700／拖动宽度跟着变／收起展开页签还在／关一格其余还在）；抓图 `49n-preview-tabs.png`、`49o-preview-resized.png`。
**读数**：`pytest tests -q -k workbench` **260 项全过**（本轮未改任何 `.py`）；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；**窗口级验收 76 屏／76 张不同，全过**。
**接手的人注意**：①**冒烟一次性后台状态不可复用**——每次跑前先 `Stop-Process` 端口 8765 的进程，再单独 `Start-Process`；同一后台跑第二轮会报「Timed out waiting for conversation one in build mode」。②**相邻两屏若像素完全相同**会报「screen never settled into a fresh frame」——新版布局下同一状态会连拍两张，改成切页签再拍。③**别在跑测试的时候改后台源码**（有测试用 `inspect.getsource` 读源码）。

## 2026-12-15 第二十二轮：所有者第八轮实测五条的落地（当前；先于下方各段）
**发生了什么**：所有者 2026-12-15 提了五条实测反馈（同一份文件不许重复传、附件区省地方、发出去立刻上屏、消息里显示附件本身、正文里不要那句技术说明）。
**口径（契约 v36 第三十六节）**：
1. **同一份不重复收**：判据是**内容摘要**（改名再传同一份也拒；同名但内容不同照收，加序号另存）；后台回「此文件已上传」，界面原样显示。
2. **附件区省地方**：图片**只给缩略图**（名字在悬停浮窗里，点缩略图仍然看大图）；文件**第 1 行文件名、第 2 行文件类型**；浮窗里给**完整路径**（本机身份给磁盘绝对路径，模型侧只见项目内相对路径）。
3. **发出去立刻上屏**：界面自己先摆主人那句话；后台回传同一条时按「正文＋附件」认得出，**只显示一份**。
4. **气泡里显示附件本身**：图片是小图、文件是文件牌；正文里那句「对方随这条消息附上了这些文件……」**只给模型看，不给人看**（清单仍随目标给模型）。
**落点（接手的人按这个找代码）**：
1. `src/apcore/workbench/file_api.py`——`import_attachment` 按 SHA-256 判重，回「此文件已上传」；`FileItem`／`AttachmentImported` 带 `absolute_path`（本机身份才有）。
2. `src/apcore/workbench/access.py`——附件入口 `POST /v3/workbench/projects/{id}/attachments` 进客户安全白名单（原先主人自己的令牌传附件直接 403）。
3. `src/apcore/service.py`——`_human_message()`：原话进气泡，**附件清单记在消息的 `additional_kwargs` 里**（随断点落盘）；`src/apcore/contract.py`——`RunRequest.attachments` 与 `MessageView.attachments`。
4. `src/apcore/webui.py`——`_message_view()` 把清单带出来（原先被丢掉，气泡里只剩一句话）。
5. `src/apcore/workbench/project_api.py`——`_split_attachment_note()` 摘掉那句说明；`_conversation_items()` 按「消息自带字段 → 附加字段 → 正文反解」的顺序取清单；**先摘清单、再做对外正文裁剪**（顺序反了会把「【原话（逐字，不得改写）】」放回正文）。
6. `desktop/ui/src/store/workbench.ts`——`echoes`（先摆自己那句话）、`attachmentAbsPaths`（完整路径只给本机身份）、`sendAsUser` 先摆 echo 再发、批量导入逐个捕获错误（某一个重复了不影响后面的）。
7. `desktop/ui/src/components/chat/chat-panel.tsx`——附件区样式、`HoverCard`（纯 CSS 悬停浮窗）、`MessageAttachments`（气泡里的小图与文件牌）、`sameAttachmentList`（回传去重）。
8. `desktop/smoke_backend.py`——一次性后台的 `SlowMarkerMiddleware`（带 `SLOW_ECHO_PROBE` 标记的请求**故意拖慢 3 秒**，用来确定性地证明「立刻上屏」）；`desktop/smoke_ui.cjs`——第八轮的断言与抓图。
**读数**：新回归 `tests/test_workbench_round8_attachments.py` **12 项全过**；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；**全仓回归 `pytest tests -q` 2278 项全过、0 失败**；**窗口级验收 74 屏／74 张不同，全过**；新增抓图 `18e-duplicate-upload.png`、`18f-attachment-compact.png`、`18g-message-attachment.png`。
**接手的人注意两个坑**：①**别在跑测试的时候改后台源码**——有测试用 `inspect.getsource` 读源码，文件在跑的过程中被改会读到错位的片段、出现莫名其妙的失败；②**一次性后台同一条命令里先停再启会起不来**，须分两条（先 `Stop-Process`，再单独 `Start-Process`）。

## 2026-12-15 第二十一轮：所有者反馈「发图片仍然不显示缩略图」的补修（当前；先于下方各段）
**发生了什么**：所有者 2026-12-15 反馈：「你是需要重启工作台吗，我现在测试的工作台，发图片仍然不显示缩略图。」
**查实的真因（两处叠加）**：①**后台按体积直接拒**——取缩略图的入口原先对**超过 2 MB 的图**回"图片太大，摆不了缩略图"；主人发的是**手机照片**（实测那张 **4.1 MB**）——这条入口直接拒绝（实测 HTTP 400）。②**界面静默吞错**——取不到时界面**一声不吭**，只剩一个文件牌，主人看不出**这是图**、更看不出**为什么**。另外：**后台是独立进程，代码改了确实要重启**才吃得到；但**光重启不够**——按原口径那张 4 MB 的图照样被拒。
**补修的口径**：**大图等比缩小后再回**（最长边 1600；不带透明通道存 JPEG q85、带透明通道存 PNG）；**缩不了才报错，且说清原因**；**小图照旧**；体积上限只作"缩不成的兜底"。界面取不到时**写明「缩略图取不到」**并附原因，**不拦着附件**。
**落点（接手的人按这个找代码）**：
1. `src/apcore/workbench/file_api.py`——新增 `_thumbnail_data_url()`（Pillow 等比缩小，最长边 `MAX_THUMB_SIDE=1600`）、`preview_image` 改成**先缩后回**、缩不了才按"太大／读不出来"报错。
2. `desktop/ui/src/store/workbench.ts`——新增 `attachmentThumbErrors`（取不到缩略图的**原因**，人话）；`loadAttachmentThumb` 不再 `catch {}` 静默；增删附件与清空时一并清掉这条记录。
3. `desktop/ui/src/components/chat/chat-panel.tsx`——附件牌上显示「缩略图取不到」（`data-testid="attachment-thumb-error"`）。
4. `desktop/smoke_backend.py`——种一张**好几 MB 的图**（`大图.jpg`）；`desktop/smoke_ui.cjs`——断言**大图也有缩略图**、且**不出现**「缩略图取不到」。
**读数**：新回归 `tests/test_workbench_round7_attachment_thumbnail.py` **3 项全过**（大图有缩略图且最长边不超限／小图照旧／坏图说清原因）；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；**全仓回归 `pytest tests -q` 2266 项全过、0 失败**（按 `PYTHONPATH=src` 跑）；**窗口级验收 71 屏／71 张不同，全过**（新增抓图 `18d-attachment-big-photo.png`）；`scripts/export_workbench_openapi.py --check` **PASS**（39 条路径）；`scripts/check_development_docs.py` **PASS**。
**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v35**，新增第三十五节 35.1–35.4；`docs/contracts/README.md` 索引同步（v34→v35）。
**给所有者的答复口径**：缩略图不显示的根因是**后台对超过 2 MB 的图直接拒绝**（主人发的是 4 MB 的手机照片）**＋界面静默吞错**；现已改成**大图自动缩小再显示**、取不到会**写明原因**；**改了后台代码要重启工作台**才吃得到。

## 2026-12-15 第二十轮：所有者第七轮实测三条（当前；先于下方各段）
**做了什么**：所有者 2026-12-15 提了三条：①「刚才让One Agent 解析一张图片，写文件的申请提了2次，即便我选择了记住我的选择。」；②「Agent 思考过程、调用功能，能否参考OpenCode 的显示样式。点击一次，是展示第一级，可以看到思考 1 秒，Shell等，再点击某条思考，会展开思考的内容。点击Shell，会显示Shell 指令，以及指令的结果。思考和Shell 内容过多时，默认显示一定高度的内容，显示不全，则可以滚动鼠标滑轮查看下面的，右侧不出滚动条（影响体验）。这一块用的是很浅的底色样式，不喧宾夺主。」；③「上传的图片，在输入框的上方，可以点击打开大图，也可以删除。」
**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v34**，新增第三十四节 34.1–34.6；`docs/contracts/README.md` 索引同步（v33→v34）。
**三条的落点（接手的人按这个找代码）**：
1. **「记住」要看得懂**——`src/apcore/contract.py`（`ApprovalView.category_label`／`standing_labels`）、`src/apcore/service.py`（`list_approvals`／`decide_approval` 填这两个字段）、`src/apcore/workbench/approval_options.py`（`base_options` 改「记住」措辞为**「以后『写文件』都不用再问我」**、新增 `card_options` **把它排第一**）、`desktop/ui/src/components/chat/chat-panel.tsx`（卡片顶部写「这一步属于『写文件』这一类」、底部写「记住只对这一类生效（其它类别各记各的）；高危命令照样直接拒」与「已记住免审：…」、`approval-remember-tag` 显眼标签）。**后台口径没变**：记住＝这一类免审、按类别各记各的、高危命令照样直接拒。
2. **过程明细照 OpenCode 两级展开**——`src/apcore/workbench/process_view.py`（**发起与结果合成一条**、结果正文上限 `MAX_RESULT=4000`、读用时、状态中文化）、`src/apcore/graph.py`（`_stamp_reply` 增 `think_seconds`→`response_metadata.apcore_think_seconds`；新增 `_stamp_tool_elapsed`→`additional_kwargs.apcore_elapsed_seconds`；`_run_tool` 计时；自动放行重建消息时**保留 `additional_kwargs`**）、`src/apcore/workbench/project_api.py`（`ActionView` 增 `result`／`elapsed_seconds` 并透传）、`desktop/ui/src/components/chat/chat-panel.tsx`（`ProcessEntry` 两级展开＋`TOOL_LABELS` 中文标签＋`formatSeconds`）、`desktop/ui/src/index.css`（`.noscrollbar`：内容区固定高度、内部滚动、**右侧不出滚动条**；底色 `bg-muted/30` 很浅）。
3. **缩略图能点开大图、能删**——`desktop/ui/src/components/chat/chat-panel.tsx`（缩略图包一层按钮 `attachment-thumb-open` → 弹 `attachment-lightbox`；角上给 `attachment-remove` 删除按钮）。
**接手的人要知道的四件**：
- **①的根因是查实来的，不是猜的**：真实账本 `state/approval-habits.json` 里 `shell`＝记住了免审（auto=true，自 2026-12-15 09:58:50 起），`write`＝只有五次「允许这一次」、**没有**记住；主人点的「记住」**落在跑命令那张卡上**，写文件是**另一类**（各记各的），而卡片当时**没写**这一点，且第一枚按钮是「允许这一次」——手一顺就点了它。
- **用时是量出来的**：模型思考用时与工具执行用时都在**执行那一刻**盖在消息上，随断点落盘；没量到就不显示，**不拿估的数充数**。
- **一次工具调用与它的结果是一条**：界面上一个条目＝做了什么，点开才看指令原文与结果。
- **附带修掉一个真实缺陷**：附件缩略图接口 `/v3/workbench/projects/{id}/files/image` 原先不在客户身份白名单里，客户身份取缩略图报 403「此入口只供内部流程使用」——已加入 `src/apcore/workbench/access.py`（与 `/files/preview` 同性质：只读、项目内）。
**读数**：新回归 `tests/test_workbench_round7_approval_process.py` **8 项全过**；`tests/test_workbench_process_view.py` 按新口径改写后合跑 **13 项全过**；前端 `npm --prefix desktop/ui run typecheck` 与 `run build` 通过；**全仓回归 `pytest tests -q` 2263 项全过、0 失败**（按 `PYTHONPATH=src` 跑；**首跑有 1 项失败**——`tests/test_task_budget_reservations.py::test_two_real_processes_only_one_invoke_and_crash_hold_survives`，**单独重跑即过、复跑全量也过**，属跨进程额度预留用例的偶发抖动，**与本轮改动无关**）；**窗口级验收 70 屏／70 张不同，全过**（新增断言：审批卡片写明类别、「以后不问」排第一、卡片写明「记住只对这一类生效」、过程明细两级展开且展开区 `scrollbar-width:none`、附件缩略图点得开大图删得掉）；新增抓图 `18b-attachment-thumb.png`、`18c-attachment-lightbox.png`、`49b2-process-entry.png`（已同步到 `WB/runtime-screens/`）；`scripts/export_workbench_openapi.py --check` **PASS**（39 条路径，快照已重导出——待批视图多了两个字段）；`scripts/check_development_docs.py` **PASS**。
- **仍未验收**：**所有者尚未亲自在界面上复测本轮三条**；真实客户数据联调与人类第三方独立审核至今未发生；未部署、未推送。

## 2026-12-14 第十九轮：所有者第六轮实测两条与第五轮追加的两问（先于下方各段）
**做了什么**：所有者 2026-12-14 提了四问：①「这是你读一个 word 文档向我申请的权限，这是对的吗？我不是已经同意了 Shell 权限吗？」；②「你的思考过程会重复打印两遍，这是打印和显示问题吗？」；③「我给了一个 pdf 文件，点击正文的 pdf 链接，右侧打不开」；④「点击正文的文件链接，打开右侧侧边栏，应该有一个收缩和打开的图标，根据状态变化图标会变化，而不是关闭。因为右侧侧边栏可以同时打开多个文件或网站 url 窗口，针对每个窗口可以关闭。」
**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v33**，新增第三十三节 33.1–33.7；`docs/contracts/README.md` 索引同步（v32→v33）。
**四问的落点（接手的人按这个找代码）**：
1. **读文档不弹审批**——`config/sandbox.yaml`（`read_document`／`read_image` 登记为 `action: allow`）、`src/apcore/tools.py`（两个只读工具）。**为什么以前会弹**：那时**没有**读文档的工具，模型只能跑命令解 docx，而命令属"要人批"那一类；旧口径的「记住」又只排序不跳过。
2. **思考只印一遍**——`src/apcore/workbench/process_view.py` 的 `_thinking_of()`：**先把已闭合的思考块整段 `sub` 掉**，剩下的开头才是"没闭合"的那一段（先前两段逻辑各数一遍，同一段被数两遍）。
3. **正文里的文件链接点得开**——`desktop/ui/src/lib/markdown.ts`（反引号里的路径与指向本机文件的 Markdown 链接都做成可点的）、`src/apcore/workbench/file_api.py`（`preview_file` 按类型分派：文本／PDF·Word 抽正文／图片给 data URL；`_preview_target` 认**项目内的绝对路径**，项目外一律拒）、`src/apcore/api.py`（预览路径长度上限 500→1000）、`src/apcore/document_text.py`（**共享的抽正文模块**，Agent 与界面同一把尺子）。
4. **右侧多窗口**——`desktop/ui/src/store/workbench.ts`（`previewPanes: PreviewPane[]`、`previewCollapsed`、`addPreviewPane()`／`updatePreviewPane()`／`closePreviewPane(id)`／`togglePreviewCollapsed()`）、`desktop/ui/src/components/layout/preview-pane.tsx`（每格 `data-testid="preview-window"`、单独关闭 `preview-close-window`、面板顶 `preview-collapse`、图片 `preview-image`、说明 `preview-note`）、`desktop/ui/src/app.tsx`（右侧栏 420px↔48px 窄边，收起后 `preview-expand` 是展开图标）。
**接手的人要知道的四件**：
- **收起不是关掉**：面板收起后窗口**都还在**，只是右侧留一条 48px 的窄边，图标从"收起"变成"展开"。
- **预览失败会退回本机读**：绝对路径在后台读不到（多半是文件不在当前项目目录里）时，前端会退回**本机自己读**——相对路径不退回（相对路径读不到就是真读不到）。
- **抽不出文字就说抽不出**：扫描件／纯图片 PDF 给的是"没有文字层"的说明，不是乱码。
- **项目边界不破**：后台只认**项目内**的文件（绝对路径会换算成相对路径）；项目外一律拒。
**读数**：新回归 `tests/test_workbench_round6_preview_thinking.py` **10 项全过**；第五轮那批回归与 `tests/test_workbench_files.py` 定向合跑全过；前端 `typecheck` 与 `build` 通过；**窗口级验收 67 屏／67 张不同，全过**（新增断言：两格预览并存 → 收起（出现 `preview-expand`）→ 展开 → 关一格剩一格 → 关最后一格面板消失；新增抓图 `49l-preview-two-windows`、`49m-preview-expanded`）；`scripts/export_workbench_openapi.py --check` PASS（39 条路径）。
- **仍未验收**：**所有者尚未亲自在界面上复测本轮改动**；真实客户数据联调与人类第三方独立审核至今未发生；未部署、未推送。

## 2026-12-14 第十八轮：所有者第五轮实测反馈四条（先于下方各段）
**做了什么**：所有者 2026-12-14 提了四条：①「记住我的选择，后续的同类审批就不再需要我审核了」；②「上传图片的缩略图显示在输入框的上方，类似 OpenCode 的方式」；③「刚我发的图片让你识别，你返回看不到图片内容……本地读取附件时因中文路径编码问题失败」；④「上传了 pdf 文件……受本轮工具调用上限限制，我未能把 PDF 内的正文抽取出来」。
**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v32**，新增第三十二节 32.1–32.7；`docs/contracts/README.md` 索引同步（v31→v32）。
**四条的落点（接手的人按这个找代码）**：
1. **记住＝后续同类免审**——`src/apcore/workbench/approval_habits.py`（`record` 遇 `allow_remember` 就置常驻授权；按动作类别各记各的）、`src/apcore/workbench/approval_options.py`（写文件这一类也提供「允许，并记住」）、`config/sandbox.yaml`（高危命令仍直接拒）、`desktop/ui/src/pages/settings.tsx`（一键清空 `state/approval-habits.json`）。**旧口径作废**：v25 的「记住只影响排序、不跳过审批」不再成立。
2. **附件缩略图摆在输入框上方**——`desktop/ui/src/components/chat/chat-panel.tsx`、`desktop/ui/src/store/workbench.ts`（`attachmentThumbs`、`loadAttachmentThumb()`）；图片显示小图、其它文件显示文件牌。
3. **看得见图**——`src/apcore/tools.py` 的 `read_image`（本机 OCR 出图里的字）、`stage_file` 改成**看整条相对路径**（目录名带中文也复制副本）。**真因有两条**：先前根本没有看图的工具；图像库在 Windows 上打不开非 ASCII 路径。
4. **读得懂文档**——`src/apcore/tools.py` 的 `read_document`（PDF／Word／文本抽正文）、`config/budgets.yaml`（对话轮工具调用额度 8→16、30→40）、`run_shell` 的提示补上管道覆盖退出码／`more` 不是 cmd 命令／stderr 可见。
**读数**：新回归 `tests/test_workbench_round5_attachments_approval.py` 全过；前端 `typecheck` 与 `build` 通过。
- **仍未验收**：所有者尚未亲自在界面上复测这轮改动。

## 2026-12-14 第十七轮：所有者第四轮实测反馈两条（当前；先于下方各段）
**做了什么**：所有者 2026-12-14 在界面上提了两条：①「输入框做成大框」——`+`、模式牌、模型选择**都摆在框内**，发送改成**图标按钮**（没内容时淡着点不动，有内容时变成可点的发送箭头）；②「提问窗口按参考图改卡片式」——顶部**「N / M 个问题」计数**、问题正文、**「Select one answer」单选列表**、**「Type your own answer..」自填输入**、**「忽略」**。
**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v31**，新增第三十一节 31.1–31.4；`docs/contracts/README.md` 索引同步（v30→v31）。
**两条的落点（接手的人按这个找代码）**：
1. **输入区大框**——`desktop/ui/src/components/chat/chat-panel.tsx`：输入区是一块 `data-testid="composer-frame"` 的**大框**（上半是能写多行的输入区，下半是**框内的操作行**：「＋」`composer-plus`、模式牌 `mode-indicator`、模型选择 `composer-model`、「核对任务草案」`chat-task-draft`、发送 `composer-send` **全在框里**）；发送是**一枚图标按钮且有两态**：**空态 `data-state="idle"`（淡色、点不动）**、**有内容 `data-state="ready"`（实心、可点）**，运行中换成**停止方块** `composer-stop`。
2. **提问卡片**——同上文件（`QuestionCard`：`question-counter`／`question-text`／`question-options`／`question-own-answer`／`question-send`／`question-ignore`）＋`desktop/ui/src/store/workbench.ts`（`questionsOf()`、`PendingQuestion`）。**多题口径**：正文**按空行分块**，**带问号的块 ≥2** 时拆成好几个问题，否则整条正文算一个问题；**一题一题答**，**最后一题答完才把这一轮全部答案一次性发给后台**。
3. **审批卡片同步卡片化**——同上文件（`ApprovalCard`）：编号＋说明，**「批准／拒绝」的语义不变**，**没有「忽略」**。
4. **验收材料**——`desktop/smoke_backend.py::seed_question_conversation`（造一条一次问两件事的会话）、`desktop/smoke_ui.cjs`（大框与发送两态、消息样子、提问卡片计数与「答完一题进下一题」的断言）。
**接手的人要知道的三件**：
- **「N / M 个问题」不是装饰**：M 是真的问题个数（按空行分块数带问号的块）；选项**由后台给**，界面不臆造；**记住过的习惯排最前**（只影响排序，不跳过审批）。
- **多题不是一题一次请求**：答到最后一题才**一次性**发给后台——中途不发，免得 Agent 拿到半截答案。
- **发送按钮两态**：空的时候那枚箭头是**淡的、点不动**（别拿它当"发送失败"）；写了字才变成实心可点。运行中那枚换成**停止方块**。
**本轮验收脚本新增的两个门禁（接手的人要知道）**：
- **窗口被别的窗口盖住时，Chromium 会跳过重画**：DOM 已经变了，抓出来的证据图却还是旧的那一帧（曾出现「提问卡片在 DOM 里、证据图上却没有」）。现在抓图前把窗口**置顶并叫醒**，抓完再数一数**那一块里有多少深色像素**——少了就是没画出来，验收当场失败。
- **「DOM 里有」不等于「屏幕上有」**：提问卡片与大框都加了两条断言——一是**位置**（在窗口可视区内、发送按钮在框内），二是**像素**（证据图那一块真的有内容）。
**读数**：`npm --prefix desktop/ui run typecheck` 与 `run build` 通过；**窗口级验收 65 屏／65 张不同，全过**；第三轮那批后端回归 `tests/test_workbench_round3_visibility.py` **8 项全过**；**全仓回归 `pytest tests -q` 2231 项全过、0 失败**（按 `PYTHONPATH=F:\projects\oneagent-ui\src` 跑；不设这个变量时，子进程会用到 `.venv` 的 `.pth` 指向的**主工作区旧代码**，于是会冒出一批「子进程类」失败——那是环境问题，不是本轮改动）。
- **仍未验收**：**所有者尚未亲自在界面上复测本轮两条**；第三轮那条「命令白名单常驻授权」仍属**建议／待拍板**，没有落地。

## 2026-12-14 第十六轮：所有者第三轮实测反馈六条（当前；先于下方各段）

**做了什么**：所有者 2026-12-14 第三轮在界面上提了六条：任务启动、进度、介入都要看得见；「Shell 每次都弹窗」，要「允许并记住这个习惯」；中文路径不能用；收起菜单要移到侧栏；右侧要内置浏览器；会话窗口排版照 Codex／OpenCode（用户的话打浅蓝／灰底，Agent 返回是开放式信息流，并显示用时与用的模型）。

**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v30**，新增第三十节 30.1–30.8；`docs/contracts/README.md` 索引同步到 v30。

**六条的落点（接手的人按这个找代码）**：
1. **任务看得见（这一条查实是真缺口）**——机制本来就有（放行后自动推进），那条任务真的停住是因为**计划校验把"读回自己刚写出的产物"判成越界**，而界面上没有可点的处理办法。三处改动：
   - `src/apcore/tasks/continuation.py`（`_within_scope`：**读范围并入本次写范围**——写出去的文件紧接着能读回来，仍限这次推进自己写的那些）；
   - `src/apcore/tasks/continuation_resume.py`（`RESOLVABLE` 加上 `plan_file_scope_changed`，原先点「恢复」会被后台拒掉）；
   - `desktop/ui/src/pages/tasks.tsx`（`blockerText` 把机器原因码翻成**人话**，并分两类：**不需要人决定的**给一枚可点的 `data-testid="resume-continuation"`「恢复这次推进」，**必须人拍板的**才指向「待我决定」；`TaskDetailPage` 里**每 4 秒自动刷新**一次，页面切走就停）；
   - `desktop/ui/src/components/chat/chat-panel.tsx`（会话窗口里的任务横幅）。
2. **审批习惯**——**口径不变**：「记住这个习惯」**只影响排序，不跳过审批**（v25 第 25.1／25.2 条）。**命令类常驻授权是新能力，本轮没落地**，只给了**建议／待拍板**（只读命令前缀白名单；写文件／改配置／装依赖／对外发送仍每次问；记进本机偏好账本、可一键清掉）。
3. **中文路径**——路径本身**允许中文**；坏的是两处实现：`src/apcore/tools.py`（**子进程输出先按 UTF-8 解、再按本机编码 mbcs／GBK 兜底**，并给子进程显式设 `PYTHONUTF8=1`／`PYTHONIOENCODING=utf-8`）、新增 `stage_file` 工具（**把文件复制成纯英文名副本**到工作区暂存目录，因为图像库在 Windows 上读不了非 ASCII 路径）；`config/sandbox.yaml` 登记 `stage_file: allow`。仍要如实说明：`run_shell` 仍是 Windows 命令解释器语义；直接按文本读二进制仍会乱码。
4. **收起菜单移到侧栏**——`desktop/ui/src/components/layout/sidebar.tsx`（`SidebarHead`：收起开关、项目名、身份**都在侧栏顶**）、`desktop/ui/src/components/layout/topbar.tsx`（**整行清空**）、`desktop/ui/src/app.tsx`（**不再挂 `<Topbar />`**）。
5. **右侧内置浏览器**——`desktop/ui/src/components/layout/embedded-browser.tsx`（新件，Electron `<webview>`）、`desktop/ui/src/components/layout/preview-pane.tsx`（网址**默认走内置浏览器**，另留「只看文字」页签与「用浏览器打开」）、`desktop/main.cjs`（`webviewTag: true`、`workbench:check-external-url`：**只 http/https、拒本机与内网、20 秒超时**，与既有 `preview-url` 同一把尺子）、`desktop/preload.cjs`、`desktop/ui/src/lib/bridge.ts`。
6. **会话排版与用时、模型**——`desktop/ui/src/components/chat/chat-panel.tsx`（**用户的消息＝右对齐的浅蓝／浅灰底块、不带标签**；**Agent 的消息＝不装框不加底色、开放式信息流**；**用时与模型名贴在回复最下面**，平时淡淡、悬停加深）；数据来自 `src/apcore/graph.py`（`_stamp_reply`：在**产生那条回复的那一刻**把用时与模型名盖在消息的 `response_metadata` 上）、`src/apcore/webui.py`（`_message_view` 读出）、`src/apcore/contract.py`（`MessageView` 加 `model`／`elapsed_seconds`）、`src/apcore/workbench/project_api.py`（`ConversationMessage` 透传）。

**接手的人要知道的三件事**：
- **用时与模型不是事后推的**：这两个数只有产生那条回复的那一刻才知道，**推出来的数就是假数**——所以**量不到就不显示，也不拿别的数凑**。用时＝这一轮从主人开口到这条回复出来的整段时间（模型想了多久、工具跑了多久都算在里面）。
- **「恢复这次推进」不是万能钥匙**：只有**不需要人做决定**的那类卡点才给这枚按钮；**必须人拍板的**（授权不够、结论没给）仍然指向「待我决定」——恢复要绑一次人的结论，所以也要有「人批准」权限才点得了。
- **命令白名单还没做**：「Shell 每次都弹窗」这条**没有落地**，只给了建议。**等所有者拍板**再动。

**读数**：`npm --prefix desktop/ui run typecheck` 与 `run build` 通过；窗口级验收与后端回归的读数见 [STATUS.md](../STATUS.md) 本轮条目。
- **仍未验收**：所有者尚未亲自在界面上复测本轮六条；真实客户数据联调与人类第三方独立审核至今未发生。

## 2026-12-14 第十五轮：所有者第二轮实测反馈五条（先于下方各段）

**做了什么**：所有者 2026-12-14 第二轮在界面上提了五条：思考与工具调用要排在最终结果之前；往上翻时贴着输入框上方浮出一枚往下的箭头；每条会话自带 Plan／Build 模式、随时能切；Agent 在 Plan 模式下要写文件时的权限申请通道与「提示切到 Build」；已落盘文档与公开网址可点击、在右侧面板预览。

**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v29**，新增第二十八节 28.1–28.5 与第二十九节 29.1–29.5；`docs/contracts/README.md` 索引同步到 v29。

**五条的落点（接手的人按这个找代码）**：
1. **过程前置**——`desktop/ui/src/components/chat/chat-panel.tsx`（消息气泡里「Agent 做了什么」那块提到正文之前；样式由上边框改为下边框）。
2. **往下的箭头**——同上文件（离底部 ≥60px 时在消息区右下角浮出 `data-testid="jump-to-latest"` 圆形箭头，点它平滑回到底部）。
3. **每条会话自带模式**——`desktop/ui/src/store/workbench.ts`（新增 `conversationModes`，记在本机 `workbench.conversationModes`；`setMode` 写当前会话，`openConversation`／切回对话页取回；**没有记录的新会话固定 Build**）、`chat-panel.tsx`（模式牌子由不可点的字改成可点的按钮，Plan⇄Build 一点就切）。
4. **Plan 下要写文件**——`chat-panel.tsx`（最后一条助手回复带【待批】、而这条会话现在是 Plan 时，输入框正上方给一枚可点的 `data-testid="switch-to-build"`「切到 Build 模式继续」）。
5. **右侧预览面板**——`desktop/ui/src/components/layout/preview-pane.tsx`（新件）、`desktop/ui/src/app.tsx`（第三栏 420px）、`desktop/ui/src/store/workbench.ts`（`previewPane` 与 `openPreviewPath`／`openPreviewUrl`／`closePreview`）、`desktop/ui/src/lib/markdown.ts`（正文里裸写的网址与文件路径做成可点元素）、`desktop/main.cjs`（主进程读本机文件、取网页正文、用浏览器打开）、`desktop/preload.cjs`、`desktop/ui/src/lib/bridge.ts`。

**接手的人要知道的三件事**：
- **④的缺口在 Plan，不在 Build**：Build 模式写文件本来就走「写文件要人批一次」，界面出的是**可点的审批卡片**；Plan 的工具集是只读的，模型手里**没有写文件的工具**，所以它**根本没有申请权限的通道**，只能把申请写进正文。「给模型一个申请写权限的工具」是**新能力**，标**建议／待拍板**，还没落地。
- **Agent 那段回复：内容对、形式不对**：范围、不做的事、可回滚、验收判据、连「依赖缺失只报告不擅自安装」这种边界都写了；问题是它把一件本该是**审批卡片**的事写成了正文长文，用户要自己从文字里读出「要批什么」。
- **⑤之前没有预留右侧面板**（是「没有这一栏」，不是「做了没做好」）；现在这一栏**只看不改**；取不到内容时说清原因（路径不存在、超时、地址不让看），不装没看见。

**读数**：窗口级验收 **61 屏、61 张不同，全过**；`npm --prefix desktop/ui run typecheck` 与 `run build` 通过。
- **全仓回归的读数（如实登记）**：`pytest tests -q` 本轮 **24 项失败、2199 项通过**；同一台机器上**改动前（干净 HEAD）跑同一套是 25 项失败、2198 项通过**——失败集合完全相同，且**全部是起子进程那几类用例**：本仓 `.venv` 的 `.pth` 指向**主工作区（F:\projects\oneagent\src）的旧代码**，子进程里 `model_key` 字段被旧模型判成多余字段而报错。**这些失败与本轮改动无关，本轮没有引入新的失败。**

## 2026-12-14 第十四轮：所有者实测反馈——界面减法与上游过载重试（当前；先于下方各段）

**做了什么**：所有者 2026-12-14 上午在工作台里逐项实测，提了两条反馈：会话里说“Hello”拿到了【模型接口调用失败（1/3）】；界面上有几处不符合使用习惯。

**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v27**，新增第二十七节 27.1–27.7；`docs/contracts/README.md` 索引同步到 v27。

**落点（接手的人按这个找代码）**：
1. **上游过载自动重试**——`src/apcore/modelcall.py`（新增 `KIND_OVERLOAD`（上游过载）与 `KIND_PROVIDER_LIMIT`（服务商限流）两类；`_classify_error`区分“服务商的 429”与“本租户的费用上限”；`_is_transient`判断哪些错值得重试；`call_model` 里的真正调用变成**有界重试循环**（短退避，中途可叫停））、`src/apcore/graph.py`（`_stop_patch`：说清是**服务商那边忙**、已重试过几次）、`config/budgets.yaml`（`model_call_retry_attempts` / `model_call_retry_delay`）。
2. **左侧图标栏**——`desktop/ui/src/components/layout/sidebar.tsx`（收起时只摆图标，`data-testid="sidebar-rail"` / `rail-nav`）、`desktop/ui/src/app.tsx`（收起时留 52px 的图标栏）。
3. **顶部去产品名**——`desktop/ui/src/components/layout/topbar.tsx`（只留收起按钮、当前项目、当前身份）。
4. **会话窗口减法与按钮挪位**——`desktop/ui/src/components/chat/chat-panel.tsx`（撤掉重复的标题行；「核对任务草案」挪到发送按钮右侧，`data-testid="chat-task-draft"`；删掉会话里的「新建会话」）。

**接手的人要知道的两件事**：
- **重试不能无限，也不该乱来**：鉴权不对、请求本身有问题（如 400）、预算用尽、本租户费用到上限——这四类**重试只是白花钱**，不重试；**超时与断线也不重试**——那种情况结果未知（服务商可能已经收到、已经在跑、已经计费），重发就是重复扣费、重复干活。只有**服务商明确回了话**的临时故障才重试：过载（529）、服务商限流（429）、服务端错误（5xx）。
- **新建会话的入口在项目页**：项目页的会话列表上那枚「新建会话」（`data-testid="conversation-new"`）——会话窗口里已经没有了。

**读数**：窗口级验收 **57 屏、57 张不同，全过**；新回归 `tests/test_modelcall_retry.py` 7 项；**全仓回归 2223 项全过**；`npm --prefix desktop/ui run typecheck` 与 `run build` 通过。

## 2026-12-14 第十三轮：所有者五条意见落地实施（当前；先于下方各段）

**做了什么**：所有者 2026-12-14 提了五条意见，前四条本轮逐条实现并验收，第五条写成书面分析。

**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v26**，新增第二十六节 26.1–26.6（并标注 25.7 的变化：委派不再等人批）；`docs/contracts/README.md` 索引同步到 v26。

**五条的落点（接手的人按这个找代码）**：
1. **「正在做什么」实时显示**——`src/apcore/workbench/project_api.py`（`ConversationMessages.live_actions`：这一轮**还没落成正文**的那一段过程明细；`conversation_stream` 的**推送键带上各段动作数与实时动作指纹**，否则"只有动作、没有正文"的那一段推不出去）、`desktop/ui/src/components/chat/chat-panel.tsx`（`LiveProcessBlock`，**默认收起**，与 `ProcessBlock` 同一口径）、`desktop/ui/src/store/workbench.ts`（推送写 `detail`）。
2. **委派自主＋并行**——`config/sandbox.yaml`（`delegate_task` 由"要审批"改为**自动放行**）、`src/apcore/sandbox.py`（放行也带着规则里写明的授权）、`src/apcore/graph.py`（工具节点把委派攒起来用 `ThreadPoolExecutor` **同时**跑；子线程按调用号区分）、`src/apcore/subagents/delegate.py`（`build_request` 统一交接单、`sub_id` 区分子线程、上下文显式继承）、`src/apcore/memory/layers.py`（账本追加加锁）。
3. **附件任意路径／直接粘贴**——`src/apcore/workbench/file_api.py::import_attachment`（文件抄进项目 `附件/` 目录，回**项目内相对路径**；同名加序号不覆盖；10 MB 上限；没绑目录明确拒绝）、`src/apcore/api.py`（`POST /v3/workbench/projects/{project_id}/attachments`）、`desktop/main.cjs`（附件路由＋`workbench:clipboard-files` 剪贴板图片/文件）、`desktop/preload.cjs`、`desktop/ui/src/store/workbench.ts`（`importAttachment`／`attachFromComputer`／`attachFromClipboard`）、`desktop/ui/src/components/chat/chat-panel.tsx`（「+」里两项新入口＋输入框粘贴收成附件）。
4. **会话列表搬家**——`desktop/ui/src/components/chat/conversation-list.tsx`（新增）、`desktop/ui/src/pages/projects.tsx`（项目页列出本项目会话）、`desktop/ui/src/pages/chat.tsx`（顶栏会话切换器）、`desktop/ui/src/components/layout/sidebar.tsx`（撤掉左下角会话列表）、`desktop/ui/src/components/chat/chat-panel.tsx`（主区"新建会话"）。
5. **书面分析**——`docs/eval/one-agent-upgrade/对标公开Agent的优势差距与优化方案.md`（优势、差距与优化方案；新能力一律标「建议／待拍板」）。

**权限口径（别踩）**：委派自主**不等于**放开权限——子任务拿的是**父任务当时的权限**，不多不少；父 Agent 自己写文件仍然要主人点头；**要人拍板的那一步仍在父级停一次**（子 Agent 拿不到人）。

**读数**：窗口级验收 **57 屏、57 张不同，全过**（证据 `WB/runtime-screens/`）；全仓 `pytest tests -q` **2216 passed、0 失败**（首轮曾有 3 处失败——`_conversation_items` 改成返回"正文＋实时动作"三值后，三处旧用例还在按两值解包，已一并改掉，见 `tests/test_workbench_chat_scroll_and_task_status.py` 与 `tests/test_workbench_conversation_stream.py`）；新回归 `tests/test_workbench_attachments.py`（4 项）＋改写的 `tests/test_subagents.py`／`tests/test_workbench_process_view.py`／`tests/test_scenario_scope.py`；`npm --prefix desktop/ui run typecheck` 与 `run build` 通过；OpenAPI 快照已重导出、`--check` PASS。

**本轮验收脚本的改动（接手的人要知道）**：
- 会话列表搬走以后，验收脚本里**不能再从侧栏找会话**：`conversation-item` 现在只在**项目页**；会话切换走顶栏 `conversation-switcher`（原生 `select`，改值要派发 `change` 事件）。
- 「+」菜单新增两项后，脚本要断言 `menu-add-from-computer` 与 `menu-add-from-clipboard`（radix 菜单靠指针事件打开，`.click()` 不触发）。
- 「正在做什么」实时块要有一条**正在做、正文还没出来**的会话作证据：`desktop/smoke_backend.py::seed_running_conversation`（最后一条助手消息只有工具调用、没有正文）。
- **每轮验收前必须重启一次性后台**（`desktop/smoke_backend.py` 是长驻进程，临时数据目录只在启动时新建）。

**本机启动工作台的正确姿势（脱离控制台）**：
```powershell
# 一次性后台（供验收用）
$env:PYTHONPATH = "F:\projects\oneagent-ui\src"
Start-Process -FilePath ".\.venv\Scripts\python.exe" -ArgumentList "desktop\smoke_backend.py" `
  -WorkingDirectory "F:\projects\oneagent-ui" -WindowStyle Hidden

# 给所有者手动实测：脱离控制台起（否则 Ctrl+C 会连工作台一起杀掉）
Invoke-CimMethod Win32_Process -MethodName Create -Arguments @{
  CommandLine = "powershell -NoProfile -ExecutionPolicy Bypass -File F:\projects\oneagent-ui\scripts\start_workbench.ps1"
}
```

**未做**：未部署；**工作台那条【待批】（FDE 调研落盘）仍待所有者本人拍板**；所有者尚未亲自复测本轮五条。

## 2026-12-13 第十二轮：所有者追加八条意见落地实施（先于下方各段）

**做了什么**：所有者 2026-12-13 在上一轮基础上追加八条意见，本轮逐条实现并验收。

**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v25**，新增第二十五节 25.1–25.9；`docs/contracts/README.md` 索引同步到 v25。

**八条的落点（接手的人按这个找代码）**：
1. **待批给可点选项**——`src/apcore/workbench/approval_options.py`（后台按动作类别派生，一批里混了多类按最重的那类给；写文件类**不提供**"记住"；**不预选**）、`src/apcore/workbench/approval_habits.py`（本机偏好账本 `state/approval-habits.json`，可清）、`src/apcore/service.py`（`list_approvals`／`decide_approval` 挂选项）、`src/apcore/api.py`（`GET/DELETE /v1/approval-habits`）、`desktop/main.cjs`（两条新路由）。
2. **工作台老是被关掉**——根因：**后台与界面同在一个控制台，工具 shell 的进程组被 Ctrl+C 连杀**。规避：**脱离控制台启动**——`scripts/start_workbench.ps1`（用 WMI `Win32_Process.Create` 起，不挂在当前控制台），或直接双击桌面上的启动脚本。
3. **落点**——`src/apcore/workbench/artifacts.py::workspace_for`（项目目录优先；没绑目录用`文档/One Agent/<项目名>`）、`src/apcore/service.py::_project_workspace`（提交运行与续跑同源）；**不落进 One Agent 产品仓库目录**；**没绑目录的项目工具能力仍然关闭**（只改落点、不放宽能力）。
4. **"Agent 做了什么"**——`src/apcore/workbench/process_view.py`（新增：思考／工具调用／工具结果）、`src/apcore/workbench/project_api.py`（`ConversationMessage.actions`，**只给带"人批准"权限的内部主体**）、`desktop/ui/src/components/chat/chat-panel.tsx`（`ProcessBlock`，**默认收起**）。
5. **开 subagent 的条件**——现状口径写在契约 25.7：`delegate_task` 在沙箱里是**要审批**的；批了这一步之后这一轮**临时**获得"可写项目＋可委派"并**随子图收回**；子 Agent 继承父级的模型／授权／场景／工作目录／预算，**深度上限 1**，**拿不到人**（要人批准的那一步必须在父级停一次）。
6. **审批卡片位置**——`desktop/ui/src/components/chat/chat-panel.tsx`（卡片紧挨输入框上沿；记住后不再重复解释提醒，只把该项排最前并标「（按你的习惯）」）。
7. **「+」与模式**——`desktop/ui/src/components/chat/chat-panel.tsx`（`AttachmentPicker`、模式菜单）、`desktop/ui/src/store/workbench.ts`（`mode`／`attachments`）、`src/apcore/workbench/project_api.py`（`SendMessage.mode/attachments`、`_tool_set_for`）、`src/apcore/tools.py`（`TOOL_SET_PLAN`＝只读）、`src/apcore/memory/assemble.py`（`plan_mode` 口径）。
8. **任务入口／进度／产出**——`desktop/ui/src/pages/tasks.tsx`（`NextStepPanel`／`ProgressPanel`／`OutputPanel`，推进记录移到下面）、`desktop/ui/src/store/workbench.ts`（`loadTaskDetail` 取产出）。

**读数**：窗口级验收 **54 屏、54 张不同，全过**（证据 `WB/runtime-screens/`）；全仓 `pytest tests -q` **2209 passed、0 失败**（20 分 13 秒）；新回归三份共 15 passed；`npm --prefix desktop/ui run typecheck` 与 `run build` 通过；OpenAPI 快照已重导出、`--check` PASS。

**本轮查出的两个验收脚本坑（省得再踩）**：
- **每轮验收前必须重启一次性后台**（`desktop/smoke_backend.py` 是长驻进程，临时数据目录只在启动时新建），否则上一轮的同名资料行残留会选错行（表现为"调取原文"入口凭空消失）。
- **radix 下拉菜单靠指针事件打开**，`element.click()` 不触发；验收脚本改派发完整指针事件序列（`pointerdown → mousedown → pointerup → mouseup → click`）。
- **偶发**：本轮出现过一次"关掉一枚标签页"那一步超时（重跑即过，与本轮改动无关）。偶发就**重跑一轮并重启后台**，别急着改产品代码。

**本机启动工作台的正确姿势（脱离控制台）**：
```powershell
# 一次性后台（供验收用）
$env:PYTHONPATH = "F:\projects\oneagent-ui\src"
Start-Process -FilePath ".\.venv\Scripts\python.exe" -ArgumentList "desktop\smoke_backend.py" `
  -WorkingDirectory "F:\projects\oneagent-ui" -WindowStyle Hidden

# 给所有者手动实测：脱离控制台起（否则 Ctrl+C 会连工作台一起杀掉）
Invoke-CimMethod Win32_Process -MethodName Create -Arguments @{
  CommandLine = "powershell -NoProfile -ExecutionPolicy Bypass -File F:\projects\oneagent-ui\scripts\start_workbench.ps1"
}
```

**未做**：资料"公开"开关这一轮不做；未部署；**工作台那条【待批】（FDE 调研落盘）仍待所有者本人拍板**；所有者尚未亲自复测本轮八条。

## 2026-12-13 第十一轮：所有者拍板后的五条意见落地实施（当前；先于下方各段）

**做了什么**：所有者对评估轮的四问拍板后（任务必须挂项目；会话保留为讨论区、可后补；
资料挂项目、"公开"这一轮不做；暂停／恢复露在界面上），**这一轮把五条意见逐条实现并验收**。

**契约**：`docs/contracts/workbench-multi-identity.md` 升 **v24**，新增第二十四节 24.1–24.7
（任务与会话分开／归属统一／资料挂项目／产物默认落点／放行留档持久可见／暂停恢复上界面／补齐自动刷新）；
`docs/contracts/README.md` 索引同步到 v24。

**五条意见的落点（接手的人按这个找代码）**：
1. **回复自动刷新、删「立即刷新」**——`desktop/ui/src/store/workbench.ts`（`subscribeConversation`／`pollConversation`／
   `bridge().stream()` 调用点）；旧界面 `desktop/renderer/app.js` 同步撤掉按钮。
2. **改名移到面包屑、删「重命名」**——`desktop/ui/src/pages/chat.tsx`（面包屑就地改输入框）＋
   `desktop/ui/src/components/chat/chat-panel.tsx`（删按钮）；旧界面 `app.js`＋`style.css`（`.crumbname` 悬停样式）同步。
3. **任务与会话分开**——`desktop/ui/src/pages/tasks.tsx`（任务页「新建任务」独立立项，默认产物名预填）、
   `desktop/ui/src/store/workbench.ts`（`startStandaloneTaskDraft`）；后台仍允许无项目任务，桌面界面不提供该入口。
4. **归属统一（资料挂项目）**——`desktop/ui/src/pages/materials.tsx`（「归到哪个项目」下拉）、
   `src/apcore/workbench/uploads.py`（`project_id` 可空＝个人草稿，建档校验可见性，列表按项目筛）。
5. **产物默认落点**——`src/apcore/tasks/service.py`（`default_artifact_path`／`_with_artifact_checks(explicit=)`）、
   `src/apcore/tasks/models.py`（`RevisionSpec.artifact_path`）。
6. **放行留档持久可见**——`src/apcore/tasks/start_requests.py`（放行记录落库）、
   `src/apcore/workbench/task_start.py`（自动推进结果与原因一并留档）、列表按批准权限裁 `release_basis`。
7. **暂停／恢复上界面**——`src/apcore/workbench/access.py`（客户可读推进配置、可暂停；**恢复不给客户**）、
   `desktop/ui/src/pages/tasks.tsx`（暂停／恢复面板）。

**本轮查出的新缺陷（已修，记住这条）**：`detail` 槽被会话页与任务页共用，
**一条迟到的会话推送会把任务详情冲掉**，界面上变成"没有取到任务进度"。
改法：推送与轮询**只在会话页**写该槽；`openConversation` 显式切回会话页；修订入口**现取**任务详情再进修订页。

**读数**：窗口级验收（真起 Electron、不发模型请求）**52 屏、52 张不同，全过**（证据 `WB/runtime-screens/`，
新增断言：面包屑改名、无「重命名」／「立即刷新」、任务页独立建任务并校验默认产物名 `交付-独立建立的任务.md`、
资料页挂项目、放行留档离开再回来仍可见）；全仓 `pytest tests -q` **2192 passed、0 失败**（12 分 09 秒）；
`npm --prefix desktop/ui run typecheck` 与 `run build` 通过；OpenAPI 快照已重导出。

**两条本机环境事实（省得再踩）**：
- 跑测试必须设 `$env:PYTHONPATH="F:\projects\oneagent-ui\src"`——本工作区的 `.venv` 是主工作区的 junction，
  可编辑安装指向**主工作区旧代码**，不设则约 25 项另起子进程的回归假失败（基线同源失败 23 项）。
- 窗口级验收**每轮前必须重启后台**（`desktop/smoke_backend.py` 是长驻进程，临时数据目录只在启动时新建），
  否则上一轮的同名任务／资料行残留会选错行。

**未做**：资料"公开"开关这一轮不做；未部署；所有者尚未亲自复测本轮改动。

## 2026-12-13 第十轮：所有者实测五条意见的现状评估（先于下方各段）

**做了什么**：所有者在新界面上实测后提了五条意见（不自动刷新、「立即刷新」按钮不需要、
「重命名」按钮不需要改点面包屑、任务与会话分开、归属统一、以及「自检」任务放行后
"没有自动推进"并质疑表单全靠手敲）。按所有者要求，**这一轮只做评估，没动一行产品代码**。

**查清的结论（都有代码与实测证据）**：
1. **不自动刷新是换栈时的回归**——后台与主进程的推送能力一直完好，旧界面有订阅＋轮询兜底，
   **新界面只挂了监听、从未发起订阅**（`desktop/ui/src/store/workbench.ts:974-987`，
   `bridge().stream()` 全仓无调用点）。契约 v14 早就要求"回复一产出就自动上屏"。
2. **面包屑两代都是纯文字**（新 `desktop/ui/src/pages/chat.tsx:5-16`）；改名链路本身完好。
3. **后台早就允许任务独立建**（`src/apcore/tasks/service.py:337-361` 两个来源字段皆可选），
   **只有界面强制"对话→核对任务草案"**。缺口：任务页无新建入口、**"暂停/恢复"后台有界面没有**、
   验收在交付页、"终止"只停后续派发。
4. **归属现状不齐**：会话必有项目、项目文件必有项目、**任务项目可空**、
   **资料既无项目归属也无"公开"字段**（按身份可见，`ownership.py:122-139`）。
5. **"没有说清产物放在哪个文件，验收没有对象"是一件事不是两件**（`auto_push.py:145-149`）：
   **目录早就自动**（`artifacts.py:53-88`），**缺的只是产物文件名默认值**
   （`default_artifact_name` 已写好但全仓无调用点）；"验收对象"是界面自造的误解。
6. **顺带查出**：「放行留档」只在放行那一刻可见，重新打开任务详情**整块消失**（新旧同病）。

**落盘**：`docs/eval/one-agent-upgrade/WB/任务与会话分离与归属评估.md`（评估全文）；
`STATUS.md` 同步；`DEVELOPMENT.md` 升 1.98。

**要所有者拍板四件事**：①任务是不是必须挂项目（建议：要）②会话是否保留为讨论区（建议：保留、可后补）
③资料是否挂项目、"公开"这一轮做不做（建议：挂项目、"公开"这轮不做）
④"暂停/恢复"是否露在界面（建议：要）。**拍板后按"低风险先做"顺序实施。**

## 2026-12-13 第九轮：界面照 OpenCode 工作台模仿一套（当前；先于下方各段）

**做了什么**：所有者 2026-12-13 提了界面那几条——滚动条最右侧且半透明、模型回复的粗体与表格、
多会话开成顶部标签页并在名字右侧给运行指示、标签页下面加面包屑、把一般不用的入口藏起来，
并问了一句「LLM的回复……是LLM 回复的MD格式就自带，还是OpenCode自己做了格式化」。

**那个问题的答案**：**模型回的就是带记号的 Markdown，排版是客户端做的**（OpenCode 的解析与消毒
都在客户端，服务端不预渲染 HTML）。我们自写了一个渲染器（`desktop/renderer/markdown.js`）：
**先当纯文本转义再拼 HTML**，比"先解析再消毒"更保守，也不引第三方库。

**读数**：窗口级验收 **50 屏、49 张不同，全过**（新增五处断言：更多分组默认收起、标签页与切换、
面包屑、Markdown 排版、样式表里确实写着半透明滚动条与运行指示）；
全仓 `pytest tests -q` **2186 passed**（本轮只动界面与验收脚本，服务端未改）。

**怎么再跑一次**（本轮改动只在界面，跑法与上一轮相同）：
1. 后台：`.venv\Scripts\python.exe desktop\smoke_backend.py`（端口 8765，不发模型请求）；
2. `cd desktop; $env:ONE_AGENT_WORKBENCH_URL="http://127.0.0.1:8765";
   $env:ONE_AGENT_UI_EVIDENCE=<本仓 WB/runtime-screens>; npm run smoke:ui`。
   **改过界面代码必须重启后台**再测（旧进程不含本轮改动）。

**仍未验收，别当成完成**：所有者尚未亲自在界面上复测这轮改动；
真实客户数据联调与人类第三方独立审核至今未发生。

**同一分支上还修了一处托管侧门禁**：静态扫描报"新增 4 处命中"（这轮新增的只读联网能力带来的），
处置是**一处代码加固**（解析搜索结果页前拒绝带实体声明的内容）＋**其余逐条写理由接受**。
本地按同一套口径复算：总命中 21、已接受 21、新增 0；新增回归 2 passed；
全仓 `pytest tests -q` 2188 passed（比上一轮多 2 项）。
另外记下一条机器自身的毛病：自托管机器的 PATH 里有个"看着在、实际打不开"的目录，
作业会在"装依赖"那一步崩——起运行器前先把这类目录从 PATH 剔掉。
细节见 `docs/contracts/ci-pipeline.md` 第 8 节。**托管侧实跑已确认六个阶段全绿**
（文档登记表、凭据扫描、个人信息扫描、静态扫描、回归测试、探针，结论"通过"）。

## 2026-12-11 第八轮：真实模型端到端跑通整条业务闭环（15 步、15 屏）（先于下方各段）

**做了什么**：把"权限闸门拦下 → 有权的人给出结论 → 客户提出重做 → 再放行 → 新版本新计划 →
真实执行 → 交付检查 → 客户接受"这后半段也用真实模型在真实后台（开发库）上跑通，
做成可重复脚本 `desktop/real_e2e.cjs`（窗口里真实点击；执行计划这一步客户界面不提供，由放行人身份走后台接口）。

**读数**：**15 步全过、15 屏 15 张不同**（`WB/real-model-screens/`，附 `real-e2e-summary.json`）；
累计花费 **0.434 元**（平台 24 小时额度 200 元）；`desktop` 的 `npm run check` 与 `node --check desktop/real_e2e.cjs` 通过。

**过程中定位并修掉的三个真实缺陷**：
- **动作身份复用**：动作身份按（任务、版本、动作键）认，同一份计划再跑一次会撞上旧动作、闸门不再触发；
  闸门那一跑改用**新的计划身份**（内容不变，换的是这一次执行的来历）。
- **结论引用的产物路径必须真实存在**：否则重做后的第一步读不到文件，动作判成"结果不明"、运行卡在"恢复"态无法恢复。
- **点击要等元素出现**：列表异步加载，在第一帧上点会扑空；点击与行操作改为轮询等待。

**桌面启动器**：新增 `scripts/start_workbench.ps1`，桌面上的 `启动 One Agent 工作台.cmd` 调用它。
复用已健康的后台；谁起后台谁关后台。

**两条待定口径（如实上报，未自行拍板）**：
- 计划要求读一个**不存在的文件**时，动作判成"结果不明"、运行卡在"恢复"态无法恢复——
  要不要改成可判定失败并交人决定下一步，待所有者定。
- **服务商侧的 429 被报成"本租户调用额度已到上限"**（`modelcall.py` 的 `_classify_error` 把上游 429 归为限流，
  `runstate.py` 的 `rate_limited` 条目据此对外措辞），与事实不符：本轮触发的是**服务商套餐额度用满**，
  我们的租户只花了 0.43/200 元。改不改口径待所有者定。

**怎么再跑一次**（同第七轮的命令，把密钥换成机器上仍可用的一把）：
1. 后台带着密钥启动（`.venv\Scripts\python.exe -m uvicorn apcore.api:app --host 127.0.0.1 --port 8000`）；
2. `scripts/prepare_real_e2e.py` 备授权与令牌（密钥写到仓库之外）；
3. `cd desktop; $env:ONE_AGENT_REAL_SECRETS=<密钥文件>; $env:ONE_AGENT_UI_EVIDENCE=<证据目录>; npx electron real_e2e.cjs`。
**每跑一次会在开发库里留下一个项目、一条会话、一个任务和它的运行与交付**——跑之前先想清楚要不要清。

**仍未验收，别当成完成**：真实客户数据联调与人类第三方独立审核至今未发生；
v1.0 定版与客户群 Bot 未开工；未部署、未推送（仓库无远程地址，只做本地提交）。

## 2026-12-11 第七轮：真实模型端到端验收 + 修掉两个真实缺陷（当前；先于下方各段）

**做了什么**：在真实后台（开发库）上把和模型有关的全流程真实走通，并做成**可重复的端到端脚本**——
`desktop/real_e2e.cjs`（窗口里真实点击；执行计划这一步由放行人身份走后台接口），
配 `scripts/prepare_real_e2e.py` 备授权与令牌。

**改完裁剪后重跑真实端到端**：仍是 8 屏 8 张不同，客户视图干净；
默认租户的约束台账没有再出现新的假约束（修复在真实链路上的读数）。

**修掉的两个真实缺陷**：
- 对话页把模型的思考过程原样显示给客户 → 对外视图统一裁剪（`workbench/views.py`）；
- 产品自己拼的"【原话（逐字，不得改写）】"被当成用户立的规矩写进约束台账 →
  约束提升只认用户亲口说的话（`textnorm.owner_words`）。
另修掉放行接口在真实模型下超时的问题（客户端放行请求超时放宽到 5 分钟）。

**回归读数**：逐文件跑，**164 个测试文件、合计 2037 项通过、0 失败**（唯一一次失败是跨进程预算竞态用例在高负载下"子进程没在时限内就位"，已只放宽就位等待时限、不变量断言未放松，同样重负载复现 5 次全过）。

**读数**：真实模型端到端 **8 屏、8 张不同**（`WB/real-model-screens/`，附 `real-e2e-summary.json`）；
新增回归 `tests/test_workbench_message_projection.py` **7 passed**；累计花费 **0.173 元**。

**怎么再跑一次**：
1. 后台带着密钥启动：`$env:MINIMAX_API_KEY = $env:MINIMAX_API_KEY_STARTER` 后
   `.venv\Scripts\python.exe -m uvicorn apcore.api:app --host 127.0.0.1 --port 8000`；
2. 备授权与令牌：`.venv\Scripts\python.exe scripts/prepare_real_e2e.py`（密钥写到仓库之外）；
3. `cd desktop; $env:ONE_AGENT_REAL_SECRETS=<密钥文件>; $env:ONE_AGENT_UI_EVIDENCE=<证据目录>; npx electron real_e2e.cjs`。
**每跑一次会在开发库里留下一个项目、一条会话、一个任务和它的运行与交付**——跑之前先想清楚要不要清。

**契约已升 v10**（新增第十节"对外正文的裁剪"）：客户看到的正文只留用户自己的话与模型的正式回答；
改完这层裁剪后重跑了离线窗口级验收，仍是 46 屏、45 张不同。

**清理口径（所有者 2026-12-11 决定，已执行）**：两个一次性个人令牌留到自然过期；
默认执行授权 PA-07 与默认租户默认授权保留到 2026-12-12 到期；开发库账本保留，
指向一次性临时目录的产物条目不提交。

**仍未验收，别当成完成**：真实客户数据联调与人类第三方独立审核至今未发生；未部署、未推送。

## 2026-12-11 第六轮：客户安全启动与任务级决定已实现（46 屏）（当前；先于下方各段）

**做了什么**：把此前"只有界面、没有写入口"的两条补成契约并实现——客户安全的**启动**
（提出请求 → 等有权的人放行 → 才产生规划作业）与任务级的**人的结论**（结论留档 → 仍需一次显式启动）。
**先契约后代码**：工作台契约升 v9（第九节＝所有者 2026-12-11 定下的四条口径，5.4＝新接口表），再按契约实现。

**四条已定口径**：①默认执行授权来自租户配置里写明的默认授权，没写就明确拒绝、不降级；
②客户点"开始推进"只是提出请求，有权的人放行后才产生规划作业；
③放行与给结论只能由带"人批准"权限的主体作出，留档署名为其主体名；
④结论落档后仍需一次显式启动：客户点"按新要求重做"→ 有权的人再放行 → 才产生新版本与新计划。

**怎么验的**：窗口里真实走通"客户提出请求 → 等放行 → 放行留档 → 给出结论 →
客户提出重做（版本仍是 1）→ 再放行（版本 2，新要求里带上人的结论）"。
客户身份点放行、点记录结论一律 403（服务端按路径形状判，不靠客户端藏按钮）。

**取证口径改了一处**：截图曾拍到"上一屏"的旧帧，长页面还会只拍到页首、关键内容在画面外。
现在抓图前把要证明的那句话滚进窗口，强制整窗重绘，连续两帧一致且不同于上一屏才落盘，否则直接失败。

**读数**：Electron 扩展 smoke **46 屏、45 张不同**（首屏与"切换身份"后那屏同为身份页，不相邻）；
启动与结论新回归 `tests/test_workbench_task_start.py` **8 passed**；客户安全 HTTP 面回归 **6 passed**；
契约回归 `tests/test_workbench_api_contract.py` **5 passed**；`npm run check`、OpenAPI 快照 `--check`（31 路径）、
开发文档清单检查通过；全仓回归 **163 个测试文件全部通过、0 失败**（逐文件跑，合计 2030 项通过）。

**仍未验收，别当成完成**：对话回复页因发送会派发模型请求，仍未取窗口证据；
真实客户数据联调与人类第三方独立审核至今未发生；未运行真实模型、未用真实客户数据、未部署、未推送。

**下一步建议顺序**：①对话回复页的窗口证据（需要不派发模型请求的读回复方式，或另行批准跑一次真实请求）；
②按 `DEVELOPMENT.md` 第 2.6 节继续同步契约/版本/STATUS/HANDOVER；③全仓回归跑完再提交。
**不要**为此运行真实模型、开真实客户数据或自行拍板授权口径。

**运行命令**：先 `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe desktop/smoke_backend.py`
（独立终端），再 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765`、
`ONE_AGENT_UI_EVIDENCE=<本仓 WB/runtime-screens>` 下 `cd desktop; npm run smoke:ui`。
**每轮跑之前要先重启一次性后台**：它复用同一个临时目录，上一轮写入的文件、已撤回的资料与已吊销的令牌会带进下一轮。
抓图编号按流程顺序连续排（现为 01..46）——重跑前先清空 `WB/runtime-screens/`。
仓库无远程地址，只做本地提交不推送。

## 2026-12-11 第五轮：剩余页面的窗口级验收（39 屏）（当前；先于下方各段）

**做了什么**：只补证据，不扩功能面，也不动任何授权口径。此前还有四块只有代码、没有窗口证据：
**上传资料全链路**、**没绑目录的项目文件能力是否真的关着**、
**同一项目里的第二条会话是否独立**、**令牌失效后界面会不会把旧数据留在屏幕上**。

**怎么做的**：
- **上传资料**：选本机文件 → 填同意凭据（谁同意／依据／范围）→ 上传 → 详情里能看到这三样 →
  **调取原文到本机**（读原文留痕）→ 撤回 → 回执显示"附件删除 1"。
- **没绑目录的项目**：文件页写明"文件读取、写入和命令均关闭"；服务端也拒
  （403"项目未绑定本地目录"）——不靠客户端藏按钮。
- **同一项目的第二条会话**：两条会话各自独立、正文不串台；换一个项目，会话列表里没有别处的会话。
- **令牌失效**：后台把令牌吊销后，客户端下一次请求拿到 401，界面回到身份页并提示"身份已失效"，
  上一页的项目、任务、资料**都不再留在屏幕上**。
- 一次性后台加第三个"会被吊销"的本地令牌（主体与客户侧相同，所以失效前看得到同样的数据），
  并加一个**仅本机**的吊销入口：令牌从租户里被摘掉，与管理员吊销走同一条服务端事实。
- 验收脚本里替换原生文件选择框与保存框——**产品代码的对话框路径一行没改**，
  只是由脚本代替人给出"选中的文件"和"保存位置"。

**读数**：Electron 扩展 smoke **39 屏、38 张不同**（首屏与"切换身份"后那屏同为身份页，本就相同）；
工作台定向后端 **192 passed**；客户安全 HTTP 面回归 **6 passed**
（新增两条：没绑目录的项目文件能力在服务端关闭；令牌被吊销后一律 401 且不返回任何旧数据）；
`npm run check`、OpenAPI 快照 `--check`、开发文档清单检查通过；
全仓回归读数见 `DEVELOPMENT.md` 版本变更记录与 `STATUS.md` 顶部。

**仍未验收，别当成完成**：任务级"批准后继续"的安全契约与客户安全的规划/启动入口仍缺；
对话回复页因发送会派发模型请求，仍未取窗口证据；真实客户数据联调与人类第三方独立审核至今未发生；
未运行真实模型、未用真实客户数据、未部署、未推送。

**下一步建议顺序**：①先补"客户安全启动"与"任务级决定"两条契约（先契约后代码，服务端事实源）；
②再补对话回复页的窗口证据（需要不派发模型请求的读回复方式，或另行批准跑一次真实请求）；
③按 `DEVELOPMENT.md` 第 2.6 节同步契约/版本/STATUS/HANDOVER；④全仓门槛满足后再跑全仓回归。
**不要**为此运行真实模型、开真实客户数据或自行拍板授权口径。

**运行命令**：先 `PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe desktop/smoke_backend.py`
（独立终端），再 `ONE_AGENT_WORKBENCH_URL=http://127.0.0.1:8765`、
`ONE_AGENT_UI_EVIDENCE=<本仓 WB/runtime-screens>` 下 `cd desktop; npm run smoke:ui`。
**每轮跑之前要先重启一次性后台**：它复用同一个临时目录，
上一轮写入的文件与已撤回的资料会带进下一轮（曾表现为"写入核对"等不到）。
抓图编号按流程顺序连续排（第六轮重排后为 01..46），新增段落后旧编号会整体前移——
重跑前先清空 `WB/runtime-screens/`，否则会留下上一轮的旧编号文件。
仓库无远程地址，只做本地提交不推送。

## 2026-12-11 第四轮：人批准留档的窗口级证据 + 修掉两个真实缺陷（先于下方各段）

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

**基线**：HEAD 仍是 `c5cfd61`，Codex 的第二包增量全部**未提交**（Electron 客户端、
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

**用户最新指令**：One Agent 第二包代码没有完成就继续开发；因本轮 token 将尽，现要求总结并交接给 OpenCode。接手时先完整读取仓库根目录 `AGENTS.md`、`DEVELOPMENT.md`，依版本清单读源文档，并核对本节与实际 Git 差异。保留全部未提交改动，不重复第一包全仓回归。现行顺序：WB 第一包已完成 → **第二包 Electron 继续编码及验收** → M5；Web 工作台暂缓。当前 HEAD 仍是 `c5cfd61`，本批改动均未提交、未推送。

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

本次基线 HEAD `c5cfd61`，保留已存在的设计文档和 23 屏图集未提交差异；新增 `src/apcore/workbench/{project_api,file_api,access}.py`、项目台账与任务服务修订、新 `/v3/workbench/*` 路由、项目过滤任务列表、`desktop/` Electron 43 初版。已更新 `scripts/export_workbench_openapi.py` 和 23 路径离线快照，测试 10 passed，`npm run check`、快照 `--check`、`git diff --check` 通过。Electron 依赖已在本地安装，`node_modules` 被 `desktop/.gitignore` 排除，尚未完成窗口级操作/截图。

下一步按 UI-DESIGN 页面 ID 对照真实接口：先补任务级进度和决定投影及资料上传撤回、文件差异确认；再验证身份切换、跨项目隔离、失败态与全部关键页面。当前客户端仅有身份、项目、会话、任务、资料清单、文件预览、交付列表的真实数据初版；待决定/知识/草案仍占位。旧项目/线程接口仅给有批准权限主体，个人令牌走新工作台入口。定向测试通过不等于第二包完成；目标效果、真实客户联调、独立审核均未测。当前不启动全仓回归，因最小闭环仍未稳定。

## 2026-12-10 接续核对（第二包准备中，优先于下方交接时点的“下一步”）

**后续同日决定（现行）**：所有者已批准管理员预签个人令牌、桌面端不签发或沿用本机免鉴权身份、客户不调用内部流程入口而看任务级进度、最小界面验收范围；要求**真正开工编码前先审核整套界面设计**，并进一步明确项目内多会话、跨项目上下文隔离、可选本地目录与受控文件读写。现行候选为 [UI-DESIGN.md](UI-DESIGN.md) 0.4、[23 屏总览](ui-overview.png)、[逐屏图](ui-screens/)与[静态原型](ui-gallery.html)，含项目列表／新建／首页／无目录状态、不同项目和同项目会话、项目文件与写入核对、对话到 Task 草案及原决定／资料／交付页面；旧[单张风格参考](electron-ui-concept.png)只作历史。工作台口径契约为 v3（方向明确，**未实现**）。现有代码 Project.root 必填、旧未绑定项目线程回退仓库根、线程读取只按租户授权，不能直接给客户用。当前下一步是审核整套页面与项目/会话/文件/任务级进度/决定 API 缺口，再开产品代码；不按下方历史“先补响应、再开第二包”直接编码。现行 DEV-ROOT 1.62，EXEC-ORDER 1.19 未变；M0–M4 无影响。

接手时入口 DEV-ROOT 1.58、EXEC-ORDER 1.19；已核对 STATUS、第一包 DESIGN/RESULTS、工作台契约 v1 与实际代码。接手时 HEAD 为 `c5cfd61`（比下方第一包 HEAD 多一次仅文档交接提交），工作区干净；本次新增第二包接续核对在 [DESIGN.md](DESIGN.md)，尚未修改产品代码、尚未运行第二包行为验证。第一包的 2002 passed 仅是历史基线，不能算第二包结果。

现行选择仍是 WB 第二包（Electron）。现有 `tenancy.authenticate` 支持 Bearer 与本机默认租户免鉴权，`service.issue_token` 要 `manage_tokens` 且可签可吊销的租户令牌，Electron 客户端尚不存在。内部流程写响应仍返回 `IntakeAttempt`／`PlanningJob`／`RepairCycle`／`SupervisionObservation` 等完整对象；第一包契约已列为缺口，未误写为已修。只读路由模型探针实际发现 `executeIntakeAttempt` 含 `dry/model_key/preauth_id`、`advancePlanningJob` 含 `dry/model_key/plan_id/preauth_id/revision_id`，不能靠 Electron 隐藏字段解决。

本次无真实模型调用、无生产数据、无部署或推送；独立审核与真实客户联调仍未发生。交付前复核开发规约版本、实际差异与新证据。下方的“HEAD 应为 35f3971 / 工作区干净”仅是交接提交前的历史基线。

> 写给接手本仓的下一个开发 Agent（当前是 Codex）。本文只作指针与约束，
> 事实以本文列出的源文档和实际代码为准；本文与代码冲突时以代码与源文档为准，
> 并按 `DEVELOPMENT.md` 第 2.6 节把差异同步回来。
> 记录时间：2026-12-10；对应提交：`35f3971`（本地提交，**仓库无远程地址，未推送**）。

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
3. **看实际 git 状态**：`git status` 与 `git log --oneline -5`。当前应干净，HEAD=`35f3971`。

## 二、基线与读数（可复现）

| 项 | 读数 |
|---|---|
| HEAD | `35f3971 feat(workbench): 工作台与多身份包第一包（后台多身份口径 + 上传同意凭据）` |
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

## 十一、2026-12-13 界面 VI 调研与本机启动排查（本轮新增，接上文）

### 11.1 所有者对会话标签页的具体意见（待实施）

关闭按钮**悬停才出现**；标签页**更宽**（让 × 不紧挨窗口标题，避免误点）；
**当前会话用深灰整块底**，不要下方一条粗线。
这三点已对照 OpenCode 源码核实，OpenCode 的做法是：关闭按钮默认透明（悬停/键盘聚焦才出现）、
标签固定宽 224px（最小 28px、高 28px、圆角 6px）、当前会话用 overlay-pressed 叠出整块深灰底。

### 11.2 OpenCode 界面用的是哪一套

**自研**，不是现成通用框架：SolidJS + Tailwind v4 + Kobalte + 自研组件库 @opencode/ui（MIT），
外加自研令牌（CSS 变量 --v2-*）与 JSON 主题、自研图标与动效。
详细对照与三条路线的可行性评估见 WB/UI-VI-调研与可行性.md（该文件已落盘，含成本、风险与建议顺序）。

### 11.3 本机把工作台起起来的正确姿势

- 必须用**分支代码**：PYTHONPATH=F:\projects\oneagent-ui\src（.pth 默认指向 main 工作区的旧代码）；
  **真实数据目录** AP_HOME=F:\projects\oneagent\.agent；模型密钥只从环境变量读
  （MINIMAX_API_KEY_STARTER → 映射为 MINIMAX_API_KEY），**不打印、不落盘**。
- 启动脚本：.scratch\start_desktop_local.ps1（用 Start-Process 拉起，输出重定向到
  .scratch\start_desktop_local.out.log / .err.log；Electron 自己退出时无报错，只有
  WSALookupServiceBegin failed with: 10108 这类 Windows 网络通知噪声）。
- 后台发现信息：F:\projects\oneagent\.agent\runtime\workbench-runtime.json（端口、进程号、一次性令牌）。
- **界面停在身份页 / 报"没有可用模型"＝ 这次实例没连上后台**（后台已不在或一次性令牌对不上），
  不是模型或密钥的问题；用上面的姿势重起一次即可自动连上（实测：身份 desktop、模型目录 4 个来源、
  16 个项目、标签页/面包屑/Markdown 排版全部正常）。
- 想在运行中的界面上读真实状态（本轮用过）：electron . --remote-debugging-port=9333
  ＋ Node 里的 CDP 脚本读 state 与 DOM。**注意**：界面里的 location.reload() 会被
  desktop/main.cjs 的 will-navigate 拦截，所以"清本地存储再刷新"这条路走不通，要改状态得在页面里直接改。

## 十二、2026-12-13 界面框架选型调研（本轮新增，接上文）

### 12.1 结论（供接手者直接用）

- 业界主流：**React ＋ TypeScript ＋ Vite ＋ Tailwind CSS v4 ＋ shadcn/ui（Radix 作无样式底座）**。
  证据取自各仓库 `package.json`：Orca（React 19.2＋Tailwind 4＋radix-ui＋`@shadcn/lint`）、
  Goose 桌面版（Electron 45＋React 19＋Tailwind 4＋一整套 `@radix-ui/*`）、
  Cherry Studio（React 19＋Tailwind 4＋Radix）、Void（React 19＋Tailwind）、
  Continue GUI（React 18＋Tailwind 3，老一代）、assistant-ui（React 19＋radix-ui）、
  LobeChat（React 19＋Emotion，网页）、Open WebUI（Svelte 5＋Tailwind 4，网页）；
  **OpenCode 是 SolidJS ＋ Kobalte 的异类**；**Codex 的 CLI 是 Rust、桌面 App 不开源**。
  **Cline／Roo Code／Jan／AnythingLLM 未取到 `package.json`，未纳入结论。**
- 我们的迁移难度：**业务逻辑与造 DOM 是分开的，IPC 与后台不动**；
  已有 `desktop/smoke_ui.cjs`（50 屏断言）可作回归网；视图层重写约 2～4 人周，接线 2～3 人日，令牌表 1 人日。
- 推荐：React 路线；分步为 **0 令牌表 → 1 接线 → 2 新旧并存先迁会话页 → 3 逐页迁 → 4 打包前纳入构建产物**，每步可停。
- 全文：`WB/UI-框架选型调研.md`（与上一轮的 `WB/UI-VI-调研与可行性.md` 配套）。

### 12.2 待所有者定的三件事

1. 视图层选 **React（推荐）** 还是 **Vue**；
2. 是否接受**引入构建步骤（Vite）**——这是拿到统一组件与令牌的门票，也是这条路的主要代价；
3. 是否**先做第 0 步（令牌表）**——与选哪条路无关，建议先做。

## 十三、2026-12-13 界面已换用 Orca 同款前端技术栈（本轮新增，接上文）

### 13.1 一句话现状

界面已经不再是原生 JS：新界面是**独立的前端工程 `desktop/ui/`**
（React 19 ＋ TypeScript ＋ Vite ＋ Tailwind CSS v4 ＋ shadcn 写法 ＋ radix-ui 底座 ＋ zustand ＋ lucide-react），
**旧界面原样保留**，没构建过就自动回退旧界面。

### 13.2 接手者必须知道的几件事

- **新界面工程位置**：`desktop/ui/`，**有自己的 `package.json` 与 `node_modules`**。
  `desktop/node_modules` 是指向主工作区的 **Junction**，**新依赖不要装进那里**。
- **构建**：`cd desktop/ui; npm run build`（产物在 `desktop/ui/dist/`）；类型检查 `npm run typecheck`；
  桌面侧也有快捷脚本 `cd desktop; npm run build:ui` / `npm run typecheck:ui` / `npm run dev:ui`。
- **回退**：删掉 `desktop/ui/dist/` 再启动桌面端即回到旧界面（`desktop/main.cjs` 的 `rendererEntry()` 自动判断）。
- **界面入口在 `desktop/main.cjs`**，不是 `renderer/app.js`；`preload.cjs` 的 IPC 桥**没有动过**。
- **整套 VI 的落点**：`desktop/ui/src/index.css` 的**设计令牌表**（`@theme inline`，明暗两套）。
  组件里**只写语义名、不写死色值**；要改配色就改这张表。
- **会话标签页三条规格**：固定宽 224px；关闭按钮悬停/聚焦才出现；当前会话整块深灰底。
  实现见 `desktop/ui/src/components/chat/tab-strip.tsx`。
- **状态都在一个 store**：`desktop/ui/src/store/workbench.ts`（zustand）。
  **派生值必须纯函数 ＋ `useMemo`**，别在 store 上返回新数组——那会让界面崩（本轮踩过）。
- **Markdown 渲染**：仍是自写的 `desktop/ui/src/lib/markdown.ts`，**先转义再拼 HTML**，安全口径没变。

### 13.3 怎么把界面跑起来验收

```powershell
# 1) 起一次性后台（每次跑验收前都要重启，用干净的临时数据目录）
cd F:\projects\oneagent-ui
$env:PYTHONDONTWRITEBYTECODE='1'; $env:PYTHONPATH='F:\projects\oneagent-ui\src'
Start-Process -FilePath ".venv\Scripts\python.exe" -ArgumentList "desktop\smoke_backend.py" `
  -WorkingDirectory "F:\projects\oneagent-ui" -WindowStyle Hidden

# 2) 构建 + 跑窗口级验收（真起 Electron、不发模型请求）
cd desktop\ui; npm run build; cd ..
$env:ONE_AGENT_WORKBENCH_URL='http://127.0.0.1:8765'
$env:ONE_AGENT_UI_EVIDENCE='F:\projects\oneagent-ui\.scratch\smoke-screens-react'
npm run smoke:ui
```

- **PATH 里那个打不开的目录**（`…\OpenAI\Codex\bin`）起进程前要从 PATH 剔掉。
- 后台**不重启**就会用上一轮的种子数据，上一轮已撤回/停止的东西会让断言失败。
- 读数：**50 屏、50 张不同，全过**；证据 50 张已同步到 `WB/runtime-screens/`；
  全仓 `pytest tests -q` **2188 passed、0 失败**（服务端未改）。

### 13.4 未做与待定

- **未部署**；改完必须**重启后台**再测（旧进程不含本轮改动）。
- **旧界面暂不删**：等所有者在新界面上亲自复测通过后再删。
- 所有者尚未亲自复测这轮界面改动；真实客户数据联调与人类第三方独立审核至今未发生。
