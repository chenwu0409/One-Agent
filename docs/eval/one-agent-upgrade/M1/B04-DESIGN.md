# B04 发行包查询适配：开工记录

2026-12-02；DEV-ROOT1.10/EXEC-ORDER1.0，其他现行源版本与B03开工清单相同，无语义更新。用户要求继续One Agent并明确仅用MAEF release命令、不改Harness/发行物。HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，全部既有改动保留未提交。G03/G05/G06/G08→S04/S05/S07/S08/S10→W05/W07/W09/W13/W14→I03/I04、M1/B04；R03/R05/R06/R07/R10/R11，DEV-03/06/07/09/10，AC-F02/A01/R02/V02/E01。

现状ProcessTransport真实实现仍node+任意cli_path，与用户release公开bin入口约束冲突；路径缺失提示仍指开发仓。先定义maef-release契约，修复真实查询入口，不启用专业开发。正常：指定校验发行物bin/maef.cmd，在独立数据/工作根，经公开入口help/状态查询拿实际输出；反例：开发仓cli.js、错误身份/摘要、命令注入、run/resume/取消等未开放命令均在派发前拒绝；超时结果未知且只派发一次。真实路径采用已核对beta.12校验副本，不将其写入生产配置。

实现限制在One Agent adapters/maef/release.py和client.ProcessTransport接缝；原FakeMaef/记录传输的完整生命周期测试保留，不冒充真实release开发已运行。保留MaefResult调用成功与业务验证分离，查询成功不可说轮次完成。新增纯ReleaseIdentity用于自洽身份/资源检查，不宣称密码学签名验证。无DB/API迁移，schema11不变。config只更新入口语义和可选版本固定，真实路径仍空。

针对验证：新运输构造/坏路径/参数注入/身份改变/返回0/1/2/3/4/6/超时；真实release帮助、隔离不存在轮次查询与缺spec拒绝；原MAEF入口/门户/审批/恢复关联，记录原始输出、环境、退出码及发行物前后摘要。没有真实轮次/服务/模型/生产数据，也不跑全仓；OS隔离/取消/视觉仍缺，CODE-01/02/03不记通过。契约及最终证据见maef-release与B04-RESULTS。


## 2026-12-03 B04实际受限检查闭环开工

权威DEV-ROOT1.12/EXEC-ORDER1.1，TARGET-MAP1.1/IMPLEMENTATION0.3/DOMAIN-TERMS1.1/CONTRACT-RULES1.1/ACCEPTANCE1.1/TECH-CONSTRAINTS1.2，HEAD18d0233及既有全部差异保留。用户明确要求下一批完成完整M1，并批准独立本地隔离测试环境配置。B04原CODE-01/02/03仍未通过；真实WSL/bubblewrap/Chromium探针仅证明可用环境，不冒充任务检查。

G03/G04/G05/G06/G08→S04/S05/S07/S08/S10→W05/W07/W08/W09/W13/W14→I03/I04、M1；R03/R05/R06/R10/R11，DEV-03/04/05/06/07/09/10，AC-A01/C01/C02/V01/V02/D05/R01/E01。最小正常例：模型修改专用fixture代码→另行批准固定独立检查→实际pytest/Chromium→版本证据Delivery；失败例：编译成功的错误折扣、颜色不符、零测试、超时、断线、过期文件、无批准均不得验证通过。

采用一个隔离检查Job接口，职责如现有独立ReviewJob，不把独立验证塞入Planner或任意Shell工具。CodeCheckJob创建读取当前Revision和产物/规范文件，只冻结材料；run经既有preauth/stop/budget控制，固定已登记profile执行，无客户端命令、任意环境、WSL名称或宿主挂载字段。仅用records表，无SQL schema升级；新增criterion/API/SDK/工作台消费者从唯一类型生成。规划仍用read/write原生能力，检查在执行结束后独立进行。

两个首批明确能力profile：discount-cents-v1对discounted_total(amount:str,discount_percent:str)->str作5条正常/小额半分/全折/零折/零额独立ROUND_HALF_UP断言；login-brand-v1按固定来源brand JSON的login_button_color对目标#login-submit实际backgroundColor与截图核对。profile是有版本的受信任检查程序，不接受模型编写检查脚本；其他任意代码库暂不声称支持。目标源码/品牌等材料按实际路径与SHA版本绑定，模型不能用自己的“测试通过”文本替代真实回执。

当前环境实证：OneAgentM1 Ubuntu24.04.5/WSL2.6.3；Windows自动挂载与interop关闭；bwrap强制user/net/pid命名空间、清空环境、只读运行库/项目、独立临时输出、cap-drop ALL。探针普通uid1000、pid2、其他home/Windows盘不可见、网络errno101。cgroup总子树2GiB/256进程，单probe1GiB/128进程/1CPU；真实浏览器在此下读取rgb(0,102,204)，截图SHA ab4b5f96910874acca7a06b401c55a51ecaca75023beaa0801dadd48325045e8并已目视检查。普通账户直接从root cgroup迁移初测preexec失败；可信启动必须先进入专用runners子组，再清空环境/降uid1000，不能放弃资源限制。

实现前契约docs/contracts/isolated-code-checks.md v1；拟唯一类型code_check_contracts.py（criterion/spec/ref）、verification/code_models.py（Job/Input/Output），execution/isolated_checks.py（Windows适配）、execution/isolated_worker.py（受信任WSL固定执行器）、verification/code_jobs.py/code_evidence.py（授权持久作业与证据选择）。普通文件工具不能读写私有检查库；平台配置默认关闭，只在明确合成运行配置启用。取消需杀实际cgroup并确认，而不是只杀wsl包装器；无确认时unknown，已领取/未知Job不盲重派。

同批完成：固定profile契约/真实runner及资源/取消证据→两类反例和控制样本→实际产品Task/Run/CheckJob/Delivery→API/SDK/工作台兼容→稳定输入统一关联验证。原三类代表任务未完整稳定前不全仓；收口后依据下一轮完整性依赖再决定。代码profile与MAEF无内部调用关系，MAEF源码/发行包不改，仍仅允许原release命令查询。

接续增量：可信pytest控制器在沙箱外但仍在同一受限cgroup，不导入候选模块；每次候选函数调用独立在bwrap命名空间内，候选不能修改可信XML/控制器。静态HTML浏览器禁用页面JavaScript。root启动器可在读取输入前重建固定专用cgroup，现有限额被改则拒绝。具体测试身份和下一项见STATUS当前区。

## M1收口批次：CODE-01回归测试缺口

现行版本及G/S/W/I/AC映射同上，EXEC-ORDER1.1/B04优先不变。原I00/cases.json CODE-01明确“只改登录页并补测试”；现login-brand-v1只有可信样式检查，没有模型交付测试的运行证据，不能按已通过。最小增量为新login-brand-regression-v1固定profile：原品牌JSON固定SHA，新增regression_test_path为实际交付的声明式JSON回归测试；冻结实际字节/版本、独立验证其非空且断言来自品牌规范，在同一浏览器实际执行，并保留原独立颜色检查。不是任意脚本执行器，不接受LLM任意JS/命令。旧profile和旧Job/Delivery保持兼容。
契约isolated-code-checks v2先定义；唯一类型增加可空（序列化省略）regression_test_path，仅新profile必填。criterion_inputs将测试文件列为动态版本依赖，冻结输入同时绑定品牌与实际测试。错误测试/空测试/断言偏离规范不得passed；正确页面+测试产生两个真实观测。新增源码前先加入契约/反例，再合批必要验证及真实三案例。权限沿用户本地合成环境/500k累计153445；不运行生产、部署、MAEF内部或全仓提前检查。

## 独立审核阻断：CODE01范围漏验（2026-12-04）

目标/版本/顺序同原B04，用户明确尽快验收不等于降低AC-D05/V01/O06。独立只读审查在新临时合成项目复现：改坏unrelated.html，v2样式Job仍可使综合criterion passed。原真实样本after断言保证了该次无关页未变，但产品机制不覆盖要求；因此M1不验收。先isolated-code-checks v3定义preserved_files固定SHA，再做唯一类型/schema/冻结材料/Verifier/acceptance消费者及反例；不动WSL权限或增加任意执行器。旧Job字段缺省省略，oldmanifest保持；原事实不回写。新实际CODE01原要求按v3冻结新协议/样本，最多2阶段各2次，累计沿192047/500000；不重抽旧Job求通过。无关页变化后必须failed/unknown而非passed，正常完整任务需产物/测试/保护文件同版本证据。

## 同任务普通规划诊断缺口（2026-12-04）

输出10000的同Task单次新Job未截断，但invalid_planning_input_binding，新增10883，累计218609/500000，源未变/用量已知/仍未执行。遵守该protocol不重启旧Job/继续加上限。查证普通none走旧propose_plan不持久原始响应，导致无法定位混用/同字段冲突的具体值；旧历史中也已反复记录此限制。此为G02/G08、S03/S02、W03/W08/W13/W14/I05当前B04依赖的实际诊断/恢复缺口，不横向增强。
先planning v9/planning-jobs v9/proposal-recovery-runtime v4定义；普通none接入已存在的single_attempt驱动（无新循环/表），真实响应在解析前保存，公开旧字段/一次调用/旧已领取无响应不重发保持。模型私有schema删去无引用的LiteralInput定义并加正确投影示例，公共StepSpec不改、接纳不放宽。先复现普通响应未存/生成格式混淆风险，合批规划/单次/纠正/恢复关联；新增已收响应崩溃恢复须零调用。旧不可恢复response不补造；若新基线真实继续须独立协议、显式最多一次字段纠正、固定10000输出/原Task/原判据/剩余额度，不能重抽旧Job。仍不全仓。

## 最后两项验证接续（2026-12-04）

用户要求只跑剩余验证，完成后再对齐后续，不进入M2。DEV-ROOT1.12/EXEC-ORDER1.1及顶层源修订未变；FINAL-REGRESSION已终态1501通过/2失败，380输入文件与冻结快照逐一复核无差异，不重跑通过项/全仓/真实样本。对应G05/G08、S07/S06、W07/W08/W10/W14、B04/M1、AC-C01/A02/R03/E01。
失败两参数均在test_repair_inflight.py同一测试：原合成Model只有AIMessage(content)，既无usage也无apcore_offline。原临时数据库只读证据：PlanningJob/ProposalAttempt均proposal_usage_unknown，RepairCycle needs_decision/planning_unavailable，实际未进入write，故entered.wait超时。产品正确拒绝未计量结果，不能放宽门禁。只给这一个明确离线Model补response_metadata.apcore_offline=true，并在等待前断言确已进入executing；原实际在途写/后续零派发/停止与撤销/额度断言不改。
验证仅这两个原失败参数（stop/revoke），新独立测试目录与JUnit/日志/前后源码摘要；1501通过原证据复用。本次无产品/配置/契约修改，不改变业务期望，无理由再全仓或重跑付费样本。结束后保存综合覆盖报告（1501复用+2增量，不伪造一次全仓1503全绿）、完整12例矩阵和限定独立审核，人的接受与未测目标指标仍独立。
