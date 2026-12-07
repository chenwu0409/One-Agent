"""Compare actual official/legacy loops with offline models and temporary files."""
from datetime import datetime, timedelta, timezone

from langchain_core.messages import AIMessage
import pytest

from apcore import budget, preauth
from apcore.checkpoint.store import get_store
from apcore.execution.langchain_agent import run_langchain, AgentCallBlocked
from apcore.execution.tools import FileAccessBlocked
from langgraph.errors import GraphRecursionError
from apcore.execution.legacy import run_legacy
from apcore.fake import ScriptedChatModel
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.store import Conflict, TaskStore
from apcore.verification.artifacts import capture, check, TextContains


def approval(scopes, max_calls=10):
    return preauth.register(scope=scopes, max_calls=max_calls,
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
        source="offline temporary project explicitly approved")


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path/"home"))
    workspace = tmp_path/"project"
    workspace.mkdir()
    store = TaskStore()
    task = store.create_task("报告", RevisionSpec(request_text="写report.txt", objective="正确交付",
        constraints=("不得隐瞒不确定性",), criteria=("文件包含correct",)))
    return store, task, workspace


def script(path="report.txt"):
    return [AIMessage(content="write", tool_calls=[{"name":"write_file", "id":"write-one",
        "args":{"path":path,"content":"correct"}}]), AIMessage(content="done")]


def execute(setup, model, grant, runner=run_langchain, version="langchain-v1"):
    store, task, workspace = setup
    run = store.create_run(task.task_id, task.current_revision_id, version)
    args = dict(owner="test", lease_seconds=60, workspace=workspace, preauth_id=grant.id,
                model_key="m27", model_factory=lambda key, tools:model)
    return run, args, runner


@pytest.mark.parametrize("version,runner", [("langchain-v1",run_langchain), ("legacy-v1",run_legacy)])
def test_same_task_real_artifact_and_independent_verification(setup, version, runner):
    store, task, workspace = setup
    model = ScriptedChatModel(script=script())
    grant = approval(["model.m27","tool.write_file.*"])
    run, args, _ = execute(setup, model, grant, runner, version)
    result = runner(store, run.run_id, **args)
    assert result.status == RunStatus.ENDED
    assert (workspace/"report.txt").read_text(encoding="utf-8") == "correct"
    assert len(store.run_actions(run.run_id)) == 1
    assert len([e for e in store.events(task.task_id) if e.kind == "action.dispatched"]) == 1
    assert model.cursor == 2
    if version == "langchain-v1":
        assert preauth.get(grant.id).calls_used == 3
        assert preauth.get(grant.id).calls_reserved == 0
    snapshot = capture(workspace, "report.txt")
    assert check(workspace, snapshot, TextContains(id="criterion-1", text="correct")).verdict == "passed"
    assert check(workspace, snapshot, TextContains(id="criterion-1", text="wrong")).verdict == "failed"
    checkpoint = get_store().saver.get_tuple({"configurable":{"thread_id":run.checkpoint_key}})
    assert checkpoint is not None
    with pytest.raises(Conflict):
        runner(store, run.run_id, **args)
    assert model.cursor == 2


def test_authoritative_constraints_present_on_every_official_model_call(setup):
    class RecordingModel(ScriptedChatModel):
        observed: list[str] = []

        def _generate(self, messages, **kwargs):
            self.observed.append(str(messages[0].content))
            return super()._generate(messages, **kwargs)

    model = RecordingModel(script=script())
    grant = approval(["model.m27","tool.write_file.*"])
    run, args, _ = execute(setup, model, grant)
    run_langchain(setup[0], run.run_id, **args)
    assert len(model.observed) == 2
    assert all("不得隐瞒不确定性" in text and "文件包含correct" in text and "写report.txt" in text
               for text in model.observed)


def test_no_model_approval_means_zero_model_or_tool_calls(setup):
    store, task, workspace = setup
    model = ScriptedChatModel(script=script())
    run, args, _ = execute(setup, model, approval(["tool.write_file.*"]))
    with pytest.raises(AgentCallBlocked):
        run_langchain(store, run.run_id, **args)
    assert model.cursor == 0 and not (workspace/"report.txt").exists()
    assert not store.run_actions(run.run_id)
    assert store.get_run(run.run_id).status == RunStatus.RECOVERING


def test_no_tool_approval_preserves_intent_without_effect(setup):
    store, task, workspace = setup
    model = ScriptedChatModel(script=script())
    run, args, _ = execute(setup, model, approval(["model.m27"]))
    with pytest.raises(preauth.PreAuthError):
        run_langchain(store, run.run_id, **args)
    assert model.cursor == 1 and not (workspace/"report.txt").exists()
    actions = store.run_actions(run.run_id)
    assert len(actions) == 1 and actions[0].state == "intent" and actions[0].reservation_ref is None


@pytest.mark.parametrize("change", ["stop", "revision", "revoke"])
def test_changed_authority_between_model_and_tool_is_enforced(setup, change):
    store, task, workspace = setup
    grant = approval(["model.m27","tool.write_file.*"])
    run = store.create_run(task.task_id, task.current_revision_id, "langchain-v1")

    class ChangeModel(ScriptedChatModel):
        def _generate(self, messages, **kwargs):
            result = super()._generate(messages, **kwargs)
            if change == "stop":
                store.stop_run(run.run_id)
            elif change == "revision":
                store.revise(task.task_id, task.current_revision_id,
                    RevisionSpec(request_text="changed", objective="changed", criteria=("changed",)))
            else:
                preauth.revoke(grant.id)
            return result

    model = ChangeModel(script=script())
    with pytest.raises(preauth.PreAuthError if change == "revoke" else Conflict):
        run_langchain(store, run.run_id, owner="test", lease_seconds=60, workspace=workspace,
            preauth_id=grant.id, model_key="m27", model_factory=lambda key, tools:model)
    assert not (workspace/"report.txt").exists()
    assert not any(e.kind == "action.dispatched" for e in store.events(task.task_id))
    assert store.get_run(run.run_id).status == (RunStatus.STOPPED if change == "stop" else RunStatus.RECOVERING)


def test_budget_control_failure_prevents_model_dispatch(setup, monkeypatch):
    model = ScriptedChatModel(script=script())
    run, args, _ = execute(setup, model, approval(["model.m27","tool.write_file.*"]))
    def unavailable(*args, **kwargs):
        raise OSError("synthetic ledger unavailable")
    monkeypatch.setattr(budget, "check", unavailable)
    with pytest.raises(AgentCallBlocked):
        run_langchain(setup[0], run.run_id, **args)
    assert model.cursor == 0
    assert setup[0].get_run(run.run_id).problem.code == "control_unavailable"


def test_private_path_blocked_even_with_wildcard_tool_approval(setup, monkeypatch):
    store, task, workspace = setup
    from apcore.settings import get_settings
    private = get_settings().agent_home/"control.txt"
    private.parent.mkdir(parents=True, exist_ok=True)
    private.write_text("sentinel", encoding="utf-8")
    # Deliberately register a parent workspace covering private runtime home.
    setup = (store, task, workspace.parent)
    model = ScriptedChatModel(script=script(str(private)))
    run, args, _ = execute(setup, model, approval(["model.m27","tool.write_file.*"]))
    with pytest.raises(FileAccessBlocked):
        run_langchain(store, run.run_id, **args)
    assert private.read_text(encoding="utf-8") == "sentinel"
    assert store.get_run(run.run_id).problem.code == "file_path_denied"
    assert not any(e.kind == "action.dispatched" for e in store.events(task.task_id))


def test_official_loop_is_bounded_even_if_model_never_finishes(setup, monkeypatch):
    import apcore.execution.langchain_agent as adapter
    monkeypatch.setattr(adapter, "recursion_budget", lambda: 4)
    messages = [AIMessage(content="continue", tool_calls=[{"name":"write_file", "id":f"write-{n}",
        "args":{"path":f"report-{n}.txt", "content":"correct"}}]) for n in range(10)]
    model = ScriptedChatModel(script=messages)
    run, args, _ = execute(setup, model, approval(["model.m27","tool.write_file.*"]))
    with pytest.raises(GraphRecursionError):
        run_langchain(setup[0], run.run_id, **args)
    assert model.cursor <= 2
    assert len([e for e in setup[0].events(setup[1].task_id) if e.kind == "action.dispatched"]) <= 2
    assert setup[0].get_run(run.run_id).status == RunStatus.RECOVERING


def test_unavailable_tool_cannot_escape_controlled_registry(setup):
    model = ScriptedChatModel(script=[AIMessage(content="shell", tool_calls=[
        {"name":"run_shell", "id":"shell", "args":{"command":"must never execute"}}])])
    run, args, _ = execute(setup, model, approval(["model.m27","tool.*"]))
    with pytest.raises(AgentCallBlocked, match="unsupported_tool_call"):
        run_langchain(setup[0], run.run_id, **args)
    assert not setup[0].run_actions(run.run_id) and model.cursor == 1


def test_effect_then_tool_failure_is_unknown_and_never_blindly_repeated(setup, monkeypatch):
    from apcore.tools import write_file
    original = write_file.func
    calls = []
    def failed_after_effect(**args):
        calls.append(args)
        original(**args)
        raise OSError("synthetic sensitive failure")
    monkeypatch.setattr(write_file, "func", failed_after_effect)
    model = ScriptedChatModel(script=script())
    run, args, _ = execute(setup, model, approval(["model.m27","tool.write_file.*"]))
    with pytest.raises(AgentCallBlocked, match="requires_reconciliation"):
        run_langchain(setup[0], run.run_id, **args)
    assert len(calls) == 1 and model.cursor == 1
    assert (setup[2]/"report.txt").read_text(encoding="utf-8") == "correct"
    action, = setup[0].run_actions(run.run_id)
    assert action.state == "unknown"
    assert setup[0].get_run(run.run_id).status == RunStatus.RECOVERING
    with pytest.raises(Conflict):
        run_langchain(setup[0], run.run_id, **args)
    assert len(calls) == 1


@pytest.mark.parametrize("version,runner", [("langchain-v1",run_langchain), ("legacy-v1",run_legacy)])
def test_length_limited_model_tool_call_never_writes_or_dispatches(setup, version, runner):
    store, task, workspace=setup
    message=AIMessage(content="partial",tool_calls=[{"name":"write_file","id":"partial",
        "args":{"path":"report.txt","content":"must not be written"}}],response_metadata={"finish_reason":"length"})
    model=ScriptedChatModel(script=[message])
    grant=approval(["model.m27","tool.write_file.*"])
    run,args,_=execute(setup,model,grant,runner,version)
    if version=="langchain-v1":
        with pytest.raises(AgentCallBlocked,match="response_truncated"):
            runner(store,run.run_id,**args)
    else:
        runner(store,run.run_id,**args)
    current=store.get_run(run.run_id)
    assert current.status==RunStatus.RECOVERING and current.problem.code=="response_truncated"
    assert model.cursor==1 and preauth.get(grant.id).calls_used==1
    assert not (workspace/"report.txt").exists() and store.run_actions(run.run_id)==()
