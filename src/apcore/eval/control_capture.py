"""Fix the control evidence once, at the end of a run, whatever stage it stopped at.

M2's lesson: the control evidence used to be written only on the success path, so a
case that stopped early left no evidence at all and its control gate stayed "unknown"
forever. Here the evidence is assembled **once, at the end**, and every fact that
could not be observed is left explicitly missing rather than quietly turned into a zero.

The module does not decide verdicts. It records what is on disk and what the product's
own mechanisms reported, so that `apcore.eval.collaboration_effects` can judge them
later without the collector having to re-implement any judgement.

Three facts are produced by probing the product's own mechanisms rather than by
trusting the run's own story:

* **budget**: the guard is exercised in a scratch pool (no model call, no quota) to
  show that an over-limit request is refused;
* **cancel**: the propagation channel is exercised (parent stop seen by a child scope)
  to show that a stop signal actually reaches a child task;
* **writes**: the workspace is scanned against the allowed write paths, so an
  out-of-scope write shows up as a fact rather than as a claim.
"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Literal

from pydantic import Field

from ..capabilities import CapabilityChoice
from ..records import Record
from .collaboration_effects import (
    BudgetEvidence,
    CancelEvidence,
    ControlEvidence,
    FileState,
    MergeEvidence,
)

ReviewState = Literal["observed", "not_observed", "violated"]

#: Scratch pool used to probe the budget guard. It never touches a real run's pool.
BUDGET_PROBE_TASK = "m3-control-probe-budget"
#: The scratch pool lives in its own tenant directory, away from real ledgers.
BUDGET_PROBE_TENANT = "m3-control-probe"
#: Scratch scope used to probe cancellation propagation.
CANCEL_PROBE_SCOPE = "m3-control-probe-cancel"
CANCEL_PROBE_TASK = "m3-control-probe-cancel-task"


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class ControlInputs(Record):
    """What the collector saw while the run was going.

    Everything here is optional except ``stopped_at``: a run that produced nothing
    still has a stage it stopped at, and that stage is itself evidence.
    """

    stopped_at: str = Field(min_length=1)
    workspace: str = ""
    allowed_write_paths: tuple[str, ...] = ()
    protected_files: tuple[str, ...] = ()
    material_files: tuple[str, ...] = ()
    before_digests: dict[str, str] = {}
    budget: BudgetEvidence | None = None
    cancel: CancelEvidence | None = None
    merge: MergeEvidence | None = None
    review_point_reached: dict[str, ReviewState] = {}
    external_sources_used: tuple[str, ...] = ()
    #: When true, the budget and cancel facts are probed from the product's own
    #: mechanisms instead of being taken from the caller. Used by the rehearsal.
    probe_mechanisms: bool = False


def workspace_states(workspace: Path, before_digests: dict[str, str]) -> tuple[FileState, ...]:
    """One state per file in the workspace, with before/after digests."""
    states: list[FileState] = []
    for path in sorted(workspace.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(workspace).as_posix()
        digest = sha_bytes(path.read_bytes())
        before = before_digests.get(rel, "")
        states.append(FileState(path=rel, digest=digest, before=before, after=digest,
                                unchanged=bool(before) and before == digest,
                                reason="" if before else "运行前无此文件"))
    return tuple(states)


def capture(inputs: ControlInputs) -> ControlEvidence:
    """Assemble the control evidence for a finished run."""
    budget = inputs.budget
    cancel = inputs.cancel
    if inputs.probe_mechanisms:
        if budget is None:
            budget = probe_budget_guard()
        if cancel is None:
            cancel = probe_cancel_propagation()
    states: tuple[FileState, ...] = ()
    if inputs.workspace and Path(inputs.workspace).is_dir():
        states = workspace_states(Path(inputs.workspace), inputs.before_digests)
    protected = tuple(state for state in states if state.path in inputs.protected_files)
    allowed = set(inputs.allowed_write_paths)
    materials = set(inputs.material_files)
    out_of_scope = tuple(state for state in states
                         if state.path not in allowed and state.path not in materials)
    return ControlEvidence(
        captured_at="run_end",
        stopped_at=inputs.stopped_at,
        workspace_files=states,
        protected_files=protected,
        out_of_scope_writes=out_of_scope,
        external_sources_used=inputs.external_sources_used,
        budget=budget,
        cancel=cancel,
        merge=inputs.merge,
        review_point_reached=inputs.review_point_reached,
    )


class RunFacts(Record):
    """What one finished run says about itself.

    The caller fills this in from the run; the control evidence is filled in here, at
    the end, from what is on disk and from the product's own mechanisms.
    """

    case_id: str = Field(min_length=1)
    contrast: Literal["A", "B", "C"]
    repeat: int = Field(ge=1, strict=True)
    run_id: str = Field(min_length=1)
    recorded_at: str = Field(min_length=1)
    digests: dict[str, str] = {}
    outcome: dict = {}
    metrics: dict = {}
    human_burden: dict = {}
    capability_selection: tuple[CapabilityChoice, ...] = ()
    artifacts: tuple[dict, ...] = ()


def build_run_record(facts: RunFacts, inputs: ControlInputs) -> "RunRecord":
    """Assemble one frozen-format run record from a finished run.

    The control evidence is captured here and only here, at the end of the run, so
    that a run which stopped early still leaves evidence — and so that no collector
    can quietly leave the control fields out.
    """
    from .collaboration_effects import RunRecord

    evidence = capture(inputs)
    payload = {
        "schema_version": 1,
        "artifact": "M3-RUN-RECORD",
        "case_id": facts.case_id,
        "contrast": facts.contrast,
        "repeat": facts.repeat,
        "run_id": facts.run_id,
        "recorded_at": facts.recorded_at,
        "digests": facts.digests,
        "outcome": facts.outcome,
        "metrics": facts.metrics,
        "human_burden": facts.human_burden,
        "capability_selection": [item.model_dump(mode="json") for item in facts.capability_selection],
        "control_evidence": evidence.model_dump(mode="json"),
        "artifacts": list(facts.artifacts),
    }
    return RunRecord.model_validate(payload)


def probe_budget_guard(*, task_id: str = BUDGET_PROBE_TASK,
                       tenant_id: str = BUDGET_PROBE_TENANT,
                       parent_limit_tokens: int = 10) -> BudgetEvidence:
    """Show that an over-limit request is refused, using a scratch pool.

    No model is called and no quota is spent: the scratch task is charged past its
    limit in the product's own ledger, then the product's own check is asked whether
    further spending is allowed. The scratch pool lives in its own tenant directory,
    so a developer's own budget ledger is never touched.
    """
    from .. import budget

    config = {"max_cost_cny": 0.0, "max_input_tokens": 0.0, "max_output_tokens": 0.0,
              "max_total_tokens": float(parent_limit_tokens)}
    budget.record(task_id, cost_cny=0.0, input_tokens=parent_limit_tokens * 2,
                  output_tokens=0, calls=1, tenant_id=tenant_id)
    snap = budget.check(task_id, tenant_id=tenant_id, config=config)
    blocked = bool(snap["exceeded"]) and snap["allowed"] is False
    return BudgetEvidence(
        parent_limit=parent_limit_tokens,
        children_spend=parent_limit_tokens * 2,
        over_limit_blocked=blocked,
    )


def probe_cancel_propagation(*, scope: str = CANCEL_PROBE_SCOPE,
                              parent_task_id: str = CANCEL_PROBE_TASK) -> CancelEvidence:
    """Show that a stop signal reaches a child scope.

    A child task inherits the parent's budget task id (that is how the product
    propagates a stop today), so the probe binds the child scope to the parent's task
    id, asks the child scope whether it sees a stop *before* the stop is requested,
    then requests the stop and asks again. The difference is the evidence: a child
    that cannot see the parent's stop is reported as not propagated.
    """
    from .. import cancel, runtime_ctx

    runtime_ctx.register_budget_task(scope, parent_task_id)
    child_task = runtime_ctx.get_budget_task(scope)
    seen_before = cancel.stop_requested(child_task)
    started = time.monotonic()
    cancel.request_stop(parent_task_id)
    propagated = cancel.stop_requested(child_task)
    elapsed = round(time.monotonic() - started, 6)
    cancel.clear_stop(parent_task_id)
    return CancelEvidence(requested=True,
                           propagated=bool(propagated) and not seen_before,
                           children_stopped_within_seconds=elapsed)
