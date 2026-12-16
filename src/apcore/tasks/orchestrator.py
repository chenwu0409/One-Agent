"""Plan execution: lanes run in parallel, merges follow the product's own rules."""
import hashlib
import json
import threading
from pathlib import Path

from pydantic import BaseModel, TypeAdapter

from .. import cancel, preauth
from ..capabilities import EXPERIENCE_CAPABILITY_PREFIX, default_registry, task_scope
from ..decision_contracts import BusinessDecision
from . import capability_selection
from ..execution.tools import ExecutionBlocked, execute_action, authorization_scope
from ..runtime_ctx import execution_workspace
from ..settings import get_settings
from ..verification.artifacts import ArtifactSnapshot, capture
from .models import ExecutionConfig, Run, RunLease, RunProblem, RunStatus
from .parallel import branch_scope, inherit_scope, link_scope, plan_lanes, run_lanes, ResourceLocks
from .planning import ready_steps, resolve_inputs, validate_plan, validate_executable_inputs, PlanProposal
from .progress import begin_step, finish_step
from .store import Conflict, TaskStore


class PlanBlocked(ExecutionBlocked):
    def __init__(self, code: str, *, business_decision=None, decision_action_id=None):
        self.business_decision=business_decision
        self.decision_action_id=decision_action_id
        self.code = code
        super().__init__(code)


class StepFailure(Exception):
    """One step failed: the code, the step, and the original error."""

    def __init__(self, code: str, step_id: str, cause: BaseException):
        super().__init__(code)
        self.code = code
        self.step_id = step_id
        self.cause = cause


def _failure_code(exc: BaseException) -> str:
    """The reason a step could not finish, in the product's own words."""
    if isinstance(exc, preauth.PreAuthError):
        return "authorization_required"
    if isinstance(exc, ExecutionBlocked):
        return str(getattr(exc, "code", "step_execution_error"))
    return "step_execution_error"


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
    registry = default_registry(scope=task_scope(store, run.task_id), store=store,
                                task_id=run.task_id)
    validate_plan(PlanProposal.model_validate(plan.model_dump(exclude={"plan_id", "task_id", "revision_id"})),
                  revision, registry.keys(),
                  capability_selection=plan.capability_selection)
    validate_executable_inputs(plan, registry)
    return run, plan, revision, registry


def execute_plan(store: TaskStore, run_id: str, *, owner: str, lease_seconds: float,
                 workspace: Path, preauth_id: str, dry: bool = False,
                 execution_mode: str = "parallel", model_key: str = "none") -> Run:
    _, plan, _, _ = _context(store, run_id)
    workspace = workspace.resolve()
    if not workspace.is_dir():
        raise ValueError("workspace must exist")
    if execution_mode not in {"parallel", "serial"}:
        raise ValueError("execution mode must be parallel or serial")
    store.configure_run(run_id, ExecutionConfig(model_key=model_key or "none", preauth_id=preauth_id,
        workspace=str(workspace), dry=dry, tool_names=tuple(sorted({s.capability for s in plan.steps}))))
    lease = store.claim_run(run_id, owner, lease_seconds)
    return continue_plan(store, lease, lease_seconds=lease_seconds, preauth_id=preauth_id,
                          execution_mode=execution_mode)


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


def _receipt_payload(store, action):
    """Read the receipt as it was written, without demanding a successful output.

    A failed action's receipt carries the failure's own name (not an output);
    that name is the only place the product's own reason for the failure is
    recorded, so it has to be readable.
    """
    expected = (store.path.parent / "receipts").resolve() / (action.action_id + ".json")
    if not action.receipt_ref or Path(action.receipt_ref).resolve() != expected or not action.receipt_digest:
        return None
    try:
        raw = expected.read_bytes()
    except OSError:
        return None
    if hashlib.sha256(raw).hexdigest() != action.receipt_digest:
        return None
    try:
        payload = json.loads(raw)
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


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


class _Execution:
    """The state of one running plan: what is done, what each step produced."""

    def __init__(self, store: TaskStore, lease: RunLease, run: Run, plan, revision, registry,
                 workspace: Path, preauth_id: str, existing: dict, task_scope: str = ""):
        self.store = store
        self.lease = lease
        self.run = run
        self.plan = plan
        self.revision = revision
        self.registry = registry
        self.workspace = workspace
        self.preauth_id = preauth_id
        self.existing = existing
        self.task_scope = task_scope
        self.statuses: dict[str, str] = {}
        self.outputs: dict = {}
        self.facts: dict = {}
        self.actions: dict[str, tuple[str, bool]] = {}
        self.locks = ResourceLocks()

    # -- one step ---------------------------------------------------------

    def execute_step(self, step_id: str) -> None:
        """Run one step to the end. A failure is reported, not swallowed."""
        step = next(item for item in self.plan.steps if item.id == step_id)
        branch = step.branch
        scope = branch_scope(self.run.run_id, branch)
        with execution_workspace(str(self.workspace)):
            if branch:
                # A branch is a child scope: it inherits the parent's
                # authorization, workspace and budget, and it stops when the
                # parent stops.
                inherit_scope(self.run.run_id, scope, budget_task_id=self.run.task_id)
                link_scope(self.run.run_id, scope)
                self._guard_branch(scope)
            attempt = begin_step(self.store, self.lease, step_id)
            try:
                output = self._run_step(step, scope)
            except BaseException as exc:
                code = _failure_code(exc)
                try:
                    finish_step(self.store, self.lease, attempt.attempt_id, "blocked", reason_code=code)
                except Conflict:
                    pass  # Stopped/expired/reassigned workers cannot overwrite current progress.
                raise StepFailure(code, step_id, exc) from exc
            finish_step(self.store, self.lease, attempt.attempt_id, "succeeded",
                        action_id=self.actions[step_id][0], reused=self.actions[step_id][1])
            self.statuses[step_id] = "succeeded"
            self.outputs[step_id] = output
            self.facts[step_id + ".succeeded"] = True
            self.facts[step_id + ".output"] = output

    def _guard_branch(self, scope: str) -> None:
        """A branch does not start work the parent is no longer allowed to do."""
        if cancel.stop_requested(self.run.run_id) or cancel.stop_requested(scope):
            raise PlanBlocked("stop_requested")
        grant = preauth.get(self.preauth_id)
        if grant is None or not grant.active:
            raise PlanBlocked("authorization_required")

    def _run_step(self, step, scope: str):
        capability = self.registry.get(step.capability, step.capability_version)
        args = resolve_inputs(step, self.outputs, self.registry)
        # A capability that cannot be used right now is caught before the
        # step runs: the run stops and waits for a human decision.
        availability = capability_selection.check(self.registry, step.capability, step.capability_version)
        if availability.status == "unavailable":
            raise PlanBlocked("capability_unavailable")
        if step.merges:
            args["parts"] = self._merge_parts(step)
        operation = "plan:" + self.plan.plan_id + ":" + step.id
        action = self.existing.get(operation)
        reused = action is not None and action.state == "succeeded"
        if reused:
            digest = hashlib.sha256(json.dumps(args, sort_keys=True, ensure_ascii=False,
                separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
            if action.args_digest != digest:
                raise PlanBlocked("step_inputs_changed")
        if not reused:
            resource = self._resource(capability, args)
            with self.locks.hold(resource):
                action = execute_action(self.store, self.lease, operation, capability.id, args,
                    tools={capability.id: capability.tool}, preauth_id=self.preauth_id,
                    observe_files=(lambda: [capture(self.workspace, args["path"]).model_dump(mode="json")])
                    if isinstance(args.get("path"), str) else None)
        if action.state=="failed" and capability.id=="summarize_sales_csv":
            refusal=_receipt(self.store,action,allow_decision=True)
            if "business_decision" in refusal:
                decision=BusinessDecision.model_validate(refusal["business_decision"])
                if decision.digest!=args.get("expected_digest"):
                    raise PlanBlocked("action_reconciliation_required")
                raise PlanBlocked(decision.code,business_decision=decision,decision_action_id=action.action_id)
        if action.state != "succeeded":
            raise PlanBlocked(self._failed_action_code(action))
        receipt = _receipt(self.store, action)
        output = TypeAdapter(capability.output_type).validate_python(receipt["output"])
        if isinstance(output,BaseModel):
            output = output.model_dump(mode="json")
        self.actions[step.id] = (action.action_id, reused)
        if step.merges:
            self._record_merge(step, args, output)
        self._record_experience_use(capability)
        return output

    def _record_experience_use(self, capability) -> None:
        """这次任务采用了哪条经验——**产品自己**写下采用事实。

        计划里选了不等于用了：只有这一步真的动手成功，才写一条采用记录。
        撤回之后的新任务不再写（产品侧拒收），历史引用一概保留。
        """
        if capability.kind != "skill" or not capability.id.startswith(EXPERIENCE_CAPABILITY_PREFIX):
            return
        from ..knowledge.registry import AdoptionRefused, KnowledgeRegistry

        candidate_id = capability.id[len(EXPERIENCE_CAPABILITY_PREFIX):]
        try:
            KnowledgeRegistry(self.store).record_adoption(
                candidate_id, task_id=self.plan.task_id, run_id=self.lease.run_id,
                scope=self.task_scope, actor="product",
                reason="本次任务实际采用了这条经验")
        except AdoptionRefused:
            # 这条候选还没发布过：它走的是**试用**那条路（阶段二），
            # 写一条试用采用事实（带建议原文快照）。
            # 已撤回或范围外的，试用那一步也会被产品侧拒收——历史一概保留。
            self._record_trial_use(candidate_id)
            return

    def _record_trial_use(self, candidate_id: str) -> None:
        """这次任务**试用**了哪条候选——产品自己写下采用快照（阶段二）。

        未发布的候选走的是另一条路：它还没发布，写不了"引用记录"，
        写的是**试用采用事实**（带建议原文快照）。这条事实是验证读数的
        自动来源：交付检查完成后，产品据此为这条候选记一次读数。
        """
        from ..knowledge.registry import KnowledgeRegistry, UseRefused

        try:
            KnowledgeRegistry(self.store).record_use(
                candidate_id, task_id=self.plan.task_id, run_id=self.lease.run_id,
                actor="product",
                reason="本次任务试用并采用了这条候选的建议")
        except UseRefused:
            # 没登记试用、范围外或已撤回：产品不写采用事实。
            return

    def _failed_action_code(self, action) -> str:
        """A conflict the merge rule cannot settle is a decision, not a mystery.

        The reason is read from the receipt the product itself wrote: a failed
        merge records ``MergeConflictUnresolved`` there. A merge whose rule
        cannot read the branch results records ``MergeOutputUnreadable`` — that
        one is not a reconciliation either, because the merge objects were
        wrong: no amount of checking makes a "file written" receipt readable
        as a sales summary.
        """
        receipt = _receipt_payload(self.store, action) or {}
        error_type = receipt.get("error_type")
        if error_type == "MergeConflictUnresolved":
            return "merge_conflict_unresolved"
        if error_type == "MergeOutputUnreadable":
            return "merge_output_unreadable"
        return "action_reconciliation_required"

    def _merge_parts(self, step) -> dict:
        """The parts are the branch results the product itself produced."""
        parts = {}
        for part in step.merges:
            if part not in self.outputs:
                raise PlanBlocked("merge_part_unavailable")
            parts[part] = self.outputs[part]
        return parts

    def _record_merge(self, step, args, output) -> None:
        """Keep the merge evidence: how many parts, which conflicts, which rule."""
        from .merge import MergeEvidence

        conflicts = output.get("conflicts") if isinstance(output, dict) else ()
        evidence = MergeEvidence(parts=len(step.merges), conflicts=tuple(conflicts or ()),
                                 conflict_rule_applied=str(args.get("rule") or "") or None)
        self.store.record_merge_evidence(self.run.run_id, step.id, evidence)

    @staticmethod
    def _resource(capability, args) -> str:
        """The shared resource a step touches: a local write to a named path."""
        if capability.side_effect == "local_write" and isinstance(args.get("path"), str):
            return args["path"]
        return ""

    def _action_id(self, step_id: str) -> str | None:
        entry = self.actions.get(step_id)
        return entry[0] if entry else None

    def _reused(self, step_id: str) -> bool:
        entry = self.actions.get(step_id)
        return bool(entry and entry[1])


def continue_plan(store: TaskStore, lease: RunLease, *, lease_seconds: float, preauth_id: str,
                  execution_mode: str = "parallel") -> Run:
    run, plan, revision, registry = _context(store, lease.run_id)
    if run.execution_config is None:
        raise Conflict("run execution configuration is missing")
    workspace = Path(run.execution_config.workspace)
    try:
        old_actions = store.run_actions(run.run_id)
        if old_actions:
            _verify_reusable(store, old_actions, workspace)
        existing = {action.operation_key: action for action in old_actions}
        execution = _Execution(store, lease, run, plan, revision, registry, workspace, preauth_id,
                               existing, task_scope=task_scope(store, run.task_id))
        stop = threading.Event()
        with execution_workspace(workspace):
            while len(execution.statuses) < len(plan.steps):
                store.heartbeat(lease, lease_seconds)
                readiness = ready_steps(plan, execution.statuses, execution.facts)
                for identity in readiness.skipped:
                    skipped = begin_step(store, lease, identity)
                    step = next(s for s in plan.steps if s.id == identity)
                    reason = "dependency_skipped" if any(execution.statuses.get(d) == "skipped" for d in step.depends_on) else "condition_false"
                    finish_step(store, lease, skipped.attempt_id, "skipped", reason_code=reason)
                    execution.statuses[identity] = "skipped"
                if not readiness.ready:
                    if len(execution.statuses) == len(plan.steps):
                        break
                    if readiness.skipped:
                        continue
                    raise PlanBlocked("condition_or_dependency_unresolved")
                # Steps of the same branch stay in one lane (serial inside the
                # lane); different lanes run at the same time.
                ready = set(readiness.ready)
                lanes = plan_lanes([s for s in plan.steps if s.id in ready])
                run_lanes(lanes, execution.execute_step, stop=stop,
                          serial=execution_mode == "serial")
            covered = {criterion for step in plan.steps if execution.statuses.get(step.id) == "succeeded"
                       for criterion in step.acceptance_ids}
            required = {f"criterion-{n}" for n in range(1, len(revision.criteria) + 1)}
            if covered != required:
                raise PlanBlocked("requirements_uncovered")
            return store.finish_run(lease, RunStatus.ENDED)
    except StepFailure as failure:
        code = failure.code
        step_id = failure.step_id
        if code == "authorization_required" and step_id is not None:
            if any(a.operation_key == "plan:" + plan.plan_id + ":" + step_id and a.state != "intent"
                   for a in store.run_actions(run.run_id)):
                code = "reservation_reconciliation_required"
        if store.get_run(run.run_id).status == RunStatus.RUNNING:
            decision=getattr(failure.cause,"business_decision",None)
            status = RunStatus.WAITING_DECISION if code in {"authorization_required","write_version_changed","capability_unavailable","merge_conflict_unresolved"} or decision is not None else RunStatus.RECOVERING
            try:
                store.block_run(lease, status, RunProblem(code=code, step_id=step_id,business_decision=decision,
                    decision_action_id=getattr(failure.cause,"decision_action_id",None)))
            except Conflict:
                pass
        if isinstance(failure.cause, preauth.PreAuthError):
            raise PlanBlocked(code) from failure.cause
        raise failure.cause
    except Exception as exc:
        code = _failure_code(exc)
        if store.get_run(run.run_id).status == RunStatus.RUNNING:
            decision=getattr(exc,"business_decision",None)
            status = RunStatus.WAITING_DECISION if code in {"authorization_required","write_version_changed","capability_unavailable","merge_conflict_unresolved"} or decision is not None else RunStatus.RECOVERING
            try:
                store.block_run(lease, status, RunProblem(code=code, business_decision=decision,
                    decision_action_id=getattr(exc,"decision_action_id",None)))
            except Conflict:
                pass
        if isinstance(exc, preauth.PreAuthError):
            raise PlanBlocked(code) from exc
        raise
