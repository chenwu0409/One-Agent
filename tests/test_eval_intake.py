"""评测集自动吸收真实样本的回归集。

守住三条线：
1. **够格的必须进得来**：用户在本平台真干过活的对话，能被收进评测集；
2. **冒烟的必须进不来**："说句话""测试一下"这种只会稀释评测集，
   而且拒的时候要说清为什么；
3. **人工入库的样本不能被盖掉**：自动收录是补充，不是覆盖。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apcore.checkpoint.store import CheckpointStore
from apcore.eval import cases as case_mod
from apcore.eval.intake import (
    IntakeThresholds,
    assess_intake,
    count_evidence,
    count_intents,
)
from apcore.eval.runner import run_case
from apcore.eval.spec import KIND_EVIDENCE, KIND_INTENT, EvalCase, KeyFact
from apcore.settings import get_settings


# ---------------------------------------------------------------- 判据本身

def _good_messages() -> list:
    """够格的对话：有真诉求、有可核对的证据指针、消息够多。"""
    return [
        HumanMessage(content="帮我看看 src/apcore/graph.py:42 的上下文装配有没有漏"),
        AIMessage(
            content="先读文件。",
            tool_calls=[
                {"name": "read_file", "args": {"path": "src/apcore/graph.py"}, "id": "c1"}
            ],
        ),
        ToolMessage(
            content="def build_payload(...):\n    # 见 src/apcore/graph.py:42\n",
            tool_call_id="c1",
            name="read_file",
        ),
        AIMessage(content="装配逻辑在 src/apcore/graph.py:42，已读到。"),
        HumanMessage(content="那把 src/apcore/memory/compress.py:120 的摘要卡也看一下"),
        AIMessage(
            content="好。",
            tool_calls=[
                {
                    "name": "read_file",
                    "args": {"path": "src/apcore/memory/compress.py"},
                    "id": "c2",
                }
            ],
        ),
        ToolMessage(
            content="def make_digest(...):\n    # 见 src/apcore/memory/compress.py:120\n",
            tool_call_id="c2",
            name="read_file",
        ),
        AIMessage(content="摘要卡逻辑在 src/apcore/memory/compress.py:120。"),
    ]


def _smoke_messages() -> list:
    """冒烟对话：消息够多，但全是"说句话"这种，没诉求也没证据。"""
    return [
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
        HumanMessage(content="说句话"),
        AIMessage(content="在。"),
    ]


def test_intake_accepts_real_work():
    """真干过活的对话判够格。"""
    verdict = assess_intake(_good_messages())
    assert verdict.ok, verdict.summary
    assert verdict.stats["messages"] == 8
    assert verdict.stats["intents"] >= 1
    assert verdict.stats["evidence"] >= 1


def test_intake_rejects_smoke_test():
    """冒烟测试判不够格，并且说清为什么。"""
    verdict = assess_intake(_smoke_messages())
    assert not verdict.ok
    reason = "；".join(verdict.reasons)
    assert "诉求" in reason, reason
    assert "证据" in reason, reason
    assert verdict.stats["intents"] == 0
    assert verdict.stats["evidence"] == 0


def test_intake_rejects_short_conversation():
    """消息太少的对话不够格——压缩器根本不会动它。"""
    verdict = assess_intake([HumanMessage(content="帮我看看 src/apcore/graph.py:42")])
    assert not verdict.ok
    assert any("消息" in r for r in verdict.reasons)


def test_intent_needs_enough_words():
    """单条诉求太短按冒烟话处理；够长才算真诉求。"""
    short = [HumanMessage(content="跑一下"), AIMessage(content="好")]
    long = [HumanMessage(content="帮我把压缩链路的红线逐条核对一遍")]
    assert count_intents(short, min_chars=12) == []
    assert len(count_intents(long, min_chars=12)) == 1


def test_evidence_comes_from_real_pointers():
    """证据指针只认路径、行号、sha、错误码这类可核对的东西。"""
    found = count_evidence(
        [
            HumanMessage(content="看 src/apcore/graph.py:42"),
            AIMessage(content="报错 ERR-5001"),
            AIMessage(content="随手说一句，没有任何指针"),
        ]
    )
    assert "src/apcore/graph.py:42" in found
    assert "ERR-5001" in found


def test_thresholds_come_from_config():
    """阈值走配置文件，不写死在代码里。"""
    th = IntakeThresholds.from_config()
    assert th.min_messages >= 1
    assert th.min_intent_chars >= 1
    # 配置里改一个值，阈值跟着变
    custom = IntakeThresholds.from_config({"sample_intake": {"min_messages": 99}})
    assert custom.min_messages == 99
    # 缺项时用默认值，不该崩
    partial = IntakeThresholds.from_config({"sample_intake": {}})
    assert partial.min_messages == IntakeThresholds().min_messages


# ---------------------------------------------------------------- 收录链路

def _seed(store: CheckpointStore, thread_id: str, messages) -> None:
    """往临时状态库里塞一条对话。"""
    from langgraph.checkpoint.base import empty_checkpoint

    ck = empty_checkpoint()
    ck["channel_values"] = {"messages": list(messages)}
    ck["channel_versions"] = {"messages": "1"}
    ck["versions_seen"] = {}
    ck["id"] = f"cp-{thread_id}-1"
    cfg = {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}}
    store.saver.put(cfg, ck, {}, {"messages": "1"})


@pytest.fixture
def temp_store(tmp_path):
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    yield store
    store.close()


def test_export_collects_good_and_rejects_smoke(temp_store, tmp_path):
    """够格的收、冒烟的拒，两边都要说清楚。"""
    _seed(temp_store, "t-good", _good_messages())
    _seed(temp_store, "t-smoke", _smoke_messages())

    report = case_mod.export_real_cases(
        ["t-good", "t-smoke"], store=temp_store, directory=tmp_path / "auto"
    )

    assert len(report.written) == 1
    assert report.written[0].exists()
    assert report.written[0].name == "real-t-good.json"

    skipped = dict(report.skipped)
    assert "t-smoke" in skipped
    assert "诉求" in "；".join(skipped["t-smoke"])


def test_export_skips_missing_thread(temp_store, tmp_path):
    """状态库里没有的线程要说清楚，不能悄悄消失。"""
    report = case_mod.export_real_cases(
        ["t-nope"], store=temp_store, directory=tmp_path / "auto"
    )
    assert not report.written
    assert report.skipped
    assert "没有" in "；".join(report.skipped[0][1])


def test_exported_case_can_be_evaluated(temp_store, tmp_path):
    """收进来的样本要真的能跑评测——否则收它干什么。"""
    _seed(temp_store, "t-good", _good_messages())
    case_mod.export_real_cases(
        ["t-good"], store=temp_store, directory=tmp_path / "auto"
    )

    loaded = case_mod.load_real_cases(tmp_path / "auto")
    assert len(loaded) == 1
    case = loaded[0]
    assert case.source == "auto"
    assert any(f.kind == KIND_EVIDENCE for f in case.facts)
    assert any(f.kind == KIND_INTENT for f in case.facts)

    result = run_case(case, archive_home=tmp_path / "archive")
    assert result.passed, result.violations


def test_export_does_not_overwrite_curated_samples(temp_store, tmp_path, monkeypatch):
    """人工入库的样本优先：撞名时自动收录跳过，不覆盖人挑过的那份。"""
    samples = tmp_path / "samples"
    real_dir = samples / "real"
    real_dir.mkdir(parents=True)
    curated = EvalCase(
        case_id="real-t-good",
        title="人工挑过的版本",
        profile="m27",
        messages=[HumanMessage(content="人工版本")],
        facts=[KeyFact(kind=KIND_EVIDENCE, text="src/a.py:1", must_keep=True)],
        source="real",
    )
    path = case_mod.save_real_case(curated, real_dir)
    before = path.read_text(encoding="utf-8")

    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(samples))
    get_settings.cache_clear()
    try:
        _seed(temp_store, "t-good", _good_messages())
        report = case_mod.export_real_cases(
            ["t-good"], store=temp_store, directory=samples / "auto"
        )
        assert not report.written, "撞名的样本被重新收了一遍"
        assert report.duplicated == ["t-good"]
        assert path.read_text(encoding="utf-8") == before, "人工入库的样本被改了"
    finally:
        get_settings.cache_clear()


def test_load_all_cases_prefers_curated_on_collision(tmp_path, monkeypatch):
    """两边撞名时，读进来的以人工入库那份为准。"""
    samples = tmp_path / "samples"
    real_dir = samples / "real"
    auto_dir = samples / "auto"
    real_dir.mkdir(parents=True)
    auto_dir.mkdir(parents=True)

    case_mod.save_real_case(
        EvalCase(
            case_id="real-x",
            title="人工版",
            profile="m27",
            messages=[HumanMessage(content="人工")],
            facts=[],
            source="real",
        ),
        real_dir,
    )
    case_mod.save_real_case(
        EvalCase(
            case_id="real-x",
            title="自动版",
            profile="m27",
            messages=[HumanMessage(content="自动")],
            facts=[],
            source="auto",
        ),
        auto_dir,
    )

    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(samples))
    get_settings.cache_clear()
    try:
        cases = case_mod.load_all_cases()
        assert len(cases) == 1
        assert cases[0].title == "人工版"
    finally:
        get_settings.cache_clear()


def test_source_field_roundtrip(tmp_path):
    """样本文件里要记下它是人工入库还是自动收录，读回来才知道。"""
    case = EvalCase(
        case_id="real-src",
        title="来源标记",
        profile="m27",
        messages=[HumanMessage(content="内容")],
        facts=[],
        source="auto",
    )
    path = case_mod.save_real_case(case, tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["source"] == "auto"

    loaded = case_mod.load_real_cases(tmp_path)
    assert loaded[0].source == "auto"


def test_curated_samples_keep_their_source(tmp_path):
    """人工入库的样本没写来源字段时，按人工读。"""
    path = tmp_path / "real-old.json"
    path.write_text(
        json.dumps(
            {
                "case_id": "real-old",
                "title": "老样本",
                "profile": "m27",
                "messages": [{"type": "human", "content": "内容"}],
                "facts": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    loaded = case_mod.load_real_cases(tmp_path)
    assert loaded[0].source == "real"


def test_case_id_survives_odd_thread_ids(temp_store, tmp_path):
    """线程名里有不能当文件名的字符时，样本名要能安全落盘。"""
    _seed(temp_store, "t/odd:name", _good_messages())
    report = case_mod.export_real_cases(
        ["t/odd:name"], store=temp_store, directory=tmp_path / "auto"
    )
    assert len(report.written) == 1
    path = report.written[0]
    assert path.exists()
    assert path.name == "real-t-odd-name.json"


def test_export_report_summarizes():
    """结果摘要要能一眼看清收了多少、拒了多少。"""
    report = case_mod.ExportReport()
    report.written.append(Path("a.json"))
    report.skipped.append(("t-x", ["消息太少"]))
    assert "收 1 条" in report.summary
    assert "未收 1 条" in report.summary
