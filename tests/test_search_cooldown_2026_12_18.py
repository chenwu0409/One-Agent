"""搜索源的冷却期（照 OpenCode 的搜索模型：刚被拒的源要歇一会儿）。

这一组回归守的是三件事：

1. **刚被拒的源，下一轮不再去撞它**——本机实测搜狗是人机验证页、
   Mojeek 是 403、Brave 是 429，没有冷却期时每轮搜索都白撞一遍；
2. **冷却期长短按失败的样子分档**——限流歇 1 分钟、明显被挡住歇 15 分钟；
3. **没命中不算失败**——源是好的，只是这个查询它没答案，不该被冷却。
"""
from __future__ import annotations

import urllib.error

import pytest

from apcore import search as search_mod


@pytest.fixture(autouse=True)
def _no_cooldown():
    search_mod.clear_cooldowns()
    yield
    search_mod.clear_cooldowns()


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.invalid", code, "boom", None, None)


def test_a_rate_limited_source_is_skipped_in_the_next_search(monkeypatch):
    """限流的源歇 1 分钟，下一轮直接跳过（不再白撞一次）。"""
    calls: list[str] = []

    def _limited(query: str, limit: int):
        calls.append("必应 RSS")
        raise _http_error(429)

    def _works(query: str, limit: int):
        calls.append("360 搜索")
        return [search_mod.Hit(title="广马", url="https://example.invalid/a")]

    monkeypatch.setattr(
        search_mod,
        "source_order",
        lambda query: (("必应 RSS", _limited), ("360 搜索", _works)),
    )

    first = search_mod.search("2026 广马")
    assert first.source == "360 搜索", "限流的源应该换下一个"
    assert calls == ["必应 RSS", "360 搜索"]
    assert search_mod.cooldown_remaining("必应 RSS") > 0, "限流的源该进冷却"

    calls.clear()
    second = search_mod.search("2026 广马")
    # 第二轮：限流的源根本不该被调用。
    assert calls == ["360 搜索"], calls
    skipped = [a for a in second.attempts if a.source == "必应 RSS"]
    assert skipped and "冷却" in (skipped[0].detail or ""), skipped
    assert skipped[0].detail and "秒" in skipped[0].detail, skipped


def test_a_blocked_source_cools_down_longer(monkeypatch):
    """明显被挡住（人机验证／403）歇 15 分钟——比限流久。"""
    monkeypatch.setattr(
        search_mod,
        "source_order",
        lambda query: (("DuckDuckGo Lite", lambda q, l: (_ for _ in ()).throw(
            ValueError("被限流了（返回的是人机验证页）")
        )),),
    )
    outcome = search_mod.search("opencode agent steps limit")
    assert not outcome.hits
    remaining = search_mod.cooldown_remaining("DuckDuckGo Lite")
    assert remaining > 60, f"人机验证应当歇更久（实际 {remaining} 秒）"


def test_a_source_that_simply_found_nothing_is_not_cooled_down(monkeypatch):
    """没命中不算失败——源是好的，不该被冷却。"""
    monkeypatch.setattr(
        search_mod,
        "source_order",
        lambda query: (("维基百科检索", lambda q, l: []),),
    )
    outcome = search_mod.search("查不到的东西")
    assert not outcome.hits
    assert search_mod.cooldown_remaining("维基百科检索") == 0


def test_every_source_cooling_down_is_reported_plainly(monkeypatch):
    """全在冷却 → 立刻说清各源冷却到什么时候（不是干等）。"""
    monkeypatch.setattr(
        search_mod,
        "source_order",
        lambda query: (("必应 RSS", lambda q, l: []), ("360 搜索", lambda q, l: [])),
    )
    search_mod._cool_down("必应 RSS", 60)
    search_mod._cool_down("360 搜索", 60)

    outcome = search_mod.search("广马")
    assert not outcome.hits
    text = search_mod.render(outcome)
    assert "冷却" in text, text
    assert "360 搜索" in text and "必应 RSS" in text, text


def test_the_cooldown_expires_and_the_source_is_used_again(monkeypatch):
    """冷却到期后照常用——冷却不是永久拉黑。"""
    import time

    monkeypatch.setattr(
        search_mod,
        "source_order",
        lambda query: (("必应 RSS", lambda q, l: [search_mod.Hit(title="x", url="u")]),),
    )
    # 冷却已经过期的那个源。
    search_mod._COOLDOWN_UNTIL["必应 RSS"] = time.time() - 1
    assert search_mod.cooldown_remaining("必应 RSS") == 0
    outcome = search_mod.search("广马")
    assert outcome.source == "必应 RSS"
