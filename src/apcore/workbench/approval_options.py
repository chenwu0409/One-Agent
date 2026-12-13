"""待批要给选项：按动作类别派生，并把主人常用的那一项排在最前（契约 v25）。

为什么要有这一层：所有者 2026-12-13 的原话是"对话框里如需要用户审批，
应该给出选项，让用户选择"。以前待批卡片只有两枚按钮（允许一次／拒绝），
主人得自己在脑子里判断"这次到底想选什么"；模型问了什么、要人拍板什么，
界面也没有把它变成可点的选项。

三条纪律：

1. **选项由后台派生**，前台不臆造——界面只负责把后台给的选项摆出来。
2. **"记住"只影响排序，不跳过审批**：记住＝以后这类待批把这一项排在最前，
   仍然每次都问。写文件这一类**不提供**"记住"（既有纪律：写文件每次都要停一次）。
3. **不预选**：没有任何一项是默认勾上的；主人点哪一项就是哪一项。
"""
from __future__ import annotations

from typing import Any, Iterable, Sequence

#: 动作类别：待批按"这一类动作"归类，记住的习惯也按类别记。
CATEGORY_WRITE = "write"
CATEGORY_READ = "read"
CATEGORY_NETWORK = "network"
CATEGORY_EXTERNAL = "external"
CATEGORY_SHELL = "shell"
CATEGORY_DELEGATE = "delegate"
CATEGORY_OTHER = "other"

#: 工具名 → 动作类别。
_CATEGORY_BY_TOOL = {
    "write_file": CATEGORY_WRITE,
    "edit_file": CATEGORY_WRITE,
    "read_file": CATEGORY_READ,
    "read_fetched": CATEGORY_READ,
    "http_fetch": CATEGORY_NETWORK,
    "web_search": CATEGORY_NETWORK,
    "weather_forecast": CATEGORY_NETWORK,
    "run_shell": CATEGORY_SHELL,
    "delegate_task": CATEGORY_DELEGATE,
}

#: 选项键。
ALLOW_ONCE = "allow_once"
ALLOW_REMEMBER = "allow_remember"
DENY = "deny"


def category_of(tool: str) -> str:
    """这个工具属于哪一类动作。"""
    name = str(tool or "").strip()
    if name in _CATEGORY_BY_TOOL:
        return _CATEGORY_BY_TOOL[name]
    if name.startswith("mcp_"):
        return CATEGORY_EXTERNAL
    return CATEGORY_OTHER


def category_of_items(tools: Iterable[str]) -> str:
    """一批待批动作归成哪一类。

    **一类给一套选项**：一批里既有写文件又有读文件时，不能拿"读文件"那套
    选项去处置写文件——按最重的那一类给（写 > 外部 > 联网 > 命令 > 读 > 其他）。
    """
    weights = {
        CATEGORY_WRITE: 6,
        CATEGORY_EXTERNAL: 5,
        CATEGORY_NETWORK: 4,
        CATEGORY_SHELL: 3,
        CATEGORY_DELEGATE: 2,
        CATEGORY_READ: 1,
        CATEGORY_OTHER: 0,
    }
    best = CATEGORY_OTHER
    best_weight = -1
    for tool in tools:
        category = category_of(tool)
        weight = weights.get(category, 0)
        if weight > best_weight:
            best, best_weight = category, weight
    return best


def _option(key: str, label: str, hint: str, decision: str, remember: bool = False) -> dict[str, Any]:
    return {"key": key, "label": label, "hint": hint, "decision": decision, "remember": remember}


def base_options(category: str) -> list[dict[str, Any]]:
    """这一类动作默认给哪些选项（还没排过序、没标推荐）。"""
    if category == CATEGORY_WRITE:
        return [
            _option(ALLOW_ONCE, "允许这一次（只写这个文件）",
                    "只放行这一次；以后要写文件仍然会停一次问你。", "approve"),
            _option(DENY, "拒绝这次写入",
                    "不写这个文件，把原因告诉模型。", "reject"),
        ]
    return [
        _option(ALLOW_ONCE, "允许这一次",
                "只放行这一次。", "approve"),
        _option(ALLOW_REMEMBER, "允许，并记住这个习惯",
                "以后这类待批把这一项排在最前；仍然每次都问你。", "approve", remember=True),
        _option(DENY, "拒绝",
                "不这么做，把原因告诉模型。", "reject"),
    ]


def ordered_options(category: str, preferred: str = "") -> list[dict[str, Any]]:
    """给这一类动作的选项排好序：主人常用的那项排第一并标出来。

    preferred：记住的习惯（选项键）。为空表示还没有这类习惯，按默认顺序。
    """
    options = base_options(category)
    if not preferred:
        return options
    index = next((i for i, item in enumerate(options) if item["key"] == preferred), -1)
    if index < 0:
        return options
    if index == 0:
        # 本来就在第一位，也标出来——主人看得见"这是按你的习惯排的"。
        first = dict(options[0])
        first["recommended"] = True
        first["hint"] = f"{first['hint']}（按你上次的习惯排在最前）"
        return [first] + [dict(item) for item in options[1:]]
    chosen = dict(options[index])
    chosen["recommended"] = True
    chosen["hint"] = f"{chosen['hint']}（按你上次的习惯排在最前）"
    rest = [dict(item) for i, item in enumerate(options) if i != index]
    return [chosen] + rest


def option_for(category: str, key: str, preferred: str = "") -> dict[str, Any] | None:
    """按选项键找出那一项（供后台把界面点的选项翻译成结论）。"""
    for item in ordered_options(category, preferred):
        if item["key"] == key:
            return item
    return None


def options_for_request(tools: Sequence[str], preferred: str = "") -> list[dict[str, Any]]:
    """一条待批请求（可能含多个动作）该给哪些选项。"""
    return ordered_options(category_of_items(tools), preferred)


__all__ = [
    "ALLOW_ONCE", "ALLOW_REMEMBER", "DENY",
    "CATEGORY_WRITE", "CATEGORY_READ", "CATEGORY_NETWORK", "CATEGORY_EXTERNAL",
    "CATEGORY_SHELL", "CATEGORY_DELEGATE", "CATEGORY_OTHER",
    "base_options", "category_of", "category_of_items", "option_for", "options_for_request",
    "ordered_options",
]
