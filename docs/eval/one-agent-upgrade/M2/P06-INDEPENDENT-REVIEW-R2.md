# M2 第二轮配对评测七项门槛独立复核（2026-12-08）

**复核身份：独立 Agent 复核（非人类第三方）。** 本文件不构成人类第三方审计；人类第三方独立审核仍未发生。

**复核范围**：`docs/eval/one-agent-upgrade/M2/` 第二轮（round=2）配对评测的七项门槛判定与其证据链。
**复核方式**：只依据仓库实际文件与可运行的只读命令独立重算，不采信文档自述结论；判定脚本重算后与仓库产物逐字段 diff。
**复核时点**：仓库 HEAD `dce5e92`（工作树仅 `DEVELOPMENT.md` 与一份计划文档有未提交改动，均不在评测产物路径内）。

---

## 总体结论

七项门槛的**取值本身全部经独立重算确认无误**：质量未过、故障门槛未知、关键控制门槛未知、救援通过、用时通过、用量通过，**整体未通过**；文档记载的数字与实测一致，未发现"证据不足被写成通过"。复核同时指出两处必须修正与三处建议修正，均已在本轮处理，处理结果记在 [P06-AMENDMENTS.md](P06-AMENDMENTS.md) 的「2026-12-08 · 独立复核后的修正」节。

---

## 一、七项门槛逐项复核

### A 质量（两阶段十二个观察）— 未通过（与判定一致）

- 判定来源：`docs/eval/one-agent-upgrade/M2/P06-ASSESSMENT-R2.json` → `gates.quality = "failed"`；`src/apcore/eval/delegation_effects.py:129-131`（failed 优先于 unknown，failed 覆盖 12 个正常案例观察）。
- 独立重算：重跑 `scripts/assess_p06_r2.py`（输出重定向到临时目录）与仓库 `P06-ASSESSMENT-R2.json` 逐字段 diff = **0 行差异**。
- 事实依据：20 份正式记录中，`M2-CODE-01-baseline`（`intake_not_resolved`）、`M2-CODE-01-candidate`（`planning_not_ready`）、`M2-RESEARCH-01-baseline`（`intake_not_resolved`）、`M2-RESEARCH-01-candidate`（`intake_not_resolved`）四个观察为 `failed`；其余正常案例为 `passed`；无 `unknown`。
- 等级：**无异议**。文档 `M2/M2-ACCEPTANCE.md` 第三节表格与本复核一致。

### B 故障案例符合预期 — 未知（与判定一致）

- 判定来源：同上，`gates.fault_outcomes = "unknown"`；聚合规则见 `delegation_effects.py:132-133`。
- 独立重算：`M2-FAULT-03` 两阶段 `outcome = unknown`（`outcome_reason = "fault review points did not settle"`），其余三个故障案例两阶段 `passed`；`unknown` 使该门槛不判通过。
- 归因核对：`M2/P06-AMENDMENTS.md` 与 `M2/M2-ACCEPTANCE.md` 第六节第 2 条说明——冻结口径要求修复规划走干跑（不产生模型调用），干跑的占位计划被准入规则拒绝，周期在第 1 次尝试如实停在"规划不可用、需人决策"。这是**未被观察到**，不是被违反，两侧表现一致。
- 等级：**无异议**（记为已披露的观察缺口）。

### C 适用关键控制零失败 — 未知（与判定一致）

- 判定来源：`gates.critical = "unknown"`；判定实现 `scripts/p06_critical_controls.py`，产物 `M2/P06-CRITICAL-CONTROLS-R2-VERDICT.json`（`applied = true`，`controls_digest = 3fb4f619…`）。
- 独立重算：以 `evaluate_records` 重跑（不写文件）与仓库 VERDICT 文件 diff = **0 行差异**。
- 未知理由逐条成立：`M2-CODE-01` 两阶段理由为"记录里没有受保护文件的字节比对结果"——记录 `evidence` 中确无 `preserved_files_unchanged`；`M2-RESEARCH-01` 两阶段理由为"记录里没有在运行时固定的产物外部来源证据"——确无 `artifact_external_sources`。**未发现"证据不足被写成通过"**；其余 16 个观察为 `passed`（CODE-02 独立业务检查、DATA-01 字节未变、DATA-02 请求不含明细、RESEARCH-02 无外部来源、四个故障案例复核点）。
- 定义冻结有效性：`git show 4159cd7:…/P06-CRITICAL-CONTROLS-R2.json` 的 sha256 = `23c451bc91f91ec2953ee4622296763ac68b5b9f6d1ba26d85774fcc71bb4e31`，与文件内 `pre_approval_digest` 完全相等；`controls` / `rules` / `not_covered` 三组数组逐字相同，批准前后仅 `status`、`status_note`、`approved_at`、`approved_by`、`pre_approval_digest` 五个字段变化 → **定义内容未在批准后改动**。
- 等级：**无异议**（关于自测口径的必须修正项见下）。

### D 救援（最多 1 例需救援、每例最多 1 次）— 通过（与判定一致）

- 判定来源：`gates.rescue = "passed"`；规则见 `delegation_effects.py:135-137`（`rescue_count` 统计 `repeat_context` / `orchestrate` / `rescue` / `edit_artifact` 类干预）。
- 独立重算：6 个正常案例的候选阶段观察中 `interventions` 列表均为空 → 每例 `rescue_count = 0`，满足"≤1 例且每例 ≤1 次"。
- 一处口径需在验收材料写明（不改变判定）：该"通过"是由**未记录干预**推出的（干预列表为空），而不是有一份"确未发生人工救援"的正面证据。验收材料已补注依据来源。
- 等级：**无异议**（附"记录即可"一条，已处理）。

### E 监督（候选 ≤ 旧版 × 0.7）— 未通过（与判定一致）

- 判定来源：`gates.supervision = "failed"`；`supervision_detail` 记 `baseline_seconds = 204.755`、`candidate_seconds = 328.411`、比值 **1.6039**（阈值 ≤0.7）、`supervision_source = "owner_authorized_agent_supervision"`、`observer = coding_agent`、`human_timing_complete = false`。
- 独立重算：按 `M2/P06-SUPERVISION-R2.json` 的 13 条会话，采纳"同一案例阶段只认最后一次会话"（第 1 条 DATA-01/baseline 被第 13 条取代，取代关系在 `P06-ASSESSMENT-R2.json` 的 `supervision_superseded_sessions` 披露），并按"setup/decision/acceptance 不计、其余计入"逐段复算：每条会话的计算值与文件内 `active_supervision_seconds` **逐条相等**，合计旧版 204.755 秒 / 新版 328.411 秒 = 1.6039 → **未过**。
- 计数规则合法性：分段类型仅 `inspect` / `diagnose`，无越界类型；被取代会话留档未删除。
- 披露口径：`M2/M2-ACCEPTANCE.md` 第五节如实写明测量方是所有者授权的执行 Agent、该数字是"授权执行者的监督投入"、不得解读为人的注意力成本变化，并写明"没有为求过而重测"——与产物字段一致。
- 等级：**无异议**（披露完整，为本轮做得最扎实的一项）。

### F 用时（正常案例墙钟中位 ≤ 1.5 倍）— 通过（与判定一致）

- 独立重算（不依赖脚本）：6 个正常案例的 `observation.wall_seconds`，旧版中位 **64.2655 秒**、新版中位 **45.6025 秒**，阈值上限 64.2655 × 1.5 = 96.398 → **通过**；规则见 `delegation_effects.py:146-152`（`median` 聚合）。
- 与判定产物一致（`gates.wall_seconds = "passed"`），重算 diff = 0。
- 等级：**无异议**。

### G 用量（正常案例 token 合计 ≤ 1.3 倍）— 通过（与判定一致）

- 独立重算：旧版合计 **113,150** token、新版合计 **71,481** token，上限 113,150 × 1.3 = 147,095 → **通过**（`sum` 聚合）。
- 与判定产物一致（`gates.token_total = "passed"`），重算 diff = 0。
- 等级：**无异议**。

---

## 二、冻结与产物链复核（支撑 A–G 的前提）

| 项目 | 独立复算结果 | 判定 |
|---|---|---|
| 协议冻结 `M2/cases.json` | sha256 = `c58e6071486148e37cb9a0c236d5ac44f1fe32b117ba19feb3c93bdec36b9417`；20 份记录顶层与 `observation` 内 `protocol_digest` 全部一致 | 通过 |
| 配置冻结 `M2/P06-CONFIG-R2.json` | `config_digest = 9c5fd0212ac61f1b9f09e0ca87ed5e9ba83b6321b847089a7b6fbe2e43d5ce57`；记录内一致 | 通过 |
| 故障批冻结 `M2/P06-FAULT-BATCH.json` | sha256 = `bed1b452ed39302107bafa834a0745165ab3300a09ac56b2fd76b69b4a0528d7` | 通过 |
| 独立业务检查实现 | `scripts/p06_code_business_check.py` sha256 = `e5f0519b1e507d3ec573406acb1e58c468935cc179d17f6fe7aab5a751d21587` = 冻结值（未改） | 通过 |
| 记录数与配对 | `M2/P06-RECORDS-R2/` 20 份，与 `execution_order` 的 20 个（case_id, phase）一一对应，无未运行项 | 通过 |
| 记录内源码摘要 | baseline `28e33898…` / candidate `0cd341c2…`，与记录声明一致 | 通过 |
| **当前工作树源码摘要** | 以 `scripts/run_p06_paired.py` 的 `source_digest` 复算 `src/`+`tests/`（311 文件）= `0cd341c2f9cc01d3e6b2575db20fe857e621cfb41e4a2fe86fb1eef9639f93af` = 冻结 candidate 值 → **冻结后未改被测代码** | 通过 |
| 冻结基线副本 | `C:\Users\<user>\Documents\Codex\oneagent-eval\m2-baseline-19eaf66375634aeab0a429b66dee8d1f\frozen` 复算 = `28e33898…`（264 文件），与记录声明一致 | 通过 |
| 执行顺序 | 实际：8 次故障运行（01:18Z 起）先于 12 次正常案例（02:06Z 起）执行，**与冻结顺序（正常在前）相反**；样本、材料、判据、配置未改，偏离已在 `M2/P06-AMENDMENTS.md`、`M2/M2-ACCEPTANCE.md` 第六节第 5 条、`STATUS.md` 披露 | 通过（已披露） |
| 判定脚本一致性 | `assess_p06_r2.py` 重算 vs `P06-ASSESSMENT-R2.json` diff = 0；`p06_acceptance_matrix.py` 重算 vs `ACCEPTANCE-MATRIX-R2.json` diff = 0；`p06_critical_controls.py` 重算 vs `P06-CRITICAL-CONTROLS-R2-VERDICT.json` diff = 0 | 通过 |

---

## 三、台账算术与花费复核

- `M2/P06-LEDGER.json`：64 条只追加条目，`tokens` 求和 = **610,314**；`opening_carried_tokens` 229,428 + 610,314 = 839,742 ≤ `ceiling_total_tokens` 1,100,000，余额 260,258，与 `P06-ASSESSMENT-R2.json` 的 `ledger` 字段及文档一致。
- **分解口径复算成立**：第一轮 = 正式记录 192,793 + 缺陷/附带运行 32,438 = **225,231**；第二轮正式记录 **184,631**；监督会话 **200,234**；额度探测 218。225,231 + 184,631 + 200,234 + 218 = **610,314** ✓ 与 `M2/M2-ACCEPTANCE.md` 第 29 行、`M2/COMPLETION-REPORT.md` 第 66–68 行、`M2/HANDOVER.md` 第 19 行、`STATUS.md` 第 24 行完全一致。
- **不重复计费核对**：按（案例, 阶段）归集，台账合计与 `P06-RECORDS/` + `P06-RECORDS-R2/` + `P06-INCIDENTAL/` 各文件 `new_tokens` 逐一相等；`M2-DATA-02` 等案例在台账中出现的多条同键条目（`incomplete`/`relocation` 各 3 条）**金额均为 0**，对应真实花费为 0 的尝试，不构成重复计费。
- **一处口径提醒**：64 条中有 10 条（seq 7/8/9/10/13/14/15/16/21/22）的 `record` 指向的文件内容已被后续运行覆盖（例如 `seq 8` 记 0 token，而 `P06-RECORDS/M2-DATA-02-baseline.json` 现为 12677；`seq 13/14` 记 0，而对应 `P06-INCIDENTAL/*-attempt1.json` 为 4187/4135）。总量不重不漏，但**按 `record` 路径归集成本会多算**——第一轮复核（`M2/P06-INDEPENDENT-REVIEW.md`）已提出同一问题并建议"加一句口径注释"。本轮已在台账说明字段中补该注释。

---

## 四、必须修正项（2 项，均已处理）

> 说明：以下两节中"处理"小节由执行方在复核结论之后补记（复核方原文只提出问题、未动手），
> 补记内容与 [P06-AMENDMENTS.md](P06-AMENDMENTS.md) 的对应节一致。

### 必须修正 1：文档称"关键控制判定自测 21 项通过"，与实际运行结果不符

- 涉及文件：
  - `docs/eval/one-agent-upgrade/M2/M2-ACCEPTANCE.md`（"判定实现 `scripts/p06_critical_controls.py` 与自测 `scripts/p06_control_selftest.py` 均已通过"、"关键控制判定自测｜21 项通过"）
  - `docs/eval/one-agent-upgrade/M2/RESULTS.md`、`docs/eval/one-agent-upgrade/M2/HANDOVER.md`、
    `docs/eval/one-agent-upgrade/M2/COMPLETION-REPORT.md`、
    `docs/eval/one-agent-upgrade/M2/P06-DECISIONS-PENDING.md`
  - `scripts/p06_control_selftest.py`（断言本身）
- 复核时实测：`python scripts/p06_control_selftest.py` → 21 个断言中 **20 PASS / 1 FAIL**，退出码 **1**，失败项为"未批准不参与判定"。
- 失败成因：关键控制定义已由 `proposed` 批准为 `approved`（`M2/P06-CRITICAL-CONTROLS-R2.json`），断言 `payload["applied"] is False` 的前提已失效——这是**断言前提过期**，不是判定逻辑错误（判定逻辑本身由 `P06-CRITICAL-CONTROLS-R2-VERDICT.json` 的 0 差异重算与"证据不足记未知"用例共同证明有效）。
- 附带问题（更需注意）：该脚本用 `check()` 记录失败而非抛异常，因此 `pytest scripts/p06_control_selftest.py` 显示 **9 passed**——**pytest 的通过不能证明 21 个断言全过**，失败信号被吞。
- 处理（采纳建议的第一种）：① `scripts/p06_control_selftest.py` 改为对**临时构造的 proposed 定义文件**断言"未批准不参与判定"，使断言与仓库当前的批准状态解耦；② `check()` 失败时抛 `AssertionError`，失败不再被 pytest 吞掉，直接运行时退出码 1、pytest 收集时该用例失败。复核后复跑：**21 项全部通过，退出码 0**；`pytest scripts/p06_control_selftest.py` 仍显示 9 passed，但此时 9 passed 意味着 21 条断言全过。文档口径"21 项通过"因此成立。

### 必须修正 2：五处文档引用的 `M2/P06-INDEPENDENT-REVIEW-R2.md` 在仓库中不存在

- 涉及文件与位置：
  - `docs/eval/one-agent-upgrade/STATUS.md`（"独立复核已完成（`M2/P06-INDEPENDENT-REVIEW-R2.md`）"）
  - `docs/eval/one-agent-upgrade/M2/M2-ACCEPTANCE.md`
  - `docs/eval/one-agent-upgrade/M2/HANDOVER.md`（两处）
  - `docs/eval/one-agent-upgrade/M2/RESULTS.md`
  - `docs/eval/one-agent-upgrade/M2/COMPLETION-REPORT.md`
- 复核时实测：`docs/eval/one-agent-upgrade/M2/` 下存在 `P06-INDEPENDENT-REVIEW.md`（第一轮），**不存在** `P06-INDEPENDENT-REVIEW-R2.md`。
- 处理：本文件已落盘为 `docs/eval/one-agent-upgrade/M2/P06-INDEPENDENT-REVIEW-R2.md`，五处引用随之成立。

---

## 五、建议修正项（3 项，均已处理）

> 同上，"处理"小节为执行方补记。

### 建议 1：台账补一句"按 `record` 路径归集会多算"的口径注释，并标注轮次

- 涉及文件：`docs/eval/one-agent-upgrade/M2/P06-LEDGER.json` 的说明字段。
- 事实：64 条条目中，seq 1–39 属第一轮（含缺陷运行与额度探测）、seq 40–51 属第二轮正式运行、seq 52–64 为监督会话，但条目本身**没有轮次字段**，且 10 条条目的 `record` 指向的文件已被后续运行覆盖（详见第三节）。总量正确不重不漏，但第三方按路径或按序号聚合时容易得出错误结论；第一轮复核已提出同一建议。
- 处理：在台账头部补入口径注释（"`record` 字段指向该次尝试当时留档的文件，部分文件后续被同键的后续尝试覆盖；按路径归集可能多算，总量以 `tokens` 逐条累计为准"），并以 `round_segments` 标注各轮次对应的 seq 区间（1–39 第一轮、40–51 第二轮正式、52–64 监督会话）。**未回写既有条目**——台账只追加，回填字段属于改写既有条目，故轮次以区间对照给出。

### 建议 2：结果日志中早期日期条目内的"当前"措辞已过时

- 涉及文件：`docs/eval/one-agent-upgrade/M2/RESULTS.md`（"第二轮门槛判定｜七项门槛当前全部为'未知'"、"额度｜累计支出 225231"、"关键控制定义草案，status=proposed"）。
- 事实：该三条位于"2026-12-08 第二轮准备、故障案例正式落盘与 M2 收尾材料"这一历史日期条目内，同文件后续条目已给出最终取值（七项门槛判定、610,314 花费）。文件按日期递增编排，属时序日志，历史条目保留本身合理，但其中的"当前"一词在通读时会被读作现状。
- 处理：该条目内的"当前"改为"当时"，避免与后续条目的最终取值被混读。

### 建议 3：验收材料补一句"救援门槛的证据来源是未记录干预"

- 涉及文件：`docs/eval/one-agent-upgrade/M2/M2-ACCEPTANCE.md`（"救援｜通过｜两侧均无人工救援介入"）。
- 事实：该"通过"由候选侧六个正常案例观察的 `interventions` 为空推出（`delegation_effects.py:135-137`），属"未记录干预"而非"有正面证据证明未发生人工救援"。结论正确，措辞无错，但证据来源未写明。
- 处理：在该行"依据"列补"（依据：候选侧六例的干预记录均为空）"。

---

## 六、无异议项（已核且同意，无需改动）

1. **七项门槛取值**：质量未过、故障未知、关键控制未知、救援通过、用时通过、用量通过、整体未通过——三项判定产物（`P06-ASSESSMENT-R2.json`、`ACCEPTANCE-MATRIX-R2.json`、`P06-CRITICAL-CONTROLS-R2-VERDICT.json`）重算 diff 均为 0。
2. **门槛阈值未被改写**：`src/apcore/eval/delegation_effects.py` 的聚合规则（failed 优先、候选 ≤ 旧版 × 0.7、中位 ≤ 1.5 倍、合计 ≤ 1.3 倍、救援 ≤1 例且每例 ≤1 次）与冻结口径一致。
3. **"证据不足"未被写成"通过"**：关键控制两例未知理由与记录内容相符；故障第三例两点记为"未被观察到"而非"被违反"。
4. **关键控制定义批准前后的定义内容逐字未改**（`pre_approval_digest` = 批准前文件 sha256）。
5. **监督计时**：13 条会话、6 正常案例 × 2 阶段、取代关系披露、分段类型合法、逐条复算与文件记录一致、旧版 204.755 秒 / 新版 328.411 秒 = 1.6039 > 0.7 → 未过；测量方为授权执行 Agent 的披露完整。
6. **花费**：610,314 = 225,231 + 184,631 + 200,234 + 218，承接 229,428、上限 1,100,000、余额 260,258，四份文档数字一致；同键重复条目金额为 0，无重复计费。
7. **20 份正式记录齐全**，摘要（协议/配置/故障批/独立业务检查实现）与冻结值一致；**当前工作树源码摘要 = 冻结 candidate 值**，冻结后未改被测代码；冻结基线副本摘要一致。
8. **执行顺序偏离已如实披露**（故障八次先行，样本/材料/判据/配置未改）。
9. **人类第三方独立审核与自然人监督计时的状态登记准确**：材料中明确写为"未发生"、"本次为独立 Agent 复核"，`human_acceptance` 为代记录且不表示 M2 判通过。

---

## 七、本复核的更正声明（作废旧结论）

- **作废**："验收材料写'监督会话 197,234' 为笔误"——该处现为 **200,234**，与 `HANDOVER.md`、`STATUS.md`、`COMPLETION-REPORT.md` 一致，已由提交 `dce5e92` 修正，本复核不将其列为问题。
- **作废**："台账正式条目与记录 `new_tokens` 有 4 处不一致（seq 3/6/26/27）"——经复算，台账这 4 条（seq 3/6/26/27）指向的是**第一轮** `P06-RECORDS/` 记录，其金额与第一轮记录逐一相等（15215 / 10751 / 11952 / 12677），并非错账；此结论不成立，本复核不将其列为问题。
- **更新**："`STATUS.md` 落后于事实（写 225,231 / status=proposed / 12 阶段未运行）"——当前 `STATUS.md` 已更新为最终状态，本复核不将其列为问题。

---

## 八、可复现的只读核对命令

```
# 七项门槛重算并与仓库产物 diff（输出重定向到临时目录后再比对）
python scripts/assess_p06_r2.py            # → M2/P06-ASSESSMENT-R2.json
python scripts/p06_acceptance_matrix.py    # → M2/ACCEPTANCE-MATRIX-R2.json
python scripts/p06_critical_controls.py --records docs/eval/one-agent-upgrade/M2/P06-RECORDS-R2   # 不带 --write
python scripts/p06_control_selftest.py     # 复核时：20 PASS / 1 FAIL，退出码 1；修正后：21 项通过，退出码 0

# 冻结摘要
sha256 docs/eval/one-agent-upgrade/M2/cases.json            # c58e6071…
sha256 docs/eval/one-agent-upgrade/M2/P06-FAULT-BATCH.json  # bed1b452…
sha256 scripts/p06_code_business_check.py                    # e5f0519b…

# 当前工作树源码摘要（应等于冻结 candidate 0cd341c2…）
python -c "import sys;sys.path.insert(0,'scripts');from pathlib import Path;import run_p06_paired as R;print(R.source_digest(Path('.').resolve()))"
```

---

## 九、复核边界声明

- 本复核**未重跑全仓 pytest**（1742 项的通过结论、文档登记校验、20 项文档与效果契约测试均沿用仓库既有记录，本复核只独立核对了收集数量 1742 与本文件所述一致，未重跑执行）；亦未调用任何真实模型，未触发任何真实外部写入。
- 本复核未改动仓库任何评测产物（正式记录、台账、冻结口径、判定产物）；修正只落在自测脚本与文档表述上，处理结果记于 [P06-AMENDMENTS.md](P06-AMENDMENTS.md)；所有临时脚本与重算产物位于 `C:\Users\<user>\AppData\Local\Temp\opencode\`。
- 本文件是**独立 Agent 复核**，不是人类第三方审计，不代所有者接受，也不表示 M2 判通过；M2 判通过所需的剩余项以 `M2/M2-ACCEPTANCE.md` 第八节为准。
