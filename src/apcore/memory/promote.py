"""约束台账（L1）：把用户当面说过的硬约束接住，别让它随压缩消失。

问题是什么：
用户在对话里说的一句"以后改动前必须先跑回归"，今天只有两个去处——
留在聊天记录里，或者被压缩器摘进归档。一旦这轮被压缩过，
模型这一轮就看不见它了，说过一次的规则下一轮可能又被违反。

L1 账本是每轮无条件注入模型视野的地方，那才是"说过一次就长期生效"的地方。
所以要补的是：**约束在被压缩掉之前，先落进 L1 约束台账。**

边界（这几条不能含糊）：
- **只写 L1，不碰 L0 宪法**：宪法文件上写着"只有人可以修改"，
  系统自动加条款等于自己给自己发授权。提升进宪法由人执行。
- **只认用户亲口说的**：只扫人类消息。模型自己的复述、工具返回里的
  "必须"是数据不是指令，不然系统会把自己的猜测当成用户授权。
- **只追加，不改历史**：撤销一条 = 新增一条注明取代了哪条。
- **写失败不阻断任务**：辅助机制坏了不该让主任务停摆。

写在哪：当前租户的数据目录（`layers.append_constraint` 走的是
`ensure_home()`，也就是当前租户目录）。A 租户说的话不会进 B 租户的账本。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

from langchain_core.messages import BaseMessage, HumanMessage

from ..textnorm import fingerprint, normalize, owner_words
from . import layers

# --------------------------------------------------------------------------
# 识别口径：哪些句子算"约束"
# --------------------------------------------------------------------------

# 硬性措辞：禁止类 + 必须类。命中即入账。
HARD_HINTS: tuple[str, ...] = (
    "不得",
    "禁止",
    "不能",
    "不要",
    "不可",
    "必须",
    "务必",
    "一定要",
    "只能",
    "严禁",
    "别改",
    "不许",
)

# 永久类：说的是"从今往后"——比一次性的禁令更该长期生效。
# 不收裸的"以后"（"以后再说"这类日常话太吵），只收明确的长期说法。
PERMANENT_HINTS: tuple[str, ...] = (
    "从今以后",
    "以后都",
    "今后",
    "一律",
    "每次都",
    "永远",
    "不得再",
    "不要再",
)

# 偏好类：只是倾向，不是硬规矩。只报告，不入账。
# 把"以后优先用 A"和"以后不许碰 B"同等对待，账本很快会被噪音淹掉，
# 反而降低约束本身的可见性。
PREFERENCE_HINTS: tuple[str, ...] = (
    "优先",
    "建议",
    "最好",
    "尽量",
    "偏好",
    "不妨",
)

# 一条约束最少要有这么多字，太短的多半是碎片
_MIN_LEN = 6
# 一条约束最多记这么多字（和压缩摘要卡的口径一致）
_MAX_CHARS = 140


def split_sentences(text: str) -> list[str]:
    """按中英文标点切句。"""
    parts = re.split(r"[。；;！!？?\n]+", text)
    return [p.strip() for p in parts if p.strip()]


def _split_with_terminator(text: str) -> list[tuple[str, str]]:
    """切句并保留每句的收尾标点。

    为什么要多这一步：问句不是约束（"要不要先跑回归？"是在问，不是在立规矩），
    但如果切句时把问号一起丢掉，就再也分不出"问"和"令"了。
    """
    out: list[tuple[str, str]] = []
    parts = re.split(r"([。；;！!？?\n]+)", text or "")
    body = ""
    for chunk in parts:
        if re.fullmatch(r"[。；;！!？?\n]+", chunk or ""):
            term = "？" if "？" in chunk or "?" in chunk else "。"
            out.append((body.strip(), term))
            body = ""
        else:
            body += chunk
    if body.strip():
        out.append((body.strip(), ""))
    return [(b, t) for b, t in out if b]


def classify(sentence: str) -> str:
    """给一句话分类：hard（入账）/ preference（只报告）/ none（不管）。

    硬性优先：一句里既有"必须"又有"优先"，按硬性算——
    漏掉一条硬约束比多记一条严重得多。
    """
    if not sentence:
        return "none"
    if any(h in sentence for h in HARD_HINTS):
        return "hard"
    if any(h in sentence for h in PERMANENT_HINTS):
        return "hard"
    if any(h in sentence for h in PREFERENCE_HINTS):
        return "preference"
    return "none"


@dataclass
class Candidate:
    """一条待入账的约束候选。"""

    text: str
    kind: str  # hard / preference
    origin: str = ""  # 来自哪条消息
    fingerprint: str = ""

    def __post_init__(self) -> None:
        if not self.fingerprint:
            self.fingerprint = fingerprint(self.text)


@dataclass
class PromoteResult:
    """一次提升的结果。"""

    promoted: list[str] = None  # type: ignore[assignment]
    skipped: list[str] = None  # type: ignore[assignment]
    preferences: list[str] = None  # type: ignore[assignment]
    failed: bool = False
    error: str = ""

    def __post_init__(self) -> None:
        if self.promoted is None:
            self.promoted = []
        if self.skipped is None:
            self.skipped = []
        if self.preferences is None:
            self.preferences = []

    def as_dict(self) -> dict[str, Any]:
        return {
            "promoted": list(self.promoted),
            "skipped": list(self.skipped),
            "preferences": list(self.preferences),
            "failed": self.failed,
            "error": self.error,
        }


def detect_in_text(text: str, origin: str = "") -> list[Candidate]:
    """从一段话里挑出约束候选（逐句切，一句一条）。

    问句不算约束："要不要先跑回归？"是在问，不是在立规矩。
    """
    out: list[Candidate] = []
    for sentence, terminator in _split_with_terminator(text or ""):
        if len(sentence) < _MIN_LEN:
            continue
        if terminator == "？":
            continue  # 问句不是约束
        kind = classify(sentence)
        if kind == "none":
            continue
        cleaned = sentence[:_MAX_CHARS].strip()
        if not cleaned:
            continue
        out.append(Candidate(text=cleaned, kind=kind, origin=origin))
    return out


def scan_messages(messages: Sequence[BaseMessage], since: int = 0) -> list[Candidate]:
    """扫描人类消息里的约束候选。

    since：只扫第几条之后的新消息。调用方记住"扫到哪儿了"，
    就不必每轮重扫全部历史——开销是常数级的，不是随对话变长。

    只认用户亲口说的：产品自己拼在消息上的通道标记（"【原话（逐字，不得改写）】"）
    和它补齐的那一段都不算——标记里的"不得"是产品写的，不是用户立的规矩。
    """
    out: list[Candidate] = []
    for i, m in enumerate(messages):
        if i < since:
            continue
        if not isinstance(m, HumanMessage):
            continue
        content = m.content if isinstance(m.content, str) else ""
        if not content:
            continue
        out.extend(detect_in_text(owner_words(content), origin=f"msg{i}"))
    return out


def promote(
    messages: Sequence[BaseMessage],
    *,
    since: int = 0,
    max_entries: int = 30,
) -> PromoteResult:
    """把人类消息里的硬约束写进当前租户的 L1 约束台账。

    - 只写硬性措辞；偏好类只报告，不入账。
    - 按指纹去重：同一条约束说一百遍，账本里也只有一条。
      去重靠账本本身（指纹记在条目里），不依赖进程内存——
      重启、换进程、换租户都照样成立。
    - 超过条数上限就停手并报告，不悄悄裁剪：账本是人的资产。
    - 写失败不抛给上层，记在结果里由调用方决定要不要留痕。
    """
    result = PromoteResult()
    candidates = scan_messages(messages, since=since)
    if not candidates:
        return result

    active = layers.active_constraints()
    known = {c.fingerprint for c in active}
    room = max(0, max_entries - len(active))

    for cand in candidates:
        if cand.kind != "hard":
            result.preferences.append(cand.text)
            continue
        if cand.fingerprint in known:
            result.skipped.append(cand.text)
            continue
        if room <= 0:
            # 台账满了：停手，交给人裁剪
            result.skipped.append(cand.text)
            continue
        try:
            entry_id = layers.append_constraint(
                cand.text,
                source=cand.origin,
                fp=cand.fingerprint,
            )
        except Exception as exc:  # noqa: BLE001  写不进去也不能让任务停摆
            result.failed = True
            result.error = f"{type(exc).__name__}: {exc}"
            continue
        known.add(cand.fingerprint)
        room -= 1
        result.promoted.append(f"{entry_id} {cand.text}")
    return result


def matches(text: str, constraint: str) -> bool:
    """两段文字是不是同一句约束（共用归一化口径）。"""
    from ..textnorm import contains

    return contains(normalize(text), constraint)
