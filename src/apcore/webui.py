"""Web 控制台：一个能看见 Agent 在干什么的最小窗口。

设计取向：
1. **磁盘是真相**——页面显示的是 checkpoint 里的真实状态，不是另存一份对话；
2. **零外部依赖**——单文件 HTML + 原生 JS，不引 CDN，内网/离线可用；
3. **不侵入主图**——通过 SSE 轮询 checkpoint 与 trace，不改图结构。

使用：.\\.venv\\Scripts\\python.exe -m uvicorn apcore.api:app --port 8000
然后浏览器打开 http://127.0.0.1:8000/
"""
from __future__ import annotations

from langgraph.graph.message import add_messages

from .subagents import registry as subagent_registry

import json
import time
from pathlib import Path
from typing import Any, Iterator

from . import contract
from . import runstate
from .checkpoint.store import get_store
from .settings import tool_cap, turn_round_cap

STATIC_DIR = Path(__file__).resolve().parent / "static"
CONSOLE_FILE = STATIC_DIR / "console.html"
CLIENT_JS = STATIC_DIR / "ap-client.js"

#: 单条消息正文的**保底上限**（安全阀，不是业务口径）。
#:
#: 旧值 4000 会在一条正常的长回复中间把它切断——所有者 2026-12-12 实测报过
#: 「刚有一次Agent的回复还未显示全」。现在上限放宽到 20 万字符：
#: 正常回复远远达不到；真到这个量级才算「装不下」，并且如实标成没显示全。
MAX_CONTENT_CHARS = 200_000

# 页面里嵌的版本占位符：服务端把真实版本号填进去
VERSION_PLACEHOLDER = "__CONSOLE_VERSION__"


def console_version() -> str:
    """控制台页面这一版的指纹（页面 + 薄客户端的内容哈希）。

    为什么要有它：主人打开的页面可能**开着很久没刷新**，
    页面里的脚本是旧的（浏览器不会自动换新）。旧脚本不认识新事件格式，
    表现就是"我发了消息，界面一点反应都没有"。
    页面把自己带的版本号跟服务端报的对一下，不一致就自动重载——
    主人不用自己判断"要不要按 F5"。
    """
    import hashlib

    h = hashlib.sha256()
    for f in (CONSOLE_FILE, CLIENT_JS, STATIC_DIR / "task-workbench.js", STATIC_DIR / "intake-workbench.js"):
        if f.exists():
            h.update(f.read_bytes())
    return h.hexdigest()[:12]


def console_page() -> str:
    """返回控制台页面 HTML（带上这一版的版本号）。"""
    if not CONSOLE_FILE.exists():
        return "<html><body><h1>控制台页面缺失</h1></body></html>"
    html = CONSOLE_FILE.read_text(encoding="utf-8")
    return html.replace(VERSION_PLACEHOLDER, console_version())


def client_js() -> str:
    """返回控制台用的薄客户端 JS（请求封装与错误归一）。"""
    if not CLIENT_JS.exists():
        return ""
    return CLIENT_JS.read_text(encoding="utf-8")


def _upstream_truncated(message: Any) -> bool:
    """上游是不是明说「这段没生成完」（模型输出到上限就被供应商截断）。

    这跟"我们自己装不下所以截了"是两回事，界面要分开说：
    前者是模型那边没写完，后者是我们这边没送达。
    """
    meta = getattr(message, "response_metadata", None)
    if isinstance(meta, dict):
        finish = str(meta.get("finish_reason") or "").strip().lower()
        if finish in ("length", "max_tokens"):
            return True
    extra = getattr(message, "additional_kwargs", None)
    if isinstance(extra, dict) and extra.get("truncated"):
        return True
    return False


def _message_view(message: Any) -> dict[str, Any]:
    content = getattr(message, "content", message)
    if not isinstance(content, str):
        content = json.dumps(content, ensure_ascii=False, default=str)
    # 截断只可能有两处原因：我们自己装不下，或上游没写完。两种都如实标出来。
    truncated = len(content) > MAX_CONTENT_CHARS or _upstream_truncated(message)
    tool_calls = [
        {"name": tc.get("name"), "args": tc.get("args"), "id": tc.get("id")}
        for tc in (getattr(message, "tool_calls", None) or [])
    ]
    # 这条回复是哪个模型写的、等了多久（契约 v30 第 30.6 节）。
    # 记在消息自己的 response_metadata 里——产生这条回复的那一刻才知道，
    # 事后推是推不准的。读不到就留空：界面不显示，也不猜。
    meta = getattr(message, "response_metadata", None)
    meta = meta if isinstance(meta, dict) else {}
    elapsed = meta.get("apcore_elapsed_seconds")
    # 主人这条消息带的附件（项目内相对路径）——随消息落盘（契约 v36 第 36.4 条）。
    # 不带出来的话，界面拿不到附件清单，气泡里就摆不出小图／文件牌。
    extra = getattr(message, "additional_kwargs", None)
    extra = extra if isinstance(extra, dict) else {}
    attachments = [str(item) for item in (extra.get("attachments") or [])]
    return {
        "type": "subtask" if getattr(message, "name", None) == subagent_registry.REPORT_NAME
        else getattr(message, "type", "unknown"),
        "content": content[:MAX_CONTENT_CHARS],
        "truncated": truncated,
        "tool_calls": tool_calls,
        "name": getattr(message, "name", None),
        "tool_call_id": getattr(message, "tool_call_id", None),
        "model": str(meta.get("apcore_model") or meta.get("model_name") or ""),
        "elapsed_seconds": float(elapsed) if isinstance(elapsed, (int, float)) else 0.0,
        "attachments": attachments,
    }


def thread_usage_view(thread_id: str, store=None) -> dict[str, Any]:
    """只取这一轮的载荷报告与运行凭据（**不重建消息视图**）。

    为什么单开一个：水位线每次刷新都要看一眼，
    没必要为此把整段对话的消息视图重做一遍（长对话时那才是大头）。
    """
    store = store or get_store()
    latest = store.latest(thread_id)
    if latest is None:
        return {"exists": False}
    values = latest.checkpoint.get("channel_values", {}) or {}
    return {
        "exists": True,
        "payload_report": values.get("payload_report", {}) or {},
        "run_credentials": values.get("run_credentials", {}) or {},
    }


def thread_view(thread_id: str, store=None) -> dict[str, Any]:
    """取一个 thread 的当前状态快照（消息 + 计数 + 载荷报告）。"""
    store = store or get_store()
    latest = store.latest(thread_id)
    if latest is None:
        return {"thread_id": thread_id, "messages": [], "exists": False}
    values = latest.checkpoint.get("channel_values", {}) or {}
    messages = values.get("messages", []) or []
    updates = subagent_registry.updates(thread_id, messages, persist=False)
    if updates:
        messages = add_messages(messages, updates)
    view = {
        "thread_id": thread_id,
        "exists": True,
        "task": values.get("task", ""),
        "step": values.get("step", 0),
        "tool_rounds": values.get("tool_rounds", 0),
        "turn_rounds": values.get("turn_rounds", 0),
        "turn_total_rounds": values.get("turn_total_rounds", 0),
        "auto_continues": values.get("auto_continues", 0),
        "segments": values.get("segments", 0),
        # 上限：**0 表示不设限**（契约 v38 第三十八节）。
        # 界面上按"不设上限"显示，不显示成"0 次"。
        "tool_cap": tool_cap() or 0,
        "turn_round_cap": turn_round_cap() or 0,
        "done": bool(values.get("done", False)),
        # 为什么停 / 在等谁（页面据此显示「已停止」「等待你处理」等）。
        "stop_reason": str(values.get("stop_reason", "") or ""),
        "awaiting_user": bool(values.get("awaiting_user", False)),
        "unverified": bool(values.get("unverified", False)),
        # 这一轮是不是停在"要人来拍板"上（页面据此提示主人回话）。
        "needs_human": _needs_human_flag(messages),
        # 目标自检的结论（页面据此显示「验证情况」）、等什么、为什么停。
        "verify_note": str(values.get("verify_note", "") or ""),
        "awaiting_note": str(values.get("awaiting_note", "") or ""),
        "stop_note": str(values.get("stop_note", "") or ""),
        "checkpoint_id": str(latest.checkpoint.get("id", "")),
        "updated_at": str(latest.checkpoint.get("ts", "")),
        # 这一轮是什么时候开始的（页面据此显示「已用时」）
        "started_at": str(values.get("started_at", "") or ""),
        "payload_report": values.get("payload_report", {}),
        # 按节点的用量与成本（可观测：钱花在哪一段）
        "node_usage": values.get("node_usage", {}),
        # 运行凭据：里面记着这一轮是「对话」还是「任务」。
        # 判定文案要用它——同一句状态词，聊天与任务的说法不一样。
        "run_credentials": values.get("run_credentials", {}) or {},
        "conversation": _conversation_of(
            {"run_credentials": values.get("run_credentials", {}) or {}}
        ),
        "messages": [_message_view(m) for m in messages],
    }
    # 这一轮的处境：状态词 + 人话说明（页面直接显示，不用自己翻译）。
    status, detail = runstate.classify_view(view)
    view["status"] = status
    view["status_label"] = contract.status_label(status, conversation=_conversation_of(view))
    view["detail"] = detail
    return view


def _conversation_of(view: dict[str, Any]) -> bool:
    """这条 thread 是不是对话（聊天）口径。"""
    creds = view.get("run_credentials")
    if isinstance(creds, dict):
        return bool(creds.get("conversation"))
    return False


def _needs_human_flag(messages: list[Any]) -> bool:
    """这一轮是不是停在"要人来拍板"上。

    判据：Agent 最后一条话里写了【待批】。
    页面据此提示主人"它在等你回话"，而不是让人以为它卡住了。
    """
    from .graph import NEEDS_HUMAN_MARK

    for m in reversed(messages or []):
        content = getattr(m, "content", None)
        if not isinstance(content, str):
            content = str(content or "")
        if content:
            return NEEDS_HUMAN_MARK in content
    return False


def _trace_tail(thread_id: str, since: int) -> tuple[list[dict[str, Any]], int]:
    from .checkpoint.replay import _trace_events

    events = _trace_events(thread_id)
    return events[since:], len(events)


def stream_thread(
    thread_id: str,
    interval: float = 0.6,
    max_seconds: int = 1800,
    store=None,
    run_status=None,
) -> Iterator[dict[str, Any]]:
    """事件流：产出 {"event": 名字, "data": 内容} 的字典。

    事件类型：
    - state   ：完整状态快照（首次连接与每次有变化时）
    - trace   ：新增的 trace 事件
    - done    ：任务结束
    - approval：挂在等人审批上
    - idle    ：长时间无变化，连接保持
    run_status：一个可选的回调，返回该 thread 当前任务的真实状态
    （running / done / failed）。它存在的意义是——状态库里 `done` 标记是**上一轮**
    留下的，同一个对话发第二条消息时会先读到旧标记，导致流提前收尾、回复不显示。
    有这个回调时以它为准；没有时退回"状态稳定一帧后判定结束"。
    """
    store = store or get_store()
    sent_messages = -1
    trace_index = 0
    deadline = time.time() + max_seconds
    idle_since = time.time()
    stable_polls = 0

    while time.time() < deadline:
        latest = store.latest(thread_id)
        if latest is None:
            yield {"event": "state", "data": {"thread_id": thread_id, "exists": False, "messages": []}}
            time.sleep(interval)
            continue

        values = latest.checkpoint.get("channel_values", {}) or {}
        messages = values.get("messages", []) or []
        if len(messages) != sent_messages:
            sent_messages = len(messages)
            stable_polls = 0
            idle_since = time.time()
            view = thread_view(thread_id, store)
            yield {"event": "state", "data": view}
        else:
            stable_polls += 1

        new_events, trace_index = _trace_tail(thread_id, trace_index)
        for ev in new_events:
            yield {"event": "trace", "data": ev}

        status = run_status(thread_id) if run_status is not None else None
        if status == contract.STATUS_WAITING_APPROVAL:
            # 挂在等人审批上：工具还没跑过，任务没结束，但要通知前端。
            yield {"event": "approval", "data": {"thread_id": thread_id, "status": status}}
            return
        if status is not None and contract.is_terminal(status):
            # 终态：这一轮不会再自己往前走了（做完 / 失败 / 被叫停 / 停在待核实…）。
            # 具体是哪一种，看 status 字段。
            yield {
                "event": "done",
                "data": {
                    "thread_id": thread_id,
                    "status": status,
                    "status_label": contract.status_label(status),
                },
            }
            return
        if status is None and values.get("done") and stable_polls >= 1:
            # 没有活跃任务记录（老对话或命令行跑的），状态稳定一帧后判定结束
            ended_status, _ = runstate.classify(values)
            yield {
                "event": "done",
                "data": {
                    "thread_id": thread_id,
                    "status": ended_status,
                    "status_label": contract.status_label(ended_status),
                },
            }
            return

        if time.time() - idle_since > 30:
            yield {"event": "idle", "data": {"thread_id": thread_id, "note": "30 秒无变化，连接保持"}}
            idle_since = time.time()

        time.sleep(interval)


def _sse(event: str, data: dict[str, Any]) -> str:
    """把一个事件包成 SSE 帧（HTTP 层用；事件流本身产出的是字典）。"""
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return f"event: {event}\ndata: {payload}\n\n"
