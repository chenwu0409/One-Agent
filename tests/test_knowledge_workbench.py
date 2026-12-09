"""M4 段 5 回归：经验知识层的对外接口（M4-T10）。

这些测试不调用模型、不消耗额度：它们用本地临时目录与手工构造的产物驱动，
检查的是**契约与实现**——归属标识、可见性判定、视图裁剪、两个批准入口。

不检查界面：M4 的验收不含界面证据（Electron 客户端属 M4 之后的包）。
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from apcore import contract
from apcore.api import app
from apcore.knowledge import (
    CandidateSource,
    KnowledgeLedger,
    KnowledgeRegistry,
    propose_from_source,
)
from apcore.knowledge.workbench import (
    VIEW_CLIENT,
    VIEW_INTERNAL,
    get_candidate,
    list_adoptions,
    list_candidates,
    list_experiences,
    list_revocations,
    publish_candidate,
    revoke_candidate,
)
from apcore.service import ServiceError
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.store import TaskStore
from apcore.tenancy import Identity
from apcore.verification.artifacts import CsvSum
from apcore.verification.delivery import DeliverySpec, create_delivery

FIXED_AT = datetime.fromisoformat("2026-12-09T00:00:00+00:00")


@pytest.fixture()
def home(tmp_path, monkeypatch):
    from apcore.memory import layers

    path = tmp_path / "home"
    monkeypatch.setenv("AP_HOME", str(path))
    layers.bootstrap_in(path)
    return path


@pytest.fixture()
def store(home):
    return TaskStore(home / "state" / "task_runtime.sqlite")


def _ended_run(store: TaskStore, title: str = "任务"):
    task = store.create_task(title, RevisionSpec(request_text="核验产物", objective="正确交付",
                                                 criteria=("总额正确",)))
    run = store.create_run(task.task_id, task.current_revision_id, "executor-v1")
    lease = store.claim_run(run.run_id, "worker", 60)
    store.finish_run(lease, RunStatus.ENDED)
    return task, run


def _deliver(store: TaskStore, workspace, run, expected: str = "30.50"):
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "sales.csv").write_text("amount\n10.00\n20.50\n", encoding="utf-8")
    specs = (DeliverySpec(path="sales.csv",
                           criteria=(CsvSum(id="criterion-1", column="amount",
                                            expected=Decimal(expected)),)),)
    return create_delivery(store, run.run_id, workspace, specs)


def _candidate(store: TaskStore, task, run, *, actor: str = "product",
               scope: str = "project.alpha.report"):
    return propose_from_source(task_id=task.task_id, title="先对账再汇总",
                                statement="出报告前先逐笔对账。", scope=scope,
                                version=1, source=CandidateSource(kind="run", ref=run.run_id),
                                actor=actor, store=store)


def _evaluated_candidate(store: TaskStore, tmp_path, *, actor: str = "product"):
    """一条"已评估"（有通过的新任务验证）的候选——可发布。"""
    task, run = _ended_run(store, "提出任务")
    candidate = _candidate(store, task, run, actor=actor)
    new_task, new_run = _ended_run(store, "验证任务")
    _deliver(store, tmp_path / "ws", new_run)
    registry = KnowledgeRegistry(store)
    validation = registry.evaluate(candidate.candidate_id, actor="product",
                                    reason="在新任务上验证",
                                    validation_task_id=new_task.task_id,
                                    validation_run_id=new_run.run_id)
    assert validation.verdict == "passed"
    return candidate


def _owner() -> Identity:
    return Identity(tenant_id="default", principal="owner",
                    scopes=frozenset(contract.SCOPES))


def _reader() -> Identity:
    return Identity(tenant_id="default", principal="reader",
                    scopes=frozenset({contract.SCOPE_READ}))


def _stranger() -> Identity:
    return Identity(tenant_id="default", principal="stranger",
                    scopes=frozenset({contract.SCOPE_READ}))


# -- 归属标识与视图裁剪 -----------------------------------------------------


def test_candidate_view_carries_ownership_and_clips_internal_knobs(store, tmp_path):
    """对外视图带归属标识，且不出现内部旋钮；完整视图才带内部标识。"""
    candidate = _evaluated_candidate(store, tmp_path)
    client = get_candidate(candidate.candidate_id, _owner(), view=VIEW_CLIENT)
    assert client.owner == "product"
    assert client.tenant_id == "default"
    assert client.state == "evaluated"
    payload = client.model_dump()
    for field in ("task_id", "source_ref", "capability_id", "validation_run_ids"):
        assert field not in payload

    internal = get_candidate(candidate.candidate_id, _owner(), view=VIEW_INTERNAL)
    assert internal.task_id == candidate.task_id
    assert internal.source_ref
    assert internal.capability_id == f"experience_{candidate.candidate_id}"
    assert internal.validation_run_ids


def test_default_view_is_the_clipped_one(store, tmp_path):
    """默认视图是裁剪后的对外视图（不给内部标识）。"""
    candidate = _evaluated_candidate(store, tmp_path)
    default = get_candidate(candidate.candidate_id, _owner())
    assert default.model_dump() == get_candidate(candidate.candidate_id, _owner(),
                                                 view=VIEW_CLIENT).model_dump()
    assert "task_id" not in default.model_dump()


def test_invalid_view_is_rejected(store, tmp_path):
    candidate = _evaluated_candidate(store, tmp_path)
    with pytest.raises(ServiceError) as exc:
        get_candidate(candidate.candidate_id, _owner(), view="everything")
    assert exc.value.code == contract.ERROR_INVALID


# -- 可见性 -----------------------------------------------------------------


def test_default_visibility_is_creator_only(store, tmp_path):
    """同一租户内默认"仅创建者可见"；带人批准权限的主体可见全部。"""
    candidate = _evaluated_candidate(store, tmp_path, actor="product")
    creator = Identity(tenant_id="default", principal="product",
                       scopes=frozenset({contract.SCOPE_READ}))
    assert [item.candidate_id for item in list_candidates(creator).items] == [
        candidate.candidate_id]
    # 别的读主体看不见（默认最紧）。
    assert list_candidates(_reader()).items == ()
    # 带人批准权限的主体看得见——人得能看见候选才可能批准它。
    assert [item.candidate_id for item in list_candidates(_owner()).items] == [
        candidate.candidate_id]


def test_invisible_detail_is_forbidden_not_empty_data(store, tmp_path):
    """存在但看不见 → 403，不返回空数据冒充"没有权限"。"""
    candidate = _evaluated_candidate(store, tmp_path, actor="owner")
    with pytest.raises(ServiceError) as exc:
        get_candidate(candidate.candidate_id, _stranger())
    assert exc.value.code == contract.ERROR_FORBIDDEN


def test_cross_tenant_read_is_not_found(store, tmp_path):
    """跨租户读不到（物理隔离），按既有错误码返回 404。"""
    candidate = _evaluated_candidate(store, tmp_path)
    other = Identity(tenant_id="other", principal="owner", scopes=frozenset(contract.SCOPES))
    with pytest.raises(ServiceError) as exc:
        get_candidate(candidate.candidate_id, other)
    assert exc.value.code == contract.ERROR_NOT_FOUND


def test_read_requires_read_scope(store, tmp_path):
    candidate = _evaluated_candidate(store, tmp_path)
    blind = Identity(tenant_id="default", principal="owner", scopes=frozenset())
    with pytest.raises(ServiceError) as exc:
        get_candidate(candidate.candidate_id, blind)
    assert exc.value.code == contract.ERROR_FORBIDDEN


# -- 发布与撤回两个批准入口 -------------------------------------------------


def test_publish_endpoint_requires_human_approval(store, tmp_path):
    """发布要人批准：缺权限或缺批准留档都拒；带齐了才发布。"""
    candidate = _evaluated_candidate(store, tmp_path)
    reader = _reader()
    with pytest.raises(ServiceError) as exc:
        publish_candidate(candidate.candidate_id, approver="owner", approved_at=FIXED_AT,
                          basis="验证通过", reason="同意发布", identity=reader)
    assert exc.value.code == contract.ERROR_FORBIDDEN

    with pytest.raises(ServiceError) as exc:
        publish_candidate(candidate.candidate_id, approver="", approved_at=FIXED_AT,
                          basis="验证通过", reason="同意发布", identity=_owner())
    assert exc.value.code == contract.ERROR_INVALID

    publication = publish_candidate(candidate.candidate_id, approver="owner",
                                    approved_at=FIXED_AT, basis="验证通过且反例已读",
                                    reason="同意发布", identity=_owner())
    assert publication.candidate_id == candidate.candidate_id
    assert publication.approval.approver == "owner"
    assert KnowledgeLedger(store).current(candidate.candidate_id).state == "published"


def test_revoke_endpoint_takes_effect_immediately_and_history_stays_readable(store, tmp_path):
    """撤回经批准后即时生效；撤回前的引用与撤回记录仍然查得到。"""
    candidate = _evaluated_candidate(store, tmp_path)
    registry = KnowledgeRegistry(store)
    publish_candidate(candidate.candidate_id, approver="owner", approved_at=FIXED_AT,
                      basis="验证通过且反例已读", reason="同意发布", identity=_owner())
    registry.record_adoption(candidate.candidate_id, task_id="history-task",
                             run_id="history-run", scope="project.alpha.report",
                             actor="product", reason="撤回前的历史引用")

    with pytest.raises(ServiceError) as exc:
        revoke_candidate(candidate.candidate_id, approver="owner", approved_at=FIXED_AT,
                         basis="反例已确认", reason="撤回", identity=_reader())
    assert exc.value.code == contract.ERROR_FORBIDDEN

    revocation = revoke_candidate(candidate.candidate_id, approver="owner",
                                  approved_at=FIXED_AT, basis="反例已确认",
                                  reason="撤回这条经验", identity=_owner())
    assert revocation.approval.approver == "owner"
    # 即时生效：产品侧现在判它已撤回，新的采用被拒。
    assert registry.is_revoked(candidate.candidate_id)
    with pytest.raises(Exception):
        registry.record_adoption(candidate.candidate_id, task_id="t-2", run_id="r-2",
                                 scope="project.alpha.report", actor="product", reason="撤回后")
    # 历史可查：撤回记录与撤回前的引用都还在。
    assert [item.revocation_id for item in list_revocations(candidate.candidate_id,
                                                             _owner())] == [revocation.revocation_id]
    assert [item.adoption_id for item in list_adoptions(candidate.candidate_id,
                                                         _owner())] == [f"{candidate.candidate_id}:a0001"]


def test_experience_list_shows_revocation_and_stays_readable(store, tmp_path):
    """已发布经验列表里，撤回之后仍能读到（撤回只追加，历史不抹）。"""
    candidate = _evaluated_candidate(store, tmp_path, actor="owner")
    publish_candidate(candidate.candidate_id, approver="owner", approved_at=FIXED_AT,
                      basis="验证通过且反例已读", reason="同意发布", identity=_owner())
    before = list_experiences(_owner())
    assert [item.candidate_id for item in before.items] == [candidate.candidate_id]
    assert before.items[0].available is True

    revoke_candidate(candidate.candidate_id, approver="owner", approved_at=FIXED_AT,
                     basis="反例已确认", reason="撤回", identity=_owner())
    after = list_experiences(_owner())
    assert after.items[0].available is False
    assert after.items[0].revoked is True
    assert after.items[0].revoked_by == "owner"


# -- HTTP 入口 ---------------------------------------------------------------


def test_http_exposes_the_six_endpoints(store, tmp_path):
    """对外路径与操作 id 写死；工作台按契约接即可。"""
    with TestClient(app) as http:
        schema = http.get("/openapi.json").json()
        paths = schema["paths"]
        for path in ("/v3/knowledge/candidates",
                     "/v3/knowledge/candidates/{candidate_id}",
                     "/v3/knowledge/experiences",
                     "/v3/knowledge/experiences/{candidate_id}",
                     "/v3/knowledge/candidates/{candidate_id}/revocations",
                     "/v3/knowledge/candidates/{candidate_id}/adoptions"):
            assert path in paths, path
        assert "post" in paths["/v3/knowledge/candidates/{candidate_id}/publish"]
        assert "post" in paths["/v3/knowledge/candidates/{candidate_id}/revoke"]


def test_http_read_returns_the_clipped_view(store, tmp_path):
    candidate = _evaluated_candidate(store, tmp_path, actor="owner")
    with TestClient(app) as http:
        body = http.get("/v3/knowledge/candidates").json()
        assert body["items"][0]["candidate_id"] == candidate.candidate_id
        assert body["items"][0]["owner"] == "owner"
        assert "task_id" not in body["items"][0]
        detail = http.get(f"/v3/knowledge/candidates/{candidate.candidate_id}").json()
        assert detail["state"] == "evaluated"
        internal = http.get(
            f"/v3/knowledge/candidates/{candidate.candidate_id}?view=internal").json()
        assert internal["task_id"] == candidate.task_id


def test_http_missing_candidate_is_not_found(store):
    with TestClient(app) as http:
        assert http.get("/v3/knowledge/candidates/kc-nope").status_code == 404
