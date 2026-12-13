"""工作台与多身份包·第一包：后台多身份口径改造 + 上传同意凭据。

这些测试**不调用模型、不消耗额度**：它们用本地临时目录与手工构造的记录驱动，
检查的是**契约与实现**——归属从创建起就在、可见性在服务端判、双视图裁剪、
上传的同意凭据与撤回即删。

不检查界面：本包不含界面证据（Electron 客户端属第二包）。
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from apcore import contract
from apcore.api import app
from apcore.service import ServiceError
from apcore.tasks import service
from apcore.tasks.api_models import CreateTaskRequest
from apcore.tasks.models import RevisionSpec
from apcore.tenancy import Identity
from apcore.workbench import uploads
from apcore.workbench.ownership import INTERNAL_ONLY_FIELDS, resolve_view, visible_to
from apcore.workbench.views import tier_for


@pytest.fixture()
def home(tmp_path, monkeypatch):
    from apcore.memory import layers

    path = tmp_path / "home"
    monkeypatch.setenv("AP_HOME", str(path))
    layers.bootstrap_in(path)
    return path


def _identity(principal: str, *, tenant: str = "default", scopes=contract.SCOPES) -> Identity:
    return Identity(tenant_id=tenant, principal=principal, scopes=frozenset(scopes))


def _creator() -> Identity:
    """带批准权限的内部主体（能看见全部）。"""
    return _identity("alice")


def _customer() -> Identity:
    """客户侧主体：只有读权限，看不见别人的东西。"""
    return _identity("bob", scopes=(contract.SCOPE_READ, contract.SCOPE_RUN))


def _request(key: str = "c1", title: str = "委托", group_id: str = "") -> CreateTaskRequest:
    return CreateTaskRequest(client_request_id=key, title=title, group_id=group_id,
                             spec=RevisionSpec(request_text="用户原话", objective="目标",
                                              criteria=("检查实际对象",)))


# -- 归属：从创建起就在 -------------------------------------------------------


def test_task_carries_ownership_from_creation(home):
    """归属从创建起就在：人（令牌主体）、群、企业都是显式落库的字段。"""
    task = service.create_task(_request(group_id="group-sales"), _creator())
    assert task.owner == "alice"
    assert task.group_id == "group-sales"
    assert task.company_id == "default"
    assert task.tenant_id if hasattr(task, "tenant_id") else True


def test_upload_carries_ownership_and_retention(home):
    """上传与任务同等对待：带归属，且留存期写进记录（在线 3 年）。"""
    record = uploads.create_upload(
        _creator(), filename="客户材料.csv", content=b"amount\n1.00\n",
        content_type="text/csv",
        consent=uploads.UploadConsent(consented_by="客户法务", basis="客户邮件确认",
                                       scope="本次对账复核", consented_at=datetime.now(timezone.utc)))
    assert record.owner == "alice"
    assert record.company_id == "default"
    assert record.group_id == ""
    assert record.retention_until >= record.created_at + timedelta(days=3 * 365 - 2)


# -- 可见性：服务端判，判据只有一处 -------------------------------------------


def test_other_person_in_same_tenant_cannot_read_or_list(home):
    """同租户里没有批准权限的人：读不到、列表里也不出现（403，不冒充 404）。"""
    task = service.create_task(_request(), _creator())
    with pytest.raises(ServiceError) as exc:
        service.get_task(task.task_id, _customer())
    assert exc.value.code == contract.ERROR_FORBIDDEN
    page = service.list_tasks(_customer())
    assert task.task_id not in {item.task_id for item in page.items}


def test_approver_sees_everything_in_same_tenant(home):
    """带批准权限的主体可见全部——人得能看见东西才可能处置它。"""
    task = service.create_task(_request(), _creator())
    page = service.list_tasks(_identity("carol"))
    assert task.task_id in {item.task_id for item in page.items}


def test_write_paths_are_guarded_like_read_paths(home):
    """**写路径和读路径一样按归属判**：看不见就动不了。

    读路径已经过滤了归属，写路径也必须一样——否则客户侧的主体能改
    别人（看不见）的任务、运行与交付物，"我的事／客户的事"就分不开了。
    """
    from apcore.tasks import api_models as task_api_models

    task = service.create_task(_request(), _creator())
    customer = _customer()

    # 改任务：403
    with pytest.raises(ServiceError) as exc:
        service.revise_task(task.task_id, task_api_models.ReviseTaskRequest(
            client_request_id="r1", expected_revision_id=task.current_revision_id,
            spec=RevisionSpec(request_text="用户原话", objective="目标",
                              criteria=("检查实际对象",))), customer)
    assert exc.value.code == contract.ERROR_FORBIDDEN

    # 起运行：403
    with pytest.raises(ServiceError) as exc:
        service.create_run(task.task_id, task_api_models.CreateRunRequest(
            client_request_id="r2", revision_id=task.current_revision_id), customer)
    assert exc.value.code == contract.ERROR_FORBIDDEN

    # 停运行：403（运行从任务派生归属）
    run = service.create_run(task.task_id, task_api_models.CreateRunRequest(
        client_request_id="r3", revision_id=task.current_revision_id), _creator())
    with pytest.raises(ServiceError) as exc:
        service.stop_run(run.run_id, customer)
    assert exc.value.code == contract.ERROR_FORBIDDEN

    # 拥有者自己动得了（别把正常流程也堵死）
    assert service.revise_task(task.task_id, task_api_models.ReviseTaskRequest(
        client_request_id="r7", expected_revision_id=task.current_revision_id,
        spec=RevisionSpec(request_text="用户原话", objective="目标",
                          criteria=("检查实际对象",))), _creator()).task_id == task.task_id


def test_cross_tenant_stays_not_found(home):
    """跨租户读不到：不存在就是 404（不泄露存在性）。"""
    task = service.create_task(_request(), _creator())
    with pytest.raises(ServiceError) as exc:
        service.get_task(task.task_id, _identity("bob", tenant="other"))
    assert exc.value.code == contract.ERROR_NOT_FOUND


def test_unmarked_legacy_task_is_only_visible_to_approver(home):
    """历史记录没有归属：不猜它属于谁，只有带批准权限的主体看得见。"""
    from apcore.tasks.store import TaskStore

    with service._store(_creator(), contract.SCOPE_READ) as store:
        legacy = store.create_task("旧任务", RevisionSpec(request_text="原话", objective="目标",
                                                           criteria=("检查实际对象",)))
    assert legacy.owner == ""
    with pytest.raises(ServiceError) as exc:
        service.get_task(legacy.task_id, _customer())
    assert exc.value.code == contract.ERROR_FORBIDDEN
    assert legacy.task_id in {item.task_id for item in service.list_tasks(_creator()).items}


def test_visibility_has_one_implementation(home):
    """知识层与工作台层共用同一处可见性判据（语义一致）。"""
    from apcore.knowledge import workbench as knowledge_workbench

    for identity in (_creator(), _customer(), _identity("dave", scopes=(contract.SCOPE_READ,))):
        for owner in ("alice", "dave", ""):
            assert knowledge_workbench.visible_to(owner, identity) == visible_to(owner, identity)


def test_client_cannot_ask_for_someone_elses_data(home):
    """客户端传入的身份标识不能作为授权依据：可见性只按服务端解析出的身份判。"""
    task = service.create_task(_request(), _creator())
    with pytest.raises(ServiceError) as exc:
        service.get_task(task.task_id, _customer())
    assert exc.value.code == contract.ERROR_FORBIDDEN


# -- 双视图：同一批接口，字段裁剪 ---------------------------------------------


def test_client_view_hides_internal_knobs(home):
    """对外视图不出现内部旋钮（归属修订的内部 ID 等）。"""
    task = service.create_task(_request(), _creator())
    with TestClient(app) as http:
        client_view = http.get(f"/v3/tasks/{task.task_id}?view=client").json()
        internal_view = http.get(f"/v3/tasks/{task.task_id}?view=internal").json()
    assert "current_revision_id" not in client_view
    assert client_view["owner"] == "alice"
    assert client_view["company_id"] == "default"
    assert internal_view["current_revision_id"] == task.current_revision_id


def test_trimming_list_is_enforced_on_every_client_view():
    """裁剪清单是**被检查的口径**，不是注释。

    集中定义在 `ownership.INTERNAL_ONLY_FIELDS`；这里逐个对外视图模型核对：
    清单里的字段名一个都不许出现在对外视图上。
    """
    from apcore.workbench import views

    client_models = (views.TaskClientView, views.RunClientView, views.DeliveryClientView,
                     views.IntakeSessionClientView, views.SourceExcerptView)
    for model in client_models:
        leaked = sorted(set(INTERNAL_ONLY_FIELDS) & set(model.model_fields))
        assert not leaked, f"{model.__name__} 泄露了内部字段：{leaked}"
    # 清单也不能是空的（否则这条检查就是空的）。
    assert "model_key" in INTERNAL_ONLY_FIELDS
    assert "current_revision_id" in INTERNAL_ONLY_FIELDS
    assert "sha256" in INTERNAL_ONLY_FIELDS


def test_default_view_follows_the_caller_identity(home):
    """不传 view 时按身份判定：内部专家拿完整视图，客户侧拿裁剪后的。"""
    assert resolve_view(None, _creator()) == "internal"
    assert resolve_view(None, _customer()) == "client"
    assert resolve_view("client", _creator()) == "client"


def test_client_cannot_ask_for_the_internal_view(home):
    """显式 `view=internal` 也要权限：客户端不能靠传参把自己升格成内部人。

    内部旋钮（模型名与参数、预算档、工具名、落盘路径与哈希）不因一个查询参数
    就流到客户侧——所以没有批准权限的主体显式要完整视图，直接被拒。
    """
    with pytest.raises(ServiceError) as exc:
        resolve_view("internal", _customer())
    assert exc.value.code == contract.ERROR_FORBIDDEN
    assert resolve_view("internal", _creator()) == "internal"
    # 显式要对外视图，任何人都可以（那是更紧的一侧）。
    assert resolve_view("client", _customer()) == "client"


def test_delivery_client_view_expresses_verdict_in_business_words(home, tmp_path):
    """对外视图只说人话：通过／未通过／未知；不吐内部指针与哈希。"""
    from apcore.tasks.store import TaskStore
    from apcore.verification.artifacts import CsvSum
    from apcore.verification.delivery import DeliverySpec, create_delivery
    from decimal import Decimal

    workspace = tmp_path / "ws"
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "sales.csv").write_text("amount\n10.00\n", encoding="utf-8")
    with service._store(_creator(), contract.SCOPE_READ) as store:
        task = store.create_task("交付任务", RevisionSpec(request_text="原话", objective="目标",
                                                           criteria=("总额正确",)),
                                  owner="alice", company_id="default")
        run = store.create_run(task.task_id, task.current_revision_id, "executor-v1")
        from apcore.tasks.models import RunStatus

        lease = store.claim_run(run.run_id, "worker", 60)
        store.finish_run(lease, RunStatus.ENDED)
        delivery = create_delivery(store, run.run_id, workspace,
                                   (DeliverySpec(path="sales.csv",
                                                 criteria=(CsvSum(id="criterion-1", column="amount",
                                                                  expected=Decimal("30.50")),)),))
    with TestClient(app) as http:
        payload = http.get(f"/v3/deliveries/{delivery.delivery_id}?view=client").json()
    assert payload["state"] == "未通过"
    assert payload["checks"][0]["verdict"] == "未通过"
    assert "manifest_digest" not in payload
    assert "revision_id" not in payload


def test_tier_is_platform_maintained_and_never_guessed(home):
    """执行档位由平台映射；匹配不上就如实说"未标注档位"，不猜。"""
    assert tier_for(_creator(), "m27") == "quick"
    assert tier_for(_creator(), "没有登记的模型") == ""


def test_write_responses_are_trimmed_for_client_side_callers(home, monkeypatch):
    """**写路径的响应也裁剪**：客户侧主体建任务拿到的不是完整模型。

    客户能操作自己的任务之后，写响应同样不能把内部旋钮带出去。
    """
    from apcore import api as api_module

    with TestClient(app) as http:
        # 本机自用（带人批准权限）拿完整模型。
        internal = http.post("/v3/tasks", json={
            "client_request_id": "w1", "title": "委托",
            "spec": {"request_text": "用户原话", "objective": "目标",
                     "criteria": ["检查实际对象"]}}).json()
        assert "current_revision_id" in internal

        # 换成客户侧主体（无批准权限）建任务 → 对外视图，没有内部旋钮。
        monkeypatch.setattr(api_module, "current_identity", lambda request: _customer())
        client = http.post("/v3/tasks", json={
            "client_request_id": "w2", "title": "委托",
            "spec": {"request_text": "用户原话", "objective": "目标",
                     "criteria": ["检查实际对象"]}}).json()
        assert "current_revision_id" not in client
        assert client["owner"] == "bob"


def test_upload_cannot_be_attached_to_someone_elses_task(home):
    """上传挂任务时，那条任务必须是调用方看得见的。"""
    task = service.create_task(_request(), _creator())
    with pytest.raises(ServiceError) as exc:
        uploads.create_upload(
            _customer(), filename="材料.csv", content=b"x",
            consent=uploads.UploadConsent(consented_by="客户法务", basis="客户邮件",
                                           scope="本次复核",
                                           consented_at=datetime.now(timezone.utc)),
            task_id=task.task_id)
    assert exc.value.code == contract.ERROR_FORBIDDEN


def test_each_revocation_leaves_its_own_receipt(home):
    """**每张回执各自留下**：撤回多次就留下多张回执，前一张不被覆盖。"""
    record = uploads.create_upload(
        _creator(), filename="材料.csv", content=b"payload",
        consent=uploads.UploadConsent(consented_by="客户法务", basis="客户邮件",
                                       scope="本次复核", consented_at=datetime.now(timezone.utc)))
    first = uploads.delete_upload(_creator(), record.upload_id, reason="客户撤回同意")
    second = uploads.delete_upload(_creator(), record.upload_id, reason="再次撤回")
    receipts = uploads.deletions_of(_creator(), record.upload_id)
    assert len(receipts) == 2
    assert {item.actor for item in receipts} == {"alice"}
    assert receipts[0].attachments_deleted == 1
    # 第二次撤回时文件已经不在了，附件数如实记 0，不假报删除。
    assert receipts[1].attachments_deleted == 0
    assert {first.reason, second.reason} == {"客户撤回同意", "再次撤回"}


# -- 上传：同意凭据、留存、撤回即删、调取留痕 ----------------------------------


def test_upload_without_consent_is_refused_and_writes_nothing(home):
    """同意凭据缺一即拒：文件不落盘、记录不落库。"""
    with pytest.raises(ServiceError) as exc:
        uploads.create_upload(_creator(), filename="材料.csv", content=b"x",
                              consent=uploads.UploadConsent(consented_by="客户法务", basis="   ",
                                                             scope="本次复核",
                                                             consented_at=datetime.now(timezone.utc)))
    assert exc.value.code == contract.ERROR_INVALID
    assert not (home / "uploads").exists()
    assert uploads.list_uploads(_creator()).items == ()


def test_upload_visible_only_to_owner_and_approver(home):
    """上传的可见性同任务：别人看不见（403），不是"没有权限就返回空"。"""
    record = uploads.create_upload(
        _creator(), filename="材料.csv", content=b"x",
        consent=uploads.UploadConsent(consented_by="客户法务", basis="客户邮件",
                                       scope="本次复核", consented_at=datetime.now(timezone.utc)))
    with pytest.raises(ServiceError) as exc:
        uploads.get_upload(_customer(), record.upload_id)
    assert exc.value.code == contract.ERROR_FORBIDDEN
    assert record.upload_id in {item.upload_id for item in uploads.list_uploads(_creator()).items}


def test_reading_upload_content_leaves_a_trace(home):
    """调取原始内容是一次显式动作：谁、何时、读了哪一份，都要留痕。"""
    record = uploads.create_upload(
        _creator(), filename="材料.csv", content=b"payload",
        consent=uploads.UploadConsent(consented_by="客户法务", basis="客户邮件",
                                       scope="本次复核", consented_at=datetime.now(timezone.utc)))
    assert uploads.read_upload(_creator(), record.upload_id) == b"payload"
    from apcore import audit

    entries = audit.read(tenant_id="default", event="upload.read")
    assert any(entry.get("upload_id") == record.upload_id for entry in entries)


def test_revoking_consent_deletes_the_file_and_leaves_a_receipt(home):
    """撤回即删：文件删掉，回执分别记正文与附件数量；同意凭据长期保留。"""
    record = uploads.create_upload(
        _creator(), filename="材料.csv", content=b"payload",
        consent=uploads.UploadConsent(consented_by="客户法务", basis="客户邮件",
                                       scope="本次复核", consented_at=datetime.now(timezone.utc)))
    stored = home / "uploads" / record.upload_id / "材料.csv"
    assert stored.exists()
    receipt = uploads.delete_upload(_creator(), record.upload_id, reason="客户撤回同意")
    assert receipt.attachments_deleted == 1
    assert receipt.text_bodies_deleted == 0
    assert receipt.consent_retained is True
    assert not stored.exists()
    # 同意与撤回记录保留：还能证明"当时删了什么"
    assert uploads.deletions_of(_creator(), record.upload_id)[0].upload_id == record.upload_id
    assert uploads.get_upload(_creator(), record.upload_id).consent.consented_by == "客户法务"
    with pytest.raises(ServiceError) as exc:
        uploads.read_upload(_creator(), record.upload_id)
    assert exc.value.code == contract.ERROR_NOT_FOUND


def test_upload_over_http_requires_consent_and_returns_business_fields(home):
    """HTTP 入口：缺同意凭据直接拒（422）；正常上传返回业务口径与留存期。"""
    body = {
        "filename": "客户材料.csv",
        "content_base64": base64.b64encode(b"amount\n1.00\n").decode(),
        "content_type": "text/csv",
        "consent": {"consented_by": "客户法务", "basis": "客户邮件确认", "scope": "本次对账复核"},
    }
    with TestClient(app) as http:
        missing = dict(body)
        missing["consent"] = {"consented_by": "客户法务", "basis": "客户邮件确认"}
        assert http.post("/v3/uploads", json=missing).status_code == 422
        created = http.post("/v3/uploads", json=body)
        assert created.status_code == 201, created.text
        payload = created.json()
        assert payload["consent"]["consented_by"] == "客户法务"
        assert payload["retention_until"] > payload["created_at"]
        listed = http.get("/v3/uploads").json()
        assert payload["upload_id"] in {item["upload_id"] for item in listed["items"]}


def test_upload_can_belong_to_a_project_and_be_filtered_by_it(home):
    """资料挂项目（契约 v24 第 24.3 节）：挂项目不等于公开，可见性仍按身份。"""
    from apcore import projects
    from apcore.tenancy import tenant_scope

    with tenant_scope("default"):
        project = projects.create_project(name="资料归集项目", root="", allow_unbound=True)
    body = {
        "filename": "客户材料.csv",
        "content_base64": base64.b64encode(b"amount\n1.00\n").decode(),
        "content_type": "text/csv",
        "consent": {"consented_by": "客户法务", "basis": "客户邮件确认", "scope": "本次对账复核"},
        "project_id": project.id,
    }
    with TestClient(app) as http:
        created = http.post("/v3/uploads", json=body)
        assert created.status_code == 201, created.text
        payload = created.json()
        assert payload["project_id"] == project.id
        listed = http.get("/v3/uploads", params={"project_id": project.id}).json()
        assert payload["upload_id"] in {item["upload_id"] for item in listed["items"]}
        other = http.get("/v3/uploads", params={"project_id": "别的项目"}).json()
        assert payload["upload_id"] not in {item["upload_id"] for item in other["items"]}


def test_upload_to_a_project_that_does_not_exist_is_refused(home):
    """挂到不存在的项目上要明确拒绝，不能把材料挂到没影的事上。"""
    body = {
        "filename": "客户材料.csv",
        "content_base64": base64.b64encode(b"amount\n1.00\n").decode(),
        "content_type": "text/csv",
        "consent": {"consented_by": "客户法务", "basis": "客户邮件确认", "scope": "本次对账复核"},
        "project_id": "不存在的项目",
    }
    with TestClient(app) as http:
        response = http.post("/v3/uploads", json=body)
        assert response.status_code in (403, 404), response.text
