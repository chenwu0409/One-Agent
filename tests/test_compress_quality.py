"""压缩质量判定回归集。

守住一件事：**压缩的收益不能只看省了多少 token，还要看省得对不对**。

- 红线级（指针被改写、宪法被改写、用户约束丢失）→ 这次压缩有害，不采用；
- 一般级（结构缺项、摘要过短）→ 仍然采用，但收益打折；
- 量乘以质系数，才是这次压缩的真收益。
"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from apcore.memory import compress as comp
from apcore.memory import quality as quality_mod

CONSTITUTION = """# 宪法

- C1 一切改动必须先问人。
- C2 证据指针不得改写。
"""

GOOD_DIGEST = """## 阶段摘要卡 · 阶段一
- 覆盖消息数：12（其中工具返回 3 条）
- 原文分片：20260101-abc12345#12
- 本阶段用户诉求：
  - 梳理依赖关系
- 用户明确约束（必须遵守，不得省略）：
  - 不得改动 L0 宪法
- 证据指针（禁止改写，需要细节按此取回）：
  - `src/apcore/graph.py:42`
  - `abc1234`
- 已做决策与理由：见 decisions.md（本卡不重复）
- 已证伪路径：见 refuted.md（本卡不重复）
- 未完成与下一步：见 progress.md
- 约束：见 constitution.md，本卡不得改写任何 C 编号条款

> 本卡由压缩器生成，属于 L2 视图；原文已在 L3 归档，不做二次摘要。
"""


def _assess(digest: str, **kwargs):
    return quality_mod.assess(digest, **kwargs)


# ---------------------------------------------------------------- 判定本身


def test_good_digest_is_accepted():
    result = _assess(
        GOOD_DIGEST,
        original_text="见 src/apcore/graph.py:42 与 abc1234 的内容",
        constitution_text=CONSTITUTION,
    )
    assert result.verdict == quality_mod.VERDICT_OK
    assert result.factor == quality_mod.FACTOR_OK
    assert not result.rejected
    assert not result.problems


def test_tampered_pointer_is_red_line():
    """证据指针被改写 → 红线级，收益按 0 计。"""
    bad = GOOD_DIGEST.replace("src/apcore/graph.py:42", "src/apcore/graph.py:43")
    result = _assess(bad, original_text="见 src/apcore/graph.py:42 的内容")
    assert result.rejected
    assert result.factor == quality_mod.FACTOR_REJECTED
    assert any("证据指针" in p for p in result.red_lines)


def test_truncated_pointer_is_red_line():
    """指针被截断（少一截路径）比没有指针更危险。"""
    bad = GOOD_DIGEST.replace("src/apcore/graph.py:42", "apcore/graph.py:42")
    result = _assess(bad, original_text="见 src/apcore/graph.py:42 的内容")
    assert result.rejected
    assert any("截断" in p for p in result.red_lines)


def test_rewritten_constitution_clause_is_red_line():
    """宪法条款被改写 → 红线级。"""
    bad = GOOD_DIGEST.replace(
        "- 约束：见 constitution.md，本卡不得改写任何 C 编号条款",
        "- C1 一切改动可以自行决定。",
    )
    result = _assess(bad, constitution_text=CONSTITUTION)
    assert result.rejected
    assert any("宪法条款" in p for p in result.red_lines)


def test_lost_user_constraint_is_red_line():
    """用户明确约束丢失 → 红线级（它最容易被模型违反）。"""
    result = _assess(GOOD_DIGEST, constraints=["必须先跑自检再提交"])
    assert result.rejected
    assert result.factor == quality_mod.FACTOR_REJECTED
    assert any("用户明确约束" in p for p in result.red_lines)


def test_kept_user_constraint_passes():
    """约束还在摘要卡里 → 不算红线。"""
    result = _assess(GOOD_DIGEST, constraints=["不得改动 L0 宪法"])
    assert not result.rejected
    assert result.factor == quality_mod.FACTOR_OK


def test_structural_gaps_are_only_degraded():
    """结构缺项、摘要过短 → 一般级：还能用，但收益打折。"""
    thin = "## 阶段摘要卡\n- 覆盖消息数：1\n"
    result = _assess(thin)
    assert result.verdict == quality_mod.VERDICT_DEGRADED
    assert result.factor == quality_mod.FACTOR_DEGRADED
    assert not result.rejected
    assert result.problems


def test_verify_digest_shares_the_same_ruler():
    """旧接口与质量判定是同一把尺子。"""
    ok, problems = comp.verify_digest(GOOD_DIGEST, constitution_text=CONSTITUTION)
    assert ok and not problems

    bad = GOOD_DIGEST.replace("src/apcore/graph.py:42", "src/apcore/graph.py:43")
    ok2, problems2 = comp.verify_digest(bad, original_text="见 src/apcore/graph.py:42")
    assert not ok2
    assert problems2


# ---------------------------------------------------------------- 图里的用法


@pytest.fixture
def sandbox_home(tmp_path, monkeypatch):
    from apcore.memory import layers

    home = tmp_path / "home"
    monkeypatch.setenv("AP_HOME", str(home))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    layers.bootstrap()
    yield tmp_path
    get_settings.cache_clear()


def _patched_compress(monkeypatch, digest: str, gain: int = 50000):
    """把压缩器换成一个"坏摘要卡"，用来验证图里的处置。"""

    def fake_compress(
        messages,
        *,
        profile=None,
        stage="",
        force_level=None,
        archive_home=None,
        keep_tokens=None,
        summary_text="",
        start=None,
    ):
        return comp.CompressionResult(
            level="L3",
            before_tokens=gain + 1000,
            after_tokens=1000,
            mask_before=max(1, len(messages) // 2),
            digest=digest,
            archive_path="fake#1",
            kept=list(messages),
        )

    monkeypatch.setattr(comp, "compress", fake_compress)


def test_graph_rejects_bad_compression(sandbox_home, monkeypatch):
    """红线级质量问题的压缩：不用、收益记 0、计数 +1。"""
    from apcore.graph import make_nodes
    from apcore.fake import ScriptedChatModel
    from apcore.trace import TraceWriter

    bad = GOOD_DIGEST.replace("src/apcore/graph.py:42", "src/apcore/graph.py:99")
    _patched_compress(monkeypatch, bad)

    model = ScriptedChatModel(model_key="fake", script=[AIMessage(content="好。")])

    def factory(key: str, with_tools: bool):
        return model

    nodes = make_nodes(TraceWriter("quality"), None, factory, None, True, "quality")
    out = nodes["compress"](
        {
            "messages": [
                HumanMessage(content="先做一件事，不得改动 L0 宪法。"),
                HumanMessage(content="做完了。"),
            ],
        }
    )
    assert "digest" not in out, "红线级压缩不该被采用"
    assert "mask_before" not in out, "红线级压缩不该截断历史"
    assert out.get("compress_quality_misses") == 1
    assert out.get("compress_misses") == 1

    stat = (out.get("node_usage") or {}).get("compress") or {}
    assert stat.get("quality") == quality_mod.VERDICT_REJECTED
    assert stat.get("quality_factor") == quality_mod.FACTOR_REJECTED


def test_graph_adopts_degraded_compression_with_discount(sandbox_home, monkeypatch):
    """一般级质量问题：仍然采用，但收益按系数打折。"""
    from apcore.graph import make_nodes
    from apcore.fake import ScriptedChatModel
    from apcore.trace import TraceWriter

    thin = "## 阶段摘要卡\n- 覆盖消息数：1\n"
    _patched_compress(monkeypatch, thin, gain=50000)

    model = ScriptedChatModel(model_key="fake", script=[AIMessage(content="好。")])

    def factory(key: str, with_tools: bool):
        return model

    nodes = make_nodes(TraceWriter("quality2"), None, factory, None, True, "quality2")
    out = nodes["compress"](
        {"messages": [HumanMessage(content="做一件事。"), HumanMessage(content="做完了。")]}
    )
    assert "digest" in out, "一般级问题不该把压缩整个否掉"
    stat = (out.get("node_usage") or {}).get("compress") or {}
    assert stat.get("quality") == quality_mod.VERDICT_DEGRADED
    assert stat.get("quality_factor") == quality_mod.FACTOR_DEGRADED
    # 收益按系数打折：省下的量 × 0.5
    assert stat.get("effective_gain") == int(stat.get("gain") * 0.5)


def test_graph_treats_discounted_small_gain_as_no_benefit(sandbox_home, monkeypatch):
    """打折后收益不够门槛 → 记一次没收益，不采用。"""
    from apcore.graph import make_nodes
    from apcore.fake import ScriptedChatModel
    from apcore.trace import TraceWriter

    thin = "## 阶段摘要卡\n- 覆盖消息数：1\n"
    # 门槛默认 20000 token：省 1000 token 打五折也不够
    _patched_compress(monkeypatch, thin, gain=1000)

    model = ScriptedChatModel(model_key="fake", script=[AIMessage(content="好。")])

    def factory(key: str, with_tools: bool):
        return model

    nodes = make_nodes(TraceWriter("quality3"), None, factory, None, True, "quality3")
    out = nodes["compress"](
        {"messages": [HumanMessage(content="做一件事。"), HumanMessage(content="做完了。")]}
    )
    assert "digest" not in out
    assert out.get("compress_misses") == 1
    assert out.get("compress_quality_misses") == 0
