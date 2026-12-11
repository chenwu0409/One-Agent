"""评测周期（随使用自迭代）的回归。

这条能力要证明三件业务事：
1. **算得出**：样本库里够格的真实样本有多少条、又新攒了多少条，说得清；
2. **说得清**：到点没到点，给的是一句业务话，不是内部代号；
3. **记得住**：跑完一轮，"上次跑到哪儿"记下来了，下一轮才知道新攒了多少。
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from apcore.eval import cycle as cycle_mod


def _policy(trigger: int = 10, days: int = 14) -> cycle_mod.CyclePolicy:
    return cycle_mod.CyclePolicy(trigger_new_samples=trigger, interval_days=days)


def _ago(days: float) -> str:
    """"上次跑过"的时间点。

    这里用**相对现在**的时间，不用写死的日期：
    写死的日期会随着日历往前走而慢慢变成"隔得太久"，把"还没到周期"的用例
    变成永远失败——那不是业务变了，是测试自己过期了。
    """
    moment = datetime.now(timezone.utc) - timedelta(days=days)
    return moment.isoformat(timespec="seconds")


def test_阈值来自配置不写死() -> None:
    cfg = {"auto_eval": {"trigger_new_samples": 3, "interval_days": 5}}
    policy = cycle_mod.CyclePolicy.from_config(cfg)
    assert policy.trigger_new_samples == 3
    assert policy.interval_days == 5


def test_配置缺字段时用默认值() -> None:
    policy = cycle_mod.CyclePolicy.from_config({})
    assert policy.trigger_new_samples == 10
    assert policy.interval_days == 14


def test_配置写坏时不崩() -> None:
    policy = cycle_mod.CyclePolicy.from_config(
        {"auto_eval": {"trigger_new_samples": "不是数字", "interval_days": None}}
    )
    assert policy.trigger_new_samples == 10
    assert policy.interval_days == 14


def test_一条真实样本都没有时不该跑() -> None:
    decision = cycle_mod.decide(_policy(), cycle_mod.CycleState(), samples=(11, 0))
    assert decision.due is False
    assert decision.reasons


def test_没跑过且攒够了就该跑第一次() -> None:
    decision = cycle_mod.decide(_policy(), cycle_mod.CycleState(), samples=(11, 10))
    assert decision.due is True
    assert "还没跑过" in decision.summary


def test_没跑过但真实样本还不够就先攒着() -> None:
    decision = cycle_mod.decide(_policy(), cycle_mod.CycleState(), samples=(11, 2))
    assert decision.due is False
    assert "还不该跑" in decision.summary


def test_攒够够格真实样本就该跑() -> None:
    decision = cycle_mod.decide(_policy(), cycle_mod.CycleState(), samples=(11, 10))
    assert decision.due is True
    assert decision.new_samples == 10


def test_没攒够就不该跑() -> None:
    # 已经跑过一轮：这时才轮到"攒够没有"说话
    state = cycle_mod.CycleState(
        last_run_at=_ago(1),
        last_sample_count=11,
        last_real_count=9,
    )
    decision = cycle_mod.decide(_policy(), state, samples=(11, 9))
    assert decision.due is False
    assert "还不该跑" in decision.summary


def test_刚跑完又没新攒就不该跑() -> None:
    state = cycle_mod.CycleState(
        last_run_at=_ago(1),
        last_sample_count=11,
        last_real_count=10,
    )
    decision = cycle_mod.decide(_policy(), state, samples=(11, 10))
    assert decision.due is False


def test_又攒够一条就该再跑() -> None:
    state = cycle_mod.CycleState(
        last_run_at=_ago(1),
        last_sample_count=11,
        last_real_count=10,
    )
    decision = cycle_mod.decide(_policy(), state, samples=(11, 20))
    assert decision.due is True
    assert decision.new_samples == 10


def test_隔太久没跑也该跑() -> None:
    state = cycle_mod.CycleState(
        last_run_at=_ago(10),
        last_sample_count=11,
        last_real_count=10,
    )
    decision = cycle_mod.decide(_policy(days=1), state, samples=(11, 10))
    assert decision.due is True
    assert decision.days_since_last is not None


def test_状态能存能读(tmp_path: Path) -> None:
    path = tmp_path / "eval_cycle.json"
    state = cycle_mod.CycleState(
        last_run_at="2026-11-27T10:00:00+00:00",
        last_sample_count=11,
        last_real_count=3,
        last_passed=False,
    )
    cycle_mod.save_state(state, path)
    back = cycle_mod.load_state(path)
    assert back.last_run_at == state.last_run_at
    assert back.last_real_count == 3
    assert back.last_passed is False


def test_状态文件读不出来时当没跑过(tmp_path: Path) -> None:
    path = tmp_path / "eval_cycle.json"
    path.write_text("这不是 JSON", encoding="utf-8")
    state = cycle_mod.load_state(path)
    assert state.ever_ran is False


def test_状态文件不存在时当没跑过(tmp_path: Path) -> None:
    state = cycle_mod.load_state(tmp_path / "没有这个文件.json")
    assert state.ever_ran is False


def test_跑完一轮记下进度() -> None:
    marked = cycle_mod.mark_run(
        cycle_mod.CycleState(), passed=True, samples=(12, 4)
    )
    assert marked.ever_ran is True
    assert marked.last_sample_count == 12
    assert marked.last_real_count == 4
    assert marked.last_passed is True


def test_状态文件落在租户目录下不混租户(tmp_path: Path) -> None:
    """状态按租户存：不同租户"攒了多少条"各算各的。"""
    from apcore.settings import get_settings

    path = cycle_mod.state_path()
    assert "state" in path.parts
    assert path.name == "eval_cycle.json"
    # 落在租户家目录底下，而不是项目根
    assert get_settings().tenant_home in path.parents


def test_够格真实样本只数够格的(tmp_path: Path, monkeypatch) -> None:
    """不够格的样本不计数——拿它们凑"新攒了多少"是自欺欺人。"""
    from apcore.eval import cases as case_mod

    def _msgs(n: int) -> list:
        from langchain_core.messages import AIMessage, HumanMessage

        out = []
        for i in range(n):
            out.append(
                HumanMessage(
                    content=f"帮我看 src/apcore/graph.py:{i + 10} 的装配逻辑有没有漏"
                )
            )
            out.append(AIMessage(content=f"src/apcore/graph.py:{i + 10} 我看过了"))
        return out

    class _Case:
        def __init__(self, source: str, n: int) -> None:
            self.source = source
            self.messages = _msgs(n)
            self.status = ""

    monkeypatch.setattr(
        case_mod,
        "synthetic_cases",
        lambda: [_Case("synthetic", 4)],
    )
    monkeypatch.setattr(
        case_mod,
        "load_all_cases",
        lambda: [
            _Case("real", 4),
            _Case("auto", 4),
            _Case("auto", 1),  # 消息不足 8 条，不够格
        ],
    )
    total, real = cycle_mod.count_samples()
    # 合成 1 条 + 够格真实 2 条；不够格的那条不计
    assert total == 3
    assert real == 2
