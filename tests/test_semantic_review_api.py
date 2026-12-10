import pytest
from starlette.testclient import TestClient

from apcore import contract
from apcore.api import app
from apcore.fake import ScriptedChatModel
from apcore.sdk.client import ApcoreClient,LocalClient
from apcore.service import ServiceError
from apcore.tasks import service
from apcore.tenancy import Identity,TenantError
from apcore.verification import review_jobs
from apcore.verification.semantic_models import CreateReviewJobRequest
from test_semantic_review_input import material
from test_semantic_review_jobs import grant,response


def test_http_and_both_sdks_create_query_run_and_publish_actual_delivery(material,monkeypatch):
    store,task,run,root,_,_ = material
    approval = grant()
    request = CreateReviewJobRequest(client_request_id="api-create",expected_revision_id=task.current_revision_id,
        criterion_id="criterion-1",model_key="m27",preauth_id=approval.id)
    original = review_jobs.run_review_job
    model = ScriptedChatModel(script=[response()])
    monkeypatch.setattr(review_jobs,"run_review_job",lambda store,job_id:original(store,job_id,model_factory=lambda _:model))
    local = LocalClient()
    with TestClient(app) as http:
        remote = ApcoreClient(base_url="http://testserver",client=http)
        ticket = remote.create_review_job(run.run_id,request)
        assert remote.create_review_job(run.run_id,request) == local.create_review_job(run.run_id,request) == ticket
        assert remote.get_review_job(ticket.job_id).status == "queued" and model.cursor == 0
        assert len(local.list_review_jobs(run.run_id)) == 1 and model.cursor == 0
        completed = remote.run_review_job(ticket.job_id)
        assert completed.verdict == "passed" and completed.status == "reviewed"
        assert remote.run_review_job(ticket.job_id) == local.run_review_job(ticket.job_id) == completed
        assert model.cursor == 1
        verification = remote.get_automatic_verification(run.run_id)
        assert verification.verdict == "passed" and verification.review_job_ids == (ticket.job_id,)
        delivery = remote.get_task_delivery(verification.delivery_id)
        assert delivery.checks[0].semantic_evidence.job_id == ticket.job_id
        assert remote.get_review_job(ticket.job_id) == local.get_review_job(ticket.job_id)
        assert remote.list_review_jobs(run.run_id) == local.list_review_jobs(run.run_id)


def test_write_requires_run_scope_and_tenant_cannot_read_other_review(material):
    _,task,run,_,_,_ = material
    approval = grant()
    request = CreateReviewJobRequest(client_request_id="permission",expected_revision_id=task.current_revision_id,
        criterion_id="criterion-1",model_key="m27",preauth_id=approval.id,dry=True)
    readonly = Identity(tenant_id="default",principal="reader",scopes=frozenset({"read",contract.SCOPE_APPROVE}))
    with pytest.raises(TenantError):
        service.create_review_job(run.run_id,request,readonly)
    owner = LocalClient()
    ticket = owner.create_review_job(run.run_id,request)
    assert service.get_review_job(ticket.job_id,readonly).status == "queued"
    with pytest.raises(TenantError):
        service.run_review_job(ticket.job_id,readonly)
    with pytest.raises(ServiceError):
        LocalClient(tenant="other").get_review_job(ticket.job_id)
    stopped = owner.stop_review_job(ticket.job_id)
    assert stopped.status == "canceled" and owner.run_review_job(ticket.job_id) == stopped


def test_http_rejects_configuration_override_on_run_and_exposes_generated_schema(material):
    _,task,run,_,_,_ = material
    approval = grant()
    body = dict(client_request_id="strict",expected_revision_id=task.current_revision_id,
        criterion_id="criterion-1",model_key="m27",preauth_id=approval.id,dry=True)
    with TestClient(app) as http:
        created = http.post(f"/v3/runs/{run.run_id}/review-jobs",json=body)
        assert created.status_code == 201
        identity = created.json()["job_id"]
        assert http.post(f"/v3/review-jobs/{identity}/run",json={"model_key":"different"}).status_code == 422
        assert http.post(f"/v3/runs/{run.run_id}/review-jobs",json=body | {"policy":{"max_attempts":99}}).status_code == 422
        assert http.post(f"/v3/runs/{run.run_id}/review-jobs",json=body | {"dry":"false"}).status_code == 422
        result = http.post(f"/v3/review-jobs/{identity}/run",json={})
        assert result.status_code == 200 and result.json()["verdict"] == "unknown"
        schema = http.get("/openapi.json").json()
        assert schema["paths"]["/v3/review-jobs/{job_id}/run"]["post"]["operationId"] == "runReviewJob"
        assert "SemanticReview" in schema["components"]["schemas"]
        assert "SemanticEvidenceRef" in schema["components"]["schemas"]
