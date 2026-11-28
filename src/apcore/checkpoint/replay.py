"""任务回放：把一个 thread 的 checkpoint 序列还原成可读时间线。

用途：线上出问题时，先回答"这一步之前状态是什么"，再决定是回滚、回放还是改代码。
回放只读，不写状态，因此对生产库是安全的。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..memory.assemble import estimate_messages
from ..settings import ensure_home
from .store import CheckpointStore, get_store


def _trace_events(thread_id: str) -> list[dict[str, Any]]:
    path = ensure_home() / "trace" / f"{thread_id}.jsonl"
    if not path.exists():
        return []
    events: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def replay_timeline(
    thread_id: str,
    store: CheckpointStore | None = None,
    *,
    include_trace: bool = True,
    limit: int | None = None,
) -> dict[str, Any]:
    """返回一个 thread 的完整回放报告。"""
    store = store or get_store()
    items = store.checkpoints(thread_id)
    if limit:
        items = items[-limit:]

    timeline: list[dict[str, Any]] = []
    for tup in items:
        checkpoint = tup.checkpoint or {}
        values = checkpoint.get("channel_values", {}) or {}
        messages = values.get("messages", []) or []
        parent = (tup.parent_config or {}).get("configurable", {}).get("checkpoint_id", "")
        timeline.append(
            {
                "checkpoint_id": str(checkpoint.get("id", "")),
                "parent_checkpoint_id": parent,
                "ts": str(checkpoint.get("ts", "")),
                "source": (tup.metadata or {}).get("source", ""),
                "step": values.get("step", 0),
                "tool_rounds": values.get("tool_rounds", 0),
                "messages": len(messages),
                "tokens": estimate_messages(messages),
                "digest_chars": len(values.get("digest", "") or ""),
                "task": values.get("task", ""),
            }
        )

    report: dict[str, Any] = {
        "thread_id": thread_id,
        "checkpoints": len(items),
        "timeline": timeline,
    }
    # 这一轮是用什么条件跑的（运行凭据）：回放时一眼能看出"当时是什么条件"
    if items:
        last_values = (items[-1].checkpoint or {}).get("channel_values", {}) or {}
        creds = last_values.get("run_credentials")
        if isinstance(creds, dict):
            report["run_credentials"] = creds
    if include_trace:
        report["trace_events"] = _trace_events(thread_id)
    return report


def format_timeline(report: dict[str, Any]) -> str:
    """把回放报告渲染成可读文本（CLI 用）。"""
    lines = [f"thread: {report['thread_id']}  checkpoints: {report['checkpoints']}"]
    creds = report.get("run_credentials")
    if isinstance(creds, dict):
        from ..runcfg import describe

        lines.append(f"  这一轮的条件：{describe(creds)}")
    for item in report.get("timeline", []):
        lines.append(
            f"  {item['ts']}  step={item['step']}  msgs={item['messages']}  "
            f"tokens≈{item['tokens']}  src={item['source']}  id={item['checkpoint_id'][:12]}"
        )
    events = report.get("trace_events", [])
    if events:
        lines.append(f"  -- trace 事件 {len(events)} 条 --")
        for ev in events[-10:]:
            extra = ""
            if ev.get("event") == "model_call":
                extra = f" model={ev.get('model')} tokens={ev.get('tokens')}"
            elif ev.get("event") == "compress":
                extra = f" {ev.get('before')}->{ev.get('after')} level={ev.get('level')}"
            elif ev.get("event") in ("tool_cap", "segment_cap", "turn_cap"):
                extra = f" rounds={ev.get('rounds')} cap={ev.get('cap')}"
            elif ev.get("event") == "auto_continue":
                extra = f" 原因={ev.get('reason')} 第{ev.get('continues')}次"
            lines.append(f"  {ev.get('ts')}  {ev.get('event')}{extra}")
    return "\n".join(lines)
