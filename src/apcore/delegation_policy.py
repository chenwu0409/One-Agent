"""派子 Agent 的口径（所有者 2026-12-17 裁决一，2026-12-17 晚改写）。

**结论：要不要派，由 Agent 自己按触发条件判断。**

所有者原话：「我不认为开子 Agent 是要给到用户来决定的，而是 Agent 自己来决定，
有之前我们探讨过的几个触发条件。」——所以这不是一个交给用户的开关，
界面里也没有这个开关；决定权在 Agent，**触发条件**每轮都写进系统层。

四条口径：

1. **Agent 自判**——按触发条件判断：能拆成独立、边界清楚、能单独验证的子任务
   （或者其中一块要查很多资料、自己做会撑爆），就派；整件事小到一步做完、
   派出去反而更慢、关键信息只在手上，就不派；
2. **选项必须真的在**——没有委派工具的那一轮，"该派就派"就是空话；
3. **用户明说就照办**——用户说"不要派子 Agent"就不派，说"要派"就得派；
   这是**服从用户的要求**，不是把决定权交出去；
4. **派哪个角色从受控选项目录里选**（契约 v48 第四十七节）——不许临场拼角色。

判断"用户明说"靠**这句话本身**：看用户这句话里有没有"派／开／用子 Agent"，
以及前面有没有否定词（不要、别、不用、不想……）。否定在前＝不许派；
肯定在前＝要派。都没说＝Agent 自己按触发条件判断。
"""
from __future__ import annotations

import re

#: 没有用户明说：由 **Agent 自己按触发条件判断**。
MODE_AUTO = "auto"
#: 用户明说这一轮不要派子 Agent。
MODE_OFF = "off"
#: 用户明说这一轮要派子 Agent。
MODE_ON = "on"

#: "派／开／用子 Agent"这类说法。
_ACTION = re.compile(
    r"(派|开|用|找|起|叫|让|调)(一?个)?\s*(子\s*agent|子\s*智能体|分身|智能体)",
    re.IGNORECASE,
)
#: 否定词：出现在说法前面，就是"不要派"。
_NEGATIONS = (
    "不要", "别", "不用", "不需要", "不希望", "不想", "禁止", "不能",
    "不许", "无需", "不必", "甭", "先不", "暂时不", "没必要",
)
#: 英文说法（OpenCode 用户也可能这么写）。
_EN_OFF = ("don't delegate", "do not delegate", "no delegate", "no subagent",
           "no sub-agent", "without delegating", "don't spawn")
_EN_ON = ("delegate to", "use subagent", "use sub-agent", "spawn a subagent",
          "spawn subagent", "assign to a subagent")


def _compact(text: str) -> str:
    """压掉空白并小写，便于匹配。"""
    return re.sub(r"\s+", "", str(text or "")).lower()


def detect(text: str) -> str:
    """看用户这句话要不要派子 Agent。

    返回 `MODE_ON`（用户要求派）、`MODE_OFF`（用户要求不派）或
    `MODE_AUTO`（用户没说，按默认口径派）。
    """
    raw = str(text or "")
    low = _compact(raw)
    if not low:
        return MODE_AUTO

    # 英文先判：整句匹配，语义更干净（连空白一起比，再比一次去掉空白的）。
    for phrase in _EN_OFF:
        if phrase in low or phrase.replace(" ", "") in low:
            return MODE_OFF
    for phrase in _EN_ON:
        if phrase in low or phrase.replace(" ", "") in low:
            return MODE_ON

    # 中文：逐个看"派／用子 Agent"的说法，前面有没有否定词。
    on = False
    off = False
    for match in _ACTION.finditer(raw):
        before = raw[max(0, match.start() - 8):match.start()]
        negated = any(word in before for word in _NEGATIONS)
        if negated:
            off = True
        else:
            on = True
    if off and not on:
        return MODE_OFF
    if on:
        return MODE_ON
    return MODE_AUTO


def catalog_line() -> str:
    """受控选项目录的一行行说明（模型据此选角色，不许自己拼）。"""
    from .subagents.roles import catalog_text

    return catalog_text()


def note(mode: str) -> str:
    """这一轮的委派口径，写进系统层（每轮都带着）。

    返回空串表示不额外说（不该有的场合别塞内容）。
    """
    if mode == MODE_OFF:
        return (
            "以下是本轮的委派口径（用户这一轮明确说了，照办）：\n"
            "- 用户说了这一轮**不要派子 Agent**：这一轮不许派子 Agent，"
            "自己把这件事做完；\n"
            "- 也不要变相找子 Agent（不通过任何其他工具转手给别的模型做）；\n"
            "- 这一条优先于任何默认口径。"
        )
    if mode == MODE_ON:
        return (
            "以下是本轮的委派口径（用户这一轮明确说了，照办）：\n"
            "- 用户说了这一轮**要派子 Agent**：这一轮要派，"
            "从受控选项目录里选角色再开始做；\n"
            "- 可选角色（不能自己拼角色名）：\n"
            f"{catalog_line()}\n"
            "- 这一条优先于任何默认口径。"
        )
    return (
        "以下是委派口径（每轮都带着）：\n"
        "- **要不要派子 Agent，由你自己判断**——这是一条给你的自主决定，"
        "不是一个交给用户的开关，也没有人在旁边替你按；\n"
        "- **该派的时候（满足任一条就派）**：\n"
        "  - 这件事能拆成几块**互相独立、边界清楚、能单独验证**的活"
        "（例如「把要查的事实分开各查各的」「先把材料读一遍再动手」）；\n"
        "  - 其中一块要查很多资料，**你自己一口气做会把自己撑爆**；\n"
        "  - 几块之间**不互相等**，可以同时做，分开做更快。\n"
        "- **不该派的时候（满足任一条就不派）**：\n"
        "  - 整件事**小到一步就能做完**；\n"
        "  - **派出去反而更慢**（来回交接比自己做还久）；\n"
        "  - 关键信息只在你手上、拆出去就接不上。\n"
        "- 派的时候：角色从受控选项目录里选（不能自己拼角色名）：\n"
        f"{catalog_line()}\n"
        "- 只读角色（reviewer／researcher）自动放行；"
        "会改文件的角色（coder／tester／analyst／writer）要主人点头——"
        "那是授权流程，不影响你要不要派；\n"
        "- 用户明确说了不派或要派，就照用户说的办"
        "（这是**服从用户的要求**，不是把决定权交出去）。"
    )


__all__ = ["MODE_AUTO", "MODE_OFF", "MODE_ON", "catalog_line", "detect", "note"]
