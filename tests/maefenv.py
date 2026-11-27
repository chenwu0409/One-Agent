"""离线跑一轮 MAEF 需要的隔离环境（替身用）。

**全部落在临时目录里**：不碰主人真实的 `.agent/`，不碰真实的 MAEF 数据根，
不读任何凭证，也不跑真实模型。

这一份就是包里的那一份（`apcore.adapters.maef.offline_env`）——
自检与回归验的是同一批事实，不会有"自检跑的是另一套假材料"。
"""
from __future__ import annotations

from apcore.adapters.maef.offline_env import (  # noqa: F401
    ACCEPTANCE,
    TASK_ID,
    approval_for,
    cli_flags,
    fake_round,
    make_grant,
    make_project,
    make_runtime,
    owner_words,
    prepared,
    reset_fake_state,
    round_inputs,
    submit_body,
)

__all__ = [
    "ACCEPTANCE",
    "TASK_ID",
    "approval_for",
    "cli_flags",
    "fake_round",
    "make_grant",
    "make_project",
    "make_runtime",
    "owner_words",
    "prepared",
    "reset_fake_state",
    "round_inputs",
    "submit_body",
]
