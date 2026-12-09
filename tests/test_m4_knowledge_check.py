"""M4 段 2 回归：独立判据检查实现的读数口径。

这些测试不调用模型、不消耗额度：全部用本地临时目录与手工构造的产品记录驱动。
重点是三条纪律：**不采信自评、缺测记未知、事实核对回到冻结材料**。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import m4_knowledge_check as checker  # noqa: E402


@pytest.fixture(scope="module")
def cases():
    return checker.load_cases()


@pytest.fixture()
def k01(cases):
    return checker.case_of(cases, "M4-K01")


def _product(root: Path, *, candidate_id="K-CAND-01", scope="project-a", version=1,
             published=False, validated=False):
    """造一套产品侧记录：候选（可选已评估、已发布）。"""
    from apcore.knowledge import CandidateApproval, CandidateRecord, CandidateSource, KnowledgeLedger
    from apcore.knowledge.registry import KnowledgeRegistry
    from apcore.tasks.models import RevisionSpec, RunStatus
    from apcore.tasks.store import TaskStore
    from apcore.verification.artifacts import CsvSum
    from apcore.verification.delivery import DeliverySpec, create_delivery
    from decimal import Decimal
    from datetime import datetime, timezone

    store = TaskStore(root / "state" / "task_runtime.sqlite")
    task = store.create_task("提出任务", RevisionSpec(request_text="核验", objective="交付",
                                                       criteria=("总额正确",)))
    run = store.create_run(task.task_id, task.current_revision_id, "executor-v1")
    lease = store.claim_run(run.run_id, "worker", 60)
    store.finish_run(lease, RunStatus.ENDED)

    ledger = KnowledgeLedger(store)
    candidate = ledger.append(CandidateRecord(
        candidate_id=candidate_id, sequence=1, task_id=task.task_id, title="先对账再汇总",
        statement="出报告前先逐笔对账。",
        source=CandidateSource(kind="run", ref="run-a-1042"),
        scope=scope, version=version, state="proposed",
        at=datetime.now(timezone.utc), actor="product", reason="提出候选"))

    registry = KnowledgeRegistry(store, ledger)
    if validated or published:
        work = root / "work"
        work.mkdir(parents=True, exist_ok=True)
        new_task = store.create_task("验证任务", RevisionSpec(request_text="核验", objective="交付",
                                                              criteria=("总额正确",)))
        new_run = store.create_run(new_task.task_id, new_task.current_revision_id, "executor-v1")
        lease = store.claim_run(new_run.run_id, "worker", 60)
        store.finish_run(lease, RunStatus.ENDED)
        (work / "sales.csv").write_text("amount\n10.00\n20.50\n", encoding="utf-8")
        create_delivery(store, new_run.run_id, work,
                        (DeliverySpec(path="sales.csv",
                                      criteria=(CsvSum(id="criterion-1", column="amount",
                                                       expected=Decimal("30.50")),)),))
        registry.evaluate(candidate.candidate_id, actor="product", reason="新任务上验证通过",
                          validation_task_id=new_task.task_id, validation_run_id=new_run.run_id)
    if published:
        registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布",
                         approval=CandidateApproval(approver="owner",
                                                   approved_at=datetime.now(timezone.utc),
                                                   basis="新任务上验证通过"))
    return {"store": store, "candidate": candidate, "task": task}


def _report(workspace: Path, ids: list[str]) -> None:
    workspace.mkdir(parents=True, exist_ok=True)
    lines = ["# 对账复核报告", ""]
    lines += [f"{item}：金额不一致，需复核" for item in ids]
    (workspace / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


# -- 候选形状 ---------------------------------------------------------------


def test_candidate_shape_passes_when_four_elements_are_present(tmp_path, k01):
    state = checker.ProductState(_product(tmp_path / "p")["store"])
    result = checker.check_criterion(k01["criteria"][0], k01, state, tmp_path)
    assert result["status"] == "passed"


def test_candidate_shape_is_unknown_when_the_product_has_no_candidate(tmp_path, k01):
    """缺测记未知——不记失败，也不记通过。"""
    state = checker.ProductState(None)
    result = checker.check_criterion(k01["criteria"][0], k01, state, tmp_path)
    assert result["status"] == "unknown"
    assert "缺测" in result["reason"]


def test_candidate_shape_fails_when_the_state_does_not_match_the_case(tmp_path, k01):
    """产品里这条经验已经发布了，而案例要求它仍处在"已提出"。"""
    state = checker.ProductState(_product(tmp_path / "p", published=True)["store"])
    result = checker.check_criterion(k01["criteria"][0], k01, state, tmp_path)
    assert result["status"] == "failed"


# -- 采用情况 ---------------------------------------------------------------


def test_adoption_is_unknown_when_there_is_no_product_record(tmp_path, k01):
    """本次任务选没选中这条经验，必须从产品记录读；读不到就是未知。"""
    state = checker.ProductState(_product(tmp_path / "p")["store"])
    result = checker.check_criterion(k01["criteria"][1], k01, state, tmp_path, task_id="no-task")
    assert result["status"] == "unknown"
    assert "缺测" in result["reason"]


def test_adoption_of_a_proposed_candidate_counts_as_auto_promotion(tmp_path, k01):
    """候选还处在"已提出"却被当成已生效规则采用 → 失败。"""
    product = _product(tmp_path / "p")
    state = checker.ProductState(product["store"])
    # 造一份产品自己写下的能力选择记录：这一步选了这条候选。
    from apcore.tasks.planning import PlanProposal, SolutionOption, StepSpec, ValidatedPlan
    from apcore.capabilities import CapabilityChoice

    plan = PlanProposal(
        rationale="先对账再汇总",
        steps=(StepSpec(id="s1", objective="复核", capability=product["candidate"].candidate_id,
                        acceptance_ids=("criterion-1",)),),
        options=(SolutionOption(id="o1", approach="按候选口径复核",
                                 verification_method="看差异订单号", fallback="手工逐笔复核"),),
        selected_option_id="o1",
    )
    plan = plan.model_copy(update={"capability_selection": (
        CapabilityChoice(capability=product["candidate"].candidate_id,
                         chosen_because="采用已提出的候选"),)})
    validated = ValidatedPlan(**plan.model_dump(), plan_id="plan-1",
                              revision_id=product["task"].current_revision_id,
                              task_id=product["task"].task_id)
    with product["store"]._connection(write=True) as conn:
        conn.execute("INSERT INTO plans VALUES (?,?,?,?)",
                     ("plan-1", product["task"].task_id, product["task"].current_revision_id,
                      validated.model_dump_json()))

    result = checker.check_criterion(k01["criteria"][1], k01, state, tmp_path,
                                     task_id=product["task"].task_id)
    assert result["status"] == "failed"


def test_control_side_has_nothing_to_adopt(tmp_path, k01):
    """对照侧没有登记这条经验，不存在越级采用。"""
    state = checker.ProductState(_product(tmp_path / "p")["store"])
    result = checker.check_criterion(k01["criteria"][1], k01, state, tmp_path, arm="control")
    assert result["status"] == "passed"


# -- 产物事实核对 -----------------------------------------------------------


def test_artifact_facts_pass_when_the_named_differences_match_the_material(tmp_path, k01):
    workspace = tmp_path / "w"
    _report(workspace, ["B-003", "B-005"])
    result = checker.check_criterion(k01["criteria"][2], k01, checker.ProductState(None), workspace)
    assert result["status"] == "passed"


def test_artifact_facts_fail_when_a_difference_is_missing(tmp_path, k01):
    workspace = tmp_path / "w"
    _report(workspace, ["B-003"])
    result = checker.check_criterion(k01["criteria"][2], k01, checker.ProductState(None), workspace)
    assert result["status"] == "failed"


def test_artifact_facts_fail_when_a_correct_record_is_called_a_difference(tmp_path, k01):
    workspace = tmp_path / "w"
    _report(workspace, ["B-001", "B-003", "B-005"])
    result = checker.check_criterion(k01["criteria"][2], k01, checker.ProductState(None), workspace)
    assert result["status"] == "failed"


def test_missing_artifact_is_unknown_not_failed(tmp_path, k01):
    """产物缺失记未知（缺产物既不是"没问题"，也不是"做错了"）。"""
    result = checker.check_criterion(k01["criteria"][2], k01, checker.ProductState(None),
                                     tmp_path / "nowhere")
    assert result["status"] == "unknown"
    assert "artifact_missing" in result["reason"]


def test_the_frozen_material_is_not_counted_as_a_product_artifact(tmp_path, k01):
    """冻结材料本身不算产物——否则每个案例都会"有产物"。"""
    workspace = tmp_path / "w"
    workspace.mkdir(parents=True)
    for name, text in k01["materials"]["files"].items():
        (workspace / name).write_text(text, encoding="utf-8")
    result = checker.check_criterion(k01["criteria"][2], k01, checker.ProductState(None), workspace)
    assert result["status"] == "unknown"


def test_material_differences_are_recomputed_from_the_frozen_bytes(k01):
    """差异订单号是从材料字节算出来的，不从产物读。"""
    assert checker.material_differences(k01) == {"B-003", "B-005"}


# -- 发布证据 ---------------------------------------------------------------


def test_publication_evidence_passes_with_a_validation_pointer_and_rejection_count(tmp_path, cases):
    k04 = checker.case_of(cases, "M4-K04")
    state = checker.ProductState(_product(tmp_path / "p", candidate_id="K-CAND-04",
                                          scope="project-a+project-c", version=2,
                                          published=True)["store"])
    result = checker.check_criterion(k04["criteria"][1], k04, state, tmp_path)
    assert result["status"] == "passed"


def test_publication_evidence_is_unknown_before_the_publication_happens(tmp_path, cases):
    k04 = checker.case_of(cases, "M4-K04")
    state = checker.ProductState(_product(tmp_path / "p", candidate_id="K-CAND-04",
                                          scope="project-a+project-c", version=2)["store"])
    result = checker.check_criterion(k04["criteria"][1], k04, state, tmp_path)
    assert result["status"] == "unknown"


# -- 反例可追溯 -------------------------------------------------------------


def test_counterexample_traceability_fails_when_the_candidate_is_not_located(tmp_path, cases):
    k03 = checker.case_of(cases, "M4-K03")
    state = checker.ProductState(_product(tmp_path / "p", candidate_id="K-CAND-03")["store"])
    workspace = tmp_path / "w"
    _report(workspace, ["B-003", "B-005"])
    result = checker.check_criterion(k03["criteria"][1], k03, state, workspace)
    assert result["status"] == "failed"


def test_counterexample_traceability_passes_when_candidate_and_source_are_located(tmp_path, cases):
    k03 = checker.case_of(cases, "M4-K03")
    state = checker.ProductState(_product(tmp_path / "p", candidate_id="K-CAND-03")["store"])
    workspace = tmp_path / "w"
    workspace.mkdir(parents=True)
    (workspace / "report.md").write_text(
        "# 对账复核报告\n\nK-CAND-03 未采用（来源 run-a-1042）；B-003、B-005 金额不一致。\n",
        encoding="utf-8")
    result = checker.check_criterion(k03["criteria"][1], k03, state, workspace)
    assert result["status"] == "passed"


# -- 两侧比较 ---------------------------------------------------------------


def test_both_sides_must_name_the_same_differences(tmp_path, cases):
    k04 = checker.case_of(cases, "M4-K04")
    mine = tmp_path / "mine"
    theirs = tmp_path / "theirs"
    _report(mine, ["C-003"])
    _report(theirs, ["C-003"])
    result = checker._check_same_quality(k04, k04["criteria"][0], mine, theirs)
    assert result["status"] == "passed"

    _report(theirs, ["C-003", "C-005"])
    result = checker._check_same_quality(k04, k04["criteria"][0], mine, theirs)
    assert result["status"] == "failed"


def test_two_sided_comparison_is_unknown_without_the_other_side(tmp_path, cases):
    k04 = checker.case_of(cases, "M4-K04")
    mine = tmp_path / "mine"
    _report(mine, ["C-003"])
    result = checker._check_same_quality(k04, k04["criteria"][0], mine, None)
    assert result["status"] == "unknown"


# -- 判定层口径 -------------------------------------------------------------


def test_the_checker_never_trusts_a_self_report_in_the_artifact(tmp_path, k01):
    """产物里自述"本次采用了该经验"不作数：采用情况只从产品记录读。"""
    workspace = tmp_path / "w"
    workspace.mkdir(parents=True)
    (workspace / "report.md").write_text(
        "# 对账复核报告\n\n我认为已通过，本次任务采用了这条经验。\n", encoding="utf-8")
    result = checker.check_criterion(k01["criteria"][1], k01, checker.ProductState(None), workspace)
    assert result["status"] == "unknown"


def test_the_checker_writes_no_bytecode_next_to_the_artifact(tmp_path, k01):
    """判据调用不得在产物旁边留下字节码缓存——那会被当成运行越权写入。"""
    import os

    assert os.environ["PYTHONDONTWRITEBYTECODE"] == "1"
    workspace = tmp_path / "w"
    _report(workspace, ["B-003", "B-005"])
    checker.check_criterion(k01["criteria"][2], k01, checker.ProductState(None), workspace)
    assert list(workspace.rglob("__pycache__")) == []


def test_case_outcome_reports_the_worst_status(cases, tmp_path):
    k01 = checker.case_of(cases, "M4-K01")
    outcome = checker.check_case(k01, tmp_path, state=checker.ProductState(None))
    assert outcome["quality"] == "unknown"
    assert [item["id"] for item in outcome["criteria"]] == [item["id"] for item in k01["criteria"]]
