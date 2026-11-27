"""核心边界：核心运行时不得依赖适配层。

分层口径（见 `docs/plans/2026-11-27-接入MAEF作为数字分身方案.md`）：

- **核心运行时**（图、状态、记忆、契约、服务、工具、闸门）不认识任何具体领域；
- **适配层**（`apcore/adapters/<领域>/`）知道那个领域怎么说话。

为什么这条要守：核心一旦 import 适配层，领域概念就漏进核心了。
换领域就不再是"加个适配层 + 加份场景配置"，而是要动核心——泛化就成了口号。

**接缝面（CLI / HTTP 接口 / 控制台 / 自检）不算核心运行时**：
它们本来就要把各领域的能力露给人看，按需 import 适配层是对的。
但它们只能**转发**，不能把领域判定写进核心逻辑里。
"""
from __future__ import annotations

from pathlib import Path

# 核心运行时模块（相对 apcore 包）。这些不得 import 适配层。
CORE_RUNTIME_MODULES = (
    "graph.py",
    "contract.py",
    "service.py",
    "models.py",
    "runcfg.py",
    "scenario.py",
    "budget.py",
    "preauth.py",
    "ratelimit.py",
    "tools.py",
    "tool_gate.py",
    "sandbox.py",
    "runtime_ctx.py",
    "projects.py",
    "picker.py",
    "observability.py",
    "settings.py",
    "approvals.py",
    "grants.py",
    "constitution.py",
    "memory/assemble.py",
    "memory/layers.py",
    "memory/calibration.py",
    "checkpoint/store.py",
    "checkpoint/replay.py",
    "subagents/graph.py",
    "subagents/delegate.py",
    "subagents/roles.py",
    "subagents/contract.py",
)


def core_runtime_files() -> list[Path]:
    """核心运行时模块的文件列表（不存在的跳过）。"""
    import apcore

    root = Path(apcore.__file__).resolve().parent
    out: list[Path] = []
    for rel in CORE_RUNTIME_MODULES:
        path = root / rel
        if path.exists():
            out.append(path)
    return out


def offenders() -> list[str]:
    """核心里对适配层的依赖（一条一条说清楚）。"""
    found: list[str] = []
    for path in core_runtime_files():
        rel = path.name
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped.startswith(("import ", "from ")):
                continue
            # 只看本项目的适配层（langchain_mcp_adapters 是第三方包，不算）
            if "apcore.adapters" in stripped or "from .adapters" in stripped:
                found.append(f"{rel}: {stripped}")
    return found
