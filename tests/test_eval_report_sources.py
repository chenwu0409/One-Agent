"""报告里标出样本来源的回归集。

守住一条线：**报告里的每个数字都要说得清是怎么来的**。

具体说：
- 逐样本表格里每条样本都要标明它是合成的、人工入库的、还是自动收录的；
- 汇总处写一句"多少个样本 = 几个合成 + 几个人工入库 + 几个自动收录"；
- 没计入统计的样本同样标来源（不然"降级"的是哪一类样本就说不清了）；
- 机读版（JSON）里也带上同一份来源统计。

来源用业务说法（"合成""人工入库""自动收录"），不出现内部代号。
"""
from __future__ import annotations

import json

from apcore.eval import cases as case_mod
from apcore.eval.report import (
    render_json,
    render_markdown,
    source_breakdown,
    source_word,
)
from apcore.eval.runner import run_eval
from apcore.eval.spec import EvalCase, ExcludedCase, KeyFact
from langchain_core.messages import HumanMessage


def _case(case_id: str, source: str) -> EvalCase:
    """造一条样本。

    人工入库 / 自动收录的样本在这里标成"人工认定够格"——否则它们会被够格判据
    挡在统计之外（造出来的样本只有一条消息，撑不起一次有意义的压缩）。
     """
    return EvalCase(
        case_id=case_id,
        title=f"样本 {case_id}",
        profile="m27",
        messages=[HumanMessage(content="看 src/a.py:12 的上下文有没有漏")],
        facts=[KeyFact(kind="evidence", text="src/a.py:12", must_keep=True)],
        source=source,
        status="active" if source != "synthetic" else "",
    )


def test_source_words_are_business_language():
    """来源说人话，不出现内部代号。"""
    assert source_word("synthetic") == "合成"
    assert source_word("real") == "人工入库"
    assert source_word("auto") == "自动收录"
    # 认不出来的来源原样透出，不编一个说法
    assert source_word("weird") == "weird"


def test_breakdown_counts_each_source():
    """来源统计：各多少条。"""
    cases = [_case("a", "synthetic"), _case("b", "synthetic"), _case("c", "real")]
    report = run_eval(cases=cases)
    counts = source_breakdown(report)
    assert counts["synthetic"] == 2
    assert counts["real"] == 1


def test_markdown_table_has_source_column():
    """逐样本表格里每条样本都标明来源。"""
    cases = [_case("syn-x", "synthetic"), _case("real-x", "real"), _case("auto-x", "auto")]
    report = run_eval(cases=cases)
    md = render_markdown(report)
    header = [line for line in md.splitlines() if line.startswith("| 样本 |")][0]
    assert "来源" in header
    body = md.split("## 逐样本结果", 1)[1]
    assert "合成" in body
    assert "人工入库" in body
    assert "自动收录" in body


def test_markdown_summary_says_how_many_of_each():
    """汇总处写一句"多少个样本 = 几个合成 + 几个人工入库"。"""
    cases = [_case("syn-x", "synthetic"), _case("syn-y", "synthetic"), _case("real-x", "real")]
    report = run_eval(cases=cases)
    md = render_markdown(report)
    assert "样本构成" in md
    assert "2 合成" in md
    assert "1 人工入库" in md


def test_excluded_samples_also_mark_source():
    """没计入统计的样本也标来源（降级的是哪一类，要说得清）。"""
    report = run_eval(cases=[_case("syn-x", "synthetic")])
    report.excluded.append(
        ExcludedCase(
            case_id="auto-y",
            title="被拒的自动样本",
            source="auto",
            reason="消息不足 8 条",
        )
    )
    md = render_markdown(report)
    excluded_section = md.split("## 未计入统计的样本", 1)[1]
    assert "自动收录" in excluded_section
    assert "消息不足 8 条" in excluded_section


def test_json_carries_source_breakdown():
    """机读版里也带同一份来源统计。"""
    cases = [_case("syn-x", "synthetic"), _case("real-x", "real")]
    report = run_eval(cases=cases)
    data = json.loads(render_json(report))
    assert data["by_source"] == {"synthetic": 1, "real": 1}
    # 逐样本里本来就有 source，机器读得到
    assert {c["source"] for c in data["cases"]} == {"synthetic", "real"}


def test_real_sample_library_untouched_by_report():
    """出报告不动样本库（只读）。"""
    before = sorted(p.name for p in case_mod.real_samples_dir().glob("*.json"))
    report = run_eval()
    render_markdown(report)
    render_json(report)
    after = sorted(p.name for p in case_mod.real_samples_dir().glob("*.json"))
    assert before == after
