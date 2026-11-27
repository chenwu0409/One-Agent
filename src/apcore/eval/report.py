"""报告输出：人看的 Markdown + 机读的 JSON。

人看的部分只回答三件事：
1. 红线守住了吗（这是硬门槛）
2. 哪些关键信息压缩之后看不见了（这是改策略的依据）
3. 哪些信息压根没进过账本（这是流程问题，不是压缩问题）

**每个数字都要说清是怎么来的**：逐样本表格标出这条样本是合成的还是人挑的，
汇总处写一句"多少个样本 = 几个合成 + 几个人工入库 + 几个自动收录"。
不说清来源，样本数变多变少就成了一笔糊涂账。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .spec import EvalReport, KIND_INTENT, KIND_PROMOTE

# 样本来源 → 人话（报告里不出现内部代号）
SOURCE_WORDS = {
    "synthetic": "合成",
    "real": "人工入库",
    "auto": "自动收录",
}


def source_word(source: str) -> str:
    """样本来源的业务说法。"""
    return SOURCE_WORDS.get(source, source or "-")


def source_breakdown(report: EvalReport) -> dict[str, int]:
    """这一轮参与统计的样本分别来自哪里（各多少条）。"""
    return report.by_source


def _breakdown_sentence(counts: dict[str, int]) -> str:
    """把来源统计拼成一句人话（按合成 → 人工入库 → 自动收录的顺序）。"""
    order = [k for k in SOURCE_WORDS if k in counts]
    order += [k for k in counts if k not in order]
    if not order:
        return ""
    parts = [f"{counts[k]} {source_word(k)}" for k in order]
    return " + ".join(parts)


def render_markdown(report: EvalReport) -> str:
    """生成 Markdown 报告。"""
    lines: list[str] = []
    verdict = "通过" if report.passed else "未通过"
    lines.append("# 压缩保真度评测报告")
    lines.append("")
    lines.append(f"**结论：{verdict}**")
    lines.append("")
    lines.append(
        f"- 样本数：{report.total_cases}（未通过 {report.failed_cases}）"
    )
    # 样本数是怎么来的：说清楚有几个是合成的、几个人工挑的、几个自动捞的
    breakdown = _breakdown_sentence(source_breakdown(report))
    if breakdown:
        lines.append(f"- 样本构成：{breakdown}")
    if report.excluded:
        excluded_counts = _breakdown_sentence(
            {s: sum(1 for e in report.excluded if e.source == s)
             for s in {e.source for e in report.excluded}}
        )
        suffix = f"（{excluded_counts}）" if excluded_counts else ""
        lines.append(
            f"- 另有 {len(report.excluded)} 条样本未计入统计{suffix}"
            "（不够格或已降级，文件仍保留）"
        )
    lines.append(f"- 红线存活率（可回取即算活）：{report.survived_ratio:.0%}")
    lines.append(f"- 关键诉求可见率（这一轮看得见）：{report.visible_ratio:.0%}")
    lines.append(f"- 可回取性检查：{'通过' if report.archive_ok else '未通过'}")
    probed = [r for r in report.results if r.probe_answer_hit is not None]
    if probed:
        hits = sum(1 for r in probed if r.probe_answer_hit)
        lines.append(
            f"- 压缩后还能答对（真实模型探测）：{hits}/{len(probed)}"
        )
    lines.append("")

    lines.append("## 逐样本结果")
    lines.append("")
    lines.append("| 样本 | 来源 | 级别 | 压缩前 | 压缩后 | 压缩比 | 诉求可见 | 红线存活 | 判定 |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for r in report.results:
        mark = "通过" if r.passed else "**未通过**"
        lines.append(
            f"| {r.case.title} | {source_word(r.case.source)} | {r.level} | "
            f"{r.before_tokens} | {r.after_tokens} | "
            f"{r.ratio:.0%} | {r.visible_ratio:.0%} | {r.survived_ratio:.0%} | {mark} |"
        )
    lines.append("")

    if report.excluded:
        lines.append("## 未计入统计的样本")
        lines.append("")
        lines.append(
            "这些样本没有参与本轮统计（不够格，或已人工降级）。"
            "文件仍保留在样本库里，删不删由人决定。"
        )
        lines.append("")
        lines.append("| 样本 | 来源 | 原因 |")
        lines.append("|---|---|---|")
        for e in report.excluded:
            lines.append(f"| {e.title} | {source_word(e.source)} | {e.reason} |")
        lines.append("")

    failed = [r for r in report.results if not r.passed]
    if failed:
        lines.append("## 未通过样本的原因")
        lines.append("")
        for r in failed:
            lines.append(f"### {r.case.title}（{r.case.case_id}）")
            for v in r.violations:
                lines.append(f"- {v}")
            lost = [
                o
                for o in r.outcomes
                if o.fact.is_red_line and not o.survived
            ]
            for o in lost:
                lines.append(f"- 红线丢失：`{o.fact.text}`（{o.fact.kind}）")
            lines.append("")

    # 看不见但可回取的：这是"策略太狠"的证据，不算失败
    invisible = [
        (r, o)
        for r in report.results
        for o in r.outcomes
        if o.fact.kind == KIND_INTENT and not o.kept
    ]
    if invisible:
        lines.append("## 关键诉求压缩后不可见（可回取，但模型这一轮看不到）")
        lines.append("")
        lines.append("| 样本 | 诉求 | 去向 |")
        lines.append("|---|---|---|")
        for r, o in invisible:
            lines.append(f"| {r.case.title} | {o.fact.text[:60]} | {o.where} |")
        lines.append("")

    # 深度探测：压缩后模型还答不答得对（行为指标，不只是结构指标）
    probed = [r for r in report.results if r.probe_answer_hit is not None]
    if probed:
        lines.append("## 压缩后还能不能答对（真实模型探测）")
        lines.append("")
        lines.append("问一个只有被压掉的原文里才有答案的问题，看模型答不答得对。")
        lines.append("")
        lines.append("| 样本 | 答对 |")
        lines.append("|---|---|")
        for r in probed:
            mark = "是" if r.probe_answer_hit else "**否**"
            lines.append(f"| {r.case.title} | {mark} |")
        lines.append("")

    promote = report.promote_items
    if promote:
        lines.append("## 该被提升到 L0/L1 却没提升的信息")
        lines.append("")
        lines.append("这些是用户在对话里说过、但没写进账本的约束。")
        lines.append("压缩后它们就只剩归档里的一份副本——流程上应该先提升，再压缩。")
        lines.append("")
        lines.append("| 样本 | 内容 |")
        lines.append("|---|---|")
        for cid, f in promote:
            lines.append(f"| {cid} | {f.text[:80]} |")
        lines.append("")

    return "\n".join(lines) + "\n"


def render_json(report: EvalReport) -> str:
    return json.dumps(report.as_dict(), ensure_ascii=False, indent=2) + "\n"


def write_report(report: EvalReport, out_dir: Path, *, stem: str = "compression") -> dict[str, Path]:
    """把报告写到磁盘，返回写出的文件路径。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / f"{stem}.md"
    json_path = out_dir / f"{stem}.json"
    md_path.write_text(render_markdown(report), encoding="utf-8")
    json_path.write_text(render_json(report), encoding="utf-8")
    return {"markdown": md_path, "json": json_path}
