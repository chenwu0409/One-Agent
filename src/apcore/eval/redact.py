"""脱敏：把真实对话里的敏感信息换掉，让样本能进版本管理。

要盖住的东西（按危险程度）：
- API 密钥、令牌、Authorization 头
- 32 位以上的十六进制串（可能是 hash / token / 密钥）
- 邮箱地址
- 用户主目录路径（会暴露账号名和本机目录结构）
- 形如 `api_key=xxx` 的赋值

替换用占位符 `<KEY>` `<HEX>` `<EMAIL>` `<HOME>`，同一类内容统一替换，
这样样本之间仍然可比对（"这里原来有个密钥"这件事本身保住了）。

注意：脱敏是"把不该留的抹掉"，不是"把该留的抹掉"。证据指针里的
`file:line`、`commit sha`、错误码要原样保留——评测集要盯的就是它们。
"""
from __future__ import annotations

import re
from typing import Any, Callable, Iterable, Sequence

# 40 位小写十六进制是 git commit sha，属于证据指针，要原样保留
_GIT_SHA_LEN = 40


def _redact_hex(match: re.Match[str]) -> str:
    token = match.group()
    if len(token) == _GIT_SHA_LEN and token.islower():
        return token  # commit sha：留���
    return "<HEX>"


# 顺序有讲究：先盖掉"赋值语句"这种带上下文的，再盖裸密钥，
# 否则 `MINIMAX_API_KEY=sk-xxx` 只会剩一个 `sk-xxx`。
_RULES: list[tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]]] = [
    # Authorization / Bearer
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._\-]{8,}"), r"\1 <TOKEN>"),
    # api_key / apikey / secret / token 赋值
    (
        re.compile(
            r"(?i)([\"']?\b(?:api[_-]?key|apikey|secret|access[_-]?token|auth[_-]?token)"
            r"[\"']?\s*[:=]\s*[\"']?)([^\s\"',;}\]]{6,})"
        ),
        r"\1<KEY>",
    ),
    # 环境变量形式（值已经是占位符的就不重复匹配）
    (
        re.compile(
            r"(?i)\b([A-Z][A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD))\s*=\s*(?!<KEY>)\S+"
        ),
        r"\1=<KEY>",
    ),
    # sk- 开头的密钥
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), "<KEY>"),
    # JWT
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"), "<TOKEN>"),
    # 长十六进制（commit sha 除外）
    (re.compile(r"\b[0-9a-fA-F]{32,}\b"), _redact_hex),
    # 邮箱
    (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "<EMAIL>"),
    # 用户主目录
    (re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"']+"), "<HOME>"),
    (re.compile(r"/(?:home|Users)/[^/\s\"']+"), "<HOME>"),
]

# 这些是不该被抹掉的：评测集要盯住它们是不是逐字活着
_KEEP_PATTERNS = (
    re.compile(r"\b[0-9a-f]{7,40}\b"),   # commit sha
    re.compile(r"\b\d+:\d+\b"),          # 行号
)


def redact_text(text: str) -> str:
    """对一段文本脱敏。空文本原样返回。"""
    if not text:
        return text
    out = text
    for pattern, repl in _RULES:
        out = pattern.sub(repl, out)
    return out


def redact_value(value: Any) -> Any:
    """对任意结构脱敏（dict / list / 标量）。"""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {redact_text(str(k)): redact_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(v) for v in value]
    return value


def redact_messages(messages: Iterable[Any]) -> list[Any]:
    """对消息列表脱敏。保留角色、顺序与结构，只动文本内容。"""
    out: list[Any] = []
    for m in messages:
        content = getattr(m, "content", m)
        if isinstance(content, str):
            new_content: Any = redact_text(content)
        elif isinstance(content, list):
            new_content = redact_value(content)
        else:
            new_content = content
        tool_calls = getattr(m, "tool_calls", None)
        new_calls = redact_value(tool_calls) if tool_calls else None
        out.append(
            {
                "type": getattr(m, "type", "human"),
                "content": new_content,
                "name": getattr(m, "name", None),
                "tool_call_id": getattr(m, "tool_call_id", None),
                "tool_calls": new_calls,
            }
        )
    return out


def looks_sensitive(text: str) -> bool:
    """判断一段文本里是否还有没脱干净的敏感信息（自检用）。"""
    if not text:
        return False
    for pattern, repl in _RULES:
        hit = pattern.search(text)
        if not hit:
            continue
        if callable(repl):
            # commit sha 会被"保留"，不算残留敏感信息
            if repl(hit) == hit.group():
                continue
        return True
    return False


def scan(texts: Sequence[str]) -> list[str]:
    """返回仍然含敏感信息的条目（自检用）。"""
    return [t[:80] for t in texts if looks_sensitive(t)]
