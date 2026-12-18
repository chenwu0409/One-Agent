"""免 key 公共免费额度搜索源的回归集。

口径（所有者 2026-12-18 拍板「默认用如 OpenCode 一样的免费源」）：

1. **免 key 也要能用**——Exa／Parallel／Tavily／TinyFish 四家不需要主人配 key，
   走厂商的公共免费额度，**不花主人的钱**（照 OpenCode 的做法：
   它的 provider 里只有 Perplexity 声明 `requiresKey: true`）。
2. **主人给某家配了 key，那家就不再走免 key 通道**（走主人自己的额度）。
3. **排位**：免 key 源最前 → 自建免费源 → 配了 key 的付费源最后。
4. **只读**：只回标题／链接／摘要；查询词会发给该服务商。
5. **照 OpenCode 的冷却模型分档**：限流等 `Retry-After`（没给就 60 秒）／
   被挡 15 分钟／5xx 60 秒／其它 30 秒。
6. **MCP 工具失败回 HTTP 200 且 `isError: true`**——必须当失败处理。
"""
from __future__ import annotations

import json
import urllib.error

import pytest

from apcore import search as search_mod
from apcore import search_keyless

_ALL_KEYS = ("EXA_API_KEY", "TAVILY_API_KEY", "FIRECRAWL_API_KEY",
             "PARALLEL_API_KEY", "TINYFISH_API_KEY")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    """清掉环境里可能存在的 key 与冷却记录（不让本机配置影响读数）。"""
    for env_key in _ALL_KEYS:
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
# 1. 免 key 也要能用（不用配任何 key）
# ---------------------------------------------------------------------------


def test_keyless_sources_need_no_key_at_all():
    """不配任何 key，免 key 源照样进搜索顺序表。"""
    labels = [label for label, _ in search_mod.keyless_sources()]
    assert labels == [
        "Exa（公共额度）",
        "Parallel（公共额度）",
        "Tavily（公共额度）",
        "TinyFish（公共额度）",
    ]


def test_keyless_sources_are_in_the_default_order():
    """免 key 源默认就在顺序表里（不用开开关、不用配 key）。"""
    labels = [label for label, _ in search_mod.source_order("广马")]
    for label in ("Exa（公共额度）", "Parallel（公共额度）",
                  "Tavily（公共额度）", "TinyFish（公共额度）"):
        assert label in labels


# ---------------------------------------------------------------------------
# 2. 主人配了 key 的那家，不再走免 key 通道
# ---------------------------------------------------------------------------


def test_a_source_with_owners_key_leaves_the_keyless_list(monkeypatch):
    """主人给 Exa 配了 key → Exa 不再走公共额度（走主人自己的额度）。"""
    monkeypatch.setenv("EXA_API_KEY", "owner's-key")
    labels = [label for label, _ in search_mod.keyless_sources()]
    assert "Exa（公共额度）" not in labels
    assert "Parallel（公共额度）" in labels


def test_a_source_with_owners_key_is_not_tried_keyless(monkeypatch):
    """配了 key 的那家，不会先被免 key 通道试一遍（不白耗公共额度）。"""
    monkeypatch.setenv("EXA_API_KEY", "owner's-key")
    order = search_mod.source_order("广马")
    labels = [label for label, _ in order]
    assert "Exa（公共额度）" not in labels
    # 走的是主人自己的额度（付费源那一档），不是公共额度。
    assert "Exa" in labels


def test_keyless_provider_respects_the_key_from_settings(monkeypatch):
    """key 也可以写在设置里（不是只认环境变量）。"""
    from apcore.settings import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "tavily_api_key", "from-settings", raising=False)
    labels = [label for label, _ in search_mod.keyless_sources()]
    assert "Tavily（公共额度）" not in labels


# ---------------------------------------------------------------------------
# 3. 排位：免 key 源最前 → 自建免费源 → 配了 key 的付费源最后
# ---------------------------------------------------------------------------


def test_keyless_sources_come_before_the_built_in_free_ones():
    """免 key 源排在自建免费源前面。"""
    labels = [label for label, _ in search_mod.source_order("广马")]
    keyless_end = max(
        i for i, label in enumerate(labels) if label.endswith("（公共额度）")
    )
    free_start = min(
        i for i, label in enumerate(labels)
        if label in ("360 搜索", "必应 RSS", "DuckDuckGo Lite", "维基百科检索")
    )
    assert keyless_end < free_start


def test_configured_paid_source_stays_last(monkeypatch):
    """主人配了 key 的付费源仍然排在最后。"""
    monkeypatch.setenv("EXA_API_KEY", "owner's-key")
    labels = [label for label, _ in search_mod.source_order("广马")]
    assert labels[-1] == "Exa"
    assert labels.index("Exa") > labels.index("维基百科检索")


# ---------------------------------------------------------------------------
# 4. 只读：只回标题／链接／摘要
# ---------------------------------------------------------------------------


def test_keyless_hit_only_carries_title_url_snippet():
    """免 key 源的结果只有标题、链接、摘要三样，不带别的东西。"""

    def _fake_send(query: str, limit: int) -> bytes:
        return b""

    def _fake_parse(raw: bytes):
        return [{"title": "标题", "url": "https://example.invalid/a", "snippet": "摘要"}]

    provider = search_keyless.KeylessProvider(
        "测试（公共额度）", "TEST_API_KEY", _fake_send, _fake_parse
    )
    runner = search_mod._keyless_runner(provider)
    hits = runner("查询", 5)
    assert len(hits) == 1
    assert hits[0].title == "标题"
    assert hits[0].url == "https://example.invalid/a"
    assert hits[0].snippet == "摘要"


# ---------------------------------------------------------------------------
# 5. 冷却分档（照 OpenCode 的搜索模型）
# ---------------------------------------------------------------------------


def test_rate_limit_waits_for_the_retry_after_it_gives():
    """限流时等它自己给的 Retry-After。"""
    exc = _http_error(429, headers={"Retry-After": "120"})
    assert search_keyless.cooldown_seconds_for(exc) == 120.0


def test_rate_limit_without_retry_after_waits_one_minute():
    """限流但没给 Retry-After → 60 秒。"""
    assert search_keyless.cooldown_seconds_for(_http_error(429)) == 60.0


def test_blocked_source_waits_fifteen_minutes():
    """被挡住（403）→ 歇 15 分钟。"""
    assert search_keyless.cooldown_seconds_for(_http_error(403)) == 15 * 60


def test_server_error_waits_one_minute():
    """服务端出错（5xx）→ 歇 60 秒。"""
    assert search_keyless.cooldown_seconds_for(_http_error(502)) == 60.0


def test_other_failures_wait_thirty_seconds():
    """其它毛病 → 歇 30 秒。"""
    assert search_keyless.cooldown_seconds_for(ValueError("回包形状不对")) == 30.0


def test_keyless_source_uses_its_own_cooldown_tier(monkeypatch):
    """主流程给免 key 源用的是免 key 那一档冷却（不是自建免费源那一档）。"""
    assert search_mod._cooldown_for(
        "Tavily（公共额度）", _http_error(429, headers={"Retry-After": "300"})
    ) == 300.0
    # 自建免费源不认 Retry-After（照旧 60 秒）
    assert search_mod._cooldown_for("360 搜索", _http_error(429, headers={"Retry-After": "300"})) == 60.0


def test_a_failed_keyless_source_is_recorded_as_an_attempt(monkeypatch):
    """免 key 源失败要算一次尝试（并写明歇多久）。"""
    from apcore import search_keyless as mod

    class _P:
        label = "Exa（公共额度）"
        env_key = "EXA_API_KEY"

        def send(self, query: str, limit: int) -> bytes:
            raise _http_error(429, headers={"Retry-After": "45"})

        def parse(self, raw: bytes):
            return []

    monkeypatch.setattr(mod, "available_providers", lambda: [_P()])
    # 只留这一个源（不联网）：验的是"失败被记成一次尝试"这件事。
    monkeypatch.setattr(
        search_mod, "source_order", lambda query: search_mod.keyless_sources()
    )
    outcome = search_mod.search("广马")
    assert outcome.hits == []
    first = outcome.attempts[0]
    assert first.source == "Exa（公共额度）"
    assert first.ok is False
    assert "45" in (first.detail or "")


# ---------------------------------------------------------------------------
# 6. MCP 工具失败（HTTP 200 且 isError）必须当失败处理
# ---------------------------------------------------------------------------


def test_mcp_is_error_is_treated_as_a_failure():
    """MCP 工具失败回 HTTP 200 但 isError=true —— 当失败，不当结果。"""
    body = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "result": {"isError": True, "content": [{"type": "text", "text": "额度用尽"}]},
    }).encode("utf-8")
    with pytest.raises(Exception) as err:
        search_keyless._mcp_result(body)
    assert "额度用尽" in str(err.value)


def test_mcp_json_rpc_error_is_treated_as_a_failure():
    """JSON-RPC 的 error 字段同样当失败。"""
    body = json.dumps({
        "jsonrpc": "2.0", "id": 1,
        "error": {"code": -32000, "message": "服务端炸了"},
    }).encode("utf-8")
    with pytest.raises(Exception) as err:
        search_keyless._mcp_result(body)
    assert "服务端炸了" in str(err.value)


def test_mcp_sse_payload_is_understood():
    """SSE 形态（`data:` 行）也要读得出结果。"""
    body = (
        b"event: message\n"
        b'data: {"result":{"content":[{"type":"text","text":"Title: T\\nURL: https://example.invalid/a"}]}}\n'
    )
    result = search_keyless._mcp_result(body)
    assert search_keyless._mcp_text(result).startswith("Title:")


def test_mcp_result_rejects_a_body_it_cannot_read():
    """读不出来的回包当失败（换下一个源），不当空结果。"""
    with pytest.raises(Exception):
        search_keyless._mcp_result(b"not json at all")


# ---------------------------------------------------------------------------
# 7. 不支持免 key 的那家不进名单
# ---------------------------------------------------------------------------


def test_firecrawl_and_perplexity_are_not_keyless_sources():
    """Firecrawl 服务端拒绝匿名、Perplexity 强制要 key —— 都不在免 key 名单里。"""
    labels = [p.label for p in search_keyless.PROVIDERS]
    assert not any("Firecrawl" in label for label in labels)
    assert not any("Perplexity" in label for label in labels)


def test_keyless_labels_are_distinguishable_from_paid_ones():
    """免 key 源带"（公共额度）"后缀，跟同名付费源不混淆。"""
    assert search_keyless.is_keyless("Exa（公共额度）")
    assert not search_keyless.is_keyless("Exa")


# ---------------------------------------------------------------------------
# 8. 沙箱白名单不放行的免 key 源，不进名单（不白撞）
# ---------------------------------------------------------------------------


def test_a_source_blocked_by_the_sandbox_does_not_enter_the_list(monkeypatch):
    """白名单不放行它的域名 → 这个免 key 源压根不出现（不每轮白撞一次）。"""
    monkeypatch.setattr(
        search_keyless, "_domain_allowed", lambda url: (False, "不在允许联网取数的名单里")
    )
    assert search_keyless.available_providers() == []


def test_a_source_allowed_by_the_sandbox_stays_in_the_list(monkeypatch):
    """白名单放行 → 照旧在名单里。"""
    monkeypatch.setattr(
        search_keyless, "_domain_allowed", lambda url: (True, "")
    )
    labels = [p.label for p in search_keyless.available_providers()]
    assert "Exa（公共额度）" in labels
