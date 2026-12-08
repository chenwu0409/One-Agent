"""并行分支：一条运行里同时跑几条互不依赖的分支，并守住控制面。

口径（段 2）：

* **分支**：计划里每个步骤属于一条分支（``StepSpec.branch``）。同一分支内按
  计划顺序串行，不同分支并发。分支是"车道"，不是"任务"：它不另立任务账。
* **子作用域**：每条分支是一个子作用域，继承父运行的授权、场景、工作目录，
  预算记在**父任务**的账上（不另起一个池子，也不让分支各自为政）。
* **撤销**：父运行的授权被撤销，分支在动手之前就停（不靠事后追认）。
* **取消**：父运行被取消，分支一起停——取消信号显式向下传播到子作用域，
  不是只挡住父运行后面的步骤。
* **共享资源**：两条分支要写同一个文件时按路径串行，不互相覆盖。
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Iterator, Sequence


@dataclass(frozen=True)
class Lane:
    """一条分支车道：分支名 + 这条车道上的步骤（按计划顺序）。"""

    branch: str
    steps: tuple[str, ...]


def plan_lanes(steps: Sequence) -> tuple[Lane, ...]:
    """按分支把步骤分组；车道顺序按分支在计划里第一次出现的顺序。"""
    order: list[str] = []
    grouped: dict[str, list[str]] = {}
    for step in steps:
        branch = str(getattr(step, "branch", "") or "")
        if branch not in grouped:
            grouped[branch] = []
            order.append(branch)
        grouped[branch].append(step.id)
    return tuple(Lane(branch=branch, steps=tuple(grouped[branch])) for branch in order)


def branch_scope(run_id: str, branch: str) -> str:
    """分支的子作用域标识：父运行 + 分支名。没有分支名的步骤用父运行本身。"""
    branch = str(branch or "")
    return f"run:{run_id}:branch:{branch}" if branch else f"run:{run_id}"


def inherit_scope(parent_scope: str, child_scope: str, *, budget_task_id: str) -> None:
    """把父作用域的人工授权、场景、工作目录与预算归属继承给子作用域。

    继承的是**父的值**，不是副本：父的授权被撤销，子作用域下一次读到的就是
    撤销后的状态（登记表里不留后门）。
    """
    from .. import runtime_ctx

    runtime_ctx.register_grants(child_scope, runtime_ctx.get_grants(parent_scope) or None)
    runtime_ctx.register_scenario(child_scope, runtime_ctx.get_scenario(parent_scope))
    runtime_ctx.register_workspace(child_scope, runtime_ctx.get_workspace(parent_scope) or None)
    runtime_ctx.register_budget_task(child_scope, budget_task_id)


def link_scope(parent_run_id: str, child_scope: str) -> None:
    """把子作用域挂到父运行的取消信号上（父停 → 子停）。"""
    from .. import cancel

    cancel.link_child(parent_run_id, child_scope)


class ResourceLocks:
    """一次运行内的共享资源锁：按资源路径串行。

    两条分支要写同一个文件时，一个写完另一个再写——不是互相覆盖，也不是
    让后写的把先写的悄悄盖掉。
    """

    def __init__(self) -> None:
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def lock_for(self, key: str) -> threading.Lock:
        with self._guard:
            lock = self._locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._locks[key] = lock
            return lock

    @contextmanager
    def hold(self, key: str) -> Iterator[None]:
        if not key:
            yield
            return
        with self.lock_for(key):
            yield


def run_lanes(lanes: Sequence[Lane], execute: Callable[[str], None], *,
              stop: threading.Event | None = None, serial: bool = False) -> None:
    """并发跑各条车道；任何一条失败，其余立刻停下，并把失败抛给调用方。

    只有一条车道时按原样顺序执行（不额外开线程），这样"没有并行"的运行与
    之前的串行行为完全一致。

    ``serial=True`` 是**同一份计划的强制串行执行**：车道一条接一条地跑，
    车道内仍按计划顺序，步骤与产物完全相同，只是不再重叠。
    它是协作收益的内部对照——变的只有"是否重叠"这一个变量。
    """
    lanes = tuple(lanes)
    if not lanes:
        return
    if len(lanes) == 1 or serial:
        for lane in lanes:
            for step_id in lane.steps:
                if stop is not None and stop.is_set():
                    return
                execute(step_id)
        return
    failures: list[BaseException] = []

    def worker(lane: Lane) -> None:
        for step_id in lane.steps:
            if stop is not None and stop.is_set():
                return
            try:
                execute(step_id)
            except BaseException as exc:  # noqa: BLE001 - 失败要传给调用方
                failures.append(exc)
                if stop is not None:
                    stop.set()
                return

    with ThreadPoolExecutor(max_workers=len(lanes), thread_name_prefix="branch") as pool:
        for _ in pool.map(worker, lanes):
            pass
    if failures:
        raise failures[0]
