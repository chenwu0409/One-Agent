"""运行凭据回归集：续跑必须按原来的条件，同一轮次不许换条件。"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage

from apcore import runcfg
from apcore.checkpoint.store import CheckpointStore
from apcore.fake import fake_factory
from apcore.graph import resume_task, run_task


@pytest.fixture(autouse=True)
def _temp_home(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_credentials_are_recorded_on_every_run(tmp_path):
    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        run_task(
            "做点事",
            thread_id="t1",
            profile="m27",
            force_model="m27",
            model_factory=fake_factory(),
            checkpointer=scratch.saver,
            snapshot=False,
        )
        tup = scratch.saver.get_tuple({"configurable": {"thread_id": "t1"}})
        creds = runcfg.from_state(tup.checkpoint.get("channel_values") or {})
        assert creds is not None, "这一轮没记下运行凭据"
        assert creds["profile"] == "m27"
        assert creds["model"] == "m27"
        assert creds["tools"] is True
    finally:
        scratch.close()


def test_resume_uses_the_recorded_conditions(tmp_path):
    """续跑按凭据走：档案、模型、工具开关都跟原来一样。"""
    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        run_task(
            "做点事",
            thread_id="t1",
            profile="m27",
            model_factory=fake_factory(),
            checkpointer=scratch.saver,
            snapshot=False,
        )
        tup = scratch.saver.get_tuple({"configurable": {"thread_id": "t1"}})
        creds = runcfg.from_state(tup.checkpoint.get("channel_values") or {})
        resolved = runcfg.reconcile(creds, profile=None, model=None, tools=None)
        assert resolved["profile"] == "m27"
        assert resolved["tools"] is True
    finally:
        scratch.close()


def test_resume_refuses_to_change_the_conditions(tmp_path):
    """同一轮次不许换条件：调用方要换模型/换档案，明确拒绝。"""
    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        run_task(
            "做点事",
            thread_id="t1",
            profile="m27",
            force_model="m27",
            model_factory=fake_factory(),
            checkpointer=scratch.saver,
            snapshot=False,
        )
        with pytest.raises(runcfg.ResumeCredentialsConflict) as exc:
            resume_task(
                "t1",
                profile="m3",
                model_factory=fake_factory(),
                checkpointer=scratch.saver,
                snapshot=False,
            )
        assert "同一轮次" in str(exc.value)

        with pytest.raises(runcfg.ResumeCredentialsConflict):
            resume_task(
                "t1",
                force_model="m3",
                model_factory=fake_factory(),
                checkpointer=scratch.saver,
                snapshot=False,
            )
    finally:
        scratch.close()


def test_resume_without_credentials_is_refused(tmp_path):
    """没有凭据就续不了：不能悄悄按当前默认条件接着跑。"""
    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        # 手工塞一条没有凭据的状态（模拟旧版本留下的任务）
        from langgraph.checkpoint.base import empty_checkpoint

        ck = empty_checkpoint()
        ck["channel_values"] = {"messages": [AIMessage(content="旧任务")]}
        ck["channel_versions"] = {"messages": "1"}
        ck["versions_seen"] = {}
        ck["id"] = "cp-legacy-1"
        cfg = {"configurable": {"thread_id": "legacy", "checkpoint_ns": ""}}
        scratch.saver.put(cfg, ck, {}, {"messages": "1"})

        with pytest.raises(runcfg.ResumeCredentialsMissing) as exc:
            resume_task(
                "legacy",
                model_factory=fake_factory(),
                checkpointer=scratch.saver,
                snapshot=False,
            )
        assert "运行凭据" in str(exc.value)
    finally:
        scratch.close()


def test_reconcile_without_credentials_falls_back_to_the_caller():
    """没有凭据时不假装有：按调用方给的来，但凭据里是空的。"""
    resolved = runcfg.reconcile(None, profile="m27", model="m27", tools=False)
    assert resolved["profile"] == "m27"
    assert resolved["model"] == "m27"
    assert resolved["tools"] is False


def test_describe_is_readable():
    text = runcfg.describe(runcfg.build(profile="m27", model="m27", tools=True))
    assert "m27" in text
    assert "预算档案" in text
    assert runcfg.describe(None) == "（没有运行凭据）"


def test_replay_shows_the_conditions(tmp_path):
    """回放时能看出这一轮当时是什么条件。"""
    from apcore.checkpoint.replay import format_timeline, replay_timeline

    scratch = CheckpointStore(tmp_path / "state" / "c.db", "sqlite")
    try:
        run_task(
            "做点事",
            thread_id="t1",
            profile="m27",
            model_factory=fake_factory(),
            checkpointer=scratch.saver,
            snapshot=False,
        )
        report = replay_timeline("t1", store=scratch, include_trace=False)
        assert report.get("run_credentials"), "回放报告里没有这一轮的条件"
        text = format_timeline(report)
        assert "这一轮的条件" in text
    finally:
        scratch.close()
