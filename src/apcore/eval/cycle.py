"""评测周期：随着真实使用积累，自动决定"什么时候该再跑一轮评测"。

为什么要有这个机制：
- 评测集是活的。用户在本平台真干活的对话会被陆续收进样本库，
  样本库会一天天变大。
- 但评测不会自己跑。攒了一堆新样本却没人想起来跑评测，等于没攒——
  这正是"自动吸收真实对话"这件事最容易半途而废的地方。
- 所以这里给一条明确的规则：**新够格样本攒够 N 条**，或者
  **距上次评测超过 M 天**，就该再跑一轮。阈值写在 `config/eval.yaml`，
  不写死在代码里：口径要能随时调，也要说得清凭什么该跑。

跑完之后：
- 与回归基线对照（红线退化 = 失败；可见性下降 = 只提示）；
- 记下这一轮跑到哪儿了（时间、样本数、够格的真实样本数），
  下一轮才知道"又新攒了多少条"。

**谁来触发**：这个机制本身不自带定时器——它是一道闸，闸是好的，
但要有人（或计划任务）去推。可行的做法是把
`ap eval cycle --run` 挂到系统计划任务上，每隔一段时间推一次；
不想自动化的人，隔一阵手动跑一次也一样。

状态存在哪儿：当前租户的 `state/eval_cycle.json`（运行产物，不进版本管理）。
按租户存：不同租户的使用量不同，"攒了多少条"本来就该各算各的。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .intake import assess_case


@dataclass(frozen=True)
class CyclePolicy:
    """评测周期的触发条件。

    阈值来自配置，不写死：口径要能随时调，报告里也得说得清凭什么该跑。
    """

    # 攒够多少条新的够格真实样本，就该再跑一轮评测
    trigger_new_samples: int = 10
    # 距上次评测超过多少天，也该再跑一轮（任一条件满足即触发）
    interval_days: int = 14

    @classmethod
    def from_config(cls, config: dict[str, Any] | None = None) -> "CyclePolicy":
        from ..settings import load_eval_config

        raw = dict((config or load_eval_config()).get("auto_eval", {}) or {})
        defaults = cls()

        def _int(key: str) -> int:
            try:
                return int(raw.get(key, getattr(defaults, key)))
            except (TypeError, ValueError):
                return int(getattr(defaults, key))

        return cls(
            trigger_new_samples=_int("trigger_new_samples"),
            interval_days=_int("interval_days"),
        )


@dataclass
class CycleState:
    """上一次评测跑到哪儿了。

    `last_real_count` 是关键：它记着上次评测时够格的真实样本有多少条，
    这一轮拿它一减，就知道"又新攒了多少"。
    """

    last_run_at: str = ""
    last_sample_count: int = 0
    last_real_count: int = 0
    last_passed: bool = True

    @property
    def ever_ran(self) -> bool:
        return bool(self.last_run_at)


@dataclass
class CycleDecision:
    """该不该现在跑一轮评测，以及为什么。

    `reasons` 是给人看的业务说法，不是内部代号。
    """

    due: bool
    reasons: list[str] = field(default_factory=list)
    new_samples: int = 0
    days_since_last: float | None = None
    sample_count: int = 0
    real_count: int = 0
    # 状态库里够格、但还没收进样本库的对话数。跑一轮之前会先自动收录。
    pending: int = 0

    @property
    def summary(self) -> str:
        return "；".join(self.reasons)


# ---------------------------------------------------------------- 状态读写


def state_path() -> Path:
    """当前租户的评测周期状态文件（运行产物）。"""
    from ..settings import get_settings

    return get_settings().tenant_home / "state" / "eval_cycle.json"


def load_state(path: Path | None = None) -> CycleState:
    """读上一次评测的状态（没有就当没跑过）。"""
    target = path or state_path()
    if not target.exists():
        return CycleState()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return CycleState()
    if not isinstance(data, dict):
        return CycleState()
    return CycleState(
        last_run_at=str(data.get("last_run_at", "") or ""),
        last_sample_count=int(data.get("last_sample_count", 0) or 0),
        last_real_count=int(data.get("last_real_count", 0) or 0),
        last_passed=bool(data.get("last_passed", True)),
    )


def save_state(state: CycleState, path: Path | None = None) -> Path:
    """记下这一轮评测跑到哪儿了。"""
    target = path or state_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "last_run_at": state.last_run_at,
        "last_sample_count": state.last_sample_count,
        "last_real_count": state.last_real_count,
        "last_passed": state.last_passed,
    }
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return target


# ---------------------------------------------------------------- 样本计数


def count_samples() -> tuple[int, int]:
    """数一数样本库现在有多少条样本、多少条够格的真实样本。

    返回 (样本总数, 够格的真实样本数)。
    - 样本总数：合成 + 人工入库 + 自动收录，够格的都算。
    - 真实样本：来自人工入库或自动收录的（不是合成的），
      且按够格判据算下来是够格的。

    不够格的样本不计数：它们不参与评测统计，拿它们凑"新攒了多少"是自欺欺人。

    **这里数的是"已经收进样本库的"**。状态库里还没收的够格对话不在内——
    那一部分由 `count_pending_real` 数，两边合起来才是"主人真干了多少活"。
    """
    from . import cases as case_mod

    total = 0
    real = 0
    for case in case_mod.synthetic_cases() + case_mod.load_all_cases():
        verdict = assess_case(case)
        if not verdict.ok:
            continue
        total += 1
        if case.source in ("real", "auto"):
            real += 1
    return total, real


def count_pending_real(store=None) -> int:
    """状态库里够格、但还没收进样本库的对话有多少条。

    为什么单列一个数：
    - "你真干了多少活"这件事，第一手证据在状态库里，不在样本库里；
    - 样本库是评测用的产物，主人可能还没来得及点"收录"；
    - 只看样本库，就会得出"主人干了很多活却一条没攒"的结论。

    这里只读状态库，不写盘：主人问"我攒够了吗"，不该顺手改他的样本库。
    """
    from . import cases as case_mod

    return len(case_mod.pending_real_threads(store=store))


def survey(store=None) -> tuple[int, int, int]:
    """一次把三件事数清楚：(样本库够格样本数, 够格的真实对话总数, 其中还没收进样本库的条数)。

    "够格的真实对话总数" = 已入库的够格真实样本 + 状态库里还没收的够格对话。
    这才是"随使用自迭代"这把尺子该量的东西：主人在本平台真干活的量，
    与他有没有想起来点"收录"无关。
    """
    total, real = count_samples()
    pending = count_pending_real(store=store)
    return total, real + pending, pending


# ---------------------------------------------------------------- 触发判定


def _days_since(timestamp: str) -> float | None:
    """距某个时间点过了多少天（算不出来就返回 None）。"""
    if not timestamp:
        return None
    text = str(timestamp).strip().replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    delta = datetime.now(timezone.utc) - moment
    return round(delta.total_seconds() / 86400.0, 2)


def decide(
    policy: CyclePolicy | None = None,
    state: CycleState | None = None,
    samples: tuple[int, int] | None = None,
    pending: int = 0,
) -> CycleDecision:
    """判断现在该不该再跑一轮评测。

    触发条件（任一满足即触发）：
    - 新攒的够格真实样本 ≥ 阈值；
    - 距上次评测 ≥ 间隔天数。

    没跑过评测时：只要样本库里有真实样本就该跑第一次。

    `samples` 是 (样本库够格样本数, 够格的真实对话总数)；
    "真实对话总数"含状态库里还没收进样本库的那部分——
    主人在本平台真干了活，就该被这把尺子量到，跟他有没有想起来点"收录"无关。

    `pending` 是"还没收进样本库的够格对话数"，只用来把话说清楚。
    """
    pol = policy or CyclePolicy.from_config()
    st = state if state is not None else load_state()
    if samples is not None:
        total, real = samples
    else:
        total, real, pending = survey()

    new_samples = max(0, real - st.last_real_count) if st.ever_ran else real
    days = _days_since(st.last_run_at)

    reasons: list[str] = []
    due = False

    # 攒够没有：阈值是同一把尺子，第一次跑也不例外
    if new_samples >= pol.trigger_new_samples:
        due = True
        if st.ever_ran:
            reasons.append(
                f"又攒了 {new_samples} 条够格的真实样本"
                f"（到 {pol.trigger_new_samples} 条该跑一轮）"
            )
        else:
            reasons.append(
                f"还没跑过评测，已经攒了 {new_samples} 条够格的真实对话"
                f"（到 {pol.trigger_new_samples} 条该跑一轮）"
            )

    # 隔太久没跑：也该跑一轮
    if days is not None and days >= pol.interval_days:
        due = True
        reasons.append(
            f"距上次评测过了 {days:g} 天（到 {pol.interval_days} 天该跑一轮）"
        )

    if not due:
        if not st.ever_ran:
            reasons.append(
                f"还不该跑：还没跑过评测，已经攒了 {new_samples} 条够格的真实对话"
                f"（到 {pol.trigger_new_samples} 条才跑第一轮）"
            )
        else:
            reasons.append(
                f"还不该跑：又攒了 {new_samples} 条"
                f"（到 {pol.trigger_new_samples} 条才跑），"
                f"距上次评测 {days if days is not None else '—'} 天"
                f"（到 {pol.interval_days} 天才跑）"
            )

    return CycleDecision(
        due=due,
        reasons=reasons,
        new_samples=new_samples,
        days_since_last=days,
        sample_count=total,
        real_count=real,
        pending=pending,
    )


def mark_run(state: CycleState, *, passed: bool, samples: tuple[int, int]) -> CycleState:
    """跑完一轮，记下新的状态。"""
    total, real = samples
    return CycleState(
        last_run_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        last_sample_count=total,
        last_real_count=real,
        last_passed=passed,
    )
