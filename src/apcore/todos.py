"""会话内的待办清单（契约 v42 第四十二节）。

为什么要有它：主人交办一件多步的事，**看不到 Agent 自己说要做哪几步、做到哪一步了**。
这份清单本来只存在于模型的上下文里——落成盘，主人就看得见了。

四条纪律：

1. **是 Agent 自己报的**：由模型调用待办工具写入。模型不调用就没有清单——
   **不假装 Agent 列过清单**（验收口径是"列了看得见"，不是"一定列"）。
2. **落在会话名下**：清单写进当前租户自己的状态目录、按会话分别存放。
   重启还在，不同会话各有一份，不串。
3. **状态就四种**：待办／进行中／已完成／已取消。界面照这四种显示，不自己翻译。
4. **不猜、不改写**：只摆模型写下的标题与状态，不润色、不补写。

为什么不用"任务制的 plan"来顶替：任务制的 plan 是**任务**的东西（要在任务页里放行才跑），
会话里的这段讨论没有任务，也没有放行——清单只是**看得见的进度**，不是承诺。
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from .records import Record
from .settings import ensure_home

#: 状态文件（租户自己的状态目录下）。
STATE_FILE = "todos.json"

STATUS_PENDING = "pending"
STATUS_DOING = "doing"
STATUS_DONE = "done"
STATUS_CANCELLED = "cancelled"

#: 状态 → 人话（界面直接显示，不自己翻译）。
STATUS_LABELS: dict[str, str] = {
    STATUS_PENDING: "待办",
    STATUS_DOING: "进行中",
    STATUS_DONE: "已完成",
    STATUS_CANCELLED: "已取消",
}

#: 认得的四种状态。其它的当"待办"处理（不猜，也不报错）。
KNOWN_STATUSES = tuple(STATUS_LABELS)

_LOCK = threading.Lock()


class TodoEntry(Record):
    """模型写的一条待办（工具入参）。"""

    #: 这一步要做什么（一句话）。
    title: str = Field(min_length=1, max_length=200)
    #: 状态：待办／进行中／已完成／已取消。
    status: Literal["pending", "doing", "done", "cancelled"] = STATUS_PENDING
    #: 补充说明（可不给）。
    note: str = Field(default="", max_length=500)


class TodoUpdateRequest(Record):
    """工具入参：完整的一份清单。"""

    items: tuple[TodoEntry, ...] = ()



def state_path() -> Path:
    """清单落在哪儿（当前租户自己的状态目录）。"""
    return ensure_home() / "state" / STATE_FILE


def _load() -> dict[str, Any]:
    path = state_path()
    if not path.exists():
        return {"threads": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"threads": {}}
    if not isinstance(raw, dict):
        return {"threads": {}}
    threads = raw.get("threads")
    if not isinstance(threads, dict):
        return {"threads": {}}
    return {"threads": threads}


def _save(data: dict[str, Any]) -> None:
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _normalize(entry: Any, index: int) -> dict[str, Any] | None:
    """把模型写的一条待办收拾成规整的形状。"""
    if not isinstance(entry, dict):
        return None
    title = str(entry.get("title", "") or "").strip()
    if not title:
        return None
    status = str(entry.get("status", "") or "").strip().lower()
    if status not in KNOWN_STATUSES:
        status = STATUS_PENDING
    note = str(entry.get("note", "") or "").strip()
    return {
        "id": f"t{index + 1}",
        "title": title[:200],
        "status": status,
        "status_label": STATUS_LABELS[status],
        "note": note[:500],
    }


def set_items(thread_id: str, entries: Any) -> list[dict[str, Any]]:
    """把这一条会话的待办清单整个换掉。

    模型每次报清单都是报**完整的一份**（OpenCode 的 `todowrite` 也是这个口径），
    所以这里是整体替换，不做增量合并——合并就得猜"这一条对应哪一条"。

    换不了就**如实说**：写不进去时抛异常，由工具回一句实话，
    不假装写成了。
    """
    tid = str(thread_id or "").strip()
    if not tid:
        raise ValueError("没能确定当前会话，待办清单没有保存")
    items: list[dict[str, Any]] = []
    raw = entries if isinstance(entries, (list, tuple)) else []
    for index, entry in enumerate(raw):
        item = _normalize(entry, index)
        if item is not None:
            items.append(item)
    with _LOCK:
        data = _load()
        threads = data["threads"]
        threads[tid] = {
            "items": items,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        _save(data)
    return items


def items(thread_id: str) -> list[dict[str, Any]]:
    """读这条会话现在的待办清单（没有就空清单，不报错）。"""
    tid = str(thread_id or "").strip()
    if not tid:
        return []
    with _LOCK:
        data = _load()
    entry = data["threads"].get(tid)
    if not isinstance(entry, dict):
        return []
    raw = entry.get("items")
    if not isinstance(raw, list):
        return []
    return [dict(item) for item in raw if isinstance(item, dict)]


def summary(items_: list[dict[str, Any]]) -> str:
    """给模型回的一句人话：清单现在是什么样。"""
    if not items_:
        return "待办清单已清空。"
    counts: dict[str, int] = {}
    for item in items_:
        label = str(item.get("status_label") or "")
        counts[label] = counts.get(label, 0) + 1
    parts = [f"{label} {count} 条" for label, count in counts.items()]
    return f"已更新待办清单（共 {len(items_)} 条：{'，'.join(parts)}）。"


def current_thread_id() -> str:
    """当前这一轮跑在哪个会话（拿不到就空——不猜）。"""
    try:
        from langgraph.config import get_config

        cfg = get_config() or {}
        return str((cfg.get("configurable") or {}).get("thread_id") or "")
    except Exception:  # noqa: BLE001 脱离图运行时调用时退化成空
        return ""


__all__ = [
    "KNOWN_STATUSES",
    "STATUS_CANCELLED",
    "STATUS_DONE",
    "STATUS_DOING",
    "STATUS_LABELS",
    "STATUS_PENDING",
    "current_thread_id",
    "items",
    "set_items",
    "state_path",
    "summary",
]
