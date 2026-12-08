# M2 需求与验收项覆盖表（2026-12-08）

需求与验收项定义见 [One Agent 优化验收契约](../../../plans/2026-11-30-One-Agent优化验收契约.md)，
契约与子系统版本见 [DEVELOPMENT.md](../../../../DEVELOPMENT.md)。

口径说明：
- "工程验证"指契约测试与行为测试的结果；**工程通过不等于目标级达成**。
- "目标级效果"指冻结目标效果评测的判定（[评测契约](../../../contracts/m2-effects.md)）；
  第二轮正常案例尚未派发，因此目标级效果多为"未完成／未知"。
- 本阶段范围之外的验收项列为"不在 M2 范围"，留待后续里程碑，不计通过也不冒充缺失实现。

## 一、M2 范围内的验收项

| 需求 | 验收项 | 契约 | 实现位置 | 测试／复现入口 | 证据 | 工程验证 | 目标级效果 |
|---|---|---|---|---|---|---|---|
| R02、R04 | AC-D01 停止原因不变成完成证明 | automatic-verification.md | `src/apcore/verification/automatic.py`、`tasks/runstate.py` | tests/test_automatic_verification.py、tests/test_run_status.py | 故障案例四记录（状态如实） | 通过 | 未完成（正常案例未派发） |
| R02、R06 | AC-D02 模型自称成功不授予通过 | automatic-verification.md、semantic-review.md | `src/apcore/verification/automatic.py`、`verification/review_jobs.py` | tests/test_review_automation.py、tests/test_semantic_review_delivery.py | 第一轮记录：候选版多例因未产出而记失败，未被模型自报覆盖 | 通过 | 未完成 |
| R01、R02 | AC-D03 旧验收不覆盖新工作 | task-facts.md | `src/apcore/tasks/store.py`、`tasks/models.py` | tests/test_task_facts.py、tests/test_task_store.py | 故障案例二记录（旧修订结论未覆盖新修订） | 通过 | 未完成 |
| R02、R10 | AC-D04 接受不确定结果不篡改事实 | delivery.md | `src/apcore/verification/delivery.py` | tests/test_delivery.py | — | 通过 | 未完成 |
| R01、R02、R06 | AC-D05 产物变更使相关验证失效 | verification-requirements.md | `src/apcore/verification/evidence.py`、`verification/material` 相关 | tests/test_verification_requirements.py、tests/test_verification_material_refresh.py | 故障案例二记录 | 通过 | 未完成 |
| R06 | AC-V01 验证器能发现已知错误 | artifact-checks.md | `src/apcore/criteria.py`、`verification/artifacts.py`、`verification/sales_summary.py` | tests/test_artifact_checks.py、tests/test_sales_csv.py | 第一轮数据案例旧版通过、新版未产出的对照事实 | 通过 | 未完成 |
| R02、R06 | AC-V02 自检错误不默认放行 | automatic-verification.md | `src/apcore/verification/automation.py` | tests/test_control_failure.py、tests/test_review_automation.py | — | 通过 | 未完成 |
| R03 | AC-A01 权限在实际动作入口生效 | agent-execution.md | `src/apcore/preauth.py`、`tool_gate.py`、`execution/tools.py` | tests/test_preauth.py、tests/test_tool_execution.py | 故障案例四（撤销后无新派发） | 通过 | 未完成 |
| R01、R03 | AC-A02 批准只覆盖批准的内容 | agent-execution.md | `src/apcore/grants.py`、`execution/conditional_writes.py` | tests/test_approval_execution.py、tests/test_conditional_writes.py | 故障案例二（受影响工作重做、仍有效成果复用） | 通过 | 未完成 |
| R03、R08 | AC-A03 委派与不可信内容不能扩大权限 | agent-execution.md、intake.md | `src/apcore/execution/tools.py`、`tasks/intake.py` | tests/test_intake.py、tests/test_tool_execution.py | — | 通过 | 未完成 |
| R04 | AC-C01 停止覆盖后续派发 | run-control.md | `src/apcore/tasks/supervision.py`、`cancel.py` | tests/test_supervision.py、tests/test_run_status.py | 故障案例四（停止后无新派发） | 通过 | 未完成 |
| R04 | AC-C02 预算覆盖任务全程 | task-budget.md | `src/apcore/budget.py`、`tasks/ownership.py` | tests/test_task_budget.py、tests/test_task_budget_reservations.py | 故障案例四（未知用量不按零放行、后续预留被拒） | 通过 | 未完成 |
| R01、R10 | AC-T01 澄清与自主查证分级 | intake.md、intake-sessions.md | `src/apcore/tasks/intake.py`、`intake_lookup.py`、`intake_sessions.py` | tests/test_intake.py、tests/test_intake_lookup.py、tests/test_intake_lookup_guards.py | 第一轮记录：研究案例一澄清后仍缺草稿（失败事实） | 通过 | 未完成 |
| R01、R06 | AC-T02 中途变更定位影响 | change-impact.md | `src/apcore/tasks/change_impact.py` | tests/test_revision_impact.py | 故障案例二（新修订受影响范围） | 通过 | 未完成 |
| R01、R09 | AC-T03 任务事实隔离 | task-store.md、tenancy | `src/apcore/tasks/store.py`、`projects.py`、`tenancy.py` | tests/test_task_facts.py、tests/test_projects.py、tests/test_api_tenancy.py | — | 通过 | 未完成 |
| R05 | AC-R01 公共入口可跨进程恢复 | recovery.md | `src/apcore/tasks/continuation_resume.py`、`runstate.py` | tests/test_continuation_resume.py、tests/test_check_b12_crossprocess_resumption.py | 故障案例一（同一任务与运行身份、剩余工作完成） | 通过 | 部分达成（故障门槛受第三例未知影响） |
| R03、R05 | AC-R02 外部成功、回执丢失 | recovery.md | `src/apcore/tasks/repair.py`、`tasks/ownership.py` | tests/test_repair_inflight.py、tests/test_recovery.py | 故障案例四（回执不可用如实报出、未盲重发） | 通过 | 部分达成 |
| R04、R05 | AC-R03 重复请求与并发领取 | run-control.md | `src/apcore/tasks/ownership.py`、`filelock.py` | tests/test_continuation_ownership.py、tests/test_run_leases.py | 故障案例一（已完成写动作未被重复执行） | 通过 | 部分达成 |
| R03、R05 | AC-R04 记录更新窗口与补偿 | planning-proposal-recovery.md、proposal-diagnostics.md | `src/apcore/tasks/proposal_diagnostics.py`、`proposal_runtime.py` | tests/test_proposal_diagnostics.py、tests/test_planning_proposal_recovery.py | 第一轮事实：候选版计划准入拒绝原因可读 | 通过 | 未完成 |
| R05、R07 | AC-M01 旧状态兼容与回退 | task-store.md | `src/apcore/tasks/store.py`、`execution/legacy.py` | tests/test_task_store.py、tests/test_legacy_executor.py | — | 通过 | 不适用（工程项） |
| R04、R06 | AC-L01 修复具有进展和边界 | repair-cycles.md、repair-planning.md、supervision.md | `src/apcore/tasks/repair.py`、`supervision.py`、`proposal_attempts.py` | tests/test_repair_cycles.py、tests/test_repair_planning.py、tests/test_supervision.py、tests/test_planning_jobs.py | 故障案例三：失败证据保留、不换键不清零通过；累计与上限两点未被观察到 | 通过 | 部分达成（两点未知） |
| R01、R08 | AC-L02 计划依赖与条件决定实际执行 | planning.md、planning-context.md | `src/apcore/tasks/planning.py`、`planner.py`、`orchestrator.py` | tests/test_plan_conditions.py、tests/test_planning.py、tests/test_planning_condition_normalization.py、tests/test_orchestrator.py | 故障案例二（条件为真执行、为假跳过、未知不派发）；本轮修复了候选版计划产出退化 | 通过 | 未完成 |
| R06、R08 | AC-S01 回执必须被主任务消费 | agent-execution.md | `src/apcore/subagents/delegate.py`、`tasks/worker.py` | tests/test_subagents.py、tests/test_worker_delivery_path.py、tests/test_continuation_worker_ownership.py | — | 通过 | 未完成 |
| R09 | AC-P01 上下文保真 | planning-context.md | `src/apcore/tasks/planning_context.py`、`memory/assemble.py` | tests/test_planning_context.py、tests/test_context_reuse.py、tests/test_memory.py | 第一轮记录：材料外置与按需读取已生效 | 通过 | 未完成 |
| R11 | AC-E01 交付诚实且可重现 | m2-effects.md | `src/apcore/eval/delegation_effects.py`、采集器 scripts/evaluate_p06_paired.py | tests/test_delegation_effects.py | [P06-ASSESSMENT-R2.json](P06-ASSESSMENT-R2.json) | 通过（判定函数本身） | **未完成：门槛多为未知** |

## 二、不在 M2 范围（留待后续里程碑）

| 验收项 | 归属 | 说明 |
|---|---|---|
| AC-F02 能力注册与选择边界 | M3 | 能力目录深化与选择/回退规则 |
| AC-F01 官方执行器等价性与收益 | M3 | 与官方普通 Agent 的同口径对比 |
| AC-X01 MAEF 与既有控制不回归 | M3 | 官方机制迁移对比时一并验证 |
| AC-S02 并行资源冲突受控 | M3 | 并行调度与共享资源隔离 |
| AC-K01 错误经验能够撤回 | M4 | 知识与能力成长 |

## 三、结论

- M2 范围内的验收项**工程验证全部通过**；目标级效果**尚未达成**，判定集中在第二轮正常案例的十二次正式运行、
  真人监督计时与关键控制口径（见 [P06-DECISIONS-PENDING.md](P06-DECISIONS-PENDING.md)）。
- 本表不代替所有者的最终接受：人的接受独立记录，不由本表代填。
