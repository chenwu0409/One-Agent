import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError
from langchain_core.messages import AIMessage

from apcore import preauth
from apcore.execution.langchain_agent import run_langchain
from apcore.execution.legacy import run_legacy
from apcore.fake import ScriptedChatModel
from apcore.tasks import intake
from apcore.tasks.models import Assumption, SourceRef, RevisionSpec
from apcore.tasks.planner import propose_plan
from apcore.tasks.store import TaskStore, Conflict


def source():
    return SourceRef(source_id="s1", location="sales.csv", excerpt="amount,currency\n10,CNY")


def assumption(**changes):
    return Assumption.model_validate({"assumption_id":"a1", "question":"标题暂未指定", "statement":"暂用内部草稿标题",
        "impact":"low", "reversible":True, "source_ids":["s1"], **changes})


def spec(**changes):
    return RevisionSpec(request_text="保留原话", objective="交付报告", criteria=("文本正确",),
        source_refs=(source(),), assumptions=(assumption(),), non_goals=("不发送给客户",), **changes)


def draft():
    return intake.IntakeResult(request_text="  保留原话  ", status="draft", detail="proposal only",
        proposal=intake.IntakeProposal(objective="交付报告", constraints=("仅使用提供资料",), criteria=("文本正确",),
            non_goals=("不发送给客户",), gaps=(intake.Gap(question="标题暂未指定", strategy="assume", impact="low",
                reversible=True, assumption="暂用内部草稿标题", source_ids=("s1",)),)))


def test_confirmation_retains_sources_assumptions_and_non_goals_after_restart(tmp_path):
    store = TaskStore(tmp_path/"runtime.sqlite")
    saved = store.save_draft(draft(), (source(),))
    task = store.confirm_draft(saved.draft_id, "报告", "confirm")
    reopened = TaskStore(store.path)
    revision = reopened.get_revision(task.current_revision_id)
    assert revision.request_text == "  保留原话  "
    assert revision.source_refs == (source(),)
    assert revision.assumptions == (assumption(assumption_id="assumption-1"),)
    assert revision.non_goals == ("不发送给客户",)
    assert "暂用内部草稿标题" not in revision.constraints
    assert not reopened.list_runs(task.task_id).items
    assert reopened.confirm_draft(saved.draft_id, "报告", "confirm") == task
    assert intake.SourceRef is SourceRef


@pytest.mark.parametrize("change", [
    {"impact":"high"}, {"reversible":False}, {"reversible":1}, {"statement":" "}, {"question":" "},
])
def test_unsafe_or_undefined_assumptions_rejected(change):
    with pytest.raises(ValidationError):
        assumption(**change)


def test_fact_references_and_identity_must_be_valid():
    original = spec().model_dump(mode="json")
    for changes in [
        {"source_refs":[source().model_dump()]*2},
        {"assumptions":[assumption().model_dump()]*2},
        {"assumptions":[assumption(source_ids=("invented",)).model_dump()]},
        {"non_goals":[" "]},
    ]:
        with pytest.raises(ValidationError):
            RevisionSpec.model_validate({**original, **changes})


@pytest.mark.parametrize("name", ["impact", "reversible"])
def test_assumption_risk_is_never_silently_defaulted(name):
    data = assumption().model_dump(mode="json")
    del data[name]
    with pytest.raises(ValidationError):
        Assumption.model_validate(data)


def test_new_revision_does_not_rewrite_old_assumptions(tmp_path):
    store = TaskStore(tmp_path/"runtime.sqlite")
    task = store.create_task("报告", spec())
    revised = RevisionSpec.model_validate({**spec().model_dump(),
        "assumptions":(assumption(statement="根据新决定改为月度草稿"),)})
    new = store.revise(task.task_id, task.current_revision_id, revised)
    reopened = TaskStore(store.path)
    assert reopened.get_revision(task.current_revision_id).assumptions[0].statement == "暂用内部草稿标题"
    assert reopened.get_revision(new.revision_id).assumptions[0].statement == "根据新决定改为月度草稿"
    assert reopened.get_task(task.task_id).current_revision_id == new.revision_id


def test_http_and_both_sdk_consumers_read_the_same_fact_schema(tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    from apcore.api import app
    from apcore.sdk.client import ApcoreClient, LocalClient
    from apcore.tasks.api_models import CreateTaskRequest
    monkeypatch.setenv("AP_HOME", str(tmp_path/"home"))
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver", client=http)
        task = remote.create_task(CreateTaskRequest(client_request_id="facts", title="报告", spec=spec()))
        revision = remote.get_task_revision(task.task_id, task.current_revision_id)
        assert revision == LocalClient().get_task_revision(task.task_id, task.current_revision_id)
        assert revision.source_refs == spec().source_refs and revision.assumptions == spec().assumptions
        invalid = CreateTaskRequest(client_request_id="bad", title="报告", spec=spec()).model_dump(mode="json")
        invalid["spec"]["assumptions"][0]["reversible"] = False
        assert http.post("/v3/tasks", json=invalid).status_code == 422
        assert len(LocalClient().list_tasks().items) == 1


def test_legacy_json_and_idempotency_payloads_remain_readable(tmp_path):
    store = TaskStore(tmp_path/"runtime.sqlite")
    old = RevisionSpec(request_text="原话", objective="目标", criteria=("检查",))
    task = store.create_task("旧委托", old, client_request_id="create")
    revision = store.revise(task.task_id, task.current_revision_id, old, client_request_id="revise")
    # Reproduce persisted pre-extension JSON, including old idempotent response.
    with sqlite3.connect(store.path) as conn:
        for table, column, where, params in [
            ("records","data","id=?",(revision.revision_id,)),
            ("requests","response_json","operation=?",("revise:"+task.task_id,)),
        ]:
            row = conn.execute(f"SELECT {column} FROM {table} WHERE {where}", params).fetchone()
            data = json.loads(row[0])
            for key in ("source_refs","assumptions","non_goals"):
                data.pop(key, None)
            conn.execute(f"UPDATE {table} SET {column}=? WHERE {where}", (json.dumps(data),*params))
        for row in conn.execute("SELECT request_json FROM requests"):
            assert all(key not in row[0] for key in ("source_refs","assumptions","non_goals"))
    reopened = TaskStore(store.path)
    assert reopened.get_revision(revision.revision_id).source_refs == ()
    assert reopened.create_task("旧委托", old, client_request_id="create") == task
    assert reopened.revise(task.task_id, task.current_revision_id, old, client_request_id="revise") == revision
    with pytest.raises(Conflict):
        reopened.create_task("旧委托", spec(), client_request_id="create")


def test_inconsistent_draft_status_cannot_hide_human_decision(tmp_path):
    store = TaskStore(tmp_path/"runtime.sqlite")
    proposal = draft().proposal.model_copy(update={"gaps":(intake.Gap(question="承诺价格", strategy="ask",
        impact="high", reversible=False),)})
    forged = draft().model_copy(update={"proposal":proposal})
    with pytest.raises(ValueError, match="status"):
        store.save_draft(forged, (source(),))
    saved = store.save_draft(draft(), (source(),))
    persisted = saved.model_copy(update={"result":forged})
    with sqlite3.connect(store.path) as conn:
        conn.execute("UPDATE intake_drafts SET data=? WHERE draft_id=?", (persisted.model_dump_json(), saved.draft_id))
    with pytest.raises(Conflict):
        store.confirm_draft(saved.draft_id, "报告", "confirm")
    assert not store.list_tasks().items


class RecordingModel(ScriptedChatModel):
    observed: list[str] = []

    def _generate(self, messages, **kwargs):
        self.observed.append("\n".join(str(message.content) for message in messages))
        return super()._generate(messages, **kwargs)


@pytest.mark.parametrize("version,runner", [("langchain-v1",run_langchain),("legacy-v1",run_legacy), ("planner",None)])
def test_actual_model_inputs_use_persisted_current_facts(tmp_path, monkeypatch, version, runner):
    monkeypatch.setenv("AP_HOME", str(tmp_path/"home"))
    root = tmp_path/"project"
    root.mkdir()
    store = TaskStore()
    task = store.create_task("报告", spec())
    store = TaskStore()  # Facts are recovered from disk rather than a chat object.
    model = RecordingModel(script=[AIMessage(content="{}")])
    grant = preauth.register(scope=["model.m27"], max_calls=10,
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(), source="offline test")
    if runner:
        run = store.create_run(task.task_id, task.current_revision_id, version)
        runner(store, run.run_id, owner="test", lease_seconds=60, workspace=root, model_key="m27",
            preauth_id=grant.id, model_factory=lambda key, tools:model)
    else:
        result = propose_plan(store, task.task_id, task.current_revision_id, model=model, model_key="m27", preauth_id=grant.id)
        assert result.status == "unknown"  # This model only records input, no valid plan is fabricated.
    assert model.observed
    assert all("暂用内部草稿标题" in content and "sales.csv" in content
               and "不发送给客户" in content and "保留原话" in content for content in model.observed)
