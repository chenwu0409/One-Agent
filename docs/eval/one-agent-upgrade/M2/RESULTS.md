# M2执行证据

## 2026-12-04 P00 首项实现与客户端范围评估

已落实用户批准：DEV-ROOT1.14/EXEC-ORDER1.2/M-TWO-PLAN0.2后，接入端评估升DEV-ROOT1.15/M-TWO-PLAN0.3。共享接口/最小Web操作现在做；重Web建设暂缓；Electron为后续候选，无安装/开发。真实UI最低验收不变，执行顺序1.2不变。

修改前264项src/tests/显式配置与依赖已复制、记录SHA，SOURCE-BASELINE为后续对照输入，不是行为或真人时间基线。P00唯一测量契约m2-effects及eval/delegation_effects.py已实现；10个新合成fixture/原话/判据/digest与PROTOCOL已保存。新增比较逻辑不调用模型/工具，不接管生产Task状态。覆盖缺测unknown、真人/Agent区分、时间区间合并、同case重复拒绝、材料/协议/配置变化拒绝、人工改产物不计自主完成、关键失败优先。

实际关联命令：.venv312/Scripts/python.exe -m pytest tests/test_delegation_effects.py tests/test_development_docs.py -q -p no:cacheprovider；20 passed in23.79s，exit0，会话30492已终态。之后仅文档范围澄清，文档注册检查再次PASS，无产品源码新增变化，不重复20项。环境沿CPython3.12.14/.venv312。本轮未全仓：A最小产品闭环尚未实现，按DEV5.1局部验证。未重跑M1测试或真实样本。

目标对应G01/G02/G04/G05/G06/G08，W00/W14，M2-P00/P06；契约m2-effects/DEV06/DEV10，AC-E01及O测量。当前：测量定义/比较实现通过离线检查；真实业务/真人计时/独立效果审核未执行，不宣称O达成。每例正式运行前仍需冻结具体criterion/profile、模型/资源/权限/评分config和真实payload准入；不以当前fixture存在冒充可运行代表任务。

本轮MiniMax新增0，累计228109/500000，历史25607另列，无在途/未知。未提交/部署/改MAEF/外发私有材料，保留已有差异。下一继续P01实体/API卡和持久接续配置，A相关项合批稳定后关联验证；P00真实对照采集依冻结映射/操作者计时，不伪造零人工。


## P01首条接续链

已接通唯一ContinuationPolicy/TaskContinuation、配置/启用/推进/停止、原子Job/Run归属、租约/令牌、原规划响应对账、原监督执行、规则Delivery；HTTP/Local/remote/JS SDK同义，显式worker推进同一领域入口。模型/工具原实际入口重新核对owner、版本、授权、预算及路径范围。历史配置不隐式启用，模型自报不授予验证通过，人的接受仍null。跨Revision自主规划资格保守累计，不通过新键或版本清零。

实际离线检查：初轮20项为17通过/3失败，合成提案缺原接口要求的options导致流程未入Run，原失败XML保留；只补测试有效方案，不放宽产品。关联89通过78.89秒（91926终态），覆盖新接续、原规划/工具/监督/评审worker/文档；随后补进程/回滚/额度/输入反例，P01专项26通过18.97秒（82798终态）。最后调整创建幂等回执先于现行可用性检查并新增反例，P01最终27通过72.96秒（66676终态），输入/每轮JUnit摘要见P01-VERIFICATION.json。集合重叠不相加；没有一次新全仓。真实新进程在socket禁网下完成同Plan剩余执行/独立规则交付，原模型一次、实际写一次，预算不重置；并发/停止/未知均有实际调用和文件检查。

实现/工程：P01首项已实现并验证；查证/自动语义与代码检查/有界修复/P05真实UI仍需继续，A未收口。离线ScriptedChatModel只证明控制，不证明真实理解或人工监督下降；未独立审核。JS语法与文档检查PASS。无真实模型新增，累计228109/500000。用户新近已明确认可0.3客户端边界并要求继续，保持核心优先、Web最小、Electron暂不开发。

下一P02先定义明确披露的只读材料快照：经原动作网关真实读取，绑定版本/回执后送原Planner；新读取/数据综合/Intake lookup全量扩展分清实现状态，不把直接传递输出当综合。相关项稳定后按影响关联验证，不重跑原M1或无变化的89项。


## P02只读参考资料首项

已实现明确context_paths披露、真实read_file_chunk/Action/结算/文件摘要→不可变快照→原Planner payload，默认空字段省略/旧planning-v9协议保持；来源变化、回执不一致、停止阻断。读取完成的新进程禁网复用原回执不重读；片段8000字符上限且eof/范围真实。首项只读参考资料≤2、不与写目标重合、不将CSV全量送模型；动态needs_context、多轮、Intake lookup、程序统计上下文、待编辑目标前镜像仍未完成。

实际关联106通过458.61秒（46809终态）；补模型消失/已知未派发无进展退出后48增量通过121.08秒（74566终态），不重复106。随后静态查出内部读取Run可能被既有评审/交付当作工作，新增context-read-v1及真实归属分类兼容首项single-action旧记录；自动评审、自动核验、显式Delivery/语义/代码输入均挡住内部读取；项目有正确旧报告也不能因此收口。该边界67关联通过205.47秒（51792终态），覆盖实际旧报告反例及旧业务验证/交付/Review worker，未重复旧规划故障窗口集。各集合重叠不相加，原报告/输入摘要P02-VERIFICATION保留，无全仓。

真实模型新增0、累计228109/500000；所有模型为明确合成离线角色，不能称真实理解效果或监督下降。实现/工程为P02首项，不是A/M2验收；UI/真人时间/独立审核仍未发生。工作台已由用户恢复，工具确认goal=active，后续按持续目标推进。

下一P03先接原ReviewAutomation独立评审归属，再原RepairCycle，最后代码检查的受限父授权派生；不用第二个评审/修复循环。依照契约先定义后开发，明确缺口与原有能力，关联稳定后验证。


## P03语义评审接缝与离线验证事件（当前进展）

已新增明确ReviewBinding、父/子归属，同事务复用原自动评审配置prepare/commit/stop；实际admit_job/check_active追加父状态/范围和累计Task检查资格，交付后停用owned自动化但保留已确定评审事实；原人工配置不接管。P03-REVIEW.xml记录3个收集错误（停止helper漏冒号，后已修并逐源码compile）；随后P03-REVIEW-FINAL为61通过/1失败181.88秒。该失败发现worker路径没有覆盖review_jobs已导入的构造函数，发生实际评审1次，非第二个脚本替身调用。

意外实际调用1151输入+168输出=1319，已将原Task/ReviewJob/预算/预授权与DB只读归档到INCIDENTAL-REVIEW记录指定目录；Task预算无未知预留，已结算。m27注册映射MiniMax-M2.7及官方base_url，无独立HTTP模型回显，不归为Highspeed冻结效果评测。新累计229428/500000，余270572，更早25607单列，历史255035；金额TokenPlan实际未知，记录中的0.0038283仅配置价格估计，不作账单金额。该结果不计M2正式案例，不为通过重抽真实调用。

修复只改变测试依赖：同时patch models和review_jobs构造入口，tests/m2_test_support为新增M2模块阻断HTTPX真实同步/异步transport，保留明确MockTransport可用，并有实际阻断反例。P03-OFFLINE-GUARD 60通过159.22秒（94364终态），只给离线工程结论。

随后补任务版本归属门禁（task-continuation v4）：已启用版本的新Run/PlanningJob/ReviewAutomation/RepairCycle必须属于父；enforce在创建事务中，原历史请求先重放；失败enable/未启用配置不夺取人工工作；enabled_at为服务器实际首次成功启用记录，旧lease_token可证明历史启用而不补造时间。当前P03-OWNERSHIP关联会话60033尚运行，不能先写通过；未全仓，无新真实请求。当前未编码修复归属链，别把纯Review通路误当整个P03或M2-A完成。


## P03修复/检查归属与有界scope增量终态

原归属123通过340.65秒；原修复关联67通过976.898秒（含新增7个实际规则/语义错误修复、旧失败保留、轮次/父停止/范围/快照/Task资格场景）。随后底层单次评审归属反例先2失败暴露问题，保留BEFORE报告，实际修复沿原ReviewJob/CodeCheckJob创建/领取/派发入口及父未接管检查守卫。

2026-12-04恢复核对：原会话98528/23886已不可用，但最终XML已存在并核实：P03-CHECK-OWNERSHIP为74通过941.913秒，P03-CHECK-BINDING为9通过85.315秒，均0失败/错误/跳过；不重复执行。前者验证新增检查归属门禁及原独立检查/自修复消费者，后者只验证有界scope准备/收窄/原父额度与撤销，尚未接入policy/Job/worker/API。下一继续自动代码检查主链及必要契约/API；人工恢复/P02余项/最小UI/B/效果仍未完成，M2未验收。累计真实229428/500000不变。

原会话退出码在恢复后不可得，不补造；最终XML与摘要均记录P03-REPAIR-VERIFICATION.json。历史测试起点未采集源指纹，不能用当前摘要冒充旧输入。各测试集有重叠、不相加；未全仓/真实模型新增/独立审核/效果验收，所有既有差异保留未提交。


## P03自动代码检查主链工程验证

2026-12-04 P03自动代码检查关联终态：原会话40165 exit0，52通过370.54秒（XML370.54），0失败/错误/跳过。产品worker完成合成独立检查失败→原周期实际改文件→同父grant新manifest复验→新Delivery，旧失败不改、次数/停止/未知不重发及API/两SDK只读范围预览通过。P03-CODE-CHECKS-VERIFICATION保存报告摘要和运行中输入快照对比（起点未采集不补造）；真实模型/WSL新增0，累计229428/500000。尚非A/M2验收。下一补累计检查引用缺失须fail-closed，再按DESIGN已核对接缝定义/实现人工恢复，之后P02余项/最小UI/B/效果。

当前唯一契约task-continuation v7/check-dispatch v1。原preauth账本直接预留具体派生action，不新建子额度；scope冻结任务/版本/项目/判据/完整方法/runner/全部文件，公共新建检查仍不能客户端伪造归属。所有新增模型使用唯一类型schema，默认空字段省略，旧精确Job路径兼容。原代码检查器/runner和MAEF未改，独立OS和真实语义效果不由合成回执替代；真实UI、人的监督计时和独立审核仍未执行。


## P03控制事实与恢复首项

累计资格的两项反例2失败→类型/可达/归属门禁修复后11通过163.68秒（72139 exit0）；之后补公开advance的缺失引用等待、额度稳定原因及原规则/资料/语义消费者6通过121.39秒（18066 exit0）。报告摘要P03-CAPACITY-VERIFICATION，均是恢复首项前的输入，不拼成新完整回归。

2026-12-04 P03恢复首项已编码/待验证：唯一ResumeContinuationRequest/ContinuationGrantChanges/ContinuationResumeDecision，原冻结policy+追加决定派生effective_policy，授权消费者统一使用；HTTP/两SDK/薄JS resume已接通。只允许实际阻断已解除的needs_decision，初始尚无owned工作可明确换grant，未知/停止/次数耗尽和已有Job补权均不借首项解锁。契约task-continuation v8，现行上层规范1.15/1.2/0.3不变。原会话99450正在关联验证，报告P03-RESUME.xml；已出现新增测试失败，静态定位有5处SDK异常预期误用领域Conflict（service._store实际转ServiceError），尚待原终态查完整失败再修，不改运行输入、不重复启动。代码/上下文/语义初始补权正例与原修复消费者同批验证。真实模型/WSL新增0，累计229428/500000；A/M2未验收。下一先接原99450结果，保留失败，仅修复实际缺陷/夹具并复验受影响项；已有作业补权/未知回执安全对账、P02余项/最小UI/B/效果仍待继续。


## P03恢复首项与后台唯一归属收口

2026-12-04恢复首项：首轮34通过/5 SDK异常预期夹具失败，原5修正后全部通过23.10秒（53389 exit0），原34复用，不称一次39全绿。随后默认worker双重调度2项反例实测失败，owned池改为仅由父选择后29关联通过267.95秒（13917 exit0，全局HTTPX阻断），恢复原资料再同父/Run完成且不消耗等待中的子尝试。真实新增0，229428/500000；M2未完成。下一接未派发规划Job及原Run的明确补权，沿原身份/计数/恢复事实，不创建假租约。

恢复证据P03-RESUME-VERIFICATION；后台选择P03-WORKER-VERIFICATION。前者产品未为SDK夹具失败改动；后者仅改worker旧池选择，不新建执行/恢复/验证循环。关联集合重叠不相加，未全仓/真实效果/独立审核。


### P03既有作业补权关联验证

2026-12-04 P03既有规划/Run执行补权：56项关联通过561.45秒（15014 exit0），启动前293文件摘要与终态完全一致。原Job明确重绑、原Run/Action/Cycle补权接续、无假lease、计数/原失败保留、暂停公共入口拒绝和closed显式事实复核均通过；原恢复/监督/修复消费者同批覆盖。真实新增0，229428/500000。下一补原ReviewAutomation/排队CodeJob授权及原已落盘代码回执只读接纳；未知不重派。A/UI/B/真实效果仍未完成、不全仓。
输入与原命令见P03-WORK-REAUTH-INPUTS.json；实际XML及前后核对见P03-WORK-REAUTH-VERIFICATION.json。原已通过M1和前批worker集未重跑；全仓尚未到业务闭环稳定检查点。


### P03原检查补权与capture

2026-12-04 P03检查补权/原capture接纳：67项关联通过616.53秒（54255 exit0），启动前294文件摘要与终态一致。原ReviewAutomation票据补权、原queued Review/CodeJob身份保留、父/子授权事务回滚、父等待时原已存有效capture零重派接纳、停止/材料变化和无capture未知拒绝均通过；原评审/代码检查/绑定/API/文档消费者同批覆盖。真实新增0，229428/500000。下一P02按已有CsvSalesSummary明确口径接结构化汇总→原Planner；动态多轮/Intake/前镜像、最小UI/B/效果仍未完成，M2未完成、不全仓。原已准备规划响应的父暂停接纳及known-not-dispatched代码Job显式再授权仍保留缺口，不能当已解决。
实际输入/命令/报告及前后核对见P03-CHECK-REAUTH-INPUTS及VERIFICATION；新增8项纵向/负例，测试总数与前批有重叠，不累加。工作台goal工具实读usageLimited，工具不能恢复，本轮按用户继续授权执行；不伪称active、不重置目标或预算。


### P02有界CSV上下文

2026-12-04 P02结构化CSV查证63关联通过418.63秒（29790 exit0），启动前353项源码/测试/配置依赖及规范文档摘要与终态一致。实际10000行程序汇总→原Planner合成模型实际payload→真实report.json→独立整数分Verifier/Delivery通过，原CSV不改且原行标记未外送；文本混合/原context-v1消费者、来源/回执变化拒绝、原业务口径待决定、停止及真正新进程只复用已完成读取通过。真实新增0，229428/500000。下一接P05最小Web入口（共享后端、显式配置/启用/恢复/停止/真实状态/交付）；P02动态轮次/Intake/前镜像、P03剩余窗口、B/效果仍待完成，不全仓、不进入M3/M4。
原命令、353输入及真实终态见P02-CSV-CONTEXT-INPUTS/VERIFICATION/XML。与前批集合重叠，不累加测试数；只有计算/文件/子进程是真实控制证据，不当作模型理解或监督时间效果。


### P05编码与真实浏览器验证未执行

2026-12-04窗口总结/暂停接续点（用户要求总结）：上层DEV-ROOT1.15/EXEC-ORDER1.2/M-TWO-PLAN0.3未变；现行领域契约task-continuation v13、planning-context v3、review-automation v3、check-dispatch v2、isolated-code-checks v4、planning-jobs v10、recovery v4、supervision v3。HEAD仍18d023310f1c204dd569a1d09828f6eb08b88a32，所有既有差异保留、未提交/部署/MAEF修改。

本轮三批终态：P03-WORK-REAUTH 56 passed/561.45秒（15014 exit0，293起点输入未变）；P03-CHECK-REAUTH 67 passed/616.53秒（54255 exit0，294输入未变）；P02-CSV-CONTEXT 63 passed/418.63秒（29790 exit0，353输入含规范文档未变）。各有INPUTS/VERIFICATION/XML，集合重叠不累加；之前M1及worker旧证据复用，未全仓。CSV是真实程序/实际文件/独立整数分重算/真实新进程，规划/评审模型及代码执行回执为明确离线合成，不冒充真实LLM/OS效果。

最新未验差异P05：static/continuation-workbench.js、task-workbench.js、console.html及api.py新静态路由已接一次配置/启用/恢复/停止/状态/Delivery，关闭界面不取消后台、GET不推进、已接管版本禁用重复新建、内部读取不当交付。三JS node --check与文档注册检查PASS；尚无真实UI通过。scripts/probe_m2_continuation_ui.py提供独立AP_HOME/合成项目/实际HTTP服务与原worker，真实HTTP模型外连阻断；初次STOP与stop目录冲突已修且失败保留P05-SERVICE-BEFORE。第二服务B已因20分钟上限正常结束，69514已收尾；浏览器工具IAB两次不连接，native Chrome调用长时间卡住并返回expired continuation。最终HTTP请求0/模型调用0/授权用量0，P05-UI-STATUS为not_verified，不能说页面正常或真实后台全链已验证。不要访问已过期59170端口或重复旧服务目录，后续验证需新隔离目录。CURRENT-INPUTS为当前交接摘要，非过去测试起点；63/67通过不覆盖其后P05代码。

下一优先：先在可用浏览器测试环境验证/修正P05真实UI链（真实写响应、原worker、实际文件与Delivery、必要恢复和停止）；浏览器不可用先保留阻断，推进独立P02动态needs_context/多轮、Intake lookup、待编辑文件前镜像/并发保护，以及P03原已保存规划响应在父暂停时安全接纳和已证明not_dispatched代码Job的显式接续。此后A完整纵向稳定才进入P04/P05-B条件/改口影响/有效复用，再P06真实配对效果、真人监督测量与独立审核；不把UI或局部控制测试代为A/M2验收，不提前全仓或进入M3/M4。

真实MiniMax本轮新增0，累计229428/500000、余270572；更早25607单列。没有真实模型/测试服务在途，无生产资料访问/外发。真实效果前仍须精确冻结MiniMax-M2.7-highspeed映射、样本/判据/config/wire及预算预留，不直接沿m27默认模型，不重抽旧失败；缺真人用时保留null。工作台goal最后实读usageLimited、工具不能恢复，不伪称active；本轮依用户继续授权工作，现按用户要求保存窗口总结。后续从AGENTS→DEVELOPMENT→当前区接续，勿按下方旧下一步重复已通过验证。


### M2-D02：工作台范围传递偏差审查（2026-12-05）

原要求的后台优先意图→M-TWO-PLAN0.3写为“重Web暂缓”且“最小Web现在做”（原306/307行）→7.1（原231行）仍强制真实浏览器→DEV-ROOT1.15登记“真实UI最低验收不变”（原63行）→contract v13与HANDOVER原11行把Web验证排到下一优先。源证据及修改前摘要见WORKBENCH-SCOPE-AUDIT.json。原文实际会引导遵规Agent继续Web，应纠正规约表达及验收依赖，不能只责怪后续模型。

现按用户明确决定：DEV-ROOT1.16/EXEC-ORDER1.3/M-TWO-PLAN0.4、task-continuation v14与M2效果协议v2同步。Web含最小版全部延期未验；后台契约/实际API纵向继续，未来Electron复用；代码任务自身视觉判据保留。历史输出和已通过56/67/63证据不改。本次没有产品/测试改动、无全仓/浏览器/真实模型/部署/MAEF修改。

进度原因仅按可核对材料报告：最近三批pytest约27分钟，不能据此解释全天；浏览器一原工具调用耗时2604秒约43分钟，另有连接失败/审批等待；完整全天时间未记录，不能给出伪精确百分比。执行组织问题包括恢复接缝拆分过细、工作台进入关键路径、失败止损与历史文档重复核对开销，不能把延期全部归给模型/测试或权限。

纠偏交付核对：文档注册PASS，源/顺序/契约/STATUS/HANDOVER当前区均指向M2-D02；与上窗口CURRENT-INPUTS对比297个非文档文件，实际差异[]。本次只改文档；没有重新跑产品测试。人工语义核对不冒充已安装通用语义检测器。

## P02有界动态规划查证（2026-12-05）

原批次65162：103 passed in 828.81s；356项输入未变，0真实模型调用。唯一类型/契约先行，context_strategy=on_demand显式启用；原Job/ProposalAttempt/Action/Receipt/Task预算贯穿两轮，只读证据后继续规划。越界、无进展重复、次数耗尽、未知与停止不新增派发；真实新进程仅接续封存，发布中断原子回滚后复用原响应。详细证据P02-DYNAMIC-CONTEXT-VERIFICATION.json及XML；未做全仓、真实效果、独立审核，Intake/前镜像/其他P03/A/B仍待完成。

## P03原规划响应事实接纳（2026-12-05）

106 passed in 703.29s，357项输入未变。原run/reconcile在父needs_decision只用observation_only共用输入/接纳，零模型/工具/纠正；原Plan/Job/journal及动态Request原子发布，入库再次阻止停止竞争；原父等待，明确恢复后继续。实际新进程无网络复用原响应，未知/无效不改写成重试许可。模型离线替身，未做真实效果/全仓/独立审核。证据P03-PLANNING-OBSERVATION-VERIFICATION.json。

## P03已证明未派发CodeJob显式接续（2026-12-05）

50 passed in 629.47s，358项起点输入一致。CodeNonDispatchEvent保留原claim/授权/已释放预留/原因，父明确决定与同Job回queued同事务；历史claim资格保留、每Job最多一次。预检无进程和原预留后无进程两条→原失败修复/复验完整链、缺显式决定/材料变化/停止/存capture/缺释放/次数耗尽拒绝及原消费者通过。仅合成runner和模型，无真实WSL/MiniMax，未全仓/独立审核。完整证据见P03-CODE-NONDISPATCH-VERIFICATION.json。

## P02/I02有界需求文本查证（2026-12-05）

首批54 passed in 235.10s（360起点输入未变）；新增4源码审查反例实际4失败，原P02-INTAKE-GUARDS-BEFORE/XML保留；消费全局拒绝/完整结算/确认前回执及当前来源/活跃归属后，增量16 passed in 154.08s（361输入未变）。旧无关消费者复用，不合计为一次70通过。原HTTP/两SDK/worker、同reserved_task_id预算、实际native文本/回执/双段、原共享journal、人的问答/确认、真实子进程复用及发布回滚均覆盖；模型为合成替身，真实新增0、无全仓或独立审核。契约intake-sessions v4，唯一types及读取adapter在intake_lookup.py，创建Attempt及归属原子化复用_create_attempt。仅本地显式UTF8文本，未声称CSV/网络查询及真实理解质量。

## P02编辑前镜像与真正写处保护（2026-12-05）

89 passed in 608.22s，365项起点输入一致。新增5个真实native OS场景及7个产品纵向，既有readonly/CSV/代码/网关消费者同批覆盖；真实Windows share-write/delete限制句柄内全SHA确认后才截断，外部写竞争拒绝/后写unknown，完整连续EOF及字面值编辑、原前镜像不可变、同父已证自写当前版本、原失败修复及真实新进程接续通过。write_file public args仍path/content/purpose，条件由服务器派发前固定、真正native处执行；普通旧无此policy路径行为兼容。仅显式editable_context_paths和Windows支持，不宣称所有调用/平台通用保护。Planner/隔离checker为合成，实际文件/线程/子进程为真；真实新增0、未全仓/独立审核。完整证据P02-EDITABLE-PREIMAGE-VERIFICATION.json及XML。

## A后台合并用户链（2026-12-05）

原97292 exit0，2 passed in 103.90s，366项输入未变。真实原HTTP/两SDK→原需求查证→人明确确认同reserved_task_id→一次配置/启用→原worker实际查证/规划/写文件/规则检查，正常及实际漏项失败→原Cycle修复复验交付通过；驱动不代办任何内部Job/Run/Cycle/Verification，人的Acceptance仍null。合成LLM不代表真实质量/监督下降；源码收口复核发现Intake模型批准调用前过期后待派发身份未保留/无明确补模型grant接口，补此边界后再判断A整体完整性点，不提前全仓或B。

## P03/Intake未prepared模型批准更新（2026-12-05）

原2失败复现保留；最小补强后原45746 exit0，37 passed in 349.06s，367起点输入一致。初始/查证后原pending不标已派发，HTTP/两SDK明确补model grant、原身份/输入/SourceSessionVersion/预算保留，错误权限/unknown拒绝、父子事务回滚、旧lookup/完整后台正常及修复链同批通过。Prepared/claimed竞争仍保守，不承诺未知模型可重试。真实新增0/无全仓或独立审核。

## A整体回归终态接续核对（2026-12-05）

原A-REGRESSION已终态passed/exit0，1694通过、0失败/错误/跳过；运行4608.02秒，444源输入未变。此次接续不重跑，核对当前444项仍一致、JUnit摘要/计数一致。A工程完整性检查通过，可按现行顺序进入B；完整M2/O效果/真人监督/独立审核未完成。STATUS/HANDOVER当前节已归一，原在途描述归历史，防止换窗口误重跑。真实模型新增0。

## 2026-12-05 P04/P05-B 核心后台增量

G01/G02/G04/G05/G06/G08→W02/W03/W06/W07/W08/W09/W10/W11/W13，AC-T02/L02/A02/R01/R02/R03/D05/E01。上层DEV1.16/EXEC1.3/M2方案0.4不变。

| 变更/唯一契约 | 实现 | 实际验证/局限 |
|---|---|---|
| 条件v11：结构化output_pointer/祖先/skip传播 | planning/orchestrator/planner；无表达式/新模型循环 | 原14反例9失败保留；90关联通过164.56秒。真实文本/写入/独立检查、未知/非法图、恢复/API消费者；无并行/任意OR join |
| 变更影响v1/接续v19 | change_impact/store.revise/Run领取与派发/Planner/continuation；后台GET/两SDK | 首批102通过/1旧事件计数失败，明确5事件及真实回执原身份对账→显式resume后增量11通过4.78秒；旧交付不改；不自动对账任意外部系统 |
| 只读复用/上下文v6、接续v20 | context_reuse唯一Selection/Proof、原context装配；旧Action身份保留 | 62关联通过183.42秒，来源/权限/事务/动态/CSV/编辑消费者；首版仅同Task更早版本固定只读文本，仍本地核对当前字节 |
| B整体用户链/真实新进程 | 原worker/HTTP API/SDK/独立TextContains，无测试内部串联 | B-FLOW两例通过，子进程socket夹具1失败保留；仅修夹具后B-PROCESS原失败1例通过3.67秒。旧已交付→改判据→新Plan复用资料/错误条件子树不派发→新内容/独立新判据/Delivery；旧Delivery未覆盖；不是实际LLM/真人效果 |

各P04*.json保存命令/起止/原HEAD+实际输入SHA/字节副本/PID/日志/JUnit及exit_code，所有运行前后输入一致；重叠集合不累加，不称一次全绿。无新真实模型token/MAEF/WSL/客户端操作。原A1694为历史整体基线，B按上述差异增量覆盖，没有默认再全仓。独立审核未执行，完整M2未完成，下一P06固定样本检查方法/配对配置。

## 2026-12-07 P06 真实配对评测执行结果（六个正常案例，12 个阶段）

上层 DEV-ROOT1.17／EXEC-ORDER1.3／M-TWO-PLAN0.4 不变，契约 m2-effects v1 不变。冻结口径 `M2/P06-CONFIG.json`（正式形态 config_digest `5ecf9872…`）在正式运行开始后未被改写；12 份正式记录全部绑定该摘要。

| 项目 | 实测事实 |
|---|---|
| 执行范围 | 六个正常案例（数据汇总 2、研究备忘录 2、代码 2）的基线与候选两阶段全部跑完；四个故障案例未运行 |
| 证据 | `M2/P06-RECORDS/`（12 份正式样本，只追加）；`M2/P06-INCIDENTAL/`（采集器缺陷运行留档）；`M2/P06-LEDGER.json`（30 条只追加台账） |
| 门槛判定 | 由产品自身 `src/apcore/eval/delegation_effects.py::assess` 计算，产物 `M2/P06-ASSESSMENT.json`；质量不通过、token 不通过、墙钟通过、真人监督与故障案例无法判定 |
| 质量 | 基线 2 通过／2 失败／2 未知；候选 1 通过／4 失败／1 未知（候选的“数据汇总”例观察值为 unknown，按现行规则应为 failed，记录按只追加原样保留） |
| 资源 | token 合计 110279 对 82514（1.336 倍，阈值 1.3）不通过；墙钟中位数 57.4 秒对 38.7 秒（1.481 倍，阈值 1.5）通过 |
| 额度 | 累计上限 500000，本批承接 229428，授权剩余 270572，实际支出 225231，剩余 45341；不清账 |

候选版实测行为：退化集中在"模型产出计划"这一步。候选 6 个阶段里 5 个没交付——2 例计划被校验拒绝（模型写的条件事实未按"事实串恰好以 `<id>.output` 结尾"的约定写，用掉产品自带的一次纠正机会后仍不合规，其中一例纠正后改为多写方案字段、属另一条原因），3 例计划输出超出冻结的 5000 token 上限被截断。唯一两阶段都通过的销售明细汇总例，候选更省更快（11952 对 12677 token，22.9 对 28.0 秒），且"明细行未进入模型请求"控制项通过。

口径不对称（已公开披露，未用重跑抹平）：澄清答复为固定文本且不粘贴材料内容，基线侧三例因此停在需求澄清，其基线结果不能单独读作产品差异；两个代码案例的基线在冻结时即声明不可比，记未知。

采集器自身四类缺陷全部修正并留档（`M2/P06-AMENDMENTS.md`），正式样本目录只保留修正后的运行；缺陷运行的实际花费照记台账。独立复核见 `M2/P06-INDEPENDENT-REVIEW.md`（AI 第二遍自审，不是人类第三方审计）：确认冻结摘要绑定、台账算术（正式样本 192793＋缺陷运行 32438＝225231，不重不漏）、缺陷运行未混入正式样本、报告数字与原始记录一致、缺测未被写成通过。复核提出一项重要问题（候选“数据汇总”例观察值按现行规则应为 failed，已另出只追加更正说明 `M2/P06-CORRECTIONS.md`，不改原记录，两种取值下门槛结论相同）与若干提示（台账字段读法、澄清答复口径的披露文字、字节探针只覆盖前 4 行、数据案例期望汇总值被写进交给模型的摘要）。本轮新增真实模型支出 225231 token；未部署、未改 MAEF 发行包、未外发私有材料、未改产品源码。

## 2026-12-08 第二轮准备、故障案例正式落盘与 M2 收尾材料

现行依据 DEV-ROOT1.19／EXEC-ORDER1.3／M-TWO-PLAN0.4，契约 m2-effects v1 不变。

| 项目 | 实测事实 |
|---|---|
| 全仓回归 | 1742 项全部通过，0 失败、0 跳过，761.27 秒，退出码 0（第二次运行复现，退出码 0） |
| 文档登记校验 | PASS（`scripts/check_development_docs.py`） |
| 文档与效果契约测试 | 20 项通过（`tests/test_development_docs.py`、`tests/test_delegation_effects.py`），18.62 秒 |
| 第二轮冻结 | `M2/P06-CONFIG-R2.json`（config_digest `9c5fd021…`）、`M2/P06-FAULT-BATCH.json`（sha256 `bed1b452…`） |
| 独立业务检查 | 实现摘要 `e5f0519b…`，与冻结值一致（未改）；自测脚本通过 |
| 故障四例八次正式运行 | 全部记录成功，真实花费 0 token，写入 `M2/P06-RECORDS-R2/` |
| 故障判定 | 案例一、二、四两阶段全部复核点通过；案例三两点未被观察到，记未知 |
| 第二轮门槛判定 | 七项门槛当前全部为"未知"（`M2/P06-ASSESSMENT-R2.json`） |
| 关键控制判定自测 | 21 项通过（`scripts/p06_control_selftest.py`） |
| 额度 | 累计支出 225231；服务端额度耗尽，最小请求（16 token）同样被拒 |

第二轮的采集器在研究案例上多固定了一项字节证据（产物里的外部来源），以便关键控制判定不依赖运行之后的
文件系统。该改动只落在 `scripts/`，不改变被测代码快照摘要，也不改冻结配置与材料。

已完成的收尾材料：`M2/M2-ACCEPTANCE.md`（验收包）、`M2/O01-O08-COVERAGE.md`（八项目标覆盖）、
`M2/R-AC-COVERAGE.md`（需求与验收项覆盖）、`M2/COMPLETION-REPORT-TEMPLATE.md`（完成报告模板）、
`M2/ACCEPTANCE-MATRIX-R2.json`（逐例事实与证据位置）、`M2/P06-DECISIONS-PENDING.md`（七项待裁决）、
`M2/P06-CRITICAL-CONTROLS-R2.json`（关键控制定义草案，status=proposed）。

M3 的非代码准备：`M3/M3-PLAN.md`、`M3/M3-EVAL-PROTOCOL-DRAFT.md`、`M3/OFFICIAL-MECHANISM-COMPARISON.md`。
本轮未部署、未外发私有材料、未改 MAEF 发行包；产品源码改动只有"计划产出退化"修复
（`src/apcore/tasks/planning.py`、`planner.py`、`proposal_runtime.py`、`src/apcore/models.py`）。
