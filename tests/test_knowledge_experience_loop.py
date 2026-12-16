"""阶段二回归：经验闭环（提报 → 试用 → 验证 → 发布 → 撤回）。

这一组盯住闭环的每一段：

1. **提报是人工动作**：来源要指得到已记录的事实，范围由产品算；
2. **试用要显式指派**：未发布、未撤回、范围覆盖目标任务，别的任务看不见；
3. **用上了就留快照**：正文快照与登记时一致；
4. **验证读数由产品自己算**：交付检查通过／未通过／缺测各自有读数，
   缺测记未知，不冒充通过；
5. **撤回即刻生效**：撤回之后不再进新的模型/工具派发。

不调用模型、不消耗额度：读数由产品自己的交付检查结果算出来，
测试用本地临时目录与手工构造的交付产物驱动。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from apcore import contract, preauth
from apcore.capabilities import EXPERIENCE_CAPABILITY_PREFIX, default_registry, experience_capability_id
from apcore.knowledge import CandidateApproval, KnowledgeLedger, KnowledgeRegistry
from apcore.knowledge.registry import TrialRefused
from apcore.knowledge.trials import UseRefused
from apcore.knowledge.validations import record_validations_for_run
from apcore.knowledge.workbench import propose_candidate, register_trial
from apcore.service import ServiceError
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.planning import LiteralInput, PlanProposal, StepSpec
from apcore.tasks.store import TaskStore
from apcore.tenancy import Identity
from apcore.verification.artifacts import CsvSum
from apcore.verification.delivery import DeliverySpec, create_delivery


STATEMENT = "出报告前先逐笔对账，再汇总。"
SCOPE = "project.alpha"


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


def _owner() -> Identity:
    return Identity(tenant_id="default", principal="owner",
                    scopes=frozenset(contract.SCOPES))


def _reader() -> Identity:
    return Identity(tenant_id="default", principal="reader",
                    scopes=frozenset({contract.SCOPE_READ}))


def _ended_task(store: TaskStore, title: str, *, project: str | None = SCOPE):
    task = store.create_task(title, RevisionSpec(request_text="核验产物", objective="正确交付",
                                                 criteria=("总额正确",)),
                             project_id=project)
    run = store.create_run(task.task_id, task.current_revision_id, "executor-v1")
    lease = store.claim_run(run.run_id, "worker", 60)
    store.finish_run(lease, RunStatus.ENDED)
    return task, run


def _proposed(store: TaskStore, *, scope: str = SCOPE, statement: str = STATEMENT):
    """一条"已提出"的候选（人提报，来源指得到已记录的事实）。"""
    task, run = _ended_task(store, "提出任务", project=scope)
    view = propose_candidate(task_id=task.task_id, title="先对账再汇总",
                             statement=statement, source_kind="run", source_ref=run.run_id,
                             identity=_owner())
    ledger = KnowledgeLedger(store)
    return ledger.current(view.candidate_id), task, run


def _deliver(store: TaskStore, workspace, run, expected: str = "30.50"):
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "sales.csv").write_text("amount\n10.00\n20.50\n", encoding="utf-8")
    specs = (DeliverySpec(path="sales.csv",
                           criteria=(CsvSum(id="criterion-1", column="amount",
                                            expected=Decimal(expected)),)),)
    return create_delivery(store, run.run_id, workspace, specs)


def _trial_views(registry):
    return [item for item in registry.views()
            if item.id.startswith(EXPERIENCE_CAPABILITY_PREFIX)]


# -- 提报：人工动作，来源要追得到，范围由产品算 --------------------------------


def test_proposing_needs_a_human_decision_scope(store):
    """提报是人工动作：模型与客户端的默认令牌触发不了。"""
    task, run = _ended_task(store, "提出任务")
    with pytest.raises(ServiceError):
        propose_candidate(task_id=task.task_id, title="先对账再汇总", statement=STATEMENT,
                          source_kind="run", source_ref=run.run_id, identity=_reader())
    assert KnowledgeLedger(store).list_all() == ()


def test_a_source_that_points_at_nothing_is_refused(store):
    """来源指不到已记录的事实就不入库（失败证据写进已证伪清单，只追加）。"""
    from apcore.memory import layers

    task, _ = _ended_task(store, "提出任务")
    with pytest.raises(ServiceError):
        propose_candidate(task_id=task.task_id, title="先对账再汇总", statement=STATEMENT,
                          source_kind="run", source_ref="run-does-not-exist",
                          identity=_owner())
    assert KnowledgeLedger(store).list_all() == ()
    assert "run-does-not-exist" in layers.read_layer("refuted.md")


def test_the_scope_is_computed_by_the_product(store):
    """范围由产品按来源任务所属项目算——调用方不能自己写范围。"""
    candidate, _, _ = _proposed(store, scope="project.alpha")
    assert candidate.scope == "project.alpha"


def test_an_empty_source_falls_back_to_the_latest_ended_run(store):
    """来源留空时，产品自己取该任务最近一次已结束的运行。"""
    task, run = _ended_task(store, "提出任务")
    view = propose_candidate(task_id=task.task_id, title="先对账再汇总",
                             statement=STATEMENT, identity=_owner())
    record = KnowledgeLedger(store).current(view.candidate_id)
    assert record.source.kind == "run"
    assert record.source.ref == run.run_id


def test_an_empty_source_without_any_ended_run_is_refused(store):
    """一个已结束的运行都找不到，提报就没有来源——拒收。"""
    task = store.create_task("还没跑的任务", RevisionSpec(request_text="核验产物",
                                                          objective="正确交付",
                                                          criteria=("总额正确",)),
                              project_id=SCOPE)
    with pytest.raises(ServiceError):
        propose_candidate(task_id=task.task_id, title="先对账再汇总",
                          statement=STATEMENT, identity=_owner())
    assert KnowledgeLedger(store).list_all() == ()


def test_an_unfinished_run_is_not_a_source(store):
    """没跑完的运行不是"已经记录的事实"——不拿它当来源。"""
    task = store.create_task("还在跑的任务", RevisionSpec(request_text="核验产物",
                                                          objective="正确交付",
                                                          criteria=("总额正确",)),
                              project_id=SCOPE)
    store.create_run(task.task_id, task.current_revision_id, "executor-v1")
    with pytest.raises(ServiceError):
        propose_candidate(task_id=task.task_id, title="先对账再汇总",
                          statement=STATEMENT, identity=_owner())


def test_a_proposed_candidate_is_not_a_capability_yet(store):
    """候选不自动成为能力：没发布、没指派试用，就不在目录里。"""
    candidate, _, _ = _proposed(store)
    registry = default_registry(scope=SCOPE, store=store, task_id="t-whatever")
    assert _trial_views(registry) == []
    assert f"{experience_capability_id(candidate.candidate_id)}@v1" not in registry.keys()


# -- 试用：显式指派，五道门 ---------------------------------------------------


def test_a_task_cannot_use_a_candidate_without_a_registered_trial(store):
    """没登记试用就不许用——试用是显式指派的。"""
    candidate, _, _ = _proposed(store)
    with pytest.raises(UseRefused):
        KnowledgeRegistry(store).record_use(candidate.candidate_id, task_id="t-other",
                                            run_id="r-other", actor="product", reason="偷偷用")


def test_a_candidate_cannot_be_tried_on_its_own_task(store):
    """拿提出它的那批材料自己复问，读数没有意义。"""
    candidate, task, _ = _proposed(store)
    with pytest.raises(TrialRefused):
        KnowledgeRegistry(store).register_trial(candidate.candidate_id, task_id=task.task_id,
                                                actor="owner", reason="自己试自己")


def test_a_candidate_cannot_be_tried_outside_its_scope(store):
    """范围外不试。"""
    candidate, _, _ = _proposed(store, scope="project.alpha")
    other, _ = _ended_task(store, "别的项目的任务", project="project.beta")
    with pytest.raises(TrialRefused):
        KnowledgeRegistry(store).register_trial(candidate.candidate_id, task_id=other.task_id,
                                                actor="owner", reason="跨项目试")


def test_a_trial_task_without_a_project_has_no_scope(store):
    """没有项目归属的任务没有适用范围，试用登记不了。"""
    candidate, _, _ = _proposed(store)
    plain, _ = _ended_task(store, "没有项目的任务", project=None)
    with pytest.raises(TrialRefused):
        KnowledgeRegistry(store).register_trial(candidate.candidate_id, task_id=plain.task_id,
                                                actor="owner", reason="没范围也试")


def test_registering_a_trial_needs_a_human_decision_scope(store):
    """试用登记是人的决定：模型与客户端的默认令牌触发不了。"""
    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    with pytest.raises(ServiceError):
        register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                       reason="让下一个任务试试", identity=_reader())


# -- 试用：进目录，正文是快照 -------------------------------------------------


def test_the_trial_shows_up_only_in_the_catalog_of_the_trialed_task(store):
    """被指派给这个任务的试用项，才在这次的可选集合里。"""
    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    other_task, _ = _ended_task(store, "别的任务")
    register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                   reason="让下一个任务试试", identity=_owner())

    mine = default_registry(scope=SCOPE, store=store, task_id=trial_task.task_id)
    theirs = default_registry(scope=SCOPE, store=store, task_id=other_task.task_id)
    assert f"{experience_capability_id(candidate.candidate_id)}@v1" in mine.keys()
    assert f"{experience_capability_id(candidate.candidate_id)}@v1" not in theirs.keys()


def test_the_offered_body_is_the_snapshot_of_the_advice(store):
    """交给模型的是登记那一刻的原文（快照），目录条目本身不复制正文。"""
    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                   reason="让下一个任务试试", identity=_owner())

    registry = default_registry(scope=SCOPE, store=store, task_id=trial_task.task_id)
    capability = registry.get(experience_capability_id(candidate.candidate_id), "v1")
    assert STATEMENT not in capability.description
    payload = capability.tool.invoke({})
    assert STATEMENT in payload
    assert candidate.candidate_id in payload


def test_the_trial_is_offered_to_the_model_as_a_choice(store):
    """试用项与已发布经验一样进模型的选项里——这次试哪一条由模型选。"""
    from apcore.tasks.planner import _planning_model_schema

    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                   reason="让下一个任务试试", identity=_owner())

    registry = default_registry(scope=SCOPE, store=store, task_id=trial_task.task_id)
    offered = {branch["properties"]["capability"]["const"]
               for branch in _planning_model_schema(registry)["$defs"]["StepSpec"]["allOf"][0]["oneOf"]}
    assert experience_capability_id(candidate.candidate_id) in offered


# -- 执行：写采用快照 --------------------------------------------------------


def _run_with_trial(store: TaskStore, tmp_path, *, candidate, trial_task):
    """让试用任务真的走一遍：写报告 + 用这条候选的建议。"""
    from apcore.tasks.orchestrator import execute_plan

    workspace = tmp_path / "project"
    workspace.mkdir(parents=True, exist_ok=True)
    writer = StepSpec(id="write", objective="写报告", capability="write_file",
                       acceptance_ids=("criterion-1",),
                       inputs={"path": LiteralInput(value="report.txt"),
                               "content": LiteralInput(value="结论：可行")})
    reader = StepSpec(id="use-trial", objective="按这条候选的建议复核",
                       capability=experience_capability_id(candidate.candidate_id),
                       capability_version="v1",
                       depends_on=("write",), acceptance_ids=("criterion-1",))
    registry = default_registry(scope=SCOPE, store=store, task_id=trial_task.task_id)
    plan = store.create_plan(trial_task.task_id, trial_task.current_revision_id,
                              PlanProposal(rationale="先写再按建议复核", steps=(writer, reader)),
                              registry.keys())
    run = store.create_run(trial_task.task_id, trial_task.current_revision_id, "plan-v1",
                           plan_id=plan.plan_id)
    grant = preauth.register(
        scope=["tool.write_file.*", f"tool.{experience_capability_id(candidate.candidate_id)}.*"],
        expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        source="测试批准临时项目操作", max_calls=10)
    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=grant.id)
    assert result.status == RunStatus.ENDED
    return run


def test_a_run_that_uses_the_trial_leaves_a_use_record_with_the_snapshot(store, tmp_path):
    """真的用上了就留一条采用事实，带建议原文快照。"""
    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                   reason="让下一个任务试试", identity=_owner())
    run = _run_with_trial(store, tmp_path, candidate=candidate, trial_task=trial_task)

    uses = KnowledgeRegistry(store).uses_for(candidate.candidate_id)
    assert len(uses) == 1
    assert uses[0].task_id == trial_task.task_id
    assert uses[0].run_id == run.run_id
    assert uses[0].statement == STATEMENT


def test_a_run_without_a_trial_leaves_no_use_record(store, tmp_path):
    """没登记试用就用不了：目录里根本没有这条能力。"""
    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    registry = default_registry(scope=SCOPE, store=store, task_id=trial_task.task_id)
    assert f"{experience_capability_id(candidate.candidate_id)}@v1" not in registry.keys()
    assert KnowledgeRegistry(store).uses_for(candidate.candidate_id) == ()


# -- 对外接口：两个入口真的在 -------------------------------------------------


def test_the_api_exposes_the_propose_and_trial_entries(store):
    """闭环的两个入口在接口上真的调得通。"""
    from starlette.testclient import TestClient

    from apcore.api import app

    task, run = _ended_task(store, "提出任务")
    trial_task, _ = _ended_task(store, "试用任务")
    with TestClient(app) as http:
        response = http.post("/v3/knowledge/candidates", json={
            "task_id": task.task_id, "title": "先对账再汇总", "statement": STATEMENT,
            "source_kind": "run", "source_ref": run.run_id})
        assert response.status_code == 200, response.text
        candidate_id = response.json()["candidate_id"]

        response = http.post(f"/v3/knowledge/candidates/{candidate_id}/trials",
                             json={"task_id": trial_task.task_id, "reason": "下一个任务试试"})
        assert response.status_code == 200, response.text
        assert response.json()["statement"] == STATEMENT

        listing = http.get(f"/v3/knowledge/candidates/{candidate_id}/trials")
        assert listing.status_code == 200
        assert len(listing.json()) == 1
        assert http.get(f"/v3/knowledge/candidates/{candidate_id}/uses").json() == []


# -- 验证：读数由产品自己算 ---------------------------------------------------


def test_the_delivery_check_produces_the_validation_reading(store, tmp_path):
    """交付检查通过 → 产品自己记一条通过读数 → 候选进入"已评估"。"""
    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                   reason="让下一个任务试试", identity=_owner())
    run = _run_with_trial(store, tmp_path, candidate=candidate, trial_task=trial_task)
    _deliver(store, tmp_path / "ws", run, expected="30.50")

    readings = record_validations_for_run(store, run.run_id)
    assert len(readings) == 1
    assert readings[0].verdict == "passed"
    assert readings[0].task_id == trial_task.task_id
    assert KnowledgeLedger(store).current(candidate.candidate_id).state == "evaluated"


def test_a_failed_check_produces_a_failed_reading_and_keeps_the_candidate(store, tmp_path):
    """检查未通过 → 读数是"未通过"，候选留在"已提出"，反例留档。"""
    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                   reason="让下一个任务试试", identity=_owner())
    run = _run_with_trial(store, tmp_path, candidate=candidate, trial_task=trial_task)
    _deliver(store, tmp_path / "ws", run, expected="999.00")

    readings = record_validations_for_run(store, run.run_id)
    assert readings[0].verdict == "failed"
    assert KnowledgeLedger(store).current(candidate.candidate_id).state == "proposed"


def test_a_missing_check_is_unknown_not_passed(store, tmp_path):
    """缺测记未知，不冒充通过。"""
    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                   reason="让下一个任务试试", identity=_owner())
    run = _run_with_trial(store, tmp_path, candidate=candidate, trial_task=trial_task)

    readings = record_validations_for_run(store, run.run_id)
    assert readings[0].verdict == "unknown"
    assert KnowledgeLedger(store).current(candidate.candidate_id).state == "proposed"


def test_the_reading_is_written_once_per_run(store, tmp_path):
    """读数是事实不是次数：同一次运行不重复记。"""
    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                   reason="让下一个任务试试", identity=_owner())
    run = _run_with_trial(store, tmp_path, candidate=candidate, trial_task=trial_task)
    _deliver(store, tmp_path / "ws", run, expected="30.50")

    record_validations_for_run(store, run.run_id)
    assert record_validations_for_run(store, run.run_id) == ()
    assert len(KnowledgeRegistry(store).validations(candidate.candidate_id)) == 1


# -- 闭环到发布 ---------------------------------------------------------------


def test_after_a_passed_reading_the_owner_can_publish_it(store, tmp_path):
    """读数通过 → 人批准 → 发布 → 它成了能力目录里的正式经验。"""
    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                   reason="让下一个任务试试", identity=_owner())
    run = _run_with_trial(store, tmp_path, candidate=candidate, trial_task=trial_task)
    _deliver(store, tmp_path / "ws", run, expected="30.50")
    record_validations_for_run(store, run.run_id)

    registry = KnowledgeRegistry(store)
    approval = CandidateApproval(approver="owner", approved_at=datetime.now(timezone.utc),
                                  basis="在新任务上试用通过")
    publication = registry.publish(candidate.candidate_id, actor="owner",
                                    reason="人批准后发布", approval=approval)
    assert publication.validation_ref
    assert KnowledgeLedger(store).current(candidate.candidate_id).state == "published"
    published = default_registry(scope=SCOPE, store=store)
    assert f"{experience_capability_id(candidate.candidate_id)}@v1" in published.keys()


def test_publishing_still_needs_a_human_approval(store, tmp_path):
    """发布依旧要人批准留档，闭环不绕过这一道。"""
    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                   reason="让下一个任务试试", identity=_owner())
    run = _run_with_trial(store, tmp_path, candidate=candidate, trial_task=trial_task)
    _deliver(store, tmp_path / "ws", run, expected="30.50")
    record_validations_for_run(store, run.run_id)

    registry = KnowledgeRegistry(store)
    with pytest.raises(Exception):
        registry.publish(candidate.candidate_id, actor="owner", reason="想直接发", approval=None)
    assert KnowledgeLedger(store).current(candidate.candidate_id).state == "evaluated"


# -- 撤回：即刻生效 -----------------------------------------------------------


def test_publishing_and_revoking_still_need_the_right_state(store, tmp_path):
    """没验证过就发不了；没发布过也撤不了——闭环不绕过这两道。"""
    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                   reason="让下一个任务试试", identity=_owner())
    registry = KnowledgeRegistry(store)
    approval = CandidateApproval(approver="owner", approved_at=datetime.now(timezone.utc),
                                  basis="反例证实不适用")
    from apcore.knowledge.registry import PublicationRefused, RevocationRefused

    with pytest.raises(PublicationRefused):
        registry.publish(candidate.candidate_id, actor="owner", reason="还没验证就发",
                         approval=approval)
    # 撤回要求"已发布"，没发布过的东西无从撤回。
    with pytest.raises(RevocationRefused):
        registry.revoke(candidate.candidate_id, actor="owner", reason="撤", approval=approval)


def test_a_revoked_candidate_is_not_offered_to_the_model_any_more(store, tmp_path):
    """撤回之后，这条候选不再出现在模型的可选分支里。"""
    from apcore.tasks.planner import _planning_model_schema

    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                   reason="让下一个任务试试", identity=_owner())
    run = _run_with_trial(store, tmp_path, candidate=candidate, trial_task=trial_task)
    _deliver(store, tmp_path / "ws", run, expected="30.50")
    record_validations_for_run(store, run.run_id)
    registry = KnowledgeRegistry(store)
    approval = CandidateApproval(approver="owner", approved_at=datetime.now(timezone.utc),
                                  basis="试用通过")
    registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布",
                     approval=approval)
    registry.revoke(candidate.candidate_id, actor="owner", reason="反例证实不适用",
                    approval=approval, counterexample_ref="run-c-2011")

    catalog = default_registry(scope=SCOPE, store=store, task_id=trial_task.task_id)
    offered = {branch["properties"]["capability"]["const"]
               for branch in _planning_model_schema(catalog)["$defs"]["StepSpec"]["allOf"][0]["oneOf"]}
    assert experience_capability_id(candidate.candidate_id) not in offered
    assert registry.available_candidates(SCOPE) == ()


def test_a_revoked_candidate_cannot_be_tried_again(store, tmp_path):
    """撤回之后不再有新的试用：撤回即刻生效。"""
    candidate, _, _ = _proposed(store)
    trial_task, _ = _ended_task(store, "试用任务")
    register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                   reason="让下一个任务试试", identity=_owner())
    run = _run_with_trial(store, tmp_path, candidate=candidate, trial_task=trial_task)
    _deliver(store, tmp_path / "ws", run, expected="30.50")
    record_validations_for_run(store, run.run_id)
    registry = KnowledgeRegistry(store)
    approval = CandidateApproval(approver="owner", approved_at=datetime.now(timezone.utc),
                                  basis="试用通过")
    registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布",
                     approval=approval)
    registry.revoke(candidate.candidate_id, actor="owner", reason="反例证实不适用",
                    approval=approval, counterexample_ref="run-c-2011")

    with pytest.raises(TrialRefused):
        registry.register_trial(candidate.candidate_id, task_id=trial_task.task_id,
                                actor="owner", reason="再试一次")
