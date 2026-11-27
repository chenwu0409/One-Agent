"""统一事件流：两种消费方式，一个事件结构。

事件结构在 `apcore.contract.Event` 里定义（类型 + 数据），这里只负责
"怎么把它从服务端搬过来"：

- `iter_sse_events(lines)`：把 SSE 文本行解析成事件（HTTP 客户端用）；
- `EventCollector`：回调式消费（不想写 for 循环时用）。

事件类型见 contract.EVENT_TYPES：
run.started / run.state / run.approval / run.done / run.failed / run.idle / trace
"""
from __future__ import annotations

import json
from typing import Any, Callable, Iterable, Iterator

from ..contract import Event


def parse_sse_block(event_name: str, data_text: str) -> Event | None:
    """把一个 SSE 帧（事件名 + 数据文本）变成 Event。"""
    payload: Any = data_text
    try:
        payload = json.loads(data_text) if data_text else {}
    except json.JSONDecodeError:
        payload = {"raw": data_text}
    if not isinstance(payload, dict):
        payload = {"raw": payload}
    data = dict(payload)
    # 服务端把事件类型放在 data 里，这里统一提到 Event.type 上
    kind = event_name or str(data.get("type", "") or "")
    ts = str(data.get("ts", "") or "")
    data.pop("type", None)
    # 服务端发的是 Event 信封：{"type","ts","data"}。
    # 消费方要的是"事件内容"，所以把信封拆开，只留里面那份 data。
    # （没有信封的写法——直接就是内容——照旧能用，不破坏老接入方。）
    inner = data.get("data")
    if isinstance(inner, dict):
        data = dict(inner)
        ts = ts or str(data.get("ts", "") or "")
    return Event(type=kind, ts=ts, data=data)


def iter_sse_events(lines: Iterable[str]) -> Iterator[Event]:
    """解析 SSE 行流（`event:` / `data:` 成对出现，空行收一帧）。"""
    name = ""
    chunks: list[str] = []
    for raw in lines:
        line = raw.rstrip("\n").rstrip("\r")
        if not line:
            if name or chunks:
                ev = parse_sse_block(name, "\n".join(chunks))
                if ev is not None:
                    yield ev
            name = ""
            chunks = []
            continue
        if line.startswith(":"):
            continue
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if key == "event":
            name = value
        elif key == "data":
            chunks.append(value)
    if name or chunks:
        ev = parse_sse_block(name, "\n".join(chunks))
        if ev is not None:
            yield ev


class EventCollector:
    """回调式消费：把事件按类型分发到回调函数。"""

    def __init__(self, on_event: Callable[[Event], None] | None = None):
        self.on_event = on_event
        self.events: list[Event] = []

    def __call__(self, ev: Event) -> None:
        self.events.append(ev)
        if self.on_event is not None:
            self.on_event(ev)

    def of_type(self, event_type: str) -> list[Event]:
        return [e for e in self.events if e.type == event_type]

    @property
    def last(self) -> Event | None:
        return self.events[-1] if self.events else None
