"""可观测与熔断回归集。

守住三件事：
1. **钱花在哪看得见**——每次模型调用的用量按节点记下来，数字对得上；
2. **缓存读写分别计价**——命中缓存的部分按缓存价，写缓存的部分按写入价，
   没配写入价时按原价算（宁可高估，不要低估）；
3. **该停就停**——同一个工具连续失败、模型接口连续报错、压缩连续没收益，
   三种情况下都要停下来并说清楚为什么。
"""
from __future__ import annotations

import argparse

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool

from apcore import observability as obs
from apcore.checkpoint.store import CheckpointStore
from apcore.fake import ScriptedChatModel
from apcore.graph import make_nodes, run_task
from apcore.models import METER, get_spec
from apcore.settings import get_settings
from apcore.trace import TraceWriter

USAGE = {
    "input_tokens": 1000,
    "output_tokens": 200,
    "total_tokens": 1200,
    "input_token_details": {"cache_read": 300, "cache_creation": 100},
}


@pytest.fixture
def sandbox_home(tmp_path, monkeypatch):
    """把运行产物挪到临时目录，不碰真实项目状态。"""
    from apcore.memory import layers

    home = tmp_path / "home"
    monkeypatch.setenv("AP_HOME", str(home))
    get_settings.cache_clear()
    layers.bootstrap()
    yield tmp_path
    get_settings.cache_clear()


# ---------------------------------------------------------------- 记账口径


def test_cost_of_splits_cache_read_and_write():
    """一次调用的用量拆成：普通输入 / 缓存读 / 缓存写 / 输出。"""
    detail = obs.cost_of(
        "m27",
        {
            "input_tokens": 1000,
            "output_tokens": 100,
            "input_token_details": {"cache_read": 200, "cache_creation": 300},
        },
    )
    assert detail["calls"] == 1
    assert detail["input_tokens"] == 1000
    assert detail["output_tokens"] == 100
    assert detail["cache_read_tokens"] == 200
    assert detail["cache_write_tokens"] == 300


def test_cache_write_is_priced_at_write_price():
    """缓存写入按写入价计费（m27 写入价 = 输入价 2.1）。"""
    spec = get_spec("m27")
    detail = obs.cost_of(
        "m27",
        {
            "input_tokens": 1000,
            "output_tokens": 0,
            "input_token_details": {"cache_read": 0, "cache_creation": 1000},
        },
    )
    expected = 1000 * spec.price_cache_write / 1_000_000
    assert abs(detail["cost_cny"] - expected) < 1e-9


def test_cache_write_falls_back_to_input_price():
    """没配缓存写入价时按输入价算——宁可高估成本。"""

    class FakeSpec:
        price_in = 3.0
        price_out = 6.0
        price_cache_in = 0.3
        price_cache_write = 0.0  # 相当于"没配"

    import apcore.models as models_mod

    original = models_mod.get_spec
    models_mod.get_spec = lambda key: FakeSpec()  # noqa: SLF001
    try:
        detail = obs.cost_of(
            "whatever",
            {
                "input_tokens": 1000,
                "output_tokens": 0,
                "input_token_details": {"cache_read": 0, "cache_creation": 1000},
            },
        )
    finally:
        models_mod.get_spec = original  # noqa: SLF001
    assert abs(detail["cost_cny"] - 1000 * 3.0 / 1_000_000) < 1e-9


def test_unknown_model_still_counts_tokens():
    """模型没登记时也要能记账：token 照记，成本先记 0。"""
    detail = obs.cost_of("not-a-real-model", {"input_tokens": 10, "output_tokens": 2})
    assert detail["input_tokens"] == 10
    assert detail["output_tokens"] == 2
    assert detail["cost_cny"] == 0.0


def test_merge_nodes_accumulates():
    nodes = obs.merge_nodes(None, obs.NODE_AGENT, obs.cost_of("m27", USAGE))
    nodes = obs.merge_nodes(nodes, obs.NODE_AGENT, obs.cost_of("m27", USAGE))
    assert nodes[obs.NODE_AGENT]["calls"] == 2
    assert nodes[obs.NODE_AGENT]["input_tokens"] == 2000
    assert nodes[obs.NODE_AGENT]["cache_write_tokens"] == 200


def test_summarize_totals_across_nodes():
    nodes = obs.merge_nodes(None, obs.NODE_AGENT, obs.cost_of("m27", USAGE))
    nodes = obs.merge_nodes(nodes, obs.NODE_TOOLS, obs.node_patch("", None, estimated=500))
    summary = obs.summarize(nodes)
    assert summary["total"]["calls"] == 1
    assert summary["total"]["input_tokens"] == 1000
    assert summary["total"]["estimated_tokens"] == 500
    assert summary["nodes"][obs.NODE_TOOLS]["estimated_tokens"] == 500


def test_meter_snapshot_has_by_node():
    METER.record_node(obs.NODE_AGENT, obs.cost_of("m27", USAGE))
    snapshot = METER.snapshot()
    assert "by_node" in snapshot
    assert snapshot["by_node"][obs.NODE_AGENT]["input_tokens"] >= 1000


# ---------------------------------------------------------------- 图里的记账


def _factory(script):
    model = ScriptedChatModel(model_key="fake", script=script)

    def factory(key: str, with_tools: bool):
        return model

    return factory


def test_run_records_usage_per_node(sandbox_home, tmp_path):
    """跑一轮任务，账按节点记下来并随 checkpoint 落盘。"""
    script = [
        AIMessage(
            content="读一下说明。",
            tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": "o1"}],
            usage_metadata=USAGE,
        ),
        AIMessage(content="读完了。", usage_metadata=USAGE),
    ]
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    try:
        state = run_task(
            "读一下说明",
            thread_id="obs-node",
            model_factory=_factory(script),
            checkpointer=store.saver,
            snapshot=False,
        )
    finally:
        store.close()

    nodes = state.get("node_usage") or {}
    assert obs.NODE_AGENT in nodes, nodes
    assert obs.NODE_TOOLS in nodes, nodes
    agent = nodes[obs.NODE_AGENT]
    assert agent["input_tokens"] == 2000
    assert agent["output_tokens"] == 400
    assert agent["cache_read_tokens"] == 600
    assert agent["cache_write_tokens"] == 200


# ---------------------------------------------------------------- 熔断


def test_tool_failure_breaker_stops_repeated_calls(sandbox_home, tmp_path):
    """同一个工具连续失败后，不再重复调它，模型能看到原因。"""

    @tool
    def read_file(path: str = "", max_chars: int = 0) -> str:
        """自检用：总是失败。"""
        raise RuntimeError("故意失败")

    script = [
        AIMessage(
            content="再读一次。",
            tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": "f1"}],
        ),
        AIMessage(
            content="再读一次。",
            tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": "f2"}],
        ),
        AIMessage(
            content="再读一次。",
            tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": "f3"}],
        ),
        AIMessage(content="读不到就先这样。"),
    ]
    store = CheckpointStore(tmp_path / "cp.db", "sqlite")
    try:
        state = run_task(
            "读一下说明",
            thread_id="obs-tool-breaker",
            model_factory=_factory(script),
            checkpointer=store.saver,
            snapshot=False,
            extra_tools=[read_file],
        )
    finally:
        store.close()

    failures = state.get("tool_failures") or {}
    assert int(failures.get("read_file", 0)) >= 2, failures
    texts = [
        m.content for m in state["messages"] if isinstance(m, ToolMessage)
    ]
    assert any("已连续失败" in t for t in texts), texts


def test_tool_failure_counter_resets_on_success():
    """成功一次就清零——不是"一生失败"。"""
    failures = obs.bump_tool_failure({}, "read_file", True)
    failures = obs.bump_tool_failure(failures, "read_file", True)
    assert obs.tool_is_tripped(failures, "read_file", 2)
    failures = obs.bump_tool_failure(failures, "read_file", False)
    assert not obs.tool_is_tripped(failures, "read_file", 2)


def test_model_error_breaker_stops_after_threshold(sandbox_home):
    """模型接口连续报错到阈值就熔断，并且说清楚为什么停。"""

    class BrokenModel(ScriptedChatModel):
        def _generate(self, *args, **kwargs):
            raise RuntimeError("接口报错")

    broken = BrokenModel(model_key="fake", script=[AIMessage(content="")])

    def factory(key: str, with_tools: bool):
        return broken

    nodes = make_nodes(TraceWriter("obs-model-breaker"), None, factory, None, True, "obs")
    state: dict = {"messages": [HumanMessage(content="跑一下")]}
    outs = []
    for _ in range(3):
        out = nodes["agent"](state)
        outs.append(out)
        state = {
            "messages": state["messages"] + out["messages"],
            "model_errors": out.get("model_errors", 0),
        }

    assert outs[0]["model_errors"] == 1
    assert outs[1]["model_errors"] == 2
    assert outs[2]["model_errors"] == 3
    assert "已熔断" in outs[2]["messages"][0].content


def test_a_model_error_does_not_trigger_a_second_model_call(sandbox_home):
    """模型接口报错后不要再调模型（自检那一次也不能调）。

    实测踩过的坑：接口报 429 之后，图还是又去调了一次模型做自检——
    接口都挂了，再调一次只是白花钱、多等一轮。
    """

    calls: list = []

    class BrokenModel(ScriptedChatModel):
        def _generate(self, *args, **kwargs):
            calls.append(1)
            raise RuntimeError("接口报错")

    broken = BrokenModel(model_key="fake", script=[AIMessage(content="")])

    def factory(key: str, with_tools: bool):
        return broken

    nodes = make_nodes(TraceWriter("obs-model-err-once"), None, factory, None, True, "obs")
    out = nodes["agent"]({"messages": [HumanMessage(content="跑一下")]})
    state = {
        "messages": out["messages"],
        "model_stopped": out.get("model_stopped", False),
        "turn_total_rounds": 5,
    }
    assert out.get("model_stopped") is True
    assert nodes["after_agent"](state) == "__end__", "接口报错了还去自检，多花一次钱"
    assert len(calls) == 1


def test_compress_breaker_skips_compression(sandbox_home):
    """压缩连续没收益后跳过压缩——不白花 token。"""
    script = [AIMessage(content="好。")]
    nodes = make_nodes(TraceWriter("obs-compress-breaker"), None, _factory(script), None, True, "obs")
    out = nodes["compress"](
        {"messages": [HumanMessage(content="很短的一段")], "compress_misses": 99}
    )
    assert "digest" not in out, out


def test_short_history_is_not_counted_as_compress_miss(sandbox_home):
    """历史还短、没什么可压的，不算一次"没收益"。"""
    script = [AIMessage(content="好。")]
    nodes = make_nodes(TraceWriter("obs-compress-none"), None, _factory(script), None, True, "obs")
    out = nodes["compress"]({"messages": [HumanMessage(content="很短的一段")]})
    assert int(out.get("compress_misses", 0)) == 0, out


# ---------------------------------------------------------------- 自检隔离


def test_doctor_observability_does_not_touch_real_home():
    """可观测自检不许污染真实 .agent/：校准系数、trace、状态库都不许动。

    踩过的坑：自检用假模型跑，假用量被喂进校准器，把预算闸门的斜率带歪，
    真实任务的载荷因此没被拦住。
    """
    from apcore.cli import _doctor_observability

    home = get_settings().agent_home
    cal_path = home / "state" / "token_calibration.json"
    before = cal_path.read_bytes() if cal_path.exists() else None
    trace_dir = home / "trace"
    before_files = set(trace_dir.glob("*")) if trace_dir.exists() else set()

    assert _doctor_observability(True) is True

    after = cal_path.read_bytes() if cal_path.exists() else None
    assert after == before, "自检改了真实校准系数"
    after_files = set(trace_dir.glob("*")) if trace_dir.exists() else set()
    assert after_files == before_files, "自检往真实 trace 里写了东西"


# ---------------------------------------------------------------- 命令行


def test_usage_command_prints_node_table(sandbox_home, capsys):
    from apcore.cli import cmd_usage

    METER.record_node(obs.NODE_AGENT, obs.cost_of("m27", USAGE))
    assert cmd_usage(argparse.Namespace(thread="")) == 0
    out = capsys.readouterr().out
    assert "按节点用量" in out
    assert "agent" in out


def test_usage_command_reads_thread_ledger(sandbox_home, tmp_path, capsys):
    """带 --thread 时读那一轮任务随 checkpoint 落盘的账。"""
    from apcore.cli import cmd_usage

    script = [
        AIMessage(
            content="读一下说明。",
            tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": "o1"}],
            usage_metadata=USAGE,
        ),
        AIMessage(content="读完了。", usage_metadata=USAGE),
    ]
    # 用默认状态库跑（AP_HOME 已指向临时目录），命令行才能在同一处找到这笔账
    run_task(
        "读一下说明",
        thread_id="obs-usage-cli",
        model_factory=_factory(script),
        snapshot=False,
    )

    assert cmd_usage(argparse.Namespace(thread="obs-usage-cli")) == 0
    out = capsys.readouterr().out
    assert "按节点用量" in out
    assert "agent" in out