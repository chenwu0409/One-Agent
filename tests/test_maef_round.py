"""一条轮次的完整回归：发起 → 批准 → 计划 → 执行 → 查状态。

这一组守的是**工作闭环**（不是单个函数）：

1. **绑定**：原话、补齐、任务卡、验收条目都落到这一轮；
2. **冻结后核对**：核验读的是 MAEF 写出来的文件；
3. **幂等**：同一份材料再提一次 → 不新建轮次、不发第二次；
4. **一轮只有一次尝试**：`run` 发过就不许再发；
5. **续跑走原轮次**：不新建轮次、不换编号；
6. **五种状态**：`not_sent` / `accepted` / `running` / `done` / `unknown`，
   读不到就是"未知"，不许用换编号的方式掩盖；
7. **授权**：超范围本地拒（一个字节都不发出去）；额度用尽即拒；
   没给预授权 ≠ 当场批准。

跑的是**离线假 MAEF 替身**：不装 MAEF、不花钱、不跑真实模型。
替身按真实 MAEF 的口径校验（轮次配置、任务卡绑定），不比真身宽松。
"""
from __future__ import annotations

import pytest

import maefenv
from apcore.adapters.maef import FakeMaef
from apcore.adapters.maef import guard as guard_mod
from apcore.adapters.maef import handles as handle_mod
from apcore.adapters.maef.portal import MaefPortal, MaefSubmitRequest
from apcore.adapters.maef.roundinputs import RoundInputError

REQUEST = "把登录页的按钮颜色改成品牌色，并补一条回归测试。"

GAPS = [
    {
        "kind": "文件路径",
        "missing": "登录页在哪个文件",
        "filled": "src/app.py",
        "basis": "项目目录结构",
    }
]


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """隔离环境：临时数据目录 + 离线替身（不碰主人真实的 .agent/）。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AP_MAEF_OFFLINE", "1")
    from apcore.settings import get_settings

    get_settings.cache_clear()
    maefenv.reset_fake_state()
    try:
        yield tmp_path
    finally:
        get_settings.cache_clear()
        maefenv.reset_fake_state()


def _portal(env) -> MaefPortal:
    """一个门面（离线替身）。"""
    return MaefPortal.for_tenant(offline=True)


def _submit(env, portal=None, **extra):
    """发起一次（带齐这一轮的宿主输入）。"""
    portal = portal or _portal(env)
    body = maefenv.submit_body(env, REQUEST, GAPS, **extra)
    return portal, portal.submit(MaefSubmitRequest(**body))


# -- 完整闭环 ---------------------------------------------------------------


def test_a_round_goes_through_all_five_steps(env):
    """发起 → 批准 → 计划 → 执行 → 查状态：一轮走完。"""
    portal, submitted = _submit(env)
    assert submitted.outcome == "ok", submitted
    assert submitted.verified, submitted.problems
    key = submitted.round_key
    assert key

    words = maefenv.owner_words(env)
    approved = portal.approval(
        key,
        owner_words_file=words,
        answer_source="主人 2026-11-27 的当场批准",
    )
    assert approved.outcome == "ok", approved

    planned = portal.plan(key)
    assert planned.outcome == "ok", planned

    ran = portal.run(key)
    assert ran.outcome == "ok", ran
    assert ran.state == handle_mod.STATE_DONE

    status = portal.status(key)
    assert status.outcome == "ok", status
    assert status.state == handle_mod.STATE_DONE


def test_the_round_records_what_it_was_bound_to(env):
    """这一轮记着：任务卡、验收条目、原话文件、冻结的轮次配置、授权来源。"""
    portal, submitted = _submit(env)
    handle = portal.handles.get(submitted.round_key)
    assert handle is not None
    assert handle.task_ref == maefenv.TASK_ID
    assert handle.acceptance_ac_ids == list(maefenv.ACCEPTANCE)
    assert handle.request_path.endswith("owner-request.md")
    assert handle.spec_path.endswith("round-spec.json")
    assert handle.run_id.startswith("oneagent-")
    assert handle.package_digest
    assert handle.materials_digest


def test_gaps_are_reported_after_the_round(env):
    """呈报缺口：每条补齐都带缺什么/补什么/依据什么。"""
    portal, submitted = _submit(env)
    items = portal.gaps()
    assert items
    assert items[0].round_key == submitted.round_key
    assert items[0].filled == "src/app.py"
    assert items[0].basis == "项目目录结构"


def test_pending_until_there_is_a_conclusion(env):
    """没有结论就算待决（读不到不是"没问题"）。"""
    portal, submitted = _submit(env)
    pending = portal.pending()
    assert [p.round_key for p in pending] == [submitted.round_key]
    assert pending[0].reason


# -- 幂等 -------------------------------------------------------------------


def test_the_same_materials_do_not_start_a_second_round(env):
    """同一份材料再提一次 → 不新建轮次、不发第二次。"""
    portal, first = _submit(env)
    calls_before = len(portal.client.calls)

    body = maefenv.submit_body(env, REQUEST, GAPS)
    second = portal.submit(MaefSubmitRequest(**body))
    assert second.outcome == "ok"
    assert second.round_key == first.round_key
    assert second.run_id == first.run_id
    assert second.authorization.get("reused") is True
    assert len(portal.client.calls) == calls_before, "同一份材料又发了一次"


def test_changed_materials_are_another_round(env):
    """材料变了就是另一轮（轮次键跟着材料摘要走）。"""
    portal, first = _submit(env)
    other = maefenv.submit_body(
        env,
        "把登录页的按钮颜色改成品牌色，并补一条回归测试。（改了）",
        GAPS,
    )
    second = portal.submit(MaefSubmitRequest(**other))
    assert second.round_key != first.round_key
    assert len(portal.rounds()) == 2


# -- 一轮只有一次尝试 -------------------------------------------------------


def test_running_twice_is_refused(env):
    """`run` 发过就不许再发：失败也是合法结果，如实呈报，不重发。"""
    portal, submitted = _submit(env)
    key = submitted.round_key
    words = maefenv.owner_words(env)
    portal.approval(key, owner_words_file=words, answer_source="主人的当场批准")

    first = portal.run(key)
    assert first.outcome == "ok", first
    second = portal.run(key)
    assert second.outcome == "refused"
    assert "不重发" in second.reason


def test_resume_goes_to_the_same_round(env):
    """续跑走**原轮次**：不新建轮次、不换编号。"""
    portal, submitted = _submit(env)
    key = submitted.round_key
    words = maefenv.owner_words(env)
    portal.approval(key, owner_words_file=words, answer_source="主人的当场批准")
    portal.run(key)

    resumed = portal.resume(key, note="先把颜色改了，测试后补")
    assert resumed.outcome == "ok", resumed
    assert resumed.round_key == key
    assert resumed.run_id == submitted.run_id
    assert len(portal.rounds()) == 1


def test_resume_without_the_owner_words_is_refused(env):
    """续跑必须带主人的话：不带就本地拒，不发请求。"""
    portal, submitted = _submit(env)
    key = submitted.round_key
    words = maefenv.owner_words(env)
    portal.approval(key, owner_words_file=words, answer_source="主人的当场批准")

    before = len(portal.client.calls)
    result = portal.resume(key, note="   ")
    assert result.outcome == "refused"
    assert "主人的话" in result.reason
    assert len(portal.client.calls) == before, "没带主人的话竟然发出去了"


# -- 五种状态 ---------------------------------------------------------------


def test_state_after_submit_is_accepted(env):
    """材料冻结了 = 已接收（不是"完成"）。"""
    portal, submitted = _submit(env)
    handle = portal.handles.get(submitted.round_key)
    assert handle.state == handle_mod.STATE_ACCEPTED
    assert handle.last_status == "submitted"


def test_state_after_a_local_refusal_is_not_sent(env):
    """本地就拒 → 这一轮根本没发出去（状态是"未发出"）。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.report"],
        expires_at="2099-01-01",
        source="主人原话",
        max_calls=3,
    )
    portal = _portal(env)
    body = maefenv.submit_body(env, REQUEST, GAPS, preauth_id=item.id)
    result = portal.submit(MaefSubmitRequest(**body))
    assert result.outcome == "refused"
    handle = portal.handles.get(result.round_key)
    assert handle.state == handle_mod.STATE_NOT_SENT


def test_state_is_unknown_when_the_round_cannot_be_read(env):
    """读不到这一轮 → "结果未知"，保留现场，不新建轮次、不换编号。"""
    portal, submitted = _submit(env)
    key = submitted.round_key

    class _Blind:
        """看不见这一轮的替身（模拟读不到）。"""

        def status(self, *, run_id, run_dir=None):
            from apcore.adapters.maef.client import (
                EXIT_REFUSED,
                OUTCOME_REFUSED,
                MaefResult,
            )

            return MaefResult(
                outcome=OUTCOME_REFUSED,
                exit_code=EXIT_REFUSED,
                data={"ok": False, "reason": "读不到"},
                called=True,
            )

    portal.client = _Blind()
    result = portal.status(key)
    assert result.outcome == "refused"
    assert result.state == handle_mod.STATE_UNKNOWN
    assert result.detail.get("reconciled") is False
    # 轮次号没换，台账里仍然只有这一轮
    assert len(portal.rounds()) == 1
    assert portal.rounds()[0].round_key == key


def test_state_moves_to_running_while_the_round_is_still_going(env):
    """发出去了还没出结论 → "执行中"。"""
    portal, submitted = _submit(env)
    status = portal.status(submitted.round_key)
    assert status.outcome == "ok", status
    assert status.state == handle_mod.STATE_RUNNING


# -- 授权 -------------------------------------------------------------------


def test_out_of_scope_preauth_is_refused_without_calling_maef(env):
    """超范围 → 本地拒，一个字节都不发出去。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.report"],
        expires_at="2099-01-01",
        source="主人原话",
        max_calls=3,
    )
    portal = _portal(env)
    body = maefenv.submit_body(env, REQUEST, GAPS, preauth_id=item.id)
    result = portal.submit(MaefSubmitRequest(**body))
    assert result.outcome == "refused"
    assert "范围" in result.reason
    assert portal.client.calls == [], "超范围时请求发出去了"


def test_a_preauth_covers_the_action_and_is_settled(env):
    """凭预授权发起：用掉一次就记一次。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"],
        expires_at="2099-01-01",
        source="主人原话",
        max_calls=2,
    )
    portal, submitted = _submit(env, preauth_id=item.id)
    assert submitted.outcome == "ok", submitted
    assert submitted.authorization["kind"] == guard_mod.AUTH_PREAUTH
    assert submitted.authorization["preauth_id"] == item.id
    record = preauth.get(item.id)
    assert record.calls_used == 1


def test_two_preauths_do_not_interfere_with_each_other(env):
    """两份授权各管各的：结算其中一份，**不能碰另一份的额度**。

    这条守的是浏览器实测里真的踩到的一个错：预留号原来只在
    "一份授权内部"递增（两份都是 `RS-0001`），而结算是拿号在整本台账里找，
    于是结算落到了另一份授权头上——那一份的额度永远占着不放，
    表现为"额度凭空少了一次"。
    """
    from apcore import preauth

    submitter = preauth.register(
        scope=["maef.submit"],
        expires_at="2099-01-01",
        source="主人原话",
        max_calls=3,
    )
    approver = preauth.register(
        scope=["maef.approval", "maef.plan", "maef.run"],
        expires_at="2099-01-01",
        source="主人原话",
        max_calls=3,
    )

    portal, submitted = _submit(env, preauth_id=submitter.id)
    assert submitted.outcome == "ok", submitted
    assert preauth.get(submitter.id).calls_used == 1
    assert preauth.get(submitter.id).calls_reserved == 0
    # 另一份授权**一点没动**
    assert preauth.get(approver.id).calls_used == 0
    assert preauth.get(approver.id).calls_reserved == 0

    words = maefenv.owner_words(env)
    approved = portal.approval(
        submitted.round_key,
        owner_words_file=words,
        answer_source="主人 2026-11-27 的当场批准",
        preauth_id=approver.id,
    )
    assert approved.outcome == "ok", approved
    # 结算落在**自己那一份**上：发起那份仍然干净，批准那份记了一次
    assert preauth.get(submitter.id).calls_used == 1
    assert preauth.get(submitter.id).calls_reserved == 0
    assert preauth.get(approver.id).calls_used == 1
    assert preauth.get(approver.id).calls_reserved == 0


def test_budget_exhaustion_is_refused(env):
    """额度用尽 → 拒（不是"再挤一次"）。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"],
        expires_at="2099-01-01",
        source="主人原话",
        max_calls=1,
    )
    portal = _portal(env)
    body = maefenv.submit_body(env, REQUEST, GAPS, preauth_id=item.id)
    first = portal.submit(MaefSubmitRequest(**body))
    assert first.outcome == "ok", first

    other = maefenv.submit_body(
        env, REQUEST + "（另一件事）", GAPS, preauth_id=item.id
    )
    second = portal.submit(MaefSubmitRequest(**other))
    assert second.outcome == "refused"
    assert "次数" in second.reason


def test_no_preauth_means_no_preauth_credential(env):
    """没给预授权 ≠ 当场批准：这时标成"没有预授权凭据"。"""
    portal, submitted = _submit(env)
    assert submitted.authorization["kind"] == guard_mod.AUTH_NONE


def test_owner_approval_covers_the_action(env):
    """当场批准：范围必须覆盖这个动作。"""
    portal = _portal(env)
    body = maefenv.submit_body(env, REQUEST, GAPS)
    body["owner_approval"] = {
        "words": "这轮就按我说的做。",
        "source": "主人 2026-11-27 当场说",
        "scope": ["maef.submit"],
        "decided_at": "2026-11-27T10:00:00+08:00",
    }
    result = portal.submit(MaefSubmitRequest(**body))
    assert result.outcome == "ok", result
    assert result.authorization["kind"] == guard_mod.AUTH_OWNER


def test_owner_approval_out_of_scope_is_refused(env):
    """当场批准的范围不覆盖这个动作 → 本地拒。"""
    portal = _portal(env)
    body = maefenv.submit_body(env, REQUEST, GAPS)
    body["owner_approval"] = {
        "words": "这轮就按我说的做。",
        "source": "主人 2026-11-27 当场说",
        "scope": ["maef.report"],
        "decided_at": "2026-11-27T10:00:00+08:00",
    }
    result = portal.submit(MaefSubmitRequest(**body))
    assert result.outcome == "refused"
    assert "范围" in result.reason
    assert portal.client.calls == []


# -- 缺输入就如实报缺 -------------------------------------------------------


def test_missing_round_inputs_are_reported_not_guessed(env):
    """宿主输入不齐 → 如实报缺哪几项，不拿占位值凑。"""
    portal = _portal(env)
    with pytest.raises(RoundInputError) as exc:
        portal.submit(MaefSubmitRequest(request_text=REQUEST))
    text = str(exc.value)
    assert "profile" in text
    assert "project_dir" in text
    assert "task_ref" in text
    assert portal.client.calls == [], "输入不齐时竟然发出去了"


def test_a_task_card_that_is_not_in_the_ledger_is_refused(env):
    """任务卡不在账本里 → 准备阶段就拒，不冻结材料。"""
    from apcore.adapters.maef import taskbinding

    project = maefenv.make_project(env)
    binding, problem, _ = taskbinding.read_task_binding(project, "NOT-A-CARD")
    assert binding is None
    assert problem == "task_card_missing"

    portal = _portal(env)
    body = maefenv.submit_body(env, REQUEST, GAPS)
    body["task_ref"] = "NOT-A-CARD"
    result = portal.submit(MaefSubmitRequest(**body))
    assert result.outcome != "ok"
    assert result.problems


# -- 出口一致性 -------------------------------------------------------------


def test_all_exits_carry_the_same_authorization(env):
    """所有出口都传同一份授权（`preauth_id`）：没有它就没有预授权凭据。"""
    from apcore import preauth
    from apcore.api import app
    from apcore.sdk.client import ApcoreClient, LocalClient
    from starlette.testclient import TestClient

    item = preauth.register(
        scope=["maef.submit", "maef.approval", "maef.plan", "maef.run", "maef.resume"],
        expires_at="2099-01-01",
        source="主人原话",
        max_calls=10,
    )
    body = maefenv.submit_body(env, REQUEST, GAPS, preauth_id=item.id)

    # HTTP
    with TestClient(app) as tc:
        resp = tc.post("/v1/maef/submit", json=body)
        assert resp.status_code == 200, resp.text
        http_body = resp.json()
        assert http_body["authorization"]["preauth_id"] == item.id

        key = http_body["round_key"]
        words = maefenv.owner_words(env)
        approved = tc.post(
            f"/v1/maef/rounds/{key}/approval",
            json={
                "owner_words_file": str(words),
                "answer_source": "主人的当场批准",
                "preauth_id": item.id,
            },
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["authorization"]["preauth_id"] == item.id

    # SDK（进程内）：轮次输入只给宿主输入那部分，其余按参数给
    inputs = maefenv.round_inputs(env)
    local = LocalClient()
    submitted = local.maef_submit(
        REQUEST, gaps=GAPS, round_inputs=inputs, preauth_id=item.id
    )
    assert submitted.authorization["preauth_id"] == item.id

    # SDK（走网络）
    with TestClient(app) as tc:
        client = ApcoreClient(client=tc)
        net = client.maef_submit(
            REQUEST, gaps=GAPS, round_inputs=inputs, preauth_id=item.id
        )
        assert net.authorization["preauth_id"] == item.id
