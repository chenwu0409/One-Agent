"""子 Agent 子图：独立状态、独立预算、独立模型路由。

与主图的关系：
- 主图把子任务交给子图，子图**看不到主图对话**（上下文隔离）；
- 子图**必须看到 L0 宪法与 L1 账本**（硬约束不能因为隔离而丢失，这是红线②）；
- 子图有自己的预算闸门：进模型前先算 token，超了就不调模型，直接回 blocked；
- 子图状态写在独立 thread（sub-父任务-子任务），可独立回放与审计；
- 子图不再往下委派（工具集里没有委派工具），深度天然封顶。

子图是完整的 LangGraph 图，可以单独调试、单独路由到不同模型。
"""
from __future__ import annotations

import json
import os
import re
from typing import Annotated, Any, Callable, Sequence, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from .. import sandbox, modelcall
from ..memory import layers
from ..memory import pairing
from ..memory.assemble import estimate_messages, estimate_tokens, mask_tool_results
from ..models import build_chat_model
from ..settings import budget_for, subagent_model
from .. import scenario as scenario_mod
from ..runtime_ctx import register_workspace
from ..tasks.parallel import ResourceLocks
from ..tool_gate import execute_one, plan as gate_plan, rejection_message, tool_map
from ..tools import all_tools, token_cost
from ..trace import TraceWriter
from .contract import (
    STATUS_BLOCKED,
    STATUS_DONE,
    STATUS_FAILED,
    DelegationResult,
    render_request,
)
from .roles import RoleSpec, get_role, tool_round_cap


#: 会写文件的工具：同一路径的写操作要串行（契约 v47 第四十六节）。
WRITE_TOOLS = frozenset({"write_file", "stage_file"})

#: 跨线程共享的写锁：并行委派时，两个子 Agent 写同一个文件要一个写完另一个再写。
_WRITE_LOCKS = ResourceLocks()


class SubAgentState(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    role: str
    task_id: str
    objective: str
    inputs: list[str]
    acceptance: list[str]
    constraints: list[str]
    step: int
    tool_rounds: int
    tokens_used: int
    gate_tokens: int
    done: bool
    blocked_reason: str
    result: dict[str, Any]


def _tool_subset(names: Sequence[str]) -> list[Any]:
    wanted = set(names)
    return [t for t in all_tools() if getattr(t, "name", "") in wanted]


def _write_lock_key(item: Any, workspace: str) -> str:
    """写操作的路径键：同一个绝对路径的写要串行。

    相对路径按子图的工作根目录（与父任务一致）解析；解析不出来就不锁。
    """
    if str(getattr(item, "name", "")) not in WRITE_TOOLS:
        return ""
    args = getattr(item, "args", {}) or {}
    path = str(args.get("path") or "").strip()
    if not path:
        return ""
    if not os.path.isabs(path) and workspace:
        path = os.path.join(workspace, path)
    return os.path.normcase(os.path.abspath(path))


def _assemble_payload(
    state: SubAgentState, role: RoleSpec, *, target: int | None = None, mask_keep: int | None = None
) -> list[BaseMessage]:
    """组装子 Agent 的输入：宪法 + 账本 + 角色说明 + 交接单 + 已有消息。

    注意：宪法与账本是运行时无条件注入的，不依赖模型转述，也绝不进入压缩。

    **旧工具结果要遮蔽**（`tool_mask_keep`）：子 Agent 每查一次就把整份结果
    留在历史里，几轮下来载荷就顶穿子预算硬水位——被拒之后**零产出**，
    父 Agent 拿到的只有一句「超过硬水位」。主图早就有这一层（`assemble.py`
    的 `mask_tool_results`），子图原来漏了，这里补上（口径一致）。

    `target`：这次载荷的上限（token）。装不下就从早期消息开始丢——
    **丢的是载荷视图，不是事实**：状态里的消息一条不少，只是这次不发出去。
    """
    request = {
        "task_id": state.get("task_id", "T?"),
        "role": state.get("role", role.key),
        "objective": state.get("objective", ""),
        "inputs": state.get("inputs", []),
        "acceptance": state.get("acceptance", []),
        "constraints": state.get("constraints", []),
    }
    system = (
        f"{role.title}\n\n{role.prompt}\n\n"
        f"## L0 宪法（最高约束，逐字遵守）\n{layers.constitution()}\n\n"
        f"## L1 账本（目标 / 决策 / 证伪 / 进度）\n{layers.task_card()}\n\n"
        f"## 本次交接单\n{render_request(request)}"
    )
    head: list[BaseMessage] = [HumanMessage(content=system)]
    budget = budget_for(role.budget_profile)
    keep = int(mask_keep if mask_keep is not None else budget.get("tool_mask_keep", 3))
    messages, _masked = mask_tool_results(list(state.get("messages", [])), keep)
    dropped = 0
    if target is not None:
        # 从早期消息开始丢（第一条留着——那是任务说明）。
        while len(messages) > 1 and estimate_messages(head + messages) > target:
            messages.pop(1)
            dropped += 1
    # 配对修复：子 Agent 被中断也会留下"有调用、缺结果"的消息，
    # 带着它发出去接口直接 400（tool call result does not follow tool call）。
    messages = pairing.repair_tool_pairs(messages).messages
    if dropped:
        # 告诉模型：早期内容已经不在这次上下文里了，别再重复做已经做过的事。
        messages = messages + [
            HumanMessage(
                content=(
                    f"（因预算上限，本次上下文里已移出 {dropped} 条早期消息。"
                    "请基于现有信息继续，**不要重复已经查过的事**；"
                    "如果材料已经够了，就直接给结论。）"
                )
            )
        ]
    return head + messages


def _parse_structured(text: str) -> dict[str, Any]:
    """从模型输出里抽取 JSON 对象，容错：找不到就用原文兜底。"""
    if not text:
        return {}
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\n?", "", cleaned)
        cleaned = re.sub(r"```$", "", cleaned.strip())
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError:
            return {}
    return {}


def build_subagent_graph(
    role_key: str,
    *,
    thread_id: str,
    profile: str | None = None,
    model_factory=None,
    checkpointer=None,
    grants: dict[str, Any] | None = None,
    task_id: str | None = None,
    scenario: str = "",
    workspace: str = "",
    inbox: Callable[[], list[str]] | None = None,
):
    """编译子 Agent 子图。

    grants：父级给的授权（人工批准过这次委派时才有写权限）。
    子 Agent 拿不到人，所以它自己不做审批：只读直接放行，改动类
    要么凭父级授权放行，要么退回并说明原因，让主 Agent 去问人。

    task_id：这条花费记到**哪个任务**头上（通常是父任务）。
    不给就记到自己的线程上——那样父任务的闸门就管不到子 Agent 了。

    scenario：场景（作用域）名——父任务收掉的能力，子 Agent 也一样收掉。

    inbox：取走追加指令的入口（契约 v55 第五十四节第 4 款）。父 Agent 在这个
    子任务**正在跑**的时候补一条指令 → 指令进这里，子 Agent 在下一轮动作里
    就能看到，**不新起一条子任务**。不给就没有追加指令。
    """
    role = get_role(role_key)
    # 模型**配置优先**（契约 v47 第四十六节）：评测时要把几个角色指到同一个模型，
    # 否则架构差异里混着模型差异，读数不可解释。
    model_key = subagent_model(role.key, role.model)
    tools = _tool_subset(role.tools)
    # 作用域收能力：父任务关掉的工具，子 Agent 也拿不到
    if scenario:
        tools = scenario_mod.filter_tools(scenario, tools)
    tools_by_name = tool_map(tools)
    budget = budget_for(role.budget_profile)
    effective = int(budget.get("effective", 24000))
    hard = int(budget.get("hard", effective + 8000))
    # 这条子图的花费记到父任务头上（闸门与账都跟着父任务走）
    spend_task = task_id or thread_id
    trace = TraceWriter(thread_id)
    model_cache: dict[str, Any] = {}
    # 工具签名也要发出去、也要计费，闸门必须算上。
    tools_tokens, raw_tools_tokens = token_cost(tools)

    def model_for(with_tools: bool):
        ck = f"{model_key}:{with_tools}"
        if ck not in model_cache:
            if model_factory is not None:
                model_cache[ck] = model_factory(model_key, with_tools)
            else:
                base = build_chat_model(model_key)
                model_cache[ck] = base.bind_tools(tools) if with_tools else base
        return model_cache[ck]

    def _take_instructions() -> list[BaseMessage]:
        """取走父 Agent 在这一轮里补发的追加指令（v55 第五十四节第 4 款）。"""
        if inbox is None:
            return []
        try:
            raw = inbox()
        except Exception:  # noqa: BLE001 取不到就当没有追加指令，不许因此崩掉
            return []
        if isinstance(raw, str):
            raw = [raw]
        try:
            items = [str(item) for item in (raw or []) if str(item).strip()]
        except TypeError:
            return []
        return [HumanMessage(content=item) for item in items]

    def _has_instructions() -> bool:
        """还有没有没被读走的追加指令（收口前要看一眼）。"""
        if inbox is None:
            return False
        try:
            return bool(inbox.peek()) if hasattr(inbox, "peek") else False
        except Exception:  # noqa: BLE001
            return False

    def prepare_node(state: SubAgentState) -> dict[str, Any]:
        """预算闸门：在进模型之前算 token，超了就不调模型。

        顺带把这一轮开头新到的**追加指令**注入进来（父 Agent 在子任务正在跑
        的时候补的指令）：子 Agent 下一轮动作就能看到它。

        顶穿硬水位时**不再直接判零产出**：原来这里直接回 blocked，
        父 Agent 拿到的只有一句「超过硬水位」——干了半天的活全白费。
        现在的口径是三级：
        ① 把历史压到装得下 → 照常干活；
        ② 压不下 → **收束总结**：把已经查到的内容总结出来交给父 Agent；
        ③ 连系统头都装不下 → 才判 blocked（这时候是真的没辙了）。
        """
        payload, tokens = _payload_for(state, tools_cost=tools_tokens)
        trace.write(
            "subagent_prepare",
            role=role.key,
            tokens=tokens,
            effective=effective,
            hard=hard,
        )
        injected = _take_instructions()
        if injected:
            trace.write("subagent_append_received", role=role.key, count=len(injected))
        if tokens > hard:
            # 连系统头都装不下：这一条真的没法发请求了。
            trace.write("subagent_blocked", role=role.key, tokens=tokens, hard=hard)
            return {
                "done": True,
                "gate_tokens": tokens,
                "blocked_reason": f"子任务载荷 {tokens} token 超过子预算硬水位 {hard}，已拒绝调用模型",
            }
        if injected:
            return {"gate_tokens": tokens, "messages": injected}
        return {"gate_tokens": tokens}

    def _payload_for(state: SubAgentState, tools_cost: int = 0) -> tuple[list[BaseMessage], int]:
        """这一轮真正发出去的载荷：按子预算装下，超了就丢早期消息。

        为什么在**载荷层**装而不是改状态：状态里的消息是事实（子 Agent 说过
        什么、查过什么都在那儿），载荷只是视图。原来这里想「裁掉历史」，
        但消息状态是追加型归约器——返回裁剪后的列表不会删掉旧消息，
        裁剪等于没做，载荷照样顶穿硬水位，最后被判零产出。
        """
        payload = _assemble_payload(state, role, target=hard)
        tokens = estimate_messages(payload) + tools_cost
        if tokens > effective:
            # 软水位：再压紧一点（早出的历史先走），别等顶穿硬水位才动手。
            payload = _assemble_payload(state, role, target=effective)
            tokens = estimate_messages(payload) + tools_cost
        return payload, tokens

    def agent_node(state: SubAgentState) -> dict[str, Any]:
        if state.get("done"):
            return {}
        payload, tokens = _payload_for(state, tools_cost=tools_tokens)
        if tokens > hard:  # 兜底闸门，任何路径都不允许绕过
            trace.write("subagent_blocked", role=role.key, tokens=tokens, hard=hard)
            return {
                "done": True,
                "blocked_reason": f"载荷 {tokens} token 超过硬水位 {hard}",
            }
        model = model_for(with_tools=True)
        outcome = modelcall.call_model(key=model_key, model=model, payload=payload,
            thread_id=thread_id, budget_task_id=spend_task, trace=trace, node="subagent",
            estimated_tokens=int(tokens), output_reserve=int(budget.get("output_reserve", 0)),
            profile=role.budget_profile, calibrate_extra=raw_tools_tokens)
        if not outcome.ok:
            return {"done": True, "blocked_reason": outcome.detail or outcome.kind}
        ai = outcome.message
        usage = outcome.usage
        used = int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
        trace.write(
            "subagent_model_call",
            role=role.key,
            model=model_key,
            tokens=tokens,
            tool_calls=[tc.get("name") for tc in (ai.tool_calls or [])],
        )
        return {
            "messages": [ai],
            "step": int(state.get("step", 0)) + 1,
            "tokens_used": int(state.get("tokens_used", 0)) + used,
        }

    def after_agent(state: SubAgentState) -> str:
        if state.get("done"):
            return "finalize"
        ai = None
        for m in reversed(state.get("messages", [])):
            if isinstance(m, AIMessage):
                ai = m
                break
        if ai is not None and getattr(ai, "tool_calls", None):
            return "tools"
        if _has_instructions():
            # 父 Agent 刚补了一条指令：先把它做了再收口（v55 第五十四节第 4 款）。
            trace.write("subagent_append_before_finalize", role=role.key)
            return "prepare"
        return "finalize"

    def tools_node(state: SubAgentState) -> dict[str, Any]:
        """工具节点：子 Agent 也过沙箱，但它自己不能审批。

        口径：
        - 只读：直接执行；
        - 改动类：父级授权过了就放行；没授权就退回，并说清"这需要人工批准"，
          让主 Agent 知道该去问人（子 Agent 拿不到人，问了也没人答）。
        """
        ai = None
        for m in reversed(state.get("messages", [])):
            if isinstance(m, AIMessage):
                ai = m
                break
        calls = list(getattr(ai, "tool_calls", []) or [])
        if not calls:
            return {"tool_rounds": int(state.get("tool_rounds", 0)) + 1}

        plan = gate_plan(calls, grants=grants, scope=scenario or None)
        by_call = {item.call_id: item for item in plan.allowed}
        by_call.update({item.call_id: item for item in plan.needs_approval})
        by_call.update({item.call_id: item for item in plan.denied})

        messages: list[ToolMessage] = []
        for call in calls:
            call_id = str(call.get("id", ""))
            item = by_call.get(call_id)
            if item is None:
                messages.append(
                    ToolMessage(
                        content="工具调用无法识别，已跳过。",
                        tool_call_id=call_id,
                        name=str(call.get("name", "")),
                    )
                )
                continue
            if item.decision.action == sandbox.DENY:
                messages.append(rejection_message(item))
                continue
            if item.decision.action == sandbox.APPROVE:
                messages.append(
                    rejection_message(
                        item,
                        note="子任务无法自行取得人工批准，请交回主任务处理",
                    )
                )
                continue
            tool = tools_by_name.get(item.name)
            if tool is None:
                messages.append(
                    ToolMessage(
                        content=f"工具不存在：{item.name}",
                        tool_call_id=call_id,
                        name=item.name,
                    )
                )
                continue
            # 写同一路径时按路径串行（契约 v47 第四十六节）：
            # 并行委派的两个子 Agent 同改一个文件时，一个写完另一个再写，
            # 不是互相覆盖，也不是让后写的把先写的悄悄盖掉。
            lock_key = _write_lock_key(item, workspace)
            with _WRITE_LOCKS.hold(lock_key):
                messages.append(execute_one(tool, item))

        return {
            "messages": messages,
            "tool_rounds": int(state.get("tool_rounds", 0)) + 1,
        }

    def after_tools(state: SubAgentState) -> str:
        # 追加指令优先：父 Agent 补的指令要在这一轮里被看到（v55 第五十四节第 4 款）。
        if _has_instructions():
            return "prepare"
        # 工具轮次上限：配置说了算（契约 v43 第四十三节）。
        # 不设限时**不判到线**——子 Agent 接着做，另有跑飞保护兜底。
        cap = tool_round_cap(role)
        if cap is not None and int(state.get("tool_rounds", 0)) >= cap:
            trace.write("subagent_tool_cap", role=role.key, rounds=state.get("tool_rounds", 0))
            return "finalize"
        return "prepare"

    def finalize_node(state: SubAgentState) -> dict[str, Any]:
        """收口：产出结构化回执。"""
        result: DelegationResult = {
            "task_id": state.get("task_id", ""),
            "role": role.key,
            "status": STATUS_DONE,
            "summary": "",
            "evidence": [],
            "open_issues": [],
            "artifacts": [],
            "tokens_used": int(state.get("tokens_used", 0)),
            "budget_tokens": effective,
            "sub_thread": thread_id,
        }
        if state.get("done") and state.get("blocked_reason"):
            result["status"] = STATUS_BLOCKED
            result["summary"] = state["blocked_reason"]
            result["open_issues"] = [state["blocked_reason"]]
            trace.write("subagent_result", role=role.key, status=STATUS_BLOCKED)
            return {"result": result, "done": True}

        payload, _tokens = _payload_for(state, tools_cost=0)
        instruction = HumanMessage(
            content=(
                "收口时间。只输出 JSON，字段为 summary（结论先行）、evidence（证据指针数组）、"
                "open_issues（未完成/待确认数组）、artifacts（产出物路径数组）。"
                "不要输出其它文字。"
            )
        )
        model = model_for(with_tools=False)
        sent = list(payload) + [instruction]
        tokens = int(estimate_messages(sent))
        if tokens > hard:
            # 收口指令本身也要算进载荷：再压一压，别让最后这一步被硬水位拒掉。
            payload = _assemble_payload(state, role, target=int(hard * 0.9))
            sent = list(payload) + [instruction]
            tokens = int(estimate_messages(sent))
        outcome = modelcall.call_model(key=model_key, model=model, payload=sent,
            thread_id=thread_id, budget_task_id=spend_task, trace=trace, node="subagent_finalize",
            estimated_tokens=tokens, output_reserve=int(budget.get("output_reserve", 0)),
            over_hard=tokens > hard, profile=role.budget_profile)
        if not outcome.ok:
            blocked = outcome.detail or outcome.kind
            result["status"] = STATUS_BLOCKED
            result["summary"] = blocked
            result["open_issues"] = [blocked]
            trace.write("subagent_result", role=role.key, status=STATUS_BLOCKED)
            return {"result": result, "done": True}
        ai = outcome.message
        usage = outcome.usage
        if usage:
            result["tokens_used"] = int(result["tokens_used"]) + int(usage.get("input_tokens", 0)) + int(
                usage.get("output_tokens", 0)
            )
        data = _parse_structured(str(ai.content))
        if not data:
            result["status"] = STATUS_FAILED
            result["summary"] = str(ai.content)[:500]
            result["open_issues"] = ["模型未输出可解析的结构化回执"]
        else:
            result["summary"] = str(data.get("summary", ""))
            result["evidence"] = [str(x) for x in (data.get("evidence") or [])]
            result["open_issues"] = [str(x) for x in (data.get("open_issues") or [])]
            result["artifacts"] = [str(x) for x in (data.get("artifacts") or [])]
            if not result["summary"]:
                result["status"] = STATUS_FAILED
                result["open_issues"].append("回执缺少结论")
        trace.write(
            "subagent_result",
            role=role.key,
            status=result["status"],
            tokens_used=result["tokens_used"],
        )
        return {"result": result, "done": True, "messages": [ai]}

    graph = StateGraph(SubAgentState)
    graph.add_node("prepare", prepare_node)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tools_node)
    graph.add_node("finalize", finalize_node)

    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "agent")
    graph.add_conditional_edges("agent", after_agent, {"tools": "tools", "finalize": "finalize"})
    graph.add_conditional_edges("tools", after_tools, {"prepare": "prepare", "finalize": "finalize"})
    graph.add_edge("finalize", END)

    # 子 Agent 在同一个项目目录里干活（与父任务一致）
    register_workspace(thread_id, workspace or None)
    return graph.compile(checkpointer=checkpointer)


def run_subagent(
    request: dict[str, Any],
    *,
    thread_id: str,
    profile: str | None = None,
    model_factory=None,
    checkpointer=None,
    grants: dict[str, Any] | None = None,
    task_id: str | None = None,
    scenario: str = "",
    workspace: str = "",
    inbox: Any = None,
) -> DelegationResult:
    """跑一次子 Agent，返回结构化回执。

    task_id：这条花费记到哪个任务头上（父任务）。不给就记到自己的线程上。
    scenario：场景（作用域）名——父任务收掉的能力，子 Agent 也一样收掉。
    workspace：工作根目录（项目目录）——与父任务一致，子 Agent 不许掉回默认根。
    inbox：追加指令的入口（契约 v55 第五十四节第 4 款），不给就没有追加指令。
    """
    role = get_role(str(request.get("role", "")))
    app = build_subagent_graph(
        role.key,
        thread_id=thread_id,
        profile=profile,
        model_factory=model_factory,
        checkpointer=checkpointer,
        grants=grants,
        task_id=task_id,
        scenario=scenario,
        workspace=workspace,
        inbox=inbox,
    )
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 40}
    state = app.invoke(
        {
            "messages": [HumanMessage(content=str(request["objective"]))]
            if request.get("continue_sub") else [],
            "step": 0,
            "tool_rounds": 0,
            "tokens_used": 0,
            "gate_tokens": 0,
            "done": False,
            "blocked_reason": "",
            "result": {},
            "role": role.key,
            "task_id": str(request.get("task_id", "T1")),
            "objective": str(request.get("objective", "")),
            "inputs": list(request.get("inputs", [])),
            "acceptance": list(request.get("acceptance", [])),
            "constraints": list(request.get("constraints", [])),
        },
        config=config,
    )
    result = dict(state.get("result", {}))
    result.setdefault("task_id", str(request.get("task_id", "T1")))
    result.setdefault("role", role.key)
    result.setdefault("status", STATUS_FAILED)
    result.setdefault("summary", "")
    result.setdefault("evidence", [])
    result.setdefault("open_issues", [])
    result.setdefault("artifacts", [])
    result.setdefault("tokens_used", 0)
    result.setdefault("budget_tokens", int(budget_for(role.budget_profile).get("effective", 24000)))
    result["sub_thread"] = thread_id
    return result  # type: ignore[return-value]
