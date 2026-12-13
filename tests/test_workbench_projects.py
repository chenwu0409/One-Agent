"""Personal workbench project boundary and conversation dispatch checks."""
from __future__ import annotations

import pathlib

import pytest
from starlette.testclient import TestClient

from apcore import contract
from apcore.api import app
from apcore.tenancy import Identity, Tenant, TokenSpec
from apcore.workbench import project_api


@pytest.fixture()
def clients(tmp_path, monkeypatch):
    from apcore import tenancy

    monkeypatch.setenv("AP_WORKBENCH_TEST_A", "token-a")
    monkeypatch.setenv("AP_WORKBENCH_TEST_B", "token-b")
    scopes = (contract.SCOPE_READ, contract.SCOPE_RUN)
    tenant = Tenant(
        id="personal-test", home=tmp_path / "tenant", scopes=scopes,
        tokens=(
            TokenSpec(env="AP_WORKBENCH_TEST_A", principal="alice", scopes=scopes),
            TokenSpec(env="AP_WORKBENCH_TEST_B", principal="bob", scopes=scopes),
        ),
        auth_required=True,
    )
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"personal-test": tenant})
    client = TestClient(app)

    def call(actor, method, path, **kwargs):
        return client.request(
            method, path, headers={"Authorization": f"Bearer token-{actor}",
                                   "X-Ap-Tenant": "personal-test"}, **kwargs,
        )

    return call


def test_project_and_conversation_are_filtered_by_person_and_project(clients):
    created = clients("a", "POST", "/v3/workbench/projects",
                      json={"client_request_id": "p1", "name": "客户访谈"}).json()
    assert created["folder_bound"] is False
    assert "root" not in created
    project_id = created["project_id"]
    replay = clients("a", "POST", "/v3/workbench/projects",
                     json={"client_request_id": "p1", "name": "客户访谈"})
    assert replay.status_code == 201 and replay.json()["project_id"] == project_id
    assert clients("b", "GET", "/v3/workbench/projects").json()["items"] == []
    assert clients("b", "GET", f"/v3/workbench/projects/{project_id}").status_code == 403
    assert clients("b", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                   json={"client_request_id": "c1", "title": "偷看"}).status_code == 403

    first = clients("a", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                    json={"client_request_id": "c1", "title": "需求访谈"}).json()
    second = clients("a", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                     json={"client_request_id": "c2", "title": "方案讨论"}).json()
    assert first["conversation_id"] != second["conversation_id"]
    assert {item["conversation_id"] for item in clients(
        "a", "GET", f"/v3/workbench/projects/{project_id}/conversations").json()["items"]
    } == {first["conversation_id"], second["conversation_id"]}
    assert clients("b", "GET", f"/v3/workbench/conversations/{first['conversation_id']}/messages").status_code == 403
    assert clients("a", "GET", f"/v3/workbench/conversations/{first['conversation_id']}/messages").json()["items"] == []


def test_unbound_project_blocks_tools_and_replay_never_dispatches_twice(clients, monkeypatch):
    from apcore import service

    project_id = clients("a", "POST", "/v3/workbench/projects",
                         json={"client_request_id": "p2", "name": "个人思考"}).json()["project_id"]
    conversation_id = clients("a", "POST", f"/v3/workbench/projects/{project_id}/conversations",
                              json={"client_request_id": "c3", "title": "想法"}).json()["conversation_id"]
    path = f"/v3/workbench/conversations/{conversation_id}/messages"
    blocked = clients("a", "POST", path,
                      json={"client_request_id": "m1", "content": "读本机文件", "use_project_files": True})
    assert blocked.status_code == 403

    sent = []
    monkeypatch.setattr(service, "submit_run", lambda request, identity: sent.append((request, identity)))
    body = {"client_request_id": "m2", "content": "只讨论一个想法"}
    first = clients("a", "POST", path, json=body)
    second = clients("a", "POST", path, json=body)
    assert first.status_code == second.status_code == 202
    assert first.json()["replayed"] is False and second.json()["replayed"] is True
    assert len(sent) == 1
    # 对话链路默认就有只读联网能力（用户不必先指定接口或 MCP）。
    assert sent[0][0].tools is True
    assert sent[0][0].tool_set == "readonly_network"
    assert sent[0][0].project_id == project_id
    changed = clients("a", "POST", path, json={"client_request_id": "m2", "content": "改内容"})
    assert changed.status_code == 409 and len(sent) == 1


def test_customer_cannot_bypass_isolation_through_legacy_or_internal_routes(clients):
    for method, path in (
        ("GET", "/v1/projects"),
        ("GET", "/v1/threads"),
        ("GET", "/threads"),
        ("GET", "/api/console/threads"),
        ("GET", "/v3/planning-jobs/unknown"),
        ("GET", "/v3/intake-sessions/unknown/attempts"),
        ("POST", "/v3/tasks/unknown/runs"),
        ("GET", "/v3/tasks/unknown/revisions/unknown"),
    ):
        response = clients("a", method, path)
        assert response.status_code == 403, (method, path, response.text)


def test_other_person_cannot_attach_task_or_intake_to_private_project(clients):
    project_id = clients("a", "POST", "/v3/workbench/projects",
                         json={"client_request_id": "private-p", "name": "私有项目"}).json()["project_id"]
    intake = clients("b", "POST", "/v3/intake-sessions",
                     json={"client_request_id": "private-intake", "request_text": "帮我做",
                           "project_id": project_id})
    assert intake.status_code == 403
    task = clients("b", "POST", "/v3/tasks",
                   json={"client_request_id": "private-task", "title": "别人的项目",
                         "project_id": project_id,
                         "spec": {"request_text": "帮我做", "objective": "完成目标",
                                  "criteria": ["检查交付"]}})
    assert task.status_code == 403


def test_task_list_filters_by_project_on_server(clients):
    first = clients("a", "POST", "/v3/workbench/projects",
                    json={"client_request_id": "filter-p1", "name": "甲项目"}).json()["project_id"]
    second = clients("a", "POST", "/v3/workbench/projects",
                     json={"client_request_id": "filter-p2", "name": "乙项目"}).json()["project_id"]
    for index, project_id in enumerate((first, second), start=1):
        response = clients("a", "POST", "/v3/tasks", json={
            "client_request_id": f"filter-task-{index}", "title": f"任务{index}",
            "project_id": project_id,
            "spec": {"request_text": "完成工作", "objective": "完成目标", "criteria": ["检查交付"]},
        })
        assert response.status_code == 201, response.text
    selected = clients("a", "GET", "/v3/tasks", params={"project_id": first}).json()["items"]
    assert len(selected) == 1 and selected[0]["project_id"] == first
    assert clients("b", "GET", "/v3/tasks", params={"project_id": first}).status_code == 403


def test_task_origin_must_match_own_conversation_and_survives_client_projection(clients):
    first = clients("a", "POST", "/v3/workbench/projects",
                    json={"client_request_id": "origin-p1", "name": "甲"}).json()["project_id"]
    second = clients("a", "POST", "/v3/workbench/projects",
                     json={"client_request_id": "origin-p2", "name": "乙"}).json()["project_id"]
    conversation = clients("a", "POST", f"/v3/workbench/projects/{first}/conversations",
                           json={"client_request_id": "origin-c", "title": "访谈"}).json()["conversation_id"]
    body = {"client_request_id": "origin-t", "title": "从访谈建立",
            "project_id": first, "origin_conversation_id": conversation,
            "spec": {"request_text": "做这件事", "objective": "达成目标", "criteria": ["核对结果"]}}
    created = clients("a", "POST", "/v3/tasks", json=body)
    assert created.status_code == 201, created.text
    task_id = created.json()["task_id"]
    assert clients("a", "POST", "/v3/tasks", json=body).json()["task_id"] == task_id
    progress = clients("a", "GET", f"/v3/workbench/tasks/{task_id}/progress").json()
    assert progress["origin_conversation_id"] == conversation
    assert progress["request_text"] == "做这件事"
    assert clients("b", "GET", f"/v3/workbench/tasks/{task_id}/progress").status_code == 403
    changed = {**body, "client_request_id": "origin-bad", "project_id": second}
    assert clients("a", "POST", "/v3/tasks", json=changed).status_code == 409


def test_workbench_revision_preserves_unedited_evidence_and_rejects_stale_version(clients):
    from apcore.tasks import service as task_service

    project = clients("a", "POST", "/v3/workbench/projects",
                      json={"client_request_id": "rev-p", "name": "修订"}).json()["project_id"]
    task_id = clients("a", "POST", "/v3/tasks", json={
        "client_request_id": "rev-t", "title": "任务", "project_id": project,
        "spec": {"request_text": "原话", "objective": "旧目标", "criteria": ["旧检查"],
                 "source_refs": [{"source_id": "s1", "location": "brief", "excerpt": "依据"}],
                 "non_goals": ["不改生产"]},
    }).json()["task_id"]
    path = f"/v3/workbench/tasks/{task_id}/revisions"
    body = {"client_request_id": "rev-1", "expected_task_version": 1,
            "spec": {"request_text": "原话补充", "objective": "新目标", "criteria": ["新检查"]}}
    assert clients("b", "POST", path, json=body).status_code == 403
    updated = clients("a", "POST", path, json=body)
    assert updated.status_code == 200, updated.text
    assert updated.json()["task_version"] == 2
    identity = Identity(tenant_id="personal-test", principal="alice",
                        scopes=frozenset((contract.SCOPE_READ, contract.SCOPE_RUN)))
    task = task_service.get_task(task_id, identity)
    revision = task_service.get_revision(task_id, task.current_revision_id, identity)
    assert revision.source_refs[0].excerpt == "依据"
    assert revision.non_goals == ("不改生产",)
    assert clients("a", "POST", path, json={**body, "client_request_id": "rev-stale"}).status_code == 409


def test_delivery_review_keeps_failed_check_separate_from_human_acceptance(clients, tmp_path):
    from decimal import Decimal
    from apcore.tasks import service as task_service
    from apcore.tasks.models import RunStatus
    from apcore.verification.artifacts import CsvSum
    from apcore.verification.delivery import DeliverySpec, create_delivery

    root = tmp_path / "project"
    root.mkdir()
    (root / "sales.csv").write_text("amount\n10.00\n", encoding="utf-8")
    project = clients("a", "POST", "/v3/workbench/projects", json={
        "client_request_id": "delivery-p", "name": "交付项目", "root": str(root),
    })
    assert project.status_code == 201, project.text
    task_id = clients("a", "POST", "/v3/tasks", json={
        "client_request_id": "delivery-t", "title": "交付任务",
        "project_id": project.json()["project_id"],
        "spec": {"request_text": "检查总额", "objective": "总额正确", "criteria": ["总额核对"]},
    }).json()["task_id"]
    identity = Identity(tenant_id="personal-test", principal="alice",
                        scopes=frozenset((contract.SCOPE_READ, contract.SCOPE_RUN)))
    with task_service._store(identity, contract.SCOPE_RUN) as store:
        task = store.get_task(task_id)
        run = store.create_run(task_id, task.current_revision_id, "langchain-v1")
        lease = store.claim_run(run.run_id, "test", 60)
        store.finish_run(lease, RunStatus.ENDED)
        delivery = create_delivery(store, run.run_id, root, (
            DeliverySpec(path="sales.csv", criteria=(CsvSum(
                id="criterion-1", column="amount", expected=Decimal("30.50")),)),
        ))
    url = f"/v3/workbench/deliveries/{delivery.delivery_id}"
    assert clients("b", "GET", f"{url}/review").status_code == 403
    review = clients("a", "GET", f"{url}/review")
    assert review.status_code == 200, review.text
    assert review.json()["delivery"]["checks"][0]["verdict"] == "未通过"
    assert review.json()["acceptance"] is None
    expected = review.json()["task_version"]
    assert clients("a", "POST", f"{url}/accept", json={
        "expected_task_version": expected,
    }).status_code == 409
    accepted = clients("a", "POST", f"{url}/accept", json={
        "expected_task_version": expected, "accept_with_limits": True, "note": "仅供参考",
    })
    assert accepted.status_code == 200, accepted.text
    after = clients("a", "GET", f"{url}/review").json()
    assert after["delivery"]["checks"][0]["verdict"] == "未通过"
    assert after["acceptance"]["decision"] == "accepted_with_limits"


def test_task_progress_and_decisions_are_project_scoped(clients, monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from apcore.tasks import service as task_service

    project_id = clients("a", "POST", "/v3/workbench/projects",
                         json={"client_request_id": "progress-p", "name": "进度项目"}).json()["project_id"]
    task_id = clients("a", "POST", "/v3/tasks", json={
        "client_request_id": "progress-t", "title": "待核对任务", "project_id": project_id,
        "spec": {"request_text": "完成工作", "objective": "完成目标", "criteria": ["检查交付"]},
    }).json()["task_id"]
    run = SimpleNamespace(run_id="run-wait", status="waiting_decision",
                          problem=SimpleNamespace(business_decision=SimpleNamespace(question="采用哪种口径？")),
                          created_at=datetime.now(timezone.utc))
    original = task_service.list_runs
    monkeypatch.setattr(task_service, "list_runs", lambda tid, identity, **kwargs:
                        SimpleNamespace(items=(run,), next_cursor=None) if tid == task_id
                        else original(tid, identity, **kwargs))
    progress = clients("a", "GET", f"/v3/workbench/tasks/{task_id}/progress")
    assert progress.status_code == 200
    assert progress.json()["runs"][0]["question"] == "采用哪种口径？"
    assert "business_decision" not in progress.text
    decisions = clients("a", "GET", "/v3/workbench/decisions", params={"project_id": project_id})
    assert decisions.status_code == 200
    assert decisions.json()["items"][0]["task_id"] == task_id
    assert clients("b", "GET", f"/v3/workbench/tasks/{task_id}/progress").status_code == 403
    assert clients("b", "GET", "/v3/workbench/decisions", params={"project_id": project_id}).status_code == 403


def test_unbound_project_cannot_run_legacy_tools(tmp_path, monkeypatch):
    """没绑目录的项目：**工具能力仍然关闭**，但落点不再是 One Agent 产品仓库。

    两件事分开（契约 v25 第 25.5 节）：
    - 工具能力：没绑目录就不给读写文件与命令——这条纪律不变；
    - 落点：会话落成的文档落在该项目自己的默认目录（`文档/One Agent/<项目名>`），
      **不落在 One Agent 产品仓库目录里**。
    """
    from apcore import projects, service

    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    identity = Identity(tenant_id="default", principal="alice",
                        scopes=frozenset((contract.SCOPE_READ, contract.SCOPE_RUN)))
    project = projects.create_project(name="无目录", root="", owner="alice", allow_unbound=True)
    with pytest.raises(service.ServiceError) as exc:
        service._resolve_workspace(
            "thread-safe", contract.RunRequest(task="读文件", project_id=project.id, tools=True), identity,
        )
    assert exc.value.code == contract.ERROR_FORBIDDEN
    workspace, project_id = service._resolve_workspace(
        "thread-safe", contract.RunRequest(task="只讨论", project_id=project.id, tools=False), identity,
    )
    assert project_id == project.id
    # 落点是这个项目自己的默认目录，不是 One Agent 产品仓库。
    assert workspace
    assert pathlib.Path(workspace).name == "无目录"
    assert "oneagent-ui" not in workspace.lower()
