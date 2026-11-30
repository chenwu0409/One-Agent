"""接口契约回归集。

守住一件事：**对外契约只有一份**。
请求、响应、错误、事件的状态机都在 `apcore/contract.py` 里定义，
HTTP 层、对外 SDK、Web 控制台都按它来——三处不许各写一套。
"""
from __future__ import annotations

import pytest

from apcore import contract


def test_version_is_declared():
    assert contract.CONTRACT_VERSION == "v2"
    resp = contract.RunResponse(run_id="r", thread_id="t", status="running")
    assert resp.contract_version == "v2"


def test_status_machine_is_closed():
    """状态词表就这十个，不允许长出第十一个。

    词表按「主人看到什么」定：进行中 / 正在停止 / 等待你处理（两种）/
    已暂停：额度不足 / 结果待核实 / 完成待验收 / 已验收 / 执行失败 / 已停止。
    """
    assert set(contract.STATUSES) == {
        "running",
        "stopping",
        "waiting_approval",
        "awaiting_user",
        "paused_budget",
        "unverified",
        "awaiting_acceptance",
        "accepted",
        "failed",
        "stopped",
    }


def test_every_status_has_a_human_label():
    """每个状态都得有一句人话——页面直接显示它，不自己翻译。"""
    for status in contract.STATUSES:
        label = contract.status_label(status)
        assert label and label != status, status


def test_terminal_statuses_cover_the_ways_a_run_can_end():
    """终态 = 这一轮不会再自己往前走了。

    注意 `waiting_approval` **不是**终态：它挂着等人批，批完还能接着跑。
    """
    assert contract.STATUS_ACCEPTED in contract.TERMINAL_STATUSES
    assert contract.STATUS_AWAITING_ACCEPTANCE in contract.TERMINAL_STATUSES
    assert contract.STATUS_FAILED in contract.TERMINAL_STATUSES
    assert contract.STATUS_STOPPED in contract.TERMINAL_STATUSES
    assert contract.STATUS_UNVERIFIED in contract.TERMINAL_STATUSES
    assert contract.STATUS_WAITING_APPROVAL not in contract.TERMINAL_STATUSES
    assert contract.STATUS_RUNNING not in contract.TERMINAL_STATUSES
    assert contract.is_terminal(contract.STATUS_ACCEPTED)
    assert not contract.is_terminal(contract.STATUS_RUNNING)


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
