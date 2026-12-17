"""文件不存在时，责任归谁（所有者 2026-12-17 裁决三）。

**口径**：

| 谁指定了这个路径 | 文件不存在时怎么办 |
| --- | --- |
| **人**（用户在话里点名的文件、材料、附件） | **交给用户决定**——不静默改路径、不静默跳过 |
| **执行过程中自己指定的**（模型自己挑的路径、写方案时定的路径） | **产品自己修**——改路径或跳过，不停下来问人 |

怎么判断"谁指定的"：看**用户这一轮说的话里有没有提过这个路径**
（`extract_paths` 抽出路径形状的片段），由主图登记到运行上下文，
工具层读文件时据此判断。

**为什么不让工具层一律自己修**：人点名要读的文件读不到，多半是路径写错了
或者文件不在——那是**人要确认的事**，产品替他猜一个别的文件，就是在替人做决定。
而模型自己挑的路径读不到，多半是路径写错、目录层级不对——那是产品自己能修的。
"""
from __future__ import annotations

import re

#: 路径形状：带分隔符且有扩展名，或者盘符开头的绝对路径。
_PATH = re.compile(
    r"(?:[A-Za-z]:[\\/][^\s，。；：、\"'（）()]+)"
    r"|(?:[^\s，。；：、\"'（）()]*[\\/][^\s，。；：、\"'（）()]+)"
    r"|(?:[^\s，。；：、\"'（）()]+\.(?:md|txt|csv|json|ya?ml|pdf|docx?|xlsx?|pptx?|png|jpe?g|html|py|js|ts|tsx|jsx|go|rs|java|sql|sh|log))",
    re.IGNORECASE,
)


def extract_paths(text: str) -> tuple[str, ...]:
    """从用户的话里抽出"像路径"的片段（按出现顺序，不重复）。

    抽得粗一点没关系：多抽到的路径只是让"这是人指定的"这条判断更保守，
    少抽到才会把人的文件当成模型自己挑的。
    """
    out: list[str] = []
    for match in _PATH.finditer(str(text or "")):
        value = match.group(0).strip().strip("。，、；：")
        if not value or value in out:
            continue
        out.append(value)
    return tuple(out)


def looks_human_specified(path: str, human_paths: tuple[str, ...] | list[str]) -> bool:
    """这个路径是不是人点名指定的。

    判法（从松到紧）：完全一样 → 结尾一样（同一个文件名）→ 同名忽略大小写
    → 一个是另一个的后缀（相对路径 vs 绝对路径）。
    """
    target = str(path or "").strip().replace("\\", "/").lower()
    if not target:
        return False
    name = target.rsplit("/", 1)[-1]
    for raw in human_paths or ():
        candidate = str(raw or "").strip().replace("\\", "/").lower()
        if not candidate:
            continue
        if candidate == target:
            return True
        if candidate.rsplit("/", 1)[-1] == name and name:
            return True
        if candidate.endswith("/" + target) or target.endswith("/" + candidate):
            return True
    return False


__all__ = ["extract_paths", "looks_human_specified"]
