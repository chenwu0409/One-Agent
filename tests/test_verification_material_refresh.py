"""M1 DATA-04: current verification must not reuse a different artifact version."""
import json
import os
import subprocess
import sys
from pathlib import Path
import pytest
from apcore.tasks.api_models import SuperviseRunRequest
from apcore.tasks.store import Conflict,TaskStore
from apcore.verification.automatic import verify_predefined_delivery,get_automatic_verification
from apcore.verification.delivery import get_delivery,accept_delivery,list_deliveries
from test_automatic_verification import factory


def test_public_supervision_rechecks_changed_data_and_keeps_original_evidence(factory):
    store,client,task,run,root,auth=factory()
    client.supervise_task_run(run.run_id,SuperviseRunRequest(client_request_id="first"))
    original=client.get_automatic_verification(run.run_id)
    assert original.verdict=="passed"
    root.joinpath("sales.csv").write_text("amount\n10.00\n22.50\n",encoding="utf-8")
    client.supervise_task_run(run.run_id,SuperviseRunRequest(client_request_id="check-new-material"))
    current=client.get_automatic_verification(run.run_id)
    assert current.verdict=="failed" and current.delivery_id!=original.delivery_id
    assert get_delivery(store,original.delivery_id).checks[0].verdict=="passed"
    assert get_delivery(store,current.delivery_id).checks[0].detail=="sum=32.50"
    with pytest.raises(Conflict):
        accept_delivery(store,original.delivery_id,get_delivery(store,original.delivery_id).manifest_digest,root,"owner")
    assert len(store.run_actions(run.run_id))==1


def test_missing_artifact_can_be_explicitly_reverified_after_it_is_restored(factory):
    store,_,_,run,root,_=factory()
    path=root/"sales.csv";original=path.read_bytes();path.unlink()
    missing=verify_predefined_delivery(store,run.run_id)
    assert missing.status=="blocked"
    path.write_bytes(original)
    restored=verify_predefined_delivery(store,run.run_id)
    assert restored.verdict=="passed" and restored.verification_id!=missing.verification_id


def test_changed_control_evidence_cannot_hide_behind_a_previous_pass(factory):
    store,_,_,run,_,_=factory()
    passed=verify_predefined_delivery(store,run.run_id)
    receipt=Path(store.run_actions(run.run_id)[0].receipt_ref);raw=receipt.read_bytes()
    receipt.write_bytes(b"corrupt receipt")
    blocked=verify_predefined_delivery(store,run.run_id)
    assert blocked.status=="blocked" and blocked.reason_code=="receipt_changed"
    receipt.write_bytes(raw)
    restored=verify_predefined_delivery(store,run.run_id)
    assert restored==passed and get_automatic_verification(store,run.run_id)==passed


def test_process_restart_rechecks_new_material_without_reexecuting_business(factory):
    store,_,task,run,root,_=factory()
    first=verify_predefined_delivery(store,run.run_id)
    root.joinpath("sales.csv").write_text("amount\n10.00\n22.50\n",encoding="utf-8")
    code='''import sys
from apcore.sdk.client import LocalClient
from apcore.tasks.api_models import SuperviseRunRequest
client=LocalClient()
client.supervise_task_run(sys.argv[1],SuperviseRunRequest(client_request_id="after-restart"))
print(client.get_automatic_verification(sys.argv[1]).model_dump_json())
'''
    child=subprocess.run([sys.executable,"-c",code,run.run_id],capture_output=True,text=True,
        encoding="utf-8",timeout=45,env={**os.environ,"PYTHONUTF8":"1"})
    assert child.returncode==0,child.stderr
    result=json.loads(child.stdout.strip().splitlines()[-1])
    assert result["task_id"]==task.task_id and result["verdict"]=="failed"
    assert result["delivery_id"]!=first.delivery_id and len(store.run_actions(run.run_id))==1


def test_legacy_v1_remains_readable_but_does_not_override_new_material(factory):
    store,_,_,run,root,_=factory()
    original=verify_predefined_delivery(store,run.run_id)
    legacy=original.model_copy(update={"evidence_basis":None})
    with store._connection(write=True) as conn:
        store._remember(conn,"automatic_verification:"+run.run_id,"v1","{}",legacy)
        conn.execute("DELETE FROM records WHERE id=?",("verification-head:"+run.run_id,))
    assert get_automatic_verification(store,run.run_id)==legacy
    root.joinpath("sales.csv").write_text("amount\n10.00\n22.50\n",encoding="utf-8")
    current=verify_predefined_delivery(TaskStore(),run.run_id)
    assert current.verdict=="failed" and get_automatic_verification(store,run.run_id)==current
    with store._connection() as conn:
        assert store._replay(conn,"automatic_verification:"+run.run_id,"v1","{}",type(original))==legacy
    assert get_delivery(store,legacy.delivery_id).checks[0].verdict=="passed"


def test_material_change_during_cached_selection_does_not_publish_old_pass(factory,monkeypatch):
    from apcore.criteria import ArtifactRequirement,CsvSum
    from apcore.verification import artifacts
    store,_,_,run,root,_=factory(checks=(ArtifactRequirement(path="sales.csv",
        criterion=CsvSum(id="criterion-1",column="amount",expected="30.50")),))
    verify_predefined_delivery(store,run.run_id)
    original=artifacts.capture;reads=[]
    def changed(*args,**kwargs):
        result=original(*args,**kwargs)
        reads.append(True)
        if len(reads)==1:
            root.joinpath("sales.csv").write_text("amount\n10.00\n22.50\n",encoding="utf-8")
        return result
    monkeypatch.setattr(artifacts,"capture",changed)
    with pytest.raises(Conflict,match="changed"):
        verify_predefined_delivery(store,run.run_id)


def test_mixed_review_rechecks_rule_file_even_when_semantic_material_is_unchanged(tmp_path,monkeypatch):
    from apcore import projects
    from apcore.criteria import ArtifactRequirement,CsvSum,SemanticReview
    from apcore.fake import ScriptedChatModel
    from apcore.tasks.models import RevisionSpec,RunStatus
    from apcore.verification.semantic_models import CreateReviewJobRequest
    from apcore.verification.review_jobs import create_review_job,run_review_job
    from langchain_core.messages import AIMessage
    from datetime import datetime,timedelta,timezone
    from apcore import preauth
    monkeypatch.setenv("AP_HOME",str(tmp_path/"home"))
    root=tmp_path/"project";root.mkdir()
    root.joinpath("report.txt").write_text("provided report",encoding="utf-8")
    root.joinpath("sales.csv").write_text("amount\n10.00\n20.50\n",encoding="utf-8")
    project=projects.create_project(name="mixed material",root=str(root))
    store=TaskStore();task=store.create_task("mixed",RevisionSpec(request_text="verify report and amounts",objective="correct artifacts",
        criteria=("report is assessed","sum is 30.50"),required_checks=(
            ArtifactRequirement(path="report.txt",criterion=SemanticReview(id="criterion-1",rubric=("Assess report",))),
            ArtifactRequirement(path="sales.csv",criterion=CsvSum(id="criterion-2",column="amount",expected="30.50")))),project_id=project.id)
    run=store.create_run(task.task_id,task.current_revision_id,"test")
    store.finish_run(store.claim_run(run.run_id,"test",60),RunStatus.ENDED)
    auth=preauth.register(scope=["model.m27"],max_calls=2,source="synthetic review",
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
    ticket=create_review_job(store,run.run_id,CreateReviewJobRequest(client_request_id="review",expected_revision_id=task.current_revision_id,
        criterion_id="criterion-1",model_key="m27",preauth_id=auth.id))
    model=ScriptedChatModel(script=[AIMessage(content=json.dumps({"items":[{"rubric_id":"rubric-1","verdict":"passed",
        "reason":"synthetic material comparison","citations":[{"document_id":"artifact","quote":"provided report"}]}]}))])
    run_review_job(store,ticket.job_id,model_factory=lambda _:model)
    first=verify_predefined_delivery(store,run.run_id)
    assert first.verdict=="passed"
    root.joinpath("sales.csv").write_text("amount\n10.00\n22.50\n",encoding="utf-8")
    current=verify_predefined_delivery(store,run.run_id)
    assert current.verdict=="failed" and current.evidence_basis!=first.evidence_basis
    assert current.review_job_ids==first.review_job_ids==(ticket.job_id,) and model.cursor==1
