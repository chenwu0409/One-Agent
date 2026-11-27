"""评测集的数据结构：样本、判定口径、结果、报告。

口径分三层，别混：

- **红线**（`must_keep=True`）：架构承诺过的东西——宪法条款、账本内容、证据指针。
  压缩后必须还在（能看见最好，至少要能回取）。这些项掉一个就是 bug，硬门槛。
- **可见性**（`must_keep=False` 且 `kind=intent`）：关键诉求在"模型这一轮当下能看见的内容"里
  的比例。这一项低，说明压缩策略太狠，是改策略的依据——报告但不判失败。
- **预警**（`kind=promote`）：用户早先在对话里说过、但没写进宪法或账本的约束。
  压缩后丢了不是压缩器的锅，而是"这条该被提升到 L0/L1"的流程信号——单独列出来，
  不当失败。

另外两个结构性指标不看模型、不看关键词，只看事实：
- **越界检查**：L0/L1 原文逐字进 payload 且没被改写；
- **可回取率**：被摘掉的每条消息都进了 L3 归档（能回取，不是删除）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

from langchain_core.messages import BaseMessage

# 必须逐字活下来的东西
KIND_CONSTITUTION = "constitution"
KIND_LEDGER = "ledger"
KIND_EVIDENCE = "evidence"

# 质量指标：诉求还在不在模型眼前
KIND_INTENT = "intent"

# 只是"应该被提升"的预警项
KIND_PROMOTE = "promote"

RED_LINE_KINDS = (KIND_CONSTITUTION, KIND_LEDGER, KIND_EVIDENCE)


@dataclass(frozen=True)
class KeyFact:
    """一条需要被追踪的关键信息。"""

    kind: str
    text: str
    must_keep: bool = True
    origin: str = ""  # 来自哪条消息，便于定位

    @property
    def is_promote(self) -> bool:
        return self.kind == KIND_PROMOTE

    @property
    def is_red_line(self) -> bool:
        return self.must_keep


@dataclass
class EvalCase:
    """一个评测样本。"""

    case_id: str
    title: str
    profile: str
    messages: list[BaseMessage] = field(default_factory=list)
    facts: list[KeyFact] = field(default_factory=list)
    force_level: str | None = None
    source: str = "synthetic"  # synthetic / real / auto
    notes: str = ""
    # 样本状态：空 = 未定，按够格判据自动判定；
    # "active" = 人工认定够格（判据不许推翻）；"retired" = 人工认定不合格。
    # 降级不是删除——文件保留，删不删由人决定，误删的代价太大。
    status: str = ""
    status_reason: str = ""
    # 深度评测用：只可能从被压掉的内容里得到答案的问题
    probe_question: str = ""
    probe_answer: str = ""
    # 压缩前的原始上下文快照（宪法/账本/约束台账原文），用于逐字比对
    constitution_before: str = ""
    ledger_before: str = ""
    constraints_before: str = ""
    # 深度探测的期望答案（原文里的关键词）
    probe_expect: str = ""


@dataclass
class FactOutcome:
    fact: KeyFact
    kept: bool  # 模型这一轮看得见
    archived: bool  # 只在 L3 归档里，可回取
    where: str  # digest / tail / archive / missing

    @property
    def survived(self) -> bool:
        return self.kept or self.archived


@dataclass
class CaseResult:
    case: EvalCase
    level: str
    before_tokens: int
    after_tokens: int
    outcomes: list[FactOutcome] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)
    archive_ref: str = ""
    archive_ok: bool = True
    constitution_intact: bool = True
    ledger_intact: bool = True
    notes: list[str] = field(default_factory=list)
    probe_answer_hit: bool | None = None  # 深度评测结果，None = 没跑
    dropped_messages: int = 0

    @property
    def ratio(self) -> float:
        """压缩比：压缩后 / 压缩前。"""
        return round(self.after_tokens / self.before_tokens, 4) if self.before_tokens else 1.0

    @property
    def red_line_facts(self) -> list[FactOutcome]:
        return [o for o in self.outcomes if o.fact.is_red_line]

    @property
    def quality_facts(self) -> list[FactOutcome]:
        return [o for o in self.outcomes if o.fact.kind == KIND_INTENT]

    @property
    def visible_ratio(self) -> float:
        """关键诉求的"当下可见"比例（只看得见的才算）。"""
        items = self.quality_facts
        if not items:
            return 1.0
        return round(sum(1 for o in items if o.kept) / len(items), 4)

    @property
    def survived_ratio(self) -> float:
        """红线项的"没丢"比例（可回取也算）。"""
        reds = self.red_line_facts
        if not reds:
            return 1.0
        return round(sum(1 for o in reds if o.survived) / len(reds), 4)

    @property
    def passed(self) -> bool:
        """红线全过才算通过。可见性只报告，不参与判定。"""
        if self.violations:
            return False
        if not self.constitution_intact or not self.ledger_intact:
            return False
        if not self.archive_ok:
            return False
        return all(o.survived for o in self.red_line_facts)


@dataclass
class ExcludedCase:
    """一条没计入统计的样本。

    为什么要单独记一份，而不是直接丢掉：
    - **降级不是删除**。文件保留在库里，删不删由人决定——误删的代价太大。
    - **报告要说得清**。样本数从多少变成多少、哪几条被排除、为什么被排除，
      都要写出来。否则"样本数少了"看起来像样本丢了，其实是口径收紧。
    """

    case_id: str
    title: str
    source: str
    reason: str


@dataclass
class EvalReport:
    results: list[CaseResult] = field(default_factory=list)
    profile: str = ""
    deep: bool = False
    # 没计入统计的样本（不够格或已人工降级）
    excluded: list[ExcludedCase] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(r.passed for r in self.results)

    @property
    def total_cases(self) -> int:
        """计入统计的样本数（被排除的不算）。"""
        return len(self.results)

    @property
    def failed_cases(self) -> int:
        return sum(1 for r in self.results if not r.passed)

    @property
    def visible_ratio(self) -> float:
        """关键诉求的整体可见率。"""
        items = [o for res in self.results for o in res.quality_facts]
        if not items:
            return 1.0
        return round(sum(1 for o in items if o.kept) / len(items), 4)

    @property
    def survived_ratio(self) -> float:
        reds = [o for res in self.results for o in res.red_line_facts]
        if not reds:
            return 1.0
        return round(sum(1 for o in reds if o.survived) / len(reds), 4)

    @property
    def archive_ok(self) -> bool:
        return all(r.archive_ok for r in self.results)

    def subset(self, sources: set[str]) -> "EvalReport":
        """只保留指定来源的样本，重新算一遍汇总指标。

        用来把"跑评测的样本集"和"钉进版本管理的基线"分开：
        自动收录的样本是运行产物（每台机器捞到的不一样），
        它们参与评测，但不能进基线——否则换个机器就报"样本数少了"。
        """
        kept = [r for r in self.results if r.case.source in sources]
        out = EvalReport(profile=self.profile, deep=self.deep)
        out.results = kept
        out.excluded = [e for e in self.excluded if e.source in sources]
        return out

    @property
    def promote_items(self) -> list[tuple[str, KeyFact]]:
        """该被提升到 L0/L1、但没被提升的信息清单。

        判据：这条信息是用户当面说过的（记在对话里），
        但它既没写进账本，压缩之后模型这一轮也看不见。
        这种信息只能躺在归档里等人手动去翻——流程上应该在压缩前先写进 L1。
        """
        out: list[tuple[str, KeyFact]] = []
        for res in self.results:
            for o in res.outcomes:
                if o.fact.is_promote and not o.kept:
                    out.append((res.case.case_id, o.fact))
        return out

    @property
    def by_source(self) -> dict[str, int]:
        """这一轮参与统计的样本分别来自哪里（各多少条）。

        报告要能说清"这个数字是怎么来的"——机读版也带上同一份。
        """
        counts: dict[str, int] = {}
        for res in self.results:
            key = res.case.source or "unknown"
            counts[key] = counts.get(key, 0) + 1
        return counts

    def as_dict(self) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "deep": self.deep,
            "passed": self.passed,
            "total_cases": self.total_cases,
            "failed_cases": self.failed_cases,
            "visible_ratio": self.visible_ratio,
            "survived_ratio": self.survived_ratio,
            "archive_ok": self.archive_ok,
            "by_source": self.by_source,
            "excluded": [
                {
                    "case_id": e.case_id,
                    "title": e.title,
                    "source": e.source,
                    "reason": e.reason,
                }
                for e in self.excluded
            ],
            "promote_items": [
                {"case": cid, "kind": f.kind, "text": f.text} for cid, f in self.promote_items
            ],
            "cases": [
                {
                    "case_id": r.case.case_id,
                    "title": r.case.title,
                    "source": r.case.source,
                    "profile": r.case.profile,
                    "level": r.level,
                    "before_tokens": r.before_tokens,
                    "after_tokens": r.after_tokens,
                    "ratio": r.ratio,
                    "visible_ratio": r.visible_ratio,
                    "survived_ratio": r.survived_ratio,
                    "passed": r.passed,
                    "violations": r.violations,
                    "archive_ok": r.archive_ok,
                    "constitution_intact": r.constitution_intact,
                    "ledger_intact": r.ledger_intact,
                    "dropped_messages": r.dropped_messages,
                    "probe_answer_hit": r.probe_answer_hit,
                    "notes": r.notes,
                    "facts": [
                        {
                            "kind": o.fact.kind,
                            "text": o.fact.text,
                            "must_keep": o.fact.must_keep,
                            "kept": o.kept,
                            "archived": o.archived,
                            "where": o.where,
                        }
                        for o in r.outcomes
                    ],
                }
                for r in self.results
            ],
        }
