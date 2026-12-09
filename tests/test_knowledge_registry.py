"""M4 段 2 回归：验证必须发生在新任务上，发布要人批准、要有通过的验证、要带反例。

这些测试不调用模型、不消耗额度：验证读数由产品自己的交付检查结果算出来，
测试用本地临时目录与手工构造的交付产物驱动。
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from apcore.knowledge import (
    CandidateApproval,
    CandidateSource,
    KnowledgeLedger,
    KnowledgeRegistry,
    Publication,
    PublicationRefused,
    Validation,
    propose_from_source,
)
from apcore.knowledge.registry import PUBLICATION_KIND, VALIDATION_KIND
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.store import TaskStore
from apcore.verification.artifacts import CsvSum
from apcore.verification.delivery import DeliverySpec, create_delivery


FIXED_AT = "2026-12-09T00:00:00+00:00"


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


def _approval(approver: str = "owner") -> CandidateApproval:
    return CandidateApproval(approver=approver,
                             approved_at=datetime.fromisoformat(FIXED_AT),
                             basis="在新任务上验证通过，且反例已读")


def _ended_run(store: TaskStore, title: str = "任务"):
    """建一个任务并跑完一次运行（验证读数只认终态）。"""
    task = store.create_task(title, RevisionSpec(request_text="核验产物", objective="正确交付",
                                                 criteria=("总额正确",)))
    run = store.create_run(task.task_id, task.current_revision_id, "executor-v1")
    lease = store.claim_run(run.run_id, "worker", 60)
    store.finish_run(lease, RunStatus.ENDED)
    return task, run


def _deliver(store: TaskStore, workspace, run, expected: str = "30.50"):
    """给一次已结束的运行造一份交付证据（检查结论由产品算出）。"""
    (workspace / "sales.csv").write_text("amount\n10.00\n20.50\n", encoding="utf-8")
    specs = (DeliverySpec(path="sales.csv",
                           criteria=(CsvSum(id="criterion-1", column="amount",
                                            expected=Decimal(expected)),)),)
    return create_delivery(store, run.run_id, workspace, specs)


def _candidate(store: TaskStore, task, run):
    """从已记录的事实提出一条候选（候选归属在提出它的任务上）。"""
    return propose_from_source(task_id=task.task_id, title="先对账再汇总",
                                statement="出报告前先逐笔对账。", scope="project.alpha.report",
                                version=1, source=CandidateSource(kind="run", ref=run.run_id),
                                actor="product", store=store)


# -- 验证必须发生在新任务上 -------------------------------------------------


def test_validation_must_happen_on_a_new_task(store):
    """不能用提出时的同一批材料复问：验证任务必须不同于候选的归属任务。"""
    task, run = _ended_run(store, "提出任务")
    candidate = _candidate(store, task, run)
    registry = KnowledgeRegistry(store)
    with pytest.raises(ValueError):
        registry.evaluate(candidate.candidate_id, actor="product", reason="自证",
                          validation_task_id=task.task_id, validation_run_id=run.run_id)
    assert KnowledgeLedger(store).current(candidate.candidate_id).state == "proposed"


def test_validation_must_not_reuse_the_source_run(store):
    """验证运行也不能是候选来源的那一次运行。"""
    task, run = _ended_run(store, "提出任务")
    candidate = _candidate(store, task, run)
    other_task, other_run = _ended_run(store, "另一个任务")
    registry = KnowledgeRegistry(store)
    with pytest.raises(ValueError):
        registry.evaluate(candidate.candidate_id, actor="product", reason="复问",
                          validation_task_id=other_task.task_id, validation_run_id=run.run_id)


def test_unknown_candidate_cannot_be_evaluated(store):
    registry = KnowledgeRegistry(store)
    with pytest.raises(LookupError):
        registry.evaluate("kc-nope", actor="product", reason="验证",
                          validation_task_id="t-1", validation_run_id="r-1")


# -- 读数只看终态产物 -------------------------------------------------------


def test_passed_new_task_validation_moves_candidate_to_evaluated(store, tmp_path):
    task, run = _ended_run(store, "提出任务")
    candidate = _candidate(store, task, run)
    new_task, new_run = _ended_run(store, "验证任务")
    _deliver(store, tmp_path, new_run, expected="30.50")

    registry = KnowledgeRegistry(store)
    validation = registry.evaluate(candidate.candidate_id, actor="product", reason="新任务上验证通过",
                                   validation_task_id=new_task.task_id, validation_run_id=new_run.run_id)

    assert validation.verdict == "passed"
    assert validation.task_id == new_task.task_id
    assert validation.checked_criteria == ("criterion-1",)
    current = KnowledgeLedger(store).current(candidate.candidate_id)
    assert current.state == "evaluated"
    assert current.verification_ref == validation.validation_id
    assert current.validation_task_id == new_task.task_id


def test_failed_validation_keeps_candidate_proposed_and_keeps_the_attempt(store, tmp_path):
    """验证未通过时候选留在"已提出"，但这次尝试作为被否定的尝试留在验证记录里。"""
    task, run = _ended_run(store, "提出任务")
    candidate = _candidate(store, task, run)
    new_task, new_run = _ended_run(store, "验证任务")
    _deliver(store, tmp_path, new_run, expected="999.00")  # 检查不通过

    registry = KnowledgeRegistry(store)
    validation = registry.evaluate(candidate.candidate_id, actor="product", reason="新任务上验证",
                                   validation_task_id=new_task.task_id, validation_run_id=new_run.run_id)

    assert validation.verdict == "failed"
    assert KnowledgeLedger(store).current(candidate.candidate_id).state == "proposed"
    assert len(registry.validations(candidate.candidate_id)) == 1


def test_missing_measurement_is_unknown_not_pass(store):
    """缺测记未知，不冒充通过。"""
    task, run = _ended_run(store, "提出任务")
    candidate = _candidate(store, task, run)
    new_task, new_run = _ended_run(store, "验证任务")  # 没有交付证据

    registry = KnowledgeRegistry(store)
    validation = registry.evaluate(candidate.candidate_id, actor="product", reason="新任务上验证",
                                   validation_task_id=new_task.task_id, validation_run_id=new_run.run_id)

    assert validation.verdict == "unknown"
    assert KnowledgeLedger(store).current(candidate.candidate_id).state == "proposed"


def test_unfinished_run_cannot_be_a_passed_validation(store):
    """运行没结束时结论是未知——验证只看终态。"""
    from apcore.tasks.store import TaskStore as _TS  # noqa: F401

    task, run = _ended_run(store, "提出任务")
    candidate = _candidate(store, task, run)
    new_task = store.create_task("未跑完的任务", RevisionSpec(request_text="核验", objective="交付",
                                                              criteria=("总额正确",)))
    pending = store.create_run(new_task.task_id, new_task.current_revision_id, "executor-v1")

    registry = KnowledgeRegistry(store)
    validation = registry.evaluate(candidate.candidate_id, actor="product", reason="新任务上验证",
                                   validation_task_id=new_task.task_id, validation_run_id=pending.run_id)
    assert validation.verdict == "unknown"


def test_caller_cannot_declare_the_validation_passed(store):
    """调用方不能自己声明"验证通过"：结论只有一种算法。"""
    import inspect

    signature = inspect.signature(KnowledgeRegistry.evaluate)
    assert "verdict" not in signature.parameters
    assert "passed" not in signature.parameters


# -- 发布 -------------------------------------------------------------------


def _evaluated(store, tmp_path):
    task, run = _ended_run(store, "提出任务")
    candidate = _candidate(store, task, run)
    new_task, new_run = _ended_run(store, "验证任务")
    _deliver(store, tmp_path, new_run, expected="30.50")
    registry = KnowledgeRegistry(store)
    registry.evaluate(candidate.candidate_id, actor="product", reason="新任务上验证通过",
                       validation_task_id=new_task.task_id, validation_run_id=new_run.run_id)
    return registry, candidate


def test_publishing_requires_a_human_approval(store, tmp_path):
    """所有者 2026-12-09 裁决：发布要人批准，缺批准直接拒发。"""
    registry, candidate = _evaluated(store, tmp_path)
    with pytest.raises(PublicationRefused):
        registry.publish(candidate.candidate_id, actor="product", reason="想直接发", approval=None)
    assert KnowledgeLedger(store).current(candidate.candidate_id).state == "evaluated"
    assert registry.publications_for(candidate.candidate_id) == ()


def test_publishing_requires_a_passed_new_task_validation(store, tmp_path):
    """没有通过的新任务验证就不存在发布。"""
    task, run = _ended_run(store, "提出任务")
    candidate = _candidate(store, task, run)
    registry = KnowledgeRegistry(store)
    with pytest.raises(PublicationRefused):
        registry.publish(candidate.candidate_id, actor="owner", reason="想直接发", approval=_approval())


def test_publishing_requires_the_candidate_to_be_evaluated(store, tmp_path):
    """发布是评估之后的事：还没验证过的候选不许发布。"""
    task, run = _ended_run(store, "提出任务")
    candidate = _candidate(store, task, run)
    registry = KnowledgeRegistry(store)
    with pytest.raises(PublicationRefused):
        registry.publish(candidate.candidate_id, actor="owner", reason="想直接发", approval=_approval())
    assert KnowledgeLedger(store).current(candidate.candidate_id).state == "proposed"


def test_a_published_candidate_cannot_be_published_again(store, tmp_path):
    registry, candidate = _evaluated(store, tmp_path)
    registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布", approval=_approval())
    with pytest.raises(PublicationRefused):
        registry.publish(candidate.candidate_id, actor="owner", reason="再发一次", approval=_approval())
    assert len(registry.publications_for(candidate.candidate_id)) == 1


def test_publication_records_the_validation_the_approval_and_the_rejections(store, tmp_path):
    """发布记录要能读到：在哪次验证上通过、被否定过几次、谁批的、凭什么。"""
    task, run = _ended_run(store, "提出任务")
    candidate = _candidate(store, task, run)
    registry = KnowledgeRegistry(store)
    # 先来一次被否定的尝试（候选留在"已提出"）
    bad_task, bad_run = _ended_run(store, "验证任务一")
    _deliver(store, tmp_path, bad_run, expected="999.00")
    registry.evaluate(candidate.candidate_id, actor="product", reason="新任务上验证",
                      validation_task_id=bad_task.task_id, validation_run_id=bad_run.run_id)
    # 再来一次通过的验证（候选进入"已评估"）
    good_task, good_run = _ended_run(store, "验证任务二")
    _deliver(store, tmp_path, good_run, expected="30.50")
    passed = registry.evaluate(candidate.candidate_id, actor="product", reason="新任务上验证通过",
                               validation_task_id=good_task.task_id, validation_run_id=good_run.run_id)

    publication = registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布",
                                    approval=_approval())

    assert publication.validation_ref == passed.validation_id
    assert publication.validation_task_id == good_task.task_id
    assert publication.validation_run_id == good_run.run_id
    assert publication.rejected_attempts == 1
    assert len(publication.rejected_attempt_refs) == 1
    assert publication.approval.approver == "owner"
    assert publication.scope == "project.alpha.report"
    assert publication.version == 1


def test_publication_carries_no_permission_field():
    """发布不扩张权限：多写一个授权字段即校验失败。"""
    values = Publication(
        publication_id="kc-1:p0001", candidate_id="kc-1", task_id="t-1",
        scope="project.alpha.report", version=1, validation_ref="kc-1:v0001",
        validation_task_id="t-2", validation_run_id="r-2", rejected_attempts=0,
        approval=_approval(), at=datetime.fromisoformat(FIXED_AT), actor="owner",
        reason="发布",
    ).model_dump()
    values["permissions"] = ["file.write"]
    with pytest.raises(ValidationError):
        Publication(**values)


def test_publication_and_candidate_state_land_together(store, tmp_path):
    """发布事件与候选的"已发布"记录在同一次写事务里落库，不留半截状态。"""
    registry, candidate = _evaluated(store, tmp_path)
    registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布", approval=_approval())

    current = KnowledgeLedger(store).current(candidate.candidate_id)
    assert current.state == "published"
    assert current.approval is not None and current.approval.approver == "owner"
    assert current.verification_ref == registry.publications_for(candidate.candidate_id)[0].validation_ref


def test_a_failed_publication_leaves_no_half_state(store, tmp_path):
    """发布事务里任何一步失败，候选都不许变成"已发布"。"""
    registry, candidate = _evaluated(store, tmp_path)
    original = registry._insert_publication

    def boom(*args, **kwargs):
        raise RuntimeError("publication write failed")

    registry._insert_publication = staticmethod(boom)
    try:
        with pytest.raises(RuntimeError):
            registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布",
                             approval=_approval())
    finally:
        registry._insert_publication = original
    assert KnowledgeLedger(store).current(candidate.candidate_id).state == "evaluated"
    assert registry.publications_for(candidate.candidate_id) == ()


def test_publication_events_are_only_appended(store, tmp_path):
    registry, candidate = _evaluated(store, tmp_path)
    registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布", approval=_approval())
    history = KnowledgeLedger(store).history(candidate.candidate_id)
    assert [item.state for item in history] == ["proposed", "evaluated", "published"]
    assert history[0].state == "proposed"  # 旧记录一个字节都没改


def test_validation_records_are_only_appended(store, tmp_path):
    """验证读数逐条追加，既有读数一个字节都不改。"""
    task, run = _ended_run(store, "提出任务")
    candidate = _candidate(store, task, run)
    registry = KnowledgeRegistry(store)
    # 两次都没有通过的验证：候选留在"已提出"，两次尝试都留档
    for index in (1, 2):
        other_task, other_run = _ended_run(store, f"验证任务{index}")
        _deliver(store, tmp_path, other_run, expected="999.00")
        registry.evaluate(candidate.candidate_id, actor="product", reason="新任务上验证",
                          validation_task_id=other_task.task_id, validation_run_id=other_run.run_id)
    with store._connection() as conn:
        rows = conn.execute("SELECT id, data FROM records WHERE kind=? ORDER BY id",
                            (VALIDATION_KIND,)).fetchall()
    assert [row[0] for row in rows] == [f"{candidate.candidate_id}:v0001",
                                        f"{candidate.candidate_id}:v0002"]
    assert [item.verdict for item in registry.validations(candidate.candidate_id)] == ["failed", "failed"]
    assert KnowledgeLedger(store).current(candidate.candidate_id).state == "proposed"


def test_publication_events_use_their_own_kind(store, tmp_path):
    registry, candidate = _evaluated(store, tmp_path)
    registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布", approval=_approval())
    with store._connection() as conn:
        kinds = {row[0] for row in conn.execute(
            "SELECT kind FROM records WHERE kind IN (?,?)", (VALIDATION_KIND, PUBLICATION_KIND))}
    assert kinds == {VALIDATION_KIND, PUBLICATION_KIND}


def test_publications_are_readable_in_scope_only(store, tmp_path):
    registry, candidate = _evaluated(store, tmp_path)
    registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布", approval=_approval())
    in_alpha = registry.publications_in_scope("project.alpha.report")
    assert [item.candidate_id for item in in_alpha] == [candidate.candidate_id]
    assert registry.publications_in_scope("project.beta.report") == ()


def test_validation_record_shape_is_strict():
    """验证读数是结构化字段：结论只能是三种取值。"""
    values = Validation(
        validation_id="kc-1:v0001", candidate_id="kc-1", task_id="t-2", run_id="r-2",
        verdict="passed", detail="交付检查全部通过", at=datetime.fromisoformat(FIXED_AT),
        actor="product",
    ).model_dump()
    values["verdict"] = "看起来没问题"
    with pytest.raises(ValidationError):
        Validation(**values)
