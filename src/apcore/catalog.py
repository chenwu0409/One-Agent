"""服务来源 / 模型目录：给网页下拉框用的数据源。

目录由三层拼起来：
1. `config/models.yaml` 里配置的 provider + model（静态资产，进版本管理）
2. 网页上临时添加的自定义模型（运行时注册表，内存态）
3. 每个 provider 当前的接入状态（有没有配 Key、base_url 是什么）——只看掩码

页面靠这份目录渲染下拉框，不需要自己猜有哪些厂商。
"""
from __future__ import annotations

from typing import Any

from .credentials import credential_state
from .models import get_spec, list_runtime_models
from .settings import load_models_config, providers_config

# 网页上"自定义"入口用的 provider 键
CUSTOM_PROVIDER = "custom"


def _provider_entry(provider_key: str, cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "key": provider_key,
        "label": str(cfg.get("label") or provider_key),
        "kind": str(cfg.get("kind") or "openai_compatible"),
        "default_base_url": str(cfg.get("default_base_url") or ""),
        "needs_key": bool(cfg.get("needs_key", True)),
        "local": bool(cfg.get("local", False)),
        "base_url_editable": bool(cfg.get("base_url_editable", True)),
        "custom": provider_key == CUSTOM_PROVIDER,
    }


def _provider_configured(entry: dict[str, Any]) -> bool:
    """这个服务来源现在是不是真的能用了。

    规则（发行版首启就靠这个判断要不要带用户去填接入信息）：
    - 需要密钥的来源：有密钥就算配好了；
    - 不需要密钥的本地来源（比如本地 Ollama）：只有用户**自己登记过**
      （页面上填过并保存，或写进了用户数据目录的凭据文件）才算配好了。
      内置占位值、环境里遗留的默认值都不算——否则新装的机器会被误判。
    """
    cred = entry.get("credential") or {}
    if entry.get("needs_key", True):
        return bool(cred.get("has_key"))
    return cred.get("source") in {"runtime", "file"}


def _model_entry(key: str, cfg: dict[str, Any], provider_key: str) -> dict[str, Any]:
    try:
        spec = get_spec(key)
        context_window = spec.context_window
        max_output = spec.max_output
        model_name = spec.model
    except KeyError:
        context_window = int(cfg.get("context_window", 131072))
        max_output = int(cfg.get("max_output", 8192))
        model_name = str(cfg.get("model", key))
    return {
        "key": key,
        "name": str(cfg.get("display_name") or model_name),
        "model": model_name,
        "provider": provider_key,
        "context_window": context_window,
        "max_output": max_output,
        "local": bool(cfg.get("local", False)),
        "runtime": False,
    }


def catalog() -> dict[str, Any]:
    """返回完整目录，供网页渲染。"""
    providers_cfg = providers_config()
    models_cfg = load_models_config().get("models", {})

    providers: list[dict[str, Any]] = []
    for provider_key, cfg in providers_cfg.items():
        entry = _provider_entry(provider_key, cfg)
        entry["models"] = [
            _model_entry(key, mcfg, provider_key)
            for key, mcfg in models_cfg.items()
            if str(mcfg.get("provider_key", "")) == provider_key
        ]
        entry["credential"] = credential_state(provider_key)
        entry["configured"] = _provider_configured(entry)
        providers.append(entry)

    # 自定义来源：网页上自由填 base_url + 模型名
    custom_entry = _provider_entry(
        CUSTOM_PROVIDER,
        {
            "label": "自定义（任意 OpenAI 兼容服务）",
            "kind": "openai_compatible",
            "default_base_url": "",
            "needs_key": True,
            "local": False,
            "base_url_editable": True,
        },
    )
    custom_entry["models"] = []
    custom_entry["credential"] = credential_state(CUSTOM_PROVIDER)
    custom_entry["configured"] = _provider_configured(custom_entry)
    providers.append(custom_entry)

    # 网页上临时添加过的自定义模型，挂到对应来源下
    for spec in list_runtime_models():
        owner = spec.provider_key or CUSTOM_PROVIDER
        target = next((p for p in providers if p["key"] == owner), None)
        if target is None:
            target = _provider_entry(owner, {"label": owner})
            target["models"] = []
            target["credential"] = credential_state(owner)
            target["configured"] = _provider_configured(target)
            providers.append(target)
        target["models"].append(
            {
                "key": spec.key,
                "name": spec.display_name or spec.model,
                "model": spec.model,
                "provider": owner,
                "context_window": spec.context_window,
                "max_output": spec.max_output,
                "local": spec.local,
                "runtime": True,
            }
        )

    return {
        "providers": providers,
        "default_provider": "minimax",
        "default_model": "m27",
        # 至少有一个服务来源真的能用了（首启引导用这个，不再靠猜）。
        "ready": any(bool(p.get("configured")) for p in providers),
    }


def provider_keys() -> list[str]:
    return [p["key"] for p in catalog()["providers"]]
