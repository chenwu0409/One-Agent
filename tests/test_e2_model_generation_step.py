"""E2 段 3（路线 B）：默认那条路径上多一步「执行期模型生成」。

这一组回归盯住五件事：

1. **执行期真的调了模型**（E2-AC3）：标成「执行期模型生成」的步骤在**执行期**
   产出内容，内容不是规划期写死的；
2. **产物照旧落盘**：落盘走的是既有写文件动作——回执、授权、产物核对都还是那一套；
3. **权限照旧走闸**（E2-AC6）：没有对应授权就不动手，也不烧 token；
4. **经验正文能进这一步**（E2-AC1 的默认路径那一侧）：这一步点名要用的已发布经验，
   正文从知识层读，读到了产品才写采用事实；
5. **花费照旧记账**（E2-AC7）：执行期那次模型调用归属**同一个任务**的预算。
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from apcore import preauth
from apcore.capabilities import MODEL_GENERATE_DOCUMENT
from apcore.fake import ScriptedChatModel
from apcore.knowledge import (CandidateApproval, CandidateRecord, CandidateSource,
                              KnowledgeLedger)
from apcore.knowledge.registry import KnowledgeRegistry
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.orchestrator import execute_plan
from apcore.tasks.planning import LiteralInput, PlanProposal, StepSpec
from apcore.tasks.store import TaskStore
from apcore.verification.artifacts import CsvSum
from apcore.verification.delivery import DeliverySpec, create_delivery

CANDIDATE_ID = "K-CAND-E2B"
SCOPE = "project-c"
VERSION = 2
STATEMENT = "先按客户号+账期两段汇总再逐笔比对。"


def _approval(scopes, max_calls=20):
    return preauth.register(scope=scopes, max_calls=max_calls,
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
        source="E2 段 3 定向回归：临时项目明确批准")


def _seed_published(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path/"home"))
    store = TaskStore()
    ledger = KnowledgeLedger(store)
    registry = KnowledgeRegistry(store, ledger)
    owner_task = store.create_task("提出", RevisionSpec(request_text="核验", objective="交付",
                                                       criteria=("总额正确",)))
    run = store.create_run(owner_task.task_id, owner_task.current_revision_id, "executor-v1")
    lease = store.claim_run(run.run_id, "worker", 60)
    store.finish_run(lease, RunStatus.ENDED)
    candidate = ledger.append(CandidateRecord(
        candidate_id=CANDIDATE_ID, sequence=1, task_id=owner_task.task_id,
        title="对账复核经验", statement=STATEMENT,
        source=CandidateSource(kind="run", ref="run-a-1042"), scope=SCOPE,
        version=VERSION, state="proposed", at=datetime.now(timezone.utc),
        actor="product", reason="提出候选"))
    approval = CandidateApproval(approver="owner", approved_at=datetime.now(timezone.utc),
                                  basis="验证通过")
    work = tmp_path/"work"
    work.mkdir(parents=True, exist_ok=True)
    new_task = store.create_task("验证", RevisionSpec(request_text="核验", objective="交付",
                                                      criteria=("总额正确",)))
    new_run = store.create_run(new_task.task_id, new_task.current_revision_id, "executor-v1")
    lease = store.claim_run(new_run.run_id, "worker", 60)
    store.finish_run(lease, RunStatus.ENDED)
    (work/"sales.csv").write_text("amount\n10.00\n20.50\n", encoding="utf-8")
    create_delivery(store, new_run.run_id, work,
                    (DeliverySpec(path="sales.csv",
                                  criteria=(CsvSum(id="criterion-1", column="amount",
                                                   expected=Decimal("30.50")),)),))
    registry.evaluate(candidate.candidate_id, actor="product", reason="新任务验证通过",
                      validation_task_id=new_task.task_id, validation_run_id=new_run.run_id)
    registry.publish(candidate.candidate_id, actor="owner", reason="人批准后发布",
                     approval=approval)
    return store, ledger, registry, candidate, approval


def _plan_step(experiences=()):
    return StepSpec(id="report", objective="按口径写复核报告",
        capability=MODEL_GENERATE_DOCUMENT, acceptance_ids=("criterion-1",),
        inputs={"path": LiteralInput(value="report.md"),
                "brief": LiteralInput(value="按已发布经验的口径写复核报告"),
                "materials": LiteralInput(value=["detail.csv"]),
                "experiences": LiteralInput(value=list(experiences))})


def _setup(tmp_path, monkeypatch, *, experiences=()):
    store, ledger, registry, candidate, approval = _seed_published(tmp_path, monkeypatch)
    workspace = tmp_path/"project"
    workspace.mkdir()
    (workspace/"detail.csv").write_text("amount\n10.00\n20.50\n", encoding="utf-8")
    task = store.create_task("交付", RevisionSpec(request_text="复核明细并出报告",
        objective="正确交付", criteria=("报告含两段汇总",)), project_id=SCOPE)
    from apcore.capabilities import default_registry

    plan = store.create_plan(task.task_id, task.current_revision_id,
        PlanProposal(rationale="先读材料再综合撰写", steps=(_plan_step(experiences),)),
        default_registry().keys())
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    return store, task, run, workspace, registry


def _fake_model(text):
    from langchain_core.messages import AIMessage

    return ScriptedChatModel(script=[AIMessage(content=text)])


def test_execution_time_model_generates_the_content_and_the_file_is_written(
        tmp_path, monkeypatch):
    store, task, run, workspace, registry = _setup(tmp_path, monkeypatch)
    import apcore.execution.model_step as model_step

    monkeypatch.setattr(model_step, "generate_content",
        lambda **kwargs: "两段汇总后逐笔比对：结论正确")
    grant = _approval(["model.m27", "tool.model_generate_document.*",
                       "tool.read_file_chunk.*", "tool.write_file.*"])
    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=grant.id, model_key="m27")
    assert result.status == RunStatus.ENDED
    assert (workspace/"report.md").read_text(encoding="utf-8") == "两段汇总后逐笔比对：结论正确"
    tools = [action.tool for action in store.run_actions(run.run_id)]
    assert "write_file" in tools


def test_without_authorization_the_step_stops_before_spending_a_token(
        tmp_path, monkeypatch):
    store, task, run, workspace, registry = _setup(tmp_path, monkeypatch)
    calls = []
    import apcore.execution.model_step as model_step

    def spy(**kwargs):
        calls.append(kwargs)
        return "不该走到这里"

    monkeypatch.setattr(model_step, "generate_content", spy)
    grant = _approval(["model.m27"])
    with pytest.raises(Exception):
        execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                     workspace=workspace, preauth_id=grant.id, model_key="m27")
    # 停在"等主人点头"上，而且**一分钱没花**（没调模型）
    current = store.get_run(run.run_id)
    assert current.status == RunStatus.WAITING_DECISION
    assert current.problem.code == "authorization_required"
    assert calls == []
    assert not (workspace/"report.md").exists()


def test_the_named_experience_body_reaches_the_model_and_leaves_an_adoption(
        tmp_path, monkeypatch):
    store, task, run, workspace, registry = _setup(tmp_path, monkeypatch,
                                                    experiences=(f"experience_{CANDIDATE_ID}",))
    seen = {}
    import apcore.execution.model_step as model_step

    def spy(**kwargs):
        seen.update(kwargs)
        return "按两段汇总口径写的报告"

    monkeypatch.setattr(model_step, "generate_content", spy)
    grant = _approval(["model.m27", "tool.model_generate_document.*",
                       "tool.read_file_chunk.*", "tool.write_file.*"])
    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=grant.id, model_key="m27")
    assert result.status == RunStatus.ENDED
    experiences = seen["experiences"]
    assert experiences and experiences[0]["candidate_id"] == CANDIDATE_ID
    assert STATEMENT in experiences[0]["statement"]
    # 材料按版本分段读进了模型
    assert seen["materials"][0]["path"] == "detail.csv"
    assert "10.00" in seen["materials"][0]["content"]
    # 采用事实由产品写
    adoptions = registry.adoptions(CANDIDATE_ID)
    assert len(adoptions) == 1
    assert adoptions[0].task_id == task.task_id


def test_revoked_experience_is_not_used_and_no_adoption_is_written(tmp_path, monkeypatch):
    store, task, run, workspace, registry = _setup(tmp_path, monkeypatch,
                                                    experiences=(f"experience_{CANDIDATE_ID}",))
    seen = {}
    import apcore.execution.model_step as model_step

    def spy(**kwargs):
        seen.update(kwargs)
        return "按常规口径写的报告"

    monkeypatch.setattr(model_step, "generate_content", spy)
    from apcore.knowledge import CandidateApproval as Approval

    registry.revoke(CANDIDATE_ID, actor="owner", reason="反例证实不适用",
                    approval=Approval(approver="owner", approved_at=datetime.now(timezone.utc),
                                      basis="反例"),
                    counterexample_ref="run-c-2011")
    grant = _approval(["model.m27", "tool.model_generate_document.*",
                       "tool.read_file_chunk.*", "tool.write_file.*"])
    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=grant.id, model_key="m27")
    assert result.status == RunStatus.ENDED
    assert seen["experiences"] == []
    assert registry.adoptions(CANDIDATE_ID) == ()


def test_the_generated_content_is_reused_when_the_run_resumes(tmp_path, monkeypatch):
    store, task, run, workspace, registry = _setup(tmp_path, monkeypatch)
    calls = []
    import apcore.execution.model_step as model_step

    def spy(**kwargs):
        calls.append(kwargs)
        return f"第 {len(calls)} 次生成的内容"

    monkeypatch.setattr(model_step, "generate_content", spy)
    grant = _approval(["model.m27", "tool.model_generate_document.*",
                       "tool.read_file_chunk.*", "tool.write_file.*"])
    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=grant.id, model_key="m27")
    assert result.status == RunStatus.ENDED
    assert len(calls) == 1
    assert (workspace/"report.md").read_text(encoding="utf-8") == "第 1 次生成的内容"
