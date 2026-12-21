"""后台委派登记：占位回执、回报、待追加指令、完成回调。

这块是"子 Agent 后台执行"（契约 v55 第五十四节）的现场：

- **占位回执**：父 Agent 派出去就拿到一句"已派出，后台运行中"，不等子任务；
- **回报**：子任务结束（或超过等待阈值）时，把回执填回原来的工具调用位置，
  并在父会话里插一条看得见的回报消息；
- **待追加指令**：父 Agent 在子任务**正在跑**的时候补一条指令 → 并进那一轮
  （v55 第 4 款），**不新起一条子任务**；
- **完成回调**：子任务收口后触发"叫醒父 Agent"（v55 第 5、6 款）。

四条实现纪律：

1. **阈值走配置**（`limits.subagent_wait_seconds`，出厂 120 秒）：到线只是先
   告诉主人一声"还在跑"，子任务继续跑；
2. **登记表是进程内的**：服务重启后后台子任务不会自动继续（界面把这点写明），
   所以条目要回收——只涨不落的登记表跑久了会一直占内存；
3. **回报按委派条目去重**（不是按消息 id）：同一条委派的每个阶段只报一次；
   并进正在跑的那一轮的追加调用不单独回报；
4. **阶段顺序**：先报"已完成"；还没结束才报"还在跑"——不先报一条"还在跑"
   再报"已完成"（那样主人会以为它卡住了）。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
import json
from threading import Lock
from time import monotonic
from typing import Any, Callable, Sequence

from langchain_core.messages import AIMessage, ToolMessage

from ..settings import (
    subagent_registry_max_entries,
    subagent_registry_ttl_seconds,
    subagent_wait_seconds,
)
from .contract import render_request

REPORT_NAME = "subtask"
_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="delegate")
_lock = Lock()

#: 回报阶段的标签（对外人话）。
_LABELS = {"done": "已完成", "blocked": "已卡住"}


@dataclass
class Dispatch:
    """一次委派（一条父会话里的 delegate_task 调用）。"""

    parent: str
    thread: str
    call: str
    role: str
    task: str
    objective: str
    started: float
    finished: float | None = None
    receipt: str = ""
    checkpoint_thread: str = ""
    #: 这个阶段回报过了没有（按**委派条目**去重，不按消息 id）。
    reported: set[str] = field(default_factory=set)
    #: 并进正在跑的那一轮（自己并没有这一趟）——不单独回报。
    merged: bool = False
    #: 派出去的时候属于哪个租户。子任务与叫醒都跑在别的线程里，
    #: 那些线程**不继承**主线程的租户作用域——不记下这一条，
    #: 就会去读别的租户的断点库、把花费记到别的租户的账上。
    tenant_id: str = ""

    def placeholder(self, status: str = "running") -> str:
        """还没拿到回执时，父会话里那条工具结果长什么样。"""
        if status == "running":
            summary = "已派出，后台运行中"
        else:
            summary = "超过等待阈值，子任务还在跑"
        # 后台执行是**本进程内**的：服务重启后这次子任务不会自己继续。
        # 这句话必须写进界面能看见的地方，不能让人对着"进行中"干等。
        summary += "（这次后台执行在当前服务进程内；服务重启后它不会自动继续）"
        return json.dumps(
            {"sub_thread": self.thread, "status": status, "summary": summary},
            ensure_ascii=False,
        )


#: （父线程, 子会话）→ 这个子会话最近一次委派。
_sessions: dict[tuple[str, str], Dispatch] = {}
#: （父线程, 调用号）→ 这一次委派。
_calls: dict[tuple[str, str], Dispatch] = {}
#: （父线程, 子会话）→ 还没被取走的追加指令。
_pending: dict[tuple[str, str], list[str]] = {}


def _current_tenant() -> str:
    """当前作用域的租户（取不到就空着，不猜）。"""
    try:
        from ..tenancy import current_tenant_id

        return str(current_tenant_id() or "")
    except Exception:  # noqa: BLE001 取不到就当没有租户，不许因此派不出去活
        return ""


def _slot(entry: Dispatch) -> ToolMessage:
    """父会话里占着位置的那条工具结果。"""
    return ToolMessage(
        name="delegate_task", tool_call_id=entry.call, id=f"delegate:{entry.call}",
        content=entry.placeholder(),
    )


def _reject(call: str, summary: str) -> ToolMessage:
    """给一个说得清的拒绝（父 Agent 读到的是人话，不是异常）。"""
    return ToolMessage(
        name="delegate_task", tool_call_id=call,
        content=json.dumps({"status": "failed", "summary": summary}, ensure_ascii=False),
    )


def _instruction_text(request: dict[str, Any]) -> str:
    """把追加指令整理成子 Agent 看得懂的一段话。"""
    body = render_request({
        "task_id": request.get("task_id", "T1"),
        "role": request.get("role", ""),
        "objective": request.get("objective", ""),
        "inputs": request.get("inputs", []),
        "acceptance": request.get("acceptance", []),
        "constraints": request.get("constraints", []),
        "notes": request.get("notes", ""),
    })
    return "## 追加指令（父 Agent 在你正在跑的这一轮里补发的）\n\n" + body


class Inbox:
    """子任务的追加指令信箱（契约 v55 第五十四节第 4 款）。

    父 Agent 在子任务**正在跑**的时候补一条指令 → 指令进这个信箱；
    子 Agent 在每轮开头把它取走（`take`），收口前看一眼还有没有（`peek`）。
    信箱本身是线程安全的。
    """

    def __init__(self, parent: str, thread: str) -> None:
        self.parent = parent
        self.thread = thread

    def take(self) -> list[str]:
        """取走还没被读走的追加指令。"""
        return take_pending(self.parent, self.thread)

    def peek(self) -> bool:
        """还有没有没被读走的追加指令。"""
        return has_pending(self.parent, self.thread)

    def __call__(self) -> list[str]:
        return self.take()


def submit(
    parent: str,
    thread: str,
    call: str,
    request: dict[str, Any],
    run: Callable[[Any], str],
) -> ToolMessage:
    """登记一次后台委派，立刻把占位回执交给父 Agent。

    `thread` 是子会话（子线程）标识；带 `continue_sub` 的请求，
    它就是被续接的那个子会话。

    `run` 的签名是 `run(inbox)`：`inbox()` 取走这段时间里追加进来的指令
    （v55 第 4 款），返回子任务的回执（JSON 文本）。
    """
    instruction = _instruction_text(request)
    with _lock:
        _cleanup_locked()
        key = (parent, call)
        entry = _calls.get(key)
        if entry is not None:
            return _slot(entry)
        session_key = (parent, thread)
        previous = _sessions.get(session_key)
        continuing = bool(request.get("continue_sub"))
        if continuing:
            if previous is None:
                return _reject(
                    call,
                    "找不到这个子会话：追加指令只能发给本会话里派出去过的子任务。",
                )
            if previous.role != request.get("role"):
                return _reject(call, "只能追加到本会话中同角色的子任务")
            if previous.finished is None:
                # 正在跑：并进这一轮（v55 第 4 款）——不新起一条子任务。
                _pending.setdefault(session_key, []).append(instruction)
                merged = Dispatch(
                    parent, thread, call, str(request.get("role", "")),
                    str(request.get("task_id", "T1")), str(request.get("objective", "")),
                    monotonic(), merged=True, tenant_id=_current_tenant(),
                )
                _calls[key] = merged
                return ToolMessage(
                    name="delegate_task", tool_call_id=call, id=f"delegate:{call}",
                    content=json.dumps(
                        {
                            "sub_thread": thread,
                            "status": "merged",
                            "summary": (
                                "已并入正在跑的这一轮：子 Agent 下一轮动作就能看到这条追加指令，"
                                "不新起一条子任务。"
                            ),
                        },
                        ensure_ascii=False,
                    ),
                )
            # 上一轮已经结束：照原路径续接（同断点接着跑），路径不变。
            request["_resume_thread"] = previous.checkpoint_thread or thread
            _pending.setdefault(session_key, []).append(instruction)
        entry = Dispatch(
            parent, thread, call, str(request.get("role", "")),
            str(request.get("task_id", "T1")), str(request.get("objective", "")),
            monotonic(), tenant_id=_current_tenant(),
        )
        _sessions[session_key] = _calls[key] = entry
    _pool.submit(_complete, entry, run)
    return _slot(entry)


def take_pending(parent: str, thread: str) -> list[str]:
    """取走这个子会话里还没被读走的追加指令（线程安全）。"""
    with _lock:
        return list(_pending.pop((parent, thread), []))


def has_pending(parent: str, thread: str) -> bool:
    """这个子会话里还有没有没被读走的追加指令。"""
    with _lock:
        return bool(_pending.get((parent, thread)))


def _complete(entry: Dispatch, run) -> None:
    """子任务跑完：回填回执，并触发一次"叫醒父 Agent"。

    整段跑在**父会话的租户作用域**里：后台线程不继承主线程的租户作用域，
    不显式切回去，就会去读别的租户的断点库、把花费记到别的租户的账上。
    """
    from ..tenancy import tenant_scope

    tenant = entry.tenant_id or ""
    try:
        with tenant_scope(tenant) if tenant else _null_scope():
            _complete_inner(entry, run)
    except Exception as exc:  # noqa: BLE001 后台线程死了不该拖垮子任务
        with _lock:
            entry.finished = monotonic()


@contextmanager
def _null_scope():
    """没有租户时也走一遍作用域（写法统一，不留分支）。"""
    yield ""


def _complete_inner(entry: Dispatch, run) -> None:
    try:
        result = json.loads(run(Inbox(entry.parent, entry.thread)))
        if not isinstance(result, dict):
            raise ValueError("子任务回执必须是 JSON 对象")
    except Exception as exc:
        result = {"status": "failed", "summary": f"子任务执行失败：{type(exc).__name__}: {exc}"}

    # 叫醒父 Agent（v55 第 5 款）：先判定能不能叫，判定结论写进回执。
    from . import wake

    decision = wake.decide(entry.parent)
    result["wake"] = {
        "status": "woken" if decision.get("ok") else "skipped",
        "reason": str(decision.get("reason") or ""),
        "detail": str(decision.get("detail") or ""),
    }
    with _lock:
        entry.checkpoint_thread = str(result.get("sub_thread") or "")
        result["sub_thread"] = entry.thread
        entry.receipt = json.dumps(result, ensure_ascii=False)
        entry.finished = monotonic()
    # 叫醒：在独立线程里跑，不占着子任务这条线程。
    wake.start(entry.parent, build_report(entry), decision, tenant_id=entry.tenant_id)


def _label(receipt: str) -> str:
    try:
        status = json.loads(receipt).get("status")
    except (TypeError, ValueError):
        status = None
    return _LABELS.get(str(status or ""), "失败")


def _summary_of(receipt: str) -> str:
    try:
        return str(json.loads(receipt).get("summary", ""))
    except (TypeError, ValueError):
        return ""


def session_report_id(thread: str, phase: str) -> str:
    """一条子会话回报的固定标识。

    按**子会话**（不是按调用位置）算：同一条子任务的续接轮、界面上重复看的
    那些次，拿到的都是同一个标识 → 不会出现两条一样的回报。
    """
    return f"delegate:sub:{thread}:{phase}"


def build_report(entry: Dispatch) -> AIMessage:
    """按固定格式做一条回报消息。

    id 与 `updates` 里生成的完全一致 → 叫醒那一轮和界面那一轮不会各报一条。
    """
    return AIMessage(
        id=session_report_id(entry.thread, "finished"),
        name=REPORT_NAME,
        content=(
            f"子任务回报：{entry.role} · {entry.task} · {_label(entry.receipt)}\n"
            f"{_summary_of(entry.receipt)}"
        ),
    )


def updates(parent, messages, *, persist: bool = True):
    """把后台子任务的进展插进父会话的消息里。

    `persist=True`（图里跑的那条路）：回报写进父会话状态、跟着断点落盘，
    同一阶段只报一次；`persist=False`（界面看的那条路）：只拼出给人看的那一份，
    不改状态、也不占用去重计数（后台跑完之后界面反复看，回报都要在）。
    """
    changes: list[Any] = []
    reports: list[Any] = []
    ids = {getattr(message, "id", None) for message in messages}
    with _lock:
        now = monotonic()
        wait = subagent_wait_seconds()
        for message in messages:
            if not isinstance(message, ToolMessage):
                continue
            call_id = str(getattr(message, "tool_call_id", "") or "")
            if getattr(message, "id", None) != f"delegate:{call_id}":
                continue
            entry = _calls.get((parent, call_id))
            if entry is None or entry.merged:
                continue
            # 这个子会话**当前**的状态：续接的后一轮算进来，
            # 这样父会话里任何一个位置看到的都是最新的那一份。
            current = _sessions.get((entry.parent, entry.thread)) or entry
            phases: list[tuple[str, str, str]] = []
            if current.finished is not None:
                # 先报"已完成"：还没结束才报"还在跑"。
                phases.append(("finished", _label(current.receipt), current.receipt))
            elif (now - current.started) >= wait:
                phases.append(("timeout", "还在跑", current.placeholder("timeout")))
            if phases and phases[-1][2] != message.content:
                changes.append(message.model_copy(update={"content": phases[-1][2]}))
            for phase, label, content in phases:
                report_id = session_report_id(current.thread, phase)
                if report_id in ids:
                    continue
                if persist and phase in current.reported:
                    continue
                ids.add(report_id)
                reports.append(AIMessage(
                    id=report_id, name=REPORT_NAME,
                    content=(
                        f"子任务回报：{current.role} · {current.task} · {label}\n"
                        f"{_summary_of(content)}"
                    ),
                ))
                if persist:
                    current.reported.add(phase)
    return changes + reports


def lookup(parent: str, call: str) -> dict[str, Any]:
    """这次委派现在的下落（给读出口用：界面要判断"还在跑"有没有凭据）。

    返回 `{"state": "running"|"finished"|"unknown", "receipt": str, "sub_thread": str}`：

    - `running`：这次委派还挂在后台跑（登记在册、还没收尾）；
    - `finished`：跑完了，`receipt` 是它的**真实回执**；
    - `unknown`：**查不到**（服务重启过、或登记表已回收）——
      这**不等于"还在跑"**：后台执行在服务进程内，服务重启后它就没了
      （契约 v66 第六十五节）。界面据此走兜底，不再说「进行中」。
    """
    key = (str(parent or ""), str(call or ""))
    with _lock:
        entry = _calls.get(key)
        if entry is None:
            return {"state": "unknown", "receipt": "", "sub_thread": ""}
        if entry.finished is None:
            return {"state": "running", "receipt": "", "sub_thread": entry.thread}
        return {
            "state": "finished",
            "receipt": entry.receipt,
            "sub_thread": entry.thread,
        }


def _cleanup_locked() -> None:
    """回收旧的委派条目：登记表不能只涨不落。

    两条口径：已结束的条目留够一段时间（界面还能把"进行中"更新成真实结果），
    条目总数超了先回收最早结束的那些。
    """
    ttl = subagent_registry_ttl_seconds()
    now = monotonic()
    if ttl > 0:
        for key, entry in list(_calls.items()):
            if entry.finished is None:
                continue
            if now - entry.finished <= ttl:
                continue
            _calls.pop(key, None)
            session_key = (entry.parent, entry.thread)
            if _sessions.get(session_key) is entry:
                _sessions.pop(session_key, None)
    cap = subagent_registry_max_entries()
    if cap > 0 and len(_calls) > cap:
        finished = sorted(
            (entry for entry in _calls.values() if entry.finished is not None),
            key=lambda item: item.finished or 0.0,
        )
        for entry in finished:
            if len(_calls) <= cap:
                break
            _calls.pop((entry.parent, entry.call), None)
            session_key = (entry.parent, entry.thread)
            if _sessions.get(session_key) is entry:
                _sessions.pop(session_key, None)


def reset() -> None:
    """清空登记表（测试用）。"""
    with _lock:
        _sessions.clear()
        _calls.clear()
        _pending.clear()
