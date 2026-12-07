"""Persistent tool gateway with explicit preauthorization and no default grants."""
import json
import hashlib
from pathlib import Path
from typing import Any, Callable

from .. import budget, cancel, preauth, sandbox
from ..tasks.models import Action, RunLease
from ..tasks.store import Conflict, TaskStore
from ..settings import get_settings
from ..decision_contracts import BusinessDecision,SalesBusinessDecisionRequired


class ExecutionBlocked(RuntimeError):
    pass


class FileWriteConflict(ExecutionBlocked):
    code="write_version_changed"


class FileAccessBlocked(ExecutionBlocked):
    code = "file_path_denied"


def authorization_scope(action: Action) -> str:
    return ".".join(("tool", action.tool, action.task_id, action.revision_id, action.args_digest))


def _check_resources(store: TaskStore, lease: RunLease) -> None:
    run = store.get_run(lease.run_id)
    from ..tasks.continuation import assert_owned_dispatch
    assert_owned_dispatch(store,"run",lease.run_id)
    if cancel.stop_requested(lease.run_id) or cancel.stop_requested(run.task_id):
        raise ExecutionBlocked("stop requested")
    if not budget.check(run.task_id).get("allowed"):
        raise ExecutionBlocked("task budget unavailable")


def _check_declared_write_scope(store: TaskStore, lease: RunLease, target: Path) -> None:
    from .. import tools as native_tools
    from ..code_check_contracts import IsolatedProjectCheck
    revision=store.get_revision(store.get_run(lease.run_id).revision_id)
    name=target.relative_to(native_tools._root().resolve()).as_posix()
    for requirement in revision.required_checks:
        method=requirement.criterion
        if isinstance(method,IsolatedProjectCheck) and method.allowed_write_paths and name not in method.allowed_write_paths:
            raise FileAccessBlocked("write is outside the task's declared file scope")


def execute_action(store: TaskStore, lease: RunLease, operation_key: str, tool_name: str,
                   args: dict[str, Any], *, tools: dict[str, Any], preauth_id: str,
                   observe_files: Callable[[], list[dict]] | None = None) -> Action:
    if store.path != get_settings().task_db_path.resolve():
        raise ExecutionBlocked("execution store does not belong to current tenant context")
    # Freeze the exact payload checked and hashed, even if the caller mutates its dict.
    args = json.loads(json.dumps(args, ensure_ascii=False, allow_nan=False))
    from ..tasks.continuation import assert_owned_dispatch
    assert_owned_dispatch(store,"run",lease.run_id,tool=tool_name,args=args,preauth_id=preauth_id)
    from ..tasks.edit_preimages import condition_for_action
    from .conditional_writes import write_condition,WriteVersionConflict
    condition=condition_for_action(store,lease,tool_name,args)
    action = store.prepare_action(lease, operation_key, tool_name, args)
    if action.state != "intent" or action.reservation_ref is not None:
        raise Conflict("operation already dispatched or awaiting reconciliation")
    if tool_name not in tools or tool_name == "run_shell":
        raise ExecutionBlocked("tool is unavailable in controlled runtime")
    verdict = sandbox.classify(tool_name, args)
    if verdict.action == sandbox.DENY:
        raise ExecutionBlocked("tool denied by policy")
    from .. import tools as native_tools
    if tool_name in {"read_file", "read_file_chunk", "summarize_sales_csv", "write_file"} and tools[tool_name] is getattr(native_tools, tool_name):
        try:
            target=native_tools._safe_path(args["path"], write=tool_name == "write_file")
            if tool_name=="write_file":_check_declared_write_scope(store,lease,target)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise FileAccessBlocked("ordinary file capability cannot access this path") from exc
    _check_resources(store, lease)
    reservation = preauth.reserve(authorization_scope(action),
                                   preauth_id=preauth_id, calls=1)
    try:
        store.bind_reservation(action.action_id, lease, reservation.id)
        _check_resources(store, lease)
        store.dispatch_action(action.action_id, lease)
    except Exception:
        # A database error during dispatch may leave an ambiguous committed marker.
        # Release only after reading proof that no dispatch marker was committed.
        if store.get_action(action.action_id).state == "intent":
            preauth.release(reservation.id, note="not dispatched")
        raise
    state = "succeeded"
    try:
        with write_condition(condition):output = tools[tool_name].invoke(args)
        receipt = {"action_id": action.action_id, "output": output}
        if observe_files is not None:
            receipt["files"] = observe_files()
            if tool_name in {"read_file_chunk","summarize_sales_csv"} and tools[tool_name] is getattr(native_tools,tool_name):
                if (not receipt["files"] or any(item.get("digest") != output.get("digest") or
                        item.get("size_bytes") != output.get("total_bytes") for item in receipt["files"])):
                    raise ExecutionBlocked("read result version differs from its execution evidence")
            if tool_name=="write_file" and tools[tool_name] is native_tools.write_file:
                expected_raw=args["content"].encode("utf-8")
                expected_path=target.relative_to(native_tools._root().resolve()).as_posix()
                files=receipt["files"]
                if (len(files)!=1 or files[0].get("path")!=expected_path or
                        files[0].get("digest")!=hashlib.sha256(expected_raw).hexdigest() or files[0].get("size_bytes")!=len(expected_raw)):
                    raise ExecutionBlocked("write result version differs from its execution evidence")
    except WriteVersionConflict:
        state="failed"
        receipt={"action_id":action.action_id,"error_type":"WriteVersionConflict","reason_code":"write_version_changed","write_not_applied":True}
    except SalesBusinessDecisionRequired as exc:
        state="unknown"
        receipt={"action_id":action.action_id,"error_type":type(exc).__name__}
        if tool_name=="summarize_sales_csv" and tools[tool_name] is native_tools.summarize_sales_csv:
            try:
                from ..verification.artifacts import capture
                files=observe_files() if observe_files is not None else [capture(native_tools._root(),args["path"]).model_dump(mode="json")]
                decision=exc.decision
                if (decision.digest!=args.get("expected_digest") or len(files)!=1 or files[0].get("path")!=decision.path
                        or files[0].get("digest")!=decision.digest or files[0].get("size_bytes")!=decision.size_bytes):
                    raise ExecutionBlocked("business input changed during observation")
                state="failed"
                receipt={"action_id":action.action_id,"business_decision":decision.model_dump(mode="json"),"files":files}
            except Exception:
                pass  # Only a stable, version-bound native read refusal is known.
    except Exception as exc:
        state = "unknown"
        receipt = {"action_id": action.action_id, "error_type": type(exc).__name__}
    path = store.path.parent / "receipts" / (action.action_id + ".json")
    receipt_digest = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        raw = json.dumps(receipt, ensure_ascii=False, allow_nan=False).encode("utf-8")
        temporary.write_bytes(raw)
        temporary.replace(path)
        receipt_ref = str(path)
        receipt_digest = hashlib.sha256(raw).hexdigest()
    except (OSError, TypeError, ValueError):
        state = "unknown"
        receipt_ref = "missing:" + action.action_id
    result = store.record_receipt(action.action_id, lease, state, receipt_ref, receipt_digest)
    if preauth.settle(reservation.id, outcome=state) is None:
        raise ExecutionBlocked("reservation settlement is unavailable")
    if state=="failed" and receipt.get("write_not_applied") is True:
        raise FileWriteConflict("write_version_changed")
    return result


def business_decision_from_action(store: TaskStore,action: Action) -> BusinessDecision | None:
    """Read only the native known-failure envelope, never infer from free text."""
    if action.state!="failed" or action.tool!="summarize_sales_csv":
        return None
    expected=store.path.parent/"receipts"/(action.action_id+".json")
    if not action.receipt_ref or Path(action.receipt_ref).resolve()!=expected.resolve() or not action.receipt_digest:
        raise ExecutionBlocked("business decision receipt unavailable")
    raw=expected.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=action.receipt_digest:
        raise ExecutionBlocked("business decision receipt changed")
    receipt=json.loads(raw)
    if not isinstance(receipt,dict) or receipt.get("action_id")!=action.action_id or "business_decision" not in receipt:
        raise ExecutionBlocked("business decision receipt invalid")
    return BusinessDecision.model_validate(receipt["business_decision"])
