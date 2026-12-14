"""上游繁忙要自动重试；重试也没用的错不重试（契约 v27 第 27.5 节）。

守三件事：

1. **服务商那边过载（529）／限流**——服务商明确回了"我很忙"，这次请求没被处理，
   等一等再发往往就成了，不该把主人的一轮直接判死；
2. **鉴权不对、请求本身有问题**——重试多少次都一样，不许白花钱；
3. **超时与断线**——结果**未知**（服务商可能已经收到、已经在跑、已经计费），
   重发就是重复扣费、重复干活，所以**不重试**。
4. 重试用完仍失败时，对外那句话要说清是**服务商那边忙**、已经重试过几次，
   不许把服务商的错说成主人的错。
"""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage

from apcore import modelcall


class Flaky:
    """前 failures 次报这个错，之后成功。"""

    def __init__(self, error_text: str, failures: int = 99):
        self.error_text = error_text
        self.failures = failures
        self.calls = 0

    def invoke(self, payload):
        self.calls += 1
        if self.calls <= self.failures:
            raise RuntimeError(self.error_text)
        return AIMessage(content="好了")


@pytest.fixture()
def fast_retry(monkeypatch, tmp_path):
    """退避时间设为 0：测试不等真时间，但重试逻辑照走。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path))
    monkeypatch.setattr(modelcall.rl, "gate", lambda model: {"allowed": True})
    monkeypatch.setattr(
        modelcall, "limits",
        lambda: {"model_call_retry_attempts": 3, "model_call_retry_delay": 0},
    )


def test_upstream_overload_is_retried_until_it_works(fast_retry):
    model = Flaky("Error code: 529 - 当前模型负载过载，请稍后重试", failures=2)
    outcome = modelcall.call_model(key="m27", model=model, payload=[], thread_id="t")
    assert outcome.ok, "上游过载重试一次就该成，不该把这一轮判死"
    assert model.calls == 3


def test_auth_failure_is_not_retried(fast_retry):
    model = Flaky("Error code: 401 - Unauthorized", failures=99)
    outcome = modelcall.call_model(key="m27", model=model, payload=[], thread_id="t")
    assert not outcome.ok
    assert outcome.kind == modelcall.KIND_AUTH
    assert model.calls == 1, "鉴权不对重试没用，不许白花钱"


def test_bad_request_is_not_retried(fast_retry):
    model = Flaky("Error code: 400 - invalid request", failures=99)
    outcome = modelcall.call_model(key="m27", model=model, payload=[], thread_id="t")
    assert not outcome.ok
    assert model.calls == 1, "请求本身有问题，重发多少次都一样"


def test_overload_after_retries_says_it_is_the_provider(fast_retry):
    model = Flaky("Error code: 529 - 当前模型负载过载，请稍后重试", failures=99)
    outcome = modelcall.call_model(key="m27", model=model, payload=[], thread_id="t")
    assert not outcome.ok
    assert outcome.kind == modelcall.KIND_OVERLOAD
    assert model.calls == 3
    assert "已自动重试 2 次" in outcome.detail
    assert "繁忙" in outcome.detail


def test_provider_rate_limit_is_retried_but_not_blamed_on_the_tenant(fast_retry):
    model = Flaky("Error code: 429 - too many requests", failures=1)
    outcome = modelcall.call_model(key="m27", model=model, payload=[], thread_id="t")
    assert outcome.ok
    assert model.calls == 2
    assert "本租户的调用额度" not in outcome.detail


def test_timeout_is_not_retried_because_the_result_is_unknown(fast_retry):
    """超时的结果未知：重发可能重复扣费、重复干活，所以不重试。"""
    model = Flaky("TimeoutError: possibly dispatched", failures=99)
    outcome = modelcall.call_model(key="m27", model=model, payload=[], thread_id="t")
    assert not outcome.ok
    assert outcome.kind == modelcall.KIND_TIMEOUT
    assert model.calls == 1, "结果未知时重发就是重复扣费，不许重试"


def test_graph_says_the_provider_is_busy_not_the_owner(fast_retry):
    """对外那句要说清是服务商那边繁忙。"""
    from apcore.graph import _stop_patch

    outcome = modelcall.CallOutcome(
        ok=False,
        kind=modelcall.KIND_OVERLOAD,
        detail="模型服务当前繁忙（上游过载），已自动重试 2 次仍未成功。",
        model="m27",
    )
    patch = _stop_patch({"model_errors": 0}, outcome)
    text = patch["messages"][0].content
    assert "服务商" in text
    assert "从断点续跑" in text
