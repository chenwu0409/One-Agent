"""公共免费额度搜索源（免 key，不花主人的钱）——照 OpenCode 的做法。

**为什么有它（2026-12-18 所有者追问后核实的事实）**：

所有者问：「**OpenCode 的免费源为什么我没配过 Key 也能用呢**」。
查 OpenCode 源码（`packages/core/src/plugin/websearch/`）的结论：
它的 provider 名单里**只有 Perplexity 声明了 `requiresKey: true`**，
其余几家在**没配 key 时照样能用**——走的是厂商提供的**公共免费额度**通道：

| 源 | 免 key 时怎么调 | 本机实测（2026-12-18） |
|---|---|---|
| Exa | `POST https://mcp.exa.ai/mcp`（MCP 工具 `web_search_exa`），不带任何认证 | ✅ 通 |
| Parallel | `POST https://search.parallel.ai/mcp`（MCP 工具 `web_search`），不带任何认证 | ✅ 通 |
| Tavily | `POST https://api.tavily.com/search`，头部 `X-Tavily-Access-Mode: keyless` | ✅ 通（本机偶发 429，按 Retry-After 冷却） |
| TinyFish | `POST https://agent.tinyfish.ai/mcp`（MCP 工具 `search`），头部 `X-TinyFish-Access-Mode: keyless` | ✅ 通 |
| Firecrawl | 服务端明确回「匿名免 key 不可用」 | ❌ 不支持免 key |
| Perplexity | OpenCode 自己标了 `requiresKey: true` | ❌ 必须配 key |

**口径（照 OpenCode 的做法改）**：

1. **免 key 也要能用**——这些源不需要主人配任何 key，**也不花主人的钱**
   （走厂商的公共额度，不是主人的账单）。
2. **主人的 key 优先**：某一家主人自己配了 key，就**不再用它的免 key 通道**
   （走主人自己的额度，见 `search_paid.py`），免得同一家试两遍、白耗公共额度。
3. **排位**：免 key 源在最前（主人点名要"默认用 OpenCode 一样的免费源"，
   且实测质量高于自建源——广马那条查询，免 key 源给的是市政府门户与赛事官网，
   自建源给的是本地宝与微博），自建免费源次之，主人配了 key 的付费源最后。
4. **只读**：只回标题／链接／摘要。**查询词会发给该服务商**——与自建免费源一样，
   不带任何身份信息。
5. **照 OpenCode 的冷却模型**：限流（429）→ 等它自己给的 `Retry-After`
   （没给就 60 秒）；被挡住 → 15 分钟；服务端出错 → 60 秒；其它毛病 → 30 秒。
6. **沙箱的联网白名单不放行某个源的域名时，那个源不进名单**——
   那不是源的问题（是主机的网络策略），每轮白撞一次只是浪费一次请求。
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

#: 请求超时（比自建免费源宽一点：这些走公网 API，往返多）。
_TIMEOUT_SECONDS = 25
_MAX_RESPONSE_BYTES = 4_000_000

#: 免 key 源限流时默认等多久（服务商没给 Retry-After 时）。
_RATE_LIMIT_SECONDS = 60
#: 被挡住（403／配额耗尽）→ 歇 15 分钟。
_BLOCKED_SECONDS = 15 * 60
#: 服务端出错 → 歇 60 秒。
_SERVER_ERROR_SECONDS = 60
#: 其它毛病（网络抖动、回包形状不对）→ 歇 30 秒。
_TRANSIENT_SECONDS = 30

_USER_AGENT = "apcore-agent/1.0 (+read-only search)"
#: 报给服务商的客户端名（诚实说清是谁在取数，不冒充别家）。
_CLIENT_NAME = "one-agent"


@dataclass(frozen=True)
class KeylessProvider:
    """一个免 key 的搜索源（怎么发请求、怎么读回结果）。"""

    label: str
    #: 主人给这一家配 key 用的环境变量名（配了就不用免 key 通道）。
    env_key: str
    #: 发请求（返回原始字节）。
    send: Callable[[str, int], bytes]
    #: 从回包里读出结果条目（标题／链接／摘要）。
    parse: Callable[[bytes], list[dict[str, str]]]
    #: 服务端地址（用来查沙箱的联网白名单）。
    endpoint: str = ""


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
        "User-Agent": _USER_AGENT,
        "Content-Type": "application/json",
        **headers,
    }
    request = urllib.request.Request(
        url, data=body, headers=request_headers, method="POST"
    )
    with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as resp:
        return resp.read(_MAX_RESPONSE_BYTES)


# ---------------------------------------------------------------------------
# MCP 回包（MCP over HTTP）：服务端可能回纯 JSON，也可能回 SSE（`data:` 行）
# ---------------------------------------------------------------------------


def _mcp_result(raw: bytes) -> dict[str, Any]:
    """把 MCP 回包读成 `result` 对象。

    - 服务端报错的两种形态都要当失败处理：
      JSON-RPC 的 `error` 字段、以及 **HTTP 200 但 `isError: true`**
      （MCP 约定：工具失败也回 200，失败写在 `isError` 里）。
    """
    text = raw.decode("utf-8", errors="replace").strip()
    data: Any = None
    if text.startswith("{"):
        try:
            data = json.loads(text)
        except Exception as exc:  # noqa: BLE001 不是 JSON 就换下一个源
            raise ValueError(f"返回的不是可解析的 JSON（{type(exc).__name__}）") from exc
    else:
        # SSE：一行一个 `data:`，取最后一条能解析成 JSON 的。
        for line in text.splitlines():
            if not line.startswith("data:"):
                continue
            chunk = line[5:].strip()
            if not chunk.startswith("{"):
                continue
            try:
                data = json.loads(chunk)
            except Exception:  # noqa: BLE001 不是一条完整消息就跳过
                continue
            break
    if not isinstance(data, dict):
        raise ValueError("返回的格式不是预期的检索结果")
    if isinstance(data.get("error"), dict):
        raise RuntimeError(str(data["error"].get("message") or "检索服务报了错"))
    result = data.get("result")
    if not isinstance(result, dict):
        raise ValueError("返回的格式不是预期的检索结果")
    if result.get("isError"):
        message = " ".join(
            str(item.get("text") or "")
            for item in (result.get("content") or [])
            if isinstance(item, dict)
        ).strip()
        raise RuntimeError(message or "检索服务报了错")
    return result


def _mcp_text(result: dict[str, Any]) -> str:
    """取 MCP 结果里的正文文本。"""
    for item in result.get("content") or []:
        if isinstance(item, dict) and item.get("text"):
            return str(item.get("text") or "")
    raise ValueError("返回的格式不是预期的检索结果")


def _clean_snippet(text: str, limit: int = 400) -> str:
    """把摘要压成一行（回执是给模型看的，多行原文会撑散版面）。"""
    flat = " ".join(str(text or "").split())
    return flat[:limit]


# ---------------------------------------------------------------------------
# 各家的请求体与回包解析
# ---------------------------------------------------------------------------


def _exa_send(query: str, limit: int) -> bytes:
    """Exa 免 key 通道（MCP）：不带任何认证。"""
    return _post_json(
        "https://mcp.exa.ai/mcp",
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "web_search_exa",
                "arguments": {
                    "query": query,
                    "numResults": max(1, min(int(limit or 5), 10)),
                },
            },
        },
        {"Accept": "application/json, text/event-stream"},
    )


def _exa_parse(raw: bytes) -> list[dict[str, str]]:
    result = _mcp_result(raw)
    text = _mcp_text(result)
    out: list[dict[str, str]] = []
    for block in text.split("\n---\n"):
        url_match = re.search(r"^URL:\s*(.+)$", block, re.MULTILINE)
        if not url_match:
            continue
        title_match = re.search(r"^Title:\s*(.+)$", block, re.MULTILINE)
        content_match = re.search(
            r"^(?:Highlights|Text):\s*\n?([\s\S]*)$", block, re.MULTILINE
        )
        out.append(
            {
                "title": title_match.group(1).strip() if title_match else "",
                "url": url_match.group(1).strip(),
                "snippet": _clean_snippet(content_match.group(1) if content_match else ""),
            }
        )
    return out


def _parallel_send(query: str, limit: int) -> bytes:
    """Parallel 免 key 通道（MCP）：不带任何认证。"""
    return _post_json(
        "https://search.parallel.ai/mcp",
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "web_search",
                "arguments": {
                    "objective": query,
                    "search_queries": [query],
                },
            },
        },
        {"Accept": "application/json, text/event-stream"},
    )


def _parallel_parse(raw: bytes) -> list[dict[str, str]]:
    result = _mcp_result(raw)
    items: Any = None
    structured = result.get("structuredContent")
    if isinstance(structured, dict) and isinstance(structured.get("results"), list):
        items = structured["results"]
    else:
        try:
            payload = json.loads(_mcp_text(result))
        except Exception as exc:  # noqa: BLE001 读不出条目就换下一个源
            raise ValueError(f"返回的格式不是预期的检索结果（{type(exc).__name__}）") from exc
        if isinstance(payload, dict):
            items = payload.get("results")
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
                "snippet": _clean_snippet(snippet),
            }
        )
    return out


def _tavily_send(query: str, limit: int) -> bytes:
    """Tavily 免 key 通道：头部 `X-Tavily-Access-Mode: keyless`（照 OpenCode 的做法）。"""
    return _post_json(
        "https://api.tavily.com/search",
        {
            "query": query,
            "max_results": max(1, min(int(limit or 5), 10)),
            "search_depth": "basic",
        },
        {
            "X-Tavily-Access-Mode": "keyless",
            "X-Client-Name": _CLIENT_NAME,
        },
    )


def _tavily_parse(raw: bytes) -> list[dict[str, str]]:
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception as exc:  # noqa: BLE001 不是 JSON 就换下一个源
        raise ValueError(f"返回的不是可解析的 JSON（{type(exc).__name__}）") from exc
    if not isinstance(data, dict):
        raise ValueError("返回的格式不是预期的检索结果")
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
                "snippet": _clean_snippet(item.get("content")),
            }
        )
    return out


def _tinyfish_send(query: str, limit: int) -> bytes:
    """TinyFish 免 key 通道（MCP）：头部 `X-Tavily-Access-Mode` 同款标记 `X-TinyFish-Access-Mode: keyless`。"""
    return _post_json(
        "https://agent.tinyfish.ai/mcp",
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "search", "arguments": {"query": query}},
        },
        {
            "Accept": "application/json, text/event-stream",
            "X-TinyFish-Access-Mode": "keyless",
        },
    )


def _tinyfish_parse(raw: bytes) -> list[dict[str, str]]:
    result = _mcp_result(raw)
    try:
        payload = json.loads(_mcp_text(result))
    except Exception as exc:  # noqa: BLE001 读不出条目就换下一个源
        raise ValueError(f"返回的格式不是预期的检索结果（{type(exc).__name__}）") from exc
    if not isinstance(payload, dict):
        raise ValueError("返回的格式不是预期的检索结果")
    items = payload.get("results")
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
                "snippet": _clean_snippet(item.get("snippet")),
            }
        )
    return out


#: 全部免 key 源（顺序照 OpenCode 的注册顺序：Exa → Parallel → Tavily → TinyFish）。
PROVIDERS: tuple[KeylessProvider, ...] = (
    KeylessProvider("Exa（公共额度）", "EXA_API_KEY", _exa_send, _exa_parse,
                    "https://mcp.exa.ai/mcp"),
    KeylessProvider("Parallel（公共额度）", "PARALLEL_API_KEY", _parallel_send,
                    _parallel_parse, "https://search.parallel.ai/mcp"),
    KeylessProvider("Tavily（公共额度）", "TAVILY_API_KEY", _tavily_send,
                    _tavily_parse, "https://api.tavily.com/search"),
    KeylessProvider("TinyFish（公共额度）", "TINYFISH_API_KEY", _tinyfish_send,
                    _tinyfish_parse, "https://agent.tinyfish.ai/mcp"),
)

#: 免 key 源的标签（拿它区分冷却分档）。
KEYLESS_LABELS = frozenset(p.label for p in PROVIDERS)


def _has_key(env_key: str) -> bool:
    """主人给这一家配了 key 吗（配了就用主人的额度，不用公共额度）。"""
    value = os.environ.get(env_key, "").strip()
    if value:
        return True
    try:
        from .settings import get_settings

        return bool(str(getattr(get_settings(), env_key.lower(), "") or "").strip())
    except Exception:  # noqa: BLE001 读不到配置就当没配
        return False


def available_providers() -> list[KeylessProvider]:
    """能用免 key 通道的源（**主人自己配了 key 的那家不算**）。

    为什么排除配了 key 的：主人的 key 走自己的额度（见 `search_paid.py`），
    免 key 通道走公共额度——同一家两遍既浪费公共额度，也让回执看着重复。

    **沙箱的联网白名单不放行它的，也不进名单**——那不是源的问题，
    每轮白撞一次只是浪费一次请求（让它压根不出现比"试一次就失败"干净）。
    """
    out: list[KeylessProvider] = []
    for provider in PROVIDERS:
        if _has_key(provider.env_key):
            continue
        if provider.endpoint:
            try:
                allowed, _why = _domain_allowed(provider.endpoint)
            except Exception:  # noqa: BLE001 读不到白名单就当不限
                allowed = True
            if not allowed:
                continue
        out.append(provider)
    return out


def is_keyless(label: str) -> bool:
    """这个来源是免 key 的公共额度源吗（决定用哪一档冷却）。"""
    return str(label) in KEYLESS_LABELS


def cooldown_seconds_for(exc: Exception) -> float:
    """免 key 源失败该歇多久（秒）——照 OpenCode 的搜索模型。

    - 限流（HTTP 429）→ 等它自己给的 `Retry-After`（没给就 60 秒）；
    - 被挡住（401／403／配额耗尽）→ 15 分钟；
    - 服务端出错（5xx）→ 60 秒；
    - 其它毛病 → 30 秒。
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
            return max(1.0, min(seconds, float(_BLOCKED_SECONDS)))
        if code in (401, 403, 451):
            return float(_BLOCKED_SECONDS)
        if 500 <= code < 600:
            return float(_SERVER_ERROR_SECONDS)
        return float(_TRANSIENT_SECONDS)
    if isinstance(exc, PermissionError):
        # 不是源的问题，是我们自己的白名单没放行——不该让源背锅。
        return 0.0
    text = str(exc)
    if "quota" in text.lower() or "rate limit" in text.lower() or "限流" in text:
        return float(_RATE_LIMIT_SECONDS)
    if "api key" in text.lower() or "不可用" in text or "unavailable" in text.lower():
        return float(_BLOCKED_SECONDS)
    return float(_TRANSIENT_SECONDS)


__all__ = [
    "KEYLESS_LABELS",
    "PROVIDERS",
    "KeylessProvider",
    "available_providers",
    "cooldown_seconds_for",
    "is_keyless",
]
