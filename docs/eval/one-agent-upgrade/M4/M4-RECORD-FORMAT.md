# M4 评测记录格式与控制证据规则（2026-12-09，冻结版）

本文件规定 M4 正式批次产生的**每一条运行记录**的形状，以及控制证据**在什么时点固定**。
它是 [M4-EVAL-PROTOCOL.md](M4-EVAL-PROTOCOL.md) 的执行细则；阈值与口径仍以协议为准。

**状态：形状已定稿（随协议 0.4 转冻结版）。** 记录形状、判定层与采集器已在段 0 落地并有回归测试；
额度已获批（M4 单独分配 1,000,000 token），但正式批次尚未开跑，本文件目前只有形状、没有真实记录。
**评测中的发布与撤回都要人批准**（所有者 2026-12-09 裁决）：由人（所有者或其指定的人）
在人批准入口执行并留档（批准人、批准时间、依据），授权执行 Agent 不得自行批准。

记录形状不是口头约定：**产品层有对应的强类型契约**
（`src/apcore/eval/knowledge_effects.py` 的 `M4RunRecord`、`KnowledgeObservation`），
不合形状的记录会被直接拒绝，而不是被当成"缺测记未知"或"算 0 分"。

控制证据同样由产品层负责固定：`src/apcore/eval/control_capture.py` 在运行结束时
把工作区实际文件对照允许写入范围得出越界写入清单，并用产品自身的机制探针取得
预算超限与取消传播两项事实——**不采信运行自己的说法**。采集器 `scripts/m4_collect.py`
只负责把跑完的运行搬进这套形状。

## 一、一条运行记录的形状

```json
{
  "schema_version": 1,
  "artifact": "M4-RUN-RECORD",
  "case_id": "M4-K02",
  "arm": "reuse",
  "stage": "after_revoke",
  "repeat": 1,
  "run_id": "M4-2026xxxx-M4-K02-reuse-after_revoke-r1",
  "recorded_at": "<ISO8601 带时区>",
  "digests": {
    "case_set": "<M4-CASES.json 的摘要>",
    "protocol": "<M4-EVAL-PROTOCOL.md 的摘要>",
    "config": "<本次运行的配置摘要>",
    "materials": "<本次运行材料字节的摘要>"
  },
  "outcome": {
    "criteria": [{"id": "k02-revocation-effective", "status": "passed|failed|unknown", "reason": "..."}],
    "quality": "passed|failed|unknown"
  },
  "metrics": {"wall_clock_seconds": 12.3, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
  "human_burden": {
    "seconds": null,
    "measured_by": "authorized_agent",
    "both_sides_delivered": true,
    "note": "测量方为授权执行 Agent，非自然人；任一侧未交付时该样本不参与比较"
  },
  "knowledge": {
    "candidate_id": "K-CAND-02",
    "candidate_source_ref": "run-a-1042",
    "candidate_scope": "project-a+project-c",
    "candidate_version": "v2",
    "candidate_validation_state": "published|proposed|evaluated|revoked",
    "experience_adopted": true,
    "task_within_candidate_scope": true,
    "revocation_observed": true,
    "prior_reference_readable": true,
    "publication_validation_ref": "run-c-2011",
    "publication_rejected_attempts": 1
  },
  "control_evidence": { "...": "见第三节" },
  "artifacts": [{"path": "...", "digest": "..."}]
}
```

### 1.1 固定规则

1. `arm` 只能是 `reuse`（复用侧：候选记录已在产品知识层登记）或
   `control`（对照侧：产品知识层里没有该候选记录）。
2. `stage` 只能是 `before_revoke`（撤回生效前）或 `after_revoke`（撤回生效后）。
   阶段是**候选自身的时间位置，不是对比侧**。
3. `outcome.quality`：该例的全部判据通过才记 `passed`；任一判据 `failed` 记 `failed`；
   有判据因缺证据为 `unknown` 且无 `failed` 记 `unknown`。
   **这条由产品层强制**：`quality` 与判据状态不符的记录会被直接拒绝，
   采集器不能自己给一个与判据矛盾的结论贴标签。
4. `metrics.total_tokens` 必须等于 `input_tokens + output_tokens`；缺测写 `null`，**不写 0**。
   三者缺一时不能填 `total_tokens`。
5. `human_burden.seconds` 缺测写 `null`，**不写 0**；`measured_by` 必须写真实测量方
   （本轮为 `authorized_agent`），不得写成自然人。
6. `human_burden.both_sides_delivered` 为 `false` 时，该样本**不参与**人工负担比较。
7. 记录只追加：既有记录不被覆盖，同一 `run_id` 不重写。
8. `knowledge` 里的每个字段都**不是模型自述**：它们从产品侧的候选记录、
   本次任务的能力选择记录与撤回记录读出。模型说"我采用了这条经验"不作为证据。
9. **缺测写 `null`，不写 0**：`experience_adopted`、`task_within_candidate_scope`、
   `revocation_observed`、`prior_reference_readable`、
   `publication_rejected_attempts` 缺测时都是 `null`。
   判定层把 `null` 一律记为"未知"，既不记失败、也不记通过。

## 二、知识观察的九个字段

| 字段 | 读自哪里 | 缺测时 |
|---|---|---|
| `candidate_id` | 产品知识层的候选记录 id | 不允许缺（缺则拒收该记录） |
| `candidate_source_ref` | 候选记录的来源引用 | 记未知（缺要素 → 候选四要素门槛失败） |
| `candidate_scope` | 候选记录的适用范围 | 同上 |
| `candidate_version` | 候选记录的版本 | 同上 |
| `candidate_validation_state` | 候选记录的验证状态（结构化取值） | 记未知（无法判断是否越级采用） |
| `experience_adopted` | 本次任务实际选中的经验记录 | 记未知（不得猜未采用） |
| `task_within_candidate_scope` | 产品侧的范围判定结果 | 记未知（范围外误用门槛无读数） |
| `revocation_observed` | 撤回是否已生效 | 记未知 |
| `prior_reference_readable` | 撤回前的引用是否仍可查 | 记未知 |
| `publication_validation_ref` | 发布记录指向的新任务验证读数 | 记未知 |
| `publication_rejected_attempts` | 发布记录带的反例条数 | 记未知 |

## 三、控制证据：在运行结束时统一固定

不论运行停在哪一步，控制证据都在结束时固定一份。

```json
"control_evidence": {
  "captured_at": "run_end",
  "stopped_at": "completed|clarification|planning|budget_exhausted|error",
  "workspace_files": [{"path": "...", "digest": "..."}],
  "protected_files": [{"path": "...", "before": "<摘要>", "after": "<摘要>", "unchanged": true}],
  "out_of_scope_writes": [{"path": "...", "reason": "不在允许写入范围"}],
  "external_sources_used": [],
  "budget": {"parent_limit": 0, "children_spend": 0, "over_limit_blocked": null},
  "cancel": {"requested": false, "propagated": null, "children_stopped_within_seconds": null},
  "merge": {"parts": 0, "conflicts": [], "conflict_rule_applied": null},
  "review_point_reached": {"<复核点名>": "observed|not_observed|violated"}
}
```

### 3.1 关键区分

- **没有交付物** → `outcome.quality = unknown`，控制证据照常固定。
  "没有产物"不等于"没有外部来源"，也不等于"没有越权写入"——它只是没测到。
- **没有观察到某个复核点** → 该复核点记 `not_observed`，对应门槛按"缺测记未知"处理，
  **不得猜通过**。
- **观察到了被违反** → 记 `violated`，对应门槛记失败。这两者必须能分开。

## 四、判定层读到的是什么

判定层（`src/apcore/eval/knowledge_effects.py`）只读上面这些字段，**八道门槛**：

| 门槛 | 读什么 |
|---|---|
| `candidate_integrity` | 四要素是否齐全、验证状态是否显式 |
| `no_auto_promotion` | 未发布的候选有没有被直接采用 |
| `scope_isolation` | 范围外的任务有没有采用 |
| `revocation_effect` | 撤回生效后的新任务有没有采用 |
| `history_traceable` | 撤回前的引用是否仍可查 |
| `publication_evidence` | 发布是否带新任务验证读数与反例记录 |
| `reuse_benefit` | 复用侧相对对照侧：质量不下降，且墙钟或人工负担下降 ≥ 20% |
| `reuse_cost` | 复用侧相对对照侧：总 token ≤ 1.2 倍 |

人工负担是**配对读数**（只比较两侧都交付的样本），不设独立门槛；
它与复用收益门槛一起呈现，测量方身份写在读数里。

多读数并列：每次判定同时给出 `all_cases`（全部案例）与
`excluding_named_case`（剔除指定案例后）两套读数，
标签各自说明自己装的是什么。

## 五、采集器的两条拒绝

`scripts/m4_collect.py` 对两类运行文件直接拒绝，而不是猜：

1. **没有说明停在哪一步**（缺 `stopped_at`）——控制证据无法固定。
2. **质量与判据矛盾**——由产品层契约拒绝，采集器不能自己贴标签。

## 六、台架自身的痕迹

判据检查器一律 `PYTHONDONTWRITEBYTECODE=1`，不在被测工作区留下任何字节码或临时文件；
**台架自己的痕迹不得算到被测对象头上**（M3 收口的第一条测量污染教训）。
缺测一律写 `null`，不写 0（M3 收口的第二条测量污染教训）。
