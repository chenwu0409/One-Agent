"""MAEF 适配层：进程外调用 MAEF 的固定入口，只翻译，不判定。

这一层的全部口径来自 `docs/plans/2026-11-27-MAEF调用面备忘.md`
（阶段 0 只读核对 MAEF CLI 源码 + 本机实跑的结果）。**不得凭本文臆造参数。**

调用形态：

- **进程外**调 `node <MAEF 仓库>/packages/maef-cli/dist/cli.js <command> ...`；
  不嵌进 MAEF 内部函数，不改 MAEF 任何文件。
- 全部按 JSON 解析 **stdout**；**stderr 一律忽略**（Node 的 SQLite 实验性警告
  会打在那里，它不是失败信号）。
- 退出码统一口径：`0` 成功 / `1` 这一轮没跑完 / `2` 用法错 / `3` 拒绝或没读到。
  **1 与 3 都是合法结果**，如实呈报，**不得触发重试**。

四条纪律不许弱化（MAEF 侧已有实现，适配层只能继承不能削弱）：

1. **目标在创建时绑定**：调用方只能报操作名与决定引用，请求不可能指向别的轮次；
2. **决定一次性消费**：跨进程也只消费一次；
3. **报告只读**：读报告不重新计数、不重新判定；
4. **轮次不可重发**：同一轮次只有一次尝试，`resume` 不消耗第二次。

离线可跑：MAEF 没装、没配凭证时，用**假 MAEF 替身**（`fake.py`）跑通全链路。
替身与真身共用同一份契约，所以适配层的代码路径两边都能验证。
"""
from __future__ import annotations

from .client import (
    EXIT_INVALID,
    EXIT_NOT_FINISHED,
    EXIT_OK,
    EXIT_REFUSED,
    MaefClient,
    MaefError,
    MaefResult,
)
from .entries import ENTRIES, Entry, describe, list_entries
from .fake import FakeMaef

__all__ = [
    "ENTRIES",
    "EXIT_INVALID",
    "EXIT_NOT_FINISHED",
    "EXIT_OK",
    "EXIT_REFUSED",
    "Entry",
    "FakeMaef",
    "MaefClient",
    "MaefError",
    "MaefResult",
    "describe",
    "list_entries",
]
