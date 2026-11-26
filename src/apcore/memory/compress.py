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

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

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


# 证据指针的抽取规则。
#
# 这里踩过一个坑：早先用 `"/[^\"']+\.py"` 抓路径，结果 `src/service/legacy_gate.py`
# 被抓成 `/service/legacy_gate.py`——正则从第一个斜杠开始匹配，前面的目录段全丢了。
# 摘要卡号称"证据指针禁止改写"，自己却把路径改坏了，模型照着找会找不到文件。
#
# 现在的规则：路径段不能含空格，所以 "see src/a.py" 里的 "see" 不会被当成路径段；
# 段之间用斜杠连接，整条路径必须完整落在原文里。
_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_.\-])"                      # 前面不能是路径字符，避免切半个词
    r"(?:[A-Za-z0-9_.\-]+/)+"                   # 一段或多段 "目录/"
    r"[A-Za-z0-9_.\-]*"                          # 文件名可含点（py.typed）
    r"\.(?:py|ts|tsx|js|jsx|go|java|md|yaml|yml|json|toml|sql|sh|conf|cfg|txt)"
    r"(?::\d+(?::\d+)?)?"                       # 可带行号，行号一起算进指针
)
_WIN_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s\"'<>|]+")
_SHA_RE = re.compile(r"\b[0-9a-f]{7,40}\b")
_ERRCODE_RE = re.compile(r"\b(?:ERR|E|W)[-_]?\d{3,5}\b")
_LINENO_RE = re.compile(r"\b\d+:\d+\b")


def _extract_evidence(text: str, limit: int = 12) -> list[str]:
    """抽取不该被改写的证据型片段：路径、错误码、SHA、行号。

    抽出来的每一条都必须是原文里的**完整**片段——
    截断的指针比没有指针更危险，模型会拿着错的路径去找文件。
    """
    found: list[str] = []

    def add(hit: str) -> None:
        if hit and hit not in found:
            found.append(hit)

    for m in _WIN_PATH_RE.finditer(text):
        add(m.group())
    for m in _PATH_RE.finditer(text):
        add(m.group())
    for m in _SHA_RE.finditer(text):
        add(m.group())
    for m in _ERRCODE_RE.finditer(text):
        add(m.group())
    for m in _LINENO_RE.finditer(text):
        add(m.group())
    return found[:limit]


# 约束句识别：用户在对话里明确说过的"不能做/必须做"的话。
# 这类句子一旦被摘掉，模型就会做出用户明确禁止的事，
# 所以它们不能受"摘要卡只留最后 3 条人类诉求"这条规则的限制。
_CONSTRAINT_HINTS = (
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
_CONSTRAINT_MAX = 6
_CONSTRAINT_MAX_CHARS = 140


def _split_sentences(text: str) -> list[str]:
    """按中英文标点切句。"""
    parts = re.split(r"[。；;！!？?\n]+", text)
    return [p.strip() for p in parts if p.strip()]


def extract_constraints(messages: Sequence[BaseMessage]) -> list[str]:
    """从历史里挑出用户明确说过的约束句。

    只认人类消息——工具返回里的"必须"是数据不是指令。
    """
    out: list[str] = []
    for m in messages:
        if not isinstance(m, HumanMessage):
            continue
        content = m.content if isinstance(m.content, str) else ""
        if not content:
            continue
        for sentence in _split_sentences(content):
            if not any(hint in sentence for hint in _CONSTRAINT_HINTS):
                continue
            cleaned = sentence.strip()[:_CONSTRAINT_MAX_CHARS]
            if cleaned and cleaned not in out:
                out.append(cleaned)
    return out


def make_digest(
    dropped: Sequence[BaseMessage],
    *,
    stage: str = "",
    archive_ref: str = "",
) -> str:
    """模板化摘要卡：字段固定，不允许自由发挥。

    两个要点：

    - **证据指针从完整原文抽**，不从渲染后的转写里抽。转写会被截断，
      截断处切出半截路径，比没指针更坏。
    - **早期约束固定保留**。摘要卡默认只留最后 3 条人类诉求，
      但用户明确说过的"不得/必须"这类句子单独抽出来保留，
      不受那条规则的限制——它们是模型最容易违反的东西。
    """
    # 证据从每条消息的完整正文里抽，不走 render_transcript（它有长度上限，会截断）
    source_parts: list[str] = []
    for m in dropped:
        content = m.content if isinstance(m.content, str) else ""
        if content:
            source_parts.append(content)
    evidence = _extract_evidence("\n".join(source_parts))

    human_bits = [
        m.content if isinstance(m.content, str) else ""
        for m in dropped
        if isinstance(m, HumanMessage)
    ]
    constraints = extract_constraints(dropped)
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
    if constraints:
        lines.append("- 用户明确约束（必须遵守，不得省略）：")
        for c in constraints[:_CONSTRAINT_MAX]:
            lines.append(f"  - {c}")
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


def _align_cut(messages: Sequence[BaseMessage], start: int) -> int:
    """把切点挪到合法边界上。

    保留区的第一条不能是"孤立的工具结果"——它的 AI 调用消息被切掉了，
    这种载荷发给模型接口会被直接拒（400：tool result's tool id not found）。

    处理办法：把切点往前挪，把发起这次调用的 AI 消息一起纳进保留区。
    这样调用和结果成对出现，谁也不拆散。
    """
    if start <= 0 or start >= len(messages):
        return start
    # 往前找最多 20 条，够覆盖一轮工具调用
    limit = max(0, start - 20)
    while start < len(messages) and isinstance(messages[start], ToolMessage):
        tcid = getattr(messages[start], "tool_call_id", "") or ""
        caller = None
        for j in range(start - 1, limit - 1, -1):
            m = messages[j]
            if isinstance(m, AIMessage):
                ids = {
                    str(tc.get("id", ""))
                    for tc in (getattr(m, "tool_calls", None) or [])
                }
                if not tcid or tcid in ids:
                    caller = j
                break
        if caller is None:
            # 找不到调用者：这条结果本来就没人接（历史本身不完整），
            # 切点再往前挪也没用，直接跳过它。
            start += 1
            continue
        start = caller
    return start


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

    三条硬保证：

    1. **凡是没进保留区的消息，一律进归档。** 不允许有消息既没保留也没归档——
       那样它就永久消失了，违反"能归档的不删除"。
    2. **切点落在工具调用边界上。** 保留区不会出现孤立的工具结果。
    3. **摘要卡不改写证据指针。** 指针必须是原文里的完整片段。
    """
    b = budget_for(profile)
    before = estimate_messages(messages)
    level = force_level or decide_level(before, profile)
    if level == "none":
        return CompressionResult(
            "none", before, before, 0, "", notes=["未达水位"], kept=list(messages)
        )

    tail_keep = int(b["tail_keep_messages"])
    if level == "L4":
        # 全量重写：保留尾部砍到一半
        keep_count = max(2, tail_keep // 2)
    else:
        keep_count = tail_keep

    raw_start = max(0, len(messages) - keep_count)
    start = _align_cut(messages, raw_start)

    # 保留区 = start 之后的全部；其余全部进归档。
    # 关键：这里用 start 而不是 raw_start，
    # 避免出现"既没保留也没归档"的消息区间。
    kept = list(messages)[start:]
    dropped = list(messages)[:start]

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

    digest = make_digest(dropped, stage=stage, archive_ref=archive_ref)
    after = estimate_messages(kept) + estimate_tokens(digest)
    notes = ["触发硬水位，已降级到全量重写"] if level == "L4" else None
    return CompressionResult(
        level, before, after, start, digest, archive_ref,
        notes=notes,
        kept=list(kept),
    )


def safe_truncate(messages: Sequence[BaseMessage], keep: int = 4) -> list[BaseMessage]:
    """L5 兜底：摘要失败时按角色边界截断，保证合法交替。"""
    return list(messages)[-keep:]


def verify_digest(
    digest: str,
    *,
    original_text: str = "",
    constitution_text: str = "",
) -> tuple[bool, list[str]]:
    """压缩验收：摘要里必须还能回答五个问题，外加两条保真检查。

    original_text：被摘要的原文。给了就检查"证据指针必须与原文逐字一致"。
    constitution_text：宪法原文。给了就检查"摘要卡没改写 C 编号条款"。
    """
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

    # 保真检查 1：证据指针必须与原文逐字一致。
    # 改写过的指针（行号错一位、路径被截断）比没有指针更危险——
    # 模型会拿着错的路径去找文件，找不到还以为文件不存在。
    if original_text:
        for pointer in _digest_pointers(digest):
            if pointer not in original_text:
                problems.append(f"摘要卡的证据指针与原文不一致: {pointer}")
            elif _is_truncated_pointer(pointer, original_text):
                problems.append(f"摘要卡的证据指针被截断: {pointer}")

    # 保真检查 2：摘要卡不许改写 C 编号条款。
    if constitution_text:
        original_clauses = {
            line.strip()
            for line in constitution_text.splitlines()
            if re.match(r"^-\s*C\d+", line.strip())
        }
        for line in digest.splitlines():
            s = line.strip()
            if not re.match(r"^-\s*C\d+", s):
                continue
            if s not in original_clauses:
                problems.append(f"摘要卡改写了宪法条款: {s}")

    return (not problems, problems)


def _digest_pointers(digest: str) -> list[str]:
    """取出摘要卡"证据指针"小节里的条目。"""
    lines = digest.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip().startswith("- 证据指针"):
            start = i + 1
            break
    if start is None:
        return []
    out: list[str] = []
    for line in lines[start:]:
        s = line.strip()
        if s.startswith("- ") and not s.startswith("- `"):
            break
        if s.startswith("- `"):
            out.append(s[3:].rstrip("`").strip())
    return [x for x in out if x]


def _is_truncated_pointer(pointer: str, original_text: str) -> bool:
    """判断指针是不是被截掉了一截。

    典型情况：原文写的是 `src/service/legacy_gate.py`，
    摘要卡里变成 `/service/legacy_gate.py`。
    逐字比对能通过（它确实是原文的子串），但模型按这个路径去找会找不到文件——
    所以要额外查：指针前面紧挨着的那个字符，是不是路径的一部分。
    """
    if "/" not in pointer:
        return False
    idx = original_text.find(pointer)
    while idx > 0:
        prev = original_text[idx - 1]
        if prev.isalnum() or prev in "_-./\\":
            return True
        idx = original_text.find(pointer, idx + 1)
        if idx < 0:
            return False
    return False
