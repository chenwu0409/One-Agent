"""脱敏：把真实对话里的敏感信息换掉，让样本能进版本管理。

要盖住的东西分两层：

**第一层：技术凭据（内置，代码里写死）**
- API 密钥、令牌、Authorization 头
- 32 位以上的十六进制串（可能是 hash / token / 密钥）
- 邮箱地址
- 用户主目录路径（会暴露账号名和本机目录结构）
- 形如 `api_key=xxx` 的赋值

替换用占位符 `<KEY>` `<HEX>` `<EMAIL>` `<HOME>`，同一类内容统一替换，
这样样本之间仍然可比对（"这里原来有个密钥"这件事本身保住了）。

**第二层：业务机密（配置化，`config/redact.yaml`）**
客户名、金额、内部域名这类东西机器认不出来，只能由人把尺子配出来：
- `keywords`：字面量（客户名、品牌、内部代号）→ `<关键词>`
- `patterns`：正则（金额格式、工号格式）→ `<匹配>`
- `domains`：内部域名后缀 → `<域名>`
- `keep`：白名单——命中了也**不脱**（评测集要盯住的证据指针就在这里）

两层都只"把不该留的抹掉"，不"把该留的抹掉"：证据指针里的
`file:line`、`commit sha`、错误码要原样保留——评测集要盯的就是它们。

脱敏时还会记下**命中了哪条规则**，写进样本的备注里：
这样人一看样本就知道"这里原来有个客户名"，不用猜是脱敏脱的还是原文就没有。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable, Iterable, Sequence

# 40 位小写十六进制是 git commit sha，属于证据指针，要原样保留
_GIT_SHA_LEN = 40


def _redact_hex(match: re.Match[str]) -> str:
    token = match.group()
    if len(token) == _GIT_SHA_LEN and token.islower():
        return token  # commit sha：留着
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


# --------------------------------------------------------------------------
# 业务机密规则（配置化）
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class RedactRule:
    """一条配置出来的脱敏规则。"""

    name: str
    kind: str  # keyword / pattern / domain
    pattern: re.Pattern[str]
    replacement: str
    keep_groups: tuple[int, ...] = ()


@dataclass(frozen=True)
class RedactPolicy:
    """一整套脱敏口径：业务规则 + 白名单。"""

    rules: tuple[RedactRule, ...] = ()
    keep: tuple[re.Pattern[str], ...] = ()

    def protects(self, start: int, end: int, text: str) -> bool:
        """这段命中是否被白名单保护（保护了就不脱）。"""
        if not self.keep:
            return False
        for pattern in self.keep:
            for m in pattern.finditer(text):
                if m.start() < end and start < m.end():
                    return True
        return False


def _compile_policy(raw: dict[str, Any]) -> RedactPolicy:
    """把配置编译成规则和白名单。

    编译一次、缓存起来：脱敏每条消息都要跑一遍，重复解析正则太浪费。
    """
    rules: list[RedactRule] = []

    # 注意：规则名**不能**带上被脱掉的内容本身。
    # 备注要写进样本文件并进版本管理——把客户名写进"命中了哪条规则"，
    # 等于脱敏脱了个寂寞。所以关键词与域名只给序号标签。
    for index, item in enumerate(raw.get("keywords") or [], start=1):
        word = str(item).strip()
        if not word:
            continue
        rules.append(
            RedactRule(
                name=f"关键词#{index}",
                kind="keyword",
                pattern=re.compile(re.escape(word), re.IGNORECASE),
                replacement="<关键词>",
            )
        )

    for index, item in enumerate(raw.get("patterns") or [], start=1):
        if isinstance(item, str):
            expr, label, groups = item, "", ()
        elif isinstance(item, dict):
            expr = str(item.get("regex") or item.get("pattern") or "")
            # 只用主人自己起的名字（"金额""工号"）；不给名字就用序号，
            # 绝不把正则原文写进标签——正则里可能藏着不想留的东西。
            label = str(item.get("name") or "")
            raw_groups = item.get("keep_groups") or []
            groups = tuple(int(g) for g in raw_groups)
        else:
            continue
        if not expr:
            continue
        try:
            compiled = re.compile(expr)
        except re.error:
            # 规则写错了不该让整条脱敏链路崩掉——跳过这一条，
            # 其余规则照常生效。写错的规则会在 doctor 里被指出来。
            continue
        rules.append(
            RedactRule(
                name=f"正则#{index}" + (f"（{label}）" if label else ""),
                kind="pattern",
                pattern=compiled,
                replacement="<匹配>",
                keep_groups=groups,
            )
        )

    for index, item in enumerate(raw.get("domains") or [], start=1):
        suffix = str(item).strip().lstrip(".")
        if not suffix:
            continue
        # 后缀匹配：`.internal.corp` 命中 `a.internal.corp`、`internal.corp`
        rules.append(
            RedactRule(
                name=f"域名#{index}",
                kind="domain",
                pattern=re.compile(rf"\b[\w.-]*\.{re.escape(suffix)}\b", re.IGNORECASE),
                replacement="<域名>",
            )
        )

    keep: list[re.Pattern[str]] = []
    for item in raw.get("keep") or []:
        try:
            keep.append(re.compile(str(item)))
        except re.error:
            continue

    return RedactPolicy(rules=tuple(rules), keep=tuple(keep))


@lru_cache
def _policy_cached(key: str) -> RedactPolicy:
    return _compile_policy(json.loads(key))


def load_policy() -> RedactPolicy:
    """读 `config/redact.yaml` 编译出的脱敏口径。"""
    from ..settings import load_redact_config

    raw = load_redact_config() or {}
    key = json.dumps(raw, sort_keys=True, ensure_ascii=False)
    return _policy_cached(key)


def _apply_policy(text: str, policy: RedactPolicy) -> tuple[str, list[str]]:
    """套用配置里的业务规则。返回（脱敏后的文本，命中的规则名）。"""
    hits: list[str] = []
    out = text
    for rule in policy.rules:
        pieces: list[str] = []
        last = 0
        for m in rule.pattern.finditer(out):
            if policy.protects(m.start(), m.end(), out):
                continue
            pieces.append(out[last : m.start()])
            replacement = rule.replacement
            if rule.keep_groups:
                kept = [
                    (m.group(g) or "") for g in rule.keep_groups if m.group(g)
                ]
                if kept:
                    replacement = f"{replacement} " + " ".join(kept)
            pieces.append(replacement)
            last = m.end()
            if rule.name not in hits:
                hits.append(rule.name)
        if not pieces:
            continue
        pieces.append(out[last:])
        out = "".join(pieces)
    return out, hits


# --------------------------------------------------------------------------
# 对外接口
# --------------------------------------------------------------------------


def redact_text_with_hits(
    text: str, policy: RedactPolicy | None = None
) -> tuple[str, list[str]]:
    """脱敏一段文本，并告诉调用方命中了哪几条规则。"""
    if not text:
        return text, []
    pol = policy or load_policy()
    out, hits = _apply_policy(text, pol)
    for pattern, repl in _RULES:
        out = pattern.sub(repl, out)
    return out, hits


def redact_text(text: str, policy: RedactPolicy | None = None) -> str:
    """对一段文本脱敏。空文本原样返回。"""
    out, _hits = redact_text_with_hits(text, policy)
    return out


def redact_value(value: Any, policy: RedactPolicy | None = None) -> Any:
    """对任意结构脱敏（dict / list / 标量）。"""
    if isinstance(value, str):
        return redact_text(value, policy)
    if isinstance(value, dict):
        return {redact_text(str(k), policy): redact_value(v, policy) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(v, policy) for v in value]
    return value


def redact_messages_with_hits(
    messages: Iterable[Any], policy: RedactPolicy | None = None
) -> tuple[list[Any], list[str]]:
    """脱敏消息列表，同时收拢"命中了哪条规则"。"""
    pol = policy or load_policy()
    out: list[Any] = []
    hits: list[str] = []
    for m in messages:
        content = getattr(m, "content", m)
        if isinstance(content, str):
            new_content, found = redact_text_with_hits(content, pol)
            hits.extend(h for h in found if h not in hits)
        elif isinstance(content, list):
            new_content = redact_value(content, pol)
        else:
            new_content = content
        tool_calls = getattr(m, "tool_calls", None)
        new_calls = redact_value(tool_calls, pol) if tool_calls else None
        out.append(
            {
                "type": getattr(m, "type", "human"),
                "content": new_content,
                "name": getattr(m, "name", None),
                "tool_call_id": getattr(m, "tool_call_id", None),
                "tool_calls": new_calls,
            }
        )
    return out, hits


def redact_messages(messages: Iterable[Any], policy: RedactPolicy | None = None) -> list[Any]:
    """对消息列表脱敏。保留角色、顺序与结构，只动文本内容。"""
    out, _hits = redact_messages_with_hits(messages, policy)
    return out


def looks_sensitive(text: str, policy: RedactPolicy | None = None) -> bool:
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
    pol = policy or load_policy()
    for rule in pol.rules:
        for m in rule.pattern.finditer(text):
            if pol.protects(m.start(), m.end(), text):
                continue
            return True
    return False


def scan(texts: Sequence[str]) -> list[str]:
    """返回仍然含敏感信息的条目（自检用）。"""
    return [t[:80] for t in texts if looks_sensitive(t)]
