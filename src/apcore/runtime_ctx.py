"""运行时上下文：让"当前这次运行用的模型工厂"能被工具与子 Agent 找到。

为什么需要它：主图可以用离线假模型跑（自检、演示），但主图调工具时不会把
"用哪个模型"传给工具——工具自己会去建模型。如果不把这个信息带下去，
子 Agent 就会绕过假模型直连真实厂商，离线自检当场炸，还白白花真实调用的钱。

实现口径：按 thread 作用域登记（主图 run_task / build_graph 登记，委派时按父
thread 取回），进程内字典 + 锁，退出即失效，不落盘、不进 checkpoint。
"""
from __future__ import annotations

import threading
from typing import Any, Callable

_FACTORIES: dict[str, Callable[..., Any]] = {}
_GRANTS: dict[str, dict[str, Any]] = {}
_SCENARIOS: dict[str, str] = {}
_LOCK = threading.Lock()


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
