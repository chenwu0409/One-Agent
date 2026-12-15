"""「Agent 做了什么」：把一轮里的思考与工具动作整理成可展开的过程明细。

为什么要有这一层：所有者 2026-12-13 的原话是——"可以把 Agent 做了什么，
也显示在对话窗口吗，如 OpenCode 一样，默认在对话窗口里是收起来的，
但用户可以展开，看到思考和读取、Shell、Grep 等工具操作"。

四条纪律：

1. **过程明细另立一栏，不混进正文**。对外正文照旧裁剪（契约 v14 第 14.5 节）：
   客户界面看到的仍然是模型正式的答复，不带思考过程。
2. **只给带"人批准"权限的内部主体**。客户身份拿不到这一栏——
   内部过程不外流（契约 v25 第 25.3 节）。
3. **只记发生过的事，不加评价**。工具名、参数摘要、结果摘要都取自
   检查点里的真实消息，不补写、不美化。
4. **一次工具调用与它的结果合成一条**（契约 v34 第 34.2 条第 3 款）：
   界面上一个条目＝"做了什么"，点开才看"指令原文与结果"，
   不再拆成"已发起／已完成"两行。

**用时是量出来的**（契约 v34 第 34.2 条第 4 款）：模型思考用时记在
`response_metadata.apcore_think_seconds`，工具执行用时记在
`additional_kwargs.apcore_elapsed_seconds`——都是执行那一刻测的，
随断点落盘，重启后还在。没量到就不显示，不拿估的数充数。
"""
from __future__ import annotations

import json
import re
from typing import Any, Sequence

#: 模型思考块（推理过程）。内部过程，不进对外正文。
_THINK_BLOCK = re.compile(r"<think>(.*?)</think>", re.S)
#: 没闭合的思考块（模型被截断时会出现）：从标记起整段算思考。
_OPEN_THINK = re.compile(r"<think>(.*)$", re.S)

#: 明细里最多带多少字（参数摘要够看清做了什么，又不至于把界面撑爆）。
MAX_DETAIL = 400
#: 结果正文最多带多少字（内容多时界面里自己滚，不截断成看不懂的一句）。
MAX_RESULT = 4000

#: 工具结果的状态 → 人话（界面直接显示）。
_STATUS_LABELS = {
    "success": "已完成",
    "error": "失败",
}


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(value)


def _clip(text: str, limit: int = MAX_DETAIL) -> str:
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= limit else flat[:limit] + "…"


def _clip_result(text: str) -> str:
    """结果正文：保留换行（命令输出分行才有意义），只截超长。"""
    body = str(text or "")
    if len(body) <= MAX_RESULT:
        return body
    return body[:MAX_RESULT] + "…（后面还有，完整内容见日志）"


def _number(holder: Any, key: str) -> float:
    """从消息的元数据里取一个数（取不到就是 0——不猜）。"""
    if not isinstance(holder, dict):
        return 0.0
    try:
        return float(holder.get(key) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _elapsed_of(message: dict[str, Any]) -> float:
    """这条消息上盖着的用时（工具执行用时）。"""
    for key in ("additional_kwargs", "response_metadata"):
        value = _number(message.get(key), "apcore_elapsed_seconds")
        if value > 0:
            return value
    return 0.0


def _think_seconds_of(message: dict[str, Any]) -> float:
    """这一条助手消息的模型调用用时（思考用时）。"""
    return _number(message.get("response_metadata"), "apcore_think_seconds")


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


def _tool_detail(name: str, args: Any) -> str:
    """条目上先摆什么。

    跑命令这一类：**指令原文**（主人要能一眼看到"跑的是什么"），
    别的工具摆参数摘要。
    """
    if isinstance(args, dict):
        command = args.get("command")
        if isinstance(command, str) and command.strip():
            return command.strip()
    return _args_summary(args)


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
    # 思考用时：整条消息只给**第一段思考**记一次（同一个模型调用的时间，
    # 拆成几段摊开会让人以为模型想了好几遍）。
    think_seconds = _think_seconds_of(message)
    for index, item in enumerate(out):
        item["elapsed_seconds"] = think_seconds if index == 0 else 0.0
        item.setdefault("result", "")
    for call in message.get("tool_calls") or []:
        if not isinstance(call, dict):
            continue
        name = str(call.get("name") or "")
        out.append(
            {
                "kind": "tool",
                "name": name,
                "detail": _tool_detail(name, call.get("args")),
                "status": "已发起",
                "call_id": str(call.get("id") or ""),
                "result": "",
                "elapsed_seconds": 0.0,
            }
        )
    return out


def tool_result_action(message: dict[str, Any]) -> dict[str, Any]:
    """一条工具结果：做了什么、成没成。"""
    status = str(message.get("status") or "").strip()
    return {
        "kind": "tool",
        "name": str(message.get("name") or ""),
        "detail": "",
        "status": _STATUS_LABELS.get(status, status or "已完成"),
        "call_id": str(message.get("tool_call_id") or ""),
        "result": _clip_result(_as_text(message.get("content"))),
        "elapsed_seconds": _elapsed_of(message),
    }


def _merge_result(entries: list[dict[str, Any]], action: dict[str, Any]) -> bool:
    """把一条工具结果并进"发起它"的那一条（合成一条，契约 v34 第 34.2 条第 3 款）。"""
    call_id = str(action.get("call_id") or "")
    name = str(action.get("name") or "")
    target = None
    for item in reversed(entries):
        if item.get("kind") != "tool" or item.get("result"):
            continue
        if call_id and str(item.get("call_id") or "") == call_id:
            target = item
            break
        if not call_id and name and str(item.get("name") or "") == name:
            target = item
            break
    if target is None:
        return False
    target["status"] = action.get("status") or target.get("status") or "已完成"
    target["result"] = action.get("result") or ""
    if float(action.get("elapsed_seconds") or 0.0) > 0:
        target["elapsed_seconds"] = float(action.get("elapsed_seconds") or 0.0)
    if not target.get("detail") and action.get("detail"):
        target["detail"] = action["detail"]
    return True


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
            if target >= 0 and _merge_result(out[target], action):
                continue
            out[index] = [action]
    return out


__all__ = [
    "MAX_DETAIL",
    "MAX_RESULT",
    "actions_of",
    "segments",
    "tool_result_action",
]
