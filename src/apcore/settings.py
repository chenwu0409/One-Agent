"""全局配置与路径解析。

约定：配置分两层，环境变量管凭证与开关，YAML 管模型与预算。
任何预算数字都不允许写死在代码里。
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

from .release import released_home

#: 项目根：源码目录的上两级（开发期＝仓库根；打包后＝随包源码所在目录）。
PROJECT_ROOT = Path(__file__).resolve().parents[2]

#: 发行版的接入信息文件名（放在用户数据目录里，**绝不进安装包**）。
#:
#: 名字取自《桌面发行与版本纪律契约》第 4 节的数据目录表：
#: 「模型接入信息（密钥） → `.one-agent/credentials`」。
RELEASE_CREDENTIALS_NAME = "credentials"

#: 开发期的接入信息文件名（仓库根的 `.env`——开发者手写、也被人机界面写回）。
DEV_CREDENTIALS_NAME = ".env"


def settings_env_path() -> Path:
    """接入信息（Key）文件的**唯一**位置——读和写都用它，绝不各写各的。

    开发期：**仓库根的 `.env`**（与现状一致，开发者手改也有效）。

    发行版（打包后）：**用户数据目录**下的 `credentials`
    （`%USERPROFILE%\\.one-agent\\credentials`）。

    为什么打包后要换地方（2026-12-21 所有者拍板）：
    装到别人机器上时，程序目录是**程序文件**——升级会被覆盖、卸载会删掉，
    而且密钥混在程序目录里不符合发行纪律
    （「安装包不含密钥」「卸载保留用户数据」）。
    密钥属于**用户的数据**，就该放在用户自己的数据目录里。

    以前为什么读不到：接入信息文件是按**相对路径**找的，
    相对的是**后台进程当时的工作目录**——打包后工作目录变成了安装目录，
    那里根本没有这个文件，于是主人在设置页填的 Key 读不回来。
    现在一律用**绝对路径**，不再靠工作目录去猜。
    """
    if os.environ.get("AP_DISTRIBUTED", "").strip() == "1":
        home = os.environ.get("AP_HOME", "").strip()
        base = Path(home).expanduser().resolve() if home else released_home()
        return base / RELEASE_CREDENTIALS_NAME
    return PROJECT_ROOT / DEV_CREDENTIALS_NAME


#: 上限类字段都设成"不设限"时，图走多少步就停——**跑飞保护**，不是额度上限。
#:
#: 为什么还要留着它：每一步都要落一个断点，一条消息无限循环会把磁盘和费用烧穿。
#: 它比任何合理的额度都高得多（够跑几百次工具调用），只在真的失控时才兜底。
RUNAWAY_STEP_GUARD = 2000


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file_encoding="utf-8", extra="ignore"
    )

    def __init__(self, **values: Any) -> None:
        # 接入信息文件的位置**每次实例化时现算**（开发期与发行版不同），
        # 并且一律用**绝对路径**交给 pydantic——
        # 不再靠「相对路径 + 当前工作目录」去猜（打包后工作目录会变，猜不到）。
        values.setdefault("_env_file", str(settings_env_path()))
        super().__init__(**values)

    # 凭证
    minimax_api_key: str = ""
    minimax_base_url: str = "https://api.minimax.chat/v1"
    dashscope_api_key: str = ""
    dashscope_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    ollama_api_key: str = "ollama"

    # 网页上自定义的 OpenAI 兼容来源
    ap_custom_api_key: str = ""
    ap_custom_base_url: str = ""

    # 付费搜索源（不配 key 就不启用；配了才真的去调）
    # 口径：配了 key ＝主人已经授权花钱；没配的源不计入尝试。
    exa_api_key: str = ""
    tavily_api_key: str = ""
    firecrawl_api_key: str = ""
    parallel_api_key: str = ""
    tinyfish_api_key: str = ""

    # 运行参数
    ap_default_model: str = "m27"
    ap_budget_profile: str = "m27"
    ap_home: str = ""
    ap_trace: int = 1

    # 发行版标志：桌面应用正式启动后台时带上，后台据此把数据目录
    # 放到用户家目录下的 `.one-agent`（开发期不带，仍用仓库里的 .agent）。
    ap_distributed: int = 0

    # 持久化 checkpointer
    ap_state_backend: str = "sqlite"  # sqlite | memory
    ap_state_db: str = ""  # 留空则用 .agent/state/checkpoints.db

    # 评测样本仓库位置。留空则用项目里的 eval/samples/；
    # 自检与回归测试把它指向临时目录，免得污染真实样本库。
    ap_eval_samples_dir: str = ""

    @property
    def project_root(self) -> Path:
        return PROJECT_ROOT

    @property
    def env_file_path(self) -> Path:
        """接入信息（Key）文件的位置——读和写用同一个（见 `settings_env_path()`）。"""
        return settings_env_path()

    @property
    def agent_home(self) -> Path:
        """数据目录根。

        发行版固定用用户家目录下的 `.one-agent`（由后台运行时创建，卸载不删）；
        开发期仍用仓库里的 `.agent`，便于看数据和跑现有回归。
        """
        if self.ap_home:
            return Path(self.ap_home).expanduser().resolve()
        if self.ap_distributed:
            return released_home()
        return self.project_root / ".agent"

    @property
    def eval_samples_dir(self) -> Path:
        """评测样本仓库根目录。

        默认项目里的 `eval/samples/`；自检与回归测试把它指到临时目录，
        这样"自动收录"这条链路可以在临时目录里端到端跑，不碰真实样本库。
        """
        if self.ap_eval_samples_dir:
            return Path(self.ap_eval_samples_dir).expanduser().resolve()
        return self.project_root / "eval" / "samples"

    @property
    def task_db_path(self) -> Path:
        """Business facts database, isolated by the current tenant."""
        return self.state_dir / "task_runtime.sqlite"

    @property
    def state_dir(self) -> Path:
        """持久化状态目录：checkpoint 库 + 审计快照。

        按当前租户分目录——不同租户的状态互不可见（多租户隔离的物理保证）。
        """
        return self.tenant_home / "state"

    @property
    def tenant_home(self) -> Path:
        """当前租户的数据目录。

        默认租户就是 .agent/（旧数据原地不动）；其它租户在 .agent/tenants/<id>/。
        """
        from .tenancy import current_tenant_home

        return current_tenant_home()

    @property
    def state_db_path(self) -> Path:
        """checkpoint 数据库路径。相对路径按项目根解析，绝对路径原样使用。

        分租户：每个租户一个状态库，thread_id 在租户内唯一即可，跨租户天然不串。
        显式配置了 ap_state_db 时只对默认租户生效——那是运维为本机自用指定的路径，
        别的租户仍走自己的目录（否则隔离就漏了）。
        """
        from .tenancy import DEFAULT_TENANT, current_tenant_id

        if self.ap_state_db and current_tenant_id() == DEFAULT_TENANT:
            path = Path(self.ap_state_db).expanduser()
            if path.is_absolute():
                return path
            return (self.project_root / path).resolve()
        return self.state_dir / "checkpoints.db"

    @property
    def trace_enabled(self) -> bool:
        return bool(self.ap_trace)


# 影响 Settings 的环境变量（键 → 字段名）。
# 缓存按这些变量的当前取值分档：换了数据目录（AP_HOME）就该换一份配置，
# 不能继续用上一份——否则后台线程会把东西写到别人的目录里。
_SETTINGS_ENV_KEYS = (
    "AP_HOME",
    "AP_DISTRIBUTED",
    "AP_STATE_DB",
    "AP_STATE_BACKEND",
    "AP_EVAL_SAMPLES_DIR",
    "AP_TRACE",
    "AP_DEFAULT_MODEL",
    "AP_BUDGET_PROFILE",
    "MINIMAX_API_KEY",
    "MINIMAX_BASE_URL",
    "DASHSCOPE_API_KEY",
    "DASHSCOPE_BASE_URL",
    "OLLAMA_API_KEY",
    "OLLAMA_BASE_URL",
    "AP_CUSTOM_API_KEY",
    "AP_CUSTOM_BASE_URL",
    "EXA_API_KEY",
    "TAVILY_API_KEY",
    "FIRECRAWL_API_KEY",
    "PARALLEL_API_KEY",
    "TINYFISH_API_KEY",
)


class _SettingsProvider:
    """全局配置提供者（按环境变量分档缓存）。

    为什么不用简单的 `lru_cache`：
    进程里不只有主线程——后台跑的图、CLI 的自检子进程都会读配置。
    如果配置只缓存一份，而数据目录（AP_HOME）在运行期间被换掉
    （测试换临时目录、运维临时切目录），后来者就会拿到**上一份**配置，
    把本该写进临时目录的东西写进真实目录。
    按环境变量分档后，换目录就一定换配置，写错地方这件事就不再发生。
    """

    def __init__(self) -> None:
        self._cache: dict[tuple[str, ...], Settings] = {}

    def _key(self) -> tuple[str, ...]:
        return tuple(os.environ.get(name, "") for name in _SETTINGS_ENV_KEYS)

    def __call__(self) -> Settings:
        key = self._key()
        found = self._cache.get(key)
        if found is None:
            found = Settings()
            self._cache[key] = found
        return found

    def cache_clear(self) -> None:
        """清掉全部缓存（改了环境变量后可以强制重来一次）。"""
        self._cache.clear()

    def cache_info(self) -> dict[str, int]:
        return {"currsize": len(self._cache)}


get_settings = _SettingsProvider()


def _load_yaml(rel: str) -> dict[str, Any]:
    path = get_settings().project_root / "config" / rel
    if not path.exists():
        raise FileNotFoundError(f"缺少配置文件: {path}")
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@lru_cache
def load_models_config() -> dict[str, Any]:
    return _load_yaml("models.yaml")


@lru_cache
def load_budgets_config() -> dict[str, Any]:
    return _load_yaml("budgets.yaml")


@lru_cache
def load_sandbox_config() -> dict[str, Any]:
    """沙箱规则：工具调用的放行 / 审批 / 拒绝口径。"""
    return _load_yaml("sandbox.yaml")


@lru_cache
def load_tenants_config() -> dict[str, Any]:
    """租户定义：多租户与权限隔离的唯一事实源。"""
    return _load_yaml("tenants.yaml")


@lru_cache
def load_scenarios_config() -> dict[str, Any]:
    """场景配置：一份配置决定这一轮能用哪些能力（作用域层的口径）。"""
    return _load_yaml("scenarios.yaml")


@lru_cache
def load_maef_config() -> dict[str, Any]:
    """MAEF 适配层配置（命令路径、超时）。"""
    return _load_yaml("maef.yaml")


@lru_cache
def load_eval_config() -> dict[str, Any]:
    """评测集配置：真实样本入评测集的"够格"判据。"""
    return _load_yaml("eval.yaml")


@lru_cache
def load_redact_config() -> dict[str, Any]:
    """脱敏规则配置：业务机密白名单（`config/redact.yaml`）。

    内置脱敏挡得住技术凭据（密钥、令牌、邮箱、用户主目录），
    挡不住业务机密——客户名、金额、内部地址这类东西机器认不出来。
    这个文件就是给人写的那把尺子。

    文件位置可以用环境变量 `AP_REDACT_CONFIG` 改（自检与回归测试用，
    这样能拿一份临时规则跑端到端，不动主人配的那份）。
    """
    override = os.environ.get("AP_REDACT_CONFIG", "").strip()
    if override:
        path = Path(override).expanduser()
        if not path.exists():
            return {}
        with path.open("r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    try:
        return _load_yaml("redact.yaml")
    except FileNotFoundError:
        return {}


@lru_cache
def load_mcp_config() -> dict[str, Any]:
    """MCP 服务器接入方式（连哪个服务器、怎么连）。

    文件不存在不算错——没配 MCP 服务器就是没有 MCP 工具，不该让自检挂掉。
    """
    try:
        return _load_yaml("mcp.yaml")
    except FileNotFoundError:
        return {}


def providers_config() -> dict[str, Any]:
    """服务来源目录：provider_key -> {label, base_url, api_key_env, ...}。

    模型条目自己不写 base_url / key 变量时，就到这里取。
    """
    return load_models_config().get("providers", {})


def budget_for(profile: str | None = None) -> dict[str, Any]:
    cfg = load_budgets_config()
    name = profile or get_settings().ap_budget_profile
    budgets = cfg.get("budgets", {})
    if name not in budgets:
        name = cfg.get("default_model", "m27")
    data = dict(budgets[name])
    data["profile"] = name
    return data


def limits() -> dict[str, Any]:
    return load_budgets_config().get("limits", {})


def limit_value(key: str, default: int | None = None) -> int | None:
    """读 `limits` 段里的一个上限字段，按**新口径**解读。

    口径（所有者 2026-12-15 定，见契约 v38 第三十八节）：

    - **正数** = 具体上限（几次）；
    - **0 或负数** = **不设限**（返回 `None`）；
    - 字段没配 = 用默认值（默认 `None`，也就是不设限）。

    为什么统一成 `None`：调用方只要判一次 `is None` 就行，
    不会把"不设限"误当成"上限是 0"（那会把闸门立刻关死）。
    """
    raw = limits().get(key, default)
    try:
        cap = int(raw)
    except (TypeError, ValueError):
        return default
    if cap <= 0:
        return None
    return cap


def tool_cap() -> int | None:
    """一段（主人一条指令内的一段连续工作）最多允许几次工具调用。

    口径：**按轮算，不按整段对话累计**。
    主人每下一条新指令，这笔额度重新算一次——否则第一轮用完的额度
    会把后面每一轮都掐死（表现为"每做一步就得人推一下"）。
    一段用完不收尾，自动开下一段接着做（见 `turn_round_cap` 的总闸门）。

    **默认不设限**（配置里 `max_tool_iterations: 0`）；返回 `None` 就是不设限。
    """
    return limit_value("max_tool_iterations")


def turn_round_cap() -> int | None:
    """主人一条指令内，工具调用总共最多几次（硬闸门）。

    这道闸门管的是"别把机器跑冒烟"：一条指令最多连着做这么多步，
    到线才收尾给阶段性结论，主人回一句话即可接着做。

    **默认不设限**（配置里 `max_tool_rounds_per_turn: 0`）；返回 `None` 就是不设限。
    """
    return limit_value("max_tool_rounds_per_turn")


def conversation_turn_round_cap() -> int | None:
    """对话轮里一条消息的工具调用上限。

    默认**不设限**（配置里 `max_conversation_tool_rounds: 0`）——
    与任务轮一样，要不要设、设多少由所有者说。

    两边都设了数值时，取**较小的那个**：对话轮永远不会比任务轮更宽
    （对话是"回一句话"，任务才是"做成一件事"）。
    有一边不设限时，取另一边定的那一个。
    """
    cap = limit_value("max_conversation_tool_rounds")
    task = turn_round_cap()
    if cap is None:
        return task
    if task is None:
        return cap
    return min(cap, task)


def auto_continue_cap() -> int | None:
    """主人一条指令内，最多自动续跑几次。

    两种续跑都算在这里：模型自己说"还没做完"要接着做；
    一段额度用完自动开下一段。

    **默认不设限**（配置里 `max_auto_continues: 0`）；返回 `None` 就是不设限。
    """
    return limit_value("max_auto_continues")


def tool_failure_threshold() -> int | None:
    """同一个工具连续失败多少次就不再调它。

    0 或负数 = **不设限**（熔断不触发，一直调到成功或被人叫停）。
    """
    return limit_value("tool_failure_threshold", 2)


def model_error_threshold() -> int | None:
    """模型接口连续报错多少次就停本轮。

    0 或负数 = **不设限**（不因为连续报错而停）。
    """
    return limit_value("model_error_threshold", 3)


def repeat_result_threshold() -> int | None:
    """同一个工具、同一组参数，**返回内容完全一样**连续几次就不再调它。

    这是"结果没变化"的那道熔断（契约 v53 第五十三节）：
    失败熔断只看"这次有没有报错"，但真正烧额度的是**没报错、也没变化**——
    2026-12-17 那一轮有 51 次工具返回内容与之前**逐字相同**，
    一次都没"失败"，所以旧熔断一次都没拦住。

    口径：连续返回同样内容达到这个次数后，**下一次同样的调用**直接拦下，
    并告诉模型"结果没变化，换个做法"。

    0 或负数 = **不设限**（不拦）。出厂 2（即同样的结果出现 2 次后，第 3 次拦下）。
    """
    return limit_value("repeat_result_threshold", 2)


def compact_keep_tokens() -> int:
    """压缩时**最近保留多少 token 的原文**（OpenCode 的 `keep.tokens`）。

    早先的口径是"最近几条消息"——工具返回一大段就多留几条、返回一小段就
    少留几条，同样叫"最近"，实际保住的上下文量差着好几倍。
    改成按 token 算：最近这一段原文照原样留着，其余交给摘要。

    出厂 15000（与 OpenCode 同一个量级）。0 = 不按 token 算（退回"最近几条消息"）。
    """
    try:
        value = int(limits().get("compact_keep_tokens", 15000) or 0)
    except (TypeError, ValueError):
        return 0
    return max(0, value)


def compact_buffer_ratio() -> float:
    """上下文窗口**留空多少比例**（OpenCode 的 buffer，15%）。

    口径来源：所有者 2026-12-18「**buffer 按窗口百分比**」——
    压缩的起点按模型窗口算：留空一份，压完之后上下文里还剩这份空当，
    不至于压完立刻又到线。

    比例 = 留空的那一份占整个窗口的几成。0 = 不按比例留空（只留最小值）。
    """
    try:
        ratio = float(limits().get("compact_buffer_ratio", 0.15) or 0)
    except (TypeError, ValueError):
        ratio = 0.15
    return min(max(ratio, 0.0), 0.9)


def compact_buffer_min_tokens() -> int:
    """留空量**至少**这么多 token（OpenCode 是 16k）。

    窗口小的时候，按比例留空会留得比一个正常回答还少——那就不叫留空了。
    """
    try:
        return max(0, int(limits().get("compact_buffer_min_tokens", 16000) or 0))
    except (TypeError, ValueError):
        return 16000


def compact_prewarm_ratio() -> float:
    """上下文涨到**该压的那条线的几成**时，就在后台提前把摘要写好（提前量）。

    口径来源：所有者 2026-12-18「**压缩提前量要**，接受可能白花一次模型调用」。
    0 = 不提前写（等压的那一刻才写）。

    0.7 的意思：上下文涨到该压的线的**七成**（还差三成到线）就开写。
    这里量的是**离该压的线还差多少**，不是离窗口还剩多少——
    按离窗口算的话，预写会比压缩本身早太多，写出来的那份多半用不上。
    """
    try:
        ratio = float(limits().get("compact_prewarm_ratio", 0.7) or 0)
    except (TypeError, ValueError):
        ratio = 0.7
    return min(max(ratio, 0.0), 1.0)


def code_mode_enabled() -> bool:
    """代码编排（Code Mode 等价物）开不开。

    口径来源：所有者 2026-12-18「**直接上 Code Mode 等价物**」。
    0 = 关掉（模型看不到这个工具，退回普通工具调用）。
    """
    raw = limits().get("code_mode_enabled", 1)
    if isinstance(raw, str):
        return raw.strip().lower() not in ("0", "false", "no", "off", "")
    return bool(raw)


def code_mode_timeout_seconds() -> int:
    """一段编排脚本最多跑多久（秒）。超时就把进程停掉，如实说超时。"""
    try:
        value = int(limits().get("code_mode_timeout_seconds", 30) or 0)
    except (TypeError, ValueError):
        value = 30
    return max(5, value)


def code_mode_max_calls() -> int:
    """一段编排脚本最多能调几次工具（防止脚本自己跑飞）。"""
    try:
        value = int(limits().get("code_mode_max_calls", 12) or 0)
    except (TypeError, ValueError):
        value = 12
    return max(1, value)


def code_mode_max_output_chars() -> int:
    """脚本 return 出来的那一份，最多给模型多少字（超了截断）。"""
    try:
        value = int(limits().get("code_mode_max_output_chars", 20000) or 0)
    except (TypeError, ValueError):
        value = 20000
    return max(100, value)


def max_subagent_depth() -> int | None:
    """子 Agent 还能往下派几层。

    0 或负数 = **不设限**。
    （角色工具表里本来就没有委派工具，所以这一层是结构性限死，不是额度。）
    """
    return limit_value("max_subagent_depth", 1)


def subagent_retry_attempts() -> int:
    """子 Agent 这一趟失败后**自动重派**几次（契约 v47 第四十六节）。

    口径：只有"这一趟真的失败"才重派；被挡回（预算到线、权限不足、
    子 Agent 拿不到人）不重派——重跑一遍还是同样的结果。
    出厂 1（失败后自动再跑一趟）；改成 0 就是不自动重派。
    """
    data = limits().get("subagent_retry_attempts", 1)
    try:
        value = int(data)
    except (TypeError, ValueError):
        return 0
    return max(0, value)


def subagent_wait_seconds() -> int:
    """等子任务多久先报「还在跑」（秒）。

    这是**通知阈值**，不是放弃阈值：到线只是先告诉主人一声，
    子任务继续跑，结束后照常回填并回报（契约 v55 第五十四节第 2 款）。

    出厂 120 秒；改 `config/budgets.yaml` 的 `limits.subagent_wait_seconds` 即可。
    """
    data = limits().get("subagent_wait_seconds", 120)
    try:
        value = int(data)
    except (TypeError, ValueError):
        return 120
    return max(1, value)


def subagent_wake_continues() -> int | None:
    """子任务完成后自动叫醒父 Agent 的次数上限（契约 v55 第五十四节第 6 款）。

    口径与其它上限字段一致：**0 或负数 = 不设限**（返回 `None`）；出厂 3。
    """
    return limit_value("subagent_wake_continues", 3)


def subagent_registry_max_entries() -> int:
    """后台登记表最多留多少条委派条目（超了先回收最早结束的）。

    出厂 200；0 或负数 = 不按条数回收（只按时间回收）。
    """
    data = limits().get("subagent_registry_max_entries", 200)
    try:
        value = int(data)
    except (TypeError, ValueError):
        return 200
    return max(0, value)


def subagent_registry_ttl_seconds() -> int:
    """后台登记表里已结束的条目留多久（秒），超了回收。

    出厂 3600 秒；0 或负数 = 不按时间回收。
    """
    data = limits().get("subagent_registry_ttl_seconds", 3600)
    try:
        value = int(data)
    except (TypeError, ValueError):
        return 3600
    return max(0, value)


def subagent_model(role: str, default: str) -> str:
    """某个子 Agent 角色用哪个模型（契约 v47 第四十六节）。

    **配置优先**：`config/budgets.yaml` 的 `limits.subagent_models.<角色>`。
    角色定义里的模型只是默认值；配置没给就用默认值。

    为什么做成可配：对照评测时必须能把几个角色指向**同一个模型**，
    否则"架构差异"里混着"模型差异"，读数不可解释。
    """
    data = limits().get("subagent_models")
    if isinstance(data, dict):
        raw = str(data.get(str(role or ""), "") or "").strip()
        if raw:
            return raw
    return default


def subagent_tool_rounds(role: str) -> int | None:
    """子 Agent 某个角色的**工具轮次上限**（契约 v43 第四十三节）。

    口径与其它上限字段一致（契约 v38 第三十八节）：
    **0 或负数 = 不设限；正数 = 具体上限**。

    出厂给有界默认值（0 = 不设限，需要时把上限调大或改成 0）。
    要设具体数值时改 `config/budgets.yaml` 的
    `limits.subagent_tool_rounds.<角色>` 即可，不用改代码。

    **与跑飞保护不是一回事**：跑飞保护（`recursion_limit`）管的是"图走太多步就停"，
    防的是一条消息无限循环把磁盘和费用烧穿；这里管的是"子 Agent 这一趟最多调几次工具"，
    到线就收口交回执。两者都还在。
    """
    data = limits().get("subagent_tool_rounds")
    if not isinstance(data, dict):
        return None
    raw = data.get(str(role or ""), 0)
    try:
        cap = int(raw)
    except (TypeError, ValueError):
        return None
    return cap if cap > 0 else None


def recursion_budget() -> int:
    """图最多能走多少步。

    每一次工具调用要占 compress → agent → tools 三步，另留收尾与余量。
    上限调大时，这道步数预算要跟着放大，否则会先撞上限而不是先撞工具轮次上限。

    **上限不设限时**：给一个"跑飞保护"值——这不是额度上限，
    而是防止一条消息无限循环把磁盘（每步都留断点）和费用烧穿的最后一道闸。
    """
    cap = turn_round_cap()
    if cap is None:
        return RUNAWAY_STEP_GUARD
    return max(60, cap * 4 + 40)


def checkpoint_keep() -> int:
    """每个 thread 自动保留的 checkpoint 数量，0 表示不自动清理。"""
    try:
        return int(limits().get("checkpoint_keep_per_thread", 0) or 0)
    except (TypeError, ValueError):
        return 0


def snapshot_mode() -> str:
    """自动快照粒度：summary（只留摘要索引）或 full（落完整快照文件）。"""
    mode = str(limits().get("snapshot_mode", "summary") or "summary").lower()
    return "full" if mode == "full" else "summary"


def routing() -> dict[str, Any]:
    return load_budgets_config().get("routing", {})


def ensure_home() -> Path:
    """当前租户的数据目录（不存在就建好）。

    多租户隔离的物理落点：记忆四层、状态库、审批清单、trace、归档
    全都落在这个目录下面，不同租户之间不共享任何一个文件。
    """
    home = get_settings().tenant_home
    home.mkdir(parents=True, exist_ok=True)
    (home / "digest").mkdir(exist_ok=True)
    (home / "archive").mkdir(exist_ok=True)
    (home / "trace").mkdir(exist_ok=True)
    (home / "state").mkdir(exist_ok=True)
    return home


def resolve_api_key(env_name: str) -> str:
    value = os.environ.get(env_name, "")
    if value:
        return value
    mapping = {
        "MINIMAX_API_KEY": get_settings().minimax_api_key,
        "DASHSCOPE_API_KEY": get_settings().dashscope_api_key,
        "OLLAMA_API_KEY": get_settings().ollama_api_key,
        "AP_CUSTOM_API_KEY": get_settings().ap_custom_api_key,
    }
    return mapping.get(env_name, "")


def resolve_base_url(env_name: str, fallback: str) -> str:
    value = os.environ.get(env_name, "")
    if value:
        return value
    mapping = {
        "MINIMAX_BASE_URL": get_settings().minimax_base_url,
        "DASHSCOPE_BASE_URL": get_settings().dashscope_base_url,
        "OLLAMA_BASE_URL": get_settings().ollama_base_url,
        "AP_CUSTOM_BASE_URL": get_settings().ap_custom_base_url,
    }
    return mapping.get(env_name, fallback)
