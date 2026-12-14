"""「Agent 做了什么」：把一轮里的思考与工具动作整理成可展开的过程明细。

为什么要有这一层：所有者 2026-12-13 的原话是——"可以把 Agent 做了什么，
也显示在对话窗口吗，如 OpenCode 一样，默认在对话窗口里是收起来的，
但用户可以展开，看到思考和读取、Shell、Grep 等工具操作"。

三条纪律：

1. **过程明细另立一栏，不混进正文**。对外正文照旧裁剪（契约 v14 第 14.5 节）：
   客户界面看到的仍然是模型正式的答复，不带思考过程。
2. **只给带"人批准"权限的内部主体**。客户身份拿不到这一栏——
   内部过程不外流（契约 v25 第 25.3 节）。
3. **只记发生过的事，不加评价**。工具名、参数摘要、结果摘要都取自
   检查点里的真实消息，不补写、不美化。
"""
from __future__ import annotations

import json
import re
from typing import Any, Sequence

#: 模型思考块（推理过程）。内部过程，不进对外正文。
_THINK_BLOCK = re.compile(r"<think>(.*?)</think>", re.S)
#: 没闭合的思考块（模型被截断时会出现）：从标记起整段算思考。
_OPEN_THINK = re.compile(r"<think>(.*)$", re.S)

#: 明细里最多带多少字（够看清做了什么，又不至于把界面撑爆）。
MAX_DETAIL = 400


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(value)


def _clip(text: str) -> str:
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= MAX_DETAIL else flat[:MAX_DETAIL] + "…"


def _args_summary(args: Any) -> str:
    """工具参数摘要：`path=notes.md　limit=20`。"""
    if not isinstance(args, dict) or not args:
        return ""
    parts: list[str] = []
    for key, value in args.items():
        text = _as_text(value).replace("\n", " ").strip()
        if len(text) > 120:
            text = text[:120] + "…"
        parts.append(f"{key}={text}")
    return _clip("　".join(parts))


def _thinking_of(message: dict[str, Any]) -> list[dict[str, Any]]:
    """这条消息里的思考段。"""
    out: list[dict[str, Any]] = []
    content = str(message.get("content") or "")
    for block in _THINK_BLOCK.findall(content):
        text = block.strip()
        if text:
            out.append({"kind": "thinking", "name": "思考", "detail": _clip(text), "status": ""})
    # 没闭合的思考块：先把**已闭合**的那些整段摘掉，剩下的开头才是"未闭合"的那一段。
    # （不先摘的话，同一段思考会被数两遍——界面上就是"思考过程打印两遍"，
    #   那是所有者 2026-12-14 反馈的现象。）
    tail = _OPEN_THINK.search(_THINK_BLOCK.sub("", content))
    if tail is not None and tail.group(1).strip():
        out.append(
            {"kind": "thinking", "name": "思考", "detail": _clip(tail.group(1)), "status": ""}
        )
    extra = message.get("additional_kwargs")
    if isinstance(extra, dict):
        reasoning = extra.get("reasoning_content") or extra.get("reasoning")
        if isinstance(reasoning, str) and reasoning.strip():
            out.append(
                {"kind": "thinking", "name": "思考", "detail": _clip(reasoning), "status": ""}
            )
    return out


def actions_of(message: dict[str, Any]) -> list[dict[str, Any]]:
    """一条助手消息带出的过程明细（思考 + 已发起的工具调用）。"""
    out = _thinking_of(message)
    for call in message.get("tool_calls") or []:
        if not isinstance(call, dict):
            continue
        out.append(
            {
                "kind": "tool",
                "name": str(call.get("name") or ""),
                "detail": _args_summary(call.get("args")),
                "status": "已发起",
            }
        )
    return out


def tool_result_action(message: dict[str, Any]) -> dict[str, Any]:
    """一条工具结果：做了什么、成没成。"""
    status = str(message.get("status") or "").strip()
    return {
        "kind": "tool",
        "name": str(message.get("name") or ""),
        "detail": _clip(_as_text(message.get("content"))),
        "status": status or "已完成",
    }


def segments(raw: Sequence[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """按原始消息的下标给出每一段的过程明细。

    工具结果归到"发起它"的那条助手消息上——这样界面上一个折叠块
    就是"这一段做了什么"（发起 + 结果在一起）。
    """
    out: list[list[dict[str, Any]]] = [[] for _ in raw]
    for index, message in enumerate(raw):
        kind = str(message.get("type") or "")
        if kind == "ai":
            out[index] = actions_of(message)
        elif kind == "tool":
            target = index - 1
            while target >= 0 and str(raw[target].get("type") or "") != "ai":
                target -= 1
            action = tool_result_action(message)
            if target >= 0:
                out[target].append(action)
            else:
                out[index] = [action]
    return out


__all__ = ["MAX_DETAIL", "actions_of", "segments", "tool_result_action"]
