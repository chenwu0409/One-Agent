"""Plan execution: lanes run in parallel, merges follow the product's own rules."""
import hashlib
import json
import threading
from pathlib import Path

from pydantic import BaseModel, TypeAdapter

from .. import cancel, preauth
from ..capabilities import (EXPERIENCE_CAPABILITY_PREFIX, MODEL_GENERATE_DOCUMENT,
                          default_registry, read_only_capabilities, task_scope)
from ..decision_contracts import BusinessDecision
from . import capability_selection
from ..execution.tools import (MAX_TOOL_ARGUMENT_CORRECTIONS, READ_ONLY_TOOL_NAMES,
                               ExecutionBlocked, execute_action, authorization_scope,
                               known_failure_of)
from ..runtime_ctx import execution_workspace
from ..settings import get_settings
from ..verification.artifacts import ArtifactSnapshot, capture
from .models import ExecutionConfig, Run, RunLease, RunProblem, RunStatus
from .parallel import branch_scope, inherit_scope, link_scope, plan_lanes, run_lanes, ResourceLocks
from .planning import (LiteralInput, ready_steps, resolve_inputs, validate_plan,
                       validate_executable_inputs, PlanProposal)
from .plan_correction import StepArgumentCorrection
from .progress import begin_step, finish_step
from .store import Conflict, TaskStore


class PlanBlocked(ExecutionBlocked):
    def __init__(self, code: str, *, business_decision=None, decision_action_id=None,
                 detail: str = ""):
        self.business_decision=business_decision
        self.decision_action_id=decision_action_id
        self.detail=detail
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


def _known_read_failure(store, action) -> bool:
    """这一次失败是不是「已知失败」（确定什么都没发生）。

    只读能力本体报错：动作记成 ``failed``、回执里带着失败原因，没有写文件、
    没有改状态——所以**不用人核对**，让模型改参数重调就行。
    """
    receipt = _receipt_payload(store, action)
    if not isinstance(receipt, dict):
        return False
    if "output" in receipt or "business_decision" in receipt:
        return False
    return bool(str(receipt.get("error_type") or "").strip())


def _read_only_capabilities(registry) -> frozenset[str]:
    """这次运行里**目录自己声明没有副作用**的能力。

    目录里写着 ``side_effect="none"`` 的能力，它失败时确定什么都没发生；
    写类能力不在这里（效果可能已经发生，仍旧要人核对）。
    """
    return read_only_capabilities(registry)


def _verify_reusable(store, actions, workspace, *, read_only_tools: frozenset[str] = frozenset()):
    """Verify all old effects before any new dispatch, including overwritten files."""
    reservations = {str(r.get("id")): r for grant in preauth.list_preauths(include_revoked=True)
                    for r in grant.reservations if r.get("preauth_id") == grant.id}
    latest_files = {}
    for action in actions:
        if action.state == "intent" and action.reservation_ref is None:
            continue
        if action.state != "succeeded":
            # 只读能力的「已知失败」：确定什么都没发生，不用来人核对——
            # 恢复时接着让模型改参数重调（纠正现场落库，见 plan_correction）。
            if (action.state == "failed" and action.tool in read_only_tools
                    and _known_read_failure(store, action)):
                continue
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
        if capability.id == MODEL_GENERATE_DOCUMENT:
            # E2 段 3（路线 B）：这一步的内容由**执行期**模型产出。
            return self._run_model_document_step(step, capability, args)
        if step.merges:
            args["parts"] = self._merge_parts(step)
        action, reused = self._dispatch_capability(step, capability, args)
        receipt = _receipt(self.store, action)
        output = TypeAdapter(capability.output_type).validate_python(receipt["output"])
        if isinstance(output,BaseModel):
            output = output.model_dump(mode="json")
        self.actions[step.id] = (action.action_id, reused)
        if step.merges:
            self._record_merge(step, args, output)
        self._record_experience_use(capability)
        return output

    def _dispatch_capability(self, step, capability, args):
        """派发这一步；只读能力失败时，让模型改参数重调（最多 3 回）。

        **为什么默认路径也要有这一段**：E2 真跑查出的缺陷——一次笔误
        （表头里根本没有那一列）把整次交付毁掉。默认路径原来没有纠正这一段，
        能力失败就「效果未知 → 要人核对」。只读能力本体报错时确定什么都没
        发生，所以它属于「已知失败」：原因回给模型，让它改参数重调。

        三条口径：

        1. **写类能力一个都不放松**：效果可能已经发生的仍旧走「要人核对」；
        2. **纠正后的参数按能力自己的输入模型校验**，过不了就当这次纠正
           不成立（不猜口径、不替模型补参数）；
        3. **每次纠正用新的动作钥匙**（同一步的旧钥匙已经被用掉了），纠正
           现场落库，恢复时接着改。
        """
        read_only = capability.side_effect == "none"
        correction = self.store.step_correction(self.lease.run_id, step.id)
        if correction is not None:
            args = dict(correction.args)
            operation = correction.operation_key
            corrections = correction.corrections
        else:
            operation = "plan:" + self.plan.plan_id + ":" + step.id
            corrections = 0
        while True:
            action = self.existing.get(operation)
            if action is not None and action.state == "succeeded":
                digest = hashlib.sha256(json.dumps(args, sort_keys=True, ensure_ascii=False,
                    separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
                if action.args_digest != digest:
                    raise PlanBlocked("step_inputs_changed")
                return action, True
            if action is None or action.state == "intent":
                resource = self._resource(capability, args)
                with self.locks.hold(resource):
                    action = execute_action(self.store, self.lease, operation, capability.id, args,
                        tools={capability.id: capability.tool}, preauth_id=self.preauth_id,
                        observe_files=(lambda: [capture(self.workspace, args["path"]).model_dump(mode="json")])
                        if isinstance(args.get("path"), str) else None,
                        known_failure_tools=(READ_ONLY_TOOL_NAMES | {capability.id}) if read_only else None)
                self.existing[operation] = action
            elif action.state != "failed":
                # 旧动作没有结果（派出去没回来、效果未知）：要人核对（口径不变）。
                raise PlanBlocked("action_reconciliation_required")
            if action.state == "succeeded":
                return action, False
            # 业务决定（等客户澄清口径）：原来的口径一个字没变。
            if action.state == "failed" and capability.id == "summarize_sales_csv":
                payload = _receipt_payload(self.store, action) or {}
                if "business_decision" in payload:
                    refusal=_receipt(self.store,action,allow_decision=True)
                    decision=BusinessDecision.model_validate(refusal["business_decision"])
                    if decision.digest!=args.get("expected_digest"):
                        raise PlanBlocked("action_reconciliation_required")
                    raise PlanBlocked(decision.code,business_decision=decision,decision_action_id=action.action_id)
            # 只读能力本体报错＝「已知失败」：确定什么都没发生 → 让模型改参数重调。
            failure = known_failure_of(self.store, action, read_only=read_only)
            if failure is None:
                raise PlanBlocked(self._failed_action_code(action))
            if corrections >= MAX_TOOL_ARGUMENT_CORRECTIONS:
                raise PlanBlocked("tool_failed", detail=failure[1])
            corrected = self._correct_arguments(step, capability, args, failure)
            if corrected is None:
                raise PlanBlocked("tool_failed", detail=failure[1])
            corrections += 1
            operation = "plan:" + self.plan.plan_id + ":" + step.id + ":c" + str(corrections)
            args = corrected
            self.store.save_step_correction(StepArgumentCorrection(
                run_id=self.lease.run_id, step_id=step.id, task_id=self.plan.task_id,
                capability=capability.id, corrections=corrections, operation_key=operation,
                args=args, error_type=failure[0], reason=failure[1]))

    def _correct_arguments(self, step, capability, args, failure):
        """把失败原因交给模型，让它改这一步的参数；改不出来就返回 ``None``。

        **锁死的值模型改不动**：上一步产出的值（``StepOutputInput``）是产品
        给的事实，模型改了也不认——只放行这一步自己声明的字面量参数。
        改出来的参数还要过**能力自己的输入模型**这一关，过不了就是这次
        纠正不成立（不替模型猜口径）。
        """
        from . import plan_correction

        locked = {name for name, binding in step.inputs.items()
                  if not isinstance(binding, LiteralInput)}
        proposed = plan_correction.correct_arguments(
            model_key=self._model_key(), preauth_id=self.preauth_id,
            task_id=self.plan.task_id, run_id=self.lease.run_id, capability=capability,
            objective=step.objective, args=args, locked=locked,
            error_type=failure[0], reason=failure[1],
            dry=bool(self.run.execution_config.dry if self.run.execution_config else False))
        if not isinstance(proposed, dict):
            return None
        merged = {name: value for name, value in proposed.items()
                  if name in args and name not in locked}
        if not merged:
            return None
        try:
            validated = self.registry.validate_input(capability.id, capability.version,
                                                     {**args, **merged})
        except (ValueError, TypeError):
            return None
        return validated.model_dump(mode="json")

    def _run_model_document_step(self, step, capability, args):
        """执行期模型生成一步（E2 段 3，路线 B）。

        两件事分**两个动作**：

        1. **生成**：执行期模型按 brief、材料与已发布经验的口径产出内容，
           记成一个动作（回执里就是那份内容）；
        2. **写盘**：由既有的写文件能力落成产物——授权范围、回执、产物核对
           都还是那一套，不新开一条写路径。

        为什么分成两个：生成的结果要能**复用**。等主人点头之后重跑这一步时，
        用的是**同一次生成**的结果，不会因为模型再答一遍就改了口径
        （也不会因为内容变了导致同一个动作的参数对不上）。
        """
        from ..tools import write_file
        from ..execution.model_step import generate_content

        path = str(args.get("path") or "")
        if not path:
            raise PlanBlocked("model_generation_unavailable")
        # 授权：生成与写盘都要有对应的授权。**缺了就先停**——不烧 token 再停。
        self._require_tool_authorization(capability.id)
        self._require_tool_authorization("write_file")

        operation_generate = "plan:" + self.plan.plan_id + ":" + step.id + ":generate"
        content, reused_generate = self._generated_content(step, capability, args,
                                                            operation_generate)
        write_args = {"path": path, "content": content}
        operation = "plan:" + self.plan.plan_id + ":" + step.id
        action = self.existing.get(operation)
        reused = action is not None and action.state == "succeeded"
        if reused:
            digest = hashlib.sha256(json.dumps(write_args, sort_keys=True, ensure_ascii=False,
                separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
            if action.args_digest != digest:
                raise PlanBlocked("step_inputs_changed")
        if not reused:
            with self.locks.hold(path):
                action = execute_action(self.store, self.lease, operation, "write_file",
                    write_args, tools={"write_file": write_file}, preauth_id=self.preauth_id,
                    observe_files=(lambda: [capture(self.workspace, path).model_dump(mode="json")]))
        if action.state != "succeeded":
            raise PlanBlocked(self._failed_action_code(action))
        receipt = _receipt(self.store, action)
        output = TypeAdapter(str).validate_python(receipt["output"])
        self.actions[step.id] = (action.action_id, reused)
        return output

    def _generated_content(self, step, capability, args, operation_generate):
        """这一步的内容：能复用就复用，不能就**执行期**调一次模型生成。"""
        existing = self.existing.get(operation_generate)
        if existing is not None and existing.state == "succeeded":
            receipt = _receipt(self.store, existing)
            content = receipt["output"]
            if isinstance(content, str) and content.strip():
                return content, True
        bound = self._bind_generation_tool(step, args)
        action = execute_action(self.store, self.lease, operation_generate, capability.id,
                                args, tools={capability.id: bound}, preauth_id=self.preauth_id)
        if action.state != "succeeded":
            raise PlanBlocked(self._failed_action_code(action))
        receipt = _receipt(self.store, action)
        content = receipt["output"]
        if not isinstance(content, str) or not content.strip():
            raise PlanBlocked("model_generation_empty")
        return content, False

    def _bind_generation_tool(self, step, args):
        """把执行期上下文绑到这一步的执行体上（模型、授权、工作目录、运行号）。"""
        from ..execution.model_step import BoundGenerationTool, generate_content

        store, lease = self.store, self.lease
        revision = self.revision
        scope = self.task_scope
        task_id = self.plan.task_id
        run_id = self.lease.run_id
        model_key = self._model_key()

        def generate(payload: dict) -> str:
            materials = []
            for name in payload.get("materials") or ():
                materials.append({"path": str(name),
                                  "content": self._read_material(step, str(name))})
            experiences = []
            for identity in payload.get("experiences") or ():
                item = self._read_experience(str(identity))
                if item is not None:
                    experiences.append(item)
            return generate_content(model_key=model_key, preauth_id=self.preauth_id,
                task_id=task_id, run_id=run_id, objective=step.objective,
                brief=str(payload.get("brief") or ""), materials=materials,
                experiences=experiences, authority=revision.model_dump_json(),
                dry=bool(self.run.execution_config.dry if self.run.execution_config else False))

        return BoundGenerationTool(generate)

    def _model_key(self) -> str:
        """这一步用哪个模型：运行配置里钉的那个（没有就用默认那个）。"""
        config = self.run.execution_config
        key = str(getattr(config, "model_key", "") or "") if config else ""
        if key and key != "none":
            return key
        return str(get_settings().ap_default_model)

    def _require_tool_authorization(self, tool_name: str) -> None:
        """这一步要用的工具，现在有没有授权？**没有就在花钱之前停下来。"""
        grant = preauth.get(self.preauth_id)
        if grant is None or not grant.active:
            raise PlanBlocked("authorization_required")
        probe = f"tool.{tool_name}.{self.plan.task_id}.{self.revision.revision_id}.x"
        if not any(preauth.scope_matches(scope, probe) for scope in grant.scope):
            raise PlanBlocked("authorization_required")

    def _read_material(self, step, name: str) -> str:
        """读一份材料（工作目录里的文件）：**按版本分段读**，读完为止。

        走既有读文件能力（`read_file_chunk`）：一次最多 8000 字符，
        每一段都记一个动作（回执里是那一段的证据）。
        """
        from ..tools import read_file_chunk

        pieces: list[str] = []
        start = 0
        digest = None
        while True:
            request = {"path": name, "start_char": start, "max_chars": 8000}
            if digest is not None:
                request["expected_digest"] = digest
            operation = f"plan:{self.plan.plan_id}:{step.id}:material:{name}:{start}"
            action = execute_action(self.store, self.lease, operation, "read_file_chunk",
                request, tools={"read_file_chunk": read_file_chunk},
                preauth_id=self.preauth_id)
            if action.state != "succeeded":
                raise PlanBlocked(self._failed_action_code(action))
            receipt = _receipt(self.store, action)
            chunk = receipt["output"]
            if not isinstance(chunk, dict):
                raise PlanBlocked("material_unreadable")
            pieces.append(str(chunk.get("content") or ""))
            digest = str(chunk.get("digest") or "")
            if chunk.get("eof") is True:
                break
            nxt = int(chunk.get("next_char") or 0)
            if nxt <= start:
                raise PlanBlocked("material_unreadable")
            start = nxt
        return "".join(pieces)

    def _read_experience(self, identity: str) -> dict | None:
        """读一条已发布经验的正文（这一步点名要的）。

        读不到就**不用**：撤回、范围外、没有发布事件——都按"没有这条经验"处理，
        并且**不写**采用事实（模型没拿到东西，就不算用了）。
        """
        from ..knowledge.experience_access import experience_reader, record_read_adoption

        if not identity.startswith(EXPERIENCE_CAPABILITY_PREFIX):
            return None
        candidate_id = identity[len(EXPERIENCE_CAPABILITY_PREFIX):]
        payload = experience_reader(self.store, candidate_id, self.task_scope)()
        try:
            data = json.loads(payload)
        except ValueError:
            return None
        if not isinstance(data, dict) or data.get("error") or not data.get("statement"):
            return None
        record_read_adoption(self.store, payload, task_id=self.plan.task_id,
                             run_id=self.lease.run_id, scope=self.task_scope)
        return {"candidate_id": candidate_id, "title": str(data.get("title") or ""),
                "scope": str(data.get("scope") or ""),
                "publication_id": str(data.get("publication_id") or ""),
                "statement": str(data.get("statement") or "")}

    def _record_experience_use(self, capability) -> None:
        """这次任务采用了哪条经验——**产品自己**写下采用事实。

        计划里选了不等于用了：只有这一步真的动手成功，才写一条采用记录。
        撤回之后的新任务不再写（产品侧拒收），历史引用一概保留。

        写入口在**共用件**里（`knowledge/experience_access.py`）：已发布的写引用记录，
        还没发布的试用候选写试用快照。两条执行路线共用同一个写入口——
        采用事实只有一处，不会有两份口径。
        """
        if capability.kind != "skill" or not capability.id.startswith(EXPERIENCE_CAPABILITY_PREFIX):
            return
        from ..knowledge.experience_access import record_experience_adoption

        candidate_id = capability.id[len(EXPERIENCE_CAPABILITY_PREFIX):]
        record_experience_adoption(self.store, candidate_id, task_id=self.plan.task_id,
                                   run_id=self.lease.run_id, scope=self.task_scope,
                                   reason="本次任务实际采用了这条经验")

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
            _verify_reusable(store, old_actions, workspace,
                             read_only_tools=_read_only_capabilities(registry))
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
                    decision_action_id=getattr(failure.cause,"decision_action_id",None),
                    detail=str(getattr(failure.cause,"detail","") or "")))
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
                    decision_action_id=getattr(exc,"decision_action_id",None),
                    detail=str(getattr(exc,"detail","") or "")))
            except Conflict:
                pass
        if isinstance(exc, preauth.PreAuthError):
            raise PlanBlocked(code) from exc
        raise
