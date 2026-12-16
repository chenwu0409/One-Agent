"""按新目标重做任务（契约 v46 第四十五节）：已中断、归档分区、留痕软删。

所有者 2026-12-16 定的口径，这一层把它钉住：

1. **改目标时，正在进行的那一件停在半路**，任务的状态是**已中断**；
2. **「已叫停」与「已中断」是两回事**：已叫停＝主人手动叫停那一轮，
   已中断＝因改目标停在半路——两句话不共用一个说法；
3. **归档任务在任务列表里单独一个分区**（东西都还在，只是不摆在日常列表里）；
4. **删除是留痕的软删**：记录仍在库里，可另找入口翻出来，不是物理抹掉。
"""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from apcore import contract, preauth, tenancy
from apcore.api import app
from apcore.tenancy import DefaultAuthorization, Tenant, TokenSpec

CUSTOMER_ENV = "ONE_AGENT_REDIRECT_TEST_CUSTOMER"
APPROVER_ENV = "ONE_AGENT_REDIRECT_TEST_APPROVER"
CUSTOMER_TOKEN = "redirect-test-customer-token"
APPROVER_TOKEN = "redirect-test-approver-token"

CUSTOMER_SCOPES = (contract.SCOPE_READ, contract.SCOPE_RUN)
APPROVER_SCOPES = tuple(contract.SCOPES)


def _tenant(root) -> Tenant:
    authorization = DefaultAuthorization(preauth_id="PA-01", model_key="m27", dry=True)
    return Tenant(
        id="surface", home=root / "tenant", scopes=APPROVER_SCOPES, auth_required=True,
        tokens=(TokenSpec(env=CUSTOMER_ENV, principal="customer", scopes=CUSTOMER_SCOPES),
                TokenSpec(env=APPROVER_ENV, principal="admin", scopes=APPROVER_SCOPES)),
        default_authorization=authorization)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "X-Ap-Tenant": "surface"}


@pytest.fixture()
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "ap"))
    monkeypatch.setenv(CUSTOMER_ENV, CUSTOMER_TOKEN)
    monkeypatch.setenv(APPROVER_ENV, APPROVER_TOKEN)
    tenant = _tenant(tmp_path)
    monkeypatch.setattr(tenancy, "load_tenants", lambda: {"surface": tenant})
    preauth.register(scope=["model.*"], expires_at="2099-01-01", source="测试租户默认授权",
                     max_calls=50, granted_by="owner", tenant_id="surface")
    with TestClient(app) as http:
        yield http, tenant, tmp_path


def _create_task(http, title: str = "要按新目标重做的任务") -> str:
    response = http.post("/v3/tasks", headers=_headers(CUSTOMER_TOKEN), json={
        "client_request_id": f"task-{title}", "title": title,
        "spec": {"request_text": "把季度核对做完", "objective": "完成季度核对",
                 "criteria": ("核对表已生成",)}})
    assert response.status_code in (200, 201), response.text
    return response.json()["task_id"]


def _identity() -> tenancy.Identity:
    return tenancy.Identity(tenant_id="surface", principal="customer",
                            scopes=frozenset(CUSTOMER_SCOPES))


def _start_a_run(task_id: str) -> str:
    """在库里放一轮"正在进行"的运行（还没收尾）。"""
    from apcore.tasks import service as tasks

    with tasks._store(_identity(), contract.SCOPE_RUN) as store:
        task = store.get_task(task_id)
        run = store.create_run(task_id, task.current_revision_id, "legacy-v1")
        return run.run_id


def _revise(http, task_id: str, version: int) -> dict:
    response = http.post(f"/v3/workbench/tasks/{task_id}/revisions",
                         headers=_headers(CUSTOMER_TOKEN),
                         json={"client_request_id": "redirect-1", "expected_task_version": version,
                               "spec": {"request_text": "换个方向做", "objective": "按新目标做",
                                        "criteria": ("新标准已满足",)}})
    assert response.status_code == 200, response.text
    return response.json()


def _task_view(http, task_id: str) -> dict:
    response = http.get(f"/v3/tasks/{task_id}", headers=_headers(CUSTOMER_TOKEN))
    assert response.status_code == 200, response.text
    return response.json()


def _list(http, section: str = "active") -> list[dict]:
    response = http.get(f"/v3/tasks?view=client&section={section}",
                        headers=_headers(CUSTOMER_TOKEN))
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_redirect_stops_the_running_round_and_the_task_reads_interrupted(workspace):
    """改目标时正在进行的那一件停在半路：状态是「已中断」。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http)
    _start_a_run(task_id)
    before = _task_view(http, task_id)
    assert before["status"] == "running"

    progress = _revise(http, task_id, before["version"])
    assert progress["status"] == "interrupted"
    assert progress["status_label"] == "已中断"

    after = _task_view(http, task_id)
    assert after["status"] == "interrupted"
    assert after["status_label"] == "已中断"
    # 改目标算**一版**（版本 +1 一次，不多不少）：中断本身不再加版本。
    assert after["version"] == before["version"] + 1
    # 做到一半的记录不抹掉：早先那一轮仍然查得到。
    runs = http.get(f"/v3/tasks/{task_id}/runs?view=client",
                    headers=_headers(CUSTOMER_TOKEN)).json()["items"]
    assert len(runs) == 1
    assert runs[0]["state"] == "已中断"


def test_manual_stop_is_called_stop_not_interrupted(workspace):
    """主人手动叫停那一轮，说的是「已叫停」——不是「已中断」。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http, "手动叫停的任务")
    run_id = _start_a_run(task_id)
    stopped = http.post(f"/v3/runs/{run_id}/stop", headers=_headers(CUSTOMER_TOKEN))
    assert stopped.status_code == 200, stopped.text

    view = _task_view(http, task_id)
    assert view["status"] == "stopped"
    assert view["status_label"] == "已叫停"


def test_archived_task_moves_into_its_own_section(workspace):
    """归档任务在任务列表里单独一个分区；东西都还在。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http, "要归档的任务")
    assert [item["task_id"] for item in _list(http)] == [task_id]
    before = _task_view(http, task_id)

    archived = http.post(f"/v3/workbench/tasks/{task_id}/archive",
                         headers=_headers(CUSTOMER_TOKEN))
    assert archived.status_code == 200, archived.text
    assert archived.json()["archived"] is True
    # 归档是另一件事：任务的**要求版本不动**（动它界面会把"要求变了"判错）。
    assert archived.json()["version"] == before["version"]

    # 日常列表里没有了，归档分区里有。
    assert [item["task_id"] for item in _list(http)] == []
    assert [item["task_id"] for item in _list(http, "archived")] == [task_id]
    # 东西都还在：详情照常打得开。
    assert _task_view(http, task_id)["title"] == "要归档的任务"

    unarchived = http.post(f"/v3/workbench/tasks/{task_id}/unarchive",
                           headers=_headers(CUSTOMER_TOKEN))
    assert unarchived.status_code == 200, unarchived.text
    assert [item["task_id"] for item in _list(http)] == [task_id]
    assert _list(http, "archived") == []


def test_deleted_task_is_a_soft_delete_that_can_be_found_back(workspace):
    """删除是留痕的软删：记录仍在库里，可另找入口翻出来。"""
    http, _tenant_obj, _root = workspace
    task_id = _create_task(http, "要删掉的任务")

    deleted = http.delete(f"/v3/workbench/tasks/{task_id}",
                          headers=_headers(CUSTOMER_TOKEN))
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] is True

    # 日常列表里没有了；已删除的分区里能翻出来（留痕）。
    assert [item["task_id"] for item in _list(http)] == []
    assert [item["task_id"] for item in _list(http, "deleted")] == [task_id]
    # 记录本身没有物理抹掉：详情照常打得开。
    assert _task_view(http, task_id)["title"] == "要删掉的任务"

    restored = http.post(f"/v3/workbench/tasks/{task_id}/restore",
                         headers=_headers(CUSTOMER_TOKEN))
    assert restored.status_code == 200, restored.text
    assert restored.json()["deleted"] is False
    assert [item["task_id"] for item in _list(http)] == [task_id]
    assert _list(http, "deleted") == []


def test_archived_and_deleted_sections_do_not_mix(workspace):
    """归档分区与已删除分区各管各的，不互相串。"""
    http, _tenant_obj, _root = workspace
    archived_id = _create_task(http, "归档的那件")
    deleted_id = _create_task(http, "删掉的那件")
    http.post(f"/v3/workbench/tasks/{archived_id}/archive", headers=_headers(CUSTOMER_TOKEN))
    http.delete(f"/v3/workbench/tasks/{deleted_id}", headers=_headers(CUSTOMER_TOKEN))

    assert [item["task_id"] for item in _list(http, "archived")] == [archived_id]
    assert [item["task_id"] for item in _list(http, "deleted")] == [deleted_id]
    assert _list(http) == []
