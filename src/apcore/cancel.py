"""停止信号：主人说「停」，图要知道。

为什么单独一个模块：停止是**跨线程**的事——
HTTP 线程收到「停」，图却跑在后台线程里。两边只能靠一个共享的信号通道通信。

口径（别改）：
- 停止信号**只挡后续**（不再派发、不再调模型），**不追回已发出的动作**。
  已经发出去的外部动作（写文件、发请求、下命令）继续生效，需要时另行对账。
- 停止是**主人**的动作，不是失败。所以对外状态是「已停止」，不是「执行失败」。

信号按 run_id 记（不按租户）：后台图线程拿不到 HTTP 线程的租户上下文，
按租户记会取到错的那一份。租户隔离由服务层保证——只有属于你的 run 才停得动。

子作用域（M3 段 2 的并行分支）：父运行停下来时，子作用域必须一起停。
所以信号可以**向下传播**：把子作用域挂在父运行下，叫停父运行时把挂在下面的
子作用域一并置上信号；子作用域自己不产生对外状态，只跟着父运行走。
"""
from __future__ import annotations

import threading

_LOCK = threading.RLock()
_EVENTS: dict[str, threading.Event] = {}
_CHILDREN: dict[str, set[str]] = {}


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
    """叫停。返回 True 表示这次是第一次置上信号（重复点不报错）。

    挂在下面的子作用域一并置上信号：父停则子停（取消要向下传播）。
    """
    ev = event(run_id)
    with _LOCK:
        already = ev.is_set()
        ev.set()
        for child in _descendants(run_id):
            event(child).set()
    return not already


def stop_requested(run_id: str) -> bool:
    """这个 run 是不是已经被叫停了。"""
    return event(run_id).is_set()


def clear_stop(run_id: str) -> None:
    """清掉停止信号（新一轮开始时清，免得上一轮的叫停卡住下一轮）。"""
    event(run_id).clear()
    with _LOCK:
        for child in _descendants(run_id):
            event(child).clear()


def link_child(parent_id: str, child_id: str) -> None:
    """把子作用域挂在父运行下：父运行被叫停时，子作用域一起停。"""
    parent = str(parent_id)
    child = str(child_id)
    if not parent or not child or parent == child:
        return
    with _LOCK:
        _CHILDREN.setdefault(parent, set()).add(child)


def children_of(parent_id: str) -> tuple[str, ...]:
    """父运行下面挂着哪些子作用域（按登记顺序）。"""
    with _LOCK:
        return tuple(sorted(_CHILDREN.get(str(parent_id), set())))


def _descendants(parent_id: str) -> tuple[str, ...]:
    """父运行下面的所有子作用域（含孙作用域）。"""
    seen: list[str] = []
    queue = [str(parent_id)]
    visited = {str(parent_id)}
    while queue:
        current = queue.pop(0)
        for child in sorted(_CHILDREN.get(current, set())):
            if child in visited:
                continue
            visited.add(child)
            seen.append(child)
            queue.append(child)
    return tuple(seen)
