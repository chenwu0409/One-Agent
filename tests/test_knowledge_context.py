"""队列第 1 项阶段一回归：客户事实（能查、能引用）与业务线归集。

这些测试不调用模型、不消耗额度：它们用本地临时目录与手工构造的对象驱动，
检查的是**口径与实现**——事实只允许人点确认（模型只能提草案）、草案不可被引用、
引用只追加且带「谁／哪次交付／哪条事实哪一版／支撑哪句结论」、范围外引用被拒、
业务线之间不自动互见、可见性沿用既有那一处判据、检索带来源且查不到就如实说。

不检查界面：阶段一的界面属工作台侧的接入（照契约接即可）。
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from apcore import contract
from apcore.knowledge.context import (
    GAP_CRITERIA,
    confirm_fact,
    create_business_line,
    list_business_lines,
    list_facts,
    list_references,
    propose_fact,
    record_reference,
    revise_fact,
    search_context,
    withdraw_fact,
)
from apcore.knowledge.facts import FactConfirmation, FactRefused, check_fact_transition
from apcore.service import ServiceError
from apcore.tasks.models import RevisionSpec
from apcore.tasks.store import TaskStore
from apcore.tenancy import Identity

FIXED_AT = datetime.fromisoformat("2026-12-24T00:00:00+00:00")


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


def _runner() -> Identity:
    """有 run 范围的主体（可以提草案，但不能确认）。"""
    return Identity(tenant_id="default", principal="model",
                    scopes=frozenset({contract.SCOPE_READ, contract.SCOPE_RUN}))


def _reader() -> Identity:
    return Identity(tenant_id="default", principal="reader",
                    scopes=frozenset({contract.SCOPE_READ}))


def _task(store: TaskStore, project_id: str = "P-001", title: str = "对账复核"):
    return store.create_task(title, RevisionSpec(request_text="核验产物", objective="正确交付",
                                                 criteria=("总额正确",)),
                              project_id=project_id)


def _propose(scope: str = "P-001", *, business_line_id: str = "",
             identity: Identity | None = None, statement: str = "结算口径是 T+3。"):
    return propose_fact(
        title="结算口径",
        statement=statement,
        scope=scope,
        source_kind="upload",
        source_ref="up-1",
        source_excerpt="本月结算周期 T+3，金额单位为元",
        business_line_id=business_line_id,
        identity=identity or _runner())


# -- 事实由人确认 ------------------------------------------------------------


def test_draft_is_not_a_confirmed_fact(store):
    """模型只能提草案：草案不是「确认的事实」。"""
    fact = _propose()
    assert fact.state == "draft"
    assert fact.referenceable is False
    assert fact.confirmation is None


def test_model_cannot_confirm_a_fact(store):
    """确认落在人批准的位置上：没有 approve 范围的主体触发不了。"""
    fact = _propose()
    with pytest.raises(ServiceError) as exc:
        confirm_fact(fact.fact_id, confirmer="model", confirmed_at=FIXED_AT,
                     basis="模型觉得对", identity=_runner())
    assert exc.value.code == contract.ERROR_FORBIDDEN


def test_confirmation_requires_the_three_elements(store):
    """确认留档三要素缺一不可：谁确认／什么时候／凭什么。"""
    fact = _propose()
    with pytest.raises(ServiceError) as exc:
        confirm_fact(fact.fact_id, confirmer="", confirmed_at=FIXED_AT,
                     basis="客户口头确认", identity=_owner())
    assert exc.value.code == contract.ERROR_INVALID
    with pytest.raises(ServiceError) as exc:
        confirm_fact(fact.fact_id, confirmer="owner", confirmed_at=FIXED_AT,
                     basis="  ", identity=_owner())
    assert exc.value.code == contract.ERROR_INVALID


def test_human_confirmation_makes_the_fact_referenceable(store):
    fact = _propose()
    confirmed = confirm_fact(fact.fact_id, confirmer="owner", confirmed_at=FIXED_AT,
                             basis="客户在确认页点过", identity=_owner())
    assert confirmed.state == "confirmed"
    assert confirmed.referenceable is True
    assert confirmed.confirmation["confirmer"] == "owner"


def test_withdrawn_is_the_end_of_the_line(store):
    fact = _propose()
    confirm_fact(fact.fact_id, confirmer="owner", confirmed_at=FIXED_AT,
                 basis="客户确认", identity=_owner())
    withdrawn = withdraw_fact(fact.fact_id, reason="口径已改", identity=_owner())
    assert withdrawn.state == "withdrawn"
    assert withdrawn.referenceable is False
    with pytest.raises(ServiceError) as exc:
        confirm_fact(fact.fact_id, confirmer="owner", confirmed_at=FIXED_AT,
                     basis="再确认一次", identity=_owner())
    assert exc.value.code == contract.ERROR_CONFLICT


def test_transition_rules_are_enforced_in_one_place():
    """流转合法性只有一处判据：草案可确认、已撤下是终点。"""
    with pytest.raises(FactRefused):
        check_fact_transition("draft", "confirmed")
    with pytest.raises(FactRefused):
        check_fact_transition("withdrawn", "confirmed")
    check_fact_transition("draft", "confirmed",
                          confirmation=FactConfirmation(confirmer="owner",
                                                       confirmed_at=FIXED_AT,
                                                       basis="客户确认"))


def test_proposing_the_same_fact_twice_is_idempotent(store):
    """同样的内容再提一次就是同一条：不追加新版本、不改状态。"""
    first = _propose()
    again = _propose()
    assert again.fact_id == first.fact_id
    assert again.version == first.version
    assert len(list_facts(_owner())) == 1


def test_fact_without_source_excerpt_is_not_stored(store):
    """说得出「依据是哪一段」才收：空摘录不入库。"""
    with pytest.raises(ServiceError) as exc:
        propose_fact(title="结算口径", statement="T+3", scope="P-001",
                     source_kind="upload", source_ref="up-1", source_excerpt="  ",
                     identity=_runner())
    assert exc.value.code == contract.ERROR_INVALID
    assert list_facts(_owner()) == ()


# -- 改版不覆盖历史 ----------------------------------------------------------


def test_revision_keeps_the_old_version_and_needs_confirmation_again(store):
    """改版追加新版本，旧版仍在；新的一版仍是草案。"""
    fact = _propose()
    confirm_fact(fact.fact_id, confirmer="owner", confirmed_at=FIXED_AT,
                 basis="客户确认", identity=_owner())
    revised = revise_fact(fact.fact_id, title="结算口径", statement="结算口径是 T+2。",
                          scope="P-001", source_kind="upload", source_ref="up-2",
                          source_excerpt="本月结算周期 T+2", identity=_runner())
    assert revised.version == 2
    assert revised.state == "draft"
    assert revised.referenceable is False


# -- 引用留痕 ----------------------------------------------------------------


def test_reference_records_who_where_which_version_and_which_conclusion(store):
    """引用记录四样不缺：谁、哪次交付、哪条事实哪一版、支撑哪句结论。"""
    fact = _propose()
    confirm_fact(fact.fact_id, confirmer="owner", confirmed_at=FIXED_AT,
                 basis="客户确认", identity=_owner())
    task = _task(store)
    record = record_reference(fact_id=fact.fact_id, task_id=task.task_id,
                              run_id="run-1", delivery_id="del-1",
                              conclusion_ref="第 3 段：本期结算按 T+3",
                              identity=_runner())
    assert record.fact_version == 1
    assert record.task_id == task.task_id
    assert record.delivery_id == "del-1"
    assert record.conclusion_ref == "第 3 段：本期结算按 T+3"
    assert record.actor == "model"
    items = list_references(fact.fact_id, _owner())
    assert len(items) == 1
    assert items[0].reference_id == record.reference_id


def test_draft_fact_cannot_be_referenced(store):
    """草案不可被引用——交付引用的永远是确认过的事实。"""
    fact = _propose()
    task = _task(store)
    with pytest.raises(ServiceError) as exc:
        record_reference(fact_id=fact.fact_id, task_id=task.task_id, run_id="",
                         delivery_id="", conclusion_ref="结论一句",
                         identity=_runner())
    assert exc.value.code == contract.ERROR_CONFLICT


def test_out_of_scope_reference_is_refused(store):
    """范围外不引用：这条事实不适用于这次交付的范围就拒。"""
    fact = _propose(scope="P-002")
    confirm_fact(fact.fact_id, confirmer="owner", confirmed_at=FIXED_AT,
                 basis="客户确认", identity=_owner())
    task = _task(store, project_id="P-001")
    with pytest.raises(ServiceError) as exc:
        record_reference(fact_id=fact.fact_id, task_id=task.task_id, run_id="",
                         delivery_id="", conclusion_ref="结论一句",
                         identity=_runner())
    assert exc.value.code == contract.ERROR_INVALID
    assert "范围外" in str(exc.value)


def test_reference_is_visible_only_to_those_who_can_see_the_fact(store):
    """能引用的前提是看得见：看不见的人看不到引用记录。"""
    fact = _propose(identity=_runner())
    confirm_fact(fact.fact_id, confirmer="owner", confirmed_at=FIXED_AT,
                 basis="客户确认", identity=_owner())
    task = _task(store)
    record_reference(fact_id=fact.fact_id, task_id=task.task_id, run_id="",
                     delivery_id="", conclusion_ref="结论一句", identity=_runner())
    assert list_references(fact.fact_id, _owner())
    with pytest.raises(ServiceError) as exc:
        list_references(fact.fact_id, _reader())
    assert exc.value.code == contract.ERROR_FORBIDDEN


def test_fact_list_is_filtered_by_visibility(store):
    """默认最紧：别人建的事实不在我的清单里。"""
    _propose(identity=_runner())
    assert len(list_facts(_owner())) == 1
    assert list_facts(_reader()) == ()


# -- 业务线归集 --------------------------------------------------------------


def test_business_line_needs_real_projects(store, tmp_path):
    """项目必须真实存在：台账里查不到就拒收，不替人猜项目。"""
    from apcore.projects import create_project

    root = tmp_path / "work"
    root.mkdir(parents=True, exist_ok=True)
    create_project(name="销售对账", root=str(root), project_id="P-001",
                   tenant_id="default")
    line = create_business_line(name="对账业务线", project_ids=("P-001",),
                                 identity=_owner())
    assert line.project_ids == ("P-001",)
    with pytest.raises(ServiceError) as exc:
        create_business_line(name="对账业务线", project_ids=("P-999",),
                             identity=_owner())
    assert exc.value.code == contract.ERROR_INVALID


def test_same_business_line_name_adds_projects_instead_of_creating_a_new_line(store, tmp_path):
    """同名即同一条业务线：再提一次就是给它加项目。"""
    from apcore.projects import create_project

    for pid in ("P-001", "P-002"):
        root = tmp_path / pid
        root.mkdir(parents=True, exist_ok=True)
        create_project(name=pid, root=str(root), project_id=pid, tenant_id="default")
    first = create_business_line(name="对账业务线", project_ids=("P-001",), identity=_owner())
    second = create_business_line(name="对账业务线", project_ids=("P-002",), identity=_owner())
    assert second.business_line_id == first.business_line_id
    assert set(second.project_ids) == {"P-001", "P-002"}
    assert len(list_business_lines(_owner())) == 1


def test_business_lines_do_not_cross(store, tmp_path):
    """业务线之间不自动互见：别的业务线的交付引不到这条事实。"""
    from apcore.projects import create_project

    for pid, name in (("P-001", "销售对账"), ("P-002", "客服工单")):
        root = tmp_path / pid
        root.mkdir(parents=True, exist_ok=True)
        create_project(name=name, root=str(root), project_id=pid, tenant_id="default")
    line = create_business_line(name="对账业务线", project_ids=("P-001",),
                                 identity=_owner())
    fact = _propose(business_line_id=line.business_line_id)
    confirm_fact(fact.fact_id, confirmer="owner", confirmed_at=FIXED_AT,
                 basis="客户确认", identity=_owner())
    other = _task(store, project_id="P-002")
    with pytest.raises(ServiceError) as exc:
        record_reference(fact_id=fact.fact_id, task_id=other.task_id, run_id="",
                         delivery_id="", conclusion_ref="结论一句",
                         identity=_runner())
    assert exc.value.code == contract.ERROR_INVALID
    assert "业务线" in str(exc.value)


# -- 检索 --------------------------------------------------------------------


def test_search_returns_hits_with_source(store):
    """检索结果带来源：说得出依据在哪儿。"""
    fact = _propose()
    confirm_fact(fact.fact_id, confirmer="owner", confirmed_at=FIXED_AT,
                 basis="客户确认", identity=_owner())
    result = search_context(keyword="结算", identity=_owner())
    assert result.hits
    hit = result.hits[0]
    assert hit.kind == "fact"
    assert hit.source
    assert "T+3" in hit.source


def test_search_says_so_when_nothing_matches(store):
    """查不到就如实说查不到：不编内容、不拿别的东西凑数。"""
    result = search_context(keyword="不存在的口径", identity=_owner())
    assert result.hits == ()
    assert "没查到" in result.note


def test_search_by_business_line_only_returns_that_line(store, tmp_path):
    """给了业务线就只查那条业务线下的东西。"""
    from apcore.projects import create_project

    for pid in ("P-001", "P-002"):
        root = tmp_path / pid
        root.mkdir(parents=True, exist_ok=True)
        create_project(name=pid, root=str(root), project_id=pid, tenant_id="default")
    line = create_business_line(name="对账业务线", project_ids=("P-001",),
                                 identity=_owner())
    _propose(business_line_id=line.business_line_id, statement="T+3 口径")
    _propose(scope="P-002", statement="退款单不计入销售额")
    result = search_context(business_line_id=line.business_line_id,
                            keyword="口径", identity=_owner())
    assert len(result.hits) == 1
    assert result.hits[0].business_line_id == line.business_line_id


# -- 缺口清单：本轮只留判据 --------------------------------------------------


def test_gap_criteria_are_recorded_but_no_gap_list_is_produced(store):
    """本轮只留判据与入口位置：不出缺口清单、不自动推送。"""
    assert GAP_CRITERIA
    assert any("材料" in item for item in GAP_CRITERIA)
    result = search_context(identity=_owner())
    assert not hasattr(result, "gaps")
