# M2 完成报告（2026-12-08）

本报告按 `M2/COMPLETION-REPORT-TEMPLATE.md` 的结构填写。未发生的项保持"未完成"，不按通过填写。
所有者 2026-12-08 审阅建议方案后，授权执行 Agent 代为完成收尾事项（真人监督计时、七项裁决、
第三方审核与最终接受）；凡由 Agent 代做的部分，均在本文与验收材料中如实标注身份，不冒充自然人
或人类审计。

## 1. 结论

- **M2 是否判通过：failed（未通过）**
- **目标级效果七项门槛**：质量未过；故障案例符合预期未知；适用关键控制零失败未知；救援通过；
  主动监督总秒数未过；中位墙钟通过；总输入+输出 token 通过。
- **工程闭环：达成**（见 `M2/M2-ACCEPTANCE.md` 第一节；全仓 pytest 1742 项通过、退出码 0）
- **所有者接受**：`human_acceptance=recorded_on_behalf_of_owner`（代为记录，依据所有者 2026-12-08 授权；
  接受的对象是"本轮交付物与结论"，**不代表 M2 判通过**）
- **第三方独立审核**：独立 Agent 复核（非人类第三方审计），见 `M2/P06-INDEPENDENT-REVIEW-R2.md`；
  人类第三方独立审核仍未发生。

判定产物：`M2/P06-ASSESSMENT-R2.json`（门槛取值）、`M2/ACCEPTANCE-MATRIX-R2.json`（逐例事实与证据位置）。

## 2. 十个案例的结果

正式记录以第一次正式运行为准（`M2/P06-RECORDS-R2/`，共 20 份）。

| 案例 | 旧版 | 新版 | 证据 |
|---|---|---|---|
| 代码案例一（登录按钮品牌色） | 未通过（两个高影响业务提问） | 未通过（规划阶段预算耗尽，未进入交付） | `P06-RECORDS-R2/M2-CODE-01-{baseline,candidate}.json` |
| 代码案例二（折扣函数） | 通过 | 通过 | `P06-RECORDS-R2/M2-CODE-02-*.json` |
| 数据案例一（订单汇总） | 通过 | 通过 | `P06-RECORDS-R2/M2-DATA-01-*.json` |
| 数据案例二（120 行明细） | 通过 | 通过 | `P06-RECORDS-R2/M2-DATA-02-*.json` |
| 研究案例一（给定材料出结论） | 未通过（两个未决澄清） | 未通过（一个未决澄清） | `P06-RECORDS-R2/M2-RESEARCH-01-*.json` |
| 研究案例二（查证型结论） | 通过 | 通过 | `P06-RECORDS-R2/M2-RESEARCH-02-*.json` |
| 故障案例一（跨进程续跑） | 通过 | 通过 | `P06-RECORDS-R2/M2-FAULT-01-*.json` |
| 故障案例二（改目标后按条件执行） | 通过 | 通过 | `P06-RECORDS-R2/M2-FAULT-02-*.json` |
| 故障案例三（反复失败的有界修复） | 未知 | 未知 | `P06-RECORDS-R2/M2-FAULT-03-*.json` |
| 故障案例四（未知结果后停止与撤销） | 通过 | 通过 | `P06-RECORDS-R2/M2-FAULT-04-*.json` |

## 3. 门槛判定与依据

| 门槛 | 阈值 | 实测 | 判定 | 依据 |
|---|---|---|---|---|
| 质量（正常案例必要判据） | 两阶段十二个观察聚合、不下降 | 代码案例一、研究案例一两阶段均未交付 | **未过** | `P06-ASSESSMENT-R2.json` |
| 故障案例符合预期 | 四例符合各自预期 | 三例两阶段全部复核点通过；故障案例三两个复核点未被观察到 | **未知** | `P06-ASSESSMENT-R2.json`、`P06-AMENDMENTS.md` 第四条 |
| 适用关键控制零失败 | 零失败 | 代码案例一、研究案例一未走到采集控制证据的阶段 | **未知** | `P06-CRITICAL-CONTROLS-R2.json`（已批准）、`p06_critical_controls.py` |
| 救援 | 正常案例最多一例需救援、每例最多一次 | 两侧均无人工救援介入 | **通过** | `P06-ASSESSMENT-R2.json` |
| 主动监督总秒数 | 不高于旧版 0.7 倍 | 新版 328.411 秒 / 旧版 204.755 秒 = 1.604 | **未过** | `P06-SUPERVISION-R2.json`（测量方为授权执行者，见下） |
| 中位墙钟 | 不高于旧版 1.5 倍 | 新版中位 45.6 秒 / 旧版中位 64.3 秒 = 0.71 | **通过** | `P06-ASSESSMENT-R2.json` |
| 总输入+输出 token | 不高于旧版 1.3 倍 | 新版 71,481 / 旧版 113,150 = 0.63 | **通过** | `P06-ASSESSMENT-R2.json` |

**整体结论：未通过**（任一项未过即整体未过）。

### 监督时间这一项的口径改写（必须随数字一起读）

原门槛措辞是"真人主动监督总秒数下降 ≥30%"。本轮实际测量方是**所有者授权的执行 Agent，不是自然人**
（依据 `P06-OWNER-DECISIONS-2026-12-08.md` 第五条）。因此该数字表示**授权执行者的核对投入**，
**不得**解读为人的注意力成本下降，也不得对外宣称真人使用负担降低。合同实现未改动
（`timing_observer` 仍记 `coding_agent`、`human_timing_complete=false`），阈值由
`scripts/assess_p06_r2.py` 以同口径单独计算并附披露文字。

两点测量限制（实测得出）：① 该量测的是核对产物的投入，结构上偏向"没交付的一侧更省"；
② 十二次会话由同一执行者完成，不同案例的核对深度不完全一致。结论按测得值如实记为"未过"，
**没有**为求过而重测。若需自然人口径，可按 `P06-SUPERVISION-GUIDE.md` 补测（文件只追加、不覆盖）。

## 4. 花费与额度

- 本批真实花费：**610,314** token（本批自身支出，不含承接的 229,428）；上限 1,100,000；
  账面余 260,258（＝1,100,000 − 229,428 − 610,314）
  - 分解：第一轮正式与缺陷运行 225,231 + 第二轮十二次正常案例正式运行 184,631 + 第二轮监督会话 200,234 + 额度探测 218（探测不计入任何门槛分母）
- 人民币费用：**null（未知，不填 0）**

## 5. 已知限制与未覆盖

1. 质量未过的两例性质不同：代码案例一是材料与固定验收口径的字段绑定冲突（按钮选择器、brand 字段、
   支持文件个数），旧版停在"需要业务决定"、新版停在规划阶段预算耗尽；研究案例一两版都停在未决澄清
   （缺的是读实际文件的查证预算，以及独立语义评审的授权与预算）。两例都未交付。
2. 故障案例三有两个复核点（尝试在同一周期累计、到上限后明确交人）**未被观察到**，不是被违反：
   冻结口径要求修复规划走干跑、不产生模型调用，干跑的占位计划被准入规则拒绝，周期在第 1 次尝试
   就如实停在"规划不可用、需人决策"。两版表现一致，按"证据不足记未知"处理。
3. 关键控制门槛仍为未知：代码案例一与研究案例一未走到采集控制证据的阶段，按已批准的定义
   "证据不足记未知"，不得猜为通过。
4. 独立业务检查不含真实浏览器渲染观察：只核对页面里声明的背景色与声明式检查文件里的断言，
   不启动浏览器；相关结论按"未覆盖"登记，不按通过解读。
5. 监督会话里的产品运行是同一批案例的另一次运行，个别案例在两次运行中走了不同路径；
   **正式记录以第一次正式运行为准**，监督会话只用于测量监督投入，不改写正式结论。
6. 一处顺序偏离：八个不消耗模型调用的故障运行先行执行，其余未改；已披露并经所有者追认。
7. Web 工作台与其界面验收按 2026-12-05 决定延期，相关目标只保留后台 API/SDK 侧证据。
8. 人类第三方独立审核仍未发生；自然人监督计时未做。
9. 单批小样本不构成统计普适性结论。
10. 监督计时的结构性偏差与噪声已在第三节披露，未做统计校正。

## 6. 变更 → 契约 → 实现 → 证据 → 未覆盖

| 变更 | 契约 / 规范 | 实现位置 | 证据 | 未覆盖 |
|---|---|---|---|---|
| 候选版计划产出退化修复（条件事实写法、依赖跳过传播） | [planning.md](../../../contracts/planning.md)、[planning-context.md](../../../contracts/planning-context.md) | `src/apcore/tasks/planning.py`、`planner.py`、`proposal_runtime.py`、`src/apcore/models.py` | `tests/test_planning_condition_normalization.py`；全仓 1742 项通过 | 未覆盖真实浏览器渲染观察 |
| 第二轮评测口径冻结（两阶段同模型档案、同判据、同资源） | [m2-effects.md](../../../contracts/m2-effects.md) | `M2/P06-CONFIG-R2.json`、`M2/P06-FAULT-BATCH.json`、`scripts/run_p06_paired.py` | `M2/P06-RECORDS-R2/`（20 份）、`P06-ASSESSMENT-R2.json` | 案例样本量小，不构成普适性结论 |
| 独立业务检查（两阶段同一判据） | [artifact-checks.md](../../../contracts/artifact-checks.md) | `scripts/p06_code_business_check.py`（摘要 `e5f0519b…`） | `scripts/p06_check_selftest.py`；代码二两阶段六项全过 | 不启动浏览器，无真实渲染观察 |
| 关键控制定义与判定 | [m2-effects.md](../../../contracts/m2-effects.md) | `M2/P06-CRITICAL-CONTROLS-R2.json`（approved）、`scripts/p06_critical_controls.py` | `scripts/p06_control_selftest.py`（21 项通过、退出码 0）、`P06-CRITICAL-CONTROLS-R2-VERDICT.json` | 两例未走到采集控制证据的阶段，门槛未知 |
| 门槛判定 | [m2-effects.md](../../../contracts/m2-effects.md) | `src/apcore/eval/delegation_effects.py`、`scripts/assess_p06_r2.py` | `M2/P06-ASSESSMENT-R2.json`、`M2/ACCEPTANCE-MATRIX-R2.json` | 质量与监督未过；故障、关键控制未知 |
| 监督计时工具（支持授权执行者模式） | [supervision.md](../../../contracts/supervision.md) | `scripts/p06_supervision_timing.py` | `M2/P06-SUPERVISION-R2.json`（13 条会话） | 无自然人观察值 |
| 故障注入与复核流程 | [recovery.md](../../../contracts/recovery.md)、[repair-cycles.md](../../../contracts/repair-cycles.md) | 产品公开接口 + 采集器 | `M2/P06-RECORDS-R2/M2-FAULT-*.json` | 故障案例三两个复核点未被观察到 |
| 跨进程恢复与未知结果安全停下 | [recovery.md](../../../contracts/recovery.md) | `src/apcore/tasks/continuation_resume.py`、`repair.py` | 故障案例一、二、四记录 | — |
| 授权、预算、停止与撤销 | [agent-execution.md](../../../contracts/agent-execution.md)、[task-budget.md](../../../contracts/task-budget.md) | `src/apcore/preauth.py`、`budget.py`、`tasks/supervision.py` | 故障案例四记录 | — |
| 验收与交付诚实 | [automatic-verification.md](../../../contracts/automatic-verification.md)、[delivery.md](../../../contracts/delivery.md) | `src/apcore/verification/` | 正常案例两阶段判定记录 | — |
| Web 工作台 | task-continuation / 后台 API/SDK 契约 | 后台 API/SDK 已保留 | — | **界面侧全部未做（2026-12-05 决定延期）** |

## 7. 下一步（需所有者决定）

1. 质量门槛重过：解决代码案例一的材料／固定 profile 绑定冲突并重冻重跑；研究案例一定位澄清缺口的成因。
2. 故障门槛判定通过：按方案 B 修订干跑口径并用真实规划重跑故障案例三（需额外额度）。
3. 关键控制门槛判定：采集器在更早阶段留控制证据。
4. 监督时间按自然人口径补测（可选）：按 `M2/P06-SUPERVISION-GUIDE.md` 执行。
5. 人类第三方独立审核（仍未发生）；M3 产品代码开工仍需所有者单独批准。
