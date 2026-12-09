"""M4 段 1 回归：候选四要素、只追加状态流转、来源接入与失败证据回写。

这些测试不调用模型、不消耗额度，全部用本地临时目录与手工构造的对象驱动。
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from apcore.knowledge import (
    ALLOWED_TRANSITIONS,
    CandidateApproval,
    CandidateRecord,
    CandidateSource,
    KnowledgeConflict,
    KnowledgeLedger,
    UnresolvableSource,
    propose_from_source,
    record_failure_evidence,
    resolve_source,
    scope_matches,
)
from apcore.knowledge.candidates import check_transition
from apcore.tasks.store import TaskStore


@pytest.fixture()
def home(tmp_path, monkeypatch):
    """把租户目录指向临时目录，并备好 L1 账本文件。"""
    from apcore.memory import layers

    path = tmp_path / "home"
    monkeypatch.setenv("AP_HOME", str(path))
    layers.bootstrap_in(path)
    return path


@pytest.fixture()
def store(home, monkeypatch):
    return TaskStore(home / "state" / "task_runtime.sqlite")


FIXED_AT = "2026-12-09T00:00:00+00:00"


def _candidate(**changes) -> CandidateRecord:
    from datetime import datetime, timezone

    values = {
        "candidate_id": "kc-1",
        "sequence": 1,
        "task_id": "t-1",
        "title": "先对账再汇总",
        "statement": "出报告前先逐笔对账，差异散落在多笔记录上。",
        "source": CandidateSource(kind="run", ref="r-1"),
        "scope": "project.alpha.report",
        "version": 1,
        "state": "proposed",
        "at": datetime.fromisoformat(FIXED_AT),
        "actor": "product",
        "reason": "从已记录的事实提出候选",
    }
    values.update(changes)
    return CandidateRecord(**values)


# -- 四要素 ---------------------------------------------------------------


def test_four_elements_are_required():
    """四要素缺一不可：来源、范围、版本、验证状态缺了就构造不出来。"""
    for missing in ("source", "scope", "version", "state"):
        values = _candidate().model_dump()
        values.pop(missing)
        with pytest.raises(ValidationError):
            CandidateRecord(**values)


def test_candidate_carries_no_permission():
    """候选不携带任何权限：多写一个授权字段即校验失败。"""
    values = _candidate().model_dump()
    values["scopes"] = ["file.write"]
    with pytest.raises(ValidationError):
        CandidateRecord(**values)


def test_scope_is_a_dotted_path_and_matches_by_prefix():
    assert scope_matches("project.alpha", "project.alpha.report")
    assert scope_matches("project.alpha.report", "project.alpha.report")
    assert not scope_matches("project.beta", "project.alpha.report")
    assert not scope_matches("project.alpha", "project.alpha2.report")


# -- 只追加状态流转 ---------------------------------------------------------


def test_append_is_only_append(store):
    ledger = KnowledgeLedger(store)
    first = ledger.append(_candidate())
    second = ledger.transition(first.candidate_id, "evaluated", actor="product",
                               reason="新任务上验证通过", verification_ref="verify-1")
    history = ledger.history(first.candidate_id)
    assert [item.sequence for item in history] == [1, 2]
    assert [item.state for item in history] == ["proposed", "evaluated"]
    assert history[0].state == "proposed"  # 旧记录一个字节都没改
    assert second.state == "evaluated"


def test_same_record_twice_is_idempotent_but_conflict_is_refused(store):
    ledger = KnowledgeLedger(store)
    ledger.append(_candidate())
    ledger.append(_candidate())  # 同样内容重复写入：幂等
    with pytest.raises(KnowledgeConflict):
        ledger.append(_candidate(statement="改了内容"))


def test_publish_and_withdraw_need_human_approval(store):
    """所有者 2026-12-09 裁决：发布与撤回都要人批准。"""
    ledger = KnowledgeLedger(store)
    first = ledger.append(_candidate())
    evaluated = ledger.transition(first.candidate_id, "evaluated", actor="product",
                                  reason="新任务上验证通过", verification_ref="verify-1")
    with pytest.raises(ValueError):
        ledger.transition(evaluated.candidate_id, "published", actor="product",
                          reason="想直接发", verification_ref="verify-1")
    published = ledger.transition(evaluated.candidate_id, "published", actor="product",
                                  reason="人批准后发布", verification_ref="verify-1",
                                  approval=CandidateApproval(approver="owner", approved_at=evaluated.at,
                                                            basis="在新任务上验证过"))
    assert published.state == "published"
    assert published.approval is not None and published.approval.approver == "owner"
    with pytest.raises(ValueError):
        ledger.transition(published.candidate_id, "withdrawn", actor="product", reason="想直接撤")
    withdrawn = ledger.transition(published.candidate_id, "withdrawn", actor="product",
                                  reason="人批准后撤回",
                                  approval=CandidateApproval(approver="owner", approved_at=published.at,
                                                            basis="经验已失效"))
    assert withdrawn.state == "withdrawn"
    assert len(ledger.history(first.candidate_id)) == 4


def test_withdrawn_is_a_final_state(store):
    ledger = KnowledgeLedger(store)
    first = ledger.append(_candidate())
    withdrawn = ledger.transition(first.candidate_id, "withdrawn", actor="product", reason="撤回",
                                  approval=CandidateApproval(approver="owner", approved_at=first.at,
                                                            basis="误提"))
    with pytest.raises(ValueError):
        ledger.transition(withdrawn.candidate_id, "evaluated", actor="product",
                          reason="想改回来", verification_ref="verify-1")


def test_evaluated_and_published_need_a_verification_pointer():
    with pytest.raises(ValueError):
        check_transition("proposed", "evaluated")
    with pytest.raises(ValueError):
        check_transition("evaluated", "published",
                         approval=CandidateApproval(approver="owner", approved_at="2026-12-09T00:00:00+00:00",
                                                   basis="已验证"))


def test_allowed_transitions_are_exactly_the_four_edges():
    assert set(ALLOWED_TRANSITIONS) == {"proposed", "evaluated", "published", "withdrawn"}
    assert ALLOWED_TRANSITIONS["proposed"] == frozenset({"evaluated", "withdrawn"})
    assert ALLOWED_TRANSITIONS["evaluated"] == frozenset({"published", "withdrawn"})
    assert ALLOWED_TRANSITIONS["published"] == frozenset({"withdrawn"})
    assert ALLOWED_TRANSITIONS["withdrawn"] == frozenset()


# -- 来源接入 ---------------------------------------------------------------


def test_source_pointer_must_resolve_to_a_recorded_fact(store):
    with pytest.raises(UnresolvableSource):
        resolve_source(store, CandidateSource(kind="run", ref="nope"))
    with pytest.raises(UnresolvableSource):
        resolve_source(store, CandidateSource(kind="delivery", ref="nope"))
    with pytest.raises(UnresolvableSource):
        resolve_source(store, CandidateSource(kind="decision", ref="D-99"))


def test_source_can_point_at_a_decision_log_entry(home, store):
    from apcore.memory import layers

    entry = layers.append_decision("先对账再汇总", "差异散落在多笔记录上", "单看汇总看不出差异")
    resolved = resolve_source(store, CandidateSource(kind="decision", ref=entry))
    assert "先对账再汇总" in resolved


def test_unresolvable_source_is_not_stored_and_leaves_failure_evidence(home, store):
    ledger = KnowledgeLedger(store)
    with pytest.raises(UnresolvableSource):
        propose_from_source(task_id="t-1", title="先对账再汇总", statement="先逐笔对账。",
                            scope="project.alpha.report", version=1,
                            source=CandidateSource(kind="run", ref="missing-run"),
                            actor="product", store=store, ledger=ledger)
    assert ledger.list_for_task("t-1") == ()
    refuted = (home / "refuted.md").read_text(encoding="utf-8")
    assert "来源指针解析不到已记录的事实" in refuted
    assert "source=run:missing-run" in refuted


def test_propose_from_a_recorded_fact_keeps_the_excerpt(store):
    from apcore.tasks.models import RevisionSpec

    task = store.create_task("对账", RevisionSpec(request_text="对账并出报告", objective="正确交付",
                                                criteria=("检查实际产物",)))
    run = store.create_run(task.task_id, task.current_revision_id, "executor-v1")
    ledger = KnowledgeLedger(store)
    record = propose_from_source(task_id=task.task_id, title="先对账再汇总",
                                 statement="出报告前先逐笔对账。", scope="project.alpha.report",
                                 version=1, source=CandidateSource(kind="run", ref=run.run_id),
                                 actor="product", store=store, ledger=ledger)
    assert record.state == "proposed"
    assert record.source.excerpt.startswith(f"run {run.run_id}")
    assert ledger.list_for_task(task.task_id)[0].candidate_id == record.candidate_id


def test_failure_evidence_is_only_appended(home):
    first = record_failure_evidence("尝试一：直接汇总", "差异看不出来", "evidence-1")
    second = record_failure_evidence("尝试二：只对最近一笔", "差异在更早的记录上", "evidence-2")
    text = (home / "refuted.md").read_text(encoding="utf-8")
    assert first == "R-01" and second == "R-02"
    assert "尝试一：直接汇总" in text and "尝试二：只对最近一笔" in text
    assert "差异看不出来" in text


# -- 读取范围 ---------------------------------------------------------------


def test_reading_is_filtered_by_scope(store):
    ledger = KnowledgeLedger(store)
    ledger.append(_candidate(candidate_id="kc-alpha", scope="project.alpha.report"))
    ledger.append(_candidate(candidate_id="kc-beta", scope="project.beta.report"))
    in_alpha = ledger.list_in_scope("project.alpha.report")
    assert [item.candidate_id for item in in_alpha] == ["kc-alpha"]
    in_beta = ledger.list_in_scope("project.beta.report")
    assert [item.candidate_id for item in in_beta] == ["kc-beta"]


def test_candidates_do_not_leak_across_tenants(home, store):
    """租户隔离是物理的：换个租户就读不到别的租户的候选。"""
    ledger = KnowledgeLedger(store)
    ledger.append(_candidate())
    assert len(ledger.list_for_task("t-1")) == 1

    from apcore.tenancy import reset_current_tenant, set_current_tenant

    token = set_current_tenant("other-tenant")
    try:
        other_store = TaskStore()  # 默认路径＝当前租户自己的任务库
        assert other_store.path != ledger._store.path
        assert KnowledgeLedger(other_store).list_for_task("t-1") == ()
    finally:
        reset_current_tenant(token)
