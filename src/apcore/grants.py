"""授权传递：人工批准过一次的操作，在它的作用域内自动放行。

场景：人批准了"委派子任务"，那么这个子任务里的编码 Agent 写文件、
跑改状态的命令，就不必再问一次——子 Agent 拿不到人，问了也没人答。

通道：进程内登记表（按 thread 作用域，见 runtime_ctx.register_grants）。
主图批了委派 → 把授权登记到父 thread → 委派执行器取出来 → 传给子图。
调用结束就收回，不留后门。

已知边界：授权只在当前进程有效；换进程、换任务一律重新问。
"""
from __future__ import annotations

from typing import Any

# 授权能力名（与 config/sandbox.yaml 里各规则的 grant 字段对应）：
#   write    —— 允许改项目文件、执行会改状态的命令
#   delegate —— 允许把子任务派出去
WRITE = "write"
DELEGATE = "delegate"


def grants_for_decision(grant: str) -> dict[str, Any]:
    """把审批通过的那一项，换成它实际授予的能力。

    - 批了"委派子任务"：子任务内允许改项目（write），也允许继续派（delegate）。
    - 批了"写文件 / 改状态的命令"：只放行这一次调用本身，不扩散。
    """
    if grant == DELEGATE:
        return {DELEGATE: True, WRITE: True}
    if grant == WRITE:
        return {WRITE: True}
    return {}
