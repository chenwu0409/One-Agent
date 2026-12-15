"""会话里的待办清单（契约 v42 第四十二节）。

口径三条：

1. **是 Agent 自己报的**：清单由模型调用待办工具写入（`src/apcore/todos.py` 落盘）。
   **模型不调用就没有清单**——界面不摆一份编出来的。
2. **按会话归属判可见**：不是你的会话，连清单都拿不到
   （与会话里的文件树同一条纪律）。
3. **只摆模型写下的**：标题与状态原样给出，界面不改写。
"""
from __future__ import annotations

from ..records import Record
from ..todos import items as read_items


class TodoItemView(Record):
    """一条待办。"""

    id: str
    title: str
    status: str
    status_label: str
    note: str = ""


class ConversationTodos(Record):
    """一条会话的待办清单。"""

    conversation_id: str
    items: tuple[TodoItemView, ...] = ()


def build(conversation_id: str) -> ConversationTodos:
    """读这条会话现在的待办清单（没有就空清单，不报错）。"""
    items = tuple(
        TodoItemView(
            id=str(item.get("id", "")),
            title=str(item.get("title", "")),
            status=str(item.get("status", "")),
            status_label=str(item.get("status_label", "")),
            note=str(item.get("note", "")),
        )
        for item in read_items(conversation_id)
    )
    return ConversationTodos(conversation_id=conversation_id, items=items)
