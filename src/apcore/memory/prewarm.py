"""背景预写摘要（压缩的**提前量**）。

口径来源：所有者 2026-12-18「**压缩提前量要，接受可能白花一次模型调用**」
（对齐 OpenCode 的 background compaction）。

要达到的样子：离该压的窗口还有一段时，就**在后台**先把摘要写好；
会话不中断（不等着它写完）；真到要压的那一刻，**换上**已经写好的那份。

三条纪律：

1. **不挡住会话**：预写在另一个线程里跑，主线程不等它——
   预写没赶上就用正常那一次（多花一次调用，仅此而已）。
2. **没人用上的那次照样花钱**：这是所有者明确接受的代价。
   但**不许报错**：预写失败、预写的内容对不上，都只是"没命中"，
   不是错误，更不许把主流程带崩。
3. **只认得上才用**：预写的摘要带着它覆盖的那一段的指纹；
   到点时对不上（切点挪了位、上一段已经压过），就当没预写过，
   照常写一次新的——**不拿半对不对的摘要去冒充**。

**为什么指纹这么严**：预写的是"某一段消息的摘要"，而压缩发生在**稍后**。
中间又来了新消息、切点挪了位，那份摘要说的就不是这一段了——
硬用等于让模型拿着一份对不上的摘要继续干，比不摘要更坏。
"""
from __future__ import annotations

import contextvars
import hashlib
import threading
from typing import Any, Callable, Sequence

from langchain_core.messages import BaseMessage


class _Entry:
    """一条预写好的摘要。"""

    __slots__ = (
        "mask_before",
        "cut",
        "fingerprint",
        "summary",
        "state",
        "event",
    )

    def __init__(self) -> None:
        #: 这一段从第几条消息开始（= 上一次压到哪儿）
        self.mask_before = 0
        #: 这一段到第几条消息为止（切点）
        self.cut = 0
        #: 这一段的指纹（对不上就不算命中）
        self.fingerprint = ""
        #: 模型写出来的摘要
        self.summary = ""
        #: none（还没预写）／running（正在写）／ready（写好了，等人来取）
        self.state = "none"
        self.event = threading.Event()


_LOCK = threading.Lock()
_ENTRIES: dict[str, _Entry] = {}


def fingerprint(messages: Sequence[BaseMessage], start: int, end: int) -> str:
    """这段消息的指纹（用来判断"预写的还是不是这一段"）。

    用的是**消息身份**（id 与类型），不是正文：
    消息一旦落进历史就不会改写，指纹因此稳定。
    """
    raw = "|".join(
        f"{getattr(m, 'id', '')}:{m.type}" for m in list(messages)[start:end]
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _entry(thread_id: str) -> _Entry:
    with _LOCK:
        entry = _ENTRIES.get(thread_id)
        if entry is None:
            entry = _Entry()
            _ENTRIES[thread_id] = entry
        return entry


def maybe(
    thread_id: str,
    *,
    mask_before: int,
    cut: int,
    fingerprint_value: str,
    summary_fn: Callable[[], str],
    trace: Any = None,
) -> bool:
    """该预写就起一个后台线程写；不该写就什么都不做。

    返回 True = 已经起了一个后台预写；False = 没起（已在写／刚写过／没得写）。

    **一个会话同时只预写一次**：预写过、没人取用之前不再起第二次——
    否则每来一条新消息就白花一次模型调用，那不叫提前量，叫烧钱。
    """
    if not thread_id or cut <= mask_before:
        return False
    entry = _entry(thread_id)
    with _LOCK:
        if entry.state in ("running", "ready"):
            return False
        entry.state = "running"
        entry.mask_before = int(mask_before)
        entry.cut = int(cut)
        entry.fingerprint = str(fingerprint_value)
        entry.summary = ""
        entry.event = threading.Event()

    def worker() -> None:
        try:
            summary = summary_fn()
        except Exception as exc:  # noqa: BLE001  预写失败只是"没命中"，不是错误
            if trace is not None:
                try:
                    trace.write("prewarm_failed", error=f"{type(exc).__name__}: {exc}")
                except Exception:  # noqa: BLE001
                    pass
            with _LOCK:
                entry.state = "none"
                entry.event.set()
            return
        with _LOCK:
            entry.summary = str(summary or "")
            entry.state = "ready"
            entry.event.set()
        if trace is not None:
            try:
                trace.write("prewarm_ready", cut=int(cut), chars=len(entry.summary))
            except Exception:  # noqa: BLE001
                pass

    # 后台线程**不继承**上下文（租户、作用域都在里面）——
    # 不显式带过去的话，这次预写会记到默认租户的账上。
    # 这里把调用方的上下文复制一份带过去。
    ctx = contextvars.copy_context()
    threading.Thread(
        target=ctx.run, args=(worker,), name="compress-prewarm", daemon=True
    ).start()
    return True


def peek(thread_id: str) -> dict[str, Any] | None:
    """看一眼这条会话有没有写好的摘要（**不取走**）。

    取不取由压缩节点决定——取的时候要**核对指纹**，对不上就不取。
    """
    if not thread_id:
        return None
    entry = _entry(thread_id)
    with _LOCK:
        if entry.state != "ready":
            return None
        return {
            "mask_before": int(entry.mask_before),
            "cut": int(entry.cut),
            "fingerprint": entry.fingerprint,
            "summary": entry.summary,
        }


def take(
    thread_id: str,
    *,
    mask_before: int,
    cut: int,
    fingerprint_value: str,
) -> str:
    """取走预写好的摘要（**对得上才给**，对不上当没预写过）。

    取走之后这一轮就算"用掉了"——下一次可以再预写一份新的。
    """
    if not thread_id:
        return ""
    entry = _entry(thread_id)
    with _LOCK:
        if entry.state != "ready":
            return ""
        if (
            int(entry.mask_before) != int(mask_before)
            or int(entry.cut) != int(cut)
            or entry.fingerprint != str(fingerprint_value)
        ):
            # 对不上：中间又来了新消息、切点挪了位——不拿它冒充。
            entry.state = "none"
            entry.summary = ""
            return ""
        summary = entry.summary
        entry.state = "none"
        entry.summary = ""
    return summary


def reset(thread_id: str) -> None:
    """这条会话的预写记录清掉（压过一次之后）。"""
    with _LOCK:
        _ENTRIES.pop(thread_id, None)


def status(thread_id: str) -> dict[str, Any]:
    """这条会话现在的预写状态（给可观测用）。"""
    entry = _entry(thread_id)
    with _LOCK:
        return {
            "state": entry.state,
            "cut": int(entry.cut),
            "mask_before": int(entry.mask_before),
            "chars": len(entry.summary),
        }
