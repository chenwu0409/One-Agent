"""Persistent tool gateway with explicit preauthorization and no default grants."""
import json
import hashlib
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from .. import budget, cancel, preauth, sandbox
from ..capabilities import READ_ONLY_TOOL_NAMES as _READ_ONLY_TOOL_NAMES
from ..tasks.models import Action, RunLease
from ..tasks.store import Conflict, TaskStore
from ..settings import get_settings
from ..decision_contracts import BusinessDecision,SalesBusinessDecisionRequired


class ExecutionBlocked(RuntimeError):
    pass


#: 一次运行里，工具入参不合法最多让模型改几次（超了就把这次运行停下，
#: 别拿额度硬扛一次改不过来的笔误）。
#:
#: **两条纠正共用这一个额度**：入参不合法（这次调用没执行）与只读工具
#: 本体报错（确定什么都没发生）都是「让模型改参数重调」，一起算。
MAX_TOOL_ARGUMENT_CORRECTIONS = 3

#: 只读工具：它们**本体**报错也没有任何副作用（没写文件、没改状态）。
#:
#: 这些工具的失败因此算「已知失败」——动作记成 failed（不是 unknown），
#: 失败原因回给模型，让它改参数重调，而不是把整次运行判死。
#: 写类工具（write_file）不在这里：它出错时效果可能已经发生，仍旧走
#: 「效果未知 → 恢复核对」。
#:
#: 名单在能力目录那边（`capabilities.READ_ONLY_TOOL_NAMES`），这里转出来，
#: 免得两处各写一份。
READ_ONLY_TOOL_NAMES = _READ_ONLY_TOOL_NAMES


def tool_arguments_error(tool: Any, args: Any) -> Exception | None:
    """入参不合工具自己的约定 → 返回那个不合的异常；合就返回 ``None``。

    **口径与工具本身的校验完全一致**（同一个 ``args_schema``、同一个
    ``model_validate``），不另立一套规则，也不替模型猜口径
    （例如不把 ``false`` 当成「没有这一列」）。

    为什么可以在派发前判：不合的入参**进不了工具本体**，工具一次也没跑，
    没有副作用。所以这一次调用**不留动作记录**——不留一条「未知效果」的动作，
    也不因为一次笔误把整次运行判死。把不合的原因给模型，让它改参数重调。

    给模型看的措辞由 ``tool_gate.tool_error_text`` 统一出（两个执行器同一句）。
    """
    schema = getattr(tool, "args_schema", None)
    if schema is None or isinstance(schema, dict):
        return None
    if not (isinstance(schema, type) and issubclass(schema, BaseModel)):
        return None
    if not isinstance(args, dict):
        return ValueError("工具参数必须是一个对象")
    try:
        schema.model_validate(args)
    except ValidationError as exc:
        return exc
    return None


class FileWriteConflict(ExecutionBlocked):
    code="write_version_changed"


class FileAccessBlocked(ExecutionBlocked):
    code = "file_path_denied"


def authorization_scope(action: Action) -> str:
    return ".".join(("tool", action.tool, action.task_id, action.revision_id, action.args_digest))


def known_read_failure(action: Action, receipt: dict[str, Any], *,
                        read_only: bool) -> tuple[str, str] | None:
    """这一次调用是不是「已知失败（没有副作用）」；是就返回（失败种类, 原因）。

    **什么叫已知失败**：只读工具**本体**报错——它没写文件、没改状态，
    这次调用确定什么都没发生。动作因此记成 ``failed``（不是 ``unknown``），
    回执里带着失败原因，执行器把它给模型看，模型改参数重调。

    **不是什么算已知失败**：写类工具（效果可能已经发生）、业务决定
    （等客户澄清，不是失败）、已经有产出的动作——这些一个都不算。
    """
    if not read_only or action.state != "failed":
        return None
    if not isinstance(receipt, dict):
        return None
    if "output" in receipt or "business_decision" in receipt:
        return None
    error_type = str(receipt.get("error_type") or "").strip()
    if not error_type:
        return None
    return error_type, str(receipt.get("reason") or "").strip()


def read_receipt(store: TaskStore, action: Action) -> dict[str, Any] | None:
    """读一次动作的回执：**按回执摘要核对过**才算数。

    回执是产品自己写的失败原因（表头差哪一列、文件不在哪），模型改参数
    要靠它。核对不过就当读不到（``None``）——不拿一份可疑的回执去改参数。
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
        receipt = json.loads(raw)
    except (ValueError, UnicodeError):
        return None
    if not isinstance(receipt, dict) or receipt.get("action_id") != action.action_id:
        return None
    return receipt


def known_failure_of(store: TaskStore, action: Action, *, read_only: bool) -> tuple[str, str] | None:
    """这一次调用是不是「已知失败」；是就返回（失败种类, 原因）。

    这是 ``known_read_failure`` 的读回执版本：回执读不到或对不上就当
    **不是**已知失败（那就走「效果未知 → 要人核对」的老路）。
    """
    receipt = read_receipt(store, action)
    if receipt is None:
        return None
    return known_read_failure(action, receipt, read_only=read_only)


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
                   observe_files: Callable[[], list[dict]] | None = None,
                   known_failure_tools: frozenset[str] | None = None) -> Action:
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
        # 只读工具**本体**报错：这次调用确定什么都没发生（没写文件、没改状态）
        # → 记成「已知失败」，并把失败原因带进回执，让执行器能给模型看，
        # 模型改参数重调（house 口径：工具失败要给模型看）。
        # 效果可能已经发生的（写类工具）、证据对不上的（ExecutionBlocked）
        # 一律仍旧走「效果未知 → 恢复核对」，一个字都不放松。
        if (known_failure_tools and tool_name in known_failure_tools
                and not isinstance(exc, ExecutionBlocked)):
            state = "failed"
            receipt = {"action_id": action.action_id, "error_type": type(exc).__name__,
                       "reason": str(exc)[:400]}
        else:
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
