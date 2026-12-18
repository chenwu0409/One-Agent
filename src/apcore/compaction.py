"""手动压缩：主人自己喊一声「把这段压一压」（契约 v44 第四十四节）。

为什么要有它：会话的上下文是**有限**的，装满了会自动压缩（第三十九节那条水位线量着它）——
但主人**看不见压过没有**，也不知道压掉了什么。于是有两种难受：
主人想自己喊一声压一压（现在只能等它到线），以及压完之后不知道模型还剩多少记忆
（接着问下去答得不对味，主人只会觉得「它变傻了」）。

三条纪律：

1. **同一套压缩器、同一把尺子**：手动与自动都走 `memory/compress.py` 与
   `memory/quality.py`——两边不会越走越偏，手动压缩**不豁免**质量红线。
2. **有损，但原文仍在**：压缩只换「下一轮送给模型的上下文」；
   **会话里的消息一条不少**（状态里的原文还在），归档里另存一份。
3. **压不动就如实说**：太短、没收益、压了会丢东西——照实说，不假装压过。

**为什么不在图里加一个「手动」标志**：标志会留在检查点里，
下一轮普通对话会被误判成手动（直接跳过模型调用）。这一层因此**不写标志进状态**，
只写「压过没有」这个**给人看的状态**。
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .memory import compress as comp
from .memory import layers
from .memory import promote as promote_mod
from .memory import quality as quality_mod
from .memory.assemble import estimate_messages, estimate_tokens

#: 手动压缩一律用这一级（结构化摘要）——不因为「还没到线」就跳过，
#: 也不因为「超线太多」就升级到全量重写（全量重写会丢更多细节，主人手动按的那一下
#: 应该是**温和**的那一次）。
FORCE_LEVEL = "L3"

#: 没压成的理由（人话在 `detail` 里给出）。
REASON_OK = ""
REASON_EMPTY = "empty"
REASON_ALREADY = "already"
REASON_SHORT = "short"
REASON_QUALITY = "quality"
REASON_ERROR = "error"

#: 每个会话一把锁：同一条会话不许同时压两次。
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()

#: 正在压的会话（**重复请求合并**用，对齐 OpenCode 的"重复请求会合并"）。
#: 键 = 会话 id，值 = 这一次压完的信号。
_INFLIGHT: dict[str, threading.Event] = {}
#: 每条会话最近一次压缩的结果——重复请求等完就拿它当答案（不压第二次）。
_LAST_RESULT: dict[str, CompactOutcome] = {}
_INFLIGHT_GUARD = threading.Lock()

#: 重复请求最多等多久（秒）：等不到就如实说"还在压"，不傻等。
_MERGE_WAIT_SECONDS = 120.0


@dataclass
class CompactOutcome:
    """手动压缩的结果。

    `ok=False` 时 `reason` 说明**为什么压不动**，`detail` 是给人看的那句话——
    界面直接把 `detail` 摆出来，不自己翻译。
    """

    ok: bool = False
    reason: str = ""
    detail: str = ""
    level: str = ""
    before_tokens: int = 0
    after_tokens: int = 0
    gain: int = 0
    at: str = ""
    #: 压的时候这条会话有多少条消息——用来判「有没有新内容」。
    message_count: int = 0
    #: 压掉的原文在归档里的位置（能回溯）。
    archive_ref: str = ""
    problems: list[str] = field(default_factory=list)

    def to_state(self) -> dict[str, Any]:
        """写进会话状态的那一份（**给人看的状态**，不是给模型的指令）。"""
        return {
            "at": self.at,
            "level": self.level,
            "before_tokens": self.before_tokens,
            "after_tokens": self.after_tokens,
            "gain": self.gain,
            "manual": True,
            "message_count": self.message_count,
            "archive_ref": self.archive_ref,
            "note": self.detail,
        }


def _lock_for(thread_id: str) -> threading.Lock:
    with _LOCKS_GUARD:
        lock = _LOCKS.get(thread_id)
        if lock is None:
            lock = threading.Lock()
            _LOCKS[thread_id] = lock
        return lock


def _merge_digest(prev: str, digest: str) -> str:
    """摘要卡累积，最多保留最近两张——与图里那条口径一致。

    两处用同一段代码，行为才不会分叉；这里薄薄一层包一层，是为了将来两边一起改。
    """
    merged = (prev + "\n\n" + digest).strip() if prev else digest
    if merged.count("## 阶段摘要卡") > 2:
        merged = merged.split("## 阶段摘要卡", 2)[1]
        merged = "## 阶段摘要卡" + merged
    return merged


def _state_values(thread_id: str) -> dict[str, Any]:
    """这条会话现在的状态（读不到就当空）。"""
    from .checkpoint.store import get_store

    try:
        latest = get_store().latest(thread_id)
    except Exception:  # noqa: BLE001 读不到就当没有，不让压缩把会话带崩
        return {}
    if latest is None:
        return {}
    values = getattr(latest, "checkpoint", {}) or {}
    channel_values = values.get("channel_values") or {}
    return channel_values if isinstance(channel_values, dict) else {}


def _write_back(thread_id: str, values: dict[str, Any]) -> None:
    """把压缩结果写回这条会话的状态。

    走的是图自己的 `update_state`——**不直接改检查点文件**（那是存储层的事）。
    `as_node="compress"`：这一份状态本来就是压缩节点该产出的。
    """
    from .graph import build_graph

    app = build_graph(thread_id=thread_id, tools_enabled=False)
    config = {"configurable": {"thread_id": thread_id}}
    app.update_state(config, values, as_node="compress")


def compact_thread(
    thread_id: str,
    *,
    profile: str | None = None,
    stage: str = "",
) -> CompactOutcome:
    """手动压一次这条会话的上下文。

    返回 `CompactOutcome`：**压成了就说压成了，压不动就照实说压不动**——
    调用方（界面）直接把 `detail` 摆出来。

    **重复请求会合并**（对齐 OpenCode）：同一条会话正在压的时候再喊一声，
    这一声不另起一次压缩——等在途那次压完，把**同一次的结果**给回去。
    """
    thread_id = str(thread_id or "").strip()
    if not thread_id:
        return CompactOutcome(reason=REASON_EMPTY, detail="这条会话还没有内容，没什么可压的。")

    with _INFLIGHT_GUARD:
        event = _INFLIGHT.get(thread_id)
        owner = event is None
        if owner:
            event = threading.Event()
            _INFLIGHT[thread_id] = event
    if not owner:
        # 已经有人在压了：等它压完，返回同一次的结果（不压第二次）。
        assert event is not None  # noqa: S101  上面刚判定过
        event.wait(timeout=_MERGE_WAIT_SECONDS)
        with _INFLIGHT_GUARD:
            merged = _LAST_RESULT.get(thread_id)
        if merged is not None:
            return merged
        return CompactOutcome(
            reason=REASON_ALREADY,
            detail="这一轮正在压，请等它压完再看结果。",
        )

    try:
        with _lock_for(thread_id):
            outcome = _compact_locked(thread_id, profile=profile, stage=stage)
    except Exception as exc:  # noqa: BLE001 压崩了也要给主人一句人话
        outcome = CompactOutcome(
            reason=REASON_ERROR,
            detail=f"压缩时出错：{exc}",
        )
    with _INFLIGHT_GUARD:
        _LAST_RESULT[thread_id] = outcome
        _INFLIGHT.pop(thread_id, None)
    event.set()
    return outcome


def _compact_locked(
    thread_id: str,
    *,
    profile: str | None,
    stage: str,
) -> CompactOutcome:
    values = _state_values(thread_id)
    if not values:
        return CompactOutcome(reason=REASON_EMPTY, detail="这条会话还没有内容，没什么可压的。")

    messages = list(values.get("messages", []) or [])
    if not messages:
        return CompactOutcome(reason=REASON_EMPTY, detail="这条会话还没有内容，没什么可压的。")

    creds = values.get("run_credentials", {}) or {}
    if not isinstance(creds, dict):
        creds = {}
    resolved_profile = profile or str(creds.get("profile", "") or "") or None
    resolved_stage = stage or str(values.get("task", "") or "")[:40]

    prev_digest = str(values.get("digest", "") or "")
    prev_mask = int(values.get("mask_before") or 0)
    prev_state = values.get("compact_state", {}) or {}
    if not isinstance(prev_state, dict):
        prev_state = {}

    # 防重复触发：压过之后没有新内容 → 不再压一次（如实说「已经压过了」）。
    if prev_state.get("manual") and int(prev_state.get("message_count", 0) or 0) >= len(messages):
        return CompactOutcome(
            reason=REASON_ALREADY,
            detail="这段已经压过了，没有新的内容可压。",
            message_count=len(messages),
        )

    # 压一次：用**同一套压缩器**，级别钉在结构化摘要那一级（不等水位线）。
    result = comp.compress(
        messages,
        profile=resolved_profile,
        stage=resolved_stage,
        force_level=FORCE_LEVEL,
    )
    if result.level == "none" or result.mask_before <= 0 or result.gain <= 0:
        return CompactOutcome(
            reason=REASON_SHORT,
            detail="这段还太短，压不动——压了也省不下什么。",
            before_tokens=int(result.before_tokens),
            after_tokens=int(result.after_tokens),
            message_count=len(messages),
        )

    # 已经压过的那一段不再压一次：切点没有比先前更靠后，
    # 说明**没有新的内容**可以摘（自动压过一次也是同理）。
    if int(result.mask_before) <= prev_mask:
        return CompactOutcome(
            reason=REASON_ALREADY,
            detail="这段已经压过了，没有新的内容可压。",
            before_tokens=int(result.before_tokens),
            after_tokens=int(result.after_tokens),
            message_count=len(messages),
        )

    # 质量判定：与自动压缩**同一把尺子**——手动压缩不豁免红线。
    original_text = "\n".join(
        m.content if isinstance(m.content, str) else str(m.content)
        for m in messages
    )
    dropped = list(messages[: result.mask_before])
    constraints = comp.extract_constraints(dropped)
    assessment = quality_mod.assess(
        result.digest,
        original_text=original_text,
        constitution_text=layers.constitution(),
        constraints=constraints,
    )
    if assessment.rejected:
        return CompactOutcome(
            reason=REASON_QUALITY,
            detail="这次压了会丢东西（质量红线没过），所以没有压——原文仍然完整。",
            level=result.level,
            before_tokens=int(result.before_tokens),
            after_tokens=int(result.after_tokens),
            message_count=len(messages),
            problems=list(assessment.red_lines),
        )

    # 压缩前兜底：摘掉的那段里，用户当面说过的硬约束先接进台账。
    try:
        backstop = promote_mod.promote(
            dropped,
            since=0,
            max_entries=int(_limit("constraint_max_entries", 30) or 30),
        )
    except Exception:  # noqa: BLE001  兜底写不进去也不能让压缩停摆
        backstop = None

    # 摘掉的起点只往后走：绝不把先前压掉的那段又放回模型的视野里。
    mask_before = max(prev_mask, int(result.mask_before))
    digest = _merge_digest(prev_digest, result.digest)

    kept = list(messages)[mask_before:]
    before_tokens = estimate_messages(messages)
    after_tokens = estimate_messages(kept) + estimate_tokens(digest)

    outcome = CompactOutcome(
        ok=True,
        level=result.level,
        before_tokens=int(before_tokens),
        after_tokens=int(after_tokens),
        gain=max(0, int(before_tokens) - int(after_tokens)),
        at=datetime.now().isoformat(timespec="seconds"),
        message_count=len(messages),
        archive_ref=result.archive_path or "",
        detail=(
            f"压好了：这段从约 {before_tokens} 装到约 {after_tokens}，"
            f"省下约 {max(0, int(before_tokens) - int(after_tokens))}。原文仍然在，随时能翻回去看。"
        ),
    )

    try:
        _write_back(
            thread_id,
            {
                "digest": digest,
                "mask_before": mask_before,
                "compact_state": outcome.to_state(),
            },
        )
    except Exception as exc:  # noqa: BLE001  写不进去就照实说，不能假装压过了
        return CompactOutcome(
            reason=REASON_ERROR,
            detail=f"压好了但没写进去（{type(exc).__name__}），这次不算压过。",
            level=result.level,
            before_tokens=int(before_tokens),
            after_tokens=int(after_tokens),
            message_count=len(messages),
        )

    if backstop is not None and getattr(backstop, "promoted", None):
        # 约束接进台账了：这只是兜底动作，不影响压成的结论。
        pass
    return outcome


def _limit(name: str, default: int) -> int:
    """读一条 limits 配置（读不到就用默认值）。"""
    try:
        from .settings import limits

        return int(limits().get(name, default) or default)
    except Exception:  # noqa: BLE001  配置读不到不该让压缩停摆
        return default


def current_status(thread_id: str) -> dict[str, Any]:
    """这条会话现在的压缩状态（读出口用）。

    没压过就是 `{"compacted": False}`——**不编一个状态出来**。
    """
    return status_of(_state_values(str(thread_id or "").strip()))


def status_of(values: dict[str, Any]) -> dict[str, Any]:
    """从会话状态里读出「压缩状态」（给人看的）。

    没压过就是没压过——**不编一个状态出来**。
    """
    raw = values.get("compact_state", {}) if isinstance(values, dict) else {}
    if not isinstance(raw, dict):
        raw = {}
    return {
        "compacted": bool(raw),
        "at": str(raw.get("at", "") or ""),
        "level": str(raw.get("level", "") or ""),
        "before_tokens": int(raw.get("before_tokens", 0) or 0),
        "after_tokens": int(raw.get("after_tokens", 0) or 0),
        "gain": int(raw.get("gain", 0) or 0),
        "manual": bool(raw.get("manual", False)),
        "message_count": int(raw.get("message_count", 0) or 0),
        "note": str(raw.get("note", "") or ""),
    }
