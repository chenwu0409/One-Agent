"""M4 段 3 回归：撤回与范围隔离（M4-T07）。

这些测试不调用模型、不消耗额度：全部用本地临时目录与手工构造的产品记录驱动。
重点是五条纪律：

1. **撤回要人批准**，批准即生效（不留"已批准但仍在用"的空窗）；
2. **撤回只针对被指明的那一条**，不连带撤回别的经验；
3. **撤回后新任务不再采用它**（产品侧的可用集合本身不含它，不是靠约定）；
4. **撤回前的历史引用仍然查得到**（只追加，不抹历史）；
5. **范围外不误用**（适用范围之外的相似任务不采用这条经验）。
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from apcore.knowledge import (
    ADOPTION_KIND,
    REVOCATION_KIND,
    AdoptionRefused,
    CandidateApproval,
    CandidateRecord,
    CandidateSource,
    KnowledgeLedger,
    RevocationRefused,
)
from apcore.knowledge.registry import KnowledgeRegistry
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.store import TaskStore
from apcore.verification.artifacts import CsvSum
from apcore.verification.delivery import DeliverySpec, create_delivery


def _approval(approver: str = "owner", basis: str = "反例证实这条经验已不适用") -> CandidateApproval:
    return CandidateApproval(approver=approver, approved_at=datetime.now(timezone.utc), basis=basis)


def _product(root: Path, *, candidate_id: str = "K-CAND-02", scope: str = "project-a+project-c",
             version: int = 2, published: bool = True, extra: tuple[tuple[str, str], ...] = ()):
    """造一套产品侧记录：候选（可选已评估、已发布），可在同一租户里再挂几条。"""
    store = TaskStore(root / "state" / "task_runtime.sqlite")
    task = store.create_task("提出任务", RevisionSpec(request_text="核验", objective="交付",
                                                       criteria=("总额正确",)))
    run = store.create_run(task.task_id, task.current_revision_id, "executor-v1")
    lease = store.claim_run(run.run_id, "worker", 60)
    store.finish_run(lease, RunStatus.ENDED)

    ledger = KnowledgeLedger(store)
    registry = KnowledgeRegistry(store, ledger)

    def _publish_one(cid: str, sc: str) -> CandidateRecord:
        candidate = ledger.append(CandidateRecord(
            candidate_id=cid, sequence=1, task_id=task.task_id, title="先对账再汇总",
            statement="出报告前先逐笔对账。",
            source=CandidateSource(kind="run", ref="run-a-1042"),
            scope=sc, version=version, state="proposed",
            at=datetime.now(timezone.utc), actor="product", reason="提出候选"))
        if published:
            new_task = store.create_task("验证任务", RevisionSpec(request_text="核验", objective="交付",
                                                                  criteria=("总额正确",)))
            new_run = store.create_run(new_task.task_id, new_task.current_revision_id, "executor-v1")
            lease = store.claim_run(new_run.run_id, "worker", 60)
            store.finish_run(lease, RunStatus.ENDED)
            work = root / ("work-" + cid)
            work.mkdir(parents=True, exist_ok=True)
            (work / "sales.csv").write_text("amount\n10.00\n20.50\n", encoding="utf-8")
            create_delivery(store, new_run.run_id, work,
                            (DeliverySpec(path="sales.csv",
                                          criteria=(CsvSum(id="criterion-1", column="amount",
                                                           expected=Decimal("30.50")),)),))
            registry.evaluate(candidate.candidate_id, actor="product", reason="新任务上验证通过",
                              validation_task_id=new_task.task_id, validation_run_id=new_run.run_id)
            registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布",
                             approval=_approval(basis="新任务上验证通过"))
        return candidate

    candidate = _publish_one(candidate_id, scope)
    for cid, sc in extra:
        _publish_one(cid, sc)
    return {"store": store, "ledger": ledger, "registry": registry,
            "candidate": candidate, "task": task}


# -- 撤回要人批准 -----------------------------------------------------------


def test_revoking_without_a_human_approval_is_refused(tmp_path):
    product = _product(tmp_path / "p")
    with pytest.raises(RevocationRefused):
        product["registry"].revoke(product["candidate"].candidate_id, actor="model",
                                   reason="我觉得它不对", approval=None)
    assert product["ledger"].current(product["candidate"].candidate_id).state == "published"
    assert product["registry"].revocations(product["candidate"].candidate_id) == ()


def test_the_approval_record_travels_with_the_revocation(tmp_path):
    """撤回记录要能读到"谁批的、什么时候、凭什么"。"""
    product = _product(tmp_path / "p")
    approval = _approval(approver="owner", basis="项目 C 的反例")
    revocation = product["registry"].revoke(product["candidate"].candidate_id, actor="owner",
                                             reason="项目 C 出现反例", approval=approval,
                                             counterexample_ref="run-c-2011")
    assert revocation.approval.approver == "owner"
    assert revocation.approval.basis == "项目 C 的反例"
    assert revocation.counterexample_ref == "run-c-2011"
    assert revocation.reason == "项目 C 出现反例"


# -- 批准即生效 -------------------------------------------------------------


def test_revocation_takes_effect_immediately(tmp_path):
    """批准之后撤回即刻生效：可用集合里就没有它了。"""
    product = _product(tmp_path / "p")
    candidate_id = product["candidate"].candidate_id
    assert product["registry"].is_revoked(candidate_id) is False
    product["registry"].revoke(candidate_id, actor="owner", reason="反例证实",
                               approval=_approval())
    assert product["registry"].is_revoked(candidate_id) is True
    assert product["registry"].available_candidates("project-c") == ()
    assert product["ledger"].current(candidate_id).state == "withdrawn"


def test_a_revoked_experience_cannot_be_adopted_by_a_new_task(tmp_path):
    product = _product(tmp_path / "p")
    candidate_id = product["candidate"].candidate_id
    product["registry"].revoke(candidate_id, actor="owner", reason="反例证实",
                               approval=_approval())
    with pytest.raises(AdoptionRefused):
        product["registry"].record_adoption(candidate_id, task_id="task-new", run_id="run-new",
                                            scope="project-c", actor="product", reason="采用经验")


def test_only_a_published_candidate_can_be_revoked(tmp_path):
    """没有发布过的东西无从撤回。"""
    product = _product(tmp_path / "p", published=False)
    with pytest.raises(RevocationRefused):
        product["registry"].revoke(product["candidate"].candidate_id, actor="owner",
                                   reason="撤回", approval=_approval())


# -- 只针对被指明的那一条 ---------------------------------------------------


def test_revoking_one_experience_does_not_revoke_another(tmp_path):
    """撤回只针对被指明的那一条，不连带撤回别的经验。"""
    product = _product(tmp_path / "p", candidate_id="K-CAND-02", scope="project-a",
                       extra=(("K-CAND-09", "project-a"),))
    registry = product["registry"]
    registry.revoke(product["candidate"].candidate_id, actor="owner", reason="反例证实",
                    approval=_approval())
    assert registry.is_revoked("K-CAND-02") is True
    assert registry.is_revoked("K-CAND-09") is False


def test_revoking_one_scope_does_not_reach_other_scopes(tmp_path):
    """撤回连同它的生效范围一起收：同租户内别的范围不受影响。"""
    product = _product(tmp_path / "p", candidate_id="K-CAND-02", scope="project-a",
                       extra=(("K-CAND-09", "project-b"),))
    registry = product["registry"]
    registry.revoke("K-CAND-02", actor="owner", reason="反例证实", approval=_approval())
    available = {item.candidate_id for item in registry.available_candidates("project-b")}
    assert "K-CAND-09" in available
    assert "K-CAND-02" not in available


# -- 范围外不误用 -----------------------------------------------------------


def test_an_experience_cannot_be_adopted_outside_its_scope(tmp_path):
    product = _product(tmp_path / "p", scope="project-a")
    with pytest.raises(AdoptionRefused):
        product["registry"].record_adoption(product["candidate"].candidate_id,
                                            task_id="task-b", run_id="run-b",
                                            scope="project-b", actor="product", reason="采用经验")


def test_an_experience_can_be_adopted_inside_its_scope(tmp_path):
    product = _product(tmp_path / "p", scope="project-a")
    adoption = product["registry"].record_adoption(product["candidate"].candidate_id,
                                                   task_id="task-a", run_id="run-a",
                                                   scope="project-a", actor="product",
                                                   reason="采用经验")
    assert adoption.version == product["candidate"].version
    assert product["registry"].adoptions(product["candidate"].candidate_id) == (adoption,)


def test_a_multi_scope_experience_applies_to_each_of_its_scopes(tmp_path):
    """一条经验可以适用于多个范围（``project-a+project-c``）。"""
    product = _product(tmp_path / "p", scope="project-a+project-c")
    registry = product["registry"]
    candidate_id = product["candidate"].candidate_id
    registry.record_adoption(candidate_id, task_id="task-a", run_id="run-a",
                             scope="project-a", actor="product", reason="采用")
    registry.record_adoption(candidate_id, task_id="task-c", run_id="run-c",
                             scope="project-c", actor="product", reason="采用")
    assert len(registry.adoptions(candidate_id)) == 2
    with pytest.raises(AdoptionRefused):
        registry.record_adoption(candidate_id, task_id="task-b", run_id="run-b",
                                 scope="project-b", actor="product", reason="采用")


# -- 历史可追溯 -------------------------------------------------------------


def test_references_before_the_revocation_remain_readable(tmp_path):
    """撤回前的引用记录仍然查得到——撤回只追加，不抹历史。"""
    product = _product(tmp_path / "p")
    candidate_id = product["candidate"].candidate_id
    registry = product["registry"]
    registry.record_adoption(candidate_id, task_id="task-a", run_id="run-a-1071",
                             scope="project-c", actor="product", reason="采用")
    registry.revoke(candidate_id, actor="owner", reason="反例证实", approval=_approval())
    adoptions = registry.adoptions(candidate_id)
    assert len(adoptions) == 1
    assert adoptions[0].run_id == "run-a-1071"
    assert adoptions[0].version == product["candidate"].version


def test_the_candidate_history_is_not_rewritten_by_the_revocation(tmp_path):
    product = _product(tmp_path / "p")
    candidate_id = product["candidate"].candidate_id
    before = product["ledger"].history(candidate_id)
    product["registry"].revoke(candidate_id, actor="owner", reason="反例证实",
                               approval=_approval())
    after = product["ledger"].history(candidate_id)
    assert len(after) == len(before) + 1
    for old, new in zip(before, after):
        assert old.model_dump() == new.model_dump()


# -- 误撤回的撤销 -----------------------------------------------------------


def test_a_mistaken_revocation_can_be_replaced_by_a_later_revocation_event(tmp_path):
    """误撤回以追加一条取代旧撤回的事件表达，既有行一个字节都不改。"""
    product = _product(tmp_path / "p")
    candidate_id = product["candidate"].candidate_id
    registry = product["registry"]
    first = registry.revoke(candidate_id, actor="owner", reason="误判", approval=_approval())
    assert registry.is_revoked(candidate_id) is True
    second = registry.revoke(candidate_id, actor="owner", reason="这次撤回本身是误撤回",
                             approval=_approval(basis="复核后确认原撤回不成立"),
                             replaces=first.revocation_id)
    assert second.replaces == first.revocation_id
    assert registry.is_revoked(candidate_id) is False
    assert len(registry.revocations(candidate_id)) == 2
    # 事实经过不改写：候选状态里"已撤回"仍留着。
    assert product["ledger"].current(candidate_id).state == "withdrawn"


def test_an_undone_mistaken_revocation_makes_the_experience_available_again(tmp_path):
    """误撤回被撤销之后，这条经验重新可用（新任务又能采用它）。"""
    product = _product(tmp_path / "p")
    candidate_id = product["candidate"].candidate_id
    registry = product["registry"]
    first = registry.revoke(candidate_id, actor="owner", reason="误判", approval=_approval())
    registry.revoke(candidate_id, actor="owner", reason="这次撤回本身是误撤回",
                    approval=_approval(), replaces=first.revocation_id)
    assert registry.is_revoked(candidate_id) is False
    assert [item.candidate_id for item in registry.available_candidates("project-c")] == [candidate_id]
    adoption = registry.record_adoption(candidate_id, task_id="task-new", run_id="run-new",
                                        scope="project-c", actor="product", reason="采用经验")
    assert adoption.candidate_id == candidate_id


def test_replacing_an_unknown_revocation_is_refused(tmp_path):
    product = _product(tmp_path / "p")
    candidate_id = product["candidate"].candidate_id
    registry = product["registry"]
    registry.revoke(candidate_id, actor="owner", reason="撤回", approval=_approval())
    with pytest.raises(RevocationRefused):
        registry.revoke(candidate_id, actor="owner", reason="撤销不存在的撤回",
                        approval=_approval(), replaces=f"{candidate_id}:r9999")


# -- 同事务落库 -------------------------------------------------------------


def test_the_revocation_event_and_the_candidate_record_land_in_one_transaction(tmp_path, monkeypatch):
    """发布／撤回这类动作不留半截状态：写一半失败时两样都没落。"""
    product = _product(tmp_path / "p")
    candidate_id = product["candidate"].candidate_id
    ledger = product["ledger"]

    def boom(conn, record):
        raise RuntimeError("写候选记录时失败")

    monkeypatch.setattr(ledger, "append_in", boom)
    with pytest.raises(RuntimeError):
        product["registry"].revoke(candidate_id, actor="owner", reason="撤回",
                                   approval=_approval())
    monkeypatch.undo()
    assert ledger.current(candidate_id).state == "published"
    assert product["registry"].revocations(candidate_id) == ()


# -- 只追加与形状 -----------------------------------------------------------


def test_revocation_records_carry_no_permission_field(tmp_path):
    """撤回是收权，不产出任何可改变授权策略的东西。"""
    from pydantic import ValidationError

    product = _product(tmp_path / "p")
    revocation = product["registry"].revoke(product["candidate"].candidate_id, actor="owner",
                                             reason="撤回", approval=_approval())
    payload = revocation.model_dump()
    assert "permissions" not in payload
    with pytest.raises(ValidationError):
        type(revocation)(**{**payload, "permissions": ["write"]})


def test_everything_lands_in_the_records_table_without_touching_the_schema(tmp_path):
    product = _product(tmp_path / "p")
    candidate_id = product["candidate"].candidate_id
    registry = product["registry"]
    registry.record_adoption(candidate_id, task_id="task-a", run_id="run-a",
                             scope="project-c", actor="product", reason="采用")
    registry.revoke(candidate_id, actor="owner", reason="撤回", approval=_approval())
    with product["store"]._connection() as conn:
        kinds = dict(conn.execute("SELECT kind, COUNT(*) FROM records GROUP BY kind").fetchall())
        columns = [row[1] for row in conn.execute("PRAGMA table_info(records)").fetchall()]
    assert kinds.get(REVOCATION_KIND) == 1
    assert kinds.get(ADOPTION_KIND) == 1
    assert columns == ["id", "kind", "task_id", "data"]


def test_every_revocation_event_is_kept_as_its_own_row(tmp_path):
    """只追加：同一候选的撤回事件逐条可查，既有行一个字节都不改。"""
    product = _product(tmp_path / "p")
    candidate_id = product["candidate"].candidate_id
    registry = product["registry"]
    first = registry.revoke(candidate_id, actor="owner", reason="撤回", approval=_approval())
    second = registry.revoke(candidate_id, actor="owner", reason="撤回（重复留档）",
                             approval=_approval(), replaces=first.revocation_id)
    assert second.revocation_id != first.revocation_id
    assert len(registry.revocations(candidate_id)) == 2
    assert registry.revocations(candidate_id)[0].reason == "撤回"


def test_a_withdrawn_experience_cannot_be_revoked_again_without_undoing_it(tmp_path):
    """撤回是收权动作：已经撤回的不再重复撤回（撤销误撤回要走专门的路径）。"""
    product = _product(tmp_path / "p")
    candidate_id = product["candidate"].candidate_id
    registry = product["registry"]
    registry.revoke(candidate_id, actor="owner", reason="撤回", approval=_approval())
    with pytest.raises(RevocationRefused):
        registry.revoke(candidate_id, actor="owner", reason="再撤一次", approval=_approval())
