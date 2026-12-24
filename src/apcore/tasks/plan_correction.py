"""默认那条路径（plan-v1）的参数纠正：只读能力失败后，让模型改参数重调。

E2 真跑查出的产品缺陷，官方候选执行器先修了；默认这条路径（按计划执行）
原来一个字没改，于是同样的笔误照样把整次交付毁掉。这一份把同一条口径
搬到默认路径上。

五条口径（与官方候选执行器同一句）：

1. **只读能力本体报错＝已知失败**：确定什么都没发生（没写文件、没改状态），
   动作记成 ``failed``（不是「效果未知」），**不把整次运行判死**。
2. **失败原因要可操作**：失败种类与原因回给模型（例如「差的是哪一列」），
   让它改这一步的参数重调。
3. **锁死的值模型改不动**：上一步产出的值（``StepOutputInput``）是产品给的
   事实，模型改了也不认；只有这一步自己声明的字面量参数可以改。
4. **改要有上限**：最多改 3 回（``MAX_TOOL_ARGUMENT_CORRECTIONS``），
   改不过来就停（问题码 ``tool_failed``）——别拿额度硬扛一次改不过来的调用。
5. **写类能力一个口径都不放松**：效果可能已经发生的，仍旧走
   「效果未知 → 恢复核对」，仍旧要人核对。
"""
from __future__ import annotations

import json
from typing import Any

from ..records import Record

#: 纠正记录在通用记录表里的种类名。
CORRECTION_KIND = "StepArgumentCorrection"

#: 执行期用量台账上记的节点名（这一问是「改参数」，不是「写正文」）。
NODE = "plan_correction"


class StepArgumentCorrection(Record):
    """一步参数被纠正过的现场：改了几回、现在用哪份参数、上一回为什么失败。

    记下来是为了**恢复时接着改**：一次运行停下来之后再来一次，要接着上回
    改到第几回、用哪份参数，不能从头再来一遍（更不能把上回改对的参数丢掉）。
    """

    run_id: str
    step_id: str
    task_id: str
    capability: str
    corrections: int
    operation_key: str
    args: dict[str, Any]
    error_type: str = ""
    reason: str = ""

    @property
    def identity(self) -> str:
        return f"{self.run_id}:{self.step_id}"


def parse_arguments(content: str) -> dict[str, Any] | None:
    """从模型回话里取出参数对象；取不出就返回 ``None``（这次纠正不算数）。

    模型有时会带上代码围栏或前后解释——**只取第一个 JSON 对象**，
    取不出就不猜（宁可这一次纠正不算数，也不要拿半句话去派发）。
    """
    text = str(content or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        parts = text.split("```")
        text = parts[1] if len(parts) > 1 else text
        if text[:4].lower() == "json":
            text = text[4:]
        text = text.strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def correct_arguments(*, model_key: str, preauth_id: str, task_id: str, run_id: str,
                      capability: Any, objective: str, args: dict[str, Any],
                      locked: set[str], error_type: str, reason: str,
                      model_factory: Any = None, dry: bool = False) -> dict[str, Any] | None:
    """问模型：这一步的参数该怎么改。改不出来就返回 ``None``。

    模型调用走既有 ``modelcall``：计量、预算闸、授权闸都在那一层，
    预算归属仍是**这条任务**（与执行期生成正文那一步同一套口径）。
    """
    if not model_key or model_key == "none":
        return None
    from langchain_core.messages import HumanMessage, SystemMessage

    from ..memory.assemble import estimate_messages
    from ..modelcall import call_model
    from ..models import build_chat_model
    from ..execution.models import AuthorizedModel

    system = ("你是参数纠正助手：刚才这一步的工具调用失败了，你要给出**这一次调用应该用的参数**。"
              "只输出一个 JSON 对象（参数名 → 参数值），不要解释、不要客套、不要 Markdown 围栏。"
              "「本次可改的参数」以外的字段照抄「当前参数」——那些值是产品锁死的，改了也不认。"
              "参数值必须符合「参数格式」里的约束。")
    payload = {
        "这一步的目标": objective,
        "这次调用的能力": getattr(capability, "id", ""),
        "失败类型": error_type,
        "失败原因": reason,
        "当前参数": args,
        "本次可改的参数": sorted(name for name in args if name not in locked),
        "参数格式": capability.input_model.model_json_schema(),
    }
    messages = [SystemMessage(content=system),
                HumanMessage(content=json.dumps(payload, ensure_ascii=False))]
    if model_factory is not None:
        base = model_factory(model_key, True)
    elif dry:
        from ..fake import fake_factory

        base = fake_factory()(model_key, True)
    else:
        base = build_chat_model(model_key)
    outcome = call_model(key=model_key, model=AuthorizedModel(base, model_key, preauth_id),
                         payload=messages, thread_id="plan_correction:" + run_id,
                         budget_task_id=task_id, node=NODE,
                         estimated_tokens=int(estimate_messages(messages)))
    if not outcome.ok:
        return None
    return parse_arguments(str(getattr(outcome.message, "content", "") or ""))
