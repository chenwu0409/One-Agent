"""离线假模型：用来验证图能转、工具能调、预算能拦，不花钱也不联网。

它不模拟智能，只模拟"一次工具调用 + 一次收尾"这个最小闭环。
用途是 CI 冒烟，不要拿它做效果评估。

**它报回来的用量是脚本里写死的假数字**，跟真实分词没有任何关系。
所以它带 `apcore_offline=True` 标记：运行时看到这个标记就知道
"这份用量不能拿去学"——token 估算是拿真实用量校准的，
拿假数字去学会把预算闸门的系数带歪（估小了该拦的不拦）。
"""
from __future__ import annotations

from typing import Any, Callable, Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class ScriptedChatModel(BaseChatModel):
    """按脚本顺序返回消息的假模型。"""

    script: list[AIMessage] = []
    cursor: int = 0
    model_key: str = "fake"
    # 离线标记：用量是假的，不能参与任何"从真实用量学参数"的环节。
    apcore_offline: bool = True

    @property
    def _llm_type(self) -> str:
        return "scripted-fake"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedChatModel":
        # 假模型不校验工具签名，直接返回自身
        return self

    def _generate(
        self,
        messages: Sequence[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        # 目标自检那一问：假模型也按要求答（写了【达成】）。
        # 不这么答，自检就认不出结论，运行会以「结果待核实」收场——
        # 那是真结论，但离线冒烟不该被它绊住。
        probe = " ".join(str(getattr(m, "content", "") or "") for m in messages)
        if "目标自检员" in probe:
            marked = AIMessage(
                content="【达成】\n离线假模型：按脚本走完了最小闭环。",
                response_metadata={"apcore_offline": True},
            )
            return ChatResult(generations=[ChatGeneration(message=marked)])
        idx = min(self.cursor, len(self.script) - 1)
        msg = self.script[idx]
        object.__setattr__(self, "cursor", self.cursor + 1)
        # 每条回话都打上"离线"标记：用量是脚本里写死的假数字，
        # 运行时据此拒绝拿它去校准 token 估算。
        marked = msg.model_copy(
            update={"response_metadata": {**(msg.response_metadata or {}), "apcore_offline": True}}
        )
        return ChatResult(generations=[ChatGeneration(message=marked)])


def _default_script() -> list[AIMessage]:
    return [
        AIMessage(
            content="先看一下项目说明。",
            tool_calls=[
                {"name": "read_file", "args": {"path": "README.md"}, "id": "fake_1"}
            ],
        ),
        AIMessage(
            content=(
                "阶段性结论：项目说明已读取，骨架包含配置、记忆、图运行时、工具与追踪五部分。"
                "证据指针：README.md。下一步：配置 .env 后跑真实任务。"
            )
        ),
    ]


def fake_factory(script: list[AIMessage] | None = None) -> Callable[[str, bool], BaseChatModel]:
    def factory(key: str, with_tools: bool) -> BaseChatModel:
        return ScriptedChatModel(model_key=key, script=script or _default_script())

    return factory
