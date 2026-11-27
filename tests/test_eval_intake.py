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


# ------------------------------------------------- 存量体检与清退（第 1 项）

def _sample(case_id: str, messages, *, source: str = "real") -> EvalCase:
    return EvalCase(
        case_id=case_id,
        title=case_id,
        profile="m27",
        messages=list(messages),
        facts=case_mod._facts_from_messages(messages),
        source=source,
    )


def test_audit_reports_qualified_and_unqualified(tmp_path, monkeypatch):
    """体检要把每条样本过一遍，说清够格还是不够格、为什么。"""
    samples = tmp_path / "samples"
    real_dir = samples / "real"
    real_dir.mkdir(parents=True)
    case_mod.save_real_case(_sample("real-good", _good_messages()), real_dir)
    case_mod.save_real_case(_sample("real-smoke", _smoke_messages()), real_dir)

    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(samples))
    get_settings.cache_clear()
    try:
        rows = case_mod.audit_cases()
        verdicts = {case.case_id: v for case, v in rows}
        assert set(verdicts) == {"real-good", "real-smoke"}
        assert verdicts["real-good"].ok
        assert not verdicts["real-smoke"].ok
        assert verdicts["real-smoke"].reasons, "不够格要说清为什么"
    finally:
        get_settings.cache_clear()


def test_unqualified_sample_is_excluded_from_stats_but_kept_in_report(
    tmp_path, monkeypatch
):
    """不够格的样本不计入统计，但仍要在报告里出现并标注原因。"""
    from apcore.eval import runner

    samples = tmp_path / "samples"
    real_dir = samples / "real"
    real_dir.mkdir(parents=True)
    case_mod.save_real_case(_sample("real-good", _good_messages()), real_dir)
    case_mod.save_real_case(_sample("real-smoke", _smoke_messages()), real_dir)

    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(samples))
    get_settings.cache_clear()
    try:
        report = runner.run_eval(cases=case_mod.load_all_cases())
        counted = {r.case.case_id for r in report.results}
        assert "real-good" in counted
        assert "real-smoke" not in counted, "不够格的样本还在撑样本数"

        excluded = {e.case_id: e for e in report.excluded}
        assert "real-smoke" in excluded, "不够格的样本从报告里消失了"
        assert excluded["real-smoke"].reason

        # 降级不是删除：文件还在
        assert (real_dir / "real-smoke.json").exists()
    finally:
        get_settings.cache_clear()


def test_manual_retire_overrides_criteria(tmp_path, monkeypatch):
    """人工降级要生效，并且写回样本文件（下次评测照它走）。"""
    from apcore.eval.intake import STATUS_RETIRED, assess_case

    samples = tmp_path / "samples"
    real_dir = samples / "real"
    real_dir.mkdir(parents=True)
    case_mod.save_real_case(_sample("real-good", _good_messages()), real_dir)

    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(samples))
    get_settings.cache_clear()
    try:
        case_mod.set_case_status("real-good", STATUS_RETIRED, reason="人工降级")
        loaded = case_mod.load_real_cases(real_dir)
        assert loaded[0].status == STATUS_RETIRED
        assert loaded[0].status_reason == "人工降级"
        assert not assess_case(loaded[0]).ok, "人工降级没有生效"
    finally:
        get_settings.cache_clear()


def test_manual_activate_is_not_overridden_by_criteria(tmp_path, monkeypatch):
    """人工认定够格时，判据不许推翻人的决定。"""
    from apcore.eval.intake import assess_case

    samples = tmp_path / "samples"
    real_dir = samples / "real"
    real_dir.mkdir(parents=True)
    case_mod.save_real_case(_sample("real-smoke", _smoke_messages()), real_dir)

    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(samples))
    get_settings.cache_clear()
    try:
        case_mod.set_case_status("real-smoke", "active", reason="人工认定够格")
        loaded = case_mod.load_real_cases(real_dir)
        assert assess_case(loaded[0]).ok, "人工认定够格被判据推翻了"
    finally:
        get_settings.cache_clear()


def test_synthetic_samples_are_always_qualified():
    """合成样本永远算够格——用"真实对话够不够格"去卡它们是拿错尺子。"""
    from apcore.eval.intake import assess_case

    for case in case_mod.synthetic_cases():
        assert assess_case(case).ok, case.case_id


def test_intent_threshold_is_shared_between_judgement_and_facts():
    """判据与事实抽取用同一把尺子（口径写在配置里，不各写一份）。"""
    from apcore.eval.intake import IntakeThresholds

    th = IntakeThresholds.from_config()
    # 一条比门槛短一点的诉求：判据不算它，事实抽取也不该记它
    short = "帮我看看 graph.py"  # 13 字，够门槛；改用更短的
    short = "看 graph.py"  # 10 字，低于 12
    messages = [HumanMessage(content=short)]
    assert not case_mod._facts_from_messages(messages, min_intent_chars=th.min_intent_chars)
    long_msg = [HumanMessage(content="帮我看看 src/apcore/graph.py:42 的上下文装配")]
    assert case_mod._facts_from_messages(long_msg, min_intent_chars=th.min_intent_chars)


# ------------------------------------------------- 晋级通道（第 2 项）

def test_auto_sample_can_be_promoted_to_curated(tmp_path, monkeypatch):
    """自动样本能晋级成人工入库样本：换目录、换来源、进版本管理。"""
    from apcore.eval.baseline import PINNED_SOURCES

    samples = tmp_path / "samples"
    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(samples))
    get_settings.cache_clear()
    try:
        auto_dir = case_mod.auto_samples_dir()
        auto_dir.mkdir(parents=True, exist_ok=True)
        case_mod.save_real_case(
            _sample("real-t1", _good_messages(), source="auto"), auto_dir
        )

        report = case_mod.promote_case("real-t1", note="值得钉进基线")
        assert report.ok, report.summary
        target = report.promoted
        assert target is not None and target.exists()
        assert target.parent == case_mod.real_samples_dir(), "晋级后没落进人工目录"

        loaded = case_mod.load_real_cases(case_mod.real_samples_dir())
        assert len(loaded) == 1
        assert loaded[0].source == "real", "晋级后来源没改成人工"
        assert loaded[0].source in PINNED_SOURCES, "晋级后没进基线的样本集合"
        assert loaded[0].status_reason == "值得钉进基线"

        # 自动目录里那份不留副本：同一份对话不该存两遍
        assert not (auto_dir / "real-t1.json").exists()
    finally:
        get_settings.cache_clear()


def test_unqualified_auto_sample_cannot_be_promoted(tmp_path, monkeypatch):
    """不够格的样本不许晋级——钉进基线只会稀释指标。"""
    samples = tmp_path / "samples"
    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(samples))
    get_settings.cache_clear()
    try:
        auto_dir = case_mod.auto_samples_dir()
        auto_dir.mkdir(parents=True, exist_ok=True)
        case_mod.save_real_case(
            _sample("real-t2", _smoke_messages(), source="auto"), auto_dir
        )

        report = case_mod.promote_case("real-t2")
        assert not report.ok
        assert report.skipped, "拒绝了却没说明为什么"
        assert (auto_dir / "real-t2.json").exists(), "被拒的样本不该被动过"
    finally:
        get_settings.cache_clear()


def test_promotion_redacts_again(tmp_path, monkeypatch):
    """晋级时再脱敏一次：人手工改过文件，手滑贴进密钥是常事。"""
    samples = tmp_path / "samples"
    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(samples))
    get_settings.cache_clear()
    try:
        auto_dir = case_mod.auto_samples_dir()
        auto_dir.mkdir(parents=True, exist_ok=True)
        path = case_mod.save_real_case(
            _sample("real-t3", _good_messages(), source="auto"), auto_dir
        )

        # 模拟"人手工改过文件，手滑贴进一个密钥"
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["messages"].append(
            {"type": "human", "content": "密钥是 sk-plaintext-secret-999"}
        )
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        report = case_mod.promote_case("real-t3")
        assert report.ok, report.summary
        blob = report.promoted.read_text(encoding="utf-8")
        assert "sk-plaintext-secret-999" not in blob, "晋级时没重新脱敏"
    finally:
        get_settings.cache_clear()


# ------------------------------------------- 自动收录的租户隔离（第 3 项）

def test_auto_samples_are_stored_per_tenant(tmp_path, monkeypatch):
    """自动收录的产物按租户分目录：租户之间不串对话。"""
    from apcore.tenancy import tenant_scope

    samples = tmp_path / "samples"
    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(samples))
    get_settings.cache_clear()
    try:
        with tenant_scope("tenant-a"):
            a_dir = case_mod.auto_samples_dir()
            a_dir.mkdir(parents=True, exist_ok=True)
            case_mod.save_real_case(
                _sample("real-a", _good_messages(), source="auto"), a_dir
            )
        with tenant_scope("tenant-b"):
            b_dir = case_mod.auto_samples_dir()
            b_dir.mkdir(parents=True, exist_ok=True)
            case_mod.save_real_case(
                _sample("real-b", _good_messages(), source="auto"), b_dir
            )

        assert a_dir != b_dir, "两个租户共用同一个目录"
        assert a_dir.name == "tenant-a"
        assert b_dir.name == "tenant-b"
        assert (a_dir / "real-a.json").exists()
        assert (b_dir / "real-b.json").exists()
    finally:
        get_settings.cache_clear()


def test_tenants_cannot_read_each_others_auto_samples(tmp_path, monkeypatch):
    """租户 B 跑评测时读不到租户 A 的对话。"""
    from apcore.tenancy import tenant_scope

    samples = tmp_path / "samples"
    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(samples))
    get_settings.cache_clear()
    try:
        with tenant_scope("tenant-a"):
            a_dir = case_mod.auto_samples_dir()
            a_dir.mkdir(parents=True, exist_ok=True)
            case_mod.save_real_case(
                _sample("real-a", _good_messages(), source="auto"), a_dir
            )
        with tenant_scope("tenant-b"):
            b_dir = case_mod.auto_samples_dir()
            b_dir.mkdir(parents=True, exist_ok=True)
            case_mod.save_real_case(
                _sample("real-b", _good_messages(), source="auto"), b_dir
            )

            b_ids = {c.case_id for c in case_mod.load_all_cases()}
            assert "real-b" in b_ids, "租户 B 读不到自己的样本"
            assert "real-a" not in b_ids, "租户 B 读到了租户 A 的对话"

        with tenant_scope("tenant-a"):
            a_ids = {c.case_id for c in case_mod.load_all_cases()}
            assert "real-a" in a_ids
            assert "real-b" not in a_ids, "租户 A 读到了租户 B 的对话"
    finally:
        get_settings.cache_clear()


def test_curated_samples_are_shared_across_tenants(tmp_path, monkeypatch):
    """人工入库的样本是项目资产，两个租户都读得到。"""
    from apcore.tenancy import tenant_scope

    samples = tmp_path / "samples"
    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(samples))
    get_settings.cache_clear()
    try:
        with tenant_scope("tenant-a"):
            real_dir = case_mod.real_samples_dir()
            real_dir.mkdir(parents=True, exist_ok=True)
            case_mod.save_real_case(
                _sample("real-shared", _good_messages(), source="real"), real_dir
            )
        with tenant_scope("tenant-b"):
            ids = {c.case_id for c in case_mod.load_all_cases()}
            assert "real-shared" in ids, "人工入库的样本另一个租户读不到"
    finally:
        get_settings.cache_clear()


def test_legacy_shared_auto_samples_are_migrated(tmp_path, monkeypatch):
    """旧版"不分租户"的自动样本要挪进默认租户目录，不能静默消失。"""
    from apcore.tenancy import tenant_scope

    samples = tmp_path / "samples"
    monkeypatch.setenv("AP_EVAL_SAMPLES_DIR", str(samples))
    get_settings.cache_clear()
    try:
        # 旧版布局：样本直接放在 auto/ 下
        legacy_dir = samples / "auto"
        legacy_dir.mkdir(parents=True)
        case_mod.save_real_case(
            _sample("real-legacy", _good_messages(), source="auto"), legacy_dir
        )

        with tenant_scope("default"):
            target = case_mod.auto_samples_dir()
            assert (target / "real-legacy.json").exists(), "旧样本没被挪过来"
            ids = {c.case_id for c in case_mod.load_all_cases()}
            assert "real-legacy" in ids, "旧样本静默消失了"
    finally:
        get_settings.cache_clear()
