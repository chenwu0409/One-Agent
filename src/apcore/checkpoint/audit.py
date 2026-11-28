"""审计快照：任务级留痕，分两档。

- 摘要档（默认，自动）：只记录任务、步数、消息条数、token 估算、摘要卡长度等元数据，
  追加写进 `.agent/state/snapshots/<thread>.index.jsonl`。成本极低，可以每次任务都留。
- 完整档（按需，手动）：把某个 checkpoint 的状态全文冻结成 JSON 文件，
  用于事后追责与回归对比。文件在 `.agent/state/snapshots/<thread>/`。

两档都是只追加、不改写，与 L3 归档同性质，不进入任何压缩流程。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from ..memory.assemble import estimate_messages
from ..settings import get_settings


def snapshot_dir() -> Path:
    path = get_settings().state_dir / "snapshots"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _safe(thread_id: str) -> str:
    return "".join(ch for ch in thread_id if ch.isalnum() or ch in "-_.") or "unknown"


def snapshot_path(thread_id: str, checkpoint_id: str) -> Path:
    folder = snapshot_dir() / _safe(thread_id)
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{checkpoint_id}.json"


def index_path(thread_id: str) -> Path:
    return snapshot_dir() / f"{_safe(thread_id)}.index.jsonl"


def _messages_payload(messages: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages or []:
        content = getattr(m, "content", m)
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False, default=str)
        tool_calls = [
            {"name": tc.get("name"), "args": tc.get("args"), "id": tc.get("id")}
            for tc in (getattr(m, "tool_calls", None) or [])
        ]
        out.append(
            {
                "type": getattr(m, "type", m.__class__.__name__),
                "content": content,
                "tool_calls": tool_calls,
                "tool_call_id": getattr(m, "tool_call_id", None),
                "name": getattr(m, "name", None),
            }
        )
    return out


def summary_record(
    thread_id: str,
    state: dict[str, Any],
    *,
    checkpoint_id: str,
    source: str = "manual",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """构造一条摘要记录（元数据级，不含消息全文）。"""
    messages = state.get("messages", []) or []
    record = {
        "ts": f"{datetime.now():%Y-%m-%dT%H:%M:%S}",
        "thread_id": thread_id,
        "checkpoint_id": checkpoint_id,
        "source": source,
        "task": state.get("task", ""),
        "step": state.get("step", 0),
        "tool_rounds": state.get("tool_rounds", 0),
        "turn_rounds": state.get("turn_rounds", 0),
        "messages": len(messages),
        "tokens": estimate_messages(messages),
        "digest_chars": len(state.get("digest", "") or ""),
        "done": bool(state.get("done", False)),
        "snapshot_file": None,
    }
    if extra:
        record.update(extra)
    return record


def append_summary(thread_id: str, record: dict[str, Any]) -> Path:
    """把一条摘要记录追加进索引（只追加，不改写）。"""
    path = index_path(thread_id)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    return path


def snapshot_state(
    thread_id: str,
    state: dict[str, Any],
    *,
    checkpoint_id: str | None = None,
    source: str = "manual",
    extra: dict[str, Any] | None = None,
    full: bool = True,
) -> Path:
    """落一份快照。

    full=True  → 写完整 JSON 文件 + 追加摘要索引，返回文件路径
    full=False → 只追加摘要索引，返回索引文件路径
    """
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    cid = checkpoint_id or f"snap-{stamp}"
    record = summary_record(thread_id, state, checkpoint_id=cid, source=source, extra=extra)

    if not full:
        return append_summary(thread_id, record)

    path = snapshot_path(thread_id, cid)
    payload = {
        "thread_id": thread_id,
        "checkpoint_id": cid,
        "source": source,
        "created_at": record["ts"],
        "task": record["task"],
        "step": record["step"],
        "tool_rounds": record["tool_rounds"],
        "done": record["done"],
        "digest": state.get("digest", ""),
        "payload_report": state.get("payload_report", {}),
        "messages": _messages_payload(state.get("messages", [])),
    }
    if extra:
        payload.update(extra)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    record["snapshot_file"] = str(path)
    append_summary(thread_id, record)
    return path


def snapshot_checkpoint(
    thread_id: str,
    checkpoint: dict[str, Any],
    *,
    checkpoint_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    source: str = "checkpoint",
    full: bool = True,
) -> Path:
    """从 LangGraph 的 checkpoint 字典生成快照。"""
    channel_values = checkpoint.get("channel_values", {}) or {}
    cid = checkpoint_id or str(checkpoint.get("id", "snap"))
    extra: dict[str, Any] = {"checkpoint_ts": checkpoint.get("ts", "")}
    if full:
        # 版本号与元数据只在完整快照里保留，摘要档不带这些冗余字段
        extra["checkpoint_versions"] = checkpoint.get("versions_seen", {})
        extra["metadata"] = metadata or {}
    return snapshot_state(
        thread_id,
        dict(channel_values),
        checkpoint_id=cid,
        source=source,
        extra=extra,
        full=full,
    )


def list_snapshots(thread_id: str) -> list[Path]:
    """完整快照文件列表（手动生成的那些）。"""
    folder = snapshot_dir() / _safe(thread_id)
    if not folder.exists():
        return []
    return sorted(folder.glob("*.json"))


def list_summaries(thread_id: str) -> list[dict[str, Any]]:
    """摘要索引记录列表。"""
    path = index_path(thread_id)
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out
