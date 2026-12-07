"""运行时上下文：让"当前这次运行用的模型工厂"能被工具与子 Agent 找到。

为什么需要它：主图可以用离线假模型跑（自检、演示），但主图调工具时不会把
"用哪个模型"传给工具——工具自己会去建模型。如果不把这个信息带下去，
子 Agent 就会绕过假模型直连真实厂商，离线自检当场炸，还白白花真实调用的钱。

实现口径：按 thread 作用域登记（主图 run_task / build_graph 登记，委派时按父
thread 取回），进程内字典 + 锁，退出即失效，不落盘、不进 checkpoint。
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable

_FACTORIES: dict[str, Callable[..., Any]] = {}
_GRANTS: dict[str, dict[str, Any]] = {}
_SCENARIOS: dict[str, str] = {}
# 按作用域登记的工作根目录（项目的本地目录）
_WORKSPACES: dict[str, str] = {}
_BUDGET_TASKS: dict[str, str] = {}
_LOCK = threading.Lock()
_EXECUTION_WORKSPACE: ContextVar[str] = ContextVar("execution_workspace", default="")


@contextmanager
def execution_workspace(path):
    """Bind the trusted workspace to this call context, restoring it on exit."""
    token = _EXECUTION_WORKSPACE.set(str(path))
    try:
        yield
    finally:
        _EXECUTION_WORKSPACE.reset(token)


def current_execution_workspace() -> str:
    return _EXECUTION_WORKSPACE.get()


def register_model_factory(scope: str, factory: Callable[..., Any] | None) -> None:
    """登记某个作用域（通常是 thread_id）使用的模型工厂。"""
    with _LOCK:
        if factory is None:
            _FACTORIES.pop(scope, None)
        else:
            _FACTORIES[scope] = factory


def get_model_factory(scope: str | None) -> Callable[..., Any] | None:
    """取某个作用域的模型工厂，没有就返回 None（表示走真实模型）。"""
    if not scope:
        return None
    with _LOCK:
        return _FACTORIES.get(scope)


def clear_model_factories() -> None:
    """清空所有登记（测试用）。"""
    with _LOCK:
        _FACTORIES.clear()
        _GRANTS.clear()
        _SCENARIOS.clear()
        _WORKSPACES.clear()
        _BUDGET_TASKS.clear()


def register_budget_task(scope: str, task_id: str) -> None:
    """Bind a checkpoint/thread to its trusted business budget identity."""
    with _LOCK:
        _BUDGET_TASKS[scope] = task_id or scope


def get_budget_task(scope: str) -> str:
    with _LOCK:
        return _BUDGET_TASKS.get(scope, scope)


def register_grants(scope: str, grants: dict[str, Any] | None) -> None:
    """登记某个作用域的人工授权（空字典 = 收回）。"""
    with _LOCK:
        if not grants:
            _GRANTS.pop(scope, None)
        else:
            _GRANTS[scope] = dict(grants)


def get_grants(scope: str | None) -> dict[str, Any]:
    """取某个作用域的人工授权。"""
    if not scope:
        return {}
    with _LOCK:
        return dict(_GRANTS.get(scope) or {})


def register_scenario(scope: str, scenario: str) -> None:
    """登记某个作用域（通常是 thread_id）使用的场景名。"""
    with _LOCK:
        if not scenario:
            _SCENARIOS.pop(scope, None)
        else:
            _SCENARIOS[scope] = scenario


def get_scenario(scope: str | None) -> str:
    """取某个作用域的场景名（没有就是空串 = 不额外收放能力）。"""
    if not scope:
        return ""
    with _LOCK:
        return str(_SCENARIOS.get(scope) or "")


def register_workspace(scope: str, path: str | Path | None) -> None:
    """登记某个作用域（通常是 thread_id）的工作根目录。

    工作根目录 = 工具读写与执行命令的落脚点。没登记就用默认根
    （仓库本身）。子 Agent 沿用父任务的工作根（见 `subagents/delegate.py`）。
    """
    if not scope:
        return
    with _LOCK:
        if path is None:
            _WORKSPACES.pop(scope, None)
        else:
            _WORKSPACES[scope] = str(path)


def get_workspace(scope: str | None) -> str:
    """取某个作用域的工作根目录（没有就是空串 = 用默认根）。"""
    if not scope:
        return ""
    with _LOCK:
        return str(_WORKSPACES.get(scope) or "")
