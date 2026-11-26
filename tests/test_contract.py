"""接口契约回归集。

守住一件事：**对外契约只有一份**。
请求、响应、错误、事件的状态机都在 `apcore/contract.py` 里定义，
HTTP 层、对外 SDK、Web 控制台都按它来——三处不许各写一套。
"""
from __future__ import annotations

import pytest

from apcore import contract


def test_version_is_declared():
    assert contract.CONTRACT_VERSION == "v1"
    resp = contract.RunResponse(run_id="r", thread_id="t", status="running")
    assert resp.contract_version == "v1"


def test_status_machine_is_closed():
    """状态就这四个，不允许长出第五个。"""
    assert set(contract.STATUSES) == {
        "running",
        "waiting_approval",
        "done",
        "failed",
    }


def test_error_codes_map_to_http_status():
    assert contract.error_status(contract.ERROR_UNAUTHENTICATED) == 401
    assert contract.error_status(contract.ERROR_FORBIDDEN) == 403
    assert contract.error_status(contract.ERROR_NOT_FOUND) == 404
    assert contract.error_status(contract.ERROR_CONFLICT) == 409
    assert contract.error_status(contract.ERROR_NEEDS_APPROVAL) == 409
    assert contract.error_status(contract.ERROR_INVALID) == 400
    assert contract.error_status(contract.ERROR_UPSTREAM) == 502
    # 未知错误码不能变成 500，要有一个保守默认值
    assert contract.error_status("some_new_code") == 400


def test_error_body_carries_version():
    body = contract.error_body(contract.ERROR_NOT_FOUND, "没有这个东西")
    assert body["error"] == "not_found"
    assert body["message"] == "没有这个东西"
    assert body["contract_version"] == contract.CONTRACT_VERSION


def test_run_request_rejects_empty_task():
    with pytest.raises(Exception):
        contract.RunRequest(task="")


def test_approval_decision_only_accepts_two_values():
    assert contract.ApprovalDecisionRequest(decision="approve").decision == "approve"
    with pytest.raises(Exception):
        contract.ApprovalDecisionRequest(decision="maybe")


def test_scopes_are_declared():
    assert set(contract.SCOPES) == {
        "run",
        "read",
        "approve",
        "manage_credentials",
        "manage_tokens",
        "manage_constitution",
        "manage_tenants",
        "manage_ops",
    }


def test_event_types_are_declared():
    assert "run.approval" in contract.EVENT_TYPES
    assert "run.done" in contract.EVENT_TYPES
