"""已发布经验进入能力目录（段 4 的 M4-T08）。

这一组回归盯住四件事：

1. **已发布的经验才进目录**：还处在"已提出／已评估"的候选不是能力；
2. **撤回即刻生效**：处在生效撤回下的经验从目录里消失，
   规划时也不会作为可选分支交给模型；
3. **范围外不误用**：适用范围外的经验仍然登记（看得见它存在、看得见为什么用不了），
   但可用性判为不可用，不作为可选分支；
4. **不引入新的权限来源**：经验类能力不带任何权限字段，
   目录条目只引用已发布记录（正文按需读取，不复制）。

产品代码：``src/apcore/capabilities.py``（登记分支）、``src/apcore/tasks/planner.py``
（按本次任务的适用范围登记）、``src/apcore/tasks/orchestrator.py``（动手前的可用性复核
与采用记录）。
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from apcore import preauth
from apcore.capabilities import (EXPERIENCE_CAPABILITY_PREFIX, default_registry,
                                 experience_capability_id, task_scope)
from apcore.knowledge import (CandidateApproval, CandidateRecord, CandidateSource,
                              KnowledgeLedger)
from apcore.knowledge.registry import KnowledgeRegistry
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.planning import LiteralInput, PlanProposal, StepSpec
from apcore.tasks.store import TaskStore
from apcore.verification.artifacts import CsvSum
from apcore.verification.delivery import DeliverySpec, create_delivery

CANDIDATE_ID = "K-CAND-02"
SCOPE = "project-a+project-c"
VERSION = 2
STATEMENT = "先按客户号+账期两段汇总再逐笔比对。"


def _seed(tmp_path, monkeypatch, *, scope=SCOPE, version=VERSION, state="published",
          title="项目 A 的对账复核经验", statement=STATEMENT):
    """在任务库里造出一条候选，并按需发布／撤回它。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    store = TaskStore()
    ledger = KnowledgeLedger(store)
    registry = KnowledgeRegistry(store, ledger)
    owner_task = store.create_task("提出", RevisionSpec(request_text="核验", objective="交付",
                                                       criteria=("总额正确",)))
    run = store.create_run(owner_task.task_id, owner_task.current_revision_id, "executor-v1")
    lease = store.claim_run(run.run_id, "worker", 60)
    store.finish_run(lease, RunStatus.ENDED)
    candidate = ledger.append(CandidateRecord(
        candidate_id=CANDIDATE_ID, sequence=1, task_id=owner_task.task_id, title=title,
        statement=statement, source=CandidateSource(kind="run", ref="run-a-1042"),
        scope=scope, version=version, state="proposed",
        at=datetime.now(timezone.utc), actor="product", reason="提出候选"))
    approval = CandidateApproval(approver="owner", approved_at=datetime.now(timezone.utc),
                                  basis="验证通过")
    if state == "published":
        work = tmp_path / "work"
        work.mkdir(parents=True, exist_ok=True)
        new_task = store.create_task("验证", RevisionSpec(request_text="核验", objective="交付",
                                                           criteria=("总额正确",)))
        new_run = store.create_run(new_task.task_id, new_task.current_revision_id, "executor-v1")
        lease = store.claim_run(new_run.run_id, "worker", 60)
        store.finish_run(lease, RunStatus.ENDED)
        (work / "sales.csv").write_text("amount\n10.00\n20.50\n", encoding="utf-8")
        create_delivery(store, new_run.run_id, work,
                        (DeliverySpec(path="sales.csv",
                                      criteria=(CsvSum(id="criterion-1", column="amount",
                                                       expected=Decimal("30.50")),)),))
        registry.evaluate(candidate.candidate_id, actor="product", reason="新任务验证通过",
                          validation_task_id=new_task.task_id, validation_run_id=new_run.run_id)
        registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布",
                         approval=approval)
    return store, ledger, registry, candidate, approval


def _views(registry, prefix=EXPERIENCE_CAPABILITY_PREFIX):
    return [item for item in registry.views() if item.id.startswith(prefix)]


def test_published_experience_appears_in_the_catalog_as_a_skill(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    catalog = default_registry(scope="project-c")
    views = _views(catalog)
    assert len(views) == 1
    assert views[0].id == experience_capability_id(CANDIDATE_ID)
    assert views[0].kind == "skill"
    assert views[0].version == f"v{VERSION}"
    assert views[0].availability.status == "available"


def test_catalog_entry_references_the_publication_instead_of_copying_the_body(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    view = _views(default_registry(scope="project-c"))[0]
    assert "K-CAND-02:p0001" in view.description
    assert STATEMENT not in view.description
    assert view.description.count("两段汇总") == 0


def test_experience_capability_carries_no_new_permission_source(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    view = _views(default_registry(scope="project-c"))[0]
    assert view.required_permissions == ()
    assert view.side_effect == "none"


def test_candidate_that_is_not_published_never_enters_the_catalog(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch, state="proposed")
    assert _views(default_registry(scope="project-c")) == []


def test_revoked_experience_is_gone_from_the_catalog(tmp_path, monkeypatch):
    store, ledger, registry, candidate, approval = _seed(tmp_path, monkeypatch)
    registry.revoke(candidate.candidate_id, actor="owner", reason="反例证实不适用",
                    approval=approval, counterexample_ref="run-c-2011")
    assert _views(default_registry(scope="project-c")) == []
    assert registry.available_candidates("project-c") == ()


def test_out_of_scope_experience_is_listed_but_not_usable(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    view = _views(default_registry(scope="project-b"))[0]
    assert view.availability.status == "unavailable"
    assert "project-b" in view.availability.reason


def test_out_of_scope_experience_is_not_offered_to_the_model(tmp_path, monkeypatch):
    from apcore.tasks.planner import _planning_model_schema

    _seed(tmp_path, monkeypatch)
    offered = {branch["properties"]["capability"]["const"]
               for branch in _planning_model_schema(default_registry(scope="project-b"))["$defs"]["StepSpec"]["allOf"][0]["oneOf"]}
    assert experience_capability_id(CANDIDATE_ID) not in offered
    assert "read_file" in offered


def test_revoked_experience_is_not_offered_to_the_model(tmp_path, monkeypatch):
    from apcore.tasks.planner import _planning_model_schema

    store, ledger, registry, candidate, approval = _seed(tmp_path, monkeypatch)
    registry.revoke(candidate.candidate_id, actor="owner", reason="反例证实不适用",
                    approval=approval, counterexample_ref="run-c-2011")
    offered = {branch["properties"]["capability"]["const"]
               for branch in _planning_model_schema(default_registry(scope="project-c"))["$defs"]["StepSpec"]["allOf"][0]["oneOf"]}
    assert experience_capability_id(CANDIDATE_ID) not in offered


def test_published_experience_is_offered_to_the_model(tmp_path, monkeypatch):
    from apcore.tasks.planner import _planning_model_schema

    _seed(tmp_path, monkeypatch)
    offered = {branch["properties"]["capability"]["const"]
               for branch in _planning_model_schema(default_registry(scope="project-c"))["$defs"]["StepSpec"]["allOf"][0]["oneOf"]}
    assert experience_capability_id(CANDIDATE_ID) in offered


def test_catalog_without_a_scope_registers_no_experience(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    assert _views(default_registry()) == []


def test_existing_capabilities_are_untouched(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    keys = default_registry(scope="project-c").keys()
    assert {"read_file@v1", "write_file@v1", "read_file_chunk@v1",
            "summarize_sales_csv@v1", "merge_branch_outputs@v1"} <= keys
    assert default_registry().keys() == {
        "read_file@v1", "write_file@v1", "read_file_chunk@v1",
        "summarize_sales_csv@v1", "merge_branch_outputs@v1",
        "model_generate_document@v1"}


def test_body_is_read_on_demand_by_the_capability_itself(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    capability = default_registry(scope="project-c").get(experience_capability_id(CANDIDATE_ID),
                                                          f"v{VERSION}")
    payload = capability.tool.invoke({})
    assert STATEMENT in payload
    assert "K-CAND-02:p0001" in payload
    assert "run-a-1042" in payload


def test_availability_follows_the_three_state_rule(tmp_path, monkeypatch):
    store, ledger, registry, candidate, approval = _seed(tmp_path, monkeypatch)
    catalog = default_registry(scope="project-c")
    identity = experience_capability_id(CANDIDATE_ID)
    assert catalog.availability(identity, f"v{VERSION}").status == "available"
    assert catalog.availability(identity, f"v{VERSION}", scope="project-b").status == "unavailable"
    registry.revoke(candidate.candidate_id, actor="owner", reason="反例证实不适用",
                    approval=approval, counterexample_ref="run-c-2011")
    # 撤回之后这条能力不再登记；同一次登记里留下的探针也会立刻改口。
    assert catalog.availability(identity, f"v{VERSION}").status == "unavailable"


def test_task_scope_is_the_project_the_task_belongs_to(tmp_path, monkeypatch):
    _seed(tmp_path, monkeypatch)
    store = TaskStore()
    task = store.create_task("交付", RevisionSpec(request_text="写报告", objective="写报告",
                                                  criteria=("报告",)), project_id="project-c")
    assert task_scope(store, task.task_id) == "project-c"
    plain = store.create_task("交付", RevisionSpec(request_text="写报告", objective="写报告",
                                                    criteria=("报告",)))
    assert task_scope(store, plain.task_id) == ""


def test_a_run_that_uses_the_experience_leaves_a_product_side_adoption_record(tmp_path, monkeypatch):
    from apcore.tasks.orchestrator import execute_plan

    store, ledger, registry, candidate, approval = _seed(tmp_path, monkeypatch)
    workspace = tmp_path / "project"
    workspace.mkdir()
    task = store.create_task("交付", RevisionSpec(request_text="参考经验做复核", objective="交付报告",
                                                  criteria=("报告含结论",)), project_id="project-c")
    writer = StepSpec(id="write", objective="写报告", capability="write_file",
                      acceptance_ids=("criterion-1",),
                      inputs={"path": LiteralInput(value="report.txt"),
                              "content": LiteralInput(value="结论：可行")})
    reader = StepSpec(id="use-experience", objective="读取这条已发布经验",
                      capability=experience_capability_id(CANDIDATE_ID),
                      capability_version=f"v{VERSION}",
                      depends_on=("write",), acceptance_ids=("criterion-1",))
    plan = store.create_plan(task.task_id, task.current_revision_id,
                              PlanProposal(rationale="先写再参考经验",
                                           steps=(writer, reader)),
                              default_registry(scope="project-c").keys())
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    grant = preauth.register(
        scope=["tool.write_file.*", f"tool.{experience_capability_id(CANDIDATE_ID)}.*"],
        expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        source="测试批准临时项目操作", max_calls=10)
    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=grant.id)
    assert result.status == RunStatus.ENDED
    adoptions = registry.adoptions(CANDIDATE_ID)
    assert len(adoptions) == 1
    assert adoptions[0].task_id == task.task_id
    assert adoptions[0].run_id == run.run_id
    assert adoptions[0].version == VERSION


def test_a_run_never_adopts_an_experience_outside_its_scope(tmp_path, monkeypatch):
    from apcore.tasks.orchestrator import execute_plan

    store, ledger, registry, candidate, approval = _seed(tmp_path, monkeypatch)
    workspace = tmp_path / "project"
    workspace.mkdir()
    task = store.create_task("交付", RevisionSpec(request_text="参考经验做复核", objective="交付报告",
                                                  criteria=("报告含结论",)), project_id="project-b")
    writer = StepSpec(id="write", objective="写报告", capability="write_file",
                      acceptance_ids=("criterion-1",),
                      inputs={"path": LiteralInput(value="report.txt"),
                              "content": LiteralInput(value="结论：可行")})
    plan = store.create_plan(task.task_id, task.current_revision_id,
                              PlanProposal(rationale="写报告", steps=(writer,)),
                              default_registry(scope="project-b").keys())
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    grant = preauth.register(
        scope=["tool.write_file.*"],
        expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        source="测试批准临时项目操作", max_calls=10)
    assert execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                         workspace=workspace, preauth_id=grant.id).status == RunStatus.ENDED
    assert registry.adoptions(CANDIDATE_ID) == ()


def test_a_plan_may_not_claim_a_capability_the_catalog_does_not_have(tmp_path, monkeypatch):
    from apcore.tasks.planning import validate_plan

    _seed(tmp_path, monkeypatch)
    task = TaskStore().create_task("交付", RevisionSpec(request_text="写报告", objective="写报告",
                                                         criteria=("报告",)))
    proposal = PlanProposal(rationale="用一条没登记的经验",
                            steps=(StepSpec(id="s1", objective="用经验", capability="experience_K-CAND-99",
                                            acceptance_ids=("criterion-1",)),))
    with pytest.raises(Exception):
        validate_plan(proposal, task.current_revision_id, default_registry(scope="project-c").keys())
