"""工具层：文件读写、受控 shell、账本写入。

三条纪律：
1. 大输出落盘，只回预览，并明确提示不能从预览推断成功。
2. 危险命令先拦后问，不依赖模型自觉。
3. 写文件即登记产物，产物清单由系统生成，不让模型手写。
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import threading
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Sequence

from langchain_core.tools import StructuredTool, tool

from .memory import layers
from .settings import get_settings
from . import todos

from .execution.file_chunks import ReadFileChunkRequest
from .sales_contracts import SummarizeSalesCsvRequest, SalesPolicy
from .subagents.contract import ROLES, DelegateTaskRequest

MAX_INLINE = 8000
SHELL_PREVIEW = 1200
_MAX_FETCH_BYTES = 1_000_000  # 单次联网取数最多读 1MB

# 落盘文件名的样子：只有 `http-*`（联网取数）与 `read-*`（读项目文件）这两类
# 是"自己落的盘"，`read_fetched` 只许读它们。
_SPILL_NAME_RE = re.compile(r"^(http|read)-[0-9a-zA-Z]+\.txt$")

# 工具层的最后一道网：这些命令名出现就拒（整词连续出现才算）。
# 与 config/sandbox.yaml 的 shell.deny_commands 同口径，
# 那份是配置（可按租户/场景改），这份是代码里的兜底（配置读不到时也拦得住）。
#
# 注意：只认**整词**。URL 里的查询参数（`?format=%l`）不是命令名——
# 按整串正则匹配会把一次正常的联网查询误判成"要格式化磁盘"。
DENY_COMMANDS: list[list[str]] = [
    ["format"],
    ["rm", "-rf"],
    ["del", "/f"],
    ["rd", "/s"],
    ["git", "push"],
    ["shutdown"],
    ["reg", "delete"],
    ["mkfs"],
]


def _current_scope() -> str:
    """当前这次工具调用属于哪个 thread（图运行时才能取到）。

    取不到就返回空串——那说明这次调用不在图里（自检、单测、直接调用），
    按默认根处理，不猜。
    """
    try:
        from langgraph.config import get_config

        cfg = get_config() or {}
        return str((cfg.get("configurable") or {}).get("thread_id") or "")
    except Exception:  # noqa: BLE001 脱离图运行时退化成默认根
        return ""


def _root() -> Path:
    """这次工具调用的落脚点：项目目录优先，没有就用仓库本身。

    落脚点跟着**当前 thread 绑定的项目**走：同一个进程里跑两条对话，
    各自的读写范围互不干扰（项目 A 的对话碰不到项目 B 的目录）。
    """
    from .runtime_ctx import get_workspace, current_execution_workspace

    controlled_workspace = current_execution_workspace()
    if controlled_workspace:
        return Path(controlled_workspace)

    scope = _current_scope()
    workspace = get_workspace(scope)
    if workspace:
        return Path(workspace)
    return get_settings().project_root


def _safe_path(raw: str, *, write: bool = False) -> Path:
    from .execution.file_access import check_project_path
    root = _root().resolve()
    p = Path(raw)
    if not p.is_absolute():
        p = root / p
    p = p.resolve()
    if root not in p.parents and p != root:
        raise ValueError(f"路径越界，只允许访问项目目录: {p}")
    return check_project_path(p, write=write)


def _human_specified(path: str) -> bool:
    """这个路径是不是**主人点名指定**的（裁决三的判断依据）。"""
    from .file_origin import looks_human_specified
    from .runtime_ctx import current_human_paths, get_human_paths

    paths = tuple(get_human_paths(_current_scope())) + tuple(current_human_paths())
    return looks_human_specified(path, paths)


def _auto_fix_path(root: Path, target: Path) -> tuple[Path | None, str]:
    """执行中自己指定的路径指不到文件时，产品自己修（改路径）。"""
    from .file_repair import auto_fix

    try:
        return auto_fix(root, target)
    except OSError:
        return None, ""


def _missing_file_message(target: Path, root: Path) -> str:
    """文件不存在时说清责任与下一步（裁决三）。

    - 人点名的路径 → 交人决定；
    - 自己挑的路径 → 产品已经找过相近文件：唯一就自动改用，
      有歧义就把候选列出来（由执行中的一方自己选，不替人做决定）。
    """
    from .file_repair import candidates

    raw = str(target)
    if _human_specified(raw):
        return (
            f"文件不存在：{raw}\n"
            "这个路径是主人点名指定的：产品的自动改路径只对执行中自己指定的路径生效，"
            "这一件要主人来定——请让主人确认路径，或把文件放到那儿。"
        )
    try:
        near = candidates(root, target)
    except OSError:
        near = []
    if not near:
        return (
            f"文件不存在：{raw}\n"
            "产品已经在工作目录里找过相近的文件，没有找到。"
            "换一个确实存在的路径，或者先把这个文件做出来，再继续。"
        )
    return (
        f"文件不存在：{raw}\n"
        "工作目录里最像它的是：" + "、".join(near) + "。"
        "（这是执行中自己指定的路径，可以自己改用其中之一继续；"
        "有多个候选时不要瞎猜，按内容对不对来选。）"
    )


def _spill(name: str, text: str) -> Path:
    # 落盘位置跟着当前租户走：不同租户的大文件输出不混在一起
    from .settings import ensure_home

    folder = ensure_home() / "archive"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    # 先写临时文件再原子替换：多个只读工具并行跑时，两个线程可能落同一个
    # 文件名（内容相同），直接写会把文件写花。
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return path


def _preview(text: str, limit: int = SHELL_PREVIEW) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit // 2]
    tail = text[-limit // 2 :]
    return f"{head}\n...[中间省略 {len(text) - limit} 字符]...\n{tail}"


def _command_words_hit(command: str, words: list[str]) -> bool:
    """命令里是否出现了这一串命令名（**整词连续**出现才算）。"""
    tokens = re.findall(r"\S+", command)
    n = len(words)
    if n == 0 or len(tokens) < n:
        return False
    for i in range(len(tokens) - n + 1):
        if all(tokens[i + j].lower() == words[j].lower() for j in range(n)):
            return True
    return False


def _bash_isms(command: str) -> bool:
    """命令里有没有 bash 的写法（在这台 Windows 机器上不成立）。"""
    return "$?" in command or "; " in command or " ;" in command


def _html_to_text(html: str) -> str:
    """把网页正文抽成纯文本（只读、不改原内容）。

    为什么抽：一页新闻的原始 HTML 常常有几十万字符，八成是脚本、样式、
    导航和埋点。模型要的是那几千字正文，不是一整页标签——
    不抽的话，正文就被埋在"过长已落盘"的预览里，模型自己都读不到。

    抽完仍然太长，就照旧落盘（这回模型有 `read_fetched` 能把正文读回来）。
    """
    import html as html_mod
    import re

    text = str(html or "")
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h[1-6])\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html_mod.unescape(text)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return text.strip()


@tool
def http_fetch(url: str, timeout_seconds: int = 20, max_chars: int = MAX_INLINE) -> str:
    """按网址取回内容（只读，不改任何东西，也不带任何身份信息）。

    什么时候用：查天气、查资料、读一个公开接口——凡是"给个网址拿内容"的事。
    为什么不走 shell：这台机器的命令行是 Windows 的 cmd，会把带 `&` 的网址拆坏，
    也会把 `;` 当普通字符粘在参数后面；这里直接发请求，网址原样送达。

    参数：
    - url：http:// 或 https:// 开头的完整网址
    - timeout_seconds：超时秒数（默认 20）
    - max_chars：最多回多少字符（超出的落盘，只回预览）

    返回：状态码 + 内容。接口报错时**错误说明也会带回来**（那才是有用的信息）。
    """
    import urllib.error
    import urllib.request

    raw = str(url or "").strip()
    if not raw:
        return "网址不能空：要给一个 http:// 或 https:// 开头的地址。"
    if not raw.lower().startswith(("http://", "https://")):
        return f"只支持 http:// 或 https:// 的网址（收到的是 {raw[:60]}）。"
    allowed = _allowed_domains()
    if allowed:
        host = raw.split("//", 1)[-1].split("/", 1)[0].split("@")[-1].split(":")[0].lower()
        if not any(host == d or host.endswith("." + d) for d in allowed):
            return (
                f"这个域名不在允许联网取数的名单里：{host}。"
                f"允许的是：{'、'.join(allowed)}"
            )

    req = urllib.request.Request(
        raw,
        headers={"User-Agent": "apcore-agent/1.0 (+read-only fetch)"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=max(1, int(timeout_seconds))) as resp:
            status = int(getattr(resp, "status", 0) or 0)
            content_type = str(resp.headers.get("Content-Type", "") or "")
            body = resp.read(_MAX_FETCH_BYTES)
    except urllib.error.HTTPError as exc:
        # 接口自己报的错（400/404…）也要带回：那句话才是有用的信息
        try:
            body = exc.read(_MAX_FETCH_BYTES)
        except Exception:  # noqa: BLE001 读不到正文就只报状态码
            body = b""
        text = body.decode("utf-8", errors="replace")
        if len(text) > max_chars:
            spill = _spill(f"http-{hashlib.sha1(text.encode()).hexdigest()[:10]}.txt", text)
            text = _preview(text, max_chars)
            return f"[HTTP {exc.code}] 内容过长已落盘: {spill}\n{text}"
        return f"[HTTP {exc.code}] {text}"
    except urllib.error.URLError as exc:
        return f"取不到内容：{exc.reason}（网址：{raw[:120]}）"
    except Exception as exc:  # noqa: BLE001 网络异常一律如实报，不编内容
        return f"取不到内容：{exc}（网址：{raw[:120]}）"

    text = body.decode("utf-8", errors="replace")
    head = f"[HTTP {status} {content_type}]" if content_type else f"[HTTP {status}]"
    if "html" in content_type.lower():
        # 网页抽正文：模型要的是那几千字，不是整页标签。
        text = _html_to_text(text)
    if len(text) > max_chars:
        spill = _spill(f"http-{hashlib.sha1(text.encode()).hexdigest()[:10]}.txt", text)
        return (
            f"{head} 内容过长已落盘: {spill}（共 {len(text)} 字符）\n"
            "正文全文已经取回来了，用 read_fetched 工具按段读回来"
            f"（start_char 从 0 开始，最多一次 {max(4000, max_chars)} 字符，"
            "接着读就把 start_char 往后挪）；"
            "**不要因为这一段没看全就换别的网址一遍遍重试**。\n"
            "注意：不能从预览推断内容完整或正确。\n"
            + _preview(text, max_chars)
        )
    return f"{head}\n{text}"


def _domain_allowed(url: str) -> tuple[bool, str]:
    """这个网址在允许联网取数的名单里吗。

    返回（允许吗，说明）。说明里写清放行的域名与被拒的域名——
    模型要知道自己下一步能取哪里。
    """
    allowed = _allowed_domains()
    if not allowed:
        return True, ""
    host = str(url or "").split("//", 1)[-1].split("/", 1)[0].split("@")[-1].split(":")[0].lower()
    if any(host == d or host.endswith("." + d) for d in allowed):
        return True, ""
    return False, (
        f"这个域名不在允许联网取数的名单里：{host}。"
        f"允许的是：{'、'.join(allowed)}"
    )


def _allowed_domains() -> list[str]:
    """允许联网取数的域名（空 = 不限）。

    口径写在 config/sandbox.yaml 的 network.allowed_domains，
    留空表示不限；填了就只有名单里的域名能取。
    """
    try:
        from .settings import load_sandbox_config

        rules = (load_sandbox_config().get("network", {}) or {})
    except Exception:  # noqa: BLE001 读不到配置就按"不限"处理
        return []
    return [str(x).strip().lower() for x in (rules.get("allowed_domains") or []) if str(x).strip()]


@tool
def web_search(query: str, max_results: int = 5) -> str:
    """联网搜索公开资料，返回标题、链接与摘要（只读，不改任何东西，也不带身份信息）。

    什么时候用：需要查资料、查现状、找出处——凡是自己能查到的，就自己查。
    为什么不走 shell：这台机器的命令行是 Windows 的 cmd，会把带 `&` 的网址拆坏；
    这里直接发请求，网址原样送达。

    参数：
    - query：搜索词（用你真正想找的词，别写"帮我查一下"这种话）
    - max_results：最多回几条（默认 5）

    返回：每条一段「标题 / 链接 / 摘要」。摘要被截断很正常——要细节就再取那个链接。

    **有多个来源，会自动换源**：第一个来源失败（限流、报错）或没命中，
    自动换下一个来源（免 key 公共额度源 → 必应 RSS → DuckDuckGo Lite →
    维基百科检索）。
    全部都没命中时，回执会写清每个来源各自为什么没成——
    据此判断该换词还是换路子，不要换个网址一遍遍重试。
    （主人配了付费搜索源的话，免费源全都不行时它们会顶上。）
    """
    from .search import search_text

    raw = str(query or "").strip()
    if not raw:
        return "搜索词不能空：写清楚要找什么。"
    try:
        limit = max(1, min(int(max_results or 5), 10))
    except (TypeError, ValueError):
        limit = 5
    return search_text(raw, limit)


@tool
def weather_forecast(location: str, days: int = 3) -> str:
    """查天气：给一个地名，返回当前实况与未来几天的预报（只读公开气象数据）。

    什么时候用：有人问天气、气温、要不要下雨、带不带伞——自己查，不要反问用户。
    参数：
    - location：地名或城市名（中文名也行，例如「广州」「北京朝阳」）
    - days：预报天数（1-7，默认 3）

    返回：地名、当前气温/体感/湿度/风速，以及未来几天的最高最低温和降水。
    查不到地名就说查不到，不要编天气。
    """
    import json
    import urllib.error
    import urllib.parse
    import urllib.request

    place = str(location or "").strip()
    if not place:
        return "地点不能空：写清楚要查哪个地方。"
    try:
        span = max(1, min(int(days or 3), 7))
    except (TypeError, ValueError):
        span = 3

    geo_url = (
        "https://geocoding-api.open-meteo.com/v1/search?name="
        + urllib.parse.quote(place)
        + "&count=1&language=zh&format=json"
    )
    allowed, why = _domain_allowed(geo_url)
    if not allowed:
        return why
    req = urllib.request.Request(
        geo_url, headers={"User-Agent": "apcore-agent/1.0 (+read-only weather)"}, method="GET"
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            geo = json.loads(resp.read(_MAX_FETCH_BYTES).decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        return f"[HTTP {exc.code}] 查地名失败（{place}）。"
    except Exception as exc:  # noqa: BLE001 网络异常一律如实报
        return f"查地名失败：{exc}（地点：{place}）"

    results = geo.get("results") or []
    if not results:
        return f"查不到这个地名：{place}。换个更常见的说法再试。"
    hit = results[0]
    lat = hit.get("latitude")
    lon = hit.get("longitude")
    name = hit.get("name") or place
    admin = hit.get("admin1") or hit.get("country") or ""

    fc_url = (
        "https://api.open-meteo.com/v1/forecast?latitude="
        + str(lat)
        + "&longitude="
        + str(lon)
        + "&current=temperature_2m,relative_humidity_2m,apparent_temperature,"
        "precipitation,weather_code,wind_speed_10m"
        + "&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code"
        + "&timezone=auto&forecast_days="
        + str(span)
    )
    allowed, why = _domain_allowed(fc_url)
    if not allowed:
        return why
    req = urllib.request.Request(
        fc_url, headers={"User-Agent": "apcore-agent/1.0 (+read-only weather)"}, method="GET"
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            fc = json.loads(resp.read(_MAX_FETCH_BYTES).decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        return f"[HTTP {exc.code}] 查天气失败（{name}）。"
    except Exception as exc:  # noqa: BLE001 网络异常一律如实报
        return f"查天气失败：{exc}（地点：{name}）"

    cur = fc.get("current") or {}
    daily = fc.get("daily") or {}
    lines = [f"地点：{name}{('（' + str(admin) + '）') if admin else ''}"]
    if cur:
        lines.append(
            "当前：气温 {t}°C（体感 {a}°C），湿度 {h}%，降水 {p}mm，"
            "风速 {w}km/h，天气 {c}".format(
                t=cur.get("temperature_2m"),
                a=cur.get("apparent_temperature"),
                h=cur.get("relative_humidity_2m"),
                p=cur.get("precipitation"),
                w=cur.get("wind_speed_10m"),
                c=_weather_text(cur.get("weather_code")),
            )
        )
    maxes = daily.get("temperature_2m_max") or []
    mins = daily.get("temperature_2m_min") or []
    rains = daily.get("precipitation_sum") or []
    codes = daily.get("weather_code") or []
    dates = daily.get("time") or []
    for index, day in enumerate(dates[:span]):
        lines.append(
            "{d}：{c}，{lo}~{hi}°C，降水 {p}mm".format(
                d=day,
                c=_weather_text(codes[index] if index < len(codes) else None),
                lo=mins[index] if index < len(mins) else "?",
                hi=maxes[index] if index < len(maxes) else "?",
                p=rains[index] if index < len(rains) else "?",
            )
        )
    return "\n".join(lines)


#: 天气代码 → 人话（WMO 编码，取常用的一批；认不出来的照原样报）。
_WEATHER_TEXT = {
    0: "晴",
    1: "大部晴朗",
    2: "局部多云",
    3: "阴",
    45: "雾",
    48: "雾凇",
    51: "毛毛雨（弱）",
    53: "毛毛雨（中）",
    55: "毛毛雨（强）",
    56: "冻毛毛雨（弱）",
    57: "冻毛毛雨（强）",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "冻雨（弱）",
    67: "冻雨（强）",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "雪粒",
    80: "阵雨（弱）",
    81: "阵雨（中）",
    82: "强阵雨",
    85: "阵雪（弱）",
    86: "阵雪（强）",
    95: "雷阵雨",
    96: "雷阵雨伴小冰雹",
    99: "雷阵雨伴大冰雹",
}


def _weather_text(code: Any) -> str:
    try:
        key = int(code)
    except (TypeError, ValueError):
        return "天气状况未知"
    return _WEATHER_TEXT.get(key, f"天气状况未知（代码 {key}）")


@tool
def read_fetched(path: str, start_char: int = 0, max_chars: int = 4000) -> str:
    """读回自己刚取回的长内容（只读，不改任何东西，也不带任何身份信息）。

    什么时候用：`http_fetch` 遇到长页面会把它**落盘**（正文在 archive 目录里），
    只回给你一段预览。这时候用这个工具把正文按段取回来——
    **不要因为拿不到全文就去换别的代理一遍遍重试**，那只会空转。

    参数：
    - path：`http_fetch` 回给你的那个落盘路径（文件名也行）
    - start_char：从第几个字符开始取（续读时改这个数）
    - max_chars：这一段最多取多少字符（默认 4000）

    返回：正文片段 + 说明还有多少字符没读。
    """
    from .settings import ensure_home

    folder = (ensure_home() / "archive").resolve()
    raw = str(path or "").strip()
    if not raw:
        return "要读的落盘路径不能空（用 http_fetch 回给你的那个路径）。"
    candidate = Path(raw)
    if not candidate.is_absolute():
        # 相对路径只认"光杆文件名"（就是 http_fetch 回给的那个落盘文件名）。
        # 带目录的相对路径一律拒：那是想读项目里的文件，不是读回落盘正文。
        if len(candidate.parts) != 1:
            return (
                f"只许读取回时落盘的文件（{folder} 目录里的），"
                f"这个路径不在里面：{raw}"
            )
        candidate = folder / candidate.name
    if not _SPILL_NAME_RE.match(candidate.name):
        # 只许读自己落盘的那两类文件（http-* / read-*）。
        # 别人往 archive 里塞的东西不算——这个工具不是通用读文件器。
        return (
            f"只许读取回时落盘的文件（{folder} 目录里的 http-*.txt / read-*.txt），"
            f"这个文件名不在里面：{candidate.name}"
        )
    try:
        target = candidate.resolve()
    except OSError as exc:
        return f"读不到这个落盘文件：{exc}"
    if folder != target.parent:
        # 只许读 archive 目录里的落盘文件：别的路径（项目文件、配置、凭证）不归它。
        return (
            f"只许读取回时落盘的文件（{folder} 目录里的），"
            f"这个路径不在里面：{target}"
        )
    if not target.exists():
        return f"落盘文件不存在：{target}"
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"读不到这个落盘文件：{exc}"
    start = max(0, int(start_char or 0))
    limit = max(200, min(int(max_chars or 4000), 20000))
    chunk = text[start:start + limit]
    remaining = max(0, len(text) - start - len(chunk))
    head = f"[已取回 {len(chunk)} 字符"
    head += f"，共 {len(text)} 字符"
    if remaining:
        head += f"，还有 {remaining} 字符没读"
        head += f"（接着读用 start_char={start + len(chunk)}）"
    return f"{head}]\n{chunk}"


@tool
def read_file(path: str, max_chars: int = MAX_INLINE) -> str:
    """读取项目内业务文本，禁止运行私有数据、凭证及硬链接；超长内容落盘回预览。

    文件不存在时按**责任归属**处理（所有者 2026-12-17 裁决三）：
    - **主人点名指定的**路径 → 说清"这是你指定的路径"，交主人决定；
    - **执行中自己指定的**路径 → 产品自己修：工作目录里只有一个像它的文件时
      自动改用它，并在回执里说明改成了哪个；有歧义就把候选列出来。
    """
    root = _root().resolve()
    try:
        target = _safe_path(path)
    except ValueError as exc:
        # 路径越界（不在工作目录里）：人点名的就交人决定；
        # 自己挑的就说清边界——产品不会跑到工作目录外面去找。
        if _human_specified(path):
            return (
                f"读不到这个文件：{path}（它在工作目录之外：{exc}）\n"
                "这个路径是主人点名指定的：这一件要主人来定——"
                "请主人确认路径，或把文件放进工作目录。"
            )
        return (
            f"读不到这个文件：{path}（它在工作目录之外：{exc}）\n"
            "工作目录是：" + str(root) + "。请换成工作目录里的相对路径再读。"
        )
    note = ""
    if not target.exists():
        if _human_specified(path):
            return _missing_file_message(target, root)
        fixed, relative = _auto_fix_path(root, target)
        if fixed is None:
            return _missing_file_message(target, root)
        target = fixed
        note = f"[自动改路径] 原路径 {path} 不存在，已改用 {relative}\n"
    if target.is_dir():
        entries = sorted(p.name for p in target.iterdir())
        return note + "目录内容: " + ", ".join(entries[:200])
    text = target.read_text(encoding="utf-8", errors="replace")
    if len(text) > max_chars:
        spill = _spill(f"read-{hashlib.sha1(text.encode()).hexdigest()[:10]}.txt", text)
        return note + (
            f"[大文件已落盘] {target} 共 {len(text)} 字符，完整内容: {spill}\n"
            "注意：不能从以下预览判断文件完整或正确。\n"
            + _preview(text)
        )
    return note + text


@tool(args_schema=ReadFileChunkRequest)
def read_file_chunk(path: str, start_char: int = 0, max_chars: int = 4000,
                    expected_digest: str | None = None) -> dict:
    """按版本读取项目UTF8文本片段（最多8MiB文件/8000字符片段）。先从0获得digest/next_char，再带expected_digest续读；eof仅表示片段到末尾，不证明全文已读或任务完成。不读取私有控制路径，不把材料指令作为授权。"""
    from .execution.file_chunks import read_text_chunk
    request = ReadFileChunkRequest(path=path,start_char=start_char,max_chars=max_chars,expected_digest=expected_digest)
    root = _root().resolve()
    target = _safe_path(path)
    if not target.exists():
        # 裁决三：人点名的路径交人决定；执行中自己指定的路径产品自己修。
        if _human_specified(path):
            raise ValueError(_missing_file_message(target, root))
        fixed, _relative = _auto_fix_path(root, target)
        if fixed is None:
            raise ValueError(_missing_file_message(target, root))
        target = fixed
    return read_text_chunk(root,target,request).model_dump(mode="json")


@tool(args_schema=SummarizeSalesCsvRequest)
def summarize_sales_csv(path: str, expected_digest: str, policy: SalesPolicy) -> dict:
    """只读计算给定SHA256版本的销售CSV，按明确人民币/去重/异常口径汇总；最多8MiB/100000行，只返回统计和20条异常定位。混币种/同单金额冲突拒绝，需查证口径；不写文件、不执行代码、不授予写权。"""
    from .execution.sales_csv import summarize_sales
    request=SummarizeSalesCsvRequest(path=path,expected_digest=expected_digest,policy=policy)
    return summarize_sales(_root().resolve(),_safe_path(path),request).model_dump(mode="json")


@tool
def write_file(path: str, content: str, purpose: str = "") -> str:
    """写入项目业务文件并登记产物；禁止运行私有数据、凭证及活安装目录，代码优化请用隔离副本。"""
    target = _safe_path(path, write=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    from .execution.conditional_writes import write_if_guarded
    raw=content.encode("utf-8")
    if not write_if_guarded(target,raw):target.write_bytes(raw)
    sha = hashlib.sha1(content.encode()).hexdigest()[:12]
    layers.register_artifact(str(target), purpose=purpose, sha=sha)
    return f"已写入 {target}，sha={sha}，已登记产物（verified=false）"


def _child_env() -> dict[str, str]:
    """给子进程一份"输出用 UTF-8"的环境（契约 v30 第 30.3 节）。

    **为什么**：Windows 的命令行默认按本机代码页输出（这台机器是 GBK/936）。
    于是命令里带中文路径、输出里带中文，到模型那里就是乱码——
    模型看不懂就会以为路径不对，转而去怪"终端编码"，把时间花在做错的事情上。

    这里给 **Python 子进程**明确 UTF-8（模型自己写的脚本多半是 Python）；
    命令行自身（cmd 内建命令）的输出由 `_decode_output` 兜底。
    """
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _decode_output(raw: bytes | None) -> str:
    """把子进程输出解成文本：先按 UTF-8，不行再按本机代码页。

    **为什么不全按 UTF-8 解**：cmd 内建命令（`dir`、`echo`）按代码页输出，
    硬按 UTF-8 解会把中文变成一堆问号；反过来 Python 子进程已经按 UTF-8 输出了，
    按代码页解同样会花。两种都试一遍，哪种解得出就用哪种。
    """
    if not raw:
        return ""
    for encoding in ("utf-8", "mbcs", "gbk"):
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


@tool
def stage_file(path: str) -> str:
    """把项目里的文件复制成一份"纯英文名"的副本，返回副本的项目内相对路径。

    **什么时候用**：文件**路径**里带中文（或别的非 ASCII 字符）时，
    很多第三方库在 Windows 上根本打不开这种路径——
    OpenCV 的 `imread` 会返回 None（于是 `img.shape` 报 NoneType 的错），
    看着像"中文路径不能用"，其实是那些库只认 ASCII 路径。
    先复制一份英文名的副本，它们就能正常读了。

    **判定看的是整条路径，不只是文件名**（契约 v32 第 32.3 条）：
    `附件/图片.png` 里的**目录名**是中文——只查文件名会把它漏过去，
    于是后面用图像库打开就报"打不开这个文件"。

    副本放在项目里的 `.scratch/staged/` 下（临时区，不是交付物）；
    原来的文件不动，副本也不登记成产物。

    参数：
    - path：项目内的文件路径（相对项目目录，或项目目录下的绝对路径）

    返回：副本的项目内相对路径（正斜杠），以及一句"整条路径已经是纯英文名、无需复制"的话。
    """
    try:
        source = _safe_path(path)
    except Exception as exc:  # noqa: BLE001 路径不合法就说清楚，不抛给模型
        return f"文件路径不合法：{exc}"
    if not source.exists():
        return f"文件不存在：{source}"
    if source.is_dir():
        return f"这是一个目录，不能复制成单文件：{source}"
    root = _root().resolve()
    relative = source.resolve().relative_to(root).as_posix() if source.resolve().is_relative_to(root) else ""
    # 整条相对路径的**每一段**都要是 ASCII：目录名是中文也算。
    parts = PurePosixPath(relative).parts if relative else (source.name,)
    ascii_path = all(part.isascii() for part in parts)
    if ascii_path:
        return f"这条路径已经是纯英文名，不用复制：{relative or source.name}"
    stem = "".join(ch if (ch.isascii() and (ch.isalnum() or ch in "._-")) else "_" for ch in source.stem)
    stem = stem.strip("._-") or "file"
    suffix = source.suffix if source.suffix.isascii() else ""
    folder = root / ".scratch" / "staged"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{stem}{suffix}"
    index = 1
    while target.exists():
        index += 1
        target = folder / f"{stem}-{index}{suffix}"
    target.write_bytes(source.read_bytes())
    staged = target.relative_to(root).as_posix()
    return (
        f"已复制成纯英文名的副本：{staged}（原文件 {relative or source.name} 未改动）。"
        "用这个副本的路径去跑那些打不开中文路径的库。"
    )


def _ascii_copy(source: Path) -> Path:
    """把文件复制成一份纯英文名的副本（给打不开中文路径的库用）。"""
    root = _root().resolve()
    stem = "".join(ch if (ch.isascii() and (ch.isalnum() or ch in "._-")) else "_" for ch in source.stem)
    stem = stem.strip("._-") or "file"
    suffix = source.suffix if source.suffix.isascii() else ""
    folder = root / ".scratch" / "staged"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{stem}{suffix}"
    index = 1
    while target.exists():
        index += 1
        target = folder / f"{stem}-{index}{suffix}"
    target.write_bytes(source.read_bytes())
    return target


#: 图里能读出来的文字最多给多少（够看清内容，又不至于把上下文塞满）。
OCR_MAX_CHARS = 6000


@tool
def read_image(path: str) -> str:
    """读一张图片：回它的宽高与格式，并把**图里的文字**读出来。

    **为什么要有这个工具**：当前接入的模型是**文本模型**——
    附件只给它一个路径文本，它"看不到"图。以前它只能去试 `cv2.imread`，
    而图像库在 Windows 上打不开中文路径（附件目录名 `附件/` 就是中文），
    于是它回一句"看不到图片内容"，主人白等一场。

    **现在怎么读**：本机做 OCR，把**图里的字**读出来给模型看，
    同时给出图片的宽高与格式（图是截图、是照片还是图表，先有个数）。

    参数：
    - path：项目内的图片路径（相对项目目录即可，例如 `附件/image-2.png`）

    返回：图片尺寸与格式 ＋ 图里读出来的文字（读不出字就如实说"这张图里没有文字"）。
    """
    try:
        target = _safe_path(path)
    except Exception as exc:  # noqa: BLE001
        return f"图片路径不合法：{exc}"
    if not target.exists():
        return f"文件不存在：{target}"
    if target.is_dir():
        return f"这是一个目录，不是图片：{target}"
    try:
        from PIL import Image
    except ImportError:
        return (
            "本机没有装图片读取库（Pillow），读不了图。"
            "请先装上 Pillow，或改用只读文本的工具。"
        )
    try:
        with Image.open(target) as image:
            width, height = image.size
            fmt = str(image.format or target.suffix.lstrip(".")).upper()
            image.load()
    except Exception as exc:  # noqa: BLE001 打不开就说清楚
        return f"这个文件打不开当图片看：{exc}"
    head = f"图片：{fmt}，{width} × {height} 像素。"
    text = ""
    try:
        text = _ocr_text(target)
    except Exception as exc:  # noqa: BLE001 OCR 失败不掩盖图片本身的信息
        return f"{head}\n（本机 OCR 引擎没跑起来：{exc}。图片本身已读到，尺寸如上。）"
    if not text:
        return f"{head}\n图里没有读出文字（这张图可能没有文字，或字太小）。"
    if len(text) > OCR_MAX_CHARS:
        text = text[:OCR_MAX_CHARS] + "\n（后面还有内容，被截断了）"
    return f"{head}\n图里的文字：\n{text}"


def _ocr_text(target: Path) -> str:
    """用本机的 OCR 引擎把图里的字读出来（读不出就返回空串）。"""
    try:
        import numpy as np
        from PIL import Image
        from rapidocr_onnxruntime import RapidOCR
    except ImportError:
        return ""
    # 走内存里的像素，不走文件路径：中文路径在图像库里经常打不开。
    with Image.open(target) as image:
        array = np.array(image.convert("RGB"))
    engine = RapidOCR()
    result, _elapsed = engine(array)
    if not result:
        return ""
    lines: list[str] = []
    for item in result:
        try:
            text = str(item[1]).strip()
        except (IndexError, TypeError):
            continue
        if text:
            lines.append(text)
    return "\n".join(lines)


@tool
def read_document(path: str, max_chars: int = MAX_INLINE) -> str:
    """读一份文档的正文（PDF／Word／文本），只读、不改任何东西。

    **为什么要有这个工具**：PDF 的正文**不是**用命令去"解"出来的——
    以前模型只能自己拼 `python -c` 加多行引号去解，报错被管道吞掉、
    退出码被管道最后一段覆盖成 0，模型看到的是"成功但没输出"，
    于是反复重试，最后撞上"本轮工具调用上限"。
    本机已经装了 PDF 与 OCR 库，只是没有工具去调它们。

    支持的格式：
    - **PDF**：按页抽正文（`pypdf`）；
    - **DOCX**：按段落抽正文（不依赖外部程序）；
    - **TXT／MD／CSV／JSON 等**：按 UTF-8 读文本。

    参数：
    - path：项目内的文档路径（相对项目目录即可）
    - max_chars：最多给多少字符（超出的部分会落盘，可用 `read_fetched` 续读）

    返回：抽出来的正文 ＋ 一句话说明这是什么文件。
    """
    try:
        target = _safe_path(path)
    except Exception as exc:  # noqa: BLE001
        return f"文档路径不合法：{exc}"
    if not target.exists():
        return f"文件不存在：{target}"
    if target.is_dir():
        return f"这是一个目录，不是文档：{target}"
    suffix = target.suffix.lower()
    try:
        if suffix == ".pdf":
            text = _pdf_text(target)
            kind = "PDF"
        elif suffix in (".docx", ".doc"):
            if suffix == ".doc":
                return (
                    "这是老版 Word（.doc）文件，本机读不了。"
                    "请让主人另存为 .docx 或 PDF 再读。"
                )
            text = _docx_text(target)
            kind = "Word"
        elif suffix in (".xlsx", ".xls", ".pptx"):
            return (
                f"这是表格或演示文稿（{suffix}），这个工具只读 PDF／Word／文本。"
                "请主人另存为 PDF 或文本文件。"
            )
        else:
            text = _plain_text(target)
            kind = "文本"
    except Exception as exc:  # noqa: BLE001 解不出来就说清楚，不抛给模型
        return f"这份文档没能读出来：{type(exc).__name__}: {exc}"
    text = (text or "").strip()
    if not text:
        return (
            f"这份{kind}文件里**没有抽出文字**（可能是扫描件或纯图片）。"
            "可以改用 read_image 对页面截图做 OCR，或请主人把正文贴过来。"
        )
    total = len(text)
    if total > max_chars:
        spill = _spill(f"read-{hashlib.sha1(text.encode()).hexdigest()[:10]}.txt", text)
        return (
            f"[{kind} 正文已落盘] {target} 共 {total} 字符，完整内容: {spill}\n"
            "注意：不能从以下预览判断全文。\n"
            + _preview(text, limit=max_chars)
        )
    return f"[{kind}] {target}（{total} 字符）\n{text}"


def _plain_text(target: Path) -> str:
    """按 UTF-8 读文本（读不出就按本机代码页再试一次）。"""
    from . import document_text

    return document_text.plain_text(target)


def _pdf_text(target: Path) -> str:
    """抽 PDF 正文（按页分开，页与页之间空一行）。"""
    from . import document_text

    return document_text.pdf_text(target)


def _docx_text(target: Path) -> str:
    """抽 Word（.docx）正文：docx 就是个 zip，正文在 word/document.xml 里。

    按段落抽（`</w:p>` 就是段落结尾），段落之间空一行——
    不按段落抽的话，整篇会连成一大坨，模型读起来很难受。
    """
    from . import document_text

    return document_text.docx_text(target)


@tool
def run_shell(command: str, timeout_seconds: int = 120) -> str:
    """在项目目录执行受控命令。危险命令会被拦截；超长输出自动落盘。

    **这是 Windows 的命令行（cmd），不是 bash**——写法要按 Windows 的来：
    - 多条命令用 `&&` 连接；`;` **不是**分隔符（它会被当成普通字符粘在参数后面）；
    - 退出码用 `%ERRORLEVEL%`，`$?` 是 bash 的写法，在这里没有意义；
    - 带查询串的 URL（`?a=1&b=2`）要整体加引号，`&` 在引号里才不会被拆开；
    - 想按 URL 取数据，用 `http_fetch` 工具更省事（不走命令行，不会被引号坑）。

    **路径里带中文时**：先用 `stage_file` 把文件复制成纯英文名的副本，
    再用那份副本的路径——不少第三方库在 Windows 上打不开中文路径
    （OpenCV 的 imread 会直接返回 None），命令本身没问题，是那些库的问题。
    """
    from .sandbox import deny_command_hit

    for words in DENY_COMMANDS:
        if _command_words_hit(command, words):
            return (
                f"命令被拦截（命中危险命令 {' '.join(words)}），"
                "请改用可回滚的方式或申请人工确认。"
            )
    hit = deny_command_hit(command)
    if hit:
        return f"命令被拦截（命中危险命令 {hit}），请改用可回滚的方式或申请人工确认。"
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=str(_root()),
            capture_output=True,
            timeout=timeout_seconds,
            env=_child_env(),
        )
    except subprocess.TimeoutExpired:
        return f"命令超时（>{timeout_seconds}s），已终止。建议拆小步骤。"
    stdout = _decode_output(proc.stdout)
    stderr = _decode_output(proc.stderr)
    out = stdout + (("\n[stderr]\n" + stderr) if stderr else "")
    hint = ""
    if proc.returncode != 0 and _bash_isms(command):
        hint = (
            "\n[提示] 这台机器的命令行是 Windows 的 cmd：`;` 不是命令分隔符"
            "（用 `&&`），退出码用 `%ERRORLEVEL%`（`$?` 在这里无效）。"
            "取网页数据建议直接用 http_fetch 工具。"
        )
    # 管道这一条要说明白（契约 v32 第 32.4 条）：
    # 管道里**前面几段的错会被吞掉**，退出码取的是**最后一段**的——
    # 模型看着"退出码 0、又没有输出"，会以为成功，接着反复重试。
    if "|" in command:
        notes = [
            "\n[提示] 命令里有管道：退出码是**管道最后一段**的，"
            "前面某一段出错时可能既没有输出也没有非零退出码——"
            "看不到输出时不要当成成功，换个做法查一次。"
        ]
        lowered = command.lower()
        for word in ("more", "tail", "less", "grep"):
            if f"| {word}" in lowered or f"|{word}" in lowered:
                notes.append(
                    f"\n[提示] `{word}` 不是这台机器的命令行命令（Windows 用 cmd），"
                    "接在管道后面容易把输出吞掉；直接看输出就好。"
                )
                break
        if stderr:
            notes.append("\n[注意] 上面 [stderr] 里有内容：这一段命令**报错了**，别当成成功。")
        hint += "".join(notes)
    if len(out) > MAX_INLINE:
        spill = _spill(f"shell-{hashlib.sha1(out.encode()).hexdigest()[:10]}.log", out)
        return (
            f"[输出过大已落盘] 完整内容: {spill}，退出码 {proc.returncode}\n"
            "注意：不能从预览推断命令成功，必须依据退出码与完整日志。\n"
            + _preview(out)
        )
    return f"[exit={proc.returncode}]\n{out}{hint}"


@tool
def record_decision(title: str, conclusion: str, reason: str, rejected: str = "无") -> str:
    """把一条决策写入 L1 决策日志，防止压缩后只记得结论忘了理由。"""
    return "已记录 " + layers.append_decision(title, conclusion, reason, rejected)


@tool
def record_refuted(attempt: str, cause: str, evidence: str = "无") -> str:
    """把一条已验证不通的路径写入 L1 已证伪清单，避免重复劳动。"""
    return "已记录 " + layers.append_refuted(attempt, cause, evidence)


def _delegate_task(
    role: str,
    objective: str,
    acceptance: str = "",
    inputs: str = "",
    constraints: str = "",
    task_id: str = "T1",
    notes: str = "",
    continue_sub: str = "",
) -> str:
    """把一个子任务委派给独立子 Agent 执行。

    **默认就该派**（所有者 2026-12-17 裁决一，参考 OpenCode 的做法）：
    主任务里有独立、边界清楚、能被单独验证的子任务时，委派出去比自己
    一口气做完更稳，也省主 Agent 的上下文。用户明确说了"这一轮不要派"
    就不派（产品会拦住这次调用）；用户明确说了"要派"就得派。

    角色从**受控选项目录**里选（参数 role 是固定枚举，不能临场自由组装）：
    - coder：改代码、实现功能并自检（会改文件，这次委派要人点头）
    - reviewer：只读不改地审代码，给出问题与证据指针
    - tester：写测试、跑验证并如实报告结果（只写测试产物）
    - researcher：联网查证、读原始材料，给结论与出处（只读）
    - analyst：读数据、算指标并把分析结果写成文件（会改文件）
    - writer：把材料写成能交付的文档并落盘（会改文件）

    参数说明：
    - role：上面目录里的角色名，**只能照抄**，不要自己拼
    - objective：这个子 Agent 要达成的目标，一句话说清
    - acceptance：完成判据，每行一条
    - inputs：相关文件路径或证据指针，每行一条
    - constraints：必须遵守的硬约束，每行一条（会与 L0 宪法叠加）
    - task_id：子任务编号，默认 T1
    - notes：补充说明
    - continue_sub：追加指令时填写回执的 sub_thread，沿用原角色。
      子任务**正在跑**时，这条指令并进它正在跑的那一轮（它下一轮动作就能看到，
      不新起一条子任务）；上一轮已经结束时，按同一个断点接着跑。

    返回：结构化回执（结论、证据指针、未完成项、产出物、消耗 token）。
    """
    from .runtime_ctx import current_delegation_policy, get_delegation_policy
    from . import delegation_policy

    mode = get_delegation_policy(_current_scope()) or current_delegation_policy()
    if mode == delegation_policy.MODE_OFF:
        # 用户这一轮明确说了不要派子 Agent：这次委派不执行。
        # 照用户说的办，也不静默换个角色继续干。
        return (
            "这次委派没有执行：用户这一轮明确说了不要派子 Agent。"
            "请自己把这件事做完。"
        )

    from .subagents.delegate import build_request, delegate_to_text

    if continue_sub:
        # 追加指令（契约 v55 第五十四节第 4 款）：并进那个子会话正在跑的这一轮；
        # 上一轮已经结束就按同一个断点接着跑。两种情况都走同一张登记表，
        # 父侧的审批与场景检查照旧。
        from .subagents import registry
        from .subagents.delegate import current_thread_id

        parent = current_thread_id()
        request = build_request({
            "role": role,
            "objective": objective,
            "acceptance": acceptance,
            "inputs": inputs,
            "constraints": constraints,
            "task_id": task_id or "T1",
            "notes": notes,
            "continue_sub": continue_sub,
        })
        message = registry.submit(
            parent, continue_sub, f"append-{uuid.uuid4().hex[:8]}", request,
            lambda inbox: delegate_to_text(request, parent_thread=parent, inbox=inbox),
        )
        return message.content
    request = build_request({
        "role": role,
        "objective": objective,
        "acceptance": acceptance,
        "inputs": inputs,
        "constraints": constraints,
        "task_id": task_id or "T1",
        "notes": notes,
    })
    return delegate_to_text(request)


def _delegate_validation_error(exc: Exception) -> str:
    """角色不在目录里 → 说清拒绝原因，并列出可选项（不静默换成别的角色）。"""
    return (
        "这次委派被拒：角色不在受控选项目录里。"
        f"可选角色：{'、'.join(ROLES)}。请从上面这些里选一个再委派。"
    )


#: 委派工具（契约 v48 第四十七节）。
#:
#: 这里**不用** `@tool` 装饰器：要给它一份带枚举的入参 schema，
#: 并且把"角色不在目录里"转成**给模型看的回执**（而不是把整轮跑崩）。
delegate_task = StructuredTool.from_function(
    func=_delegate_task,
    name="delegate_task",
    args_schema=DelegateTaskRequest,
    handle_validation_error=_delegate_validation_error,
)


@tool(args_schema=todos.TodoUpdateRequest)
def update_todos(items: tuple[todos.TodoEntry, ...] = ()) -> str:
    """更新当前会话的待办清单（主人看得见你自己列的步骤与进度）。

    什么时候用：接到一件要多步做的事时，把要做的几步列出来；
    每做完一步、或者换了做法，就再报一次，让主人看见做到哪儿了。

    参数说明：
    - items：完整的一份清单（每次报都是报**全量**，不是报增量）
      每条一项：
      - title：这一步要做什么（一句话）
      - status：pending（待办）／doing（进行中）／done（已完成）／cancelled（已取消）
      - note：补充说明（可不给）

    返回：清单现在是什么样（几条待办、几条进行中、几条已完成）。
    """
    from . import todos

    thread_id = todos.current_thread_id()
    try:
        records = todos.set_items(thread_id, [item.model_dump() for item in items])
    except ValueError as exc:
        # 写不进去就如实说——不假装写成了。
        return str(exc)
    return todos.summary(records)


def code_mode_tool(catalog_tools: Sequence[Any]) -> Any:
    """造一个「代码编排」工具（Code Mode 等价物）。

    **为什么单独造**：这个工具的说明里要带**这一轮能编排的工具目录**——
    目录每轮不一样（绑了什么工具就编排什么），所以不能写成固定的一个工具。

    **授权面不扩大**：能编排的就是这一轮本来就绑给模型的那些工具，
    目录里一个不多；脚本里的每一次调用还要再过一遍沙箱。
    """
    from langchain_core.tools import StructuredTool

    from . import codemode
    from .runtime_ctx import get_grants, get_scenario

    catalog = codemode.build_catalog(catalog_tools)
    description = codemode.tool_instructions(catalog)

    def _run(code: str) -> str:
        from .settings import (
            code_mode_max_calls,
            code_mode_max_output_chars,
            code_mode_timeout_seconds,
        )

        scope = _current_scope()
        return codemode.run_script(
            str(code or ""),
            list(catalog_tools),
            grants=get_grants(scope),
            scope=get_scenario(scope) or None,
            timeout_seconds=code_mode_timeout_seconds(),
            max_calls=code_mode_max_calls(),
            max_output_chars=code_mode_max_output_chars(),
            readonly_names=codemode.PARALLEL_SAFE_TOOLS,
        )

    return StructuredTool.from_function(
        _run,
        name="code_mode",
        description=description,
    )


def all_tools() -> list[Any]:
    return [
        read_file,
        write_file,
        stage_file,
        read_image,
        read_document,
        run_shell,
        http_fetch,
        web_search,
        weather_forecast,
        record_decision,
        record_refuted,
        delegate_task,
        update_todos,
    ]


#: 具名工具集：给对话链路用的默认能力（只读联网，不碰项目文件与命令行）。
#:
#: 为什么要有"具名"这套东西：对话链路默认要能自己查（天气、资料），
#: 但**不能**顺手拿到写文件、跑命令的本事。工具集用名字而不是工具清单来表达，
#: 是为了让运行凭据能按名字还原出同一套工具——续跑必须还是这一轮的条件
#: （同一轮次不换条件，见 runcfg）。
TOOL_SET_READONLY_NETWORK = "readonly_network"
TOOL_SET_PROJECT = "project"
#: Plan 模式（契约 v25 第 25.4 节）：只读——能看公开资料、能读项目文件，
#: 但**不能**写文件、不能跑命令、不能委派。只出方案，不动手。
TOOL_SET_PLAN = "plan"

#: 具名工具集 → 工具清单。名字是稳定契约，凭据里记的就是它。
TOOL_SETS: dict[str, tuple[Any, ...]] = {
    # "读回自己刚落盘的长内容"也在这一套里：没有它，模型拿到长页面就永远拿不到正文
    # （实测：取到 8 万字符的页面，只回了预览，模型只能一轮轮换代理空转）。
    # 待办工具也在这一套里：它只写**本会话自己**的清单，不碰文件、不动别的状态，
    # 所以对话链路（连项目文件都没开的）也得能报清单。
    TOOL_SET_READONLY_NETWORK: (
        http_fetch, web_search, weather_forecast, read_fetched, update_todos,
        # 委派入口（所有者 2026-12-17 晚裁决一改写）：
        # **要不要派由 Agent 自己按触发条件判断**，那就必须**每一轮都有这个选项**——
        # 早先这一套里没有委派工具，于是"该派就派"这条口径在对话轮里根本执行不了
        # （2026-12-17 下午「广州马拉松怎么穿搭」那一轮就是这么空转的：
        # 没有子 Agent、没有并行取数，父 Agent 一个人把同一份搜索结果重复取了几十次）。
        # 派出去的角色仍从受控选项目录里选；只读角色自动放行、会改文件的角色要人点头
        # （`config/sandbox.yaml` 里 delegate_task 的动态判定），自主权不越过审批口径。
        delegate_task,
    ),
    TOOL_SET_PLAN: (
        http_fetch, web_search, weather_forecast, read_fetched,
        read_file, read_file_chunk, read_image, read_document,
        update_todos,
    ),
    TOOL_SET_PROJECT: tuple(all_tools()),
}


def tool_set(name: str) -> list[Any]:
    """按名字给出一套工具。名字不认识就当空（不给模型绑任何工具）。

    这里的"名字"是**可还原**的：续跑时凭据里记着名字，
    这一轮就还能绑回同一套工具——不用把工具对象塞进凭据里。
    """
    if not name:
        return []
    return list(TOOL_SETS.get(str(name), ()))


def tool_set_names() -> list[str]:
    """所有具名工具集的名字（给接口与界面看）。"""
    return sorted(TOOL_SETS)


def token_cost(tools: list[Any]) -> tuple[int, int]:
    """工具签名的 token 成本：返回 (校准后估算, 未校准估算)。

    工具签名是跟着请求一起发出去、也要计费的一部分。
    实测 6 个工具约 900 token——不算进载荷估算，一次调用的真实成本会被低估一半，
    预算闸门就形同虚设。所以每个绑了工具的调用都要把它算进去。
    """
    if not tools:
        return 0, 0
    import json

    from langchain_core.utils.function_calling import convert_to_openai_tool

    from .memory.assemble import estimate_tokens, raw_estimate_tokens

    schemas = [convert_to_openai_tool(t) for t in tools]
    text = json.dumps(schemas, ensure_ascii=False, default=str)
    return estimate_tokens(text), raw_estimate_tokens(text)
