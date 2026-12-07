# B04 发行命令查询接缝：实施证据

2026-12-02；DEV-ROOT1.10/EXEC-ORDER1.0，HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，所有既有差异保留未提交。开工B04-DESIGN，唯一契约docs/contracts/maef-release.md v1；最终相关源码/配置/测试摘要B04-FILES.json。用户授权继续One Agent，明确不改MAEF源码/发行包且仅使用release命令。实际修改只在One Agent；无真实业务轮次、服务启动、模型/凭据调用、生产读取或部署。

## 目标—代码—验证

| 改动 | G/W及不变量 | 实际位置 | 已执行证据 | 未覆盖 |
|---|---|---|---|---|
| 发布入口取代开发仓直调 | G03/G05/W05/W07，DEV-07/08 | release.inspect_release、client.ProcessTransport、config/maef | .js拒绝；VERSION/freeze一致；使用的运行器/CLI资源摘要检查；可选tag固定 | 自洽检查不是签名验证，不证明所有依赖可信 |
| 原查询路径复用 | G08/W13，DEV-03/06 | 原MaefClient到ProcessTransport，公开bin/maef.cmd | 实际help及隔离空status/budget/report/evidence，精确保留退出码/文本/JSON/stderr；成功措辞不表示轮次完成 | 不新增v3 Task专业执行器/业务检查器 |
| 命令/环境/根限制 | G05/W07，AC-A01/F02 | release.query_command/run_query | 注入字符拒绝、真实cmd空格路径/参数、基础环境且无真实凭据、根相交拒绝；run/resume/取消/服务/quota等本地拒绝 | Windows参数当前有明确不支持字符；不等于OS沙箱 |
| 不派发与未知分开 | G04/G05/W08，DEV-05/09 | MaefError.called/code、MaefClient.call及原DisciplineGuard | 本地拒绝invalid/2/called=false，尝试0；超时仍未知且一次调用，4/6保持error及原码，不重试/不声称取消 | 未运行真实轮次中断/对账/取消，保留现有Fake验证身份 |
| 可复现探测 | G06/G08/W14 | scripts/probe_maef_release，ReleaseProbeReport | 固定5条查询、新独立工作/数据根，报告business_verification=not_evaluated，2950发行文件前后摘要一致 | CODE-01/02/03仍not_run，不能以查询探测替代业务完成 |

## 实际命令与结果（不累加重叠集合）

所有pytest使用新临时AP_HOME、AP_MAEF_OFFLINE=1；新运输fixture是测试自己生成的模拟目录，不是修改真实Harness或发行物。

1. release/adapter/entries首组：69 passed（5.98秒，exit0）。该组最初只mock了进程参数，未证明实际Windows引用正确。
2. 实际`probe_maef_release.py`首轮返回[1,1,1,1,1]、exit1。诊断help的stderr为cmd未识别入口：Python把列表尾部的引号再次转义，形成字面反斜线。实际未启动MAEF轮次；修复One Agent的CreateProcess调用为完整命令行字符串并固定系统cmd.exe，依然只调用公开bin入口，无内部CLI绕过。
3. 实际探测复验：`python scripts/probe_maef_release.py --entry <已核对beta.12校验副本>/bin/maef.cmd --expected-tag 0.1.0-f28-beta.12 --output C:/Users/<user>/Documents/Codex/oneagent-maef-release-query-20261202.json`：exit0，5条原退出码[0,1,1,3,3]。帮助成功；空轮次未完成；缺spec拒绝。实际输出见MAEF-RELEASE-QUERY.json；数据根为其runtime_root，未接触真实运行数据。业务状态固定未评估，发行文件未变。
4. 增加真实cmd空格测试后的关联：124 passed/1 failed（17.14秒，exit1）。失败为新测试漏写原entries已固定追加的--format json；启动及空格值已正确到达。补完整预期，未删旧固定参数或放宽产品行为。
5. 补已知未派发与根边界：`pytest tests/test_maef_release.py tests/test_maef_adapter.py tests/test_maef_entries.py tests/test_maef_handles.py tests/test_maef_decisions.py tests/test_maef_taskcard.py tests/test_development_docs.py -q -o faulthandler_timeout=45`：127 passed（21.42秒，exit0）。
6. 另补原门户/轮次/材料消费者：`pytest tests/test_maef_portal.py tests/test_maef_round.py tests/test_maef_materials.py -q -o faulthandler_timeout=45`：72 passed（14.54秒，exit0）。
7. 随后仅增加可信查询根配置映射与相应测试：`pytest tests/test_maef_release.py -q -o faulthandler_timeout=45`：35 passed（2.72秒，exit0）。配置的cli_path/release_tag/query_runtime_root/query_workspace均保持空；无真实路径硬编码入生产配置，旧.js配置显式拒绝。

完整回归未触发：M1业务闭环未稳定，当前查询接缝不能支撑CODE业务验收；按DEVELOPMENT5.1只运行有关联依据的验证。旧1186仅为更早历史基线，不覆盖B03或本轮。开发文档/差异检查交付前核对，不将测试数作为目标完成度。

## 剩余阻断与接续

B04仅完成发布查询接缝。MAEF所述缺口（OS隔离、轮次取消、视觉采集/验收、结构化测试计数）仍在，One Agent真实执行/续跑/写材料本期保持未开放；Core stop不是轮次取消，角色文字不是独立测试证据。尚无真实轮次/有效spec对账验证，不能把空轮次测试外推为恢复成功。

下一步是基于release公开能力细化可审查的真实执行环境/授权/独立测试与视觉证据方案。需要系统环境/信任边界取舍时记录待决定；本次不通过修改Harness、开放宿主Shell、启用真实付费模型或横向扩建来绕过。B05真实理解/研究判断和监督成本仍需明确预算/评分/独立评审。原12案例4 passed/8 not_run及M1未验收保持，独立审核未发生。

2026-12-03额度恢复后接续：上次修复命令因自动审批服务额度耗尽未执行，现用户要求继续后正常重新审批并执行，未绕过审批。B04当前已新增isolated-code-checks v1定义、唯一IsolatedProjectCheck/CodeEvidenceRef、criterion与明确unknown零执行门禁、standalone固定worker和显式环境probe。基础关联48通过6.96秒；worker载荷专项19通过1.88秒（有重叠，不累加）。
实际worker首轮4控制中正确Python/错误颜色/正确颜色符合预期；错误Python跑5条后因pytest JUnit缺type而unknown，原报告保留B04-RUNNER-PROBE1。现独立pytest控制器从真实异常类型登记结构化标记，不从执行者文本推断；最终4例全部符合预期（错误折扣failed/正确折扣passed，各实际5测试；文本含蓝却被CSS覆盖failed/真实蓝passed，均实际Chromium+截图），见B04-RUNNER-PROBE2。worker完整SHA87be45509f0756997c2ab293dcb4aaa1879e2b5ed67e17de2f83705772bfa8e7，安装在专用WSL root-owned只读/opt/oneagent-checks/worker.py；读取请求前恢复WSL重启丢失的固定cgroup后清空环境降uid1000；不放弃资源约束。
下一尚未实现：CodeCheckJob/Input/Result唯一类型、Windows受限适配、授权持久Job/API/两SDK/工作台、Verifier版本证据及CODE-01/02/03真正Task纵向验收。环境probe不是M1验收；M1仍not_accepted。当前全部测试/模型/安装进程终态，真实累计153445/500000（余346555，历史179052）不变，无模型追加/全仓/提交/部署/MAEF修改。

## 产品链路最新控制证据

2026-12-03 M1收口接续（替代下方旧“下一步”，历史证据保留）：DEV-ROOT1.12/EXEC-ORDER1.1及其余源版本未变，全部既有改动保留。用户要求尽快完成M1；仍优先B04原CODE-01/02/03真实闭环，不扩建后续项，DATA-03暂缓、RESEARCH-04归M4。
当前CodeCheckJob/Input/Result、Windows固定WSL适配、授权持久作业、API/两SDK/工作台、Verifier版本绑定均已实现。B04-LIVE-PRODUCT-CONTROL.json实际status=passed、source_unchanged=true：正确折扣通过、编译成功错误折扣业务失败、真实Chromium样式/截图通过、跨进程读取零重派、实际非空cgroup取消后清空（0.859秒）。此为固定控制样本，不冒充模型任务质量；CODE-01/02/03尚待真实Intake/Planner/执行/独立检查与修复。
runner现为root锁定资源控制和按SHA不可变安装，SHA0c78a9f2b54537da2e67eb1a7c89482f08793c7a7e0c0b37e2250a0aa65a4d12。关联34通过42.24秒，API/SDK22通过38.32秒，交付/版本64通过91.44秒（范围重叠不累加），三前端node语法检查通过。尚缺实际界面操作验证/剩余关键控制及最终稳定批次验证。
下一合批：补CODE-01实际回归测试交付与执行证据，冻结三代码案例真实协议，固定原样本执行；随后更新12例完整矩阵、契约消费者及稳定输入，符合DEV5.1后再全仓，独立审核与用户接受分开。旧READINESS为历史离线控制，不能覆盖为新质量通过。当前模型累计153445/500000，余346555，历史179052，无模型在途；本轮控制新增0。M1仍not_accepted，独立里程碑审核未完成、human_acceptance=null。

2026-12-04接续：DEV-ROOT1.12/EXEC-ORDER1.1未变；B04真实三案例协议/驱动已形成、尚未执行，B04-LIVE-CODE-CASES.json不存在，模型仍153445/500000。新profile回归文件能力与动态版本接受已完成，原64关联通过166.60秒；新增接受/并发反例先1失败1通过，修复后最终50关联通过101.87秒。新runner SHA55274fd59cb3fb9a083ff38042dcb29661a0acb53f927df30a30646e8abe2007已安装，旧版本保留。前一同步命令因自动审批服务额度耗尽在启动前拒绝；本轮用户go on后正常重新审批，不绕过检查。下一执行原冻结三代码案例，CODE03先真实失败再同Cycle修复/复验，全部旧失败保留；未到全仓点，M1未验收。

2026-12-04真实三代码首批已终态：B04-LIVE-CODE-CASES.json实际新增38602，累计192047/500000（余307953，历史217654），HTTP/产品账本一致、usage_known/source_unchanged=true，无未知或在途。CODE02实际passed，CODE03真实baseline编译成功但failed，再同RepairCycle派生模型修复、实际新检查passed，Cycle verified，旧failed Delivery不变。CODE01真实Intake/Planner已合法，但固定评测协议只准read_file/write_file，Plan选择受控read_file_chunk，故在执行前plan_outside_approved_scope，未伪报业务失败或成功。下一新明确接续协议只接原CODE01 Task/Revision/Plan，补read_file_chunk有界只读授权（原用户允许本地合成文件读取），零新模型执行原计划及真实Chromium回归，不改旧报告/原协议/源码/计划/验收。M1仍未验收，界面/最终整体验证和独立审核仍待完成。

2026-12-04独立审核收口：执行领域独立核对4份实际回执，并独立5项并发/恢复/摘要/停止控制通过43.44秒；目标领域确证CODE01范围漏验（旧v2样式passed不能覆盖无关页被改），因此M1未验收。已按isolated-code-checks v3新增preserved_files/allowed_write_paths，接入冻结输入、真实动作范围、材料basis、接受；原生write_file在预留/派发前拒绝越界；旧回执越界仍failed。先前69关联通过94.41秒，网关最后增量关联仍在运行，不提前写通过。UI首轮断言错误保留B04-UI-CONTROL.json，准确文案修正后B04-UI-CONTROL2实际Chromium8检查passed、无pageerror；真实只读API快照/明确写替身，与真实服务端控制分层，不称全部E2E。新CODE01原要求v3协议已冻结，尚未调用，累计192047/500000保持；旧颜色/回归样本及失败全部保留。仍B04，不扩建后续/混币种/知识，未到全仓点。

2026-12-04独立增量复核：目标lens新临时AP_HOME两分支均通过（C:/Users/<user>/Documents/Codex/m1-review-scope-v3-ggcs1qnh/result.json）：越界写零派发且不占用额度；已通过后保护文件变更→failed/protected-files-v1、新Delivery/拒绝旧接受。source_unchanged=true，旧HIGH在显式v3契约下关闭，不追认v2通过。最后关联103项为102通过/1失败206.43秒，失败是新测试未预期SDK按原约定抛ServiceError；产品确已拒绝写。只修改该测试按公开拒绝契约断言，不改产品放行，也不因此重跑全部已通过102项。

2026-12-04 v3实际理解已保留范围，但一次规划触及原5000输出上限（reasoning2560），response_truncated/unknown且未执行；新增15679，累计207726/500000（余292274、历史233333），用量已知/源未变。保留B04-LIVE-CODE01-SCOPE和原Job，不重启。下一按B04-CODE01-OUTPUT-PROTOCOL沿同Task/Revision单次新规划，唯一资源变化output cap10000、预留63000，最多1次无重试；非随机抽样。关联最终3通过30秒、独立保护/范围复核READY，UI8项通过；仍未到全仓/人验收。

普通规划持久化先4反例全失败；首轮102关联为25失败/77通过323.48秒：旧测试的无usage合成Model需显式apcore_offline、legacy窗口helper需忠实删除新journal，新增schema示例应保留首JSON作为schema的布局。独立审核另实证旧无journal已提交Plan遇Task修订会被内部run错误覆盖unknown，已在context前优先旧事实对账并加反例；未放宽计量/JSON/权限以变绿。新received重试仅做本地发布，原子回滚反例升级为fault清除后零模型恢复。删除不可达双legacy循环，保留真正_committed_plan_evidence兼容路径。后续关联尚未通过前不新增真实调用。

2026-12-04独立普通规划增量复核READY：审查者m1_execution_review分别在3个新合成目录复现旧无journal+旧Revision对账、普通none非法raw保留且单次、received后崩溃零模型恢复。修复前旧窗口running→unknown确证目录m1-legacy-window-review-7mik7wo0保留；修复后目录m1-legacy-window-fixed-review-lo34h90s / m1-none-invalid-fixed-review-k79_moag / m1-none-received-fixed-review-8p6_41mr，均位于C:/Users/<user>/Documents/Codex。无真实模型/网络/仓库修改；此结论不替代新真实规划和M1全体验收。规划最后关联仍在运行，不能提前记通过。

2026-12-04 schema/journal关联103通过310.51秒；独立普通none/旧窗口/received恢复复核READY。原同Task真实新规划已首次合法、未发生纠正，9500token，累计228109/500000，usage/source known/unchanged。B04-LIVE-CODE01-BOUNDED驱动因9步超过其本地8动作门槛在执行前AssertionError，Plan本身proposed；原报告保留。九步实际为7有界读取+2允许写入，未扩大原写范围，下一按B04-CODE01-FINAL-PROTOCOL精确9本地动作、零模型执行原Plan及原v3实际检查，不删步骤/重抽/改评分。未到全仓/未验收。

2026-12-04 CODE01已完成v3真实闭环：B04-LIVE-CODE01-FINAL recorded_passed，7读+2允许写原样执行、独立浏览器2观测passed、品牌/保护页不变且作为输入证据，source/token_spend unchanged；新增模型0，累计228109/500000（余271891，历史253716）。有界schema-v9规划首次合法、未发生纠正，原资源/绑定失败及旧8动作门槛记录均保留。三类最小业务闭环现稳定，按FINAL-REGRESSION-DESIGN的三问到达一次最终全仓检查点，准备冻结输入启动；不是已经通过或人验收。后续先查FINAL-REGRESSION.json/PID/日志，不重复启动。

## 最后两项与最终收口

2026-12-04 M1本轮开发与验证已收口，待用户审核/后续对齐，不自动开始M2。主入口M1/M1-ACCEPTANCE.md，12例矩阵ACCEPTANCE-MATRIX.json，综合覆盖VERIFICATION-CLOSURE.json。原全仓1503项为1501通过/2离线Model夹具失败（source_unchanged=true）；只补该Model离线标记和阶段断言，无产品/配置/依赖变更，仅复验原stop/revoke两参数2通过24.64秒（采集29.30秒），原1501通过复用，未重跑全仓/任何真实样本。原失败报告保留，不能说一次1503全绿。七项真实闭环观察+一项真实拒错+两项离线控制已列证据；DATA03暂缓、RESEARCH04 M4。两领域及最终CODE01独立14核对READY，真实MiniMax仍228109/500000，无在途/未知。人的接受null、完整目标阈值/监督负担未测不冒充通过。用户最新要求完成本轮后再对齐后续；恢复时不要按下方历史“下一步”继续调用模型/开发。
