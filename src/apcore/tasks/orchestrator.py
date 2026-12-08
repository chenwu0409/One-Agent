"""Serial execution and safe continuation from durable tool receipts."""
import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, TypeAdapter

from .. import preauth
from ..capabilities import default_registry
from ..decision_contracts import BusinessDecision
from . import capability_selection
from ..execution.tools import ExecutionBlocked, execute_action, authorization_scope
from ..runtime_ctx import execution_workspace
from ..settings import get_settings
from ..verification.artifacts import ArtifactSnapshot, capture
from .models import ExecutionConfig, Run, RunLease, RunProblem, RunStatus
from .planning import ready_steps, resolve_inputs, validate_plan, validate_executable_inputs, PlanProposal
from .progress import begin_step, finish_step
from .store import Conflict, TaskStore


class PlanBlocked(ExecutionBlocked):
    def __init__(self, code: str, *, business_decision=None, decision_action_id=None):
        self.business_decision=business_decision
        self.decision_action_id=decision_action_id
        self.code = code
        super().__init__(code)


def _context(store, run_id):
    if store.path != get_settings().task_db_path.resolve():
        raise ExecutionBlocked("plan store is outside current tenant context")
    run = store.get_run(run_id)
    if run.executor_version != "plan-v1" or run.plan_id is None:
        raise Conflict("run requires a bound plan-v1 executor")
    plan = store.get_plan(run.plan_id)
    revision = store.get_revision(run.revision_id)
    if plan.task_id != run.task_id or plan.revision_id != run.revision_id:
        raise Conflict("run plan binding is invalid")
    registry = default_registry()
    validate_plan(PlanProposal.model_validate(plan.model_dump(exclude={"plan_id", "task_id", "revision_id"})),
                  revision, registry.keys(),
                  capability_selection=plan.capability_selection)
    validate_executable_inputs(plan, registry)
    return run, plan, revision, registry


def execute_plan(store: TaskStore, run_id: str, *, owner: str, lease_seconds: float,
                 workspace: Path, preauth_id: str, dry: bool = False) -> Run:
    _, plan, _, _ = _context(store, run_id)
    workspace = workspace.resolve()
    if not workspace.is_dir():
        raise ValueError("workspace must exist")
    store.configure_run(run_id, ExecutionConfig(model_key="none", preauth_id=preauth_id,
        workspace=str(workspace), dry=dry, tool_names=tuple(sorted({s.capability for s in plan.steps}))))
    lease = store.claim_run(run_id, owner, lease_seconds)
    return continue_plan(store, lease, lease_seconds=lease_seconds, preauth_id=preauth_id)


def _receipt(store, action, *, allow_decision=False):
    expected = (store.path.parent / "receipts").resolve() / (action.action_id + ".json")
    if not action.receipt_ref or Path(action.receipt_ref).resolve() != expected or not action.receipt_digest:
        raise PlanBlocked("receipt_unavailable")
    try:
        raw = expected.read_bytes()
    except OSError as exc:
        raise PlanBlocked("receipt_unavailable") from exc
    if hashlib.sha256(raw).hexdigest() != action.receipt_digest:
        raise PlanBlocked("receipt_changed")
    result = json.loads(raw)
    if result.get("action_id") != action.action_id or ("output" not in result and not (allow_decision and "business_decision" in result)):
        raise PlanBlocked("receipt_invalid")
    return result


def _verify_reusable(store, actions, workspace):
    """Verify all old effects before any new dispatch, including overwritten files."""
    reservations = {str(r.get("id")): r for grant in preauth.list_preauths(include_revoked=True)
                    for r in grant.reservations if r.get("preauth_id") == grant.id}
    latest_files = {}
    for action in actions:
        if action.state == "intent" and action.reservation_ref is None:
            continue
        if action.state != "succeeded":
            raise PlanBlocked("action_reconciliation_required")
        receipt = _receipt(store, action)
        reservation = reservations.get(action.reservation_ref)
        if (not reservation or reservation.get("state") != preauth.SETTLED
                or reservation.get("outcome") != "succeeded" or reservation.get("action") != authorization_scope(action)):
            raise PlanBlocked("reservation_reconciliation_required")
        if not receipt.get("files"):
            raise PlanBlocked("file_evidence_unavailable")
        for raw in receipt["files"]:
            artifact = ArtifactSnapshot.model_validate(raw)
            latest_files[artifact.path] = artifact
    for artifact in latest_files.values():
        try:
            actual = capture(workspace, artifact.path)
        except OSError as exc:
            raise PlanBlocked("artifact_unavailable") from exc
        if actual.digest != artifact.digest or actual.size_bytes != artifact.size_bytes:
            raise PlanBlocked("artifact_changed")


def continue_plan(store: TaskStore, lease: RunLease, *, lease_seconds: float, preauth_id: str) -> Run:
    run, plan, revision, registry = _context(store, lease.run_id)
    if run.execution_config is None:
        raise Conflict("run execution configuration is missing")
    workspace = Path(run.execution_config.workspace)
    statuses, outputs, facts = {}, {}, {}
    step_id, attempt = None, None
    try:
        old_actions = store.run_actions(run.run_id)
        if old_actions:
            _verify_reusable(store, old_actions, workspace)
        existing = {action.operation_key: action for action in old_actions}
        with execution_workspace(workspace):
            while len(statuses) < len(plan.steps):
                store.heartbeat(lease, lease_seconds)
                readiness = ready_steps(plan, statuses, facts)
                for identity in readiness.skipped:
                    skipped = begin_step(store, lease, identity)
                    step = next(s for s in plan.steps if s.id == identity)
                    reason = "dependency_skipped" if any(statuses.get(d) == "skipped" for d in step.depends_on) else "condition_false"
                    finish_step(store, lease, skipped.attempt_id, "skipped", reason_code=reason)
                    statuses[identity] = "skipped"
                if not readiness.ready:
                    if len(statuses) == len(plan.steps):
                        break
                    if readiness.skipped:
                        continue
                    raise PlanBlocked("condition_or_dependency_unresolved")
                for step_id in readiness.ready:
                    step = next(s for s in plan.steps if s.id == step_id)
                    store.heartbeat(lease, lease_seconds)
                    attempt = begin_step(store, lease, step_id)
                    try:
                        args = resolve_inputs(step, outputs, registry)
                    except ValueError as exc:
                        raise PlanBlocked("step_inputs_invalid") from exc
                    capability = registry.get(step.capability, step.capability_version)
                    # A capability that cannot be used right now is caught before the
                    # step runs: the run stops and waits for a human decision.
                    availability = capability_selection.check(registry, step.capability, step.capability_version)
                    if availability.status == "unavailable":
                        raise PlanBlocked("capability_unavailable")
                    operation = "plan:" + plan.plan_id + ":" + step.id
                    action = existing.get(operation)
                    reused = action is not None and action.state == "succeeded"
                    if reused:
                        digest = hashlib.sha256(json.dumps(args, sort_keys=True, ensure_ascii=False,
                            separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
                        if action.args_digest != digest:
                            raise PlanBlocked("step_inputs_changed")
                    if not reused:
                        action = execute_action(store, lease, operation, capability.id, args,
                            tools={capability.id: capability.tool}, preauth_id=preauth_id,
                            observe_files=lambda: [capture(workspace, args["path"]).model_dump(mode="json")])
                    if action.state=="failed" and capability.id=="summarize_sales_csv":
                        refusal=_receipt(store,action,allow_decision=True)
                        if "business_decision" in refusal:
                            decision=BusinessDecision.model_validate(refusal["business_decision"])
                            if decision.digest!=args.get("expected_digest"):
                                raise PlanBlocked("action_reconciliation_required")
                            raise PlanBlocked(decision.code,business_decision=decision,decision_action_id=action.action_id)
                    if action.state != "succeeded":
                        raise PlanBlocked("action_reconciliation_required")
                    receipt = _receipt(store, action)
                    output = TypeAdapter(capability.output_type).validate_python(receipt["output"])
                    if isinstance(output,BaseModel):
                        output = output.model_dump(mode="json")
                    finish_step(store, lease, attempt.attempt_id, "succeeded", action_id=action.action_id, reused=reused)
                    attempt = None
                    outputs[step_id] = output
                    statuses[step_id] = "succeeded"
                    facts[step_id + ".succeeded"] = True
                    facts[step_id + ".output"] = output
            covered = {criterion for step in plan.steps if statuses.get(step.id) == "succeeded"
                       for criterion in step.acceptance_ids}
            required = {f"criterion-{n}" for n in range(1, len(revision.criteria) + 1)}
            if covered != required:
                raise PlanBlocked("requirements_uncovered")
            return store.finish_run(lease, RunStatus.ENDED)
    except Exception as exc:
        code = "authorization_required" if isinstance(exc, preauth.PreAuthError) else (
            getattr(exc, "code", "step_execution_error") if isinstance(exc, ExecutionBlocked) else "step_execution_error")
        if code == "authorization_required" and step_id is not None:
            if any(a.operation_key == "plan:" + plan.plan_id + ":" + step_id and a.state != "intent"
                   for a in store.run_actions(run.run_id)):
                code = "reservation_reconciliation_required"
        if attempt is not None:
            try:
                finish_step(store, lease, attempt.attempt_id, "blocked", reason_code=code)
            except Conflict:
                pass  # Stopped/expired/reassigned workers cannot overwrite current progress.
        if store.get_run(run.run_id).status == RunStatus.RUNNING:
            decision=getattr(exc,"business_decision",None)
            status = RunStatus.WAITING_DECISION if code in {"authorization_required","write_version_changed","capability_unavailable"} or decision is not None else RunStatus.RECOVERING
            try:
                store.block_run(lease, status, RunProblem(code=code, step_id=step_id,business_decision=decision,
                    decision_action_id=getattr(exc,"decision_action_id",None)))
            except Conflict:
                pass
        if isinstance(exc, preauth.PreAuthError):
            raise PlanBlocked(code) from exc
        raise
