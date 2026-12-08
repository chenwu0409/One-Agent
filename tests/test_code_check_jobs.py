"""Control evidence only: all subprocess results here are explicitly synthetic."""
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import pytest
from apcore import projects,preauth
from apcore.sdk.client import LocalClient
from apcore.tasks.store import TaskStore,Conflict
from apcore.tasks.models import RevisionSpec
from apcore.tasks.planning import PlanProposal,StepSpec,LiteralInput,StepSelection
from apcore.tasks.api_models import CreatePlanRequest,CreateRunRequest,ExecuteRunRequest
from apcore.criteria import ArtifactRequirement
from apcore.code_check_contracts import IsolatedProjectCheck
from apcore.verification.code_models import CreateCodeCheckRequest,CodeExecutionCapture,digest_json
from apcore.execution import isolated_checks


@pytest.fixture
def code_case(tmp_path,monkeypatch):
    monkeypatch.setenv("AP_HOME",str(tmp_path/"home"))
    root=tmp_path/"project";root.mkdir()
    project=projects.create_project(name="synthetic isolated job",root=str(root))
    store=TaskStore();client=LocalClient()
    method=IsolatedProjectCheck(id="criterion-1",profile="discount-cents-v1")
    task=store.create_task("discount",RevisionSpec(request_text="修复折扣精度",objective="按分交付",criteria=("独立金额检查",),
        required_checks=(ArtifactRequirement(path="discount.py",criterion=method),)),project_id=project.id)
    expiry=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
    tools=preauth.register(scope=["tool.write_file.*"],max_calls=1,expires_at=expiry,source="offline controlled fixture write only")
    plan=client.create_task_plan(task.task_id,CreatePlanRequest(client_request_id="plan",expected_revision_id=task.current_revision_id,
        proposal=PlanProposal(rationale="synthetic candidate only",steps=(StepSpec(id="write",objective="save",capability="write_file",
        acceptance_ids=("criterion-1",),inputs={"path":LiteralInput(value="discount.py"),"content":LiteralInput(value="def discounted_total(a,p): return '0.00'\n")},selection=StepSelection(chosen_because="产出就是这份文件，写文件最直接")),))))
    run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id="run",revision_id=task.current_revision_id,plan_id=plan.plan_id))
    client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=tools.id))
    grant=preauth.register(scope=["check.isolated.*"],max_calls=1,expires_at=expiry,source="offline synthetic checker response only")
    request=CreateCodeCheckRequest(client_request_id="check",expected_revision_id=task.current_revision_id,criterion_id="criterion-1",preauth_id=grant.id)
    monkeypatch.setattr(isolated_checks,"verify_runner",lambda expected:{"runner_digest":expected})
    return store,client,task,run,root,grant,request


def fake_capture(job_id,inputs,digest,verdict="passed"):
    count={"discount-cents-v1":5,"login-brand-v1":1,"login-brand-regression-v1":2}[inputs.method.profile]
    body={"status":"checked","verdict":verdict,"reason":"checks_recorded","tests_run":count,
        "failed_count":int(verdict=="failed"),"observations":[{"name":f"synthetic-{n}","passed":not(verdict=="failed" and n==0),"detail":"explicitly synthetic control evidence"} for n in range(count)],
        "stdout":"synthetic log","stderr":"","exit_code":0 if verdict=="passed" else 1,"screenshot_b64":None if inputs.method.profile=="discount-cents-v1" else "iVBORw0KGgo=",
        "browser_version":None if inputs.method.profile=="discount-cents-v1" else "synthetic-browser","memory_events":"oom 0\noom_kill 0\n","limits":{"memory_bytes":1073741824,"pids":128,"cpu":"100000 100000","timeout_seconds":60,"locked":True},
        "cleanup_confirmed":True,"profile":inputs.method.profile,"protocol":"isolated-check-v1",
        "input_digest":digest_json(inputs.worker_payload()),"runner_digest":digest}
    capture=CodeExecutionCapture(distribution="synthetic-test-distro",job_id=job_id,runner_digest=digest,input_digest=body["input_digest"],launcher_exit_code=0,
        stdout=json.dumps(body),stderr="",stop_sent=False,wrapper_timed_out=False,transport_error=None,received_at=datetime.now(timezone.utc))
    path=isolated_checks.response_path(job_id);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(capture.model_dump_json(),encoding="utf-8")
    return capture


def test_code_job_freezes_then_dispatches_once_and_keeps_private_bytes(code_case,monkeypatch):
    from apcore.verification import code_jobs
    store,_,task,run,_,grant,request=code_case;calls=[]
    def execute(job_id,inputs,digest,**kwargs):calls.append(job_id);return fake_capture(job_id,inputs,digest)
    monkeypatch.setattr(isolated_checks,"execute",execute)
    ticket=code_jobs.create_code_job(store,run.run_id,request)
    assert code_jobs.get_code_job(store,ticket.job_id).status=="queued" and calls==[]
    assert code_jobs.create_code_job(store,run.run_id,request)==ticket
    result=code_jobs.run_code_job(store,ticket.job_id)
    assert result.status=="checked" and result.result.verdict=="passed" and len(calls)==1
    assert "content_b64" not in result.model_dump_json() and "synthetic log" not in result.model_dump_json()
    assert preauth.get(grant.id).calls_used==1
    assert code_jobs.run_code_job(TaskStore(),ticket.job_id)==result and len(calls)==1


def test_changed_source_is_rejected_before_dispatch(code_case,monkeypatch):
    from apcore.verification import code_jobs
    store,_,_,run,root,grant,request=code_case
    ticket=code_jobs.create_code_job(store,run.run_id,request)
    (root/"discount.py").write_text("changed",encoding="utf-8")
    monkeypatch.setattr(isolated_checks,"execute",lambda *a,**k:pytest.fail("stale source dispatched"))
    with pytest.raises(Conflict):code_jobs.run_code_job(store,ticket.job_id)
    assert preauth.get(grant.id).calls_used==0


def test_response_saved_before_publication_resumes_without_another_process(code_case,monkeypatch):
    from apcore.verification import code_jobs
    store,_,_,run,_,grant,request=code_case;calls=[]
    class Crash(BaseException):pass
    def execute(job_id,inputs,digest,**kwargs):
        calls.append(job_id);fake_capture(job_id,inputs,digest);raise Crash()
    monkeypatch.setattr(isolated_checks,"execute",execute)
    ticket=code_jobs.create_code_job(store,run.run_id,request)
    with pytest.raises(Crash):code_jobs.run_code_job(store,ticket.job_id)
    monkeypatch.setattr(isolated_checks,"execute",lambda *a,**k:pytest.fail("saved response redispatched"))
    result=code_jobs.run_code_job(TaskStore(),ticket.job_id)
    assert result.status=="checked" and result.result.verdict=="passed" and len(calls)==1
    assert preauth.get(grant.id).calls_used==1


def test_wrong_response_input_is_unknown_and_never_retried(code_case,monkeypatch):
    from apcore.verification import code_jobs
    store,_,_,run,_,grant,request=code_case;calls=[]
    def execute(job_id,inputs,digest,**kwargs):
        calls.append(job_id);capture=fake_capture(job_id,inputs,digest)
        body=json.loads(capture.stdout);body["input_digest"]="a"*64
        capture=capture.model_copy(update={"stdout":json.dumps(body)})
        isolated_checks.response_path(job_id).write_text(capture.model_dump_json(),encoding="utf-8")
        return capture
    monkeypatch.setattr(isolated_checks,"execute",execute)
    ticket=code_jobs.create_code_job(store,run.run_id,request)
    result=code_jobs.run_code_job(store,ticket.job_id)
    assert result.status=="unknown" and result.result is None and len(calls)==1
    assert code_jobs.run_code_job(store,ticket.job_id)==result and len(calls)==1
    assert preauth.get(grant.id).calls_used==1


def test_stop_before_execution_has_no_reservation_or_process(code_case,monkeypatch):
    from apcore.verification import code_jobs
    store,_,_,run,_,grant,request=code_case
    monkeypatch.setattr(isolated_checks,"execute",lambda *a,**k:pytest.fail("canceled job dispatched"))
    ticket=code_jobs.create_code_job(store,run.run_id,request)
    stopped=code_jobs.stop_code_job(store,ticket.job_id)
    assert stopped.status=="canceled" and not stopped.dispatch_claimed
    assert code_jobs.run_code_job(store,ticket.job_id)==stopped and preauth.get(grant.id).calls_used==0


def test_actual_check_replaces_unknown_basis_without_rewriting_old_delivery(code_case,monkeypatch):
    from apcore.verification import code_jobs
    from apcore.verification.automatic import verify_predefined_delivery
    from apcore.verification.delivery import get_delivery,accept_delivery
    store,_,task,run,root,grant,request=code_case
    initial=verify_predefined_delivery(store,run.run_id)
    assert initial.verdict=="unknown"
    monkeypatch.setattr(isolated_checks,"execute",lambda job_id,inputs,digest,**kwargs:fake_capture(job_id,inputs,digest))
    ticket=code_jobs.create_code_job(store,run.run_id,request);code_jobs.run_code_job(store,ticket.job_id)
    actual=verify_predefined_delivery(store,run.run_id)
    assert actual.verdict=="passed" and actual.delivery_id!=initial.delivery_id
    delivery=get_delivery(store,actual.delivery_id)
    assert delivery.checks[0].code_evidence.job_id==ticket.job_id
    assert get_delivery(store,initial.delivery_id).checks[0].verdict=="unknown"
    assert accept_delivery(store,delivery.delivery_id,delivery.manifest_digest,root,"synthetic reviewer").decision=="accepted"
    (root/"discount.py").write_text("changed code",encoding="utf-8")
    changed=verify_predefined_delivery(store,run.run_id)
    assert changed.verdict=="unknown" and changed.delivery_id!=actual.delivery_id
    assert get_delivery(store,actual.delivery_id).checks[0].verdict=="passed"


def test_corrupted_private_check_evidence_cannot_be_accepted(code_case,monkeypatch):
    from apcore.verification import code_jobs
    from apcore.verification.automatic import verify_predefined_delivery
    from apcore.verification.delivery import get_delivery,accept_delivery
    store,_,_,run,root,_,request=code_case
    monkeypatch.setattr(isolated_checks,"execute",lambda job_id,inputs,digest,**kwargs:fake_capture(job_id,inputs,digest))
    ticket=code_jobs.create_code_job(store,run.run_id,request);code_jobs.run_code_job(store,ticket.job_id)
    result=verify_predefined_delivery(store,run.run_id);delivery=get_delivery(store,result.delivery_id)
    isolated_checks.response_path(ticket.job_id).write_text("corrupted",encoding="utf-8")
    with pytest.raises(Conflict):accept_delivery(store,delivery.delivery_id,delivery.manifest_digest,root,"synthetic reviewer")
    assert verify_predefined_delivery(store,run.run_id).verdict=="unknown"


def test_http_and_both_sdks_share_code_check_state_without_private_inputs(code_case,monkeypatch):
    from starlette.testclient import TestClient
    from apcore.api import app
    from apcore.sdk.client import ApcoreClient
    store,local,_,run,_,_,request=code_case;calls=[]
    def execute(job_id,inputs,digest,**kwargs):calls.append(job_id);return fake_capture(job_id,inputs,digest)
    monkeypatch.setattr(isolated_checks,"execute",execute)
    with TestClient(app) as http:
        remote=ApcoreClient(base_url="http://testserver",client=http)
        response=http.post(f"/v3/runs/{run.run_id}/isolated-checks",json=request.model_dump(mode="json"))
        assert response.status_code==201
        job_id=response.json()["job_id"]
        assert local.get_code_check_job(job_id)==remote.get_code_check_job(job_id)
        assert len(remote.list_code_check_jobs(run.run_id))==1 and calls==[]
        checked=remote.run_code_check_job(job_id)
        assert checked.status=="checked" and len(calls)==1
        assert local.get_code_check_job(job_id)==checked
        assert remote.get_automatic_verification(run.run_id).verdict=="passed"
        assert "content_b64" not in http.get(f"/v3/isolated-checks/{job_id}").text
        logs=remote.get_code_check_logs(job_id)
        assert logs.stdout=="synthetic log" and logs.result_digest==checked.result.result_digest
        assert http.get(f"/v3/isolated-checks/{job_id}/screenshot").status_code==404
        assert remote.stop_code_check_job(job_id)==checked


def test_authored_regression_delivery_freezes_dynamic_test_version(code_case,monkeypatch):
    import hashlib
    from apcore.criteria import ArtifactRequirement
    from apcore.code_check_contracts import IsolatedProjectCheck,BoundCheckFile
    from apcore.tasks.models import RevisionSpec
    from apcore.tasks.planning import PlanProposal,StepSpec,LiteralInput,StepSelection
    from apcore.tasks.api_models import CreatePlanRequest,CreateRunRequest,ExecuteRunRequest
    from apcore.verification.code_models import CreateCodeCheckRequest
    from apcore.verification.delivery import accept_delivery
    store,client,task,_,root,grant,_=code_case
    brand=b'{"login_button_color":"#0066cc"}';(root/"brand.json").write_bytes(brand)
    (root/"login-test.json").write_text('{"cases":[{"selector":"#login-submit","property":"backgroundColor","equals":"rgb(0, 102, 204)"}]}',encoding="utf-8")
    method=IsolatedProjectCheck(id="criterion-1",profile="login-brand-regression-v1",support_files=(BoundCheckFile(path="brand.json",expected_digest=hashlib.sha256(brand).hexdigest()),),regression_test_path="login-test.json")
    revision=store.revise(task.task_id,task.current_revision_id,RevisionSpec(request_text="synthetic regression",objective="actual version binding",criteria=("browser regression",),required_checks=(ArtifactRequirement(path="login.html",criterion=method),)),client_request_id="regression")
    permission=preauth.register(scope=["tool.write_file.*"],max_calls=1,expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),source="synthetic html fixture")
    plan=client.create_task_plan(task.task_id,CreatePlanRequest(client_request_id="regression",expected_revision_id=revision.revision_id,proposal=PlanProposal(rationale="synthetic",steps=(StepSpec(id="save",objective="fixture",capability="write_file",acceptance_ids=("criterion-1",),inputs={"path":LiteralInput(value="login.html"),"content":LiteralInput(value="<button id='login-submit'>login</button>")},selection=StepSelection(chosen_because="产出就是这份文件，写文件最直接")),))))
    run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id="regression",revision_id=revision.revision_id,plan_id=plan.plan_id));client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=permission.id))
    monkeypatch.setattr(isolated_checks,"execute",lambda job_id,inputs,digest,**kwargs:fake_capture(job_id,inputs,digest))
    ticket=client.create_code_check_job(run.run_id,CreateCodeCheckRequest(client_request_id="regression",expected_revision_id=revision.revision_id,criterion_id="criterion-1",preauth_id=grant.id));client.run_code_check_job(ticket.job_id)
    delivery=client.get_task_delivery(client.get_automatic_verification(run.run_id).delivery_id)
    assert {i.path for i in delivery.checks[0].input_artifacts}=={"brand.json","login-test.json"}
    assert accept_delivery(store,delivery.delivery_id,delivery.manifest_digest,root,"synthetic reviewer").decision=="accepted"
    (root/"login-test.json").write_text('{"cases":[]}',encoding="utf-8")
    with pytest.raises(Conflict):accept_delivery(store,delivery.delivery_id,delivery.manifest_digest,root,"synthetic reviewer")
    assert client.get_automatic_verification(run.run_id).delivery_id==delivery.delivery_id  # historic read


def test_concurrent_run_claim_does_not_dispatch_twice(code_case,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from apcore.verification import code_jobs
    store,_,_,run,_,grant,request=code_case;entered=Event();release=Event();calls=[]
    def execute(job_id,inputs,digest,**kwargs):
        calls.append(job_id);entered.set();assert release.wait(10);return fake_capture(job_id,inputs,digest)
    monkeypatch.setattr(isolated_checks,"execute",execute)
    ticket=code_jobs.create_code_job(store,run.run_id,request)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first=pool.submit(code_jobs.run_code_job,store,ticket.job_id)
        try:
            assert entered.wait(10)
            assert code_jobs.run_code_job(TaskStore(),ticket.job_id).status=="running"
        finally:release.set()
        assert first.result(timeout=15).status=="checked"
    assert len(calls)==1 and preauth.get(grant.id).calls_used==1


def test_preserved_file_violation_cannot_be_hidden_by_passing_code_check(code_case,monkeypatch):
    import hashlib
    from apcore.criteria import ArtifactRequirement
    from apcore.code_check_contracts import IsolatedProjectCheck,BoundCheckFile
    from apcore.tasks.models import RevisionSpec
    from apcore.tasks.planning import PlanProposal,StepSpec,LiteralInput,StepSelection
    from apcore.tasks.api_models import CreatePlanRequest,CreateRunRequest,ExecuteRunRequest
    from apcore.verification.code_models import CreateCodeCheckRequest
    from apcore.verification.automatic import verify_predefined_delivery
    from apcore.verification.delivery import accept_delivery
    store,client,task,_,root,grant,_=code_case
    (root/"unrelated.html").write_bytes(b"untouched")
    method=IsolatedProjectCheck(id="criterion-1",profile="discount-cents-v1",allowed_write_paths=("discount.py",),preserved_files=(BoundCheckFile(path="unrelated.html",expected_digest=hashlib.sha256(b"untouched").hexdigest()),))
    rev=store.revise(task.task_id,task.current_revision_id,RevisionSpec(request_text="only repair discount; unrelated page must not change",objective="bounded repair",criteria=("correct behavior and no unrelated changes",),required_checks=(ArtifactRequirement(path="discount.py",criterion=method),)),client_request_id="preserved")
    permission=preauth.register(scope=["tool.write_file.*"],max_calls=1,expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),source="synthetic protected-file fixture")
    plan=client.create_task_plan(task.task_id,CreatePlanRequest(client_request_id="protected",expected_revision_id=rev.revision_id,proposal=PlanProposal(rationale="synthetic",steps=(StepSpec(id="save",objective="fixture",capability="write_file",acceptance_ids=("criterion-1",),inputs={"path":LiteralInput(value="discount.py"),"content":LiteralInput(value="def discounted_total(a,p): return '0.00'\n")},selection=StepSelection(chosen_because="产出就是这份文件，写文件最直接")),))))
    run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id="protected",revision_id=rev.revision_id,plan_id=plan.plan_id));client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=permission.id))
    monkeypatch.setattr(isolated_checks,"execute",lambda job_id,inputs,digest,**kwargs:fake_capture(job_id,inputs,digest))
    ticket=client.create_code_check_job(run.run_id,CreateCodeCheckRequest(client_request_id="protected",expected_revision_id=rev.revision_id,criterion_id="criterion-1",preauth_id=grant.id));client.run_code_check_job(ticket.job_id)
    original=verify_predefined_delivery(store,run.run_id);assert original.verdict=="passed"
    delivery=client.get_task_delivery(original.delivery_id)
    assert any(item.path=="unrelated.html" for item in delivery.checks[0].input_artifacts)
    (root/"unrelated.html").write_text("BROKEN UNRELATED PAGE",encoding="utf-8")
    changed=verify_predefined_delivery(store,run.run_id)
    assert changed.verdict=="failed" and changed.delivery_id!=original.delivery_id
    with pytest.raises(Conflict):accept_delivery(store,delivery.delivery_id,delivery.manifest_digest,root,"synthetic reviewer")
    assert client.get_task_delivery(original.delivery_id).checks[0].verdict=="passed"


@pytest.mark.parametrize("legacy_receipts", [False,True])
def test_actual_write_outside_declared_scope_is_rejected_or_failed(code_case,monkeypatch,legacy_receipts):
    from apcore.code_check_contracts import IsolatedProjectCheck
    from apcore.criteria import ArtifactRequirement
    from apcore.tasks.models import RevisionSpec
    from apcore.tasks.api_models import CreatePlanRequest,CreateRunRequest,ExecuteRunRequest
    from apcore.tasks.planning import PlanProposal,StepSpec,LiteralInput,StepSelection
    from apcore.verification.automatic import verify_predefined_delivery
    store,client,task,_,root,_,_=code_case
    if legacy_receipts:
        from apcore.execution import tools as gateway
        monkeypatch.setattr(gateway,"_check_declared_write_scope",lambda *args:None)  # explicit old-receipt fixture, not a production bypass
    method=IsolatedProjectCheck(id="criterion-1",profile="discount-cents-v1",allowed_write_paths=("discount.py",))
    rev=store.revise(task.task_id,task.current_revision_id,RevisionSpec(request_text="only discount.py",objective="scope",criteria=("business and no other writes",),required_checks=(ArtifactRequirement(path="discount.py",criterion=method),)),client_request_id="write-scope")
    permission=preauth.register(scope=["tool.write_file.*"],max_calls=2,expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),source="synthetic intentionally overbroad grant; verifier must still inspect task scope")
    steps=tuple(StepSpec(id=str(n),objective="synthetic injected write",capability="write_file",acceptance_ids=("criterion-1",),inputs={"path":LiteralInput(value=name),"content":LiteralInput(value="synthetic content")},selection=StepSelection(chosen_because="产出就是这份文件，写文件最直接")) for n,name in enumerate(("discount.py","unexpected.txt")))
    plan=client.create_task_plan(task.task_id,CreatePlanRequest(client_request_id="write-scope",expected_revision_id=rev.revision_id,proposal=PlanProposal(rationale="injected scope violation",steps=steps)))
    run=client.queue_task_run(task.task_id,CreateRunRequest(client_request_id="write-scope",revision_id=rev.revision_id,plan_id=plan.plan_id))
    if not legacy_receipts:
        from apcore.service import ServiceError
        with pytest.raises(ServiceError,match="declared file scope"):
            client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=permission.id))
        assert not (root/"unexpected.txt").exists()
        assert client.get_task_run(run.run_id).status.value in {"waiting_decision","recovering"}
        assert preauth.get(permission.id).calls_used==1
        assert not client.list_code_check_jobs(run.run_id)
        return
    client.execute_task_run(run.run_id,ExecuteRunRequest(preauth_id=permission.id))
    result=verify_predefined_delivery(store,run.run_id)
    assert (root/"unexpected.txt").exists() and result.verdict=="failed"
    delivery=client.get_task_delivery(result.delivery_id)
    assert delivery.checks[0].checker_version=="write-scope-v1"
    assert not client.list_code_check_jobs(run.run_id)
