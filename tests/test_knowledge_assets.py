"""E1 阶段一回归：经验资产目录与移交导出。

这些测试不调用模型、不消耗额度：它们用本地临时目录与手工构造的产物驱动，
检查的是**契约与实现**——目录只收已发布经验、按项目归集、已撤回标「现在不可用」、
对外视图不出现内部旋钮、可见性默认最紧、移交导出件逐条摘要可复算。

不检查界面：资产目录的界面属工作台侧的接入（照契约接即可）。
"""
from __future__ import annotations

import hashlib
import json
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
from apcore.knowledge.assets import (
    EXPORT_VERSION,
    catalog_digest,
    content_digest,
    entry_payload,
    export_assets,
    list_assets,
    scope_roots,
)
from apcore.knowledge.workbench import (
    VIEW_CLIENT,
    VIEW_INTERNAL,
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
               scope: str = "P-001.report"):
    return propose_from_source(task_id=task.task_id, title="先对账再汇总",
                                statement="出报告前先逐笔对账。", scope=scope,
                                version=1, source=CandidateSource(kind="run", ref=run.run_id),
                                actor=actor, store=store)


def _published(store: TaskStore, tmp_path, *, actor: str = "owner",
               scope: str = "P-001.report") -> str:
    """造一条**已发布**的经验，返回它的候选号。"""
    task, run = _ended_run(store, "提出任务")
    candidate = _candidate(store, task, run, actor=actor, scope=scope)
    new_task, new_run = _ended_run(store, "验证任务")
    _deliver(store, tmp_path / "ws", new_run)
    registry = KnowledgeRegistry(store)
    validation = registry.evaluate(candidate.candidate_id, actor=actor,
                                    reason="在新任务上验证",
                                    validation_task_id=new_task.task_id,
                                    validation_run_id=new_run.run_id)
    assert validation.verdict == "passed"
    publish_candidate(candidate.candidate_id, approver="owner", approved_at=FIXED_AT,
                      basis="验证通过且反例已读", reason="同意发布", identity=_owner())
    return candidate.candidate_id


def _owner() -> Identity:
    return Identity(tenant_id="default", principal="owner",
                    scopes=frozenset(contract.SCOPES))


def _reader() -> Identity:
    return Identity(tenant_id="default", principal="reader",
                    scopes=frozenset({contract.SCOPE_READ}))


def _creator() -> Identity:
    return Identity(tenant_id="default", principal="product",
                    scopes=frozenset({contract.SCOPE_READ}))


# -- 目录只收已发布经验 -----------------------------------------------------


def test_catalog_only_lists_published_experiences(store, tmp_path):
    """候选不进目录；发布了才进。"""
    task, run = _ended_run(store, "提出任务")
    _candidate(store, task, run, actor="owner")
    # 只是候选（未发布）——目录里没有它。
    assert list_assets(_owner()).total == 0

    published = _published(store, tmp_path, actor="owner")
    catalog = list_assets(_owner())
    assert catalog.total == 1
    assert catalog.projects[0].items[0].candidate_id == published


# -- 按项目归集 -------------------------------------------------------------


def test_catalog_groups_by_project(store, tmp_path):
    """归集维度是项目：适用范围根段＝项目号，同项目归在一组。"""
    _published(store, tmp_path, actor="owner", scope="P-001.report")
    _published(store, tmp_path, actor="owner", scope="P-002.report")
    catalog = list_assets(_owner())
    assert [group.project_id for group in catalog.projects] == ["P-001", "P-002"]
    assert catalog.total == 2
    assert all(group.count == 1 for group in catalog.projects)


def test_multi_scope_experience_appears_under_each_project_but_counts_once(store, tmp_path):
    """一条经验适用多个范围时，在每个相关项目下各出现一次，总量按条目去重。"""
    _published(store, tmp_path, actor="owner", scope="P-001.report+P-003.report")
    catalog = list_assets(_owner())
    assert [group.project_id for group in catalog.projects] == ["P-001", "P-003"]
    assert catalog.total == 1
    item = catalog.projects[0].items[0]
    assert item.project_ids == ("P-001", "P-003")
    assert item.project_id == "P-001"


def test_project_name_comes_from_the_ledger_and_is_blank_when_unknown(store, tmp_path):
    """项目名取台账；台账里查不到就留空，不猜。"""
    from apcore.projects import create_project

    root = tmp_path / "work"
    root.mkdir(parents=True, exist_ok=True)
    create_project(name="销售对账", root=str(root), project_id="P-001",
                   tenant_id="default")
    _published(store, tmp_path, actor="owner", scope="P-001.report")
    catalog = list_assets(_owner())
    assert catalog.projects[0].project_name == "销售对账"

    _published(store, tmp_path, actor="owner", scope="P-999.report")
    catalog = list_assets(_owner())
    blank = [group for group in catalog.projects if group.project_id == "P-999"][0]
    assert blank.project_name == ""


def test_scope_roots_splits_segments_and_ignores_blanks():
    assert scope_roots("P-001.report") == ("P-001",)
    assert scope_roots("a.b+c.d") == ("a", "c")
    assert scope_roots("") == ()
    assert scope_roots("+") == ()


# -- 已撤回：仍在目录里，但标「现在不可用」 ---------------------------------


def test_revoked_experience_stays_in_catalog_but_is_marked_unavailable(store, tmp_path):
    """撤回是收权不是删除：历史要看得见，但"现在可用吗"要如实说。"""
    candidate_id = _published(store, tmp_path, actor="owner")
    revoke_candidate(candidate_id, approver="owner", approved_at=FIXED_AT,
                     basis="反例已确认", reason="撤回这条经验", identity=_owner())
    catalog = list_assets(_owner())
    item = catalog.projects[0].items[0]
    assert item.candidate_id == candidate_id
    assert item.available is False
    assert item.revoked is True
    assert item.revoked_by == "owner"


# -- 视图与可见性 -----------------------------------------------------------


def test_client_view_has_no_internal_knobs(store, tmp_path):
    """对外视图不带内部旋钮；完整视图才带。"""
    _published(store, tmp_path, actor="owner")
    client = list_assets(_owner(), view=VIEW_CLIENT)
    payload = client.projects[0].items[0].model_dump()
    for field in ("task_id", "source_ref", "capability_id", "publication_ids",
                  "validation_run_ids"):
        assert field not in payload

    internal = list_assets(_owner(), view=VIEW_INTERNAL)
    internal_payload = internal.projects[0].items[0].model_dump()
    assert internal_payload["task_id"]
    assert internal_payload["capability_id"].startswith("experience_")


def test_default_view_is_the_clipped_one(store, tmp_path):
    _published(store, tmp_path, actor="owner")
    default = list_assets(_owner())
    assert default.model_dump() == list_assets(_owner(), view=VIEW_CLIENT).model_dump()


def test_invalid_view_is_rejected(store, tmp_path):
    with pytest.raises(ServiceError) as exc:
        list_assets(_owner(), view="everything")
    assert exc.value.code == contract.ERROR_INVALID


def test_visibility_is_creator_only_by_default(store, tmp_path):
    """默认最紧：别的读主体看不见，带人批准权限的主体看得见全部。"""
    _published(store, tmp_path, actor="product")
    assert list_assets(_creator()).total == 1
    assert list_assets(_reader()).total == 0
    assert list_assets(_owner()).total == 1


def test_read_requires_read_scope(store, tmp_path):
    blind = Identity(tenant_id="default", principal="owner", scopes=frozenset())
    with pytest.raises(ServiceError) as exc:
        list_assets(blind)
    assert exc.value.code == contract.ERROR_FORBIDDEN


# -- 移交导出 ---------------------------------------------------------------


def test_export_carries_no_internal_knobs_and_only_visible_entries(store, tmp_path):
    """移交导出只出对外口径，且只含调用方看得见的条目。"""
    _published(store, tmp_path, actor="product")
    export = export_assets(_owner())
    assert export.schema_version == EXPORT_VERSION
    assert export.tenant_id == "default"
    assert len(export.entries) == 1
    payload = export.entries[0].model_dump()
    for field in ("task_id", "source_ref", "capability_id", "owner", "tenant_id"):
        assert field not in payload

    # 导出不放宽可见性：别的读主体导不到别人的经验。
    assert export_assets(_reader()).entries == ()
    assert len(export_assets(_creator()).entries) == 1


def test_export_entry_digest_can_be_recomputed(store, tmp_path):
    """逐条摘要可复算：对方拿收到的内容重算能对上，说明没被改过。"""
    _published(store, tmp_path, actor="owner")
    export = export_assets(_owner())
    entry = export.entries[0]
    payload = entry.model_dump(mode="json")
    payload.pop("content_digest")
    expected = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                         separators=(",", ":")).encode("utf-8")).hexdigest()
    assert entry.content_digest == expected
    assert entry.content_digest == content_digest(entry_payload(entry))


def test_catalog_digest_covers_the_whole_list(store, tmp_path):
    """整体摘要由逐条摘要按顺序串起来再算。"""
    _published(store, tmp_path, actor="owner", scope="P-001.report")
    _published(store, tmp_path, actor="owner", scope="P-002.report")
    export = export_assets(_owner())
    digests = [entry.content_digest for entry in export.entries]
    assert export.catalog_digest == catalog_digest(digests)
    assert export.catalog_digest != catalog_digest(list(reversed(digests)))


def test_export_marks_revoked_entries_as_unavailable(store, tmp_path):
    candidate_id = _published(store, tmp_path, actor="owner")
    revoke_candidate(candidate_id, approver="owner", approved_at=FIXED_AT,
                     basis="反例已确认", reason="撤回这条经验", identity=_owner())
    export = export_assets(_owner())
    entry = export.entries[0]
    assert entry.available is False
    assert entry.revoked is True


def test_export_does_not_change_any_record(store, tmp_path):
    """导出是只读的：前后候选状态与事件条数都不变。"""
    candidate_id = _published(store, tmp_path, actor="owner")
    ledger = KnowledgeLedger(store)
    before = ledger.current(candidate_id)
    registry = KnowledgeRegistry(store)
    publications_before = len(registry.publications_for(candidate_id))
    export_assets(_owner())
    assert ledger.current(candidate_id) == before
    assert len(registry.publications_for(candidate_id)) == publications_before


# -- HTTP 入口 --------------------------------------------------------------


def test_http_exposes_the_two_read_paths(store, tmp_path):
    with TestClient(app) as http:
        schema = http.get("/openapi.json").json()
        paths = schema["paths"]
        assert "/v3/knowledge/assets" in paths
        assert "/v3/knowledge/assets/export" in paths
        assert "get" in paths["/v3/knowledge/assets"]
        assert "get" in paths["/v3/knowledge/assets/export"]


def test_http_returns_catalog_and_export(store, tmp_path):
    _published(store, tmp_path, actor="owner")
    with TestClient(app) as http:
        body = http.get("/v3/knowledge/assets").json()
        assert body["total"] == 1
        assert body["projects"][0]["project_id"] == "P-001"
        assert "task_id" not in body["projects"][0]["items"][0]

        exported = http.get("/v3/knowledge/assets/export").json()
        assert exported["schema_version"] == EXPORT_VERSION
        assert len(exported["entries"]) == 1
        assert exported["entries"][0]["content_digest"]
        assert exported["catalog_digest"]
