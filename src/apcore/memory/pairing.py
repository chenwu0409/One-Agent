"""工具调用配对修复（载荷层最后一道护栏）。

**为什么需要它（2026-12-18 实测）**

模型接口要求：**每个工具结果必须紧跟在它对应的工具调用后面**。
上一轮跑一半被中断（关窗、取消、服务重启）时，历史里会留下一条
"带工具调用、但没有对应工具结果"的 AI 消息。主人再来一条新问题时，
这条悬空调用被原样带进载荷，服务商直接拒：

    400 invalid params, tool call result does not follow tool call (2013)

实测现场：2026-12-17 的广马会话被中断后保留在区里，第 626 条是带
`web_search`／`http_fetch` 两个调用却没有结果的 AI 消息，第 627 条是
主人的新问题，第 628 条是这次报错的 AI 消息。

**修法（只动载荷，不动对话历史）**

- 有调用、缺结果 → 在这条 AI 消息**后面**补一条占位结果，
  写明"这次调用没跑完"，让模型知道上一次没做完，可以重做；
- 孤立结果（没有对应调用，或结果排在调用前面）→ 丢掉，
  这类载荷接口一律 400；
- 其它消息原样保留。

**为什么放在装配层而不是修历史**

对话历史是**事实**：那次调用确实没跑完，不许改写成"跑完了"。
但载荷是**视图**：视图只要接口能收、语义不失真就行。
两件事分开，主人翻历史时看到的仍是真实发生过的事。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

#: 补出来的占位结果写什么（模型能看懂，也能当证据留档）。
_PLACEHOLDER = "（这次工具调用没有跑完：上一轮被中断，工具没返回结果。需要的话请重新调用一次。）"


@dataclass
class PairingRepair:
    """修复结果。"""

    messages: list[BaseMessage] = field(default_factory=list)
    #: 补了几条占位结果（有调用、缺结果）。
    filled_calls: int = 0
    #: 丢了几条孤立结果（没有对应调用）。
    dropped_results: int = 0
    #: 挪了几条结果（原来没紧跟在它的调用后面，或顺序不对）。
    reordered_results: int = 0
    #: 修过的调用 id（留档用）。
    filled_ids: list[str] = field(default_factory=list)
    dropped_ids: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.filled_calls or self.dropped_results or self.reordered_results)


def _call_ids(message: BaseMessage) -> list[str]:
    """取一条 AI 消息里发出的工具调用 id（按原顺序）。"""
    ids: list[str] = []
    for tc in getattr(message, "tool_calls", None) or []:
        cid = str(tc.get("id", "") or "")
        if cid:
            ids.append(cid)
    return ids


def _call_names(message: BaseMessage) -> dict[str, str]:
    return {
        str(tc.get("id", "") or ""): str(tc.get("name", "") or "")
        for tc in (getattr(message, "tool_calls", None) or [])
    }


def repair_tool_pairs(messages: Sequence[BaseMessage]) -> PairingRepair:
    """把消息序列修成"调用与结果成对"的样子。

    **接口的硬要求是三条，不止一条**（2026-12-19 实测补齐）：

    1. **邻接**：每条工具结果必须**紧跟**在发起它的 AI 消息后面
       （中间夹一条别的消息，接口一样拒）；
    2. **顺序**：一批调用发出多条调用时，结果的顺序必须与调用**一致**；
    3. **数量**：结果条数必须与调用条数**相等**（少一条 → 补占位；
       多一条或对不上 → 丢掉）。

    修法（只动载荷，不动对话历史）：

    - 有调用、缺结果 → 在这条调用后面补一条占位结果，
      写明"这次调用没跑完"，让模型知道上一次没做完，可以重做；
    - 孤立结果（没有对应调用，或结果排在调用前面）→ 丢掉；
    - 顺序不对或中间夹了别的消息 → **挪到它自己的调用后面**，
      按调用顺序排好（挪的是视图，不是事实）。

    **为什么按"组"重建而不是逐条过滤**：逐条过滤只能保证"每条结果都找得到
    调用"，保证不了邻接与顺序——那正是接口另外两条要求。
    """
    msgs = list(messages)
    repair = PairingRepair()

    # 谁发起的调用：id → 发起位置（第一次发起算数）。
    owner: dict[str, int] = {}
    for i, m in enumerate(msgs):
        if isinstance(m, AIMessage):
            for cid in _call_ids(m):
                owner.setdefault(cid, i)

    # 每条调用能用的结果：**第一条**、且**排在调用后面**的那条。
    # 排在调用前面的、重复的、没有调用的，一律丢掉（接口不收）。
    usable: dict[str, ToolMessage] = {}
    origin: dict[str, int] = {}
    for i, m in enumerate(msgs):
        if not isinstance(m, ToolMessage):
            continue
        tcid = str(getattr(m, "tool_call_id", "") or "")
        if not tcid or tcid not in owner or owner[tcid] >= i:
            # 没有对应调用，或者结果排在调用前面——接口一律拒。
            repair.dropped_results += 1
            if tcid:
                repair.dropped_ids.append(tcid)
            continue
        if tcid in usable:
            # 同一个调用有多条结果：只留第一条，后面的是重复。
            repair.dropped_results += 1
            repair.dropped_ids.append(tcid)
            continue
        usable[tcid] = m
        origin[tcid] = i

    # 按"组"重建：AI 消息（带调用）后面紧跟它自己的结果，顺序与调用一致。
    out: list[BaseMessage] = []
    for i, m in enumerate(msgs):
        if isinstance(m, ToolMessage):
            # 结果由它所属的调用组统一发出；这里跳过（孤立的已经丢了）。
            continue
        out.append(m)
        if not isinstance(m, AIMessage):
            continue
        names = _call_names(m)
        for k, cid in enumerate(_call_ids(m)):
            result = usable.get(cid)
            if result is not None:
                out.append(result)
                # 原来它不在"紧跟第 k 个调用"的位置上 → 记一笔"挪过"。
                if origin.get(cid, -1) != i + 1 + k:
                    repair.reordered_results += 1
                continue
            repair.filled_calls += 1
            repair.filled_ids.append(cid)
            out.append(
                ToolMessage(
                    content=_PLACEHOLDER,
                    tool_call_id=cid,
                    name=names.get(cid, "") or "unknown",
                )
            )

    repair.messages = out
    return repair


def check_tool_pairs(messages: Sequence[BaseMessage]) -> list[str]:
    """检查配对情况，返回问题描述列表（空列表＝配对正常）。

    给评测和体检用：**只看不改**。查的是接口那三条硬要求：
    邻接、顺序、数量，外加"每条结果都找得到调用"。
    """
    msgs = list(messages)
    owner: dict[str, int] = {}
    for i, m in enumerate(msgs):
        if isinstance(m, AIMessage):
            for cid in _call_ids(m):
                owner.setdefault(cid, i)
    results: dict[str, int] = {}
    problems: list[str] = []
    for i, m in enumerate(msgs):
        if isinstance(m, ToolMessage):
            tcid = str(getattr(m, "tool_call_id", "") or "")
            if not tcid:
                problems.append(f"第 {i} 条工具结果没有 tool_call_id")
                continue
            if tcid not in owner:
                problems.append(f"第 {i} 条工具结果没有对应调用（{tcid}）")
                continue
            if owner[tcid] >= i:
                problems.append(f"第 {i} 条工具结果排在调用前面（{tcid}）")
                continue
            if tcid in results:
                problems.append(f"工具结果重复（{tcid}）")
                continue
            results[tcid] = i
    missing = [cid for cid in owner if cid not in results]
    for cid in missing:
        problems.append(f"调用 {cid} 没有对应结果")

    # 邻接、顺序、数量：接口另两条硬要求。
    for i, m in enumerate(msgs):
        if not isinstance(m, AIMessage):
            continue
        ids = _call_ids(m)
        if not ids:
            continue
        following = msgs[i + 1 : i + 1 + len(ids)]
        if len(following) < len(ids) or not all(
            isinstance(x, ToolMessage) for x in following
        ):
            problems.append(
                f"第 {i} 条调用的结果没有紧跟在调用后面"
                f"（应有 {len(ids)} 条，紧跟的只有 {len(following)} 条）"
            )
            continue
        got = [str(getattr(x, "tool_call_id", "") or "") for x in following]
        if got != ids:
            problems.append(
                f"第 {i} 条调用的结果顺序不一致（期望 {ids}，实际 {got}）"
            )
    return problems
