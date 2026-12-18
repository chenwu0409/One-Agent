"""叫醒父 Agent：子任务完成后，父会话自动再跑一轮。

口径来源：契约 v55 第五十四节第 5、6 款（所有者 2026-12-18 拍板）。

要达到的样子：子任务完成 → 父会话**自动再跑一轮**，父模型读得到那条回报并
据此继续做；**主人不用再说话**。

**为什么是新开一个入口**（现成的续跑通道都复用不了，原因逐条说清）：

- `graph.resume_task`：它处理的是"挂在等人审批的断点"。父会话没挂起时，
  它把当前状态原样交回去，**不会再跑一轮**——而叫醒要的正是再跑一轮；
- `service.submit_run`：它是"起一轮"的后台线程，但**会注入一条主人消息**
  （把任务文本当主人说的话）。叫醒不是主人说话：注入假的主人气泡，会让
  会话看起来像主人又问了一次，还会被当成"新的一轮指令"（额度重置）。
  所以这里按**原运行凭据**重建图，把回报当输入再跑一轮，不冒充主人；
- `tasks/continuation.advance_continuation`：那是受控任务（有监督台账）的
  续跑通道，要任务台账里有对应记录；子任务回报不经过那条台账。

**叫醒的前置条件**（不满足就不叫，回报照常留在会话里等人看）：

- 父会话正在跑 → 不叫（它自己下一轮就会读到回报）；
- 父会话正等人拍板（`approvals.pending`）→ 不叫；
- 父会话已被主人叫停 → 不叫；
- 父会话正等人回话（`awaiting_user`）→ 不叫；
- 父会话已经不在了（没有断点）→ 不叫；
- 同一个子任务只叫醒一次；叫醒有次数上限
  （`limits.subagent_wake_continues`，出厂 3，0 = 不设限）。

**代价**：每次叫醒都是一次真实的模型调用，花费照旧记在父任务头上
（不另立账）；叫醒用掉的次数写在回执与 trace 里。
"""
from __future__ import annotations

from contextlib import contextmanager
import threading
from typing import Any

from langchain_core.messages import BaseMessage

from ..settings import subagent_wake_continues

#: 正在被叫醒的父会话（不能并发跑同一个线程）。
_BUSY: set[str] = set()
#: 每个父会话已经叫醒过几次。
_COUNTS: dict[str, int] = {}
_LOCK = threading.Lock()


def _parent_state(parent: str) -> dict[str, Any] | None:
    """读父会话的断点状态（读不到就是 None）。"""
    from ..checkpoint.store import get_store

    try:
        latest = get_store().latest(parent)
    except Exception:  # noqa: BLE001 读不到就当没有，不许因此拖垮子任务
        return None
    if latest is None:
        return None
    values = latest.checkpoint.get("channel_values", {}) or {}
    return values if isinstance(values, dict) else {}


def _service_says_busy(parent: str) -> bool:
    """服务那边说这条会话还在跑吗（比断点更权威）。

    断点只能说明"上一轮结束时是什么样"，不能说明"此刻是不是正在跑"——
    主人刚发了新指令、那一轮还在跑的时候，断点里留着的仍是上一轮的"已完成"。
    所以这里再问一次服务：这条会话当前是不是运行中。

    问不到就当不忙（宁可多叫一次，也不要漏掉子任务的回报）。
    """
    try:
        from .. import service as service_mod

        return bool(service_mod.is_running(parent))
    except Exception:  # noqa: BLE001 问不到就按"不忙"处理，不许因此拖住子任务
        return False


def _blocked_by_state(values: dict[str, Any]) -> str:
    """父会话现在的处境挡住了叫醒吗？返回挡住的原因（空 = 可以叫）。"""
    if values.get("awaiting_user"):
        return "awaiting_user"
    if not (values.get("done") or values.get("stop_reason")):
        # 跟 `runstate.classify_view` 同一把尺子：没做完、没停下、没在等谁
        # ＝还在跑。它自己下一轮就会读到回报，不用叫。
        return "busy"
    return ""


def decide(parent: str) -> dict[str, Any]:
    """判断现在能不能叫醒这个父会话。

    返回 `{"ok": bool, "reason": str, "detail": str}`；`reason` 是机器读的口径，
    `detail` 是人话。
    """
    from .. import cancel as cancel_mod
    from ..approvals import pending

    if not parent:
        return {"ok": False, "reason": "no_parent", "detail": "没有父会话"}
    if cancel_mod.stop_requested(parent):
        return {"ok": False, "reason": "stopped", "detail": "父会话已被叫停，不自动叫醒"}
    if pending(parent):
        return {
            "ok": False, "reason": "awaiting_approval",
            "detail": "父会话正等人拍板，不自动叫醒",
        }
    values = _parent_state(parent)
    if values is None:
        return {
            "ok": False, "reason": "no_session",
            "detail": "父会话已经不在了，不自动叫醒",
        }
    blocked = _blocked_by_state(values)
    if blocked == "awaiting_user":
        return {
            "ok": False, "reason": "awaiting_user",
            "detail": "父会话正等你回话，不自动叫醒",
        }
    if blocked:
        return {
            "ok": False, "reason": "busy",
            "detail": "父会话正在跑，回报它自己会看到，不自动叫醒",
        }
    if _service_says_busy(parent):
        return {
            "ok": False, "reason": "busy",
            "detail": "父会话正在跑，回报它自己会看到，不自动叫醒",
        }
    with _LOCK:
        if parent in _BUSY:
            return {
                "ok": False, "reason": "already_waking",
                "detail": "父会话正在被叫醒，不重复叫",
            }
        count = _COUNTS.get(parent, 0)
    cap = subagent_wake_continues()
    if cap is not None and count >= cap:
        return {
            "ok": False, "reason": "limit",
            "detail": f"叫醒次数已到上限（{cap} 次），不再自动叫醒",
            "count": count,
            "cap": cap,
        }
    return {
        "ok": True, "reason": "ready",
        "detail": "子任务完成，父会话自动接着做",
        "count": count,
    }


def start(
    parent: str,
    report: BaseMessage,
    decision: dict[str, Any],
    *,
    reason: str = "subtask_report",
    tenant_id: str = "",
) -> dict[str, Any]:
    """按判定结果叫醒父会话（在独立线程里跑，不占子任务那条线程）。"""
    if not decision.get("ok"):
        return dict(decision)
    with _LOCK:
        if parent in _BUSY:
            return {
                "ok": False, "reason": "already_waking",
                "detail": "父会话正在被叫醒，不重复叫",
            }
        _BUSY.add(parent)
        count = _COUNTS.get(parent, 0) + 1
        _COUNTS[parent] = count
    worker = threading.Thread(
        target=_run, args=(parent, report, reason, count, tenant_id),
        name="subagent-wake", daemon=True,
    )
    worker.start()
    return {
        "ok": True, "reason": "waking",
        "detail": "父会话自动再跑一轮",
        "count": count,
    }


def _run(parent: str, report: BaseMessage, reason: str, count: int, tenant_id: str = "") -> None:
    """跑父会话的这一轮：按原凭据重建图，把回报当输入。

    整段跑在**父会话的租户作用域**里：叫醒线程是新起的，不继承主线程的
    租户作用域——不切回去就会去读别的租户的断点库、把花费记到别的租户账上。
    """
    from ..tenancy import tenant_scope

    try:
        with tenant_scope(tenant_id) if tenant_id else _null_scope():
            _run_inner(parent, report, reason, count)
    finally:
        with _LOCK:
            _BUSY.discard(parent)


@contextmanager
def _null_scope():
    """没有租户时也走一遍作用域（写法统一，不留分支）。"""
    yield ""


def _run_inner(parent: str, report: BaseMessage, reason: str, count: int) -> None:
    from .. import runcfg
    from ..graph import build_graph
    from ..runtime_ctx import get_budget_task, get_model_factory, get_workspace
    from ..settings import recursion_budget
    from ..trace import TraceWriter

    trace = TraceWriter(parent)
    try:
        values = _parent_state(parent) or {}
        creds = runcfg.from_state(values)
        if creds is None:
            trace.write("subagent_wake_skipped", reason="no_credentials")
            return
        resolved = runcfg.reconcile(creds)
        recursion_limit = max(
            int(resolved[runcfg.FIELD_RECURSION_LIMIT] or 0), recursion_budget(),
        )
        config = {
            "configurable": {"thread_id": parent},
            "recursion_limit": recursion_limit,
        }
        trace.write("subagent_wake", reason=reason, continues=count)
        app = build_graph(
            thread_id=parent,
            profile=str(resolved[runcfg.FIELD_PROFILE] or "") or None,
            model_factory=get_model_factory(parent),
            force_model=str(resolved[runcfg.FIELD_MODEL] or "") or None,
            tools_enabled=bool(resolved[runcfg.FIELD_TOOLS]),
            scenario=str(resolved[runcfg.FIELD_SCENARIO] or ""),
            workspace=get_workspace(parent),
            tool_set=str(resolved[runcfg.FIELD_TOOL_SET] or ""),
            conversation=bool(resolved[runcfg.FIELD_CONVERSATION]),
            budget_task_id=get_budget_task(parent),
        )
        app.invoke({"messages": [report]}, config=config)
        trace.write("subagent_wake_done", continues=count)
    except Exception as exc:  # noqa: BLE001 叫醒失败不许拖垮子任务
        trace.write("subagent_wake_failed", error=f"{type(exc).__name__}: {exc}")


def counts() -> dict[str, int]:
    """每个父会话已经叫醒过几次（看得见：回执与 trace 里都有）。"""
    with _LOCK:
        return dict(_COUNTS)


def reset() -> None:
    """清空叫醒记录（测试用）。"""
    with _LOCK:
        _BUSY.clear()
        _COUNTS.clear()
