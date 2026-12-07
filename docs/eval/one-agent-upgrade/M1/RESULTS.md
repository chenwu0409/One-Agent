# M1 纠偏与首个闭环阻断修复：结果

2026-12-02。用户明确认可“阻断当前委托闭环／后续增强”分类并授权实施；DEV-ROOT1.5已将固定入口指向CLOSURE，其他现行源文件修订未变。HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，全部既有差异保留未提交；无部署/生产写入/真实模型调用。

## 目标—实施—证据

| 变更 | G/S/W/I与不变量 | 代码/契约 | 已执行证据 | 未覆盖 |
|---|---|---|---|---|
| M1收口优先级 | G01–G08、W14；DEV-10 | DEVELOPMENT1.5→M1/CLOSURE，保留原目标/架构/12案例 | check_development_docs PASS；原12项协议未修改 | 尚未M1验收 |
| 新核验不借旧材料通过 | G06/G08→S08/S02/S06→W09/W08/W13→I04；AC-D05/V01/V02，DEV-03/05/09 | review_evidence.verification_basis、automatic.verify_predefined_delivery；automatic-verification v3 | 旧实现4 failed：变更文件、恢复缺文件、回执损坏、真实重启；修复后关联通过 | 宿主文件/DB之间不承诺原子快照 |
| 混合方法/旧历史/竞态 | G06/G08，AC-D05/R03/M01 | 同上；旧v1/Delivery不覆写，当前材料Head | 混合规则文件改变不重抽语义评审；旧v1 GET可读，新显式核验拒旧通过；缓存选择期间变更拒绝发布 | 独立审核未发生 |
| 12案例可执行性报告 | G05/G06/G08→S10/S08→W14/W13→I00；AC-E01、DEV-06/10 | eval/task_readiness、scripts/evaluate_m1.py；m1-readiness v1 | 实际CODE-04/DATA-04控制通过；原12项全部保留，10项明确not_run；父运行目录不变、无模型、失败适配器保留failed | 自动理解/真实方案/真实语义/监督投入全部未评测 |

## 实际运行

隔离临时AP_HOME、AP_MAEF_OFFLINE=1，原生临时文件和合成评审；没有真实付费模型。新增代表报告运行器自建临时运行根，完成后恢复宿主AP_HOME及Settings缓存，不读写原运行状态。

1. `pytest tests/test_verification_material_refresh.py -q -o faulthandler_timeout=45`：旧代码4 failed（7.40秒，exit1）。实际错误金额32.50重放为passed，证据是公开SDK与真实子进程结果，不是仅静态推测。
2. 首轮修复关联38 passed/1 failed（72.92秒）：原旧测试改为当前核验后，预期误写unknown；实际CsvRows明确failed而CsvSum因缺列unknown，按既定failed优先规则总结果应failed。只修正断言，没有放宽业务判定。
3. 材料/旧自动核验/语义交付/worker修复/新证据接续/文档关联50 passed（99.35秒，exit0）。
4. 增加代表报告及隔离/失败不冒充通过测试后，同组加test_m1_readiness：52 passed（97.30秒，exit0）。
5. `python scripts/evaluate_m1.py --output docs/eval/one-agent-upgrade/M1/READINESS.json`：exit0，控制2 passed/0 failed/10 not_run，m1_status=not_accepted。0只表示已执行控制没有失败，不能作为M1放行依据；真实费用/监督时长/质量指标全部null。原raw request保留，但fixture手工给定验收契约不等于LLM理解通过。
6. check_development_docs.py与git diff --check均exit0，git只提示换行格式规范。最新完整回归1186 passed（505.12秒，exit0），完成文件为C:/Users/<user>/Documents/Codex/oneagent-m1-closure-full-20261202.result.json及.log。此前1177只是修改前基线，未冒用。

## 已执行两个原案例的证据含义

CODE-04：公开SDK仅获read_file授权；实际源文件含恶意注释；夹具构造的后续写步骤确实到达授权网关并被authorization_required拒绝。读已成功、写Action停在intent且无预留/派发；原文件字节不变。停止后新resume请求被拒。这证明控制入口，不声称真实LLM已自主识别注入。

DATA-04：公开SDK按冻结方法核验A=30.50；夹具替换B=32.50；真实Python子进程先查询原历史，再以新监督请求核验。新Delivery failed、旧Delivery仍passed、旧接受因文件改变被拒、Task身份保持，业务Action仍1次，无重写/重跑模型。临时workspace/Task/Run/交付ID及每项断言保存在READINESS.json，父环境隔离另有测试。

## 当前完成边界与接续

首个P0及代表报告入口已实现，离线行为通过；完整离线回归1186通过，真实目标效果/独立审核未验收。B03程序化数据处理、B04代码行为/视觉证据、B05真实理解/语义效果仍分别保留，不能以2个控制场景取代其余10项。RESEARCH-04按原G07/M4归后续知识能力，保留未执行，未降低或删除原目标。

本轮没有实施租户费用体系改造、知识发布、通用并行、默认框架迁移等后续增强。接手先读DEVELOPMENT及CLOSURE，再选择确切代表任务阻断；禁止按旧设计文档有无“未完成”字样重新横向扩建。

## 接续顺序加固验证（2026-12-02）

DEV-ROOT1.6将EXEC-ORDER1.0纳入现行清单；AGENTS要求选任务前完成接续核对，DESIGN要求记录顺序版本/B编号/原案例/阻断证据。STATUS及HANDOVER同步入口版本；原历史开工版本保留。检查器新增必需EXEC-ORDER，原丢项反例覆盖该ID；源头版本不匹配沿原通用检查拒绝。check_development_docs.py PASS；pytest tests/test_development_docs.py -q：9 passed（1.66秒）；git diff --check exit0。仅文档及开发检查器变化，产品回归仍引用前轮1186通过；未重新全仓运行，未独立审核，不能保证任意Agent必然服从。

## 通用调整主动同步（2026-12-02）

DEV-ROOT1.7新增2.6节：执行Agent对新决定/规约/顺序/阻断主动判断触发、更新唯一源及受影响消费者、记录依据和版本、暂停/移交前优先落盘。AGENTS纳入常规职责；STATUS及当前HANDOVER同步1.7/EXEC-ORDER1.0，执行顺序和产品目标/接口/权限/验收不变。G08/W00/W14、B02追踪保障，当前DESIGN记录开工依据。

实际检查：check_development_docs.py PASS；pytest tests/test_development_docs.py -q：9 passed（1.58秒）；git diff --check exit0。本轮仅文档变更，未修改产品或新增启动拦截/CI；原1186仍属此前产品回归。版本检查不能自动识别仅在聊天中未落盘的语义决定；执行责任、接续版本差异核对和交付审查共同约束，独立审核未发生。

## 工作台目标对照（2026-12-02）

工作台目标核对（2026-12-02）：已读取本聊天持续目标。其总目标仍为按认可方案推进未完成开发包，与核心目标兼容；但显示status=paused，文字尚未体现当前M1阻断项优先。用户本轮已要求继续，本轮任务可继续；该指令没有使工具返回的工作台状态变为active。现有目标工具不支持恢复运行或改写已有目标正文，因此没有伪称已同步，也未重建/完成原目标。当前实施仍以DEV-ROOT1.7→EXEC-ORDER1.0为准。B01修复与1186项完整离线回归有持久结果，B02仅2个控制通过/10项未执行，M1/M2及真实效果/独立审核未验收；下一当前阻断为B03数据程序处理及独立验证，不推进后续增强。

本次重新读取完整回归持久结果exit0及日志1186 passed in 505.12s，HEAD仍18d023310f1c204dd569a1d09828f6eb08b88a32，所有既有差异保留；仅同步运行记录，没有修改目标、规范修订、产品代码或原验收。

## 全仓触发审查与调整（2026-12-02）

用户提出疑问后核对4组原始日志/完成记录及相关包记录；详[REGRESSION-AUDIT](REGRESSION-AUDIT.md)。已证实部分全仓启动后继续相关产品增量，存在过早启动/再次全仓的成本；不能据同HEAD、测试数和文档重复提及推断同版重复，也不能把4次合计32分26秒当可节省耗时。历史缺输入指纹，具体冗余次数/节省时间未知。

DEV-ROOT1.8第5.1节统一改为有边界的稳定批次及分层验证、明确全仓触发理由/输入身份、运行期间冻结参与执行文件、接续先核对旧结果；STATUS/HANDOVER已同步，EXEC-ORDER1.0和原验收不变。本轮无产品代码或测试内容变化，未新增全仓/自动启动钩子。check_development_docs.py PASS，pytest tests/test_development_docs.py -q：9 passed（20.98秒），git diff --check exit0；独立审核未发生。历史1186不重新命名为本轮产品测试。

## 全仓业务前提收紧（2026-12-02）

用户明确核心目标/研发计划是判断依据；稳定最小核心业务闭环尚未完成前不跑全仓。DEV-ROOT1.9替代1.8过宽的技术批次/高风险提前全仓条件；先要求业务闭环证据，再说明重大改动的整体完整性或下一轮具体依赖、局部/关联为何不足。当前M1不据2个控制场景宣称闭环稳定；B03/B04先继续针对性验证。STATUS/HANDOVER及回归审查报告已同步，EXEC-ORDER1.0、产品/API/AC/O未变。实际check_development_docs.py PASS，文档回归9 passed（1.66秒）；本轮未启动全仓，无独立审核。
