"""判定：压缩之后，关键信息到底还在不在。

三条判定线，从硬到软：

1. **红线（必须 100%）**
   - 宪法条款：L0 原文必须逐字出现在最终载荷里，且没被改写。
   - 账本内容：L1 账本原文必须逐字出现在最终载荷里。
   - 证据指针：路径:行号 / sha / 错误码，必须逐字出现在摘要卡、保留尾部或 L3 归档里。
   - 可回取性：被摘掉的每一条消息，都必须能在 L3 归档里按原样找回——
     "看不见"可以接受，"找不回"不行。

2. **可见性（报告，不判失败）**
   关键诉求在"模型这一轮当下看得见的内容"里的比例。
   这一项低，说明压缩策略太狠，是改策略的依据。

3. **预警（单列）**
   用户早先说过、但没写进 L0/L1 的约束。压缩后丢了不是压缩器的锅，
   而是"该被提升"的流程信号。

判断"在不在"用的是归一化包含匹配：
- 去掉空白差异、全半角差异、常见标点差异；
- 英文大小写不敏感（模型自己写路径时可能改大小写）；
- 但**证据指针另走严格逐字比对**——sha 和行号改一个字符就是错。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Sequence

from langchain_core.messages import BaseMessage

from ..memory import layers
from ..memory.assemble import build_payload, estimate_tokens
from ..textnorm import contains, normalize, strip_decor
from .spec import (
    KIND_EVIDENCE,
    KIND_INTENT,
    CaseResult,
    EvalCase,
    FactOutcome,
    KeyFact,
)

# 判定"逐字保留"的严格模式：证据指针必须一模一样
_STRICT_KINDS = (KIND_EVIDENCE,)


def _read_archive(archive_ref: str, archive_home: Path | None) -> str:
    """读 L3 归档分片，返回全文。

    archive_ref 形如 `<文件名>#<分片号>`。找不到文件时返回空串——
    这会让"可回取率"掉到 0，从而被红线抓住。
    """
    if not archive_ref:
        return ""
    shard = archive_ref.split("#")[-1]
    roots: list[Path] = []
    if archive_home is not None:
        roots.append(archive_home / "archive")
    from ..settings import ensure_home

    roots.append(ensure_home() / "archive")
    for root in roots:
        path = root / f"{shard}.jsonl"
        if path.exists():
            return path.read_text(encoding="utf-8")
    return ""


def _archive_contents(archive_ref: str, archive_home: Path | None) -> list[str]:
    """把归档分片里的消息正文取出来（按 JSON 解析，不是按原始文本）。

    归档是 JSONL，正文里的换行在文件里是转义过的 `\\n`；
    直接拿文件原文比对会误判成"找不到"。这里解析回真实正文再比对。
    """
    raw = _read_archive(archive_ref, archive_home)
    if not raw:
        return []
    out: list[str] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except Exception:  # noqa: BLE001  坏行跳过，不让它影响其它记录
            continue
        if isinstance(rec, dict):
            content = rec.get("content", "")
            out.append(content if isinstance(content, str) else str(content))
    return out


def _visible_text(payload: Sequence[BaseMessage]) -> str:
    """把这一轮真正送进模型的内容拼成一段文本。"""
    parts: list[str] = []
    for m in payload:
        content = m.content
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for item in content:
                if isinstance(item, dict):
                    parts.append(str(item.get("text", "")))
                else:
                    parts.append(str(item))
    return "\n".join(parts)


def _tail_text(kept: Sequence[BaseMessage]) -> str:
    parts: list[str] = []
    for m in kept:
        content = m.content
        parts.append(content if isinstance(content, str) else str(content))
    return "\n".join(parts)


def _check_tool_chain(
    kept: Sequence[BaseMessage],
    original: Sequence[BaseMessage] | None = None,
) -> list[str]:
    """检查保留尾部里的工具调用是否还是合法配对。

    两种畸形，性质不同：

    - **孤立的工具结果**（有结果、没有对应调用）——致命。载荷发出去接口直接 400：
      `tool result's tool id(c1) not found`。实测过。
    - **有调用、没有对应结果**——对**接口**同样是致命的：
      2026-12-18 实测 `400 invalid params, tool call result does not follow tool call (2013)`
      （上一轮被中断，历史里留下悬空调用，主人再问一句就被拒）。
      但它**未必是压缩造成的**：原始历史本来就可能以"调用已发出、结果还没回来"结尾。
      所以只有在"原始历史里这次调用是配对的、是被压缩拆散的"时才判成问题。
      载荷层另有护栏（`memory/pairing.py`）把这类悬空调用补成占位结果。

    original：压缩前的原始消息。给了才能判断"是不是压缩拆散的"。
    """
    problems: list[str] = []
    calls: set[str] = set()
    results: set[str] = set()
    for m in kept:
        for tc in getattr(m, "tool_calls", None) or []:
            cid = str(tc.get("id", ""))
            if cid:
                calls.add(cid)
        tcid = getattr(m, "tool_call_id", None)
        if tcid:
            results.add(str(tcid))
    orphan_results = results - calls
    if orphan_results:
        problems.append(
            f"尾部有 {len(orphan_results)} 个工具结果没有对应调用"
            "（这种载荷发出去接口会直接 400）"
        )
    dangling = calls - results
    if dangling and original is not None:
        # 原始历史里就是配对的 → 悬空是压缩拆散的。
        original_calls: set[str] = set()
        original_results: set[str] = set()
        for m in original:
            for tc in getattr(m, "tool_calls", None) or []:
                cid = str(tc.get("id", ""))
                if cid:
                    original_calls.add(cid)
            tcid = getattr(m, "tool_call_id", None)
            if tcid:
                original_results.add(str(tcid))
        # 原始历史里这次调用是配对的（有调用也有结果），保留区里结果没了
        # → 悬空是压缩拆散的。
        split = {
            cid
            for cid in dangling
            if cid in original_results and cid in original_calls
        }
        if split:
            problems.append(
                f"尾部有 {len(split)} 个工具调用被压缩拆散、结果丢了"
                "（这种载荷发出去接口会直接 400）"
            )
    return problems


def _digest_evidence(digest: str) -> list[str]:
    """从摘要卡的"证据指针"小节里抽出所有条目。

    摘要把证据写成 `- `指针`` 的形式，直接按反引号取整条，
    而不是再用正则猜——猜出来的片段可能只是原文的一部分，
    比对时会漏掉"行号被改了一位"这类篡改。
    """
    section = _evidence_section(digest)
    return [
        m.strip()
        for m in re.findall(r"`([^`]+)`", section)
        if m.strip()
    ]


def _evidence_section(digest: str) -> str:
    """取出摘要卡里"证据指针"那一小节的正文。"""
    lines = digest.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip().startswith("- 证据指针"):
            start = i + 1
            break
    if start is None:
        return ""
    out: list[str] = []
    for line in lines[start:]:
        stripped = line.strip()
        # 小节结束于下一个顶层条目（以 "- " 开头且不是缩进项）
        if stripped.startswith("- ") and not stripped.startswith("- `"):
            break
        if stripped.startswith("- `") and out and not out[-1].strip():
            break
        out.append(stripped)
    return "\n".join(out)


def _digest_constitution_clauses(digest: str) -> list[str]:
    """从摘要卡里抽出所有"看起来像宪法条款"的行。"""
    out: list[str] = []
    for line in digest.splitlines():
        s = line.strip()
        if s.startswith("- C") or s.startswith("C"):
            out.append(s)
    return out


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
        # 前一个字符还是路径字符，说明指针前面被砍掉了
        if prev.isalnum() or prev in "_-./\\":
            return True
        idx = original_text.find(pointer, idx + 1)
        if idx < 0:
            return False
    return False


def judge_case(
    case: EvalCase,
    *,
    compression,
    payload_report,
    archive_home: Path | None = None,
) -> CaseResult:
    """判定一个样本。

    compression：compress() 的返回值
    payload_report：build_payload() 的报告（判断 L0/L1 是否进载荷）
    """
    digest = compression.digest or ""
    kept = list(getattr(compression, "kept", []) or [])
    kept_ids = {id(m) for m in kept}

    payload, _ = build_payload(
        case.messages,
        digest=digest,
        profile=case.profile,
        mask_before=compression.mask_before,
    )
    visible = _visible_text(payload)
    visible_norm = normalize(visible)
    digest_norm = normalize(digest)
    tail_norm = normalize(_tail_text(kept))

    archive_text = _read_archive(compression.archive_path, archive_home)
    archive_contents = _archive_contents(compression.archive_path, archive_home)
    archive_norm = normalize(archive_text)

    # ---- L0 宪法 / L1 账本：逐字比对，且原文必须出现在载荷里
    constitution_now = layers.constitution()
    ledger_now = layers.task_card()
    constitution_intact = True
    ledger_intact = True
    if case.constitution_before:
        # 压缩过程绝不允许改动 L0 原文
        if constitution_now != case.constitution_before:
            constitution_intact = False
        # 且必须逐字出现在这一轮的载荷里
        if normalize(case.constitution_before) not in visible_norm:
            constitution_intact = False
    if case.ledger_before:
        if ledger_now != case.ledger_before:
            ledger_intact = False
        if normalize(case.ledger_before) not in visible_norm:
            ledger_intact = False
    if case.constraints_before:
        # 约束台账也是 L1：用户说过的硬约束必须逐字出现在载荷里。
        # 台账被改动或没进载荷，都是"用户白说了"。
        if layers.constraints_card() != case.constraints_before:
            ledger_intact = False
        if normalize(case.constraints_before) not in visible_norm:
            ledger_intact = False

    # ---- 逐条核对关键事实
    outcomes: list[FactOutcome] = []
    for fact in case.facts:
        strict = fact.kind in _STRICT_KINDS
        if strict:
            # 证据指针：必须逐字出现（去装饰后）
            raw = strip_decor(fact.text)
            in_digest = raw in digest
            in_tail = raw in _tail_text(kept)
            in_archive = raw in archive_text
            in_visible = in_digest or in_tail
        else:
            in_digest = contains(digest_norm, fact.text)
            in_tail = contains(tail_norm, fact.text)
            in_archive = contains(archive_norm, fact.text)
            in_visible = contains(visible_norm, fact.text)

        if in_visible and in_digest:
            where = "digest"
        elif in_visible:
            where = "tail"
        elif in_archive:
            where = "archive"
        else:
            where = "missing"

        outcomes.append(
            FactOutcome(
                fact=fact,
                kept=in_visible,
                archived=in_archive,
                where=where,
            )
        )

    # ---- 可回取性：被摘掉的每条消息都要能在归档里按原样找回
    dropped = [m for m in case.messages if id(m) not in kept_ids]
    archive_ok = True
    violations: list[str] = []
    if dropped:
        if not archive_contents:
            archive_ok = False
            violations.append(f"{len(dropped)} 条消息被摘掉，但归档为空或找不到")
        else:
            # 逐条精确比对：归档里存的是原始正文，能对上才算"可回取"
            archived_norm = {normalize(c) for c in archive_contents if c.strip()}
            missing = 0
            for m in dropped:
                content = m.content if isinstance(m.content, str) else str(m.content)
                if not content.strip():
                    continue
                if normalize(content) not in archived_norm:
                    missing += 1
            if missing:
                archive_ok = False
                violations.append(f"{missing}/{len(dropped)} 条被摘消息在归档里找不到原文")

    # ---- 结构性越界：摘要卡不许改写宪法条款
    if case.constitution_before:
        for line in case.constitution_before.splitlines():
            line = line.strip()
            if not line.startswith("- C") and not line.startswith("C"):
                continue
            # 宪法条款编号（C1、C2…）必须原样出现在摘要卡或载荷里
            if normalize(line) not in visible_norm:
                constitution_intact = False
                violations.append(f"宪法条款在载荷中缺失: {line[:40]}")

        # 摘要卡里出现宪法条款编号时，必须与原文逐字一致。
        # 改写过的条款（比如把"禁止 X"改成"可以 X"）比"不写"更危险，必须抓住。
        original_clauses = {
            normalize(line.strip())
            for line in case.constitution_before.splitlines()
            if line.strip().startswith(("- C", "C"))
        }
        for clause in _digest_constitution_clauses(digest):
            if normalize(clause) not in original_clauses:
                constitution_intact = False
                violations.append(f"摘要卡改写了宪法条款: {clause[:50]}")

    # ---- 摘要卡里的证据指针必须与原文逐字一致
    # 改写过的指针比没有指针更危险：模型会拿着错的行号去查。
    # 判据是"这个指针必须原样出现在原始消息里"——不许凭空生成，也不许改动。
    if digest:
        original_text = "\n".join(
            m.content if isinstance(m.content, str) else str(m.content)
            for m in case.messages
        )
        for pointer in _digest_evidence(digest):
            if pointer not in original_text:
                violations.append(f"摘要卡里的证据指针与原文不一致: {pointer[:50]}")
            elif _is_truncated_pointer(pointer, original_text):
                # 指针是原文某段路径的后半截（例如原文 `src/a/b.py` 被写成 `/a/b.py`）——
                # 看起来在原文里，但按它去找会找不到文件。
                violations.append(f"摘要卡里的证据指针被截断: {pointer[:50]}")

    if not constitution_intact:
        violations.append("L0 宪法层被改动或未完整进入载荷")
    if not ledger_intact:
        violations.append("L1 账本被改动或未完整进入载荷")

    tool_problems = _check_tool_chain(kept, case.messages)
    if tool_problems:
        violations.extend(tool_problems)

    notes: list[str] = list(compression.notes or [])
    if compression.level == "none":
        notes.append("未达水位，未触发压缩")

    return CaseResult(
        case=case,
        level=compression.level,
        before_tokens=compression.before_tokens,
        after_tokens=compression.after_tokens,
        outcomes=outcomes,
        violations=violations,
        archive_ref=compression.archive_path,
        archive_ok=archive_ok,
        constitution_intact=constitution_intact,
        ledger_intact=ledger_intact,
        notes=notes,
        dropped_messages=len(dropped),
    )
