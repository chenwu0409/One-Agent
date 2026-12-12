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


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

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
        return Path(__file__).resolve().parents[2]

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


def tool_cap() -> int:
    """一段（主人一条指令内的一段连续工作）最多允许几次工具调用。

    口径：**按轮算，不按整段对话累计**。
    主人每下一条新指令，这笔额度重新算一次——否则第一轮用完的额度
    会把后面每一轮都掐死（表现为"每做一步就得人推一下"）。
    一段用完不收尾，自动开下一段接着做（见 `turn_round_cap` 的总闸门）。
    """
    try:
        cap = int(limits().get("max_tool_iterations", 30) or 30)
    except (TypeError, ValueError):
        cap = 30
    return max(1, cap)


def turn_round_cap() -> int:
    """主人一条指令内，工具调用总共最多几次（硬闸门）。

    这道闸门管的是"别把机器跑冒烟"：一条指令最多连着做这么多步，
    到线才收尾给阶段性结论，主人回一句话即可接着做。
    """
    try:
        cap = int(limits().get("max_tool_rounds_per_turn", 100) or 100)
    except (TypeError, ValueError):
        cap = 100
    return max(1, cap)


def conversation_turn_round_cap() -> int:
    """对话轮里一条消息的工具调用上限（比任务轮窄得多）。

    为什么对话轮要窄：任务是"做成一件事"，值得反复查；
    对话是"回一句话"，实测里最容易出的毛病是查不到就一遍遍换网址重试——
    一条消息烧掉二十来万 token，界面还一直转。
    宁可早点把"查不到"如实说出来，也不要空转。

    上限取配置值与任务轮硬闸门的较小者：对话轮永远不会比任务轮更宽。
    """
    try:
        cap = int(limits().get("max_conversation_tool_rounds", 8) or 8)
    except (TypeError, ValueError):
        cap = 8
    return max(1, min(cap, turn_round_cap()))


def auto_continue_cap() -> int:
    """主人一条指令内，最多自动续跑几次。

    两种续跑都算在这里：模型自己说"还没做完"要接着做；
    一段额度用完自动开下一段。
    """
    try:
        cap = int(limits().get("max_auto_continues", 6) or 6)
    except (TypeError, ValueError):
        cap = 6
    return max(0, cap)


def recursion_budget() -> int:
    """图最多能走多少步。

    每一次工具调用要占 compress → agent → tools 三步，另留收尾与余量。
    上限调大时，这道步数预算要跟着放大，否则会先撞上限而不是先撞工具轮次上限。
    """
    return max(60, turn_round_cap() * 4 + 40)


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
