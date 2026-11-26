"""健康检查：区分「活着」与「能干活」。

为什么分开：
- **存活**（live）：进程还在不在。进程挂了，重启它；
  数据库慢、某个模型接口抽风，都不是重启进程能解决的——
  这种时候把进程重启一遍，只会把还在排队等它恢复的请求也一起弄死。
- **就绪**（ready）：能不能接活。依赖不可用就先别往这儿发流量。

所以探针的口径是：
- `/health/live` 只看进程本身，不碰任何外部依赖——它必须永远快、永远不误报；
- `/health/ready` 检查真正会影响接活的依赖（数据目录可写、配置能加载、
  限流账本能读）。

**不泄露租户信息**：健康检查是给部署与负载均衡看的，不是给某个租户看的。
这里只报"这个服务本身的状态"，不报谁用了多少、哪个租户的数据在哪。
"""
from __future__ import annotations

import time
from typing import Any

# 进程启动时刻（用来算运行时长）
_STARTED_AT = time.time()


def uptime_seconds() -> float:
    """进程已经跑了多久（秒）。"""
    return round(time.time() - _STARTED_AT, 3)


def _check_home() -> tuple[bool, str]:
    """当前数据目录能不能读写。

    这是"就绪"里最要紧的一项：目录写不进去，任务跑到一半就会失败，
    与其让请求进来再报错，不如直接告诉负载均衡"先别发"。

    只回"能不能读写"，不回目录的绝对路径——健康检查是给部署看的，
    不该顺着它摸到某个租户的数据在哪。
    """
    try:
        import os

        from .tenancy import tenant_home

        home = tenant_home()
        state = home / "state"
        state.mkdir(parents=True, exist_ok=True)
        if not os.access(state, os.W_OK):
            return False, "数据目录不可写"
        return True, "数据目录可读写"
    except Exception as exc:  # noqa: BLE001 探针不该自己崩
        return False, f"{type(exc).__name__}: {exc}"


def _check_config() -> tuple[bool, str]:
    """配置能不能加载（预算、模型、租户三份）。"""
    try:
        from .settings import (
            load_budgets_config,
            load_models_config,
            load_tenants_config,
        )

        load_budgets_config()
        load_models_config()
        load_tenants_config()
        return True, "配置已加载"
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"


def _check_ratelimit() -> tuple[bool, str]:
    """限流账本能不能读（读不了就等于限流失灵，该报不健康）。"""
    try:
        from . import ratelimit as rl

        snap = rl.snapshot()
        return True, (
            f"上限 {snap['max_cost_cny']} 元 / {snap['window_hours']:.0f} 小时，"
            f"已用 {snap['cost_cny']} 元"
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"


def check() -> Any:
    """跑一遍健康检查，返回契约里的 HealthView。"""
    from .contract import HealthView

    checks: dict[str, Any] = {}

    home_ok, home_detail = _check_home()
    checks["storage"] = {"ok": home_ok, "detail": home_detail}

    config_ok, config_detail = _check_config()
    checks["config"] = {"ok": config_ok, "detail": config_detail}

    limit_ok, limit_detail = _check_ratelimit()
    checks["rate_limit"] = {"ok": limit_ok, "detail": limit_detail}

    ready = all(bool(item.get("ok")) for item in checks.values())
    reason = ""
    if not ready:
        bad = [name for name, item in checks.items() if not item.get("ok")]
        reason = f"不健康：{', '.join(bad)}"

    return HealthView(
        live=True,
        ready=ready,
        uptime_seconds=uptime_seconds(),
        checks=checks,
        reason=reason,
    )
