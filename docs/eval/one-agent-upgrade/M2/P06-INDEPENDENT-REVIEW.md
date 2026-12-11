# M2-P06 真实配对评测 · 独立第二遍复核（2026-12-07）

## 1. 复核范围与身份声明

- **本文件是什么**：对 M2-P06 冻结配对评测批次（`docs/eval/one-agent-upgrade/M2/P06-CONFIG.json` 冻结形态 `config_digest = 5ecf98726fd3b02fea9f6e21a5339c2b00daeea3ef5aef216d4d6b4fc622f09d`）的**第二遍 AI 自审**，对象是已落盘的证据（12 份正式样本、10 份缺陷运行留档、只追加台账、门槛计算结果与对外报告）。
- **本文件不是什么**：不是人类第三方审计，不是产品验收，也不构成所有者签收。`P06-CONFIG.json → not_covered` 已写明"独立复核（第三方审核者）尚未执行"；本文件同样不能替代该复核。
- **复核方式**：只读核对。对仓库内文件做逐字段比对，对运行目录（`C:\Users\<user>\Documents\Codex\oneagent-eval\m2-p06-*`）下的运行原件与运行时 sqlite 做交叉验证；另用只读脚本放在 `.scratch/` 下做汇总计算。
- **本次复核未做的事**：未修改任何既有记录、台账条目、冻结口径、报告或文档；未改动 `src/`、`tests/` 下产品源码；未提交、未推送、未部署；未产生任何新的模型调用或费用。
- **复核时仓库状态**：`git status --short` 为空（工作树干净，HEAD = `2f9db28`）；`git diff --stat` 为空。本文件是本次新增的唯一未跟踪文件，未提交。
- **实际执行的检查命令与结果**：
  - `.venv\Scripts\python.exe -m pytest tests\test_delegation_effects.py tests\test_development_docs.py -q -p no:cacheprovider` → `20 passed in 40.90s`（退出码 0）。
  - `.venv\Scripts\python.exe scripts\check_development_docs.py` → `Development document registry: PASS`（退出码 0）。
  - `git status --short` → 无输出；`git diff --stat` → 无输出。

---

## 2. 逐项核对结果表

| 检查项 | 结论 | 证据位置 | 说明 |
|---|---|---|---|
| 身份与协议完整性 | 通过 | `P06-CONFIG.json`（`config_digest`、`config_manifest`、`execution_order`、`cases`）、`M2/cases.json` | 复算 `config_digest`＝`5ecf98726fd3b02fea9f6e21a5339c2b00daeea3ef5aef216d4d6b4fc622f09d`，与文件内存储值一致。`cases.json` 的 sha256＝`c58e6071486148e37cb9a0c236d5ac44f1fe32b117ba19feb3c93bdec36b9417`，与协议、12 份记录、门槛产物一致。10 个案例的 fixture 文件摘要与 `cases.json`、配置三方一致。基线源摘要 `28e33898…`（264 文件）、候选源摘要 `d959da83…`（310 文件）均按冻结脚本同一口径复算通过，且候选摘要与当前工作区一致（产品源码在冻结后未变）。 |
| 12 份正式样本是否都绑定现行冻结摘要 | 通过 | `P06-RECORDS/*.json`（12 份）、`P06-CONFIG.json → config_digest` | 逐份核对 `config_digest`，12 份全部等于现行 `5ecf9872…`，无一份绑定旧冻结形态 `94a88fa6…`；`protocol_digest`、`source_digest`、`fixture_digest` 也与配置/协议逐份一致。每例每阶段恰好一份，无重复。 |
| 结论分类与 `docs/contracts/m2-effects.md` 一致 | **不通过** | `P06-RECORDS/M2-DATA-01-candidate.json`（`observation.outcome = "unknown"`、`outcome_reason` 为空）；现行规则 `scripts/evaluate_p06_paired.py:679-682` 与 `docs/contracts/m2-effects.md`（未交付阶段记 `failed`） | 该阶段未产出交付（`status = planning_not_ready`，纠正机会用尽），按现行规则应为 `failed`；记录里存的是 `unknown`。属"记录写入时的判定规则尚未细化"的遗留，按只追加原则原样保留正确，但记录值与现行契约不一致。见问题 1。 |
| 质量门槛在两种取值下的结论 | 通过（结论稳健） | `src/apcore/eval/delegation_effects.py:102-104`（`_all`）、`:129-131`（质量门槛）、`P06-ASSESSMENT.json → gates` | 候选侧已有 4 个 `failed`（M2-CODE-01、M2-CODE-02、M2-RESEARCH-01、M2-RESEARCH-02 候选），按 `_all` 的"任一 `failed` 即 `failed`"规则，M2-DATA-01 候选取 `unknown` 或 `failed` **质量门槛都不通过**。取 `unknown` 时门槛为 `failed`；若改判为 `failed`，门槛仍为 `failed`。两种取值下总判定一致。 |
| 证据诚实性（披露完整性） | 通过（有两处表述需修正） | `P06-AMENDMENTS.md:9-20`、`:22-44`；`P06-REPORT.md:130-139`、`:116-128`；`M2/RESULTS.md:174`、`:178` | 冻结前改写、采集器四类缺陷、缺陷运行花费、澄清答复口径、DATA-01 观察值偏差、故障案例未运行，全部在 `P06-AMENDMENTS.md`／报告／结果记录中留痕，未发现把缺测写成通过的表述。两处表述需修正：澄清答复"对所有案例完全相同"与实现不完全一致（问题 4）；数据案例的期望汇总值写进了给模型的材料摘要（问题 6）。 |
| 台账算术 | 通过 | `P06-LEDGER.json`（30 条）、`scripts/p06_ledger.py:45-51`、`:64-79` | 逐条复算：`spent_total_after` 等于累计和、`remaining_after` 恒等于 `500000 − 229428 − 累计`，无一条不符。合计支出 225231，本批剩余 45341（上限 500000，承接 229428，本批额度 270572）。与报告 §5 一致。 |
| 台账与样本的对应关系（不重不漏） | 通过 | `P06-LEDGER.json` 各条 `tokens` 与 `P06-RECORDS/`、`P06-INCIDENTAL/` 各文件的 `new_tokens` | 12 份正式样本合计 192793；有实际花费的缺陷运行 4 次合计 32438（12483＋11633＋4187＋4135），其余 6 次缺陷运行花费为 0；192793＋32438＝225231，与台账合计完全相等。没有重复计费，也没有漏记的花费。 |
| 正式样本与缺陷运行的划分 | 通过 | `P06-RECORDS/`（12 份）、`P06-INCIDENTAL/`（10 份） | 正式样本只有 `P06-RECORDS/` 里的 12 份，一例一阶段一份；10 份缺陷运行全部只存在于 `P06-INCIDENTAL/`，未进入 `P06-RECORDS/`，也未参与门槛计算（门槛只读 `P06-RECORDS/` 的 12 份观察值）。全部 22 份文件与运行目录中的原件逐字节一致（12 份正式样本各自命中一份同名原件；10 份缺陷运行各自命中一份改名后的原件），说明是"搬运留档"而非改写。 |
| 采集器保真度 | 通过 | `scripts/evaluate_p06_paired.py:205-207`、`:333-344`、`:353-364`、`:468-496`、`:575`、`scripts/run_p06_paired.py:159-198` | 已记录存在即拒绝重写（`:205-207`，与编排侧 `:162-165` 双重保护）；准入（批额度＋累计上限）在调用前判定（`:333-344`）；接口层瞬时失败最多重试一次且只针对传输类错误，被拒的模型作答不重试（`:353-364`）；判据契约在确认草案前逐条比对，不符即中止（`:468-496`）；交付与核验结论取自产品自身的 `verify_predefined_delivery`（`:575`），采集器不代写交付、不替任一阶段创建内部 Job（只走公开 SDK 入口）。 |
| 公平性注意事项 | 通过（有已披露的不对称） | `P06-CONFIG.json → cases[].comparability`、`global_notes`、`P06-REPORT.md:75-84` | 澄清答复只有一句固定文本，不粘贴任何材料内容；本批实际触发 4 次澄清，全部落在 3 个基线阶段（M2-CODE-01 基线 2 次、M2-RESEARCH-01 基线 1 次、M2-RESEARCH-02 基线 1 次），候选阶段未触发，因此候选侧不受该答复影响；三个基线阶段的结论不能单独读作"基线更差"，也不能据此说候选更好。两个代码案例的基线在冻结时即声明不可比（M2-CODE-01 `baseline_capability_gap`、M2-CODE-02 `baseline_interface_gap`），记 `unknown`，两个阶段同等适用。 |
| 发现与产品行为的对照 | 通过 | 运行目录 `m2-p06-*/runtime/<case>-<phase>/state/task_runtime.sqlite`（`records` 表 `kind='ProposalAttempt'`）、`P06-RECORDS/*` 的 `evidence.planning_job` | 候选 5 个未交付阶段的根因逐例对上：M2-DATA-01 候选与 M2-CODE-02 候选两次计划响应均被 schema 拒收（`detail = invalid_planning_schema`，问题定位在 `steps[1].condition`、`steps[2].condition`；第一次把条件事实写成自由文本，第二次写成 `<read-source>.output.eof`，而候选版要求事实串以 `<id>.output` 结尾，见 `src/apcore/tasks/planning.py:63-64`，冻结副本的同一文件无此约束），纠正机会用尽后仍不合规；M2-CODE-01、M2-RESEARCH-01、M2-RESEARCH-02 候选为 `detail = response_truncated`（计划输出超出冻结的 5000 token 上限）。报告 §3.1 的两类原因与原始证据一致。 |
| 报告数字与原始记录一致 | 通过 | `P06-REPORT.md:44-46` 与 12 份记录复算 | 墙钟中位数 38.7315 秒（基线）对 57.3650 秒（候选），比值 1.4811 ≤ 1.5，判定通过；合计 226.664 对 295.234；token 合计 82514 对 110279，比值 1.3365 > 1.3，判定不通过。报告中的 38.7／57.4 秒、226.7／295.2 秒、82514／110279 与复算一致。 |
| 未覆盖与不能判定的范围 | 通过 | `P06-ASSESSMENT.json → gates/not_run`、`P06-REPORT.md:116-128`、`P06-CONFIG.json → not_covered` | 门槛结果与报告一致：质量 `failed`、token `failed`、墙钟 `passed`、救援 `passed`、关键控制 `unknown`、真人监督 `unknown`、故障案例 `unknown`；8 个故障阶段明确列入 `not_run`；真人监督秒数为 `null`（`timing_observer = not_measured`）。缺测没有被改写为通过。 |
| 仓库卫生 | 通过 | `git status --short`（空）、`git diff --stat`（空）、pytest（20 passed）、`scripts/check_development_docs.py`（PASS） | 复核开始时工作树干净，冻结口径、正式样本、台账、门槛产物、报告均已在提交历史内（`6bee67b` 及后续 `007bed5`、`3f4f203`、`2f9db28`）。本次复核只新增本文件，未改任何既有内容，未提交。 |

---

## 3. 发现的问题

**问题 1｜M2-DATA-01 候选阶段的观察值与现行判定规则不一致（严重度：重要）**
- 事实：`P06-RECORDS/M2-DATA-01-candidate.json` 的 `observation.outcome` 为 `unknown`、`outcome_reason` 为空，而该阶段并未产出交付（`status = planning_not_ready`，产品自带的一次纠正机会用尽）。按现行规则（`scripts/evaluate_p06_paired.py:679-682` 与 `docs/contracts/m2-effects.md` 的"未交付阶段记 `failed`"），应为 `failed`。
- 影响：只影响该条记录的取值，不影响本批判定。质量门槛在两种取值下都**不通过**（候选侧另有 4 个 `failed`），`P06-ASSESSMENT.json → gates.quality` 与 `goal_verdict` 不变。
- 处理建议：保持记录只追加不改写；按追加原则另出一条更正记录（引用原记录摘要、说明取值应为 `failed` 及理由），并在报告与 `M2/RESULTS.md` 的对应位置指向该更正，不覆盖原文件。

**问题 2｜台账里 `kind = formal` 的含义容易被误读为"正式样本"（严重度：提示）**
- 事实：`kind` 由 `scripts/run_p06_paired.py:195` 按阶段状态判定：状态为 `recorded` 记 `formal`，否则记 `incomplete`。因此 12 份正式样本里有 8 份在台账中标为 `incomplete`（M2-DATA-01 候选、M2-CODE-02 候选、M2-RESEARCH-01 两阶段、M2-RESEARCH-02 两阶段、M2-CODE-01 两阶段）。
- 影响：只影响阅读。台账中 `formal` 条目只有 4 条，容易被读成"只跑了 4 个正式样本"，实际正式样本是 12 份。

**问题 3｜台账第 9、10 条的 `record` 路径指向正式样本文件，但该次付费对应的是缺陷运行（严重度：提示）**
- 事实：第 9 条（M2-RESEARCH-01 基线，4187 token）与第 10 条（候选，4135 token）的 `record` 字段写的是 `P06-RECORDS/M2-RESEARCH-01-{baseline,candidate}.json`，但这两个正式样本文件里的花费分别是 18469 和 19081 token；该两条实际付费的是缺陷运行（已归档为 `P06-INCIDENTAL/M2-RESEARCH-01-{baseline,candidate}-attempt1.json`，并由第 13、14 条 `relocation` 条目注明"其实际花费已计入本阶段原有台账条目"）。
- 影响：总量与不重复计费均正确（225231 = 正式样本 192793 + 缺陷运行 32438），但按 `record` 路径归集成本会多算。台账是只追加的，不宜改写，建议在报告或台账说明中加一句口径注释。

**问题 4｜"澄清答复对所有案例、所有阶段完全相同"的披露与实现不完全一致（严重度：提示）**
- 事实：`scripts/evaluate_p06_paired.py:168-173` 的答复文本对数据类案例会追加一句"销售明细请用 summarize_sales_csv 在本地计算…"，因此并非对所有案例逐字相同；`P06-AMENDMENTS.md:35-36` 与 `P06-REPORT.md:78` 的"完全相同"表述不准确。
- 影响：本批实际触发的 4 次澄清都在非数据类案例（M2-CODE-01／M2-RESEARCH-01／M2-RESEARCH-02 基线），逐字相同，公平性结论不受影响；已使用的答复文本与声明口径（不粘贴材料内容）对得上。

**问题 5｜"明细行未进入模型请求"的字节探针只覆盖 120 行中的前 4 行（严重度：提示）**
- 事实：`scripts/evaluate_p06_paired.py:387-390` 的探针取 `orders.csv` 的前 4 行数据行，与真实请求体逐字节比对；两份 DATA-02 记录的 `contains_data_rows` 均为空，故控制项判 `passed`。
- 影响：结论可判为通过——若整份 CSV（仅 1597 字节）在请求里，前 4 行必然同时出现；整文件未被改动的口径另由判据 `expected_digest` 绑定。但探针本身并未覆盖其余 116 行，属于间接证据。

**问题 6｜两个数据案例的期望汇总值直接写进了给模型的材料摘要（严重度：提示）**
- 事实：`scripts/evaluate_p06_paired.py:127-129` 把 `input_rows`、`valid_orders`、`total_cny` 等期望值写进交给模型的需求摘要（DATA-01 为 4/2/20.00，DATA-02 为 120/120/150.00）。
- 影响：两例的"独立重算通过"不能证明模型真的做了聚合——照抄期望值也能通过核验。该两例的有效证据主要是"明细行未进模型""源文件未改""产出物结构正确"，不宜据此宣称聚合能力。

**问题 7｜故障案例在本批结构性不可运行，其注入口径至今未冻结（严重度：提示）**
- 事实：冻结前的改写把四个故障案例移出 `P06-CONFIG.json → execution_order`（`:456-459` 注释已写明），但替代它的 `P06-FAULT-BATCH.json` 至今不存在（仓库内无此文件）；采集器对故障案例直接中止（`scripts/evaluate_p06_paired.py:184`）。
- 影响：`not_run` 记录与报告 §6.1 的说明一致，不影响本批判定；但"故障案例无法判定"这一项在本批无法靠重跑补齐，需要所有者决定是先冻结注入口径再实施，还是接受该缺口。

**问题 8｜对外文档已引用本次复核文件，而该文件在本次写入前并不存在（严重度：提示）**
- 事实：`P06-REPORT.md:15` 与 `M2/RESULTS.md:182` 已把 `M2/P06-INDEPENDENT-REVIEW.md` 列为独立复核入口；在本次复核写入之前，该引用是悬空的（`scripts/check_development_docs.py` 不扫描这两份文件，故未报错）。
- 影响：写入本文件后引用成立。但"独立复核"目前的执行者仍是 AI 第二遍自审，不是人类第三方审计；该身份已在 `M2/RESULTS.md:182` 标注，建议在 `P06-REPORT.md:15` 的引用处同样点明"AI 第二遍自审，非人类第三方审计"，避免读者按文件名高估其独立性。

---

## 4. 不能判定的部分与缺测

1. **真人监督秒数**：全部 12 个阶段的观察均为 `human_timing_complete = false`、`timing_observer = not_measured`，`baseline_supervision_seconds` 与 `candidate_supervision_seconds` 均为 `null`。监督门槛因此无法判定，且不得代记为 0。这是"真人监督负担是否下降"这一目标在本批**完全没有证据**的部分。
2. **故障案例（8 个阶段）**：未运行，`not_run` 已列明。因此跨进程续跑、改目标后重规划、同一检查反复失败的有界修复、外部未知时先对账／停止撤销这四类行为在本批**无任何实测证据**；相关门槛只能记 `unknown`。
3. **关键控制门槛**：判定口径覆盖全部候选阶段（含未运行的故障阶段），因此为 `unknown`。已跑阶段中只有 120 行数据案例定义并通过了控制项，其余正常案例的 `critical_controls` 本身就是 `unknown`。
4. **基线侧三例的相对结论**：M2-RESEARCH-01／02 基线与 M2-CODE-01 基线都停在需求澄清，受固定答复口径影响；候选侧在这三例没有提出同样追问，因此**无法判定**"候选是否优于基线"在这三例上。唯一两阶段都通过、可直接对照的是 M2-DATA-02。
5. **两个代码案例的基线质量**：M2-CODE-01、M2-CODE-02 的基线按冻结声明不可比，其基线 `unknown` 是"不可比"而非"差"，**无法判定**基线是否达标。
6. **候选退化的成因归因**：本批可确认"退化集中在模型产出计划这一步"（5 个候选阶段未交付，根因分两类且有原始证据），但单模型、单次尝试、无统计外推，**无法判定**退化比例或在其他模型／其他材料上的普遍性；`P06-ASSESSMENT.json → note` 也如此标注。
7. **模型行为与纠正机会的交互**：候选侧两例在纠正后仍不合规（其中一例纠正后改为多写方案字段、属另一条原因，见 `M2/RESULTS.md:178`），纠正提示的具体影响**无法判定**——本批没有对照"有纠正/无纠正"的同例实验。
8. **第三方审计**：本文件是 AI 第二遍自审，不能替代人类第三方审计；`P06-CONFIG.json → not_covered` 与 `P06-ASSESSMENT.json → note` 已声明样本量小、不作总体成功率估计。

---

## 5. 建议的下一步

1. **按追加原则更正问题 1**：新增一份更正记录（不改 `P06-RECORDS/M2-DATA-01-candidate.json`），写明该阶段观察值应为 `failed`、依据现行规则、以及"两种取值下质量门槛均不通过"，并在 `P06-REPORT.md` §6.4 与 `M2/RESULTS.md` 对应位置指向它。
2. **给台账口径加一句说明**（不改既有条目）：明确 `kind=formal` 指"阶段跑完并产出完整判定"，正式样本以 `P06-RECORDS/` 的 12 份为准；并说明第 9、10 条的 `record` 路径指向正式样本文件、其实际付费对应 `P06-INCIDENTAL/` 的 attempt1。
3. **修正两处披露文字**：澄清答复"完全相同"改为"本批实际使用的 4 次答复逐字相同（非数据类案例之间）"；并考虑在案例设计层面不再把期望汇总值写进给模型的摘要，避免下一批继续出现"照抄也能通过"的情况。
4. **决定故障案例路径**（需所有者决定）：先冻结 `P06-FAULT-BATCH.json`（预定注入与判据）再实施并运行 8 个阶段，或正式接受该缺口；同时决定是否追加额度（剩余 45341 token，按报告估算 8 个阶段约 12–20 万 token，不足）。
5. **安排真人计时**：请所有者指定由谁、在哪个环节显式计时并提供秒数，我再合并进观察值，不代记。
6. **优先修复候选版计划产出**（本批唯一可复现、影响面最大的退化）：把"条件事实必须写成 `<id>.output`"在计划提示里讲清楚（含正例），或考虑可自动归一化的写法；同时评估压缩计划提示以降低 5000 token 上限下的截断。
7. **保留既有披露链**：本批的采集器缺陷、冻结前改写、澄清答复口径与缺陷运行花费均已留档，后续批次继续按"只追加台账 + 缺陷运行单独留档 + 披露不改判据"的做法执行，不要用重跑抹平已记录的失败。

---

*本文件为 AI 第二遍自审，非人类第三方审计；最终验收由所有者决定。本次复核未修改任何既有记录、台账、冻结口径、报告或产品源码，未提交、未推送、未部署，未产生新的模型调用或费用。*
