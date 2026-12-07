"""运行的真实状态、停止与验收。

守住三件事（都是改版要求里点名要修的）：

1. **停止 ≠ 完成**。主人叫停的 run 报「已停止」，做完了的报「完成待验收」，
   主人确认之后才叫「已验收」。三件事三个说法，不许混。
2. **自检失败不许报完成**。自检自己没跑通、或者结论格式认不出来，
   这一轮只能报「结果待核实」。
3. **叫停之后不再调模型**。停止信号挡在统一入口的第一道，
   被挡下来的调用一个请求都不发出去。
"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from apcore import cancel, contract, modelcall, runstate, service
from apcore.contract import RunRequest
from apcore.tenancy import Identity, tenant_scope


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    from apcore.settings import get_settings

    get_settings.cache_clear()
    return tmp_path


@pytest.fixture()
def admin():
    return Identity(
        tenant_id="default", principal="owner", scopes=frozenset(contract.SCOPES)
    )


# --------------------------------------------------------------------------
# 状态判定
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "reason,expected",
    [
        ("stopped_by_user", contract.STATUS_STOPPED),
        ("rate_limited", contract.STATUS_PAUSED_BUDGET),
        ("budget_exhausted", contract.STATUS_PAUSED_BUDGET),
        ("context_exceeded", contract.STATUS_PAUSED_BUDGET),
        ("model_error", contract.STATUS_FAILED),
        ("finalize_error", contract.STATUS_FAILED),
        ("verify_failed", contract.STATUS_UNVERIFIED),
        ("verify_unclear", contract.STATUS_UNVERIFIED),
        ("execution_limit", contract.STATUS_UNVERIFIED),
    ],
)
def test_stop_reasons_map_to_the_right_status(reason, expected):
    """每一个「为什么停」都有对应的对外说法，不是一律「完成」。"""
    status, detail = runstate.classify({"stop_reason": reason})
    assert status == expected
    assert detail, "状态必须带一句人话说明"


def test_executor_done_without_evidence_is_unverified():
    """执行结束及模型自检文本不能替代产物证据。"""
    status, _ = runstate.classify({"done": True})
    assert status == contract.STATUS_UNVERIFIED


def test_text_verdict_cannot_promote_delivery():
    status, _ = runstate.classify({"done": True, "verify_note": "【达成】测试通过"})
    assert status == contract.STATUS_UNVERIFIED


def test_no_tool_answer_is_unverified_through_graph(home):
    from apcore.fake import ScriptedChatModel
    from apcore.graph import run_task

    model = ScriptedChatModel(script=[AIMessage(content="已完成，测试全部通过。")])
    state = run_task(
        "生成交付物并检查", thread_id="self-report-only",
        model_factory=lambda key, with_tools: model,
        tools_enabled=False, snapshot=False,
    )
    assert state["done"]
    assert runstate.classify(state)[0] == contract.STATUS_UNVERIFIED


def test_successful_finalize_preserves_limit_reason(home):
    from apcore.fake import ScriptedChatModel
    from apcore.graph import make_nodes
    from apcore.trace import TraceWriter

    model = ScriptedChatModel(script=[AIMessage(content="阶段性总结：已完成。")])
    nodes = make_nodes(
        TraceWriter("finalize-limit"), tools_enabled=False,
        model_factory=lambda key, with_tools: model, thread_id="finalize-limit",
    )
    result = nodes["finalize"]({"task": "未完成的任务", "messages": []})
    assert result["stop_reason"] == "execution_limit"
    assert runstate.classify(result)[0] == contract.STATUS_UNVERIFIED


def test_waiting_for_human_is_reported_as_waiting():
    status, detail = runstate.classify({"awaiting_user": True, "awaiting_note": "要你选方案"})
    assert status == contract.STATUS_AWAITING_USER
    assert "要你选方案" in detail


def test_unclassifiable_end_is_not_reported_as_done():
    """说不清做到哪一步 → 结果待核实（不许默认当成做完）。"""
    status, _ = runstate.classify({})
    assert status == contract.STATUS_UNVERIFIED


# --------------------------------------------------------------------------
# 自检失败不许报完成
# --------------------------------------------------------------------------


def _scripted(content: str, tool_calls=None):
    return AIMessage(content=content, tool_calls=tool_calls or [])


def test_self_check_failure_is_not_reported_as_done(home):
    """自检自己报错 → 这一轮报「结果待核实」，不是完成。"""
    from apcore.fake import ScriptedChatModel
    from apcore.graph import run_task

    calls = {"n": 0}

    class FlakyModel(ScriptedChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            calls["n"] += 1
            probe = " ".join(str(getattr(m, "content", "") or "") for m in messages)
            if "目标自检员" in probe:
                raise RuntimeError("自检接口挂了")
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    model = FlakyModel(
        script=[
            _scripted("先读一下", [{"name": "read_file", "args": {"path": "README.md"}, "id": "c1"}]),
            _scripted("读完了。"),
        ]
    )

    def factory(key: str, with_tools: bool):
        return model

    state = run_task(
        "读一下说明",
        thread_id="verify-fail-1",
        model_factory=factory,
        snapshot=False,
    )
    assert state.get("stop_reason") == "verify_failed"
    assert not state.get("done"), "自检失败不许标成完成"
    status, _ = runstate.classify(state)
    assert status == contract.STATUS_UNVERIFIED


def test_unclear_self_check_verdict_is_not_reported_as_done(home):
    """自检结论格式认不出来 → 保留「未确认」，不许默认达成。"""
    from apcore.fake import ScriptedChatModel
    from apcore.graph import run_task

    class BlurryModel(ScriptedChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            probe = " ".join(str(getattr(m, "content", "") or "") for m in messages)
            if "目标自检员" in probe:
                return ChatResult(
                    generations=[
                        ChatGeneration(
                            message=AIMessage(
                                content="嗯……看起来差不多了吧。",
                                response_metadata={"apcore_offline": True},
                            )
                        )
                    ]
                )
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    model = BlurryModel(
        script=[
            _scripted("先读一下", [{"name": "read_file", "args": {"path": "README.md"}, "id": "c1"}]),
            _scripted("读完了。"),
        ]
    )

    def factory(key: str, with_tools: bool):
        return model

    state = run_task(
        "读一下说明",
        thread_id="verify-blur-1",
        model_factory=factory,
        snapshot=False,
    )
    assert state.get("stop_reason") == "verify_unclear"
    assert not state.get("done"), "认不出结论就不许标成完成"
    status, _ = runstate.classify(state)
    assert status == contract.STATUS_UNVERIFIED


# --------------------------------------------------------------------------
# 停止
# --------------------------------------------------------------------------


class _CountingModel:
    """只会数自己被调了几次的模型。"""

    def __init__(self):
        self.calls = 0

    def invoke(self, payload):
        self.calls += 1
        return AIMessage(content="不该走到这里")


def test_stop_signal_blocks_the_next_model_call():
    """主人叫停之后，下一次模型调用一个请求都不发。"""
    model = _CountingModel()
    cancel.request_stop("stop-call-1")
    try:
        outcome = modelcall.call_model(
            key="m27", model=model, payload=[], thread_id="stop-call-1"
        )
    finally:
        cancel.clear_stop("stop-call-1")
    assert not outcome.ok
    assert outcome.kind == modelcall.KIND_CANCELED
    assert model.calls == 0, "叫停之后不该再发请求"


def test_context_overflow_sends_no_request():
    """装不下的请求一个都不发（发出次数为零）。"""
    model = _CountingModel()
    outcome = modelcall.call_model(
        key="m27",
        model=model,
        payload=[],
        thread_id="ctx-1",
        estimated_tokens=10_000_000,
    )
    assert not outcome.ok
    assert outcome.kind == modelcall.KIND_CONTEXT
    assert model.calls == 0, "超窗的请求不该发出去"


def test_graph_stops_when_the_user_asks(home):
    """图跑到一半被叫停 → 状态是「已停止」，不是「完成」。"""
    from apcore.fake import fake_factory
    from apcore.graph import run_task

    cancel.request_stop("graph-stop-1")
    try:
        state = run_task(
            "做点事",
            thread_id="graph-stop-1",
            model_factory=fake_factory(),
            snapshot=False,
        )
    finally:
        cancel.clear_stop("graph-stop-1")
    assert state.get("stop_reason") == "stopped_by_user"
    status, _ = runstate.classify(state)
    assert status == contract.STATUS_STOPPED


def test_stop_run_reports_stopping_and_is_idempotent(home, admin):
    """叫停：立刻报「正在停止」；再点一次不报错，只是回报当前状态。"""
    with tenant_scope("default"):
        service._set_run("stop-svc-1", status=contract.STATUS_RUNNING)
        first = service.stop_run("stop-svc-1", admin)
        assert first.status == contract.STATUS_STOPPING
        assert first.status_label == "正在停止"
        assert cancel.stop_requested("stop-svc-1")
        second = service.stop_run("stop-svc-1", admin)
        assert second.status == contract.STATUS_STOPPING
        cancel.clear_stop("stop-svc-1")


def test_stopping_does_not_claim_failure(home, admin):
    """叫停不是失败——它有自己的一档说法。"""
    with tenant_scope("default"):
        service._set_run("stop-svc-2", status=contract.STATUS_RUNNING)
        resp = service.stop_run("stop-svc-2", admin)
        assert resp.status != contract.STATUS_FAILED
        cancel.clear_stop("stop-svc-2")


def test_stopping_a_paused_run_stops_it_at_once(home, admin):
    """挂着等人批的时候叫停：直接停，不用等收尾。"""
    with tenant_scope("default"):
        service._set_run("stop-svc-3", status=contract.STATUS_WAITING_APPROVAL)
        resp = service.stop_run("stop-svc-3", admin)
        assert resp.status == contract.STATUS_STOPPED
        cancel.clear_stop("stop-svc-3")


def test_stopping_a_finished_run_reports_the_truth(home, admin):
    """已经做完的一轮：叫停不假装还能停，如实回报。"""
    with tenant_scope("default"):
        service._set_run("stop-svc-4", status=contract.STATUS_AWAITING_ACCEPTANCE)
        resp = service.stop_run("stop-svc-4", admin)
        assert resp.status == contract.STATUS_AWAITING_ACCEPTANCE
        assert "已经结束" in resp.detail
        cancel.clear_stop("stop-svc-4")


def test_same_task_refuses_to_run_twice(home, admin):
    """同一件事正在跑时，重复提交不会开第二个执行。"""
    with tenant_scope("default"):
        service._set_run("twice-1", status=contract.STATUS_RUNNING)
        with pytest.raises(service.ServiceError) as exc:
            service.submit_run(RunRequest(task="再来一次", thread_id="twice-1"), admin)
        assert exc.value.code == contract.ERROR_CONFLICT
        assert "正在运行" in str(exc.value)


def test_new_round_clears_the_previous_stop(home, admin):
    """新一轮开始：上一轮的「停」不能把这一轮也卡住。"""
    with tenant_scope("default"):
        cancel.request_stop("clear-1")
        service.submit_run(RunRequest(task="新的一轮", thread_id="clear-1", dry=True), admin)
        assert not cancel.stop_requested("clear-1")


# --------------------------------------------------------------------------
# 验收
# --------------------------------------------------------------------------


def test_accept_moves_delivery_to_accepted(home, admin):
    with tenant_scope("default"):
        service._set_run(
            "acc-1",
            status=contract.STATUS_AWAITING_ACCEPTANCE,
            answer="做完了",
        )
        resp = service.accept_run("acc-1", admin)
        assert resp.status == contract.STATUS_ACCEPTED
        assert resp.status_label == "已验收"


def test_cannot_accept_a_running_task(home, admin):
    """还在跑的活儿不许签字。"""
    with tenant_scope("default"):
        service._set_run("acc-2", status=contract.STATUS_RUNNING)
        with pytest.raises(service.ServiceError) as exc:
            service.accept_run("acc-2", admin)
        assert exc.value.code == contract.ERROR_CONFLICT


def test_cannot_accept_unverified_task(home, admin):
    with tenant_scope("default"):
        service._set_run("acc-unknown", status=contract.STATUS_UNVERIFIED)
        with pytest.raises(service.ServiceError) as exc:
            service.accept_run("acc-unknown", admin)
        assert exc.value.code == contract.ERROR_CONFLICT
        assert service._get_run("acc-unknown")["status"] == contract.STATUS_UNVERIFIED
        assert not service._accepted_on_disk("acc-unknown", "default")


def test_acceptance_is_remembered_across_processes(home, admin):
    """验收这件事跨进程还记得（记在审计流水里，不靠内存）。"""
    from apcore import audit as audit_mod

    with tenant_scope("default"):
        audit_mod.record("run.accepted", thread_id="acc-persist-1")
        assert service._accepted_on_disk("acc-persist-1", "default")
        status, _ = service._status_from_view(
            "acc-persist-1", {"exists": True, "done": True}
        )
        assert status == contract.STATUS_UNVERIFIED


def _stored_thread(thread_id: str, *, done: bool) -> None:
    """在状态库里造一条对话（模拟服务重启后的现场：只剩磁盘上的事实）。"""
    from apcore.checkpoint.store import get_store

    store = get_store()
    store.saver.put(
        {
            "configurable": {"thread_id": thread_id, "checkpoint_ns": ""},
            "type": "empty",
        },
        {
            "v": 4,
            "id": "22222222-2222-5222-8222-222222222222",
            "ts": "2026-01-01T00:00:00+00:00",
            "channel_values": {"task": "一条工作", "done": done, "messages": []},
            "channel_versions": {},
            "versions_seen": {},
        },
        {},
    )


def _finished_thread(thread_id: str) -> None:
    """造一条只有执行结束标志、没有验证证据的旧对话。"""
    _stored_thread(thread_id, done=True)


def test_legacy_event_stream_does_not_claim_verified_delivery(home):
    from apcore.webui import stream_thread

    _finished_thread("legacy-stream")
    events = list(stream_thread("legacy-stream", interval=0, max_seconds=2))
    ended = [event for event in events if event["event"] == "done"]
    assert len(ended) == 1
    assert ended[0]["data"]["status"] == contract.STATUS_UNVERIFIED


def test_legacy_done_cannot_be_accepted_after_restart(home, admin):
    """没有产物验证证据的历史 done，重启后仍拒绝验收。"""
    with tenant_scope("default"):
        _finished_thread("acc-disk-1")
        assert service._get_run("acc-disk-1") is None, "这一条要的就是没有内存记录"
        with pytest.raises(service.ServiceError) as exc:
            service.accept_run("acc-disk-1", admin)
        assert exc.value.code == contract.ERROR_CONFLICT
        assert not service._accepted_on_disk("acc-disk-1", "default")


def test_thread_state_keeps_unverified_after_rejected_acceptance(home, admin):
    """缺少产物检查证据的历史 done 不向界面冒报完成。"""
    with tenant_scope("default"):
        _finished_thread("acc-disk-2")
        with pytest.raises(service.ServiceError):
            service.accept_run("acc-disk-2", admin)
        state = service.thread_state("acc-disk-2", admin)
        assert state.status == contract.STATUS_UNVERIFIED
        assert state.status_label == "结果待核实"


def test_accept_is_refused_when_the_stored_task_is_not_finished(home, admin):
    """没做完的活儿不许签字（磁盘上的状态说了算）。"""
    with tenant_scope("default"):
        _stored_thread("acc-disk-3", done=False)
        with pytest.raises(service.ServiceError) as exc:
            service.accept_run("acc-disk-3", admin)
        assert exc.value.code == contract.ERROR_CONFLICT


def test_stop_works_when_the_memory_record_is_gone(home, admin):
    """服务重启后也能叫停（按磁盘上的状态判定，不报"run 不存在"）。"""
    with tenant_scope("default"):
        _stored_thread("stop-disk-1", done=False)
        resp = service.stop_run("stop-disk-1", admin)
        assert resp.status == contract.STATUS_STOPPING
        cancel.clear_stop("stop-disk-1")


# --------------------------------------------------------------------------
# 对外接口
# --------------------------------------------------------------------------


def test_api_exposes_stop_and_accept(home):
    """HTTP 面上有叫停与验收两个入口。"""
    from starlette.testclient import TestClient

    from apcore.api import app

    with TestClient(app) as tc:
        with tenant_scope("default"):
            service._set_run("api-stop-1", status=contract.STATUS_RUNNING)
            resp = tc.post("/v1/runs/api-stop-1/stop")
            assert resp.status_code == 200, resp.text
            assert resp.json()["status"] == contract.STATUS_STOPPING
            cancel.clear_stop("api-stop-1")

            service._set_run("api-acc-1", status=contract.STATUS_AWAITING_ACCEPTANCE)
            resp = tc.post("/v1/runs/api-acc-1/accept")
            assert resp.status_code == 200, resp.text
            assert resp.json()["status"] == contract.STATUS_ACCEPTED


def test_meta_exposes_the_status_vocabulary():
    """契约元信息里有完整的状态词表与标签（页面据此显示人话）。"""
    from starlette.testclient import TestClient

    from apcore.api import app

    with TestClient(app) as tc:
        meta = tc.get("/v1/meta").json()
    assert set(meta["statuses"]) == set(contract.STATUSES)
    assert meta["status_labels"]["awaiting_acceptance"] == "完成待验收"
    assert contract.STATUS_ACCEPTED in meta["terminal_statuses"]


def test_api_tells_me_who_i_am(home):
    """页面据此决定「管理员」「开发与诊断」给不给看（不靠前端猜）。"""
    from starlette.testclient import TestClient

    from apcore.api import app

    with TestClient(app) as tc:
        body = tc.get("/v1/me").json()
    assert body["tenant"] == "default"
    assert "run" in body["scopes"]
