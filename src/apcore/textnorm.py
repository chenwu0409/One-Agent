"""文本归一化：运行时与评测共用的"一把尺子"。

为什么抽到公共模块：
压缩质量那件事吃过一次亏——运行时判一套、离线评测判另一套，
同一件事两个口径，出了问题说不清是谁的锅。
现在用户约束的检测（运行时）与"这条约束还在不在"（评测）都要判"两段文字是不是同一句"，
那就只能有一把尺子。

归一化做了什么：
- 全角转半角（NFKC）："（）"与"()"视为同一个；
- 空白折叠：换行、多空格、Tab 都算一个空格；
- 英文大小写不敏感：模型自己写路径时可能改大小写；
- 首尾空白去掉。

**证据指针不走这条路**：sha、行号改一个字符就是错，
那种地方仍然逐字比对（见 `eval/judge.py` 的严格模式）。
"""
from __future__ import annotations

import re
import unicodedata

# 摘要卡里给证据指针加的装饰符号（`- `路径``、`**粗体**` 等），归一化时要剥掉
_DECOR = re.compile(r"^[\s\-*>|`]+|[\s`*]+$")


def normalize(text: str) -> str:
    """归一化：全角转半角、去空白、统一小写。"""
    if not text:
        return ""
    out = unicodedata.normalize("NFKC", text)
    out = out.replace(" ", " ")
    out = re.sub(r"\s+", " ", out)
    return out.strip().lower()


def strip_decor(text: str) -> str:
    """剥掉摘要卡给证据指针加的装饰符号。"""
    return _DECOR.sub("", text or "").strip()


def contains(haystack_norm: str, needle: str) -> bool:
    """归一化包含判断。`haystack_norm` 应当已经是归一化过的文本。"""
    n = normalize(needle)
    if not n:
        return False
    return n in haystack_norm


#: 产品自己加在消息上的通道标记（`service._task_text` 拼的），不是用户说的话。
PIPELINE_MARKERS: tuple[str, ...] = (
    "【原话（逐字，不得改写）】",
    "【补齐（事实性缺口，依据已标注）】",
)


def owner_words(text: str) -> str:
    """只留用户自己说的话：去掉产品加的通道标记，以及它自己补齐的那一段。

    约束提升（`memory/promote.py`）与对外视图（`workbench/views.py`）共用这一把尺子：
    标记是产品写的，不是用户说的——既不能当约束入账，也不该出现在客户看到的正文里。
    """
    kept: list[str] = []
    skipping = False
    for line in str(text or "").splitlines():
        stripped = line.strip()
        if stripped in PIPELINE_MARKERS:
            # 补齐块是产品补的事实，不是用户的话：从这里起整段都不要。
            skipping = stripped.startswith("【补齐")
            continue
        if skipping:
            continue
        kept.append(line)
    return "\n".join(kept).strip()


def fingerprint(text: str, length: int = 12) -> str:
    """约束指纹：归一化后的 sha1 前若干位。

    指纹是"这条约束是不是同一条"的判据。放在账本里，
    于是去重不依赖进程内存——重启、换进程、换租户都照样成立。
    """
    import hashlib

    norm = normalize(text)
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:length]
