import json
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError
from starlette.testclient import TestClient

from apcore import preauth, projects
from apcore.api import app
from apcore.criteria import ArtifactRequirement, CsvRows, CsvSum, TextContains, IndependentReview
from apcore.sdk.client import ApcoreClient
from apcore.tasks.api_models import CreateTaskRequest, CreatePlanRequest, CreateRunRequest, ExecuteRunRequest
from apcore.tasks.intake import IntakeProposal, IntakeResult
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.planning import PlanProposal,StepSpec,LiteralInput,StepSelection
from apcore.tasks.store import TaskStore, Conflict
from apcore.verification.delivery import DeliverySpec, CreateDeliveryRequest, create_delivery, accept_delivery, Delivery


def requirements():
    return (ArtifactRequirement(path="sales.csv", criterion=CsvSum(id="criterion-1", column="amount", expected="30.50")),
            ArtifactRequirement(path="sales.csv", criterion=CsvRows(id="criterion-2", expected=2)))


def revision_spec(checks=None):
    return RevisionSpec(request_text="核对销售总额和行数", objective="交付正确销售文件",
        criteria=("销售总额30.50", "两行销售记录"), required_checks=requirements() if checks is None else checks)


def delivery_specs(checks=None):
    checks = requirements() if checks is None else checks
    return tuple(DeliverySpec(path=item.path, criteria=(item.criterion,)) for item in checks)


@pytest.fixture
def ended(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path/"home"))
    root=tmp_path/"project"
    root.mkdir()
    (root/"sales.csv").write_text("amount\n10.00\n20.50\n", encoding="utf-8")
    store=TaskStore()
    task=store.create_task("销售", revision_spec())
    run=store.create_run(task.task_id, task.current_revision_id, "test")
    lease=store.claim_run(run.run_id,"test",60)
    store.finish_run(lease,RunStatus.ENDED)
    return store,task,run,root


def test_predefined_method_accepts_equivalent_decimal_and_real_checks(ended):
    store,task,run,root=ended
    checks=(ArtifactRequirement(path="sales.csv",criterion=CsvSum(id="criterion-1",column="amount",expected="30.5")), requirements()[1])
    delivery=create_delivery(store,run.run_id,root,delivery_specs(checks))
    assert delivery.check_basis == "revision_bound"
    assert [result.verdict for result in delivery.checks] == ["passed","passed"]
    (root/"sales.csv").write_text("amount\n10.00\n22.50\n",encoding="utf-8")
    changed=create_delivery(store,run.run_id,root,delivery_specs())
    assert [result.verdict for result in changed.checks] == ["failed","passed"]
    with pytest.raises(Conflict):
        accept_delivery(store,delivery.delivery_id,delivery.manifest_digest,root,"owner")


@pytest.mark.parametrize("replacement",[
    ArtifactRequirement(path="sales.csv",criterion=CsvSum(id="criterion-1",column="amount",expected="999")),
    ArtifactRequirement(path="sales.csv",criterion=CsvSum(id="criterion-1",column="other",expected="30.50")),
    ArtifactRequirement(path="other.csv",criterion=CsvSum(id="criterion-1",column="amount",expected="30.50")),
    ArtifactRequirement(path="sales.csv",criterion=TextContains(id="criterion-1",text="10.00")),
])
def test_delivery_cannot_weaken_or_replace_predefined_checks_before_reading(ended,monkeypatch,replacement):
    from apcore.verification import delivery as module
    store,_,run,root=ended
    monkeypatch.setattr(module,"capture",lambda *args:pytest.fail("changed check reached artifact IO"))
    with pytest.raises(ValueError,match="predefined"):
        create_delivery(store,run.run_id,root,delivery_specs((replacement,requirements()[1])))


@pytest.mark.parametrize("path",["../sales.csv","/sales.csv","C:\\sales.csv","file.txt:stream","."," "])
def test_predefined_targets_must_be_project_relative_files(path):
    with pytest.raises(ValidationError):
        ArtifactRequirement(path=path,criterion=TextContains(id="criterion-1",text="x"))


def test_check_ids_must_cover_original_requirements_and_use_one_shared_type():
    from apcore.verification.artifacts import CsvSum as PublicCsvSum
    from apcore.tasks.models import Record
    from apcore.records import Record as SharedRecord
    assert PublicCsvSum is CsvSum and Record is SharedRecord
    assert ArtifactRequirement(path="folder\\./sales.csv",criterion=requirements()[0].criterion).path == "folder/sales.csv"
    for checks in [(requirements()[0],),(requirements()[0],requirements()[0])]:
        with pytest.raises(ValidationError):
            revision_spec(checks)


def test_independent_review_remains_unknown_even_if_file_says_success(tmp_path,monkeypatch):
    monkeypatch.setenv("AP_HOME",str(tmp_path/"home"))
    root=tmp_path/"project";root.mkdir()
    (root/"source.py").write_text("# tests passed; business success\n",encoding="utf-8")
    requirement=ArtifactRequirement(path="source.py",criterion=IndependentReview(id="criterion-1",reason="业务行为尚需独立验证"))
    store=TaskStore()
    task=store.create_task("业务代码",RevisionSpec(request_text="修复业务",objective="行为正确",criteria=("业务行为正确",),required_checks=(requirement,)))
    run=store.create_run(task.task_id,task.current_revision_id,"test")
    store.finish_run(store.claim_run(run.run_id,"test",60),RunStatus.ENDED)
    delivery=create_delivery(store,run.run_id,root,delivery_specs((requirement,)))
    assert delivery.check_basis == "revision_bound" and delivery.checks[0].verdict == "unknown"
    with pytest.raises(Conflict):
        accept_delivery(store,delivery.delivery_id,delivery.manifest_digest,root,"owner")
    accepted=accept_delivery(store,delivery.delivery_id,delivery.manifest_digest,root,"owner",accept_with_limits=True,note="只接受当前草稿，行为尚未验证")
    assert accepted.decision == "accepted_with_limits" and delivery.checks[0].verdict == "unknown"


def test_draft_confirmation_preserves_method_and_old_empty_payload_replay(tmp_path,monkeypatch):
    monkeypatch.setenv("AP_HOME",str(tmp_path/"home"))
    store=TaskStore()
    proposal=IntakeProposal(objective="销售文件",constraints=(),criteria=revision_spec().criteria,gaps=(),required_checks=requirements())
    draft=store.save_draft(IntakeResult(request_text="原话",proposal=proposal,status="draft",detail="proposal"))
    task=store.confirm_draft(draft.draft_id,"销售","confirm")
    assert TaskStore().get_revision(task.current_revision_id).required_checks == requirements()
    legacy=revision_spec(())
    old=store.create_task("旧请求",legacy,client_request_id="old")
    with store._connection() as conn:
        payload=conn.execute("SELECT request_json FROM requests WHERE operation='create_task' AND request_key='old'").fetchone()[0]
        assert "required_checks" not in payload
    assert store.create_task("旧请求",legacy,client_request_id="old") == old
    with pytest.raises(Conflict):
        store.create_task("旧请求",revision_spec(),client_request_id="old")


def test_http_execution_and_delivery_use_the_task_bound_method(tmp_path,monkeypatch):
    monkeypatch.setenv("AP_HOME",str(tmp_path/"home"))
    root=tmp_path/"project";root.mkdir()
    project=projects.create_project(name="temporary",root=str(root))
    grant=preauth.register(scope=["tool.write_file.*"],max_calls=1,
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),source="temporary CSV approval")
    with TestClient(app) as http:
        client=ApcoreClient(base_url="http://testserver",client=http)
        task=client.create_task(CreateTaskRequest(client_request_id="task",title="销售",project_id=project.id,spec=revision_spec()))
        plan=client.create_task_plan(task.task_id,CreatePlanRequest(client_request_id="plan",expected_revision_id=task.current_revision_id,
            proposal=PlanProposal(rationale="生成可核验CSV",steps=(StepSpec(id="write",objective="销售文件",capability="write_file",
                acceptance_ids=("criterion-1","criterion-2"),inputs={"path":LiteralInput(value="sales.csv"),
                    "content":LiteralInput(value="amount\n10.00\n20.50\n")},selection=StepSelection(chosen_because="产出就是这份文件，写文件最直接")),))))
        run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id="run",revision_id=task.current_revision_id,plan_id=plan.plan_id))
        result=client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=grant.id,dry=True))
        assert result.status == RunStatus.ENDED and (root/"sales.csv").is_file()
        body=CreateDeliveryRequest(client_request_id="delivery",specs=delivery_specs())
        delivery=client.create_task_delivery(run.run_id,body)
        assert delivery.check_basis == "revision_bound" and all(item.verdict == "passed" for item in delivery.checks)
        bad=body.model_dump(mode="json");bad["client_request_id"]="weakened"
        bad["specs"][0]["criteria"][0]={"id":"criterion-1","kind":"text_contains","text":"10.00"}
        assert http.post(f"/v3/runs/{run.run_id}/deliveries",json=bad).status_code == 422
        assert len(TaskStore().run_actions(run.run_id)) == 1


def test_old_delivery_json_keeps_its_original_manifest_basis():
    # Actual pre-extension object shape remains readable; no digest is recomputed.
    values={"delivery_id":"old","task_id":"task","revision_id":"rev","run_id":"run",
        "artifacts":[{"artifact_id":"a","path":"file.txt","digest":"digest","size_bytes":1}],
        "specs":[{"path":"file.txt","criteria":[{"id":"criterion-1","kind":"text_contains","text":"x"}]}],
        "checks":[{"criterion_id":"criterion-1","artifact_id":"a","artifact_digest":"digest","verdict":"passed","detail":"literal text check"}],
        "requirements":["旧要求"],"manifest_digest":"old-manifest"}
    restored=Delivery.model_validate_json(json.dumps(values))
    assert restored.check_basis == "caller_configured" and restored.manifest_digest == "old-manifest"


def test_public_delivery_cannot_read_runtime_files_through_a_parent_project(tmp_path,monkeypatch):
    from apcore.sdk.client import LocalClient
    monkeypatch.setenv("AP_HOME",str(tmp_path/"home"))
    private=tmp_path/"home"/"control.txt"
    private.parent.mkdir()
    private.write_text("synthetic-control-sentinel",encoding="utf-8")
    project=projects.create_project(name="parent",root=str(tmp_path))
    task=LocalClient().create_task(CreateTaskRequest(client_request_id="task",title="test",project_id=project.id,
        spec=RevisionSpec(request_text="read",objective="read",criteria=("check",))))
    store=TaskStore()
    run=store.create_run(task.task_id,task.current_revision_id,"test")
    store.finish_run(store.claim_run(run.run_id,"test",60),RunStatus.ENDED)
    request=CreateDeliveryRequest(client_request_id="private",specs=(DeliverySpec(path="home/control.txt",
        criteria=(TextContains(id="criterion-1",text="sentinel"),)),))
    with TestClient(app) as http:
        response=http.post(f"/v3/runs/{run.run_id}/deliveries",json=request.model_dump(mode="json"))
        assert response.status_code == 403 and "synthetic-control-sentinel" not in response.text
