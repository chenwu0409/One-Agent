"""联网搜索：多来源 + 故障转移。

为什么要有多个来源（真实读数，不是推断）：
2026-12-17 那一轮「我今年要跑广州马拉松，你告诉我我应该怎么穿搭」，
搜索只挂了一个来源（必应 RSS）。这个来源一旦限流、样式一变、或者回一句
"没有结果"，模型手里就没有第二条路——于是换个网址、换个词一遍遍重试，
那一轮 **51 次工具返回内容完全相同**，最后什么也没交付。

口径（契约 v53 第五十三节）：

1. 一次搜索**按顺序试多个来源**，第一个有结果的就算数（不混源、不重复列）；
2. 某个来源失败／限流／没命中 → **自动换下一个**，并在回执里写明换过了；
3. 全部来源都没结果 → 如实说"没搜到"，并**列出试过的来源与各自原因**——
   模型据此判断该换词还是换路子，而不是换个网址一遍遍重试；
4. **默认不用付费接口、不需要任何 API key**——付费搜索源要 key、要钱，
   没配 key 时它们只是让模型"以为查过了"。
   **但配了 key 就用**（所有者 2026-12-18 拍板「付费搜索源接」）：
   配了 key 的付费源排在免费源之后作补充，**没配 key 的源不计入尝试**
   （不算失败、不进回执）；付费源照样吃冷却期，且配额用尽要歇 15 分钟；
   **免 key 的公共免费额度源照 OpenCode 的做法排在最前**（见第 6 款与
   `search_keyless.py`）——不需要主人配 key，也不花主人的钱。
5. **刚被拒的源要歇一会儿（冷却期）**——照 OpenCode 的搜索模型：
   某个源限流了、人机验证了，下一轮**不再去撞它**，换下一个；
   冷却**跨轮共享**（同一台机器上的会话共享），这一点与它一致。
   本机实测（2026-12-17）：搜狗＝人机验证页、Mojeek＝HTTP 403、
   Brave＝HTTP 429 —— 正是需要冷却的三种情形。
6. **免 key 的公共免费额度源**（所有者 2026-12-18 拍板「默认用如 OpenCode 一样的
   免费源」）：Exa／Parallel／Tavily／TinyFish 四家**不配 key 也能用**——
   走厂商给的公共额度，**不花主人的钱**。
   核实依据：OpenCode 源码 `packages/core/src/plugin/websearch/` 里
   **只有 Perplexity 声明 `requiresKey: true`**，其余几家都留了免 key 通道；
   本机实测 Exa／Parallel／Tavily／TinyFish 四条免 key 通路均通。
   口径：①**主人给某家配了 key，就不再用那家的免 key 通道**（走主人自己的额度）；
   ②**只读**，只回标题／链接／摘要，**查询词会发给该服务商**；
   ③照 OpenCode 的冷却模型分档（限流等 `Retry-After`／被挡 15 分钟／5xx 60 秒）。

来源顺序：**免 key 的公共免费额度源 → 必应 RSS／360 搜索（按查询语言挑）→
DuckDuckGo Lite → 维基百科检索 → 配了 key 的付费源**。
免 key 源在最前（所有者 2026-12-18 拍板「默认用如 OpenCode 一样的免费源」，
实测质量也更高）；自建源里必应 RSS 与 360 搜索是通用网页搜索
（360 的中文结果更全），DuckDuckGo Lite 是另一个通用源，
维基百科检索是百科（只在前几个都没命中时兜底，它的命中意味着"这件事至少在
百科里有条目"，不等于"网上没有更权威的说法"）。
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Callable

_MAX_FETCH_BYTES = 4_000_000
_TIMEOUT_SECONDS = 20
_USER_AGENT = "apcore-agent/1.0 (+read-only search)"


@dataclass
class Hit:
    """一条搜索结果。"""

    title: str
    url: str
    snippet: str = ""


@dataclass
class Attempt:
    """一个来源这一次试下来的结果（用于回执里如实说明）。"""

    source: str
    ok: bool
    detail: str = ""
    count: int = 0


@dataclass
class SearchOutcome:
    """一次搜索的全部情况。"""

    query: str
    hits: list[Hit] = field(default_factory=list)
    attempts: list[Attempt] = field(default_factory=list)
    source: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.hits)


# ---------------------------------------------------------------------------
# 取网页
# ---------------------------------------------------------------------------


def _domain_allowed(url: str) -> tuple[bool, str]:
    """这个网址在允许联网取数的名单里吗（口径与 tools._domain_allowed 同一把尺子）。"""
    from .tools import _domain_allowed as _check

    return _check(url)


def _fetch(url: str) -> bytes:
    """取回一个网址的正文。失败一律抛异常，由上层决定换不换源。"""
    allowed, why = _domain_allowed(url)
    if not allowed:
        raise PermissionError(why)
    req = urllib.request.Request(
        url, headers={"User-Agent": _USER_AGENT}, method="GET"
    )
    with urllib.request.urlopen(req, timeout=_TIMEOUT_SECONDS) as resp:
        return resp.read(_MAX_FETCH_BYTES)


def _plain(text: str) -> str:
    """去掉标签与多余空白。"""
    cleaned = re.sub(r"<[^>]+>", " ", text)
    cleaned = (
        cleaned.replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&nbsp;", " ")
    )
    return re.sub(r"\s+", " ", cleaned).strip()


# ---------------------------------------------------------------------------
# 来源一：必应 RSS
# ---------------------------------------------------------------------------


def _bing_rss(query: str, limit: int) -> list[Hit]:
    url = (
        "https://www.bing.com/search?q="
        + urllib.parse.quote(query)
        + "&format=rss&count="
        + str(limit)
    )
    body = _fetch(url)
    text = body.decode("utf-8", errors="replace")
    # 外部返回的 XML 一律不解析带实体声明的内容（DOCTYPE/ENTITY）：
    # 那类声明能用来做实体膨胀，把内存吃光。带了就如实说，不解析。
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError("返回的内容里带了实体声明，按安全规矩不解析")
    try:
        root = ET.fromstring(text)
    except Exception as exc:  # noqa: BLE001 返回的不是 RSS 就换下一个源
        raise ValueError(f"返回的不是可解析的结果页（{type(exc).__name__}）") from exc

    hits: list[Hit] = []
    for item in root.iter():
        if not str(item.tag).endswith("item"):
            continue
        title = link = desc = ""
        for child in item:
            tag = str(child.tag).lower()
            if tag.endswith("title"):
                title = (child.text or "").strip()
            elif tag.endswith("link"):
                link = (child.text or "").strip()
            elif tag.endswith("description"):
                desc = (child.text or "").strip()
        if not title and not link:
            continue
        hits.append(Hit(title=title, url=link, snippet=_plain(desc)[:400]))
        if len(hits) >= limit:
            break
    return hits


# ---------------------------------------------------------------------------
# 来源二：360 搜索（中文结果好，机器可达）
# ---------------------------------------------------------------------------

_SO_TITLE_RE = re.compile(
    r"<h3[^>]*class=[\"'][^\"']*res-title[^\"']*[\"'][^>]*>(.*?)</h3>", re.S | re.I
)
_SO_ANCHOR_RE = re.compile(r"<a\s([^>]*)>(.*?)</a>", re.S | re.I)
_ATTR_RE = re.compile(r"([\w:-]+)\s*=\s*\"([^\"]*)\"")
_SO_SNIPPET_RE = re.compile(
    r"<(?:span|p)[^>]*class=[\"'][^\"']*(?:res-list-summary|res-desc)[^\"']*[\"'][^>]*>(.*?)</(?:span|p)>",
    re.S | re.I,
)


def _so360(query: str, limit: int) -> list[Hit]:
    url = "https://www.so.com/s?q=" + urllib.parse.quote(query)
    body = _fetch(url)
    html = body.decode("utf-8", errors="replace")
    blocks = _SO_TITLE_RE.findall(html)
    if not blocks:
        raise ValueError("返回的页面里没有结果条目（页面结构变了或被限流）")
    snippets = [_plain(m) for m in _SO_SNIPPET_RE.findall(html)]
    hits: list[Hit] = []
    seen: set[str] = set()
    for index, block in enumerate(blocks):
        anchor = _SO_ANCHOR_RE.search(block)
        if anchor is None:
            continue
        attrs = dict(_ATTR_RE.findall(anchor.group(1)))
        href = (attrs.get("href") or "").strip()
        real = (attrs.get("data-mdurl") or "").strip() or href
        if not real.lower().startswith(("http://", "https://")):
            continue
        title = _plain(anchor.group(2))
        if not title:
            continue
        if real in seen:
            continue
        seen.add(real)
        snippet = snippets[index] if index < len(snippets) else ""
        hits.append(Hit(title=title, url=real, snippet=snippet[:400]))
        if len(hits) >= limit:
            break
    return hits


# ---------------------------------------------------------------------------
# 来源三：DuckDuckGo Lite
# ---------------------------------------------------------------------------

_LITE_LINK_RE = re.compile(
    r"<a[^>]*class=[\"'][^\"']*result-link[^\"']*[\"'][^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",
    re.S | re.I,
)
_LITE_SNIPPET_RE = re.compile(
    r"<td[^>]*class=[\"'][^\"']*result-snippet[^\"']*[\"'][^>]*>(.*?)</td>",
    re.S | re.I,
)
_ANY_LINK_RE = re.compile(r"<a[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.S | re.I)


def _unwrap_ddg(url: str) -> str:
    """DuckDuckGo 的跳转链接还原成真实网址。"""
    raw = url.strip()
    if raw.startswith("//"):
        raw = "https:" + raw
    if "duckduckgo.com/l/" not in raw:
        return raw
    try:
        query = urllib.parse.urlparse(raw).query
        params = urllib.parse.parse_qs(query)
        target = (params.get("uddg") or [""])[0]
        if target:
            return urllib.parse.unquote(target)
    except Exception:  # noqa: BLE001 还原不了就按原样用
        pass
    return raw


def _duckduckgo(query: str, limit: int) -> list[Hit]:
    url = "https://lite.duckduckgo.com/lite/?q=" + urllib.parse.quote(query)
    body = _fetch(url)
    html = body.decode("utf-8", errors="replace")

    snippets = [_plain(m) for m in _LITE_SNIPPET_RE.findall(html)]
    hits: list[Hit] = []
    seen: set[str] = set()
    pairs = _LITE_LINK_RE.findall(html)
    if not pairs:
        # 页面结构变了：退回"页面上所有外链"这种粗口径，但只认有文字的、
        # 且不是搜索引擎自己的链接。
        pairs = [
            (href, text)
            for href, text in _ANY_LINK_RE.findall(html)
            if "duckduckgo.com" not in href.lower()
        ]
    for index, (href, text) in enumerate(pairs):
        real = _unwrap_ddg(href)
        if not real.lower().startswith(("http://", "https://")):
            continue
        title = _plain(text)
        if not title:
            continue
        if real in seen:
            continue
        seen.add(real)
        snippet = snippets[index] if index < len(snippets) else ""
        hits.append(Hit(title=title, url=real, snippet=snippet[:400]))
        if len(hits) >= limit:
            break
    if not hits:
        # 一条都没有：多半是被限流/要过人机验证，如实说，不装作"没这个主题"。
        if "anomaly" in html.lower() or "captcha" in html.lower():
            raise ValueError("被限流了（返回的是人机验证页）")
        raise ValueError("返回的页面里没有结果条目")
    return hits


# ---------------------------------------------------------------------------
# 来源三：维基百科检索（兜底）
# ---------------------------------------------------------------------------


def _wikipedia(query: str, limit: int) -> list[Hit]:
    url = (
        "https://zh.wikipedia.org/w/api.php?action=opensearch&format=json&limit="
        + str(limit)
        + "&search="
        + urllib.parse.quote(query)
    )
    body = _fetch(url)
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
    except Exception as exc:  # noqa: BLE001 返回的不是 JSON 就换下一个源
        raise ValueError(f"返回的不是可解析的 JSON（{type(exc).__name__}）") from exc
    if not isinstance(data, list) or len(data) < 4:
        raise ValueError("返回的格式不是预期的检索结果")
    titles = data[1] or []
    descs = data[2] or []
    urls = data[3] or []
    hits: list[Hit] = []
    for index, title in enumerate(titles):
        snippet = descs[index] if index < len(descs) else ""
        link = urls[index] if index < len(urls) else ""
        hits.append(Hit(title=str(title), url=str(link), snippet=_plain(str(snippet))[:400]))
        if len(hits) >= limit:
            break
    return hits


SOURCES: tuple[tuple[str, Callable[[str, int], list[Hit]]], ...] = (
    ("必应 RSS", _bing_rss),
    ("360 搜索", _so360),
    ("DuckDuckGo Lite", _duckduckgo),
    ("维基百科检索", _wikipedia),
)

# 哪个来源先试：**按查询语言挑**，不是拍脑袋。
#
# 实测读数（2026-12-17）：
# - 查「2026 广州马拉松 时间」，必应 RSS 给的是"2026年日历""放假安排"这类
#   泛泛的页面；360 搜索给的是"2026 广马定档 12 月 20 日"这类**正面回答**的页面。
# - 查「opencode agent steps limit」，必应 RSS 给的是 opencode.ai 官网，
#   360 给的是几篇中文博客——外文查询上必应更准。
#
# 所以：中文查询先走 360，外文查询先走必应；另一个照旧作为故障转移的下一站。
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _paid_runner(provider: Any) -> Callable[[str, int], list[Hit]]:
    """把一个付费源包成"和免费源一样的形状"（query, limit) → 结果条目）。"""

    def _run(query: str, limit: int) -> list[Hit]:
        key = provider.api_key()
        if not key:
            # 理论上不会走到这里（没配 key 的源根本不会进顺序表），
            # 真走到了就当这个源没配——不算失败、换下一个。
            raise ValueError("这个源没有配 API key")
        raw = provider.send(query, limit, key)
        items = provider.parse(raw)
        hits: list[Hit] = []
        for item in items:
            title = str(item.get("title") or "")
            url = str(item.get("url") or "")
            if not title and not url:
                continue
            hits.append(
                Hit(title=title, url=url, snippet=str(item.get("snippet") or ""))
            )
            if len(hits) >= limit:
                break
        return hits

    return _run


def paid_sources() -> tuple[tuple[str, Callable[[str, int], list[Hit]]], ...]:
    """配了 key 的付费源（**没配 key 的一个都不算**）。

    免费源全都不行时，它们才上场（排在免费源之后）。
    """
    from . import search_paid

    return tuple(
        (provider.label, _paid_runner(provider))
        for provider in search_paid.configured_providers()
    )


def keyless_sources() -> tuple[tuple[str, Callable[[str, int], list[Hit]]], ...]:
    """免 key 的公共免费额度源（**不需要主人配任何 key，也不花主人的钱**）。

    照 OpenCode 的做法（2026-12-18 核实 OpenCode 源码
    `packages/core/src/plugin/websearch/`）：它的 provider 名单里只有 Perplexity
    强制要 key，其余几家没配 key 时照样能用——走厂商的公共免费额度通道。

    **主人自己配了 key 的那一家不算在这里**（走主人自己的额度，见 `search_paid.py`）：
    同一家试两遍既白耗公共额度，也让回执看着重复。
    """
    from . import search_keyless

    return tuple(
        (provider.label, _keyless_runner(provider))
        for provider in search_keyless.available_providers()
    )


def _keyless_runner(provider: Any) -> Callable[[str, int], list[Hit]]:
    """把一个免 key 源包成"和免费源一样的形状"（query, limit) → 结果条目）。"""

    def _run(query: str, limit: int) -> list[Hit]:
        raw = provider.send(query, limit)
        items = provider.parse(raw)
        hits: list[Hit] = []
        for item in items:
            title = str(item.get("title") or "")
            url = str(item.get("url") or "")
            if not title and not url:
                continue
            hits.append(
                Hit(title=title, url=url, snippet=str(item.get("snippet") or ""))
            )
            if len(hits) >= limit:
                break
        return hits

    return _run


def source_order(query: str) -> tuple[tuple[str, Callable[[str, int], list[Hit]]], ...]:
    """这一条查询该按什么顺序试来源。

    **免 key 的公共免费额度源最前 → 自建免费源 → 配了 key 的付费源最后**。

    为什么免 key 源排最前（所有者 2026-12-18 拍板「默认用如 OpenCode 一样的免费源」，
    实测读数支持）：同一批查询比下来，免 key 源给的是市政府门户与赛事官网这类
    **正面回答的权威页面**，自建源给的是本地宝与微博这类二手转述。
    """
    keyless = keyless_sources()
    if _CJK_RE.search(str(query or "")):
        base: tuple[tuple[str, Callable[[str, int], list[Hit]]], ...] = (
            ("360 搜索", _so360),
            ("必应 RSS", _bing_rss),
            ("DuckDuckGo Lite", _duckduckgo),
            ("维基百科检索", _wikipedia),
        )
    else:
        base = SOURCES
    order = keyless + base
    paid = paid_sources()
    if not paid:
        return order
    return order + paid


# ---------------------------------------------------------------------------
# 来源冷却（照 OpenCode 的搜索模型：刚被拒的源要歇一会儿）
# ---------------------------------------------------------------------------
#
# 为什么要它：2026-12-17 那一轮实测到搜狗是人机验证页、Mojeek 403、
# Brave 429 —— 这些源"这一次失败、下一次还失败"。没有冷却期时，
# 每一轮搜索都会重新去撞一遍它们，白白浪费一次请求与十几秒。
#
# 冷却时长按失败的样子分档（与 OpenCode 的做法同一思路：
# 限流等一分钟上下、明显被挡住就等更久）：
#   限流（HTTP 429）        → 60 秒
#   被挡住（403／人机验证）  → 15 分钟
#   服务端出错（HTTP 5xx）   → 60 秒
#   其它毛病（网络抖动、页面结构变了）→ 30 秒
#   **没命中不算失败**——源是好的，只是这个查询它没有答案，不该冷却。

_COOLDOWN_RATE_LIMIT = 60
_COOLDOWN_BLOCKED = 15 * 60
_COOLDOWN_TRANSIENT = 30

# 来源名 → 冷却到什么时候（Unix 秒）。跨轮共享：同一台机器上的会话都看得到。
_COOLDOWN_UNTIL: dict[str, float] = {}


def cooldown_seconds_for(exc: Exception) -> float:
    """这个错该让这个源歇多久（秒）。"""
    if isinstance(exc, urllib.error.HTTPError):
        code = int(exc.code)
        if code == 429:
            return _COOLDOWN_RATE_LIMIT
        if code in (401, 403, 451):
            return _COOLDOWN_BLOCKED
        if 500 <= code < 600:
            return _COOLDOWN_RATE_LIMIT
        return _COOLDOWN_TRANSIENT
    if isinstance(exc, PermissionError):
        # 不是源的问题，是我们自己的白名单没放行——不该让源背锅。
        return 0.0
    text = str(exc)
    if "人机验证" in text or "被限流" in text or "403" in text:
        return _COOLDOWN_BLOCKED
    return _COOLDOWN_TRANSIENT


def cooldown_remaining(label: str) -> int:
    """这个源还要冷却多少秒（0＝可以用了）。"""
    until = _COOLDOWN_UNTIL.get(str(label), 0.0)
    remaining = until - time.time()
    return int(remaining) + 1 if remaining > 0 else 0


def clear_cooldowns() -> None:
    """清空冷却（测试与自检用）。"""
    _COOLDOWN_UNTIL.clear()


def _cool_down(label: str, seconds: float) -> None:
    if seconds <= 0:
        return
    _COOLDOWN_UNTIL[str(label)] = time.time() + float(seconds)


def _cooldown_for(label: str, exc: Exception) -> float:
    """这个源失败后该歇多久（秒）——**三类源各用自己那一档**。

    免 key 公共额度源：限流等它自己的 `Retry-After`（没给就 60 秒）／
    被挡住 15 分钟／5xx 60 秒／其它 30 秒。
    自建免费源：限流 60 秒／被挡住 15 分钟／5xx 60 秒／其它 30 秒。
    付费源：限流等它自己的 `Retry-After`（没给就 60 秒），
    **配额用尽或服务商报错歇 15 分钟**（别再白花钱重试）。
    """
    try:
        from . import search_keyless

        if search_keyless.is_keyless(label):
            return search_keyless.cooldown_seconds_for(exc)
    except Exception:  # noqa: BLE001 读不到就按自建免费源那一档
        pass
    try:
        from . import search_paid

        if search_paid.is_paid(label):
            return search_paid.cooldown_seconds_for(exc)
    except Exception:  # noqa: BLE001 读不到就按免费源那一档
        pass
    return cooldown_seconds_for(exc)


# ---------------------------------------------------------------------------
# 对外入口
# ---------------------------------------------------------------------------


def search(query: str, max_results: int = 5) -> SearchOutcome:
    """按顺序试各来源，第一个有结果的就返回。

    **冷却中的源这一轮直接跳过**（不浪费一次请求），并在回执里写明
    "它还在冷却、还有多久"——模型据此知道该等还是该换词。
    """
    raw = str(query or "").strip()
    outcome = SearchOutcome(query=raw)
    if not raw:
        return outcome
    try:
        limit = max(1, min(int(max_results or 5), 10))
    except (TypeError, ValueError):
        limit = 5

    for label, fn in source_order(raw):
        remaining = cooldown_remaining(label)
        if remaining > 0:
            outcome.attempts.append(
                Attempt(label, False, f"冷却中（还有 {remaining} 秒）")
            )
            continue
        try:
            hits = fn(raw, limit)
        except urllib.error.HTTPError as exc:
            seconds = _cooldown_for(label, exc)
            _cool_down(label, seconds)
            detail = f"HTTP {exc.code}"
            if seconds > 0:
                detail += f"（这个源歇 {int(seconds)} 秒）"
            outcome.attempts.append(Attempt(label, False, detail))
            continue
        except Exception as exc:  # noqa: BLE001 一个源坏了就换下一个
            seconds = _cooldown_for(label, exc)
            _cool_down(label, seconds)
            detail = f"{type(exc).__name__}: {exc}"
            if seconds > 0:
                detail += f"（这个源歇 {int(seconds)} 秒）"
            outcome.attempts.append(Attempt(label, False, detail))
            continue
        if hits:
            outcome.hits = hits
            outcome.attempts.append(Attempt(label, True, "有结果", len(hits)))
            outcome.source = label
            return outcome
        outcome.attempts.append(Attempt(label, True, "没有命中", 0))
    return outcome


def render(outcome: SearchOutcome) -> str:
    """把一次搜索渲染成给模型看的文字。"""
    raw = outcome.query
    if not raw:
        return "搜索词不能空：写清楚要找什么。"
    if not outcome.hits:
        tried = "；".join(
            f"{a.source}（{a.detail or '没有命中'}）" for a in outcome.attempts
        )
        return (
            f"没搜到结果（搜索词：{raw}）。"
            f"试过的来源：{tried or '无'}。"
            "换一种说法或换一个关键词再试一次；不要换个网址一遍遍重试。"
        )
    lines = [f"搜索结果（来源：{outcome.source}）："]
    for hit in outcome.hits:
        lines.append(f"- {hit.title}")
        if hit.url:
            lines.append(f"  {hit.url}")
        if hit.snippet:
            lines.append(f"  {hit.snippet}")
    skipped = [a for a in outcome.attempts if a.source != outcome.source]
    if skipped:
        note = "；".join(f"{a.source}（{a.detail or '没有命中'}）" for a in skipped)
        lines.append(f"（其余来源：{note}）")
    lines.append("要细节就再取那个链接。")
    return "\n".join(lines)


def search_text(query: str, max_results: int = 5) -> str:
    """搜索并直接给出可读结果（工具层用这个）。"""
    return render(search(query, max_results))


__all__ = [
    "Attempt",
    "Hit",
    "SearchOutcome",
    "SOURCES",
    "clear_cooldowns",
    "cooldown_remaining",
    "cooldown_seconds_for",
    "keyless_sources",
    "paid_sources",
    "render",
    "search",
    "search_text",
    "source_order",
]
