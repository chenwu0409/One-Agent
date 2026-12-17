"""LangChain／LangGraph 原生件的调用接缝。

**为什么有这一层**：所有者 2026-12-17 晚问「**这些不应该是 LangChain 内置的
基础功能吗？还需要外部代码来修改吗？**」。核实后的结论（不是凭印象）：

- 我们的循环是**手写的 `StateGraph`**（`src/apcore/graph.py`），**不走 `create_agent`**，
  所以 LangChain 的中间件**不会自动生效**——这是上一版说错的地方；
- 但其中几件是**普通函数／普通数据类**，**可以在我们自己的循环里直接调**：
  `SummarizationMiddleware.before_model(state, runtime)`、
  `ModelRetryMiddleware.wrap_model_call(request, handler)`、
  `ToolErrorMiddleware(on_error=…).wrap_tool_call(request, handler)`、
  `ToolNode.invoke({"messages": [ai]}, runtime=…)`——本机探针实测都跑得通。

**那就把"调库件"收在这一处**：以后库升级，只有这个文件要跟着改，
其余模块只管用我们自己的口径（切点、重试判据、失败措辞、并行范围）。

**口径来源**：`docs/plans/2026-12-17-LangChain原生件采用对照表.md`
（文档 ID `LC-ADOPTION` 0.1，逐条判定"采用／保留自写／混合"）。

**一条硬规矩**：**凡是主人看得见的行为，都不许因为"改用库件"而变**——
切点怎么算、失败怎么措辞、重试几次、结果什么顺序、每个工具跑了多久，
一律照旧。库件算不出来的时候**回退到我们自己的路**，不把异常抛给主人。
"""
from __future__ import annotations

from typing import Any, Callable, Sequence

from langchain_core.messages import BaseMessage, ToolMessage


# --------------------------------------------------------------------------
# 压缩：切点交给 SummarizationMiddleware
# --------------------------------------------------------------------------


def _fake_model() -> Any:
    """一个**永远不会被调用**的替身模型。

    `SummarizationMiddleware` 构造时会对 `model` 做一次 `with_retry` 包装，
    并可能拿它的 profile 算比例；我们**自己传了 token 计数器**，
    所以这个模型只用来满足构造要求——**不会真的发请求**。
    """
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage

    return GenericFakeChatModel(messages=iter([AIMessage(content="（不会被调用）")]))


def plan_cut_with_middleware(
    messages: Sequence[BaseMessage],
    *,
    level: str,
    profile: str | None = None,
    keep_tokens: int | None = None,
) -> int | None:
    """用 LangChain 的 `SummarizationMiddleware` 算保留区起点（切点）。

    **只借它的"何时切／切哪／留多少／成对"**：
    - `keep=("tokens", N)` ＝"最近保留 N 个 token 的原文"（与 OpenCode 的 `keep.tokens` 同口径）；
    - 它自带的切点算法保证**AI 调用与工具结果成对**，不会被拆散；
    - token 计数用**我们自己的估算**（`estimate_messages`，带校准斜率），
      不跟库换一把尺子。

    **归档、摘要卡、证据指针、质量否决、掩码语义仍然归我们**——
    库是"替换式"（删旧消息塞一条摘要），我们是"掩码式"（原消息留在状态里，
    只是下一轮不发给模型）。这里**只取切点**，不取它的摘要文本。

    **返回 None 表示"这个件没给出可用的切点"**（历史本来就短、
    库件报错、形状对不上……），调用方**回退到自己的 `plan_cut`**。
    """
    from langchain.agents.middleware import SummarizationMiddleware
    from langgraph.runtime import Runtime

    from .memory.assemble import estimate_messages
    from .settings import budget_for

    budget = budget_for(profile)
    tail_keep = int(budget.get("tail_keep_messages", 12) or 12)
    # 与我们自己的 plan_cut 同一把尺子：至少留这么多条消息
    # （L4 全量重写时留得少一点，但至少两条）。
    floor = max(2, tail_keep // 2) if level == "L4" else tail_keep

    def _summarizer(dropped: list[BaseMessage]) -> str:
        # 摘要正文**我们自己写**（口径、字数、禁写项都是我们的），
        # 这里只负责让库把切点算出来。
        return "（切点计算用；摘要由我们的摘要卡负责）"

    try:
        middleware = SummarizationMiddleware(
            model=_fake_model(),
            trigger=("tokens", 1),
            keep=("tokens", int(keep_tokens)) if keep_tokens else ("messages", tail_keep),
            token_counter=estimate_messages,
            summarizer=_summarizer,
            # 不裁剪：我们要拿到**全部**被摘掉的消息（归档与证据指针要用）。
            trim_tokens_to_summarize=None,
        )
        runtime = Runtime(context=None, store=None, stream_writer=None, previous=None)
        patch = middleware.before_model({"messages": list(messages)}, runtime)
    except Exception:  # noqa: BLE001 库件不好用就回退我们自己的路
        return None
    if not patch:
        return None
    new_messages = patch.get("messages") or []
    # 库返回的是「删全部 ＋ 一条摘要 ＋ 保留区」；保留区里的消息**就是原对象**，
    # 按身份映射回原列表就能拿到切点。
    index_by_identity = {id(m): i for i, m in enumerate(messages)}
    cut: int | None = None
    for message in new_messages:
        position = index_by_identity.get(id(message))
        if position is not None:
            cut = position
            break
    if cut is None or cut <= 0:
        return None
    # 消息条数下限：至少留 floor 条（与 plan_cut 口径一致）。
    cut = min(cut, max(0, len(messages) - floor))
    if cut <= 0:
        return None
    return cut


# --------------------------------------------------------------------------
# 模型调用：重试交给 ModelRetryMiddleware
# --------------------------------------------------------------------------


def retry_middleware(
    *,
    max_retries: int,
    retry_on: Callable[[Exception], bool],
    delay: float,
) -> Any:
    """造一个 `ModelRetryMiddleware`。

    **重试判据由我们给**（`retry_on`）——库的默认判据会把**超时也重试**，
    而我们的口径是「**结果未知的失败不重试**」（超时／断线重发可能重复扣费、
    重复干活）。次数与退避基数也读我们的配置。
    """
    from langchain.agents.middleware import ModelRetryMiddleware

    return ModelRetryMiddleware(
        max_retries=max(0, int(max_retries)),
        retry_on=retry_on,
        # 退避：**基数 × 2^(第几次)** —— 与我们从前自己写的那套一致
        # （基数 3 秒 → 第一次等 3 秒、第二次等 6 秒），不加抖动。
        backoff_factor=2.0,
        initial_delay=max(0.0, float(delay)),
        max_delay=max(0.0, float(delay)) * (2 ** max(0, int(max_retries))),
        jitter=False,
        # 失败**照旧往上抛**：错误分类与措辞是我们的责任，不让库替我们编。
        on_failure="error",
    )


# --------------------------------------------------------------------------
# 工具异常：交给 ToolErrorMiddleware
# --------------------------------------------------------------------------


def tool_error_middleware(on_error: Callable[[Exception, Any], str]) -> Any:
    """造一个 `ToolErrorMiddleware`。

    **措辞由我们给**（`on_error`）——主人和模型看到的仍然是
    「工具执行失败：{类型}: {原文}」，一个字都不改。
    """
    from langchain.agents.middleware import ToolErrorMiddleware

    return ToolErrorMiddleware(on_error=on_error)


def tool_call_request(
    *,
    name: str,
    args: dict[str, Any],
    call_id: str,
    tool: Any = None,
) -> Any:
    """造一个 `ToolCallRequest`（中间件要用的那件"数据类"）。"""
    from langchain.agents.middleware import ToolCallRequest

    return ToolCallRequest(
        tool_call={"name": name, "args": args, "id": call_id, "type": "tool_call"},
        # 工具对象没有 name 时传 None：中间件会退回用 tool_call 里的名字。
        tool=tool if getattr(tool, "name", None) else None,
        state=None,
        runtime=None,
    )


def tool_message(content: str, *, call_id: str, name: str) -> ToolMessage:
    """造一条工具结果（形状与从前一样）。"""
    return ToolMessage(content=content, tool_call_id=call_id, name=name)
