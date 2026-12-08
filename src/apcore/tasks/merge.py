"""合并：把并行分支的结果按一条明确的规则合成一份产物。

M3 段 2 要回答的问题是"并行合起来之后，还说得清吗"。所以这里只做一件事：
把几份分支结果按**事先登记的规则**合成一份产物，并且把"合了几份、发现了什么
冲突、按哪条规则合的"留成可核对的证据。

三条纪律：

1. **规则由产品实现，登记在一处**（``MERGE_RULES``）。模型不能自带规则，
   也不能自带合并结果——它只能声明"用哪条规则合哪几份"。
2. **冲突要么被规则解决并留痕，要么合并失败**（停下要人决定）。
   规则解决不了的冲突不许悄悄挑一份当答案。
3. **合并产物走同一条写入通道**（授权、回执、产物登记、实际文件核对），
   验收仍然看磁盘上的实际文件，不看合并步骤自己怎么说。
"""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any, Callable

from langchain_core.tools import tool
from pydantic import Field

from ..records import Record
from ..sales_contracts import SalesReport

#: 执行合并的能力。声明了要合并的步骤必须用它。
MERGE_CAPABILITY = "merge_branch_outputs"

#: 合并证据在运行记录里的种类。
MERGE_EVIDENCE_KIND = "RunMerge"


class MergeEvidence(Record):
    """合并证据：合了几份、有什么冲突、按哪条规则合的。

    这份形状在产品层定义（判定层直接 import），避免出现两套"合并证据"。
    """

    parts: int = Field(ge=0, strict=True)
    conflicts: tuple[str, ...] = ()
    conflict_rule_applied: str | None = None


class MergeOutcome(Record):
    """一次合并的结果：证据 + 合并文档 + 落盘事实。"""

    evidence: MergeEvidence
    merged: dict[str, Any]
    path: str
    digest: str
    total_bytes: int


class MergeConflictUnresolved(ValueError):
    """冲突无法由规则解决：停下要人决定，不猜。"""

    def __init__(self, conflicts: tuple[str, ...]):
        super().__init__("合并冲突需要人决定")
        self.conflicts = tuple(conflicts)


class MergeOutputUnreadable(ValueError):
    """被合并的分支结果不是这条规则读得懂的东西。

    这不是"结果待对账"，而是"合并对象选错了"：规则读不了被合并步骤的产出，
    再对账也读不出来。运行期必须给它自己的原因码，不能笼统说待对账。
    """


#: 一条规则的结果：合并文档 + 被规则解决掉的冲突。
MergeResult = tuple[dict[str, Any], tuple[str, ...]]


def _sales_report(part: Any) -> SalesReport:
    """把一个分支结果读成销售汇总；读不出来就是读不出来，不当空处理。"""
    if not isinstance(part, dict):
        raise MergeOutputUnreadable("合并分支结果不是结构化文档")
    raw = part.get("report_json")
    if not isinstance(raw, str):
        raise MergeOutputUnreadable("合并分支结果缺少销售汇总内容")
    try:
        return SalesReport.model_validate(json.loads(raw))
    except (ValueError, TypeError) as exc:
        raise MergeOutputUnreadable("合并分支结果不是可解析的销售汇总") from exc


def _money(total: Decimal) -> str:
    return str(total.quantize(Decimal("0.01")))


def _rule_sales_summary_total(parts: dict[str, Any]) -> MergeResult:
    """各分支的销售汇总合成一份总报告。

    规则说清楚三件事：

    * 每份汇总的 ``total_cny`` 逐份相加，得出合计；
    * 同一个来源出现两次且金额相同 → 记一条冲突，按"同一来源只计一次"解决；
    * 同一个来源出现两次但金额不同 → 这条规则解决不了（不猜哪份对），
      抛 ``MergeConflictUnresolved``，运行停下要人决定。
    """
    entries: list[dict[str, str]] = []
    conflicts: list[str] = []
    seen: dict[str, str] = {}
    for part_id, part in parts.items():
        report = _sales_report(part)
        source = report.source_path
        total = report.total_cny
        if source in seen:
            if seen[source] == total:
                conflicts.append(f"同一来源重复出现且金额相同：{source}（{total}，来自 {part_id}）")
                continue
            raise MergeConflictUnresolved(
                (f"同一来源重复出现但金额不同：{source}（{seen[source]} 与 {total}）",))
        seen[source] = total
        entries.append({"source_path": source, "total_cny": total})
    total = sum((Decimal(item["total_cny"]) for item in entries), Decimal("0"))
    merged = {"schema_version": 1, "parts": entries, "total_cny": _money(total)}
    return merged, tuple(conflicts)


def _rule_require_identical_parts(parts: dict[str, Any]) -> MergeResult:
    """各分支必须给出同一份结果：不一样就是冲突，而且没有规则能替人决定。

    这条规则不解决冲突，只把冲突说清楚（谁和谁不一样），然后停下要人决定。
    """
    if not parts:
        raise ValueError("合并至少要有一份分支结果")
    first_id, first = next(iter(parts.items()))
    conflicts: list[str] = []
    for part_id, part in parts.items():
        if part_id == first_id:
            continue
        if part != first:
            conflicts.append(f"分支结果不一致：{part_id} 与 {first_id}")
    if conflicts:
        raise MergeConflictUnresolved(tuple(conflicts))
    merged = {
        "schema_version": 1,
        "parts": [{"part_id": part_id, "document": part} for part_id, part in parts.items()],
    }
    return merged, ()


#: 合并规则的唯一事实源。规则名即计划里写下的 ``rule``。
MERGE_RULES: dict[str, Callable[[dict[str, Any]], MergeResult]] = {
    "require_identical_parts": _rule_require_identical_parts,
    "sales_summary_total": _rule_sales_summary_total,
}


def merge_rules() -> tuple[str, ...]:
    """已登记的规则名（产品自己知道有哪些，不问模型）。"""
    return tuple(sorted(MERGE_RULES))


#: "任何能力产出都能读"的记号。规则读得懂什么，写在这里。
ANY_CAPABILITY = "*"

#: 每条规则读得懂哪种产出：规则名 → 能读的能力 id。
#:
#: 这是"规则 × 被合并步骤产出形状"的唯一事实源：计划准入（规则读得懂这个步骤
#: 的产出吗）、运行期（读不出来要给专门原因）、规划提示（每条规则能读什么）
#: 三处说法都从这里取，不另抄一份名单。
#:
#: `require_identical_parts` 比的是"各分支给的是不是同一份"，任何产出都能比；
#: `sales_summary_total` 要读销售汇总里的金额与来源，因此只读销售汇总步骤的产出
#: （写文件只回一句"已写入…"的写入回执读不出金额）。
MERGE_RULE_READS: dict[str, tuple[str, ...]] = {
    "require_identical_parts": (ANY_CAPABILITY,),
    "sales_summary_total": ("summarize_sales_csv",),
}

#: 每条规则需要哪种产出（给人看的说法，用于诊断与规划提示）。
MERGE_RULE_EXPECTS: dict[str, str] = {
    "require_identical_parts": "各分支给出同一份结果（任何分支产出都行）",
    "sales_summary_total": "销售汇总结果（summarize_sales_csv 产出的 report_json）",
}


def merge_rule_reads(rule: str, capability: str) -> bool:
    """这条规则读不读得懂这个能力产出的东西。"""
    reads = MERGE_RULE_READS.get(str(rule or "").strip())
    if reads is None:
        return False
    return ANY_CAPABILITY in reads or str(capability or "") in reads


def merge_rule_expectation(rule: str) -> str:
    """这条规则需要哪种产出（一句人话）。"""
    return MERGE_RULE_EXPECTS.get(str(rule or "").strip(), "已登记规则能读的产出")


def merge_rule_read_error(rule: str, parts: tuple[tuple[str, str], ...]) -> str:
    """规则读不了被合并步骤的产出时说清楚是哪几步、缺什么。

    ``parts`` 是 ``(步骤id, 能力id)`` 序列：一次把所有读不了的分支都点出来，
    不要让人修一遍再撞下一个。
    """
    named = "、".join(f"{part_id}（{capability}）" for part_id, capability in parts)
    return (f"合并规则 {rule} 读不了这些步骤的产出：{named}；"
            f"这条规则需要：{merge_rule_expectation(rule)}")


def merge_rule_reading_text() -> str:
    """每条已登记规则能读哪种产出（规划提示与诊断共用同一份说法）。"""
    lines = [f"{name}→{merge_rule_expectation(name)}" for name in merge_rules()]
    return "；".join(lines)


def apply_merge(rule: str, parts: dict[str, Any]) -> MergeResult:
    """按登记的规则合并；规则不存在就直接拒绝，不临时发明一条。"""
    handler = MERGE_RULES.get(str(rule or "").strip())
    if handler is None:
        raise ValueError(f"未登记的合并规则：{rule}")
    return handler(parts)


class MergeBranchOutputsRequest(Record):
    """合并步骤的参数。

    ``parts`` 由产品注入（合并的是哪些分支的实际输出），模型写不了，
    也不该写——它只能声明规则与落盘路径。

    ``rule`` 的 JSON Schema 里列出**已登记**的规则名（唯一事实源是
    ``MERGE_RULES``），这样规划模型在写计划时就能看到真实可选值，
    不必凭空发明一条规则名。运行时的准入口径不变：Schema 只做广告，
    真有未登记的规则名仍旧在计划准入与执行时拒绝。
    """

    path: str = Field(min_length=1)
    rule: str = Field(min_length=1)
    parts: dict[str, Any] = Field(default_factory=dict,
                                   json_schema_extra={"product_injected": True})

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema, handler):
        schema = handler(core_schema)
        rule = schema.get("properties", {}).get("rule")
        if isinstance(rule, dict):
            rule["enum"] = list(merge_rules())
        return schema


class MergeBranchOutputsOutput(Record):
    """合并步骤的产出：合并文档、落盘事实与被规则解决的冲突。"""

    merged: dict[str, Any]
    path: str
    digest: str
    total_bytes: int
    conflicts: tuple[str, ...] = ()


@tool(args_schema=MergeBranchOutputsRequest)
def merge_branch_outputs(path: str, rule: str, parts: dict[str, Any] | None = None) -> dict:
    """按明确规则把并行分支的结果合并成一份产物并登记产物；冲突解决不了就失败，不猜。"""
    from .. import tools as native_tools

    merged, conflicts = apply_merge(rule, parts or {})
    text = json.dumps(merged, ensure_ascii=False, indent=2) + "\n"
    native_tools.write_file.invoke({"path": path, "content": text, "purpose": "并行分支合并结果"})
    raw = text.encode("utf-8")
    return MergeBranchOutputsOutput(merged=merged, path=path,
                                    digest=hashlib.sha256(raw).hexdigest(),
                                    total_bytes=len(raw), conflicts=conflicts).model_dump(mode="json")
