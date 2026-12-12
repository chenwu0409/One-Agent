"""预授权登记的回归（阶段 10）。

这一组用例守的是四条纪律：

1. **身份 ≠ 授权**：登记一份授权要四项齐全（范围/期限/预算/来源），缺一项就拒；
2. **超范围本地拒**：动作超出授权范围时**请求根本不发出去**，如实呈报理由；
3. **到期即失效**：过了期限不认，不自动续期；
4. **撤销立刻生效**：撤销之后马上不认。

另外守一条边界：**核心不认识领域名**——动作名（`maef.submit` 之类）对核心
只是不透明字符串，核心只管"范围匹配 + 期限 + 预算"。
"""
from __future__ import annotations

import os
import threading
from datetime import datetime, timedelta

import pytest

import maefenv


@pytest.fixture()
def preauth_env(tmp_path, monkeypatch):
    """把台账落到临时目录，不碰主人真实的 .agent/。"""
    from apcore.settings import get_settings

    home = tmp_path / "home"
    monkeypatch.setenv("AP_HOME", str(home))
    get_settings.cache_clear()
    yield home
    get_settings.cache_clear()


TOMORROW = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
YESTERDAY = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")


# -- 登记：四项缺一不可 ---------------------------------------------------


def test_register_requires_scope(preauth_env):
    from apcore import preauth

    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.register(
            scope=[], expires_at=TOMORROW, source="主人原话", max_calls=3
        )
    assert "缺范围" in str(exc.value)


def test_register_requires_deadline(preauth_env):
    from apcore import preauth

    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.register(scope=["maef.submit"], expires_at="", source="主人原话", max_calls=3)
    assert "缺期限" in str(exc.value)


def test_register_requires_source(preauth_env):
    from apcore import preauth

    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.register(scope=["maef.submit"], expires_at=TOMORROW, source="", max_calls=3)
    assert "缺来源" in str(exc.value)


def test_register_requires_a_budget(preauth_env):
    """不限预算的授权等于没有预算——不给登记。"""
    from apcore import preauth

    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.register(
            scope=["maef.submit"],
            expires_at=TOMORROW,
            source="主人原话",
            max_calls=0,
            max_cost_cny=0,
        )
    assert "缺预算" in str(exc.value)


def test_register_rejects_an_unreadable_deadline(preauth_env):
    from apcore import preauth

    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.register(
            scope=["maef.submit"],
            expires_at="下周三",
            source="主人原话",
            max_calls=3,
        )
    assert "期限看不懂" in str(exc.value)


def test_registered_content_can_be_read_back(preauth_env):
    """登记的每一项都记得住——事后要能对账。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"],
        expires_at=TOMORROW,
        source="主人原话",
        max_calls=3,
        max_cost_cny=2.5,
        granted_by="主人",
        note="本轮演示",
    )
    assert item.id
    again = preauth.get(item.id)
    assert again is not None
    assert again.scope == ["maef.submit"]
    assert again.expires_at == TOMORROW
    assert again.source == "主人原话"
    assert again.max_calls == 3
    assert again.max_cost_cny == 2.5
    assert again.granted_by == "主人"
    assert again.note == "本轮演示"
    assert again.active is True


def test_the_ledger_survives_a_new_process(preauth_env):
    """台账落盘，跨进程还在。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )
    path = preauth.ledger_path()
    assert path.exists()
    assert path.name == "preauth.json"
    # 重新读一遍（相当于新进程）
    assert preauth.get(item.id) is not None


# -- 范围匹配 -------------------------------------------------------------


def test_scope_matching_rules():
    from apcore import preauth

    assert preauth.scope_matches("*", "anything.at.all")
    assert preauth.scope_matches("maef.*", "maef.submit")
    assert preauth.scope_matches("maef.submit", "maef.submit")
    # 不做前缀猜测："看起来像"不放行
    assert not preauth.scope_matches("maef.submit", "maef.run")
    assert not preauth.scope_matches("maef.submit", "maef.submit.x")
    assert not preauth.scope_matches("maef.submit", "other.submit")
    assert not preauth.scope_matches("", "maef.submit")
    assert not preauth.scope_matches("maef.submit", "")


def test_the_core_does_not_know_domain_names(preauth_env):
    """核心不认识领域名：动作名对核心是不透明字符串。"""
    from apcore import preauth

    item = preauth.register(
        scope=["whatever.you.like"],
        expires_at=TOMORROW,
        source="主人原话",
        max_calls=3,
    )
    decision = preauth.check("whatever.you.like", preauth_id=item.id)
    assert decision.allowed is True
    # 核心源码里没有 MAEF 的专有名词
    import inspect

    source = inspect.getsource(preauth)
    assert "maef" not in source.lower()


# -- 超范围本地拒 ---------------------------------------------------------


def test_an_action_out_of_scope_is_refused(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )
    decision = preauth.check("maef.run", preauth_id=item.id)
    assert decision.allowed is False
    assert "范围" in decision.reason


def test_a_refusal_says_which_item_failed(preauth_env):
    """拒绝的理由要说人话：主人要能一眼看出哪一项不满足。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )
    decision = preauth.check("maef.run", preauth_id=item.id)
    assert item.id in decision.reason
    assert "maef.submit" in decision.reason


def test_no_preauth_means_no_permission(preauth_env):
    from apcore import preauth

    decision = preauth.check("maef.submit")
    assert decision.allowed is False
    assert "预授权" in decision.reason


# -- 到期与撤销 -----------------------------------------------------------


def test_an_expired_preauth_is_refused(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=YESTERDAY, source="主人原话", max_calls=3
    )
    assert item.expired is True
    decision = preauth.check("maef.submit", preauth_id=item.id)
    assert decision.allowed is False
    assert "过期" in decision.reason


def test_revoking_takes_effect_immediately(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )
    assert preauth.check("maef.submit", preauth_id=item.id).allowed is True
    revoked = preauth.revoke(item.id, reason="主人说不用了")
    assert revoked.revoked is True
    assert revoked.revoked_reason == "主人说不用了"
    decision = preauth.check("maef.submit", preauth_id=item.id)
    assert decision.allowed is False
    assert "撤销" in decision.reason


def test_revoking_an_unknown_preauth_is_reported(preauth_env):
    from apcore import preauth

    with pytest.raises(preauth.PreAuthError):
        preauth.revoke("PA-99")


def test_revoked_items_are_hidden_by_default(preauth_env):
    """默认只给还有效的；但失效的也要能查（事后对账）。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )
    preauth.revoke(item.id)
    assert preauth.list_preauths() == []
    assert len(preauth.list_preauths(include_revoked=True)) == 1


# -- 延期（改期）：授权到期时的正经去处 ---------------------------------------


def test_extend_pushes_the_deadline_out_and_keeps_the_usage(preauth_env):
    """延期只往后挪期限；已用次数与额度不清零（不是重新给一份）。"""
    from apcore import preauth

    item = preauth.register(
        scope=["model.*"], expires_at=TOMORROW, source="主人原话", max_calls=10
    )
    preauth.record_use(item.id, calls=3)
    later = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
    extended = preauth.extend(item.id, later, reason="事情还没做完", granted_by="owner")
    assert extended.expires_at == later
    assert extended.calls_used == 3
    assert extended.max_calls == 10
    assert "事情还没做完" in extended.note
    assert preauth.get(item.id).active is True


def test_extend_never_shortens_and_never_resurrects(preauth_env):
    """只准往后；已撤销的不给延——撤销的意思是到此为止。"""
    from apcore import preauth

    item = preauth.register(
        scope=["model.*"], expires_at=TOMORROW, source="主人原话", max_calls=10
    )
    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.extend(item.id, YESTERDAY)
    assert "不是延期" in str(exc.value)

    preauth.revoke(item.id)
    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.extend(item.id, (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d"))
    assert "已撤销" in str(exc.value)


def test_extend_refuses_an_unreadable_deadline(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["model.*"], expires_at=TOMORROW, source="主人原话", max_calls=10
    )
    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.extend(item.id, "下个月吧")
    assert "期限看不懂" in str(exc.value)


# -- 预算 -----------------------------------------------------------------


def test_the_call_budget_runs_out(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=2
    )
    preauth.record_use(item.id, calls=1)
    assert preauth.check("maef.submit", preauth_id=item.id).allowed is True
    preauth.record_use(item.id, calls=1)
    decision = preauth.check("maef.submit", preauth_id=item.id)
    assert decision.allowed is False
    assert "次数" in decision.reason


def test_the_cost_budget_runs_out(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"],
        expires_at=TOMORROW,
        source="主人原话",
        max_cost_cny=1.0,
    )
    decision = preauth.check("maef.submit", preauth_id=item.id, cost_cny=2.0)
    assert decision.allowed is False
    assert "预算" in decision.reason


def test_calls_left_is_reported(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )
    preauth.record_use(item.id, calls=1)
    assert preauth.get(item.id).calls_left == 2


# -- 门面层：超范围时请求根本不发出去 -------------------------------------


def test_the_portal_refuses_out_of_scope_without_calling_maef(preauth_env, monkeypatch):
    """超范围 → 本地拒，请求一个字节都不发。"""
    from apcore.adapters.maef.portal import MaefPortal, MaefSubmitRequest
    from apcore import preauth

    item = preauth.register(
        scope=["maef.report"], expires_at=TOMORROW, source="主人原话", max_calls=3
    )

    called = {"count": 0}
    portal = MaefPortal.for_tenant(offline=True)

    class Spy:
        def __getattr__(self, name):
            def _spy(*args, **kwargs):
                called["count"] += 1
                raise AssertionError("请求不该发出去")

            return _spy

    portal.client = Spy()
    result = portal.submit(
        MaefSubmitRequest(
            request_text="把登录页按钮改成品牌色。",
            preauth_id=item.id,
            **maefenv.round_inputs(preauth_env),
        )
    )
    assert result.outcome == "refused"
    assert "范围" in result.reason
    assert called["count"] == 0, "超范围时请求发出去了一次"


def test_a_preauth_in_scope_is_consumed_once(preauth_env):
    """凭授权发起的，用掉一次就记一次。"""
    from apcore.adapters.maef.portal import MaefPortal, MaefSubmitRequest
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=2
    )
    portal = MaefPortal.for_tenant(offline=True)
    result = portal.submit(
        MaefSubmitRequest(
            request_text="把登录页按钮改成品牌色。",
            preauth_id=item.id,
            **maefenv.round_inputs(preauth_env),
        )
    )
    assert result.outcome == "ok", result
    assert preauth.get(item.id).calls_used == 1


def test_without_a_preauth_the_usual_path_still_works(preauth_env):
    """预授权是可选的一条道：不给就走当场身份授权那道道。"""
    from apcore.adapters.maef.portal import MaefPortal, MaefSubmitRequest

    portal = MaefPortal.for_tenant(offline=True)
    result = portal.submit(
        MaefSubmitRequest(
            request_text="把登录页按钮改成品牌色。",
            **maefenv.round_inputs(preauth_env),
        )
    )
    assert result.outcome == "ok", result


# -- 额度要"预留 → 结算"，不是"事后记账" ----------------------------------


def test_a_reservation_holds_the_quota_before_the_action(preauth_env):
    """动作发出之前，额度就先被占住了。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=1
    )
    reservation = preauth.reserve("maef.submit", preauth_id=item.id)
    assert reservation.id
    assert preauth.get(item.id).calls_reserved == 1
    assert preauth.get(item.id).calls_used == 0
    # 占住了就放不出第二次
    with pytest.raises(preauth.PreAuthError):
        preauth.reserve("maef.submit", preauth_id=item.id)


def test_settling_a_successful_action_spends_the_quota(preauth_env):
    """成功：额度落到"已用"上。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=2
    )
    reservation = preauth.reserve("maef.submit", preauth_id=item.id)
    preauth.settle(reservation.id, outcome=preauth.OUTCOME_SUCCEEDED)
    record = preauth.get(item.id)
    assert record.calls_used == 1
    assert record.calls_reserved == 0
    assert record.calls_left == 1


def test_a_refused_action_does_not_spend_the_quota(preauth_env):
    """本地就拒（请求根本没发出去）：额度还回来。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=1
    )
    reservation = preauth.reserve("maef.submit", preauth_id=item.id)
    preauth.settle(reservation.id, outcome=preauth.OUTCOME_REFUSED)
    record = preauth.get(item.id)
    assert record.calls_used == 0
    assert record.calls_reserved == 0
    assert record.calls_left == 1


def test_an_unknown_result_does_not_give_the_quota_back(preauth_env):
    """结果未知（超时/断线）：额度不还——动作可能已经在外面生效了。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=1
    )
    reservation = preauth.reserve("maef.submit", preauth_id=item.id)
    preauth.settle(reservation.id, outcome=preauth.OUTCOME_TIMEOUT)
    record = preauth.get(item.id)
    assert record.calls_used == 1, "结果未知竟然把额度还回去了"
    assert record.calls_left == 0


def test_settling_twice_does_not_double_spend(preauth_env):
    """同一次预留只结算一次：重复结算不重复扣额度。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=2
    )
    reservation = preauth.reserve("maef.submit", preauth_id=item.id)
    preauth.settle(reservation.id, outcome=preauth.OUTCOME_SUCCEEDED)
    preauth.settle(reservation.id, outcome=preauth.OUTCOME_SUCCEEDED)
    assert preauth.get(item.id).calls_used == 1


def test_concurrent_reservations_release_the_quota_only_once(preauth_env):
    """并发争用一次额度：只放行一次（线程内）。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=1
    )
    granted: list[str] = []
    refused: list[str] = []
    barrier = threading.Barrier(8)

    def _worker() -> None:
        barrier.wait()
        try:
            reservation = preauth.reserve("maef.submit", preauth_id=item.id)
            granted.append(reservation.id)
        except preauth.PreAuthError:
            refused.append("busy")

    threads = [threading.Thread(target=_worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(granted) == 1, f"放行了 {len(granted)} 次，一次额度只能给一个"
    assert len(refused) == 7
    assert preauth.get(item.id).calls_reserved == 1


def test_concurrent_processes_release_the_quota_only_once(preauth_env):
    """并发争用一次额度：只放行一次（跨进程，台账是别的进程写的）。"""
    import subprocess
    import sys
    from pathlib import Path

    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=1
    )
    home = str(preauth_env)
    src_root = str(Path(preauth.__file__).resolve().parents[1])

    script = (
        "import os,sys\n"
        "os.environ['AP_HOME']=sys.argv[1]\n"
        "sys.path.insert(0, sys.argv[2])\n"
        "from apcore import preauth\n"
        "try:\n"
        "    r = preauth.reserve('maef.submit', preauth_id=sys.argv[3])\n"
        "    print('GRANTED')\n"
        "except Exception:\n"
        "    print('REFUSED')\n"
    )
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", script, home, src_root, item.id],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        for _ in range(6)
    ]
    results = []
    for proc in procs:
        out, err = proc.communicate(timeout=60)
        assert "GRANTED" in out or "REFUSED" in out, f"子进程没给出结果：{out} {err}"
        results.append(out.strip().splitlines()[-1])

    granted = results.count("GRANTED")
    assert granted == 1, f"放行了 {granted} 次，一次额度只能给一个"
    assert preauth.get(item.id).calls_reserved == 1


def test_settling_one_preauth_does_not_settle_another(preauth_env):
    """两份授权各有自己的预留号；结算其中一份，**不能碰另一份**。

    这条曾经真的错过：预留号只在**一份授权内部**递增（`RS-0001`），
    而结算时是拿着号在**整本台账**里找——于是两份授权的 `RS-0001` 撞号，
    结算落到了另一份授权头上，那一份的额度永远悬着（占着不放）。
    """
    from apcore import preauth

    first = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=2
    )
    second = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=2
    )
    one = preauth.reserve("maef.submit", preauth_id=first.id)
    two = preauth.reserve("maef.submit", preauth_id=second.id)

    preauth.settle(one.id, outcome=preauth.OUTCOME_SUCCEEDED)

    assert preauth.get(first.id).calls_used == 1
    assert preauth.get(first.id).calls_reserved == 0
    # 第二份**没有被动过**：额度还占着（它自己还没结算）
    assert preauth.get(second.id).calls_used == 0
    assert preauth.get(second.id).calls_reserved == 1

    preauth.settle(two.id, outcome=preauth.OUTCOME_SUCCEEDED)
    assert preauth.get(second.id).calls_used == 1
    assert preauth.get(second.id).calls_reserved == 0


def test_reservation_ids_are_unique_across_preauths(preauth_env):
    """预留号在整个台账里唯一（不只是一份授权内部唯一）。"""
    from apcore import preauth

    first = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=2
    )
    second = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=2
    )
    one = preauth.reserve("maef.submit", preauth_id=first.id)
    two = preauth.reserve("maef.submit", preauth_id=second.id)
    assert one.id != two.id


def test_a_ledger_that_cannot_be_written_does_not_release(preauth_env, monkeypatch):
    """台账写不下去 → 不无记录放行（请求不发出去）。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=1
    )

    def _boom(*_a, **_k):
        raise OSError("磁盘写不下去")

    monkeypatch.setattr(preauth, "_write", _boom)
    with pytest.raises(OSError):
        preauth.reserve("maef.submit", preauth_id=item.id)


def test_revoking_does_not_block_a_reservation_already_granted(preauth_env):
    """撤销拦的是"还没动手的"；已经取得执行权的那一次，如实说明拦不住。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=2
    )
    reservation = preauth.reserve("maef.submit", preauth_id=item.id)
    preauth.revoke(item.id, reason="主人说不用了")
    # 撤销之后新的动作被拒
    with pytest.raises(preauth.PreAuthError):
        preauth.reserve("maef.submit", preauth_id=item.id)
    # 已经预留的那一次仍可结算（它已经动手了）
    settled = preauth.settle(reservation.id, outcome=preauth.OUTCOME_SUCCEEDED)
    assert settled is not None
    assert settled.state == preauth.SETTLED


def test_reserving_against_a_revoked_preauth_is_refused(preauth_env):
    """撤销后新动作本地就拒。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"], expires_at=TOMORROW, source="主人原话", max_calls=2
    )
    preauth.revoke(item.id)
    with pytest.raises(preauth.PreAuthError) as exc:
        preauth.reserve("maef.submit", preauth_id=item.id)
    assert "撤销" in str(exc.value)


# -- 期限：统一带时区 ------------------------------------------------------


def test_a_deadline_with_a_timezone_is_honoured_as_given(preauth_env):
    """带时区的期限按它自己的时区算：还没到就是没过。"""
    from apcore import preauth

    future = (datetime.now().astimezone() + timedelta(hours=2)).isoformat(
        timespec="seconds"
    )
    item = preauth.register(
        scope=["maef.submit"], expires_at=future, source="主人原话", max_calls=1
    )
    assert item.expired is False
    assert preauth.check("maef.submit", preauth_id=item.id).allowed is True


def test_a_deadline_that_has_passed_is_expired(preauth_env):
    """过了那一刻就是过期：`now >= deadline` 即到期。"""
    from apcore import preauth

    past = (datetime.now().astimezone() - timedelta(seconds=1)).isoformat(
        timespec="seconds"
    )
    item = preauth.register(
        scope=["maef.submit"], expires_at=past, source="主人原话", max_calls=1
    )
    assert item.expired is True
    decision = preauth.check("maef.submit", preauth_id=item.id)
    assert decision.allowed is False
    assert "过期" in decision.reason


def test_a_naive_deadline_is_read_in_the_local_timezone(preauth_env):
    """没带时区的期限按本机时区解释（不抛异常）。"""
    from apcore import preauth

    naive = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S")
    item = preauth.register(
        scope=["maef.submit"], expires_at=naive, source="主人原话", max_calls=1
    )
    assert item.expired is False


def test_a_date_only_deadline_covers_the_whole_day(preauth_env):
    """只给日期：到那天最后一秒为止。"""
    from apcore import preauth

    today = datetime.now().strftime("%Y-%m-%d")
    item = preauth.register(
        scope=["maef.submit"], expires_at=today, source="主人原话", max_calls=1
    )
    assert item.expired is False


# -- 费用未知不等于零 ------------------------------------------------------


def test_an_unknown_cost_is_not_treated_as_zero(preauth_env):
    """费用说不准 ≠ 零元：只有金额上限时不放行。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"],
        expires_at=TOMORROW,
        source="主人原话",
        max_cost_cny=1.0,
    )
    decision = preauth.check("maef.submit", preauth_id=item.id, cost_cny=None)
    assert decision.allowed is False
    assert "费用说不准" in decision.reason
    assert decision.cost_known is False


def test_an_unknown_cost_is_allowed_when_the_call_count_covers_it(preauth_env):
    """另有次数上限兜着 → 放行，但这次的费用记成未知。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"],
        expires_at=TOMORROW,
        source="主人原话",
        max_calls=2,
        max_cost_cny=1.0,
    )
    reservation = preauth.reserve("maef.submit", preauth_id=item.id, cost_cny=None)
    assert reservation.cost_cny is None
    preauth.settle(reservation.id, outcome=preauth.OUTCOME_SUCCEEDED)
    record = preauth.get(item.id)
    assert record.cost_unknown_calls == 1, "费用未知被当成零元记了"
    assert record.cost_used_cny == 0.0


def test_the_three_meters_are_counted_separately(preauth_env):
    """次数、金额、token 三种计量分开算，不混着算。"""
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"],
        expires_at=TOMORROW,
        source="主人原话",
        max_calls=5,
        max_cost_cny=10.0,
        max_tokens=1000,
    )
    reservation = preauth.reserve(
        "maef.submit", preauth_id=item.id, cost_cny=1.0, tokens=100
    )
    record = preauth.get(item.id)
    assert record.calls_reserved == 1
    assert record.cost_reserved_cny == 1.0
    assert record.tokens_reserved == 100
    preauth.settle(
        reservation.id,
        outcome=preauth.OUTCOME_SUCCEEDED,
        actual_cost_cny=2.0,
        actual_tokens=200,
    )
    record = preauth.get(item.id)
    assert record.calls_used == 1
    assert record.cost_used_cny == 2.0
    assert record.tokens_used == 200


def test_the_token_budget_runs_out(preauth_env):
    from apcore import preauth

    item = preauth.register(
        scope=["maef.submit"],
        expires_at=TOMORROW,
        source="主人原话",
        max_tokens=100,
    )
    decision = preauth.check("maef.submit", preauth_id=item.id, tokens=200)
    assert decision.allowed is False
    assert "token" in decision.reason


# -- 租户隔离 --------------------------------------------------------------


def test_preauths_are_isolated_per_tenant(preauth_env):
    """A 的授权不该给 B 用。"""
    from apcore import preauth

    a = preauth.register(
        scope=["maef.submit"],
        expires_at=TOMORROW,
        source="主人原话",
        max_calls=1,
        tenant_id="default",
    )
    b = preauth.register(
        scope=["maef.submit"],
        expires_at=TOMORROW,
        source="主人原话",
        max_calls=1,
        tenant_id="other",
    )
    # 台账是分开的：各租户各记各的
    assert preauth.ledger_path("default") != preauth.ledger_path("other")
    assert len(preauth.list_preauths(tenant_id="default")) == 1
    assert len(preauth.list_preauths(tenant_id="other")) == 1
    # 额度各算各的：A 用掉不影响 B
    preauth.reserve("maef.submit", preauth_id=a.id, tenant_id="default")
    assert preauth.get(a.id, tenant_id="default").calls_reserved == 1
    assert preauth.get(b.id, tenant_id="other").calls_reserved == 0


# -- 服务层与出口 ---------------------------------------------------------


def test_service_layer_requires_four_items(preauth_env):
    from apcore import service
    from apcore.contract import PreAuthRequest
    from apcore.tenancy import Identity

    identity = Identity(
        tenant_id="default", principal="tester", scopes=frozenset(service.contract.SCOPES)
    )
    with pytest.raises(service.ServiceError) as exc:
        service.register_preauth(
            PreAuthRequest(scope=[], expires_at="", source=""), identity
        )
    assert "缺范围" in str(exc.value)


def test_service_layer_lists_and_revokes(preauth_env):
    from apcore import service
    from apcore.contract import PreAuthRequest
    from apcore.tenancy import Identity

    identity = Identity(
        tenant_id="default", principal="tester", scopes=frozenset(service.contract.SCOPES)
    )
    item = service.register_preauth(
        PreAuthRequest(
            scope=["maef.submit"],
            expires_at=TOMORROW,
            source="主人原话",
            max_calls=2,
        ),
        identity,
    )
    assert item.active is True
    listed = service.list_preauths(identity)
    assert [x.id for x in listed] == [item.id]
    revoked = service.revoke_preauth(item.id, identity, reason="不用了")
    assert revoked.revoked is True
    assert service.list_preauths(identity) == []
    assert len(service.list_preauths(identity, include_all=True)) == 1


def test_http_interface_exposes_the_ledger(preauth_env):
    from starlette.testclient import TestClient

    from apcore.api import app

    with TestClient(app) as tc:
        created = tc.post(
            "/v1/preauths",
            json={
                "scope": ["maef.submit"],
                "expires_at": TOMORROW,
                "source": "主人原话",
                "max_calls": 2,
            },
        )
        assert created.status_code == 200, created.text
        item = created.json()
        assert item["active"] is True

        listed = tc.get("/v1/preauths").json()["items"]
        assert any(x["id"] == item["id"] for x in listed)

        checked = tc.post(
            "/v1/preauths/check",
            params={"action": "maef.run", "preauth_id": item["id"]},
        )
        assert checked.json()["allowed"] is False

        revoked = tc.post(f"/v1/preauths/{item['id']}/revoke")
        assert revoked.json()["revoked"] is True


def test_sdk_two_implementations_agree(preauth_env):
    from apcore.sdk.client import ApcoreClient, LocalClient

    local = LocalClient()
    item = local.preauth_register(
        scope=["maef.submit"],
        expires_at=TOMORROW,
        source="主人原话",
        max_calls=2,
    )
    assert item.active is True
    assert len(local.preauth_list()) == 1
    assert local.preauth_check("maef.submit", preauth_id=item.id)["allowed"] is True
    assert local.preauth_check("maef.run", preauth_id=item.id)["allowed"] is False
    assert local.preauth_revoke(item.id).revoked is True
    assert local.preauth_list() == []

    # 走网络的实现说的是同一套话
    assert hasattr(ApcoreClient, "preauth_register")
    assert hasattr(ApcoreClient, "preauth_list")
    assert hasattr(ApcoreClient, "preauth_revoke")
    assert hasattr(ApcoreClient, "preauth_check")


def test_the_console_has_a_preauth_panel(preauth_env):
    from apcore.webui import client_js, console_page

    html = console_page()
    js = client_js()
    assert 'id="tab-preauth"' in html and 'id="panel-preauth"' in html
    for method in (
        "preauthList",
        "preauthRegister",
        "preauthRevoke",
        "preauthCheck",
    ):
        assert method in js, f"薄客户端缺方法 {method}"
    assert "fetch(" not in html, "页面自己拼 URL 了"


# -- 边界 -----------------------------------------------------------------


def test_no_new_permission_scope_was_added():
    """不新增权限档：登记沿用 approve，看沿用 read。"""
    from apcore import contract

    assert len(contract.SCOPES) == 8, contract.SCOPES
    assert "manage_preauth" not in contract.SCOPES
    assert "preauth" not in contract.SCOPES


def test_the_core_does_not_import_the_adapter_layer():
    """核心运行时不得 import 适配层——预授权是核心模块，方向不能反。"""
    from apcore.core_boundary import offenders

    assert offenders() == [], offenders()
