"""运行时凭证管理：网页上填的 API Key 存在这里。

安全边界（这三条是硬约定，改代码时不要绕过）：
1. **默认只在内存**：进程重启即失效，不落盘、不进 checkpoint、不进 trace 日志。
2. **回显只给掩码**：任何接口都不会把明文 Key 返给前端，只有"有没有配"和掩码。
3. **落盘必须显式勾选**：用户在网页上明确勾了"记住这个 Key"，才写进 `.env`
   （`.env` 已在版本管理忽略列表里，永远不会被提交）。

Base URL 同理：可以在网页上临时改（换个网关、指向内网代理），默认也只存内存。
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .settings import get_settings, providers_config, resolve_api_key, resolve_base_url

# 自定义来源（网页上自由填 base_url + 模型名）用的环境变量名
CUSTOM_KEY_ENV = "AP_CUSTOM_API_KEY"
CUSTOM_BASE_URL_ENV = "AP_CUSTOM_BASE_URL"


@dataclass(frozen=True)
class Credential:
    """某个服务来源当前的接入信息。"""

    provider_key: str
    api_key: str = ""
    base_url: str = ""
    source: str = "none"  # none / runtime / env / file

    def masked_key(self) -> str:
        return mask_secret(self.api_key)


@dataclass
class _Store:
    lock: threading.Lock = field(default_factory=threading.Lock)
    # 按 (租户, 服务来源) 存：多租户隔离的硬要求——
    # A 团队填的 Key 不能被 B 团队的任务用上，账单也才落得到人头。
    items: dict[tuple[str, str], Credential] = field(default_factory=dict)


_STORE = _Store()


def _tenant_id() -> str:
    """当前租户（凭证归属到租户）。"""
    from .tenancy import current_tenant_id

    return current_tenant_id()


def mask_secret(secret: str) -> str:
    """把密钥变成可安全展示的掩码：sk-abc...wxyz。"""
    if not secret:
        return ""
    if len(secret) <= 10:
        return "*" * len(secret)
    return f"{secret[:4]}...{secret[-4:]}"


def _provider_env_names(provider_key: str) -> tuple[str, str]:
    """返回 (api_key_env, base_url_env)。自定义来源用固定的自定义变量名。"""
    cfg = providers_config().get(provider_key, {})
    return (
        str(cfg.get("api_key_env") or CUSTOM_KEY_ENV),
        str(cfg.get("base_url_env") or CUSTOM_BASE_URL_ENV),
    )


def _provider_defaults(provider_key: str) -> tuple[str, str]:
    """返回 (默认 base_url, 需要的 key 环境变量名)。"""
    cfg = providers_config().get(provider_key, {})
    base_env = str(cfg.get("base_url_env") or CUSTOM_BASE_URL_ENV)
    key_env = str(cfg.get("api_key_env") or CUSTOM_KEY_ENV)
    default_url = str(cfg.get("default_base_url") or "")
    return resolve_base_url(base_env, default_url), key_env


def credential_store_path() -> Path:
    """接入信息落盘的位置。

    开发期：仓库根目录的 `.env`（与现有行为一致）。
    发行版：**用户数据目录**下的 `credentials`（`%USERPROFILE%\\.one-agent\\credentials`）。

    发行版为什么不落安装目录：安装目录是程序文件，重装/升级会换掉，
    密钥留在那里既不安全（可能只读、或被别的账号读到），也违反
    "密钥不进安装包"的纪律。数据目录由用户拥有、卸载时保留，才是它该待的地方。
    """
    settings = get_settings()
    # 用 getattr 取发行标志：测试里会用只带 project_root 的替身设置对象，
    # 直接取属性会 AttributeError。
    if getattr(settings, "ap_distributed", 0):
        return settings.agent_home / "credentials"
    return Path(settings.project_root) / ".env"


def _read_store() -> dict[str, str]:
    """读落盘的接入信息（`KEY=VALUE` 一行一个）。读不到就当没有。"""
    path = credential_store_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    values: dict[str, str] = {}
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, _, value = stripped.partition("=")
        values[name.strip()] = value.strip()
    return values


def _stored_credential(provider_key: str) -> tuple[str, str]:
    """从落盘文件里取某个来源的 (api_key, base_url)。"""
    key_env, base_env = _provider_env_names(provider_key)
    values = _read_store()
    return values.get(key_env, ""), values.get(base_env, "")


def set_credential(
    provider_key: str,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
) -> Credential:
    """登记（或更新）某个服务来源的接入信息，只存内存。"""
    if not provider_key:
        raise ValueError("provider 不能为空")
    with _STORE.lock:
        old = _STORE.items.get((_tenant_id(), provider_key))
        new_key = (api_key if api_key is not None else (old.api_key if old else ""))
        new_url = (base_url if base_url is not None else (old.base_url if old else ""))
        cred = Credential(
            provider_key=provider_key,
            api_key=new_key,
            base_url=new_url,
            source="runtime" if (new_key or new_url) else "none",
        )
        _STORE.items[(_tenant_id(), provider_key)] = cred
        return cred


def clear_credential(provider_key: str) -> None:
    """忘掉网页上填的接入信息（只清内存态，环境变量里的不动）。"""
    with _STORE.lock:
        _STORE.items.pop((_tenant_id(), provider_key), None)


def runtime_credential(provider_key: str) -> Credential | None:
    with _STORE.lock:
        return _STORE.items.get((_tenant_id(), provider_key))


def effective_credential(provider_key: str) -> Credential:
    """拿"当前实际生效"的接入信息。

    优先级：网页上填的（内存） > 环境变量 > 落盘文件 > 空。
    """
    runtime = runtime_credential(provider_key)
    default_url, key_env = _provider_defaults(provider_key)
    env_key = resolve_api_key(key_env)

    if runtime is not None:
        url = runtime.base_url or default_url
        if runtime.api_key:
            return Credential(provider_key, runtime.api_key, url, "runtime")
        if env_key:
            return Credential(provider_key, env_key, url, "env")
        return Credential(provider_key, "", url, "none")

    if env_key:
        return Credential(provider_key, env_key, default_url, "env")

    stored_key, stored_url = _stored_credential(provider_key)
    if stored_key:
        return Credential(provider_key, stored_key, stored_url or default_url, "file")
    return Credential(provider_key, "", default_url, "none")


def has_credential(provider_key: str) -> bool:
    return bool(effective_credential(provider_key).api_key)


def credential_state(provider_key: str) -> dict[str, Any]:
    """给前端看的状态：只有"有没有配"和掩码，没有明文。"""
    cred = effective_credential(provider_key)
    _, key_env = _provider_defaults(provider_key)
    return {
        "provider": provider_key,
        "has_key": bool(cred.api_key),
        "masked_key": cred.masked_key(),
        "base_url": cred.base_url,
        "source": cred.source,
        "api_key_env": key_env,
        "runtime_override": runtime_credential(provider_key) is not None,
    }


def persist_to_env(provider_key: str, *, api_key: str | None = None, base_url: str | None = None) -> str:
    """把接入信息落盘（用户明确勾选"记住"时才调用）。

    落盘位置见 `credential_store_path()`：开发期是仓库的 `.env`，
    发行版是用户数据目录下的 `credentials`（**不写进安装目录**）。

    只改自己管的几个键，不动用户写的其它内容。
    """
    key_env, base_env = _provider_env_names(provider_key)
    env_path = credential_store_path()
    env_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()

    def _upsert(name: str, value: str) -> None:
        prefix = f"{name}="
        for i, line in enumerate(lines):
            if line.strip().startswith(prefix):
                lines[i] = f"{name}={value}"
                return
        lines.append(f"{name}={value}")

    if api_key:
        _upsert(key_env, api_key)
    if base_url:
        _upsert(base_env, base_url)

    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    # 开发期让本次进程立刻生效（.env 是这一份，进程内也立刻看得见）。
    # 发行版**不动进程环境变量**：那边生效靠文件回读（来源会标成 file），
    # 这样"密钥存在哪"只有一个答案——用户数据目录里的那个文件。
    if not getattr(get_settings(), "ap_distributed", 0):
        if api_key:
            os.environ[key_env] = api_key
        if base_url:
            os.environ[base_env] = base_url
    return str(env_path)
