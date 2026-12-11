"""流水线配置：本地 / GitHub Actions 一个开关。

开关语义
--------
``CI_MODE=local``（默认）
    在开发机上跑。跑不了的阶段（例如本机没装静态扫描工具且装不上）记为
    ``跳过``，不当作失败——本机流水线是用来帮开发者早发现问题的，
    不该因为环境不齐就把人堵住。

``CI_MODE=github``
    在托管的运行器上跑，作为 PR 门禁。此时跑不了的阶段记为 ``失败``：
    门禁上"没跑"和"跑过"必须分得开，否则就等于没门禁。

两种模式跑的是同一批检查、同一套判定口径，区别只在"跑不了"怎么记。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

MODE_ENV = "CI_MODE"
MODE_ENV_ALIAS = "ONE_AGENT_CI_MODE"

MODE_LOCAL = "local"
MODE_GITHUB = "github"
MODES = (MODE_LOCAL, MODE_GITHUB)

# 允许的别名：写 ``actions`` / ``ci`` 也认，都指托管运行器那一边。
_MODE_ALIASES = {
    MODE_LOCAL: MODE_LOCAL,
    "local": MODE_LOCAL,
    MODE_GITHUB: MODE_GITHUB,
    "github": MODE_GITHUB,
    "actions": MODE_GITHUB,
    "github-actions": MODE_GITHUB,
    "remote": MODE_GITHUB,
}


class ModeError(ValueError):
    """开关取值不对。"""


@dataclass(frozen=True)
class CIConfig:
    """一次流水线运行的配置。"""

    mode: str = MODE_LOCAL
    repo_root: Path = field(default_factory=Path.cwd)
    fail_fast: bool = False
    selected_stages: tuple[str, ...] = ()
    json_report: Path | None = None

    @property
    def is_github(self) -> bool:
        """是否按托管运行器那套口径跑。"""
        return self.mode == MODE_GITHUB

    @property
    def strict(self) -> bool:
        """跑不了的阶段算失败（只有托管模式才是）。"""
        return self.is_github

    @property
    def stage_timeout_s(self) -> int:
        """单个阶段的墙钟上限（秒）。托管模式更紧。"""
        return 1800 if self.is_github else 3600


def normalize_mode(raw: str) -> str:
    """把开关取值规范化；认不出来就报错，不猜。"""
    key = (raw or "").strip().lower()
    if not key:
        return MODE_LOCAL
    if key in _MODE_ALIASES:
        return _MODE_ALIASES[key]
    raise ModeError(
        f"CI 模式认不出来：{raw!r}。可用取值：{MODE_LOCAL}（默认）或 {MODE_GITHUB}。"
    )


def resolve_mode(env: dict[str, str] | None = None) -> str:
    """从环境变量读开关。

    优先读 ``CI_MODE``；没设就读别名 ``ONE_AGENT_CI_MODE``；两个都没设就是本地。
    """
    source = os.environ if env is None else env
    for name in (MODE_ENV, MODE_ENV_ALIAS):
        raw = source.get(name)
        if raw is not None and raw.strip():
            return normalize_mode(raw)
    return MODE_LOCAL


def describe_switch() -> str:
    """给人看的一句话：这个开关现在在哪。"""
    mode = resolve_mode()
    where = "GitHub Actions 托管运行器" if mode == MODE_GITHUB else "本机"
    return (
        f"CI 模式：{mode}（{where}）。"
        f"改 {MODE_ENV}=github 切到托管运行器，"
        f"{MODE_ENV}=local 切回本机；不设就是本机。"
    )
