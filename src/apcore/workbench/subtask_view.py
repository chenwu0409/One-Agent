"""会话里派出去的子任务（契约 v42 第四十二节）。

为什么要有它：主人分不清"哪些活是 Agent 自己干的、哪些是子任务干的"——
委派发生了，回执混在过程明细里，要展开好几层才找得到。

口径四条：

1. **只摆真派出去的**：从会话里**真实发生过的委派动作**里读
   （工具 `delegate_task` 的调用与它的结果）。
2. **状态照回执说**：`done`／`blocked`／`failed` 各自的人话，不猜它做成了没有；
   派出去还没回结果的，说「进行中」。
3. **按会话归属判可见**：与待办清单同一条纪律——不是你的会话看不到。
4. **解析不出来就照实说**：回执不是 JSON（被截断、被改写）时，
   只给"已派出"，不硬凑一个结论出来。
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
}

#: 派出去还没回结果。
STATUS_RUNNING = "running"
STATUS_RUNNING_LABEL = "进行中"

#: 追加指令并进了正在跑的那一轮（不是新的一条子任务）。
STATUS_MERGED = "merged"


class SubtaskItem(Record):
    """一个派出去的子任务。"""

    task_id: str
    role: str
    role_label: str
    objective: str
    status: str
    status_label: str
    summary: str = ""
    sub_thread: str = ""


class ConversationSubtasks(Record):
    """一条会话里派出去的子任务。"""

    conversation_id: str
    items: tuple[SubtaskItem, ...] = ()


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


def collect(raw: Sequence[dict[str, Any]]) -> tuple[SubtaskItem, ...]:
    """从会话的原始消息里读出派出去的子任务。

    同一个子会话只留一条（契约 v55 第五十四节第 4 款）：追加指令**并进**
    正在跑的那一轮，不新起一条子任务，所以面板上也不该多出一行。
    """
    rows: list[dict[str, Any]] = []
    by_call: dict[str, dict[str, Any]] = {}
    for message in raw:
        kind = str(message.get("type") or "")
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
                    "merged": False,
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

    # 同一子会话去重：续接的后一轮以最新的状态为准。
    merged: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for row in rows:
        if row["merged"]:
            continue
        key = str(row["sub_thread"]) or f"call:{row['call_id']}"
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
        )
        for entry in (merged[key] for key in order)
    )


def build(conversation_id: str, raw: Sequence[dict[str, Any]]) -> ConversationSubtasks:
    """这条会话里派出去的子任务（没派过就是空清单）。"""
    return ConversationSubtasks(conversation_id=conversation_id, items=collect(raw))
