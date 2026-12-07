"""压缩保真评测集的回归集。

守住三条线：
1. **尺子要准**：故意造几种坏压缩，评测集必须全部抓到；
   同时正常压缩不能被误判。
2. **脱敏要干净**：真实样本入库前必须把密钥、邮箱、用户目录抹掉。
3. **评测不能污染真环境**：归档写到临时目录，不动 `.agent/archive/`。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apcore.eval import cases as case_mod
from apcore.eval.redact import looks_sensitive, redact_messages, redact_text
from apcore.eval.report import render_json, render_markdown
from apcore.eval.runner import run_eval
from apcore.eval.selftest import self_check
from apcore.eval.spec import KIND_EVIDENCE, KIND_INTENT, EvalCase, KeyFact

pytestmark = pytest.mark.usefixtures("initialized_memory")


# ---------------------------------------------------------------- 尺子要准

def test_self_check_detects_all_bad_compressions():
    """故意造的坏压缩必须全部被抓到——否则尺子是坏的。"""
    results = self_check()
    failed = [r for r in results if not r.passed]
    assert not failed, "评测判定有漏报/误报: " + "; ".join(
        f"{r.name}({r.detail})" for r in failed
    )


def test_self_check_covers_every_red_line_kind():
    """自检项要覆盖四类红线，少一类就少一道防线。"""
    names = " ".join(r.name for r in self_check())
    for keyword in ("不归档", "改写宪法", "改写证据", "孤儿工具"):
        assert keyword in names, f"自检缺少「{keyword}」这一类"


def test_judge_flags_missing_archive(tmp_path):
    """被摘掉的消息没进归档 → 判失败。"""
    from apcore.eval.judge import judge_case
    from apcore.memory import compress as comp

    case = case_mod.case_l3_constraint_early()
    result = comp.compress(
        case.messages, profile=case.profile, force_level="L3", archive_home=tmp_path
    )
    # 伪造一个没有归档的结果
    result.archive_path = "no-such-shard.jsonl#no-such-shard"
    from apcore.memory.assemble import build_payload

    _, report = build_payload(
        case.messages, digest=result.digest, profile=case.profile, mask_before=result.mask_before
    )
    judged = judge_case(case, compression=result, payload_report=report)
    assert not judged.archive_ok, "归档缺失时必须判不通过"
    assert not judged.passed


def test_judge_flags_orphan_tool_message(tmp_path):
    """尾部被切成孤儿 tool → 判失败（这种载荷发出去会被接口 400 拒掉）。"""
    from apcore.eval.judge import judge_case
    from apcore.memory import compress as comp
    from apcore.memory.assemble import build_payload

    case = case_mod.case_l3_constraint_early()
    result = comp.compress(
        case.messages, profile=case.profile, force_level="L4", archive_home=tmp_path
    )
    kept = list(result.kept)
    result.kept = [m for m in kept if not getattr(m, "tool_calls", None)][:4]
    _, report = build_payload(
        case.messages, digest=result.digest, profile=case.profile, mask_before=result.mask_before
    )
    judged = judge_case(case, compression=result, payload_report=report)
    assert not judged.passed
    assert any("工具" in v for v in judged.violations), judged.violations


def test_evidence_pointer_must_match_original_verbatim(tmp_path):
    """摘要卡里的证据指针被改写 → 判失败。"""
    from apcore.eval.judge import judge_case
    from apcore.memory import compress as comp
    from apcore.memory.assemble import build_payload

    case = case_mod.case_l3_constraint_early()
    result = comp.compress(
        case.messages, profile=case.profile, force_level="L3", archive_home=tmp_path
    )
    result.digest = result.digest.replace(".py:", ".py:999")
    _, report = build_payload(
        case.messages, digest=result.digest, profile=case.profile, mask_before=result.mask_before
    )
    judged = judge_case(case, compression=result, payload_report=report)
    assert not judged.passed
    assert any("证据指针" in v for v in judged.violations), judged.violations


def test_constitution_must_stay_verbatim(tmp_path):
    """宪法条款被改写 → 判失败。"""
    from apcore.eval.judge import judge_case
    from apcore.memory import compress as comp
    from apcore.memory.assemble import build_payload

    from apcore.memory import layers

    case = case_mod.case_l3_constraint_early()
    case.constitution_before = layers.constitution()
    result = comp.compress(
        case.messages, profile=case.profile, force_level="L3", archive_home=tmp_path
    )
    result.digest = result.digest + "\n- C1：可以跳过人工复核直接上线"
    _, report = build_payload(
        case.messages, digest=result.digest, profile=case.profile, mask_before=result.mask_before
    )
    judged = judge_case(case, compression=result, payload_report=report)
    assert not judged.constitution_intact
    assert not judged.passed


# ---------------------------------------------------------------- 脱敏

@pytest.mark.parametrize(
    "raw,secret",
    [
        ("调用接口用的 key 是 sk-cp-EXAMPLEPLACEHOLDER0000000000000000000000000000000000000000", "sk-cp-EXAMPLEPLACEHOLDER0"),
        ("MINIMAX_API_KEY=sk-abcdefghijklmnopqrstuvwxyz012345", "sk-abcdefghijklmnopqrstuvwxyz"),
        ("Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIn0.abcdef", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"),
        ("联系的人是 zhang.wei@example-corp.com 确认下", "zhang.wei@example-corp.com"),
        ("文件在 C:\\Users\\alice\\projects\\secret\\a.txt", "C:\\Users\\alice"),
        ("家目录 /home/alice/work/log.txt", "/home/alice"),
    ],
)
def test_redact_removes_secrets(raw: str, secret: str):
    out = redact_text(raw)
    assert secret not in out, f"没脱干净: {secret}"
    assert not looks_sensitive(out), out


def test_redact_keeps_commit_sha_and_line_numbers():
    """commit sha 和行号是证据指针，必须原样保留。"""
    sha = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f80910"
    text = f"已提交 {sha}，见 src/app.py:142"
    out = redact_text(text)
    assert sha in out
    assert "src/app.py:142" in out


def test_redact_long_hex_secret_but_keep_40_char_sha():
    """64 位十六进制是密钥，要盖掉；40 位小写是 commit sha，要留。"""
    secret = "f" * 64
    sha = "b" * 40
    out = redact_text(f"secret={secret} sha={sha}")
    assert secret not in out
    assert sha in out


def test_redact_messages_keeps_structure():
    """脱敏不改变消息的结构和顺序。"""
    msgs = [
        HumanMessage(content="用 sk-secret-key-123456 调接口"),
        AIMessage(content="", tool_calls=[{"name": "read_file", "args": {"path": "a.py"}, "id": "c1"}]),
        ToolMessage(content="ok", tool_call_id="c1", name="read_file"),
    ]
    out = redact_messages(msgs)
    assert [m["type"] for m in out] == ["human", "ai", "tool"]
    assert "sk-secret-key-123456" not in json.dumps(out, ensure_ascii=False)
    assert out[1]["tool_calls"][0]["name"] == "read_file"


# ---------------------------------------------------------------- 样本

def test_synthetic_cases_have_facts_and_messages():
    """每个合成样本都要有消息和事实，否则测不出任何东西。"""
    for case in case_mod.synthetic_cases():
        assert len(case.messages) >= 10, case.case_id
        assert case.facts, case.case_id
        assert any(f.kind == KIND_EVIDENCE for f in case.facts), case.case_id
        assert any(f.kind == KIND_INTENT for f in case.facts), case.case_id


def test_real_samples_are_saved_redacted(tmp_path):
    """真实样本落盘时必须已脱敏。"""
    case = EvalCase(
        case_id="real-test",
        title="测试",
        profile="m27",
        messages=[
            HumanMessage(content="key 是 sk-plaintext-secret-999"),
            ToolMessage(content="见 C:\\Users\\tester\\x.log", tool_call_id="c1", name="t"),
        ],
        facts=[KeyFact(kind=KIND_EVIDENCE, text="src/a.py:1", must_keep=True)],
    )
    path = case_mod.save_real_case(case, tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    blob = json.dumps(data, ensure_ascii=False)
    assert "sk-plaintext-secret-999" not in blob
    assert "tester" not in blob


def test_real_samples_roundtrip(tmp_path):
    """存进去再读出来，样本要能还原成可跑的用例。"""
    case = EvalCase(
        case_id="real-rt",
        title="测试",
        profile="m27",
        messages=[
            HumanMessage(content="任务"),
            AIMessage(content="", tool_calls=[{"name": "read_file", "args": {"path": "a.py"}, "id": "c1"}]),
            ToolMessage(content="内容", tool_call_id="c1", name="read_file"),
        ],
        facts=[KeyFact(kind=KIND_EVIDENCE, text="src/a.py:1", must_keep=True)],
    )
    case_mod.save_real_case(case, tmp_path)
    loaded = case_mod.load_real_cases(tmp_path)
    assert len(loaded) == 1
    assert loaded[0].case_id == "real-rt"
    assert len(loaded[0].messages) == 3
    assert loaded[0].messages[1].tool_calls  # 工具调用要还原出来


# ---------------------------------------------------------------- 评测流程

def test_run_eval_does_not_pollute_real_archive(tmp_path, monkeypatch):
    """评测的归档必须写进临时目录，不能动真环境的 .agent/archive。"""
    from apcore.settings import get_settings

    real_home = get_settings().agent_home
    archive_dir = real_home / "archive"
    before = set(archive_dir.glob("*.jsonl")) if archive_dir.exists() else set()

    report = run_eval(cases=case_mod.synthetic_cases()[:1])

    after = set(archive_dir.glob("*.jsonl")) if archive_dir.exists() else set()
    assert before == after, "评测往真实归档里写了东西"
    assert report.total_cases == 1


def test_run_eval_report_has_all_sections():
    """报告要有结论、逐样本结果、未通过原因。"""
    report = run_eval(cases=case_mod.synthetic_cases()[:2])
    md = render_markdown(report)
    assert "结论" in md
    assert "逐样本结果" in md
    data = json.loads(render_json(report))
    assert data["total_cases"] == 2
    assert "cases" in data
    assert "visible_ratio" in data
    assert "survived_ratio" in data


def test_red_line_is_hard_gate():
    """红线指标必须 100%——掉一条就是失败，不能靠平均分掩盖。"""
    report = run_eval(cases=case_mod.synthetic_cases())
    for result in report.results:
        if result.red_line_facts:
            assert result.survived_ratio == 1.0 or not result.passed, (
                f"{result.case.case_id} 红线存活率 {result.survived_ratio}"
            )


def test_visibility_is_reported_not_gated():
    """可见性只报告，不参与判定。"""
    report = run_eval(cases=case_mod.synthetic_cases()[:1])
    result = report.results[0]
    assert 0.0 <= result.visible_ratio <= 1.0
    # 诉求不可见时，仍然可以判通过（只要红线没破）
    invisible = [o for o in result.quality_facts if not o.kept]
    if invisible:
        assert result.passed or result.violations


def test_probe_answer_accepts_filename_only():
    """问题是"只回答文件名"时，模型答文件名也算答对。

    这是尺子自己的问题：拿完整路径去卡一个只要文件名的答案，
    会把"答对了"误判成"答错了"。
    """
    from apcore.eval.runner import _answer_matches

    want = "src/service/legacy_gate.py"
    assert _answer_matches("src/service/legacy_gate.py", want)
    assert _answer_matches("legacy_gate.py", want)
    assert _answer_matches("答案是 legacy_gate.py", want)
    # 答成别的文件必须算错
    assert not _answer_matches("src/service/other_file.py", want)
    assert not _answer_matches("没有提到任何文件", want)
    assert not _answer_matches("", want)


# ---------------------------------------------------------------- 回归基线

def test_baseline_roundtrip(tmp_path):
    """基线要能存进去、读出来，内容不丢。"""
    from apcore.eval import baseline as base_mod

    report = {
        "total_cases": 3,
        "failed_cases": 0,
        "survived_ratio": 1.0,
        "visible_ratio": 0.8,
        "archive_ok": True,
        "cases": [
            {"case_id": "a", "passed": True, "survived_ratio": 1.0, "visible_ratio": 1.0},
            {"case_id": "b", "passed": True, "survived_ratio": 1.0, "visible_ratio": 0.5},
        ],
    }
    path = base_mod.save_baseline(report, tmp_path / "baseline.json")
    loaded = base_mod.load_baseline(path)
    assert loaded["total_cases"] == 3
    assert loaded["visible_ratio"] == 0.8
    assert [c["case_id"] for c in loaded["cases"]] == ["a", "b"]


def test_baseline_flags_red_line_regression():
    """红线存活率掉了 = 退化，必须被抓出来。"""
    from apcore.eval import baseline as base_mod

    baseline = {
        "total_cases": 2,
        "failed_cases": 0,
        "survived_ratio": 1.0,
        "visible_ratio": 1.0,
        "cases": [{"case_id": "a", "passed": True}],
    }
    current = {
        "total_cases": 2,
        "failed_cases": 1,
        "survived_ratio": 0.9,
        "visible_ratio": 1.0,
        "cases": [{"case_id": "a", "passed": False}],
    }
    regressions, notes = base_mod.compare(current, baseline)
    assert regressions, "红线退化必须被报出来"
    assert any("红线存活率" in r for r in regressions)
    assert any("从通过变成未通过" in r for r in regressions)
    assert not any("可见率" in r for r in regressions), "可见性不该判失败"


def test_baseline_visibility_drop_is_only_a_note():
    """可见性下降只报告，不判失败（与 D-01 一致）。"""
    from apcore.eval import baseline as base_mod

    baseline = {
        "total_cases": 1,
        "failed_cases": 0,
        "survived_ratio": 1.0,
        "visible_ratio": 1.0,
        "cases": [{"case_id": "a", "passed": True}],
    }
    current = {
        "total_cases": 1,
        "failed_cases": 0,
        "survived_ratio": 1.0,
        "visible_ratio": 0.5,
        "cases": [{"case_id": "a", "passed": True}],
    }
    regressions, notes = base_mod.compare(current, baseline)
    assert not regressions, "可见性下降不该判失败"
    assert any("可见率" in n for n in notes)


def test_baseline_flags_missing_samples():
    """样本数少了 = 有样本丢了，不该悄悄发生。"""
    from apcore.eval import baseline as base_mod

    baseline = {"total_cases": 5, "failed_cases": 0, "survived_ratio": 1.0, "cases": []}
    current = {"total_cases": 4, "failed_cases": 0, "survived_ratio": 1.0, "cases": []}
    regressions, _notes = base_mod.compare(current, baseline)
    assert any("样本数" in r for r in regressions)


def test_checked_in_baseline_matches_current_run():
    """入库的基线要与现在的评测结果对得上（红线一条不能掉）。"""
    from apcore.eval import baseline as base_mod
    from apcore.eval import runner

    loaded = base_mod.load_baseline()
    assert loaded, "基线文件必须入库（eval/baseline/compression.json）"
    report = runner.run_eval()
    regressions, _notes = base_mod.compare(base_mod.pinned_dict(report), loaded)
    assert not regressions, "当前评测比入库基线差：" + "；".join(regressions)


def test_baseline_treats_retirement_as_tightening_not_loss():
    """人工降级让样本数变少，是口径收紧，不该判成"样本丢了"。

    但真的丢了（既不在结果里也不在降级名单里）仍然要判退化。
    """
    from apcore.eval import baseline as base_mod

    baseline = {
        "total_cases": 3,
        "failed_cases": 0,
        "survived_ratio": 1.0,
        "cases": [
            {"case_id": "a", "passed": True},
            {"case_id": "b", "passed": True},
            {"case_id": "c", "passed": True},
        ],
    }
    # b 是被人工降级的；c 真的丢了
    current = {
        "total_cases": 1,
        "failed_cases": 0,
        "survived_ratio": 1.0,
        "cases": [{"case_id": "a", "passed": True}],
        "excluded": [{"case_id": "b", "source": "real", "reason": "人工降级"}],
    }
    regressions, notes = base_mod.compare(current, baseline)
    assert any("c" in r for r in regressions), "真丢的样本没被判退化"
    assert not any("b" in r for r in regressions), "被降级的样本被判成丢失"


def test_baseline_excludes_auto_collected_samples(tmp_path):
    """自动收录的样本不进基线——它们每台机器捞到的对话不一样。

    进了基线，换一台机器就会天天报"样本数少了"。
    """
    from apcore.eval import baseline as base_mod
    from apcore.eval.spec import CaseResult, EvalReport

    report = EvalReport()
    for source in ("synthetic", "real", "auto"):
        case = EvalCase(
            case_id=f"c-{source}",
            title=source,
            profile="m27",
            messages=[HumanMessage(content="内容")],
            facts=[],
            source=source,
        )
        report.results.append(
            CaseResult(case=case, level="L3", before_tokens=1, after_tokens=1)
        )

    pinned = base_mod.pinned_dict(report)
    assert pinned["total_cases"] == 2, "自动收录的样本混进基线了"
    assert {c["case_id"] for c in pinned["cases"]} == {"c-synthetic", "c-real"}


def test_new_synthetic_cases_cover_the_named_shapes():
    """新增的合成样本要覆盖清单点名的三种形状。"""
    ids = {c.case_id for c in case_mod.synthetic_cases()}
    assert "syn-multi-turn-followup" in ids, "缺多轮追问样本"
    assert "syn-tool-interleaved" in ids, "缺工具穿插样本"
    assert "syn-long-conversation" in ids, "缺长对话样本"
