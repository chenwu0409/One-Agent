# M1 纠偏开发包：开工记录

2026-12-02。具体优先级和退出条件唯一维护于[CLOSURE](CLOSURE.md)，实际结果见[RESULTS](RESULTS.md)；本文件保留开工映射，不复制另一套待办。

- 清单：DEV-ROOT1.5；TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2。相关章节为M1/W14、I00/I04、预定核验及DEV-03/04/05/06/09/10；本轮仅入口执行顺序变更，原目标/权限/验收不变。
- 基线：HEAD18d023310f1c204dd569a1d09828f6eb08b88a32；已有跟踪及未跟踪文件全部保留未提交。1177通过是修改前基线，不是目标通过。
- 授权：用户明确认可阻断项优先并要求执行。只做本地代码/契约/隔离测试及记录；不部署、不访问生产、不进行真实付费模型调用。
- 映射：G06/G08→S08/S02/S06/S10→W09/W08/W13/W14→I04/I00、M1。R01/R02/R05/R06/R11；AC-D05/V01/V02/R01/R03/E01、O06/O08。
- 行为：相同材料新核验保持幂等；金额A30.50通过后替换B32.50，新监督请求必须得到当前失败，原历史不变。缺文件恢复和回执损坏也必须反映当前事实。
- 契约：automatic-verification v3定义材料basis与历史查询；m1-readiness v1定义12案例报告、控制/目标效果分离和未测null。沿用原AutomaticVerification/Delivery/API字段、schema11；不扩大授权。
- 实际对象与消费者：verification/review_evidence.py、automatic.py，经监督/worker及SDK消费，当前租户TaskStore的requests/records保存不可变结果和Head选择；eval/task_readiness.py及evaluate_m1.py只用新临时环境运行公开SDK控制场景。没有数据库迁移。
- 证据：先以公开监督请求及真实子进程复现4失败，再测材料变更、旧v1、混合方法、竞态及旧自动核验/语义/修复/worker兼容。12案例不得删减；真实理解、方案质量、监督负担与独立复核保持未验收。
- 边界：B03程序数据处理、B04受限行为/视觉验证、B05真实效果仍未完成。通用并行、知识发布、默认迁移与租户计费平台改造暂缓；不是放弃原目标。

## 接续顺序加固（2026-12-02）

用户要求换Agent/窗口恢复可准确发现已认可顺序。当前DEV-ROOT1.6、EXEC-ORDER1.0，其余源文件修订未变；G08→S10→W00/W14→I00/M1，DEV-10。所选B02（原12案例共同的实施追踪/证据缺口）：原入口已有清单指针，但清单未登记ID/修订、开工记录未要求顺序依据。修改仅为规约入口、版本清单和检查器；不选择I10等后续增强，不改变产品行为/实体/API/验收。检查器须发现EXEC-ORDER丢项，并校验注册版本与源文件一致；这不证明模型理解。上一轮1186为产品回归，本轮只运行受影响文档检查回归。

## 调整自动同步规则：开工记录（2026-12-02）

用户要求此后调整由执行Agent主动同步，不依赖用户逐次提醒。现行DEV-ROOT1.6/EXEC-ORDER1.0，其余源文档未变；本次拟DEV-ROOT1.7，执行顺序本身不变。G08→S10→W00/W14→I00/M1，关联B02实施追踪，DEV-05/10。现状：2.2已有源文档更新要求，但第7节专项覆盖执行顺序，缺少所有调整的触发清单、主动责任、同一工作阶段的完成条件及接续差异核对。普通进展不应误升级目标/契约。

仅更新开发规约、AGENTS入口和当前接续记录；无产品实体/API/迁移变化。正常例：授权范围内调整先后顺序，Agent自行更新源版本/登记/受影响记录，再继续开发。失败例：聊天已决定暂缓某包但仅写总结、未落源文件，该调整同步未完成，应先补齐，再继续相关任务。重大未批准提案保留候选，不把登记当授权。验收为入口链接、现行版本一致及受影响文档回归；不能将文档检查视为识别所有语义遗漏或强制任意模型遵守的证明。

## 完整回归触发审查：开工记录（2026-12-02）

用户要求按事实检查频次，确有偏差再优化。DEV-ROOT1.7/EXEC-ORDER1.0，其余源版本未变；G08→S10→W00/W14→I00/M1，B02实施证据及DEV-03/10。只读核对4组原始.log/.result.json与I03预算、I04自动化/模式、I09包记录：存在全仓启动后继续相关产品修改、再补全仓；没有旧运行的文件指纹，不能据测试数或同HEAD断言同版重复。拟DEV-ROOT1.8把批次边界、全仓必要性及运行身份记录明确化，EXEC-ORDER不变。只改流程文档及当前记录，不改产品/API/验收、不跑新全仓；受影响文档检查足够。具体发现及证据链见REGRESSION-AUDIT.md。

## 全仓以前置业务完整性为依据（2026-12-02）

用户进一步明确：最小核心业务闭环未稳定前不做全仓；重大系统变更或下一轮依赖当前业务完整性的检查点，按核心目标和研发计划判断。当前DEV-ROOT1.8/EXEC-ORDER1.0；拟1.9收紧5.1，不改EXEC-ORDER优先级/产品/API/AC/O。G08→S10→W00/W14→I00/M1，B02验证组织。现有“稳定技术批次原则一次全仓”和“共享高风险提前全仓”过宽，改为先证明最小业务闭环稳定，再说明重大变更及下轮具体依赖。开发中的风险仍及时做局部、关联、针对性跨模块验证。原记录保留历史身份，STATUS/HANDOVER和审查报告同步现行指向；本轮只做文档检查。

## MAEF发行包边界核对（2026-12-02）

用户明确只使用release包命令，不修改MAEF Harness源码。DEV-ROOT1.9/EXEC-ORDER1.0→拟DEV-ROOT1.10只登记该接入边界，原目标/权限/AC/O与顺序不变。G03/G05/G06/G08→S04/S05/S07/S08→W05/W07/W09/W14→I03/I04、M1/B04。实际仅从MAEF build/release读取ZIP，未读/改开发源码；在Codex可写目录解压校验副本，调用副本bin/maef.cmd help。隔离MAEF_HOME/工作区/用户配置，合成后台URL/口令且子进程无真实模型凭据；未运行真实轮次或启动服务。

证据MAEF-RELEASE-VERIFICATION.json及B04-ENVIRONMENT；资源manifest497项全匹配，运行前后2950文件摘要相同，help exit0。用户说明提供的OS隔离/取消/视觉/测试计数缺口不因入口成功消除；网络构造期拒绝不能算运行期拦截。当前不改One Agent生产配置、不把发布包当已满足受限执行，不跑全仓。

## 旧跨事务窗口对账：开工记录（2026-12-02）

- 清单修订及源文件 ID／修订／相关章节：DEV-ROOT1.11、EXEC-ORDER1.1；TARGET-MAP1.1、IMPLEMENTATION0.3、DOMAIN-TERMS1.1、CONTRACT-RULES1.1、ACCEPTANCE1.1、TECH-CONSTRAINTS1.2。相关章节为M1/W14、I00/I05/I06、DEV-03/05/06/09/10。相关章节无未提交语义变化；B05-DESIGN末节已定义planning-jobs v4契约，本轮只按该契约实施。
- 现行执行顺序 ID／修订、选中B编号、原案例、阻断证据、未选后续增强依据：EXEC-ORDER1.1，选中B05（P1目标验收缺口）。原案例为正常RESEARCH-01委托的规划段：旧版本中Plan已提交而Job仍running，重放只返回票据，用户必须手工找回计划。阻断证据为已复现的`test_public_replay_reconciles_old_committed_plan_without_model`失败（重放后Job仍running，非proposed）。未选I08/I10/I03等后续增强，因其无当前委托闭环阻断证据。
- 实际代码基线：HEAD18d023310f1c204dd569a1d09828f6eb08b88a32，main分支；全部既有已跟踪/未跟踪差异保留未提交。planning-jobs v3已把Plan、Job终态、事件与幂等记录收敛到同一事务，旧跨事务窗口仅存于历史数据。契约与测试已写，产品实现未开始；本轮环境说明见下方“测试环境重建”一节。
- 用户授权范围／本次可执行动作：仅本地实现与离线测试、文档同步；不部署、不访问生产、不发真实模型请求（真实token零新增）、不提交、不跑全仓、不改MAEF Harness或发行物。
- G → S → W → I/M 对应关系：G04/G08→S02/S03/S06/S10→W02/W03/W08/W10/W13→I05/I06/I00、M1/B05。
- 用户行为如何变化：正常例——旧窗口中计划已真实提交但Job仍running，用户重放同一创建请求即得到已完成的同一Job与同一plan_id，不需要手工找计划，也不产生第二次模型调用；失败例——证据缺失、矛盾或损坏时，Job保持原running（或按固定Conflict报错），绝不凭猜测套用别的计划，也不覆盖已取消或其他终态。
- 实体、字段、接口契约位置及状态不变量：PlanningJob（status/dispatch_claimed/plan_id/detail/finished_at）与其一致性校验；PlanProposal/ValidatedPlan（planning.py）；幂等记录requests(operation="create_plan:<task_id>", request_key="planning:<job_id>")。不变量：proposed⇔有plan_id；running⇔无finished_at；proposed必须dispatch_claimed；恢复只改Job终态，不新建Plan、不改Plan身份、不新增公开字段、schema11与API/SDK形状不变。
- 代码位置、调用方、消费者、存储及迁移影响：src/apcore/tasks/planning_jobs.py（内部reconcile_job与事务helper）；调用方为create_job的重放分支与run_job的重复调用分支，经tasks/service.py的create_planning_job与既有端点/两SDK受益；存储沿用既有plans/planning_jobs/events/requests表，无迁移、无新增列。
- 适用 R／AC／O，必须读取的实际对象及预期：R05、DEV-03/05/06/09/10、AC-R01/R03/M01/E01、O01/O06。必须读取的实际对象为requests中的create_plan幂等行、plans真实记录、planning_jobs记录与events；预期为GET纯查询不写状态，POST重放仅在证据可证时把原Job事务完成且模型调用数不变、planning.proposed事件恰好一次。
- 不在本包内的内容、未确定项及处理方式：不实现通用自动纠错循环、不扫描用户数据、不批量迁移历史库、不新增API字段或SDK方法；旧Revision已被后续修订时只恢复历史完成事实，不恢复为当前可执行批准；B04受限执行/视觉仍缺环境决定，真实模型质量与独立人工审核仍未验收，均不因本项通过而记为通过。

### 测试环境重建（不属产品变更）

2026-12-02。原`.venv`的基解释器（`.../Doubao/User Data/sandbox_runtime/.../python`，3.13.18）已被系统删除，`.venv`成为不可运行的空壳，无法执行任何pytest。重建方式：以Codex运行时自带的CPython 3.12.14在本仓新建`.venv312`（原`.venv`保留未删），按requirements.lock.txt原样安装锁定依赖。该环境只影响本地测试执行方式，不改变产品代码、依赖约束或验收标准；原3.13环境与历史通过记录不因此被追认为在3.12上的同等基线，涉及该差异的结论须按实际运行标注。
