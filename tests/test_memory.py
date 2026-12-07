"""最小回归集：保护四层记忆与压缩阶梯的关键不变量。"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.usefixtures("initialized_memory")

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from apcore.memory import compress as comp
from apcore.memory import layers
from apcore.memory.assemble import build_payload, estimate_messages, estimate_tokens


def _history(rounds: int = 30, body: str = "x = 1\n" * 200):
    msgs = [HumanMessage(content="任务：检查一次压缩是否丢约束。")]
    for i in range(rounds):
        cid = f"c{i}"
        msgs.append(
            AIMessage(
                content="读文件",
                tool_calls=[{"name": "read_file", "args": {"path": "a.py"}, "id": cid}],
            )
        )
        msgs.append(ToolMessage(content=body, tool_call_id=cid, name="read_file"))
    return msgs


def test_bootstrap_creates_all_layers(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    layers.bootstrap(force=True)
    for name in ["constitution.md", "goal.md", "decisions.md", "refuted.md", "progress.md"]:
        assert (tmp_path / name).exists()


def test_constitution_always_injected():
    msgs = _history(rounds=5)
    payload, report = build_payload(msgs)
    assert report.constitution_tokens > 0
    assert any("宪法层" in str(m.content) for m in payload)


def test_compression_reduces_tokens_and_keeps_pointers():
    msgs = _history(rounds=40)
    before = estimate_messages(msgs)
    result = comp.compress(msgs, force_level="L3")
    assert result.after_tokens < before
    assert result.gain > 0
    ok, problems = comp.verify_digest(result.digest)
    assert ok, problems


def test_digest_never_rewrites_evidence_fingerprints():
    msgs = [
        HumanMessage(content="报错 ERR_4021，位置 src/pay.py:88，commit 3f9a1b2"),
        AIMessage(content="已定位"),
    ]
    digest = comp.make_digest(msgs, stage="t")
    assert "ERR_4021" in digest or "src/pay.py" in digest


def test_estimate_monotonic():
    assert estimate_tokens("") == 0
    assert estimate_tokens("a" * 100) > estimate_tokens("a" * 10)
