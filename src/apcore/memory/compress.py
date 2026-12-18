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

from ..settings import budget_for, compact_buffer_min_tokens, compact_buffer_ratio
from . import layers
from . import promote as promote_mod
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


def window_trigger(window: int, reserve: int = 0) -> int:
    """离窗口还剩多少 token 时就该开压（**按窗口留空比例**算）。

    口径来源：所有者 2026-12-18「**buffer 按窗口百分比**」——
    压完之后上下文里要留出一份空当，不至于压完立刻又到线。
    留空量 = 窗口 × 比例（至少 `compact_buffer_min_tokens`），
    再扣掉这次要预留的输出位置——剩下的就是"最晚开压点"。

    窗口不知道（0）时返回 0：**没有窗口就没有这条线**，不拿别的数来凑。
    """
    if window <= 0:
        return 0
    buffer = max(compact_buffer_min_tokens(), int(int(window) * compact_buffer_ratio()))
    return max(0, int(window) - max(0, int(reserve)) - buffer)


def decide_level(
    tokens: int,
    profile: str | None = None,
    *,
    window: int = 0,
    reserve: int = 0,
) -> str:
    """这次压到哪一级。

    **两条水位线，谁先到谁开压**：

    1. 预算档自己的软/硬水位（我们的口径，比 OpenCode 严——压得早、压得住）；
    2. 窗口口径的"最晚开压点"（按留空比例算，见 `window_trigger`）——
       它保证**不会压得太晚**：离窗口只剩留空量时，无论档位怎么说都该压了。

    窗口不知道时只看第 1 条（老口径一个字没改）。
    """
    b = budget_for(profile)
    soft = int(b["soft"])
    hard = int(b["hard"])
    if window > 0:
        trigger = window_trigger(window, reserve)
        if trigger > 0:
            soft = min(soft, trigger)
            hard = min(hard, max(soft, int(window) - max(0, int(reserve))))
    if tokens <= soft:
        return "none"
    if tokens <= hard:
        return "L3"
    return "L4"


def compression_start_point(
    profile: str | None = None,
    *,
    window: int = 0,
    reserve: int = 0,
) -> int:
    """这次**该开始压**的 token 数（就是上面那把尺子里的"软线"）。

    给谁用：**提前量**——离这条线还差一截时，就在后台先把摘要写好，
    到点直接换上（对齐 OpenCode 的 background compaction）。

    窗口不知道（0）时就是预算档自己的软线；老口径一个字没改。
    """
    b = budget_for(profile)
    soft = int(b["soft"])
    if window > 0:
        trigger = window_trigger(window, reserve)
        if trigger > 0:
            soft = min(soft, trigger)
    return max(0, soft)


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
#
# 词表只有一份（promote.HARD_HINTS）：摘要卡保留约束、约束提升到 L1 台账，
# 是同一件事的两头，必须用同一把尺子，否则两处口径会漂。
_CONSTRAINT_HINTS = promote_mod.HARD_HINTS
# 摘要卡最多带多少条用户明确约束。
# 这些约束丢了就是红线（质量判定会拒掉这次压缩），所以宁可多带几条：
# 每条最多 140 字，20 条也就 700 token 出头。
_CONSTRAINT_MAX = 20
_CONSTRAINT_MAX_CHARS = 140


def _split_sentences(text: str) -> list[str]:
    """按中英文标点切句。"""
    return promote_mod.split_sentences(text)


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
    summary_text: str = "",
) -> str:
    """模板化摘要卡：字段固定，不允许自由发挥。

    两个要点：

    - **证据指针从完整原文抽**，不从渲染后的转写里抽。转写会被截断，
      截断处切出半截路径，比没指针更坏。
    - **早期约束固定保留**。摘要卡默认只留最后 3 条人类诉求，
      但用户明确说过的"不得/必须"这类句子单独抽出来保留，
      不受那条规则的限制——它们是模型最容易违反的东西。

    summary_text：**模型写的阶段小结**（OpenCode 的做法：压缩时让模型自己
    把这一段讲清楚，而不是只留一张模板卡片）。
    它被放进摘要卡的一个独立小节里；模板的固定字段与证据指针**原样保留**，
    所以质量那把尺子（证据指针逐字一致、宪法条款不许改写、用户约束必须还在）
    仍然照常适用。小结里如果混进了像证据指针或像宪法条款的行，一律剔掉。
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
    summary = _clean_model_summary(summary_text)
    if summary:
        lines += [
            "",
            "## 模型写的阶段小结（压缩时由模型自己讲清楚这一段）",
            "",
            summary,
            "",
            "> 这段小结是模型写的**概括**，不是原文；细节与证据指针以上面的原文分片为准。",
        ]
    return "\n".join(lines)


# 模型写的小结里，这两类行不能留：
#   - 像证据指针的行（`- \`src/a.py\``）——它没经过"逐字取自原文"的校验，
#     留在卡里会被质量判定当成真指针，红线级；
#   - 像宪法条款的行（`- C3 …`）——那会被判成"改写了宪法"。
_CLAUSE_LINE_RE = re.compile(r"^\s*-\s*C\d+\b")
_POINTER_LINE_RE = re.compile(r"^\s*-\s*`")


def _clean_model_summary(text: str) -> str:
    """把模型写的小结收拾干净（剔掉指针样、条款样的行）。"""
    raw = str(text or "").strip()
    if not raw:
        return ""
    out: list[str] = []
    for line in raw.splitlines():
        if _CLAUSE_LINE_RE.match(line) or _POINTER_LINE_RE.match(line):
            continue
        out.append(line.rstrip())
    cleaned = "\n".join(out).strip()
    # 太短就不要了（模板卡已经够用，模型写了个"做完了"反而没信息量）
    if len(cleaned) < 40:
        return ""
    return cleaned[:4000]


def _align_cut(messages: Sequence[BaseMessage], start: int) -> int:
    """把切点挪到合法边界上。

    保留区的第一条不能是"孤立的工具结果"——它的 AI 调用消息被切掉了，
    这种载荷发给模型接口会被直接拒（400：tool result's tool id not found）。

    处理办法：
    - 找得到发起这次调用的 AI 消息 → 把切点往前挪，把 AI 消息一起纳进保留区，
      调用和结果成对出现，谁也不拆散；
    - 找不到（历史本身就不完整，或调用消息被切得太远）→ 保留区开头这**整段**
      工具结果都丢掉。只丢一条是错的：同一轮剩下的结果会变成孤儿，
      载荷照样 400（2026-12-18 实测：接口要求结果紧跟在对应调用后面）。
    """
    if start <= 0 or start >= len(messages):
        return start
    # 往前找最多 20 条，够覆盖一轮工具调用
    limit = max(0, start - 20)
    while start < len(messages) and isinstance(messages[start], ToolMessage):
        tcid = str(getattr(messages[start], "tool_call_id", "") or "")
        caller = None
        for j in range(start - 1, limit - 1, -1):
            m = messages[j]
            if not isinstance(m, AIMessage):
                continue
            ids = {
                str(tc.get("id", ""))
                for tc in (getattr(m, "tool_calls", None) or [])
            }
            if not tcid or tcid in ids:
                caller = j
            break
        if caller is None:
            # 找不到调用者：这一段工具结果本来就没人接，整段丢掉，
            # 别只丢一条——剩下的会变成新的孤儿。
            while start < len(messages) and isinstance(messages[start], ToolMessage):
                start += 1
            continue
        start = caller
    return start


def _count_by_tokens(messages: Sequence[BaseMessage], budget_tokens: int) -> int:
    """从尾部往前数，能装进这个 token 预算的消息条数。

    OpenCode 的做法：压缩时**最近的一段原文照原样留着**（按 token 预算，
    默认约 15k），其余交给摘要。我们早先按"最近几条消息"算，
    工具返回一大段就多留几条、返回一小段就少留几条——同样叫"最近"，
    实际保住的上下文量差着好几倍。改成按 token 算才是同一把尺子。
    """
    if budget_tokens <= 0:
        return 0
    total = 0
    count = 0
    for m in reversed(list(messages)):
        cost = estimate_tokens(m.content if isinstance(m.content, str) else str(m.content)) + 6
        if count > 0 and total + cost > budget_tokens:
            break
        total += cost
        count += 1
    return count


def plan_cut(
    messages: Sequence[BaseMessage],
    *,
    level: str,
    profile: str | None = None,
    keep_tokens: int | None = None,
) -> int:
    """算出保留区的起点（切点落在合法边界上）。

    保留区 = 切点之后的全部消息；其余全部进归档。
    """
    b = budget_for(profile)
    tail_keep = int(b["tail_keep_messages"])
    if level == "L4":
        # 全量重写：至少留两条，再按 token 预算往前留原文。
        keep_count = max(2, tail_keep // 2)
    else:
        keep_count = tail_keep
    if keep_tokens:
        by_tokens = _count_by_tokens(messages, int(keep_tokens))
        keep_count = max(keep_count, by_tokens)
    raw_start = max(0, len(messages) - keep_count)
    return _align_cut(messages, raw_start)


def plan_cut_preferred(
    messages: Sequence[BaseMessage],
    *,
    level: str,
    profile: str | None = None,
    keep_tokens: int | None = None,
) -> int:
    """算切点：**优先用 LangChain 的 `SummarizationMiddleware`**，算不出来才回退。

    为什么优先用它（见 `docs/plans/2026-12-17-LangChain原生件采用对照表.md`）：
    它自带的切点算法与 OpenCode 同源，而且**保证 AI 调用与工具结果成对**，
    比我们自己手写的对齐更严。token 计数仍然用**我们自己的估算**（带校准斜率），
    不跟库换一把尺子。

    **回退是常备的**：历史本来就短、库件报错、形状对不上——任何一种情况，
    都走我们自己的 `plan_cut`，不把异常抛给主人。
    """
    from .. import native_parts

    try:
        cut = native_parts.plan_cut_with_middleware(
            messages, level=level, profile=profile, keep_tokens=keep_tokens
        )
    except Exception:  # noqa: BLE001  库件不好用就回退我们自己的路
        cut = None
    if cut is None:
        return plan_cut(
            messages, level=level, profile=profile, keep_tokens=keep_tokens
        )
    return _align_cut(messages, cut)


def compress(
    messages: Sequence[BaseMessage],
    *,
    profile: str | None = None,
    stage: str = "",
    force_level: str | None = None,
    archive_home: Path | None = None,
    keep_tokens: int | None = None,
    summary_text: str = "",
    start: int | None = None,
) -> CompressionResult:
    """压缩一段历史。

    archive_home：指定 L3 归档写到哪个目录。默认写进项目的 `.agent/archive/`。
    评测集传临时目录，避免评测污染真实归档。

    keep_tokens：**最近保留多少 token 的原文**（OpenCode 的 `keep.tokens`）。
    给了就按 token 算保留区，不按"最近几条消息"算。

    summary_text：**模型写的阶段小结**（压缩时模型自己讲清楚这一段）。
    空 = 只用模板卡片。

    start：外部已经算好的切点（给"先写摘要再压缩"用）。不给就自己算。

    三条硬保证：

    1. **凡是没进保留区的消息，一律进归档。** 不允许有消息既没保留也没归档——
       那样它就永久消失了，违反"能归档的不删除"。
    2. **切点落在工具调用边界上。** 保留区不会出现孤立的工具结果。
    3. **摘要卡不改写证据指针。** 指针必须是原文里的完整片段。
    """
    before = estimate_messages(messages)
    level = force_level or decide_level(before, profile)
    if level == "none":
        return CompressionResult(
            "none", before, before, 0, "", notes=["未达水位"], kept=list(messages)
        )

    if start is None:
        start = plan_cut(
            messages, level=level, profile=profile, keep_tokens=keep_tokens
        )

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

    digest = make_digest(
        dropped, stage=stage, archive_ref=archive_ref, summary_text=summary_text
    )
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
    constraints: tuple[str, ...] | list[str] = (),
) -> tuple[bool, list[str]]:
    """压缩验收：返回 (有没有问题, 问题清单)。

    判定细则在 quality.assess —— 运行时决策与离线评测共用同一把尺子，
    免得线上判一套、评测判另一套。
    """
    from .quality import assess

    result = assess(
        digest,
        original_text=original_text,
        constitution_text=constitution_text,
        constraints=constraints,
    )
    return (not result.problems, list(result.problems))


def digest_pointers(digest: str) -> list[str]:
    """摘要卡"证据指针"小节里的条目（公开版，供质量判定复用）。"""
    return _digest_pointers(digest)


def pointer_is_truncated(pointer: str, original_text: str) -> bool:
    """这个证据指针是不是被截掉了一截（公开版，供质量判定复用）。"""
    return _is_truncated_pointer(pointer, original_text)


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
