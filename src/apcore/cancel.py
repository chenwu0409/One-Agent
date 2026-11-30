"""停止信号：主人说「停」，图要知道。

为什么单独一个模块：停止是**跨线程**的事——
HTTP 线程收到「停」，图却跑在后台线程里。两边只能靠一个共享的信号通道通信。

口径（别改）：
- 停止信号**只挡后续**（不再派发、不再调模型），**不追回已发出的动作**。
  已经发出去的外部动作（写文件、发请求、下命令）继续生效，需要时另行对账。
- 停止是**主人**的动作，不是失败。所以对外状态是「已停止」，不是「执行失败」。

信号按 run_id 记（不按租户）：后台图线程拿不到 HTTP 线程的租户上下文，
按租户记会取到错的那一份。租户隔离由服务层保证——只有属于你的 run 才停得动。
"""
from __future__ import annotations

import threading

_LOCK = threading.Lock()
_EVENTS: dict[str, threading.Event] = {}


def event(run_id: str) -> threading.Event:
    """这个 run 的停止信号（没有就建一个）。"""
    key = str(run_id)
    with _LOCK:
        ev = _EVENTS.get(key)
        if ev is None:
            ev = threading.Event()
            _EVENTS[key] = ev
        return ev


def request_stop(run_id: str) -> bool:
    """叫停。返回 True 表示这次是第一次置上信号（重复点不报错）。"""
    ev = event(run_id)
    already = ev.is_set()
    ev.set()
    return not already


def stop_requested(run_id: str) -> bool:
    """这个 run 是不是已经被叫停了。"""
    return event(run_id).is_set()


def clear_stop(run_id: str) -> None:
    """清掉停止信号（新一轮开始时清，免得上一轮的叫停卡住下一轮）。"""
    event(run_id).clear()
