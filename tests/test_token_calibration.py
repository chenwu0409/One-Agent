"""token 估算校准的回归集。

要守住的：
1. 没样本时等于不校准（斜率 1.0、固定开销 0）
2. 真实用量进来后，"固定开销 + 斜率 × 估算"要拟合得出来
3. 太小、太离谱的样本不采纳
4. 校准只影响"估算值"，绝不影响内容（压缩红线不受影响）
5. 落盘能读回来，且换个 AP_HOME 不会串味
"""
from __future__ import annotations

import pytest
from langchain_core.messages import HumanMessage

from apcore.memory import assemble
from apcore.memory import calibration


@pytest.fixture(autouse=True)
def _clean_calibration(tmp_path, monkeypatch):
    """每个用例都用独立的 AP_HOME，且清掉进程内缓存。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    calibration.reset()
    yield
    calibration.reset()
    get_settings.cache_clear()


# ---------------------------------------------------------------- 拟合


def test_defaults_mean_no_calibration():
    """没有样本时等于不校准。"""
    cal = calibration.Calibration()
    assert cal.slope == 1.0
    assert cal.offset == 0.0
    assert calibration.slope() == 1.0
    assert calibration.offset() == 0.0


def test_fits_offset_and_slope():
    """真实 = 固定开销 + 斜率 × 估算，两个参数都要拟合出来。"""
    cal = calibration.Calibration()
    cal.observe(actual=1200, estimated=1000)
    cal.observe(actual=2200, estimated=2000)
    assert cal.slope == pytest.approx(1.0, abs=1e-6)
    assert cal.offset == pytest.approx(200.0, abs=1e-6)


def test_fits_a_different_slope():
    """斜率不是 1 的时候也要拟合对（实测我们整体高估约 2 倍）。"""
    cal = calibration.Calibration()
    cal.observe(actual=700, estimated=1400)
    cal.observe(actual=1200, estimated=2400)
    assert cal.slope == pytest.approx(0.5, abs=1e-6)
    assert cal.offset == pytest.approx(0.0, abs=1e-6)


def test_single_sample_falls_back_to_ratio():
    """只有一条样本时拟合不出固定开销，退回按比例估。"""
    cal = calibration.Calibration()
    cal.observe(actual=1000, estimated=2000)
    assert cal.slope == pytest.approx(0.5, abs=1e-6)
    assert cal.offset == 0.0


def test_tiny_samples_are_ignored():
    """几十个 token 的样本误差占比太大，不学。"""
    cal = calibration.Calibration()
    assert cal.observe(actual=100, estimated=50) is False
    assert cal.samples == 0
    assert cal.slope == 1.0


def test_zero_actual_is_ignored():
    """模型没报用量时不更新。"""
    cal = calibration.Calibration()
    assert cal.observe(actual=0, estimated=1000) is False
    assert cal.samples == 0


def test_parameters_are_clamped():
    """离谱值不能把预算闸门带歪。"""
    cal = calibration.Calibration()
    cal.observe(actual=1_000_000, estimated=1000)
    cal.observe(actual=1_000_000, estimated=2000)
    assert cal.slope <= calibration.MAX_SLOPE
    assert cal.offset <= calibration.MAX_OFFSET

    low = calibration.Calibration()
    low.observe(actual=1000, estimated=1_000_000)
    low.observe(actual=1000, estimated=2_000_000)
    assert low.slope >= calibration.MIN_SLOPE


# ---------------------------------------------------------------- 落盘


def test_state_persists_and_reloads():
    """校准要能落盘再读回来（跨进程继续学）。"""
    assert calibration.observe(actual=1200, estimated=1000, model="m27") is True
    assert calibration.observe(actual=2200, estimated=2000, model="m27") is True
    path = calibration.state_path()
    assert path.exists(), "校准文件没有写出来"

    calibration.reset()
    assert calibration.slope("m27") == pytest.approx(1.0, abs=1e-6)
    assert calibration.offset("m27") == pytest.approx(200.0, abs=1e-6)


def test_state_is_scoped_to_agent_home(tmp_path, monkeypatch):
    """换个 AP_HOME 就是另一份数据，不串味。"""
    calibration.observe(actual=1200, estimated=1000, model="m27")
    assert calibration.state_path().parent.parent == tmp_path / "home"

    monkeypatch.setenv("AP_HOME", str(tmp_path / "other"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    calibration.reset()
    assert calibration.slope("m27") == 1.0


def test_unknown_model_falls_back_to_average():
    """没学过的模型用加权平均，不至于完全没数。"""
    calibration.observe(actual=700, estimated=1400, model="a")
    calibration.observe(actual=1400, estimated=1400, model="b")
    slope = calibration.slope("never-seen")
    assert 0.2 <= slope <= 3.0


# ---------------------------------------------------------------- 对估算的影响


def test_estimate_tokens_scales_with_slope():
    """校准后，单段文本的估算要跟着斜率走。"""
    text = "这是一段用来估算的中文文本，长度足够。" * 10
    raw = assemble.raw_estimate_tokens(text)
    assert assemble.estimate_tokens(text) == raw  # 没校准时一样

    calibration.observe(actual=raw, estimated=raw * 2, model="m27")
    calibration.reset()
    assert assemble.estimate_tokens(text) == pytest.approx(raw * 0.5, rel=0.02)


def test_payload_estimate_includes_fixed_overhead():
    """载荷级估算要算上接口的固定开销（这是每次请求都要付的）。"""
    msgs = [HumanMessage(content="hello")]
    _body, report = assemble.build_payload(msgs)
    assert report.raw_total_tokens > 0

    calibration.observe(actual=1200, estimated=1000, model="m27")
    calibration.observe(actual=2200, estimated=2000, model="m27")
    calibration.reset()
    _body2, report2 = assemble.build_payload(msgs)
    # 斜率 1.0 + 固定开销 200 → 比未校准值多 200
    assert report2.total_tokens == pytest.approx(report.raw_total_tokens + 200, abs=2)


def test_calibration_does_not_touch_content():
    """校准只改数字，不改内容——这是压缩红线的底线。"""
    msgs = [HumanMessage(content="不得修改 src/service/legacy_gate.py")]
    before = [m.content for m in msgs]
    calibration.observe(actual=1200, estimated=1000, model="m27")
    calibration.observe(actual=2200, estimated=2000, model="m27")
    calibration.reset()
    assert [m.content for m in msgs] == before


def test_report_carries_raw_estimate():
    """载荷报告要同时带校准值和未校准值（校准时用后者当分母）。"""
    _body, report = assemble.build_payload([HumanMessage(content="hello world")])
    assert report.raw_total_tokens > 0
    assert report.total_tokens > 0


# ---------------------------------------------------------------- 主图接线


def test_graph_node_records_real_usage():
    """模型调用回来后，主图要把真实用量喂给校准器。"""
    from langchain_core.messages import AIMessage

    from apcore.modelcall import calibrate_tokens as _calibrate_tokens

    class _Trace:
        def __init__(self) -> None:
            self.events: list[tuple[str, dict]] = []

        def write(self, name: str, **payload) -> None:
            self.events.append((name, payload))

    ai = AIMessage(
        content="好",
        usage_metadata={"input_tokens": 1200, "output_tokens": 10, "total_tokens": 1210},
    )
    sent = [HumanMessage(content="一段足够长的中文内容，用来让样本超过最小值门槛。" * 20)]
    trace = _Trace()

    _calibrate_tokens("m27", ai, sent, trace)

    assert calibration.load().models["m27"].samples == 1
    names = [name for name, _ in trace.events]
    assert "token_calibration" in names


def test_offline_fake_usage_is_not_learned():
    """离线假模型的用量是写死的假数字，不许参与校准。

    这是踩过的坑：自检跑假模型时把用量喂给了校准器，
    斜率被一路带歪（估得越来越不准，该拦的不拦）。
    """
    from langchain_core.messages import AIMessage

    from apcore.fake import ScriptedChatModel
    from apcore.modelcall import calibrate_tokens as _calibrate_tokens

    class _Trace:
        def __init__(self) -> None:
            self.events: list[tuple[str, dict]] = []

        def write(self, name: str, **payload) -> None:
            self.events.append((name, payload))

    script = [
        AIMessage(
            content="好",
            usage_metadata={"input_tokens": 1200, "output_tokens": 10, "total_tokens": 1210},
        )
    ]
    model = ScriptedChatModel(model_key="fake", script=script)
    ai = model.invoke([HumanMessage(content="跑一下")])
    sent = [HumanMessage(content="一段足够长的中文内容，用来让样本超过最小值门槛。" * 20)]
    trace = _Trace()

    _calibrate_tokens("m27", ai, sent, trace)

    assert calibration.load().models.get("m27") is None, "假用量被拿去校准了"
    assert calibration.slope() == 1.0
    names = [name for name, _ in trace.events]
    assert "token_calibration" not in names
    assert "token_calibration_skipped" in names


def test_offline_flag_does_not_block_real_usage():
    """真实模型没有离线标记，它的用量照常参与校准。"""
    from langchain_core.messages import AIMessage

    from apcore.modelcall import calibrate_tokens as _calibrate_tokens

    class _Trace:
        def write(self, name: str, **payload) -> None:  # noqa: D102
            pass

    ai = AIMessage(
        content="好",
        usage_metadata={"input_tokens": 1200, "output_tokens": 10, "total_tokens": 1210},
    )
    sent = [HumanMessage(content="一段足够长的中文内容，用来让样本超过最小值门槛。" * 20)]
    _calibrate_tokens("m27", ai, sent, _Trace())
    assert calibration.load().models["m27"].samples == 1


def test_graph_node_ignores_missing_usage():
    """模型没报用量时不能崩，也不能瞎学。"""
    from langchain_core.messages import AIMessage

    from apcore.modelcall import calibrate_tokens as _calibrate_tokens

    class _Trace:
        def write(self, name: str, **payload) -> None:  # noqa: D102
            pass

    ai = AIMessage(content="好")
    sent = [HumanMessage(content="一段足够长的中文内容，用来让样本超过最小值门槛。" * 20)]
    _calibrate_tokens("m27", ai, sent, _Trace())
    assert calibration.load().models.get("m27") is None


# ---------------------------------------------------------------- 工具签名


def test_tool_schema_cost_is_counted():
    """工具签名要跟着请求一起发、一起计费，必须算进载荷估算。

    实测 6 个工具约 730 token；漏算会把一次调用的真实成本低估一半，
    预算闸门就形同虚设。
    """
    from apcore.tools import all_tools, token_cost

    tokens, raw_tokens = token_cost(all_tools())
    assert tokens > 0
    assert raw_tokens > 0


def test_payload_report_includes_tool_cost():
    """载荷报告里要能看到工具签名的成本，并计入总量。"""
    from apcore.tools import all_tools, token_cost

    tokens, _raw = token_cost(all_tools())
    _body, report = assemble.build_payload(
        [HumanMessage(content="hello")], tools_tokens=tokens
    )
    assert report.tools_tokens == tokens
    _body2, without = assemble.build_payload([HumanMessage(content="hello")])
    assert report.total_tokens == without.total_tokens + tokens


def test_calibration_sample_includes_tool_schema():
    """校准的分母要算上工具签名，否则拟合会被带偏。"""
    from langchain_core.messages import AIMessage

    from apcore.modelcall import calibrate_tokens as _calibrate_tokens
    from apcore.tools import all_tools, token_cost

    class _Trace:
        def write(self, name: str, **payload) -> None:  # noqa: D102
            pass

    _t, raw_tools = token_cost(all_tools())
    sent = [HumanMessage(content="一段足够长的中文内容，用来让样本超过最小值门槛。" * 20)]
    ai = AIMessage(
        content="好",
        usage_metadata={"input_tokens": 9000, "output_tokens": 5, "total_tokens": 9005},
    )
    _calibrate_tokens("m27", ai, sent, _Trace(), extra_raw=raw_tools)
    cal = calibration.load().models["m27"]
    assert cal.last_estimated == assemble.raw_estimate_messages(sent) + raw_tools


def test_tool_cost_is_zero_without_tools():
    """不绑工具时没有签名成本。"""
    from apcore.tools import token_cost

    assert token_cost([]) == (0, 0)
