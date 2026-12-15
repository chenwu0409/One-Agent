"""会话的压缩状态（契约 v44 第四十四节）。

口径三条：

1. **压过没有**：没压过就是没压过（`compacted=False`）——**不编一个状态出来**。
2. **是给人看的**：压过没有、什么时候压的、压到了第几级、省了多少、是不是主人手动压的。
3. **不替界面做判断**：界面照着这里给的字段摆，不自己猜"是不是压过了"。
"""
from __future__ import annotations

from ..records import Record


class CompactStatus(Record):
    """一条会话的压缩状态。"""

    conversation_id: str
    #: 压过没有。
    compacted: bool = False
    #: 什么时候压的。
    at: str = ""
    #: 压到了第几级（压缩级别）。
    level: str = ""
    #: 压缩前装了多少（token 估算）。
    before_tokens: int = 0
    #: 压缩后装了多少（token 估算）。
    after_tokens: int = 0
    #: 省了多少。
    gain: int = 0
    #: 是不是主人手动压的。
    manual: bool = False
    #: 人话说明（压成了／为什么没压）。
    note: str = ""


class CompactReceipt(Record):
    """手动压一次的结果。"""

    conversation_id: str
    #: 压成了没有。
    ok: bool = False
    #: 没压成的原因（`busy`／`short`／`quality`／`already`／`empty`／`error`）。
    reason: str = ""
    #: 人话说明——界面直接摆这句，不自己翻译。
    detail: str = ""
    level: str = ""
    before_tokens: int = 0
    after_tokens: int = 0
    gain: int = 0
    at: str = ""
    #: 压完之后的压缩状态（与读出口同一份口径）。
    status: CompactStatus = CompactStatus(conversation_id="")


def build(conversation_id: str, status: dict) -> CompactStatus:
    """按状态字典拼出压缩状态。"""
    return CompactStatus(
        conversation_id=conversation_id,
        compacted=bool(status.get("compacted", False)),
        at=str(status.get("at", "") or ""),
        level=str(status.get("level", "") or ""),
        before_tokens=int(status.get("before_tokens", 0) or 0),
        after_tokens=int(status.get("after_tokens", 0) or 0),
        gain=int(status.get("gain", 0) or 0),
        manual=bool(status.get("manual", False)),
        note=str(status.get("note", "") or ""),
    )


def receipt(conversation_id: str, result: dict) -> CompactReceipt:
    """按结果字典拼出手动压缩的回执。"""
    return CompactReceipt(
        conversation_id=conversation_id,
        ok=bool(result.get("ok", False)),
        reason=str(result.get("reason", "") or ""),
        detail=str(result.get("detail", "") or ""),
        level=str(result.get("level", "") or ""),
        before_tokens=int(result.get("before_tokens", 0) or 0),
        after_tokens=int(result.get("after_tokens", 0) or 0),
        gain=int(result.get("gain", 0) or 0),
        at=str(result.get("at", "") or ""),
        status=build(conversation_id, result.get("status") or {}),
    )
