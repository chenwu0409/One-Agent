"""样本够格判据：什么样的真实对话值得进评测集。

为什么要有这道闸：
评测集最怕的不是样本少，是被稀释。冒烟测试对话（"你好""说句话""测试一下"）
攒到几十条，样本总数是上去了，红线存活率却变成在测"能不能把废话保住"——
这种样本测不出压缩到底有没有把关键约束摘丢，反而让人以为评测在保护真东西。

判据只看三件事，都是结构事实，不猜语义：
- **消息条数**：太少撑不起一次有意义的压缩；
- **有效用户诉求**：用户真提了要求（"你好"不算）；诉求条数下限看的是
  "有几条真诉求"，长度下限看的是"单条诉求是不是有内容"；
- **证据指针**：路径/行号/sha/错误码——没有可核对的东西，红线无从核对。

阈值写在 `config/eval.yaml` 里，不写死在代码里：口径要能随时调，
报告里也要说得清凭什么收、凭什么不收。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

from langchain_core.messages import BaseMessage, HumanMessage

from .spec import EvalCase


@dataclass(frozen=True)
class IntakeThresholds:
    """够格判据的阈值。"""

    min_messages: int = 8
    min_intents: int = 1
    min_intent_chars: int = 12
    min_evidence: int = 1

    @classmethod
    def from_config(cls, config: dict[str, Any] | None = None) -> "IntakeThresholds":
        from ..settings import load_eval_config

        raw = dict((config or load_eval_config()).get("sample_intake", {}) or {})
        defaults = cls()

        def _int(key: str) -> int:
            try:
                return int(raw.get(key, getattr(defaults, key)))
            except (TypeError, ValueError):
                return int(getattr(defaults, key))

        return cls(
            min_messages=_int("min_messages"),
            min_intents=_int("min_intents"),
            min_intent_chars=_int("min_intent_chars"),
            min_evidence=_int("min_evidence"),
        )


@dataclass
class IntakeVerdict:
    """一条对话的够格判定结果。

    `reasons` 写的是"为什么没收"，是给人看的业务说法，不是内部代号。
    """

    ok: bool
    reasons: list[str] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)

    @property
    def summary(self) -> str:
        if self.ok:
            return "够格"
        return "；".join(self.reasons)


def message_text(message: Any) -> str:
    """取一条消息的正文（兼容 dict 与 LangChain 消息两种形态）。"""
    content = message.get("content", "") if isinstance(message, dict) else getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            parts.append(str(item.get("text", "")) if isinstance(item, dict) else str(item))
        return "\n".join(parts)
    return str(content)


def message_kind(message: Any) -> str:
    """取消息类型（human / ai / tool）。"""
    if isinstance(message, dict):
        return str(message.get("type", "human"))
    return str(getattr(message, "type", "human"))


def count_intents(messages: Sequence[Any], *, min_chars: int) -> list[str]:
    """挑出"像样的用户诉求"。

    标准只有一条：用户说的，去掉首尾空白后至少 `min_chars` 个字。
    "你好""说句话""测试一下"都达不到这个长度，自然被排除在外。
    """
    out: list[str] = []
    for m in messages:
        if message_kind(m) != "human" and not isinstance(m, HumanMessage):
            continue
        text = message_text(m).strip()
        if len(text) >= min_chars:
            out.append(text)
    return out


def count_evidence(messages: Sequence[Any]) -> list[str]:
    """抽出可核对的证据指针（路径/行号/sha/错误码）。"""
    from ..memory.compress import _extract_evidence

    found: list[str] = []
    seen: set[str] = set()
    for m in messages:
        for pointer in _extract_evidence(message_text(m), limit=12):
            if pointer in seen:
                continue
            seen.add(pointer)
            found.append(pointer)
    return found


def assess_intake(
    messages: Sequence[Any],
    thresholds: IntakeThresholds | None = None,
) -> IntakeVerdict:
    """判断一段对话够不够格进评测集。"""
    th = thresholds or IntakeThresholds.from_config()
    total = len(messages)
    intents = count_intents(messages, min_chars=th.min_intent_chars)
    evidence = count_evidence(messages)

    reasons: list[str] = []
    if total < th.min_messages:
        reasons.append(f"消息只有 {total} 条，不足 {th.min_messages} 条")
    if len(intents) < th.min_intents:
        reasons.append(
            f"像样的用户诉求只有 {len(intents)} 条，不足 {th.min_intents} 条"
            f"（少于 {th.min_intent_chars} 字的按冒烟话处理）"
        )
    if len(evidence) < th.min_evidence:
        reasons.append(f"没有可核对的证据指针，不足 {th.min_evidence} 条")

    return IntakeVerdict(
        ok=not reasons,
        reasons=reasons,
        stats={
            "messages": total,
            "intents": len(intents),
            "evidence": len(evidence),
        },
    )


# 样本状态：active = 正常计入统计；retired = 已降级，不计入统计但文件保留。
STATUS_ACTIVE = "active"
STATUS_RETIRED = "retired"


def assess_case(case: Any, thresholds: IntakeThresholds | None = None) -> IntakeVerdict:
    """给**一条已入库的样本**做体检。

    与 `assess_intake` 的区别：这条判据不只管"新来的对话能不能收"，
    还要回头看"已经入库的样本还该不该算数"——人工入库那侧也可能有冒烟对话。

    三条规则：
    - **合成样本**永远算够格。它们是手工设计的，本来就是拿来测压缩路径的，
      用"真实对话够不够格"去卡它们是拿错尺子。
    - **人工豁免优先**：样本文件里写了 `status: active` 就是"人认定它够格"，
      判据不许推翻人的决定（写了 `status: retired` 同理）。
    - 其余按判据自动判定。
    """
    override = str(getattr(case, "status", "") or "").strip().lower()
    if override == STATUS_ACTIVE:
        return IntakeVerdict(ok=True, reasons=["人工认定够格"], stats={})
    if override == STATUS_RETIRED:
        reason = str(getattr(case, "status_reason", "") or "").strip()
        return IntakeVerdict(
            ok=False,
            reasons=[reason or "人工认定不够格"],
            stats={},
        )
    if str(getattr(case, "source", "")) == "synthetic":
        return IntakeVerdict(ok=True, reasons=[], stats={})
    return assess_intake(getattr(case, "messages", []) or [], thresholds)
