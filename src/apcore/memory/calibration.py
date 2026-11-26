"""token 估算校准：用模型报回来的真实用量修正我们的字符估算。

背景：预算是硬闸门——估小了，该压的时候没压，载荷会被接口拒；
估大了，提前压缩，白丢上下文。我们的估算本来就是按字符猜的
（中文按 1.2 字/token，其余按 3.5 字符/token），实测下来整体高估约 2 倍，
而且完全没算接口的固定开销。

实测（MiniMax，真实接口）：

    载荷            我们的估算     真实 token     比例
    41 字中文            50           225         4.5
    820 字中文           990           662         0.67
    2460 字中文         2960          1582         0.53
    5280 字英文         1520          1103         0.73

拟合出来是"固定开销 + 每字成本"两段，不是简单的倍数关系：

    真实 token ≈ 固定开销(约 200) + 斜率 × 我们的估算

所以这里用**一次项 + 二次项**两个参数来校准，而不是一个乘数。
只学斜率会漏掉固定开销；只用乘数会把小载荷估得偏高。

两条边界，务必守住：

1. **只影响"估算值"，不影响"内容"。** 校准改的是我们认为这段文字值多少 token，
   不会改动任何一条消息本身。压缩红线（归档、逐字保真）不受影响。
2. **系数只用来做预算决策。** 压缩前后的 token 数字会随本机校准状态浮动，
   但评测的通过与否只看内容（红线、可见性），不看 token 数字，基线结论不受影响。

已知限制：不同模型的分词器不同，所以系数按模型分别记；
没指定模型时用"按样本数加权的平均"，属于近似。
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

# 没有样本时的默认状态：等于不校准。
DEFAULT_SLOPE = 1.0
DEFAULT_OFFSET = 0.0
# 斜率上下限：低于 0.2 说明估算口径错了，高于 3 同理。
MIN_SLOPE = 0.2
MAX_SLOPE = 3.0
# 固定开销上限：超过这个数多半是统计口径错了，不是模型真的那么贵。
MAX_OFFSET = 4000.0
# 小载荷不学：几十个 token 的样本误差占比太大，会把系数带偏。
MIN_SAMPLE_TOKENS = 200
STATE_FILE = "token_calibration.json"

# 离线标记：假模型回传的用量是脚本里写死的数字，不能参与校准。
OFFLINE_FLAG = "apcore_offline"


def is_offline_sample(message: Any) -> bool:
    """这条回话的用量是不是离线假数字。

    判据是回话自带的标记（`response_metadata["apcore_offline"]`），
    而不是模型名字——名字会撞，标记是模型自己声明的"我的用量不可信"。
    """
    meta = getattr(message, "response_metadata", None) or {}
    if isinstance(meta, dict) and meta.get(OFFLINE_FLAG):
        return True
    return bool(getattr(message, OFFLINE_FLAG, False))


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


@dataclass
class Calibration:
    """单个模型的校准：真实 token ≈ offset + slope × 我们的估算。

    存的是累加量（Σx、Σy、Σxy、Σx²），不是拟合结果——
    这样跨进程还能继续攒样本重新拟合，也不用把历史样本全存下来。

    拟合用最小二乘（能同时拟合出固定开销和斜率），
    但最小二乘在"样本规模都差不多"时是不稳的（分母趋零，斜率能跑出负数）。
    所以加了护栏：样本规模拉开差距才用最小二乘，否则退回"按总量比例估"
    （斜率 = Σ真实/Σ估算，固定开销记 0）。退回时估算会偏保守（偏大），
    对闸门来说这是安全的方向。
    """

    samples: int = 0
    sum_x: float = 0.0
    sum_y: float = 0.0
    sum_xy: float = 0.0
    sum_x2: float = 0.0
    min_x: float = 0.0
    max_x: float = 0.0
    last_actual: int = 0
    last_estimated: int = 0
    updated_at: str = ""

    # ---------------------------------------------------------------- 拟合

    @property
    def _spread_ok(self) -> bool:
        """样本规模是否拉开了差距（拉开才拟合得出固定开销）。"""
        if self.samples < 2 or self.max_x <= 0:
            return False
        return (self.max_x - self.min_x) >= 0.25 * self.max_x

    @property
    def slope(self) -> float:
        """每单位估算值对应多少真实 token。"""
        if self.samples <= 0 or self.sum_x <= 0:
            return DEFAULT_SLOPE
        if self.samples == 1:
            return _clamp(self.sum_y / self.sum_x, MIN_SLOPE, MAX_SLOPE)
        if not self._spread_ok:
            # 规模都差不多，拟不出固定开销，按总量比例估（偏保守）
            return _clamp(self.sum_y / self.sum_x, MIN_SLOPE, MAX_SLOPE)
        n = self.samples
        denom = n * self.sum_x2 - self.sum_x * self.sum_x
        if abs(denom) < 1e-9:
            return _clamp(self.sum_y / self.sum_x, MIN_SLOPE, MAX_SLOPE)
        slope = (n * self.sum_xy - self.sum_x * self.sum_y) / denom
        if slope <= 0:
            # 拟合出负斜率说明样本互相矛盾，退回比例估
            return _clamp(self.sum_y / self.sum_x, MIN_SLOPE, MAX_SLOPE)
        return _clamp(slope, MIN_SLOPE, MAX_SLOPE)

    @property
    def offset(self) -> float:
        """固定开销：接口自己的提示词与消息框架带来的开销。"""
        if self.samples < 2 or not self._spread_ok:
            return DEFAULT_OFFSET
        n = self.samples
        offset = (self.sum_y - self.slope * self.sum_x) / n
        return _clamp(offset, 0.0, MAX_OFFSET)

    # ---------------------------------------------------------------- 采样

    def observe(self, actual: int, estimated: int) -> bool:
        """吃进一条真实用量。返回是否采纳。

        actual：模型接口报告的 input_tokens。
        estimated：我们当时对同一份载荷的**未校准**估算。
        """
        if actual <= 0 or estimated < MIN_SAMPLE_TOKENS:
            return False
        x = float(estimated)
        y = float(actual)
        self.samples += 1
        self.sum_x += x
        self.sum_y += y
        self.sum_xy += x * y
        self.sum_x2 += x * x
        if self.samples == 1:
            self.min_x = self.max_x = x
        else:
            self.min_x = min(self.min_x, x)
            self.max_x = max(self.max_x, x)
        self.last_actual = int(actual)
        self.last_estimated = int(estimated)
        self.updated_at = datetime.now().isoformat(timespec="seconds")
        return True

    # ---------------------------------------------------------------- 存档

    def as_dict(self) -> dict[str, Any]:
        return {
            "slope": round(self.slope, 4),
            "offset": round(self.offset, 2),
            "samples": self.samples,
            "last_actual": self.last_actual,
            "last_estimated": self.last_estimated,
            "updated_at": self.updated_at,
            "sum_x": self.sum_x,
            "sum_y": self.sum_y,
            "sum_xy": self.sum_xy,
            "sum_x2": self.sum_x2,
            "min_x": self.min_x,
            "max_x": self.max_x,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Calibration":
        def _num(key: str) -> float:
            try:
                return float(data.get(key, 0) or 0)
            except (TypeError, ValueError):
                return 0.0

        return cls(
            samples=int(data.get("samples", 0) or 0),
            sum_x=_num("sum_x"),
            sum_y=_num("sum_y"),
            sum_xy=_num("sum_xy"),
            sum_x2=_num("sum_x2"),
            min_x=_num("min_x"),
            max_x=_num("max_x"),
            last_actual=int(data.get("last_actual", 0) or 0),
            last_estimated=int(data.get("last_estimated", 0) or 0),
            updated_at=str(data.get("updated_at", "")),
        )


@dataclass
class CalibrationState:
    """所有模型的校准，外加"当前模型"指针。"""

    models: dict[str, Calibration] = field(default_factory=dict)
    current_model: str = ""

    def _cal(self, model: str) -> Calibration | None:
        if model and model in self.models:
            return self.models[model]
        if self.current_model and self.current_model in self.models:
            return self.models[self.current_model]
        return None

    def slope_for(self, model: str = "") -> float:
        """某个模型该用的斜率；没学过就退回按样本数加权的平均。"""
        cal = self._cal(model)
        if cal is not None:
            return cal.slope
        total = sum(c.samples for c in self.models.values())
        if total <= 0:
            return DEFAULT_SLOPE
        return sum(c.slope * c.samples for c in self.models.values()) / total

    def offset_for(self, model: str = "") -> float:
        """某个模型该用的固定开销。"""
        cal = self._cal(model)
        if cal is not None:
            return cal.offset
        total = sum(c.samples for c in self.models.values())
        if total <= 0:
            return DEFAULT_OFFSET
        return sum(c.offset * c.samples for c in self.models.values()) / total

    def observe(self, actual: int, estimated: int, model: str = "") -> bool:
        key = model or "default"
        cal = self.models.get(key)
        if cal is None:
            cal = Calibration()
            self.models[key] = cal
        accepted = cal.observe(actual, estimated)
        if accepted:
            self.current_model = key
        return accepted

    def as_dict(self) -> dict[str, Any]:
        return {
            "current_model": self.current_model,
            "models": {k: v.as_dict() for k, v in self.models.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CalibrationState":
        models = {
            str(k): Calibration.from_dict(v)
            for k, v in (data.get("models") or {}).items()
            if isinstance(v, dict)
        }
        return cls(
            models=models,
            current_model=str(data.get("current_model", "") or ""),
        )


# 可重入：observe() 持锁期间会调 load()，普通 Lock 会自己把自己锁死。
_LOCK = threading.RLock()
# 缓存：路径变了（换了 AP_HOME）就重新读，避免测试之间串味。
_CACHE: tuple[Path, CalibrationState] | None = None


def state_path() -> Path:
    """校准文件的位置。"""
    from ..settings import ensure_home

    return ensure_home() / "state" / STATE_FILE


def load(*, force: bool = False) -> CalibrationState:
    """读校准状态（带进程内缓存）。"""
    global _CACHE
    path = state_path()
    with _LOCK:
        if not force and _CACHE is not None and _CACHE[0] == path:
            return _CACHE[1]
        data: dict[str, Any] = {}
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    data = raw
            except (json.JSONDecodeError, OSError):
                data = {}
        state = CalibrationState.from_dict(data)
        _CACHE = (path, state)
        return state


def save(state: CalibrationState) -> None:
    """落盘。"""
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(state.as_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def slope(model: str = "") -> float:
    """当前该用的斜率。"""
    try:
        return load().slope_for(model)
    except Exception:  # noqa: BLE001  校准失败不能影响主流程
        return DEFAULT_SLOPE


def offset(model: str = "") -> float:
    """当前该用的固定开销。"""
    try:
        return load().offset_for(model)
    except Exception:  # noqa: BLE001  校准失败不能影响主流程
        return DEFAULT_OFFSET


def observe(actual: int, estimated: int, model: str = "") -> bool:
    """记录一条真实用量并更新校准。返回是否采纳。"""
    try:
        with _LOCK:
            state = load()
            accepted = state.observe(actual, estimated, model)
            if accepted:
                save(state)
            return accepted
    except Exception:  # noqa: BLE001  校准失败不能影响主流程
        return False


def reset() -> None:
    """清掉进程内缓存（测试用）。"""
    global _CACHE
    with _LOCK:
        _CACHE = None
