"""会话里派出去的子任务（契约 v42 第四十二节）。

为什么要有它：主人分不清"哪些活是 Agent 自己干的、哪些是子任务干的"——
委派发生了，回执混在过程明细里，要展开好几层才找得到。

口径四条：

1. **只摆真派出去的**：从会话里**真实发生过的委派动作**里读
   （工具 `delegate_task` 的调用与它的结果）。
2. **状态照回执说**：`done`／`blocked`／`failed` 各自的人话，不猜它做成了没有；
   派出去还没回结果的，说「进行中」——
   **但"进行中"要有活着的凭据**（契约 v66 第六十五节）：
   委派的后台执行**在服务进程内**，服务重启后它就没了；
   这时不再说「进行中」，改说「**没有回音**」。
3. **按会话归属判可见**：与待办清单同一条纪律——不是你的会话看不到。
4. **解析不出来就照实说**：回执不是 JSON（被截断、被改写）时，
   只给"已派出"，不硬凑一个结论出来。
5. **分得清第几轮**（契约 v63 第六十二节）：会话里每有一条**用户消息**算一轮，
   派出去的子 Agent 记在它被派出的那一轮上。
   界面据此知道"这一轮派了几个"，也让提示在收工后能收走。
"""
from __future__ import annotations

import json
from typing import Any, Sequence

from ..records import Record

#: 只有这个工具算"派子任务"。
TOOL_NAME = "delegate_task"

#: 角色 → 人话（受控选项目录的六个角色，契约 v48 第四十七节）。
ROLE_LABELS: dict[str, str] = {
    "coder": "编码 Agent",
    "reviewer": "代码评审 Agent",
    "tester": "测试 Agent",
    "researcher": "调研 Agent",
    "analyst": "数据分析 Agent",
    "writer": "文档撰写 Agent",
}

#: 回执状态 → 人话。
STATUS_LABELS: dict[str, str] = {
    "done": "已完成",
    "blocked": "已卡住",
    "failed": "失败",
    "running": "进行中",
    "timeout": "还在跑",
    # 兜底状态（契约 v66 第六十五节）：派出去过，但**查不到它还在跑**。
    "abandoned": "没有回音",
}

#: 派出去还没回结果。
STATUS_RUNNING = "running"
STATUS_RUNNING_LABEL = "进行中"

#: 追加指令并进了正在跑的那一轮（不是新的一条子任务）。
STATUS_MERGED = "merged"

#: **没有回音**：这次委派查不到活着的凭据（服务重启过、或登记表已回收）。
STATUS_ABANDONED = "abandoned"
STATUS_ABANDONED_LABEL = "没有回音"

#: 兜底时给主人看的那句话（说清楚发生了什么，不装它还在跑）。
ABANDONED_SUMMARY = (
    "没有回音：这次子 Agent 在后台跑着跑着就没了"
    "（后台执行在服务进程内，服务重启后它不会自动继续），没拿到结果。"
    "要的话可以再派一次。"
)

#: 这些状态都表示"它还在跑"的意思（派出去没回来）。
_STILL_RUNNING = {STATUS_RUNNING, "timeout"}


class SubtaskItem(Record):
    """一个派出去的子任务。

    口径（契约 v62 第 61.2 节）：回执里的**证据、未完成、产出物**也透出来——
    主人点开一个子 Agent 就要看见"它凭什么这么说、还差什么、东西在哪"，
    只给一句结论等于把话又说一遍。

    `round` 是**第几轮**（会话里第几条用户消息，从 1 起）：
    界面据此只摆"这一轮"派出去的子 Agent，
    也据此判断提示该不该收走（契约 v63 第六十二节）。

    `item_key` 是**这个子 Agent 在这条会话里的唯一身份**：
    有子会话号就用子会话号，没有就用那次委派的调用号。
    **`task_id` 不唯一**（不同轮次可以都叫 "T1"），
    界面认人必须认 `item_key`——认错就等于把别的子 Agent 的结果摆出来。
    """

    task_id: str
    role: str
    role_label: str
    objective: str
    status: str
    status_label: str
    summary: str = ""
    sub_thread: str = ""
    evidence: tuple[str, ...] = ()
    open_issues: tuple[str, ...] = ()
    artifacts: tuple[str, ...] = ()
    round: int = 0
    item_key: str = ""


class ConversationSubtasks(Record):
    """一条会话里派出去的子任务。"""

    conversation_id: str
    items: tuple[SubtaskItem, ...] = ()
    #: 会话现在处在**第几轮**（用户消息的条数；从 1 起）。
    #: 界面据此只摆这一轮派出去的子 Agent；没有用户消息就是 0。
    current_round: int = 0


def _parse_receipt(content: Any) -> dict[str, Any]:
    """从工具结果里读回执（读不出来就空字典——不猜）。"""
    text = content if isinstance(content, str) else ""
    if not text.strip():
        return {}
    raw = text.strip()
    # 回执被截断时会在末尾挂一句提示；先按纯 JSON 试，再去掉提示试一次。
    for candidate in (raw, raw.split("\n[")[0].strip()):
        if not candidate:
            continue
        try:
            data = json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def _apply_aliveness(rows: list[dict[str, Any]], alive: Any) -> None:
    """给"还在跑"的子 Agent 补一层**活着的凭据**（契约 v66 第六十五节）。

    为什么要有它：委派的后台执行**在服务进程内**（`subagents/registry.py` 自己
    写着"服务重启后它不会自动继续"）。服务一重启，那些占位回执
    （`status: running`）就永远留在会话里，界面上一个子 Agent 会**一直"进行中"**——
    所有者 2026-12-20 说的就是这件事：「那个进行中的子 Agent 一直卡住」。

    判据三条：
    - `running`：登记表里这次委派还在跑 → 照旧说「进行中」；
    - `finished`：跑完了 → 用它的**真实回执**（会话里那条可能还是占位）；
    - `unknown`：查不到（服务重启过／登记表已回收）→ **兜底**：
      不再说「进行中」，改说「**没有回音**」，并说清楚它怎么了。
    """
    if alive is None:
        return
    for row in rows:
        if str(row.get("status") or "") not in _STILL_RUNNING:
            continue
        try:
            state = alive(str(row.get("call_id") or ""), str(row.get("sub_thread") or ""))
        except Exception:  # noqa: BLE001 查不到下落就照旧按回执说，不许因此报错
            continue
        info = dict(state or {})
        kind = str(info.get("state") or "")
        if kind == "running":
            continue
        if kind == "finished":
            receipt = _parse_receipt(info.get("receipt") or "")
            status = str(receipt.get("status") or "").strip().lower()
            if status and status not in _STILL_RUNNING:
                row["status"] = status
                row["status_label"] = STATUS_LABELS.get(status, status)
                summary = str(receipt.get("summary") or "").strip()
                if summary:
                    row["summary"] = summary[:600]
                for field in ("evidence", "open_issues", "artifacts"):
                    values = receipt.get(field)
                    if isinstance(values, list):
                        row[field] = [str(v) for v in values if str(v).strip()][:20]
                continue
            # 回执本身也只说"还在跑"：查不到下落，走兜底。
        row["status"] = STATUS_ABANDONED
        row["status_label"] = STATUS_ABANDONED_LABEL
        row["summary"] = ABANDONED_SUMMARY


def collect(
    raw: Sequence[dict[str, Any]],
    alive: Any = None,
) -> tuple[SubtaskItem, ...]:
    """从会话的原始消息里读出派出去的子任务。

    同一个子会话只留一条（契约 v55 第五十四节第 4 款）：追加指令**并进**
    正在跑的那一轮，不新起一条子任务，所以面板上也不该多出一行。

    `alive` 是**这次委派现在的下落**（可选）：一个函数，
    吃 `(调用号, 子会话号)`，吐出 `{"state": "running"|"finished"|"unknown", ...}`。
    有它才判得了"还在跑"有没有凭据（契约 v66 第六十五节）；没有它就照旧
    按回执说话（老调用方不受影响）。
    """
    rows: list[dict[str, Any]] = []
    by_call: dict[str, dict[str, Any]] = {}
    round_no = 0
    for message in raw:
        kind = str(message.get("type") or "")
        if kind == "human":
            # 用户的一条消息 = 一轮（契约 v63 第六十二节）。
            round_no += 1
            continue
        if kind == "ai":
            for call in message.get("tool_calls") or []:
                if not isinstance(call, dict):
                    continue
                if str(call.get("name") or "") != TOOL_NAME:
                    continue
                args = call.get("args") if isinstance(call.get("args"), dict) else {}
                call_id = str(call.get("id") or "")
                role = str(args.get("role") or "")
                row = {
                    "call_id": call_id,
                    "task_id": str(args.get("task_id") or ""),
                    "role": role,
                    "role_label": ROLE_LABELS.get(role, role),
                    "objective": str(args.get("objective") or ""),
                    "status": STATUS_RUNNING,
                    "status_label": STATUS_RUNNING_LABEL,
                    "summary": "",
                    "sub_thread": "",
                    "evidence": [],
                    "open_issues": [],
                    "artifacts": [],
                    "merged": False,
                    "round": round_no,
                }
                rows.append(row)
                by_call[call_id] = row
        elif kind == "tool":
            call_id = str(message.get("tool_call_id") or "")
            row = by_call.get(call_id)
            if row is None:
                continue
            receipt = _parse_receipt(message.get("content"))
            row["sub_thread"] = str(receipt.get("sub_thread") or "")
            status = str(receipt.get("status") or "").strip().lower()
            if status == STATUS_MERGED:
                # 并进正在跑的那一轮：不是新的一条子任务。
                row["merged"] = True
                continue
            if status:
                row["status"] = status
                row["status_label"] = STATUS_LABELS.get(status, status)
            summary = str(receipt.get("summary") or "").strip()
            if summary:
                row["summary"] = summary[:600]
            # 回执里的证据／未完成／产出物也摆出来（契约 v62 第 61.2 节）。
            # 只摆回执里真有的，不补写——缺就是缺。
            for field in ("evidence", "open_issues", "artifacts"):
                values = receipt.get(field)
                if isinstance(values, list):
                    row[field] = [str(value) for value in values if str(value).strip()][:20]

    # 「还在跑」要有活着的凭据（契约 v66 第六十五节）：
    # 委派的后台执行在服务进程内——服务重启过，它就没了。
    # 这时不再说「进行中」，改说「没有回音」。
    _apply_aliveness(rows, alive)

    # 同一子会话去重：续接的后一轮以最新的状态为准。
    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for row in rows:
        if row["merged"]:
            continue
        key = str(row["sub_thread"]) or f"call:{row['call_id']}"
        row["item_key"] = key
        if key in merged:
            merged[key] = row
            continue
        merged[key] = row
        order.append(key)
    return tuple(
        SubtaskItem(
            task_id=str(entry.get("task_id", "")),
            role=str(entry.get("role", "")),
            role_label=str(entry.get("role_label", "")),
            objective=str(entry.get("objective", "")),
            status=str(entry.get("status", "")),
            status_label=str(entry.get("status_label", "")),
            summary=str(entry.get("summary", "")),
            sub_thread=str(entry.get("sub_thread", "")),
            evidence=tuple(str(value) for value in entry.get("evidence", []) or []),
            open_issues=tuple(str(value) for value in entry.get("open_issues", []) or []),
            artifacts=tuple(str(value) for value in entry.get("artifacts", []) or []),
            round=int(entry.get("round", 0) or 0),
            item_key=str(entry.get("item_key", "") or ""),
        )
        for entry in (merged[key] for key in order)
    )


def current_round(raw: Sequence[dict[str, Any]]) -> int:
    """这条会话现在处在**第几轮**（用户消息的条数；从 1 起）。

    界面据此只摆这一轮派出去的子 Agent（契约 v63 第六十二节）。
    """
    return sum(1 for message in raw if str(message.get("type") or "") == "human")


def build(
    conversation_id: str,
    raw: Sequence[dict[str, Any]],
    alive: Any = None,
) -> ConversationSubtasks:
    """这条会话里派出去的子任务（没派过就是空清单）。

    `alive` 是这次委派现在的下落（契约 v66 第六十五节）：给了它，
    "还在跑"才判得了有没有活着的凭据。
    """
    return ConversationSubtasks(
        conversation_id=conversation_id,
        items=collect(raw, alive=alive),
        current_round=current_round(raw),
    )
