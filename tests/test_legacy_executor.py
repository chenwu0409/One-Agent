from datetime import datetime, timedelta, timezone

from langchain_core.messages import AIMessage

from apcore import preauth
from apcore.execution.legacy import run_legacy
from apcore.fake import ScriptedChatModel
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.store import TaskStore


def test_legacy_graph_writes_only_through_authorized_gateway(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    workspace = tmp_path / "project"
    workspace.mkdir()
    store = TaskStore()
    task = store.create_task("写交付", RevisionSpec(request_text="写出report.txt", objective="交付文本",
        constraints=("仅项目目录",), criteria=("文件内容正确",)))
    run = store.create_run(task.task_id, task.current_revision_id, "legacy-v1")
    grant = preauth.register(scope=["model.m27", "tool.write_file.*"],
        expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        source="测试批准离线模型及临时文件", max_calls=10)
    model = ScriptedChatModel(script=[
        AIMessage(content="写文件", tool_calls=[{"name":"write_file", "args":{"path":"report.txt", "content":"正确"}, "id":"write-one"}]),
        AIMessage(content="已写出")])
    result = run_legacy(store, run.run_id, owner="worker", lease_seconds=60, workspace=workspace,
                        preauth_id=grant.id, model_key="m27", model_factory=lambda key, tools:model)
    assert result.status == RunStatus.ENDED
    assert (workspace / "report.txt").read_text(encoding="utf-8") == "正确"
    events = store.events(task.task_id)
    assert len([event for event in events if event.kind == "action.dispatched"]) == 1
    assert len([event for event in events if event.kind == "action.succeeded"]) == 1
    assert result.execution_config.model_key == "m27"
    assert result.execution_config.workspace == str(workspace.resolve())
