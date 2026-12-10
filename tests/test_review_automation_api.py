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
from apcore.verification.automation_models import CreateReviewAutomationRequest
from test_semantic_review_input import material
from test_semantic_review_jobs import grant,response


def test_api_and_sdks_share_config_without_implicit_dispatch(material,monkeypatch):
    store,task,run,_,_,_=material
    model=ScriptedChatModel(script=[response()])
    monkeypatch.setattr(review_jobs,"build_chat_model",lambda _:model)
    body=CreateReviewAutomationRequest(client_request_id="api",expected_revision_id=task.current_revision_id,
        criterion_ids=("criterion-1",),model_key="m27",preauth_id=grant().id,max_model_calls=2)
    local=LocalClient()
    with TestClient(app) as http:
        remote=ApcoreClient(base_url="http://testserver",client=http)
        config=remote.create_review_automation(task.task_id,body)
        assert local.create_review_automation(task.task_id,body)==config
        assert remote.get_review_automation(config.automation_id)==config
        assert remote.list_review_automations(task.task_id)==local.list_review_automations(task.task_id)==(config,)
        assert model.cursor==0
        assert http.post(f"/v3/review-automations/{config.automation_id}/advance",json={"max_model_calls":100}).status_code==422
        assert http.post(f"/v3/tasks/{task.task_id}/review-automations",json={**body.model_dump(mode="json"),"max_model_calls":"2"}).status_code==422
        actual=remote.advance_review_automation(config.automation_id)
        assert actual.reason_code=="verification_passed" and model.cursor==1
        assert remote.get_automatic_verification(run.run_id).verdict=="passed"
        assert local.advance_review_automation(config.automation_id)==actual and model.cursor==1
        assert remote.stop_review_automation(config.automation_id).status=="stopped"
        assert local.advance_review_automation(config.automation_id).status=="stopped" and model.cursor==1
        schema=http.get("/openapi.json").json()
        assert schema["paths"]["/v3/tasks/{task_id}/review-automations"]["post"]["operationId"]=="createReviewAutomation"
        assert schema["components"]["schemas"]["ReviewAutomation"]["properties"]["max_model_calls"]["maximum"]==20


def test_read_scope_tenant_isolation_and_unknown_inputs(material):
    _,task,_,_,_,_=material
    body=CreateReviewAutomationRequest(client_request_id="permission",expected_revision_id=task.current_revision_id,
        criterion_ids=("criterion-1",),model_key="m27",preauth_id=grant().id,max_model_calls=2,dry=True)
    reader=Identity(tenant_id="default",principal="reader",scopes=frozenset({"read",contract.SCOPE_APPROVE}))
    with pytest.raises(TenantError):
        service.create_review_automation(task.task_id,body,reader)
    config=LocalClient().create_review_automation(task.task_id,body)
    assert service.get_review_automation(config.automation_id,reader)==config
    with pytest.raises(TenantError):
        service.advance_review_automation(config.automation_id,reader)
    with pytest.raises(ServiceError):
        LocalClient(tenant="other").get_review_automation(config.automation_id)
    with TestClient(app) as http:
        assert http.post(f"/v3/tasks/{task.task_id}/review-automations",json={**body.model_dump(mode="json"),"automation_id":"forged"}).status_code==422
