"""模型网关：注册表 + 适配 + 路由 + 成本核算。

设计原则：
1. 一个 OpenAI 兼容适配器覆盖 MiniMax / 通义 / 本地 Ollama，不引入多套 SDK。
2. 路由只看"预计载荷"和"历史深度"，不看任务听起来难不难。
3. 成本按 usage 实际回传记账，不按估算记账。
4. 网页上临时填的接入信息（base_url / API Key）与自定义模型走运行时注册表，
   不污染 YAML，也不落盘（除非用户明确勾选写进 .env）。
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable

from langchain_openai import ChatOpenAI

from .credentials import effective_credential
from .settings import (
    budget_for,
    load_models_config,
    providers_config,
    resolve_api_key,
    resolve_base_url,
    routing,
)


@dataclass(frozen=True)
class ModelSpec:
    key: str
    model: str
    base_url: str
    api_key: str
    context_window: int
    max_output: int
    price_in: float
    price_out: float
    price_cache_in: float
    price_cache_write: float
    local: bool
    disable_thinking: bool
    hard_price_tier: int | None = None
    display_name: str = ""
    provider_key: str = ""
    runtime: bool = False  # True = 网页上临时加的模型
    tenant_id: str = ""  # 运行时模型归哪个租户（接入信息按租户隔离）


# ---------------------------------------------------------------- 运行时模型

_RUNTIME: dict[str, ModelSpec] = {}
_RUNTIME_LOCK = threading.Lock()


def register_runtime_model(
    *,
    model: str,
    base_url: str,
    api_key: str,
    provider_key: str = "custom",
    display_name: str = "",
    context_window: int = 131072,
    max_output: int = 8192,
    disable_thinking: bool = False,
) -> ModelSpec:
    """登记一个网页上临时添加的模型。

    键按 `provider:model` 生成，重复添加会覆盖（同模型换地址/换 Key）。
    """
    key = f"{provider_key}:{model}"
    spec = ModelSpec(
        key=key,
        model=model,
        base_url=base_url,
        api_key=api_key,
        context_window=context_window,
        max_output=max_output,
        price_in=0.0,
        price_out=0.0,
        price_cache_in=0.0,
        price_cache_write=0.0,
        local=provider_key == "ollama",
        disable_thinking=disable_thinking,
        display_name=display_name or model,
        provider_key=provider_key,
        runtime=True,
        tenant_id=_current_tenant(),
    )
    with _RUNTIME_LOCK:
        _RUNTIME[key] = spec
    return spec


def list_runtime_models() -> list[ModelSpec]:
    with _RUNTIME_LOCK:
        return list(_RUNTIME.values())


def clear_runtime_models() -> None:
    with _RUNTIME_LOCK:
        _RUNTIME.clear()


# ---------------------------------------------------------------- 注册表读取

def list_models() -> list[str]:
    keys = list(load_models_config().get("models", {}).keys())
    keys += [s.key for s in list_runtime_models()]
    return keys


def _provider_of(cfg: dict[str, Any]) -> dict[str, Any]:
    """模型的 base_url / key 变量优先取模型自己的，没写就落到它所属的服务来源上。"""
    provider_key = str(cfg.get("provider_key", ""))
    provider = providers_config().get(provider_key, {}) if provider_key else {}
    return {
        "provider_key": provider_key,
        "base_url_env": cfg.get("base_url_env") or provider.get("base_url_env", ""),
        "default_base_url": cfg.get("default_base_url") or provider.get("default_base_url", ""),
        "api_key_env": cfg.get("api_key_env") or provider.get("api_key_env", ""),
    }


def _current_tenant() -> str:
    """当前租户（运行时模型跟着它走：接入信息按租户隔离）。"""
    from .tenancy import current_tenant_id

    return current_tenant_id()


def _with_current_credential(spec: ModelSpec) -> ModelSpec:
    """运行时模型取所属来源**当前**的接入信息。

    设置页把"服务来源"与"模型"分成两个配置位之后，
    改了来源的地址或密钥，已经挂在这个来源下的模型要跟着走，
    不该还抱着登记那一刻的旧的一份。

    取的是**这个模型所属租户**的那份接入信息——
    别的租户登记的模型，不该拿到本租户的密钥（反之亦然）。
    """
    if not spec.provider_key:
        return spec
    from .tenancy import tenant_scope

    with tenant_scope(spec.tenant_id):
        cred = effective_credential(spec.provider_key)
        base_url = cred.base_url or spec.base_url
        # 密钥以**来源当前**那份为准：来源被清掉密钥，挂在它下面的模型也就不再有密钥。
        api_key = cred.api_key
    if base_url == spec.base_url and api_key == spec.api_key:
        return spec
    return replace(spec, base_url=base_url, api_key=api_key)


def get_spec(key: str) -> ModelSpec:
    """取一个模型的接入规格。运行时模型优先。"""
    with _RUNTIME_LOCK:
        runtime = _RUNTIME.get(key)
    if runtime is not None:
        return _with_current_credential(runtime)

    models = load_models_config().get("models", {})
    if key not in models:
        raise KeyError(f"未注册的模型: {key}，可选: {', '.join(models)}")
    cfg = models[key]
    resolved = _provider_of(cfg)
    provider_key = resolved["provider_key"]

    # 网页上填过的接入信息优先，其次环境变量 / .env
    api_key = ""
    base_url = resolve_base_url(resolved["base_url_env"], resolved["default_base_url"])
    if provider_key:
        cred = effective_credential(provider_key)
        api_key = cred.api_key
        if cred.base_url:
            base_url = cred.base_url
    if not api_key:
        api_key = resolve_api_key(resolved["api_key_env"]) or "sk-placeholder"

    tier = cfg.get("hard_price_tier")
    return ModelSpec(
        key=key,
        model=cfg.get("model", key),
        base_url=base_url,
        api_key=api_key,
        context_window=int(cfg.get("context_window", 131072)),
        max_output=int(cfg.get("max_output", 8192)),
        price_in=float(cfg.get("price_in", 0)),
        price_out=float(cfg.get("price_out", 0)),
        price_cache_in=float(cfg.get("price_cache_in", 0)),
        # 缓存写入的单价：没配就按普通输入价算（保守口径，宁可高估成本）
        price_cache_write=float(cfg.get("price_cache_write", cfg.get("price_in", 0))),
        local=bool(cfg.get("local", False)),
        disable_thinking=bool(cfg.get("disable_thinking", False)),
        hard_price_tier=int(tier) if tier else None,
        display_name=str(cfg.get("display_name", "") or key),
        provider_key=provider_key,
    )


def structured_model(key: str, model: Any) -> Any:
    """Use a public provider format option for one-shot JSON, without stripping text."""
    spec = get_spec(key)
    binder = getattr(model, "bind", None)
    if spec.provider_key != "minimax" or not spec.model.startswith("MiniMax-M") or not callable(binder):
        return model
    extra = dict(getattr(model, "extra_body", None) or {})
    return binder(extra_body={**extra, "reasoning_split": True})


# ---------------------------------------------------------------- 模型构造

def build_chat_model(
    key: str,
    *,
    temperature: float = 0.2,
    streaming: bool = False,
    api_key: str | None = None,
    base_url: str | None = None,
    max_tokens: int | None = None,
) -> ChatOpenAI:
    spec = get_spec(key)
    extra_body: dict[str, Any] = {}
    if spec.disable_thinking:
        # MiniMax 系关思考；其他厂商会忽略未知字段
        extra_body["thinking"] = {"type": "disabled"}
    kwargs: dict[str, Any] = dict(
        model=spec.model,
        base_url=base_url or spec.base_url,
        api_key=api_key or spec.api_key,
        temperature=temperature,
        max_tokens=max_tokens if max_tokens is not None else min(spec.max_output, 8192),
        streaming=streaming,
        timeout=120,
        # A hidden SDK retry may repeat an already billed request. The task
        # controller owns retries after the original result is reconciled.
        max_retries=0,
    )
    if extra_body:
        kwargs["extra_body"] = extra_body
    return ChatOpenAI(**kwargs)


def make_model_factory(
    key: str,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
) -> Callable[[str, bool], Any]:
    """做一个"钉死某个模型"的工厂。

    图运行时按 (模型键, 是否带工具) 取模型；钉死之后无论路由怎么算，
    实际用的都是这一个模型——这正是网页上"我选了哪个模型就用哪个"的保证。
    """
    spec = get_spec(key)
    final_key = api_key or spec.api_key
    final_url = base_url or spec.base_url

    def factory(_key: str, with_tools: bool):
        model = build_chat_model(
            key,
            api_key=final_key,
            base_url=final_url,
        )
        return model

    return factory


# ---------------------------------------------------------------- 连通性测试

def list_provider_models(
    *,
    base_url: str,
    api_key: str = "",
    timeout: int = 20,
) -> dict[str, Any]:
    """列一个服务来源上能用的模型（`GET {base_url}/models`）。

    这是**来源级**的连通性检查：只验"地址 + 密钥"通不通，
    不涉及具体某个模型能不能用（那是模型级的事）。
    任何 OpenAI 兼容协议的服务都提供这个入口。
    """
    import httpx

    started = time.time()
    url = f"{base_url.rstrip('/')}/models"
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.get(url, headers=headers)
        if response.status_code >= 400:
            return {
                "ok": False,
                "latency_ms": int((time.time() - started) * 1000),
                "models": [],
                "error": f"服务返回 {response.status_code}：{response.text[:200]}",
            }
        payload = response.json()
        raw = payload.get("data") if isinstance(payload, dict) else payload
        names: list[str] = []
        for item in raw or []:
            if isinstance(item, dict):
                name = item.get("id") or item.get("name") or item.get("model")
            else:
                name = str(item)
            if name:
                names.append(str(name))
        return {
            "ok": True,
            "latency_ms": int((time.time() - started) * 1000),
            "models": names,
            "error": "",
        }
    except Exception as exc:  # noqa: BLE001  连通性检查要把任何失败原样报给用户
        return {
            "ok": False,
            "latency_ms": int((time.time() - started) * 1000),
            "models": [],
            "error": f"{type(exc).__name__}: {exc}",
        }


def test_connection(
    *,
    model: str,
    base_url: str,
    api_key: str,
    timeout: int = 30,
) -> dict[str, Any]:
    """发一个极小的请求，验证"地址 + 密钥 + 模型名"三件事是否真的通。

    不经过主图、不写记忆、不烧预算，纯粹是连通性检查。
    """
    started = time.time()
    try:
        client = ChatOpenAI(
            model=model,
            base_url=base_url,
            api_key=api_key or "not-needed",
            temperature=0,
            max_tokens=16,
            timeout=timeout,
            max_retries=0,
        )
        reply = client.invoke("ping")
        text = str(getattr(reply, "content", ""))
        return {
            "ok": True,
            "latency_ms": int((time.time() - started) * 1000),
            "reply": text[:200],
            "error": "",
        }
    except Exception as exc:  # noqa: BLE001  连通性检查要把任何失败原样报给用户
        return {
            "ok": False,
            "latency_ms": int((time.time() - started) * 1000),
            "reply": "",
            "error": f"{type(exc).__name__}: {exc}",
        }


# ---------------------------------------------------------------- 路由与计价

def route(estimated_tokens: int, history_depth: int = 0) -> str:
    """返回模型键。规则简单可解释，便于后期替换成学习型路由。"""
    cfg = routing()
    # 超过低价档上限就必须上大窗口，否则会被计费层反噬
    simple_cap = cfg.get("simple_max_tokens", 60000)
    if estimated_tokens > simple_cap:
        return cfg.get("complex_model", "m3")
    if history_depth >= 30:
        return cfg.get("complex_model", "m3")
    return cfg.get("simple_model", "m27")


def guard_price_tier(key: str, estimated_tokens: int) -> None:
    spec = get_spec(key)
    if spec.hard_price_tier and estimated_tokens > spec.hard_price_tier:
        raise ValueError(
            f"{key} 的输入 {estimated_tokens} 已越过 {spec.hard_price_tier} 的计价档，"
            "请先压缩或换用长窗口模型"
        )


@dataclass
class UsageMeter:
    """进程内累计用量，线程安全。生产环境应换成外部计量服务。

    账分两层：
    - 进程总量（谁都没隐��，运维视角）；
    - 按租户分账（多租户隔离的可见性要求：能回答"哪个团队花了多少"）。
    记账落到哪个租户，由当前请求作用域决定（tenancy.current_tenant_id）。
    """

    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    calls: int = 0
    cost_cny: float = 0.0
    # 按节点分的账：compress / agent / tools / finalize
    node_stats: dict[str, dict[str, Any]] = field(default_factory=dict)
    # 按租户分的账：租户 → 累计用量
    tenant_stats: dict[str, dict[str, Any]] = field(default_factory=dict)

    def _tenant_bucket(self, tenant_id: str) -> dict[str, Any]:
        bucket = self.tenant_stats.get(tenant_id)
        if bucket is None:
            bucket = {
                "calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cached_tokens": 0,
                "cache_write_tokens": 0,
                "cost_cny": 0.0,
                "node_stats": {},
            }
            self.tenant_stats[tenant_id] = bucket
        return bucket

    def record(self, key: str, usage: dict[str, Any] | None) -> None:
        if not usage:
            return
        from .observability import cost_of
        from .tenancy import current_tenant_id

        detail = cost_of(key, usage)
        tenant_id = current_tenant_id()
        with self._lock:
            self.input_tokens += int(detail["input_tokens"])
            self.output_tokens += int(detail["output_tokens"])
            self.cached_tokens += int(detail["cache_read_tokens"])
            self.cache_write_tokens += int(detail["cache_write_tokens"])
            self.calls += 1
            self.cost_cny += float(detail["cost_cny"])
            bucket = self._tenant_bucket(tenant_id)
            bucket["input_tokens"] += int(detail["input_tokens"])
            bucket["output_tokens"] += int(detail["output_tokens"])
            bucket["cached_tokens"] += int(detail["cache_read_tokens"])
            bucket["cache_write_tokens"] += int(detail["cache_write_tokens"])
            bucket["calls"] += 1
            bucket["cost_cny"] += float(detail["cost_cny"])

    def record_node(self, node: str, patch: dict[str, Any]) -> None:
        """记一笔某个节点的用量（只进节点账，不重复计总额）。"""
        from .observability import merge_nodes
        from .tenancy import current_tenant_id

        tenant_id = current_tenant_id()
        with self._lock:
            self.node_stats = merge_nodes(self.node_stats, node, patch)
            bucket = self._tenant_bucket(tenant_id)
            bucket["node_stats"] = merge_nodes(bucket["node_stats"], node, patch)

    def snapshot(self, tenant_id: str | None = None) -> dict[str, Any]:
        """取账。

        tenant_id 给了就只返回该租户的账；不给返回进程总量。
        """
        with self._lock:
            if tenant_id is not None:
                bucket = self.tenant_stats.get(tenant_id)
                if bucket is None:
                    return {
                        "tenant": tenant_id,
                        "calls": 0,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "cached_tokens": 0,
                        "cache_write_tokens": 0,
                        "cache_hit_rate": 0.0,
                        "cost_cny": 0.0,
                        "by_node": {},
                    }
                denom = bucket["input_tokens"] or 1
                return {
                    "tenant": tenant_id,
                    "calls": bucket["calls"],
                    "input_tokens": bucket["input_tokens"],
                    "output_tokens": bucket["output_tokens"],
                    "cached_tokens": bucket["cached_tokens"],
                    "cache_write_tokens": bucket["cache_write_tokens"],
                    "cache_hit_rate": round(bucket["cached_tokens"] / denom, 4),
                    "cost_cny": round(bucket["cost_cny"], 6),
                    "by_node": {k: dict(v) for k, v in bucket["node_stats"].items()},
                }
            denom = self.input_tokens or 1
            return {
                "calls": self.calls,
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "cached_tokens": self.cached_tokens,
                "cache_write_tokens": self.cache_write_tokens,
                "cache_hit_rate": round(self.cached_tokens / denom, 4),
                "cost_cny": round(self.cost_cny, 6),
                "by_node": {k: dict(v) for k, v in self.node_stats.items()},
            }


METER = UsageMeter()


def budget_summary(profile: str | None = None) -> dict[str, Any]:
    b = budget_for(profile)
    return {
        "profile": b["profile"],
        "context_window": b["context_window"],
        "effective": b["effective"],
        "soft": b["soft"],
        "hard": b["hard"],
        "output_reserve": b["output_reserve"],
        "protect_tail": b["protect_tail"],
    }
