"""E2 段 2（路线 A）：执行期模型能自己读到已发布经验，用到了产品才记采用事实。

这一组回归盯住六件事：

1. **执行期模型能拿到正文**（E2-AC1）：模型真的调那个读经验的工具，
   正文进它的上下文，产物里用上了这条口径；
2. **没调就不写**（E2-AC2）：模型没调那个工具，产品**不写**采用记录；
3. **撤回即刻生效**（E2-AC4）：任务开始之后那条经验被撤回，再调就读不到正文，
   产品也不写采用记录；
4. **范围外不进这次的候选集合**（E2-AC5）：适用范围外的经验既不在提示里，
   读了也被拒；
5. **权限照旧走闸**（E2-AC6）：没有对应授权就调不动，读经验不带任何新权限；
6. **花费照旧记账**（E2-AC7）：执行期的模型调用归属**同一个任务**的预算。
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from langchain_core.messages import AIMessage

from apcore import preauth
from apcore.execution.langchain_agent import run_langchain
from apcore.fake import ScriptedChatModel
from apcore.knowledge import (CandidateApproval, CandidateRecord, CandidateSource,
                              KnowledgeLedger)
from apcore.knowledge.experience_access import applicable_experiences
from apcore.knowledge.registry import KnowledgeRegistry
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.store import TaskStore
from apcore.verification.artifacts import CsvSum
from apcore.verification.delivery import DeliverySpec, create_delivery

CANDIDATE_ID = "K-CAND-E2"
SCOPE = "project-c"
VERSION = 2
STATEMENT = "先按客户号+账期两段汇总再逐笔比对。"


def _approval(scopes, max_calls=10):
    return preauth.register(scope=scopes, max_calls=max_calls,
        expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
        source="E2 段 2 定向回归：临时项目明确批准")


def _seed_published(tmp_path, monkeypatch, *, scope=SCOPE):
    """在任务库里造出一条**已发布**的经验（走产品自己的发布流程）。"""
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
        source=CandidateSource(kind="run", ref="run-a-1042"), scope=scope,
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


def _task(store):
    return store.create_task("报告", RevisionSpec(request_text="复核明细并出报告",
        objective="正确交付", criteria=("文件包含两段汇总",)), project_id=SCOPE)


def _script_read_then_write():
    return [
        AIMessage(content="先看口径", tool_calls=[{"name":"read_experience", "id":"read-one",
            "args":{"candidate_id":CANDIDATE_ID}}]),
        AIMessage(content="按口径写", tool_calls=[{"name":"write_file", "id":"write-one",
            "args":{"path":"report.txt","content":"两段汇总后逐笔比对：结论正确"}}]),
        AIMessage(content="done"),
    ]


def _run(store, task, workspace, model, grant):
    run = store.create_run(task.task_id, task.current_revision_id, "langchain-v1")
    result = run_langchain(store, run.run_id, owner="test", lease_seconds=60,
                            workspace=workspace, preauth_id=grant.id, model_key="m27",
                            model_factory=lambda key, tools: model)
    return run, result


def test_execution_time_model_reads_the_published_experience_and_leaves_an_adoption(
        tmp_path, monkeypatch):
    store, ledger, registry, candidate, approval = _seed_published(tmp_path, monkeypatch)
    task = _task(store)
    workspace = tmp_path/"project"
    workspace.mkdir()
    model = ScriptedChatModel(script=_script_read_then_write())
    grant = _approval(["model.m27", "tool.read_experience.*", "tool.write_file.*"])
    run, result = _run(store, task, workspace, model, grant)
    assert result.status == RunStatus.ENDED
    # 模型真的调了读经验那个工具，回执落在产品自己的动作账上
    tools = [action.tool for action in store.run_actions(run.run_id)]
    assert "read_experience" in tools
    # 采用事实由产品写，不是模型自述
    adoptions = registry.adoptions(CANDIDATE_ID)
    assert len(adoptions) == 1
    assert adoptions[0].task_id == task.task_id
    assert adoptions[0].run_id == run.run_id
    assert (workspace/"report.txt").read_text(encoding="utf-8") == "两段汇总后逐笔比对：结论正确"


def test_no_read_means_no_adoption_record(tmp_path, monkeypatch):
    store, ledger, registry, candidate, approval = _seed_published(tmp_path, monkeypatch)
    task = _task(store)
    workspace = tmp_path/"project"
    workspace.mkdir()
    model = ScriptedChatModel(script=[
        AIMessage(content="直接写", tool_calls=[{"name":"write_file", "id":"write-one",
            "args":{"path":"report.txt","content":"结论正确"}}]),
        AIMessage(content="done")])
    grant = _approval(["model.m27", "tool.read_experience.*", "tool.write_file.*"])
    run, result = _run(store, task, workspace, model, grant)
    assert result.status == RunStatus.ENDED
    assert registry.adoptions(CANDIDATE_ID) == ()
    assert "read_experience" not in [action.tool for action in store.run_actions(run.run_id)]


def test_revoked_experience_cannot_be_read_after_the_run_started(tmp_path, monkeypatch):
    store, ledger, registry, candidate, approval = _seed_published(tmp_path, monkeypatch)
    task = _task(store)
    workspace = tmp_path/"project"
    workspace.mkdir()

    class RevokeOnFirstCall(ScriptedChatModel):
        def _generate(self, messages, **kwargs):
            result = super()._generate(messages, **kwargs)
            if self.cursor == 1:
                registry.revoke(candidate.candidate_id, actor="owner",
                                reason="反例证实不适用", approval=approval,
                                counterexample_ref="run-c-2011")
            return result

    model = RevokeOnFirstCall(script=_script_read_then_write())
    grant = _approval(["model.m27", "tool.read_experience.*", "tool.write_file.*"])
    run, result = _run(store, task, workspace, model, grant)
    assert result.status == RunStatus.ENDED
    # 撤回之后读不到正文：产品不写采用记录
    assert registry.adoptions(CANDIDATE_ID) == ()
    receipt = store.path.parent/"receipts"
    bodies = [path.read_text(encoding="utf-8") for path in receipt.glob("*.json")]
    assert any("撤回即刻生效" in body for body in bodies)


def test_out_of_scope_experience_is_not_offered_and_cannot_be_read(tmp_path, monkeypatch):
    store, ledger, registry, candidate, approval = _seed_published(tmp_path, monkeypatch)
    assert applicable_experiences(store, "project-b") == ()
    assert applicable_experiences(store, SCOPE)[0]["candidate_id"] == CANDIDATE_ID
    from apcore.knowledge.experience_access import experience_reader

    payload = experience_reader(store, CANDIDATE_ID, "project-b")()
    assert "不在本次任务的适用范围内" in payload
    assert STATEMENT not in payload


def test_reading_an_experience_still_needs_its_own_authorization(tmp_path, monkeypatch):
    store, ledger, registry, candidate, approval = _seed_published(tmp_path, monkeypatch)
    task = _task(store)
    workspace = tmp_path/"project"
    workspace.mkdir()
    model = ScriptedChatModel(script=_script_read_then_write())
    grant = _approval(["model.m27", "tool.write_file.*"])
    run = store.create_run(task.task_id, task.current_revision_id, "langchain-v1")
    with pytest.raises(preauth.PreAuthError):
        run_langchain(store, run.run_id, owner="test", lease_seconds=60, workspace=workspace,
                      preauth_id=grant.id, model_key="m27",
                      model_factory=lambda key, tools: model)
    # 没授权就调不动：动作停在"意图"，没有回执，也没有采用记录
    actions = store.run_actions(run.run_id)
    assert actions and actions[0].state == "intent" and actions[0].reservation_ref is None
    assert registry.adoptions(CANDIDATE_ID) == ()


def test_execution_time_model_call_is_charged_to_the_same_task(tmp_path, monkeypatch):
    import apcore.execution.langchain_agent as adapter

    store, ledger, registry, candidate, approval = _seed_published(tmp_path, monkeypatch)
    task = _task(store)
    workspace = tmp_path/"project"
    workspace.mkdir()
    model = ScriptedChatModel(script=_script_read_then_write())
    grant = _approval(["model.m27", "tool.read_experience.*", "tool.write_file.*"])
    seen = []
    original = adapter.call_model

    def spy(**kwargs):
        seen.append(kwargs.get("budget_task_id"))
        return original(**kwargs)

    monkeypatch.setattr(adapter, "call_model", spy)
    run, result = _run(store, task, workspace, model, grant)
    assert result.status == RunStatus.ENDED
    assert seen and all(item == task.task_id for item in seen)
    # 模型调用与工具调用都记在同一份授权上（三次模型调用 ＋ 两次工具调用）
    assert preauth.get(grant.id).calls_used == 5
