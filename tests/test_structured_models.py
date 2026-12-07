"""Real serialized provider requests with offline HTTP, including revoked binding."""
from datetime import datetime, timedelta, timezone
import json
import httpx
import pytest
from apcore import models, preauth
from apcore.execution.models import AuthorizedModel, ModelNotDispatched
from apcore.tasks.intake import interpret
from apcore.tasks.models import SourceRef


@pytest.fixture(autouse=True)
def isolated_runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "runtime"))
    monkeypatch.setenv("AP_TRACE", "0")


def approval():
    return preauth.register(scope=["model.m27"], max_calls=2, source="synthetic protocol test",
        expires_at=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat())


def test_intake_uses_provider_separation_and_keeps_authorization(monkeypatch):
    requests=[]
    proposal={"objective":"汇总销售额", "constraints":[], "criteria":["口径明确"],
        "gaps":[{"question":"USD应折算还是排除？", "strategy":"ask", "impact":"high", "reversible":False}],
        "non_goals":[],"required_checks":[]}
    def provider(request):
        body=json.loads(request.content);requests.append(body)
        text=json.dumps(proposal,ensure_ascii=False)
        if not body.get("reasoning_split"):
            text="<think>synthetic separate provider reasoning</think>"+text
        return httpx.Response(200,json={"id":"offline", "object":"chat.completion", "model":"MiniMax-M2.7",
            "choices":[{"index":0,"message":{"role":"assistant","content":text},"finish_reason":"stop"}],
            "usage":{"prompt_tokens":100,"completion_tokens":50,"total_tokens":150}})
    constructor=models.ChatOpenAI
    with httpx.Client(transport=httpx.MockTransport(provider)) as transport:
        monkeypatch.setattr(models,"ChatOpenAI",lambda **kw:constructor(http_client=transport,**kw))
        grant=approval();model=models.build_chat_model("m27",api_key="synthetic",base_url="https://offline.invalid/v1")
        result=interpret("汇总销售额。",(SourceRef(source_id="sales",location="fixture",excerpt="CNY和USD，无汇率"),),
            model=AuthorizedModel(model,"m27",grant.id),model_key="m27",task_id="synthetic-intake")
    assert result.status=="needs_decision"
    assert requests[0]["reasoning_split"] is True and requests[0]["thinking"]=={"type":"disabled"}
    assert preauth.get(grant.id).calls_used==1


def test_public_bind_cannot_remove_revoked_authorization():
    dispatched=[]
    def provider(request):
        dispatched.append(request)
        return httpx.Response(200,json={"id":"offline","object":"chat.completion","model":"MiniMax-M2.7",
            "choices":[{"index":0,"message":{"role":"assistant","content":"{}"},"finish_reason":"stop"}],
            "usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2}})
    with httpx.Client(transport=httpx.MockTransport(provider)) as transport:
        base=models.ChatOpenAI(model="MiniMax-M2.7",api_key="synthetic",base_url="https://offline.invalid/v1",http_client=transport,max_retries=0)
        grant=approval();bound=AuthorizedModel(base,"m27",grant.id).bind(extra_body={"reasoning_split":True})
        preauth.revoke(grant.id)
        with pytest.raises(ModelNotDispatched):
            bound.invoke("synthetic")
    assert dispatched==[]


def test_non_minimax_binding_does_not_send_provider_specific_option():
    class NonBindingModel:
        pass
    model = NonBindingModel()
    assert models.structured_model("qwen_coder_local", model) is model


def test_complete_json_in_a_length_limited_http_response_is_not_a_complete_draft(monkeypatch):
    from apcore import budget
    proposal={"objective":"summary", "constraints":[], "criteria":["correct"], "gaps":[]}
    dispatched=[]
    def provider(request):
        dispatched.append(request)
        return httpx.Response(200,json={"id":"truncated", "object":"chat.completion", "model":"MiniMax-M2.7",
            "choices":[{"index":0,"message":{"role":"assistant","content":json.dumps(proposal)},"finish_reason":"length"}],
            "usage":{"prompt_tokens":100,"completion_tokens":50,"total_tokens":150}})
    constructor=models.ChatOpenAI
    with httpx.Client(transport=httpx.MockTransport(provider)) as transport:
        monkeypatch.setattr(models,"ChatOpenAI",lambda **kw:constructor(http_client=transport,**kw))
        grant=approval();model=models.build_chat_model("m27",api_key="synthetic",base_url="https://offline.invalid/v1")
        result=interpret("summary",(),model=AuthorizedModel(model,"m27",grant.id),model_key="m27",task_id="truncated-intake")
    assert result.status=="unknown" and result.proposal is None
    assert result.detail=="response_truncated"
    assert len(dispatched)==1 and preauth.get(grant.id).calls_used==1
    assert budget.snapshot("truncated-intake")["spent"]["total_tokens"]==150
