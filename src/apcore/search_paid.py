"""付费搜索源（可选补充；免费源仍是主力）。

口径（所有者 2026-12-18 拍板「付费搜索源接」）：

1. **配了 API key 才用**——没配 key 的源**不计入尝试**：
   既不算失败、也不进回执的"试过的来源"里（免得模型以为自己查过了）。
   **配了 key 本身就等于主人已经授权花钱**（契约第 26.2 节第 2 款那条
   "付费要人点头"在这里体现为"必须主人自己把 key 配进来"）。
2. **免费源仍然是主力，付费源排在后面作为补充**——免费源全都不行时，
   才轮到付费源上场（免费源失败会进冷却，付费源正好顶上）。
3. **付费源同样吃冷却期**，而且分档比免费源更狠（照 OpenCode 的搜索模型）：
   - 限流（HTTP 429）→ 等它自己给的 `Retry-After`（没给就 60 秒）；
   - **配额用尽／服务商报错** → 等 **15 分钟**（别再白花钱重试）。
4. **只读**：付费源只回标题／链接／摘要，不改任何东西，也不带任何身份信息。

支持的源（每个都要自己的 key）：

| 源 | 需要的 key（环境变量） | 接口 |
|---|---|---|
| Exa | `EXA_API_KEY` | `POST https://api.exa.ai/search` |
| Tavily | `TAVILY_API_KEY` | `POST https://api.tavily.com/search` |
| Firecrawl | `FIRECRAWL_API_KEY` | `POST https://api.firecrawl.dev/v2/search` |
| Parallel | `PARALLEL_API_KEY` | `POST https://api.parallel.ai/v1/search` |
| TinyFish | `TINYFISH_API_KEY` | `GET https://api.search.tinyfish.ai/` |

key 从哪来：环境变量，或项目根目录 `.env`（同名变量）。
**没配就是没配**——不提示、不报错、不试。
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

#: 付费源的请求超时（比免费源宽一点：付费源要多跑一会儿抓正文）。
_TIMEOUT_SECONDS = 30
_MAX_RESPONSE_BYTES = 4_000_000

#: 限流（HTTP 429）默认等多久（服务商没给 Retry-After 时）。
_RATE_LIMIT_SECONDS = 60
#: 配额用尽／服务商报错：等 15 分钟（别再白花钱）。
_QUOTA_OR_ERROR_SECONDS = 15 * 60


@dataclass(frozen=True)
class PaidProvider:
    """一个付费搜索源（怎么要 key、怎么发请求、怎么读回结果）。"""

    label: str
    #: 读 key 的环境变量名。
    env_key: str
    #: 接口地址。
    url: str
    #: 发请求（返回原始字节）。
    send: Callable[[str, int, str], bytes]
    #: 从回包里读出结果条目（标题／链接／摘要）。
    parse: Callable[[bytes], list[dict[str, str]]]

    def api_key(self) -> str:
        """这个源的 key（配了才有）。"""
        value = os.environ.get(self.env_key, "").strip()
        if value:
            return value
        try:
            from .settings import get_settings

            value = str(getattr(get_settings(), f"{self.env_key.lower()}", "") or "").strip()
        except Exception:  # noqa: BLE001 读不到配置就当没配
            return ""
        return value


# ---------------------------------------------------------------------------
# 发请求
# ---------------------------------------------------------------------------


def _domain_allowed(url: str) -> tuple[bool, str]:
    """这个网址在允许联网取数的名单里吗（与 http_fetch 同一把尺子）。"""
    from .tools import _domain_allowed as _check

    return _check(url)


def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str]) -> bytes:
    """发一个 JSON POST 请求。失败抛异常，由上层决定换不换源。"""
    allowed, why = _domain_allowed(url)
    if not allowed:
        raise PermissionError(why)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request_headers = {
        "User-Agent": "apcore-agent/1.0 (+read-only search)",
        "Content-Type": "application/json",
        **headers,
    }
    request = urllib.request.Request(
        url, data=body, headers=request_headers, method="POST"
    )
    with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as resp:
        return resp.read(_MAX_RESPONSE_BYTES)


def _get_json(url: str, headers: dict[str, str]) -> bytes:
    """发一个 GET 请求（带查询串）。失败抛异常。"""
    allowed, why = _domain_allowed(url)
    if not allowed:
        raise PermissionError(why)
    request = urllib.request.Request(
        url, headers={"User-Agent": "apcore-agent/1.0 (+read-only search)", **headers},
        method="GET",
    )
    with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as resp:
        return resp.read(_MAX_RESPONSE_BYTES)


def _json_body(raw: bytes) -> dict[str, Any]:
    """把回包读成 JSON（不是 JSON 就如实说，不装作有结果）。"""
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception as exc:  # noqa: BLE001 返回的不是 JSON 就换下一个源
        raise ValueError(f"返回的不是可解析的 JSON（{type(exc).__name__}）") from exc
    if not isinstance(data, dict):
        raise ValueError("返回的格式不是预期的检索结果")
    return data


# ---------------------------------------------------------------------------
# 各家的请求体与回包解析
# ---------------------------------------------------------------------------


def _exa_send(query: str, limit: int, key: str) -> bytes:
    return _post_json(
        "https://api.exa.ai/search",
        {
            "query": query,
            "numResults": max(1, min(limit, 10)),
            "type": "auto",
            "contents": {"highlights": True},
        },
        {"x-api-key": key},
    )


def _exa_parse(raw: bytes) -> list[dict[str, str]]:
    data = _json_body(raw)
    items = data.get("results")
    if not isinstance(items, list):
        raise ValueError("返回的格式不是预期的检索结果")
    out: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        highlights = item.get("highlights")
        snippet = ""
        if isinstance(highlights, list):
            snippet = " ".join(str(h) for h in highlights if h)
        elif isinstance(item.get("text"), str):
            snippet = str(item.get("text") or "")
        out.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "snippet": snippet[:400],
            }
        )
    return out


def _tavily_send(query: str, limit: int, key: str) -> bytes:
    return _post_json(
        "https://api.tavily.com/search",
        {
            "query": query,
            "max_results": max(1, min(limit, 20)),
            "search_depth": "basic",
        },
        {"Authorization": f"Bearer {key}"},
    )


def _tavily_parse(raw: bytes) -> list[dict[str, str]]:
    data = _json_body(raw)
    items = data.get("results")
    if not isinstance(items, list):
        raise ValueError("返回的格式不是预期的检索结果")
    out: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "snippet": str(item.get("content") or "")[:400],
            }
        )
    return out


def _firecrawl_send(query: str, limit: int, key: str) -> bytes:
    return _post_json(
        "https://api.firecrawl.dev/v2/search",
        {"query": query, "limit": max(1, min(limit, 10)), "sources": ["web"]},
        {"Authorization": f"Bearer {key}"},
    )


def _firecrawl_parse(raw: bytes) -> list[dict[str, str]]:
    data = _json_body(raw)
    payload = data.get("data")
    items = payload.get("web") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise ValueError("返回的格式不是预期的检索结果")
    out: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        snippet = str(item.get("description") or "")
        if not snippet:
            snippet = str(item.get("markdown") or "")
        out.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "snippet": snippet[:400],
            }
        )
    return out


def _parallel_send(query: str, limit: int, key: str) -> bytes:
    return _post_json(
        "https://api.parallel.ai/v1/search",
        {
            "objective": query,
            "search_queries": [query],
            "advanced_settings": {"max_results": max(1, min(limit, 10))},
        },
        {"x-api-key": key},
    )


def _parallel_parse(raw: bytes) -> list[dict[str, str]]:
    data = _json_body(raw)
    items = data.get("results")
    if not isinstance(items, list):
        raise ValueError("返回的格式不是预期的检索结果")
    out: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        excerpts = item.get("excerpts")
        snippet = ""
        if isinstance(excerpts, list):
            snippet = " ".join(str(e) for e in excerpts if e)
        out.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "snippet": snippet[:400],
            }
        )
    return out


def _tinyfish_send(query: str, limit: int, key: str) -> bytes:
    params = urllib.parse.urlencode({"query": query})
    return _get_json(
        f"https://api.search.tinyfish.ai/?{params}",
        {"X-API-Key": key},
    )


def _tinyfish_parse(raw: bytes) -> list[dict[str, str]]:
    data = _json_body(raw)
    items = data.get("results")
    if not isinstance(items, list):
        raise ValueError("返回的格式不是预期的检索结果")
    out: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "snippet": str(item.get("snippet") or "")[:400],
            }
        )
    return out


#: 全部付费源（按"好用程度"排；真用哪个由 key 配没配决定）。
PROVIDERS: tuple[PaidProvider, ...] = (
    PaidProvider("Tavily", "TAVILY_API_KEY", "https://api.tavily.com/search",
                 _tavily_send, _tavily_parse),
    PaidProvider("Exa", "EXA_API_KEY", "https://api.exa.ai/search",
                 _exa_send, _exa_parse),
    PaidProvider("Firecrawl", "FIRECRAWL_API_KEY", "https://api.firecrawl.dev/v2/search",
                 _firecrawl_send, _firecrawl_parse),
    PaidProvider("Parallel", "PARALLEL_API_KEY", "https://api.parallel.ai/v1/search",
                 _parallel_send, _parallel_parse),
    PaidProvider("TinyFish", "TINYFISH_API_KEY", "https://api.search.tinyfish.ai/",
                 _tinyfish_send, _tinyfish_parse),
)

#: 付费源的标签（拿它区分冷却分档）。
PAID_LABELS = frozenset(p.label for p in PROVIDERS)


def configured_providers() -> list[PaidProvider]:
    """配了 key 的那些源（**没配 key 的一个都不算尝试**）。"""
    return [p for p in PROVIDERS if p.api_key()]


def is_paid(label: str) -> bool:
    """这个来源是付费源吗（决定用哪一档冷却）。"""
    return str(label) in PAID_LABELS


def cooldown_seconds_for(exc: Exception) -> float:
    """付费源的失败该歇多久（秒）。

    与免费源的档位**不一样**：
    - 限流（HTTP 429）→ 等它自己给的 `Retry-After`（没给就 60 秒）；
    - **配额用尽／服务商报错**（402／5xx／其它错）→ **15 分钟**
      （别再白花钱重试同一件事）。
    """
    if isinstance(exc, urllib.error.HTTPError):
        code = int(exc.code)
        if code == 429:
            retry_after = ""
            try:
                headers = exc.headers
                if headers is not None:
                    retry_after = str(headers.get("Retry-After") or "").strip()
            except Exception:  # noqa: BLE001 读不到头就按默认值
                retry_after = ""
            try:
                seconds = float(retry_after)
            except (TypeError, ValueError):
                seconds = float(_RATE_LIMIT_SECONDS)
            return max(1.0, min(seconds, float(_QUOTA_OR_ERROR_SECONDS)))
        if code == 402:
            return float(_QUOTA_OR_ERROR_SECONDS)
        if 500 <= code < 600:
            return float(_QUOTA_OR_ERROR_SECONDS)
        if code in (401, 403):
            # key 不对／被挡住：歇久一点，别拿坏 key 反复试。
            return float(_QUOTA_OR_ERROR_SECONDS)
        return float(_RATE_LIMIT_SECONDS)
    if isinstance(exc, PermissionError):
        # 不是源的问题，是我们自己的白名单没放行——不该让源背锅。
        return 0.0
    return float(_QUOTA_OR_ERROR_SECONDS)


__all__ = [
    "PAID_LABELS",
    "PROVIDERS",
    "PaidProvider",
    "configured_providers",
    "cooldown_seconds_for",
    "is_paid",
]
