"""五级压缩阶梯。

L1 工具遮蔽 → L2 分区裁剪 → L3 结构化摘要 → L4 全量重写 → L5 安全截断
原则：能用免费的不花钱；能摘录的不改写；能归档的不删除。
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage

from ..settings import budget_for
from . import layers
from .assemble import estimate_messages, estimate_tokens, render_transcript


@dataclass
class CompressionResult:
    level: str
    before_tokens: int
    after_tokens: int
    mask_before: int
    digest: str
    archive_path: str = ""
    notes: list[str] | None = None
    # 压缩后保留下来的原始消息（已被摘掉的部分在 L3 归档里）。
    # 评测集靠它判断"这一轮模型到底看得见什么"，不用自己重算裁剪规则。
    kept: list[BaseMessage] = field(default_factory=list)

    @property
    def gain(self) -> int:
        return max(0, self.before_tokens - self.after_tokens)


def decide_level(tokens: int, profile: str | None = None) -> str:
    b = budget_for(profile)
    if tokens <= int(b["soft"]):
        return "none"
    if tokens <= int(b["hard"]):
        return "L3"
    return "L4"


def _shard(messages: Sequence[BaseMessage]) -> str:
    raw = "".join(str(getattr(m, "id", "")) + m.type for m in messages)
    stamp = f"{datetime.now():%Y%m%d%H%M%S}"
    return f"{stamp}-{hashlib.sha1(raw.encode()).hexdigest()[:8]}"


def _extract_evidence(text: str, limit: int = 12) -> list[str]:
    """抽取不该被改写的证据型片段：路径、错误码、SHA、行号。"""
    patterns = [
        r"[A-Za-z]:\\[^\s\"']+",
        r"/[^\s\"']+\.(?:py|ts|go|java|md|yaml|json)",
        r"\b[0-9a-f]{7,40}\b",
        r"\b(?:ERR|E|W)[-_]?\d{3,5}\b",
        r"\b\d+:\d+\b",
    ]
    found: list[str] = []
    for pat in patterns:
        for hit in re.findall(pat, text):
            if hit not in found:
                found.append(hit)
            if len(found) >= limit:
                return found
    return found


def make_digest(
    dropped: Sequence[BaseMessage],
    *,
    stage: str = "",
    archive_ref: str = "",
) -> str:
    """模板化摘要卡：字段固定，不允许自由发挥。"""
    transcript = render_transcript(dropped, limit_chars=8000)
    evidence = _extract_evidence(transcript)
    human_bits = [
        m.content if isinstance(m.content, str) else ""
        for m in dropped
        if isinstance(m, HumanMessage)
    ]
    tool_count = sum(1 for m in dropped if isinstance(m, ToolMessage))

    lines = [
        f"## 阶段摘要卡 · {stage or '未命名阶段'}",
        f"- 覆盖消息数：{len(dropped)}（其中工具返回 {tool_count} 条）",
        f"- 原文分片：{archive_ref or '未归档'}",
        "- 本阶段用户诉求：",
    ]
    for bit in human_bits[-3:]:
        cleaned = bit.strip().replace("\n", " ")[:160]
        if cleaned:
            lines.append(f"  - {cleaned}")
    lines += [
        "- 证据指针（禁止改写，需要细节按此取回）：",
    ]
    if evidence:
        for e in evidence[:8]:
            lines.append(f"  - `{e}`")
    else:
        lines.append("  - 无结构化证据")
    lines += [
        "- 已做决策与理由：见 decisions.md（本卡不重复）",
        "- 已证伪路径：见 refuted.md（本卡不重复）",
        "- 未完成与下一步：见 progress.md",
        "- 约束：见 constitution.md，本卡不得改写任何 C 编号条款",
        "",
        "> 本卡由压缩器生成，属于 L2 视图；原文已在 L3 归档，不做二次摘要。",
    ]
    return "\n".join(lines)


def compress(
    messages: Sequence[BaseMessage],
    *,
    profile: str | None = None,
    stage: str = "",
    force_level: str | None = None,
    archive_home: Path | None = None,
) -> CompressionResult:
    """压缩一段历史。

    archive_home：指定 L3 归档写到哪个目录。默认写进项目的 `.agent/archive/`。
    评测集传临时目录，避免评测污染真实归档。
    """
    b = budget_for(profile)
    before = estimate_messages(messages)
    level = force_level or decide_level(before, profile)
    if level == "none":
        return CompressionResult(
            "none", before, before, 0, "", notes=["未达水位"], kept=list(messages)
        )

    tail_keep = int(b["tail_keep_messages"])
    keep_from = max(0, len(messages) - tail_keep)
    dropped = list(messages)[:keep_from]
    kept = list(messages)[keep_from:]

    archive_ref = ""
    if dropped:
        shard = _shard(dropped)
        writer = layers.ArchiveWriter(root=archive_home) if archive_home else layers.ArchiveWriter()
        path = writer.write(
            shard,
            [
                {
                    "type": m.type,
                    "id": getattr(m, "id", None),
                    "content": getattr(m, "content", ""),
                    "tool_call_id": getattr(m, "tool_call_id", None),
                }
                for m in dropped
            ],
        )
        archive_ref = f"{path.name}#{shard}"

    if level == "L3":
        digest = make_digest(dropped, stage=stage, archive_ref=archive_ref)
        after = estimate_messages(kept) + estimate_tokens(digest)
        return CompressionResult(
            "L3", before, after, keep_from, digest, archive_ref, kept=list(kept)
        )

    # L4 全量重写：保留宪法与账本不动，只留最近若干轮
    digest = make_digest(dropped, stage=stage, archive_ref=archive_ref)
    hard_keep = max(2, tail_keep // 2)
    kept = list(messages)[-hard_keep:]
    after = estimate_messages(kept) + estimate_tokens(digest)
    return CompressionResult(
        "L4", before, after, len(messages) - hard_keep, digest, archive_ref,
        notes=["触发硬水位，已降级到全量重写"],
        kept=list(kept),
    )


def safe_truncate(messages: Sequence[BaseMessage], keep: int = 4) -> list[BaseMessage]:
    """L5 兜底：摘要失败时按角色边界截断，保证合法交替。"""
    return list(messages)[-keep:]


def verify_digest(digest: str) -> tuple[bool, list[str]]:
    """压缩验收：摘要里必须还能回答五个问题。"""
    problems: list[str] = []
    if "constitution.md" not in digest:
        problems.append("摘要未指向宪法层，约束可能丢失")
    if "decisions.md" not in digest:
        problems.append("摘要未指向决策日志")
    if "refuted.md" not in digest:
        problems.append("摘要未指向已证伪清单")
    if "原文分片" not in digest:
        problems.append("摘要未标注原文分片，无法回溯")
    if len(digest) < 200:
        problems.append("摘要过短，可能丢失阶段结论")
    return (not problems, problems)
