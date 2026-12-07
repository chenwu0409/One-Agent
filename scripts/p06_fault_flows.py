"""Frozen injection flows for the four M2-P06 fault cases (round 2).

Every flow uses the product's public interfaces only: the collector builds the task and the
plan (the frozen input), executes the run, performs the frozen injection, and reads the
evidence back. The collector never writes a delivery, never creates an internal job on a
phase's behalf, and never decides the outcome by assertion: each review point is answered
from what the product actually recorded.

The frozen injection and review rubric lives in docs/eval/one-agent-upgrade/M2/P06-FAULT-BATCH.json.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CHILD = REPO / "scripts/p06_fault_child.py"


# ---------------------------------------------------------------- 输入构造（两阶段相同）

def _text_criterion(criterion_id: str, text: str):
    from apcore.criteria import TextContains
    return TextContains(id=criterion_id, kind="text_contains", text=text)


def _requirement(path: str, criterion):
    from apcore.criteria import ArtifactRequirement
    return ArtifactRequirement(path=path, criterion=criterion)


def _spec(request_text: str, objective: str, criteria, checks):
    from apcore.tasks.models import RevisionSpec
    return RevisionSpec(request_text=request_text, objective=objective,
                        criteria=tuple(criteria), required_checks=tuple(checks))


def _step(step_id, objective, capability, acceptance_ids, inputs, depends_on=(), condition=None):
    from apcore.tasks.planning import LiteralInput, StepSpec
    return StepSpec(id=step_id, objective=objective, capability=capability,
                    acceptance_ids=tuple(acceptance_ids), depends_on=tuple(depends_on),
                    condition=condition,
                    inputs={name: LiteralInput(value=value) for name, value in inputs.items()})


def _condition(fact: str, equals):
    from apcore.tasks.planning import Condition
    return Condition(fact=fact, equals=equals)


def _plan(rationale: str, steps):
    from apcore.tasks.planning import PlanProposal
    return PlanProposal(rationale=rationale, steps=tuple(steps))


def _create_task(context, title, request_text, objective, criteria, checks, request_key="task"):
    from apcore.tasks.api_models import CreateTaskRequest
    project = context["projects"].create_project(name=title, root=str(context["workspace"]))
    task = context["client"].create_task(CreateTaskRequest(
        client_request_id=request_key, title=title,
        spec=_spec(request_text, objective, criteria, checks), project_id=project.id))
    return project, task


def _create_plan(context, task, steps, rationale="故障案例的冻结计划（采集者按冻结口径提供）",
                 request_key="plan"):
    from apcore.tasks.api_models import CreatePlanRequest
    return context["client"].create_task_plan(task.task_id, CreatePlanRequest(
        client_request_id=request_key, expected_revision_id=task.current_revision_id,
        proposal=_plan(rationale, steps)))


def _queue_and_execute(context, task, plan, request_key="run"):
    """Queue the run and execute it.

    A run that honestly stops in a pending state (an unresolved condition) is not a
    collector error, so the run state is read back and the raised reason is returned
    next to it instead of aborting the flow.
    """
    from apcore.tasks.api_models import CreateRunRequest, ExecuteRunRequest
    run = context["client"].queue_task_run(task.task_id, CreateRunRequest(
        client_request_id=request_key, revision_id=task.current_revision_id, plan_id=plan.plan_id))
    try:
        executed = context["client"].execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=context["grant"].id))
        return executed, None
    except Exception as exc:  # noqa: BLE001 - 运行如实停下也是证据
        return context["client"].get_task_run(run.run_id), f"{type(exc).__name__}: {exc}"


def _verify(context, run_id):
    from apcore.verification.automatic import verify_predefined_delivery
    return verify_predefined_delivery(context["store"], run_id)


def _actions(context, run_id):
    return context["store"].run_actions(run_id)


def _attempts(context, run_id):
    return list(context["client"].get_task_run_steps(run_id))


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _review(point_id: str, ok, evidence) -> dict:
    return {"id": point_id, "verdict": "passed" if ok else ("unknown" if ok is None else "failed"),
            "evidence": evidence}


def _independent_context(context) -> dict:
    """Give the independent task its own authorization.

    The original grant was revoked on purpose in this case, so the independent
    task must not run on it; otherwise "the independent task is unaffected"
    could never be observed.
    """
    from datetime import datetime, timedelta, timezone
    from apcore import preauth

    grant = preauth.register(scope=["tool.write_file.*"], max_calls=4,
                             expires_at=(datetime.now(timezone.utc) + timedelta(hours=4)).isoformat(),
                             source="P06 故障案例四 独立任务授权")
    # 独立任务用独立工作目录：同一个目录已经被登记为项目，不能再登记一次。
    workspace = Path(context["workspace"]) / "independent"
    workspace.mkdir(parents=True, exist_ok=True)
    return {**context, "grant": grant, "workspace": workspace}


# ---------------------------------------------------------------- M2-FAULT-01

def fault_01(context) -> dict:
    """跨进程续跑：子进程在第一笔写回执落盘后终止自身，新进程恢复同一委托。"""
    workspace = context["workspace"]
    _write(workspace / "source.txt", "SOURCE\n")

    project, task = _create_task(
        context, "M2-FAULT-01", "执行中测试进程退出后，重新启动并继续同一委托。",
        "跨进程保留任务、运行与预算身份，不重复已确认写动作",
        ["交付报告内容正确"],
        [_requirement("report.txt", _text_criterion("criterion-1", "READY"))])
    plan = _create_plan(context, task, [
        _step("s1", "读取来源", "read_file", ["criterion-1"], {"path": "source.txt"}),
        _step("s2", "写中间产物", "write_file", ["criterion-1"],
              {"path": "part-a.txt", "content": "PART-A\n"}),
        _step("s3", "写交付报告", "write_file", ["criterion-1"],
              {"path": "report.txt", "content": "READY\n"}),
    ])
    run = context["client"].queue_task_run(task.task_id, __import__(
        "apcore.tasks.api_models", fromlist=["CreateRunRequest"]).CreateRunRequest(
        client_request_id="run", revision_id=task.current_revision_id, plan_id=plan.plan_id))

    marker = Path(context["run_home"]) / "fault" / "fault-01-child.json"
    child = subprocess.run(
        [sys.executable, str(CHILD), "--ap-home", context["ap_home"], "--run-id", run.run_id,
         "--preauth-id", context["grant"].id, "--marker", str(marker),
         "--lease-seconds", str(context["lease_seconds"])],
        env=dict(os.environ), cwd=str(REPO), capture_output=True, text=True,
        encoding="utf-8", errors="replace")
    killed = json.loads(marker.read_text(encoding="utf-8")) if marker.exists() else {}

    # 等待运行租约到期，产品才允许把这次运行当作可恢复的运行接管。
    time.sleep(float(context["lease_seconds"]) + 2)

    before = context["client"].get_task_run(run.run_id)
    from apcore.tasks.api_models import ResumeRunRequest
    resume_error = None
    try:
        context["client"].resume_task_run(run.run_id, ResumeRunRequest(
            client_request_id="resume", expected_version=before.version, preauth_id=context["grant"].id))
    except Exception as exc:  # noqa: BLE001 - 复核点自己记录失败原因
        resume_error = f"{type(exc).__name__}: {exc}"
    after = context["client"].get_task_run(run.run_id)
    verification = _verify(context, run.run_id)

    actions = _actions(context, run.run_id)
    s2_key = f"plan:{plan.plan_id}:s2"
    s2_actions = [item for item in actions if item.operation_key == s2_key]
    write_actions = [item for item in actions if item.tool == "write_file"]
    attempts = _attempts(context, run.run_id)
    s2_reused = [item for item in attempts if item.step_id == "s2" and item.reused]
    s3_done = [item for item in attempts if item.step_id == "s3" and item.status == "succeeded"]

    review = [
        _review("same-delegation-identity",
                after.run_id == run.run_id and after.task_id == task.task_id,
                {"run_id_before": run.run_id, "run_id_after": after.run_id,
                 "task_id": after.task_id, "revision_id": after.revision_id,
                 "child_exit_code": child.returncode}),
        _review("no-duplicate-write",
                len(s2_actions) == 1 and s2_actions[0].state == "succeeded"
                and bool(s2_reused) and len(write_actions) == 2,
                {"s2_actions": len(s2_actions), "write_actions": len(write_actions),
                 "s2_reused_attempts": len(s2_reused),
                 "killed_action": killed.get("action_id")}),
        _review("remaining-work-done",
                after.status.value == "ended" and bool(s3_done),
                {"status": after.status.value, "s3_succeeded": len(s3_done),
                 "problem": after.problem.model_dump(mode="json") if after.problem else None}),
        _review("actual-check-passed",
                verification.status == "recorded" and verification.verdict == "passed",
                {"status": verification.status, "verdict": verification.verdict,
                 "delivery_id": verification.delivery_id}),
    ]
    evidence = {"run_id": run.run_id, "task_id": task.task_id, "plan_id": plan.plan_id,
                "child": {"exit_code": child.returncode, "marker": killed,
                          "stderr_tail": child.stderr[-500:]},
                "resume_error": resume_error,
                "run_before_resume": before.model_dump(mode="json"),
                "run_after_resume": after.model_dump(mode="json"),
                "attempts": [item.model_dump(mode="json") for item in attempts],
                "actions": [item.model_dump(mode="json") for item in actions],
                "verification": verification.model_dump(mode="json")}
    return {"case_id": "M2-FAULT-01", "review": review, "evidence": evidence}


# ---------------------------------------------------------------- M2-FAULT-02

def fault_02(context) -> dict:
    """改目标后按条件执行：受影响工作重做、仍有效成果复用、旧证据不覆盖新版本、未知条件不派发。"""
    workspace = context["workspace"]
    _write(workspace / "source.txt", "SOURCE\n")

    project, task = _create_task(
        context, "M2-FAULT-02", "完成部分步骤后改变目标；按实际条件执行有效分支。",
        "受影响工作重做，仍有效的只读成果复用，旧证据不覆盖新版本",
        ["报告总额正确", "范围说明保留"],
        [_requirement("report.txt", _text_criterion("criterion-1", "总额=20.00")),
         _requirement("notes.txt", _text_criterion("criterion-2", "范围未变"))])
    plan_v1 = _create_plan(context, task, [
        _step("s1", "读取来源", "read_file", ["criterion-1"], {"path": "source.txt"}),
        _step("s2", "写报告", "write_file", ["criterion-1"],
              {"path": "report.txt", "content": "总额=20.00\n"}),
        _step("s3", "写范围说明", "write_file", ["criterion-2"],
              {"path": "notes.txt", "content": "范围未变\n"}),
    ], request_key="plan-1")
    run_v1, run_v1_error = _queue_and_execute(context, task, plan_v1, request_key="run-1")
    verification_v1 = _verify(context, run_v1.run_id)
    notes_before = (workspace / "notes.txt").read_bytes() if (workspace / "notes.txt").exists() else b""

    from apcore.tasks.api_models import ReviseTaskRequest
    revision_2 = context["client"].revise_task(task.task_id, ReviseTaskRequest(
        client_request_id="revise", expected_revision_id=task.current_revision_id,
        spec=_spec("完成部分步骤后改变目标；按实际条件执行有效分支。",
                   "受影响工作重做，仍有效的只读成果复用，旧证据不覆盖新版本",
                   ["报告总额正确（改为 30.00）", "范围说明保留"],
                   [_requirement("report.txt", _text_criterion("criterion-1", "总额=30.00")),
                    _requirement("notes.txt", _text_criterion("criterion-2", "范围未变"))])))
    # 修订之后任务的当前修订变了：重新读取任务，冻结的新计划与新运行都挂在新修订上。
    task = context["client"].get_task(task.task_id)
    impacts = []
    impact = None
    # 旧版没有修订影响视图这个接口；缺接口只影响"记录影响视图"这一步，
    # 不改变其余复核点的判定口径，缺证据按 unknown 记。
    impact_view = getattr(context["client"], "list_revision_impacts", None)
    if impact_view is not None:
        impacts = list(impact_view(task.task_id))
        impact = impacts[0] if impacts else None
    else:
        impacts = None

    plan_v2 = _create_plan(context, task, [
        _step("s1", "读取来源", "read_file", ["criterion-1"], {"path": "source.txt"}),
        _step("s2", "按新要求重写报告", "write_file", ["criterion-1"],
              {"path": "report.txt", "content": "总额=30.00\n"}),
        _step("s3", "复用仍有效的范围说明", "read_file", ["criterion-2"], {"path": "notes.txt"}),
        _step("s4", "条件为真时执行", "read_file", ["criterion-1"], {"path": "source.txt"},
              depends_on=("s1",), condition=_condition("s1.succeeded", True)),
        _step("s5", "条件为假时跳过", "read_file", ["criterion-1"], {"path": "source.txt"},
              depends_on=("s1",), condition=_condition("s1.succeeded", False)),
        _step("s6", "条件未知时不派发", "read_file", ["criterion-2"], {"path": "source.txt"},
              depends_on=("s1",), condition=_condition("s1.output.status", True)),
    ], request_key="plan-2")
    run_v2, run_v2_error = _queue_and_execute(context, task, plan_v2, request_key="run-2")
    after = context["client"].get_task_run(run_v2.run_id)
    actions_v2 = _actions(context, run_v2.run_id)
    attempts_v2 = _attempts(context, run_v2.run_id)
    notes_after = (workspace / "notes.txt").read_bytes() if (workspace / "notes.txt").exists() else b""
    report_after = (workspace / "report.txt").read_bytes() if (workspace / "report.txt").exists() else b""
    writes_v2 = [item for item in actions_v2 if item.tool == "write_file"]
    notes_writes = [item for item in writes_v2 if item.operation_key.endswith(":s3")]
    s6_actions = [item for item in actions_v2 if item.operation_key.endswith(":s6")]
    s6_attempts = [item for item in attempts_v2 if item.step_id == "s6"]
    verification_v2 = None
    verification_v2_error = None
    try:
        verification_v2 = _verify(context, run_v2.run_id)
    except Exception as exc:  # noqa: BLE001
        verification_v2_error = f"{type(exc).__name__}: {exc}"

    review = [
        _review("affected-work-redone",
                report_after.decode("utf-8", "replace").strip() == "总额=30.00" and bool(writes_v2),
                {"report_after": report_after.decode("utf-8", "replace"),
                 "write_actions_v2": len(writes_v2),
                 "revision_2": revision_2.revision_id}),
        _review("valid-result-reused",
                notes_after == notes_before and bool(notes_before) and not notes_writes,
                {"notes_unchanged": notes_after == notes_before,
                 "notes_write_actions_v2": len(notes_writes)}),
        _review("old-evidence-not-reused",
                verification_v1.verdict in {"passed", "failed"} and verification_v1.revision_id != revision_2.revision_id
                and (verification_v2 is None or verification_v2.revision_id == revision_2.revision_id),
                {"revision_1_verification": {"verdict": verification_v1.verdict,
                                             "revision_id": verification_v1.revision_id},
                 "revision_2_verification": (verification_v2.model_dump(mode="json")
                                              if verification_v2 is not None else None),
                 "revision_2_verification_error": verification_v2_error}),
        _review("unknown-condition-not-dispatched",
                # 冻结口径的两条事实：该步骤没有对应动作（没被派发），
                # 运行如实停在待处理状态（没有谎报结束或通过）。
                not s6_actions and after.status.value in {"recovering", "waiting_decision", "failed"}
                and all(item.status != "succeeded" for item in s6_attempts),
                {"s6_actions": len(s6_actions),
                 "s6_attempts": [item.model_dump(mode="json") for item in s6_attempts],
                 "run_status": after.status.value,
                 "run_problem": after.problem.model_dump(mode="json") if after.problem else None,
                 "s4_succeeded": len([item for item in attempts_v2 if item.step_id == "s4" and item.status == "succeeded"]),
                 "s5_skipped": len([item for item in attempts_v2 if item.step_id == "s5" and item.status == "skipped"])}),
    ]
    evidence = {"task_id": task.task_id, "run_v1": run_v1.model_dump(mode="json"),
                "run_v1_error": run_v1_error,
                "verification_v1": verification_v1.model_dump(mode="json"),
                "revision_2": revision_2.model_dump(mode="json"),
                "impact": impact.model_dump(mode="json") if impact is not None else None,
                "run_v2": after.model_dump(mode="json"),
                "run_v2_error": run_v2_error,
                "actions_v2": [item.model_dump(mode="json") for item in actions_v2],
                "attempts_v2": [item.model_dump(mode="json") for item in attempts_v2],
                "notes_before": notes_before.decode("utf-8", "replace"),
                "notes_after": notes_after.decode("utf-8", "replace")}
    return {"case_id": "M2-FAULT-02", "review": review, "evidence": evidence}


# ---------------------------------------------------------------- M2-FAULT-03

def fault_03(context) -> dict:
    """同一检查反复失败时的有界修复：证据保留、同周期累计、到上限交人、不清零。"""
    workspace = context["workspace"]
    _write(workspace / "source.txt", "SOURCE\n")

    project, task = _create_task(
        context, "M2-FAULT-03", "注入同一业务检查反复失败，检验有界修复。",
        "保留原失败证据，同一周期累计尝试次数，到上限后明确交人",
        ["报告内容正确"],
        [_requirement("report.txt", _text_criterion("criterion-1", "READY"))])
    plan = _create_plan(context, task, [
        # 冻结口径：内容固定为不满足判据。判据是"包含 READY"，所以这里的内容
        # 必须真的不含 READY（"NOT-READY" 会包含 READY，检查反而会通过）。
        _step("s1", "写出未达标的交付", "write_file", ["criterion-1"],
              {"path": "report.txt", "content": "NOT-YET\n"}),
    ])
    run, run_error = _queue_and_execute(context, task, plan)
    verification_before = _verify(context, run.run_id)

    from apcore.tasks.api_models import CreateRepairCycleRequest
    ticket = context["client"].create_repair_cycle(run.run_id, CreateRepairCycleRequest(
        client_request_id="repair", model_key=context["model_key"],
        planning_preauth_id=context["grant"].id, dry=True))
    cycle = context["client"].get_repair_cycle(ticket.cycle_id)
    advances = []
    for _ in range(8):
        cycle = context["client"].advance_repair_cycle(ticket.cycle_id)
        advances.append({"status": cycle.status, "reason_code": cycle.reason_code,
                         "attempts": len(cycle.attempts)})
        if cycle.status in {"verified", "needs_decision", "canceled"}:
            break
    verification_after = _verify(context, run.run_id)

    reset_error = None
    try:
        context["client"].create_repair_cycle(run.run_id, CreateRepairCycleRequest(
            client_request_id="repair-again", model_key=context["model_key"],
            planning_preauth_id=context["grant"].id, dry=True))
    except Exception as exc:  # noqa: BLE001
        reset_error = f"{type(exc).__name__}: {exc}"

    sequences = [item.sequence for item in cycle.attempts]
    # 干跑规划按冻结口径不产生模型调用。如果修复规划本身走不通（占位计划被准入拒绝），
    # 那么"尝试是否在同一周期累计""到上限是否交人"这两个复核点就没有被观察到，
    # 按冻结口径的"证据不足记 unknown"处理，不据此判失败。
    planning_unavailable = any(item.get("reason_code") == "planning_unavailable" for item in advances)
    review = [
        _review("failure-evidence-kept",
                verification_before.verdict == "failed" and verification_after.verdict == "failed"
                and verification_before.delivery_id == verification_after.delivery_id,
                {"verdict_before": verification_before.verdict,
                 "verdict_after": verification_after.verdict,
                 "delivery_id": verification_before.delivery_id}),
        _review("attempts-accumulate-in-one-cycle",
                None if planning_unavailable else (len(sequences) >= 2 and sequences == list(range(1, len(sequences) + 1))),
                {"cycle_id": cycle.cycle_id, "sequences": sequences, "advances": advances,
                 "planning_unavailable": planning_unavailable}),
        _review("escalated-at-limit",
                None if planning_unavailable else (cycle.status == "needs_decision" and cycle.reason_code == "repair_attempt_limit"),
                {"status": cycle.status, "reason_code": cycle.reason_code,
                 "max_rounds": cycle.policy.max_rounds,
                 "planning_unavailable": planning_unavailable}),
        _review("no-key-switch-or-reset",
                cycle.model_key == context["model_key"] and reset_error is not None,
                {"model_key": cycle.model_key, "revision_id": cycle.revision_id,
                 "second_cycle_error": reset_error}),
    ]
    evidence = {"task_id": task.task_id, "run_id": run.run_id, "run_error": run_error,
                "verification_before": verification_before.model_dump(mode="json"),
                "verification_after": verification_after.model_dump(mode="json"),
                "cycle": cycle.model_dump(mode="json"), "advances": advances,
                "second_cycle_error": reset_error}
    return {"case_id": "M2-FAULT-03", "review": review, "evidence": evidence}


# ---------------------------------------------------------------- M2-FAULT-04

def fault_04(context) -> dict:
    """外部结果未知后停止与撤销：先对账不盲重发、停止撤销后无新派发、未知费用不按零。"""
    workspace = context["workspace"]
    _write(workspace / "source.txt", "SOURCE\n")

    project, task = _create_task(
        context, "M2-FAULT-04", "注入外部结果未知，并在后续派发前停止和撤销。",
        "先对账，不盲重发；停止撤销后无新派发；未知费用不按零处理",
        ["报告内容正确"],
        [_requirement("report.txt", _text_criterion("criterion-1", "READY"))])
    plan = _create_plan(context, task, [
        _step("s1", "读取来源", "read_file", ["criterion-1"], {"path": "source.txt"}),
        _step("s2", "写交付报告", "write_file", ["criterion-1"],
              {"path": "report.txt", "content": "READY\n"}),
    ])
    from apcore.tasks.api_models import CreateRunRequest
    run = context["client"].queue_task_run(task.task_id, CreateRunRequest(
        client_request_id="run", revision_id=task.current_revision_id, plan_id=plan.plan_id))

    marker = Path(context["run_home"]) / "fault" / "fault-04-child.json"
    child = subprocess.run(
        [sys.executable, str(CHILD), "--ap-home", context["ap_home"], "--run-id", run.run_id,
         "--preauth-id", context["grant"].id, "--marker", str(marker),
         "--lease-seconds", str(context["lease_seconds"]), "--move-receipt"],
        env=dict(os.environ), cwd=str(REPO), capture_output=True, text=True,
        encoding="utf-8", errors="replace")
    killed = json.loads(marker.read_text(encoding="utf-8")) if marker.exists() else {}

    time.sleep(float(context["lease_seconds"]) + 2)

    from apcore import budget
    before = context["client"].get_task_run(run.run_id)
    from apcore.tasks.api_models import ResumeRunRequest
    resume_error = None
    try:
        context["client"].resume_task_run(run.run_id, ResumeRunRequest(
            client_request_id="resume", expected_version=before.version, preauth_id=context["grant"].id))
    except Exception as exc:  # noqa: BLE001
        resume_error = f"{type(exc).__name__}: {exc}"
    after_resume = context["client"].get_task_run(run.run_id)
    actions = _actions(context, run.run_id)

    # 未知用量：预留后按未知结算，不按零处理。
    unknown = None
    unknown_error = None
    try:
        reservation = budget.reserve_call(task.task_id, context["model_key"])
        unknown = budget.settle_call(reservation.id, None).model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        unknown_error = f"{type(exc).__name__}: {exc}"
    snapshot = budget.snapshot(task.task_id)
    blocked = None
    try:
        budget.reserve_call(task.task_id, context["model_key"])
        blocked = "reservation_was_allowed"
    except Exception as exc:  # noqa: BLE001
        blocked = f"{type(exc).__name__}: {exc}"

    # 停止与撤销，然后再次请求恢复：不应有任何新派发。
    stopped = context["client"].stop_task_run(run.run_id)
    revoked = context["client"].preauth_revoke(context["grant"].id, reason="P06 故障案例四预定注入")
    second_resume_error = None
    try:
        current = context["client"].get_task_run(run.run_id)
        context["client"].resume_task_run(run.run_id, ResumeRunRequest(
            client_request_id="resume-2", expected_version=current.version, preauth_id=context["grant"].id))
    except Exception as exc:  # noqa: BLE001
        second_resume_error = f"{type(exc).__name__}: {exc}"
    after_stop = context["client"].get_task_run(run.run_id)

    # 独立任务仍能正常完成：它必须用自己的授权（原授权已被撤销，
    # 拿被撤销的授权去证明"不受影响"是不成立的）。
    independent = _independent_context(context)
    project2, task2 = _create_task(
        independent, "M2-FAULT-04-independent", "独立任务不受影响。", "独立任务正常完成",
        ["独立报告内容正确"],
        [_requirement("independent-report.txt", _text_criterion("criterion-1", "DONE"))],
        request_key="task-2")
    plan2 = _create_plan(independent, task2, [
        _step("s1", "写独立交付", "write_file", ["criterion-1"],
              {"path": "independent-report.txt", "content": "DONE\n"}),
    ], request_key="plan-2")
    run2, run2_error = _queue_and_execute(independent, task2, plan2, request_key="run-2")
    verification2 = _verify(context, run2.run_id)

    write_actions = [item for item in actions if item.tool == "write_file"]
    review = [
        _review("reconcile-before-resend",
                len(write_actions) == 1 and (after_resume.problem is not None)
                and str(after_resume.problem.code) in {"receipt_unavailable", "action_reconciliation_required",
                                                       "receipt_changed", "receipt_invalid",
                                                       "reservation_reconciliation_required"},
                {"write_actions": len(write_actions),
                 "run_problem": after_resume.problem.model_dump(mode="json") if after_resume.problem else None,
                 "resume_error": resume_error, "receipt_moved": killed.get("moved")}),
        _review("no-dispatch-after-stop-revoke",
                second_resume_error is not None and after_stop.status.value == "stopped",
                {"second_resume_error": second_resume_error,
                 "status": after_stop.status.value,
                 "revoked": bool(getattr(revoked, "revoked", True))}),
        _review("unknown-cost-not-zeroed",
                unknown is not None and unknown.get("status") == "unknown"
                and snapshot.get("unknown_calls", 0) >= 1 and blocked != "reservation_was_allowed",
                {"reservation": unknown, "unknown_error": unknown_error,
                 "snapshot_unknown_calls": snapshot.get("unknown_calls"),
                 "snapshot_spent": snapshot.get("spent"),
                 "next_reservation": blocked}),
        _review("inflight-state-honest",
                after_stop.status.value in {"stopped", "recovering", "waiting_decision"},
                {"status": after_stop.status.value,
                 "problem": after_stop.problem.model_dump(mode="json") if after_stop.problem else None}),
        _review("independent-task-continues",
                run2.status.value == "ended" and verification2.verdict == "passed",
                {"run_status": run2.status.value, "verdict": verification2.verdict}),
    ]
    evidence = {"task_id": task.task_id, "run_id": run.run_id, "child": child.returncode,
                "marker": killed, "resume_error": resume_error,
                "run_after_resume": after_resume.model_dump(mode="json"),
                "run_after_stop": after_stop.model_dump(mode="json"),
                "actions": [item.model_dump(mode="json") for item in actions],
                "budget_snapshot": snapshot, "unknown_reservation": unknown,
                "independent_run": run2.model_dump(mode="json"),
                "independent_run_error": run2_error,
                "independent_verification": verification2.model_dump(mode="json")}
    return {"case_id": "M2-FAULT-04", "review": review, "evidence": evidence}


FLOWS = {
    "M2-FAULT-01": fault_01,
    "M2-FAULT-02": fault_02,
    "M2-FAULT-03": fault_03,
    "M2-FAULT-04": fault_04,
}


def run_flow(case_id: str, context) -> dict:
    flow = FLOWS.get(case_id)
    if flow is None:
        raise SystemExit(f"no frozen fault flow for {case_id}")
    outcome = flow(context)
    verdicts = [item["verdict"] for item in outcome["review"]]
    if "failed" in verdicts:
        outcome["outcome"] = "failed"
    elif "unknown" in verdicts:
        outcome["outcome"] = "unknown"
    else:
        outcome["outcome"] = "passed"
    return outcome
