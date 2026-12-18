"""付费搜索源的回归集。

口径（所有者 2026-12-18 拍板「付费搜索源接」）：

1. **配了 API key 才用**——没配 key 的源**不计入尝试**
   （不算失败、不进回执的"试过的来源"里）。
2. **免费源是主力，付费源排在后面**作补充。
3. **付费源照样吃冷却期**，而且配额用尽／服务商报错要歇 **15 分钟**
   （限流等它自己的 `Retry-After`，没给就 60 秒）。
4. **付费源只读**：只回标题／链接／摘要。
"""
from __future__ import annotations

import json
import urllib.error

import pytest

from apcore import search as search_mod
from apcore import search_paid


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    """清掉环境里可能存在的 key 与冷却记录（不让本机配置影响读数）。"""
    for env_key in ("EXA_API_KEY", "TAVILY_API_KEY", "FIRECRAWL_API_KEY",
                    "PARALLEL_API_KEY", "TINYFISH_API_KEY"):
        monkeypatch.delenv(env_key, raising=False)
    from apcore.settings import get_settings

    get_settings.cache_clear()
    search_mod.clear_cooldowns()
    yield
    search_mod.clear_cooldowns()
    get_settings.cache_clear()


def _http_error(code: int, headers=None) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "https://example.invalid", code, "boom", headers, None
    )


# ---------------------------------------------------------------------------
# 1. 配了 key 才用
# ---------------------------------------------------------------------------


def test_without_a_key_no_paid_source_counts_as_an_attempt(monkeypatch):
    """没配 key → 一个付费源都不进顺序表（回执里也不会提到它们）。"""
    labels = [label for label, _ in search_mod.source_order("广马")]
    assert not any(search_paid.is_paid(label) for label in labels)

    # 更严格的一层：连"没配 key 的源被试了一下"都不许发生。
    calls: list[str] = []

    def _fake_providers():
        class _P:
            label = "Exa"
            env_key = "EXA_API_KEY"

            def api_key(self):
                calls.append("查 key")
                return ""

        return [_P()]

    monkeypatch.setattr(search_paid, "configured_providers", _fake_providers)
    outcome = search_mod.search("广马")
    assert calls == [], "没配 key 的源连 key 都不该去查"


def test_a_configured_source_joins_after_the_free_ones(monkeypatch):
    """配了 key → 付费源排在免费源之后（免费源仍是主力）。"""
    monkeypatch.setenv("EXA_API_KEY", "exa-key")
    labels = [label for label, _ in search_mod.source_order("广马")]
    assert "Exa" in labels
    assert labels.index("Exa") > labels.index("维基百科检索")


def test_the_paid_source_is_actually_called_when_configured(monkeypatch):
    """配了 key 且免费源全都不行 → 付费源真的上场（这一条不许是空架子）。"""
    monkeypatch.setenv("EXA_API_KEY", "exa-key")
    seen: dict[str, object] = {}

    def _fake_send(query: str, limit: int, key: str) -> bytes:
        seen["query"] = query
        seen["limit"] = limit
        seen["key"] = key
        return json.dumps(
            {
                "results": [
                    {
                        "title": "广马官网",
                        "url": "https://example.invalid/gm",
                        "highlights": ["定档 12 月 20 日"],
                    }
                ]
            }
        ).encode("utf-8")

    monkeypatch.setattr(search_paid, "PROVIDERS", (search_paid.PROVIDERS[1],))
    for provider in search_paid.PROVIDERS:
        if provider.label == "Exa":
            object.__setattr__(provider, "send", _fake_send)

    monkeypatch.setattr(
        search_mod,
        "source_order",
        lambda query: (("必应 RSS", lambda q, l: []),) + search_mod.paid_sources(),
    )
    outcome = search_mod.search("2026 广马", max_results=3)
    assert outcome.source == "Exa", outcome.attempts
    assert outcome.hits[0].title == "广马官网"
    assert outcome.hits[0].snippet == "定档 12 月 20 日"
    assert seen["key"] == "exa-key"
    assert seen["limit"] == 3


# ---------------------------------------------------------------------------
# 2. 付费源的冷却分档
# ---------------------------------------------------------------------------


def test_a_rate_limited_paid_source_waits_for_retry_after():
    """限流 → 等它自己给的 Retry-After（没给就 60 秒）。"""
    class _Headers(dict):
        def get(self, key, default=None):  # noqa: ANN001,ANN201
            return dict.get(self, key, default)

    error = _http_error(429, _Headers({"Retry-After": "120"}))
    assert search_paid.cooldown_seconds_for(error) == 120

    plain = _http_error(429)
    assert search_paid.cooldown_seconds_for(plain) == 60


def test_a_quota_or_provider_error_waits_fifteen_minutes():
    """配额用尽（402）／服务商报错（5xx）→ 歇 15 分钟（别再白花钱）。"""
    assert search_paid.cooldown_seconds_for(_http_error(402)) == 15 * 60
    assert search_paid.cooldown_seconds_for(_http_error(500)) == 15 * 60
    assert search_paid.cooldown_seconds_for(RuntimeError("boom")) == 15 * 60


def test_a_paid_source_failure_puts_it_in_cooldown(monkeypatch):
    """付费源失败 → 进冷却；下一轮直接跳过（不重复花钱）。"""
    monkeypatch.setenv("EXA_API_KEY", "exa-key")
    calls: list[str] = []

    def _boom(query: str, limit: int) -> list[search_mod.Hit]:
        calls.append("Exa")
        raise _http_error(500)

    monkeypatch.setattr(
        search_mod,
        "source_order",
        lambda query: (("Exa", _boom),),
    )
    first = search_mod.search("广马")
    assert not first.hits
    assert search_mod.cooldown_remaining("Exa") > 60, "付费源报错该歇更久"
    detail = first.attempts[0].detail or ""
    assert "秒" in detail

    calls.clear()
    second = search_mod.search("广马")
    assert calls == [], "冷却中的付费源不该再被调一次（别再白花钱）"
    skipped = [a for a in second.attempts if a.source == "Exa"]
    assert skipped and "冷却" in (skipped[0].detail or "")


# ---------------------------------------------------------------------------
# 3. 各家回包的解析
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "label,payload,expect_title,expect_url,expect_snippet",
    [
        (
            "Exa",
            {"results": [{"title": "T", "url": "https://e.invalid/1", "highlights": ["H"]}]},
            "T",
            "https://e.invalid/1",
            "H",
        ),
        (
            "Tavily",
            {"results": [{"title": "T", "url": "https://e.invalid/2", "content": "C"}]},
            "T",
            "https://e.invalid/2",
            "C",
        ),
        (
            "Firecrawl",
            {"data": {"web": [{"title": "T", "url": "https://e.invalid/3", "description": "D"}]}},
            "T",
            "https://e.invalid/3",
            "D",
        ),
        (
            "Parallel",
            {"results": [{"title": "T", "url": "https://e.invalid/4", "excerpts": ["E"]}]},
            "T",
            "https://e.invalid/4",
            "E",
        ),
        (
            "TinyFish",
            {"results": [{"title": "T", "url": "https://e.invalid/5", "snippet": "S"}]},
            "T",
            "https://e.invalid/5",
            "S",
        ),
    ],
)
def test_each_provider_parses_its_own_response_shape(
    label, payload, expect_title, expect_url, expect_snippet
):
    """五家的回包形状各不相同，各读各的（别混）。"""
    provider = next(p for p in search_paid.PROVIDERS if p.label == label)
    items = provider.parse(json.dumps(payload).encode("utf-8"))
    assert items, f"{label} 没能读出结果"
    first = items[0]
    assert first["title"] == expect_title
    assert first["url"] == expect_url
    assert expect_snippet in first["snippet"]


def test_a_response_that_is_not_json_is_refused_not_guessed():
    """回包不是 JSON → 如实说（不装作有结果）。"""
    provider = next(p for p in search_paid.PROVIDERS if p.label == "Exa")
    with pytest.raises(ValueError):
        provider.parse(b"<html>not json</html>")


def test_a_response_with_the_wrong_shape_is_refused():
    """回包是 JSON 但形状不对 → 如实说（不猜）。"""
    provider = next(p for p in search_paid.PROVIDERS if p.label == "Tavily")
    with pytest.raises(ValueError):
        provider.parse(json.dumps({"unexpected": True}).encode("utf-8"))
