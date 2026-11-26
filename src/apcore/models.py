"""模型网关：注册表 + 适配 + 路由 + 成本核算。

设计原则：
1. 一个 OpenAI 兼容适配器覆盖 MiniMax / 通义 / 本地 Ollama，不引入多套 SDK。
2. 路由只看"预计载荷"和"历史深度"，不看任务听起来难不难。
3. 成本按 usage 实际回传记账，不按估算记账。
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any

from langchain_openai import ChatOpenAI

from .settings import (
    budget_for,
    load_models_config,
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
    local: bool
    disable_thinking: bool
    hard_price_tier: int | None = None


def list_models() -> list[str]:
    return list(load_models_config().get("models", {}).keys())


def get_spec(key: str) -> ModelSpec:
    models = load_models_config().get("models", {})
    if key not in models:
        raise KeyError(f"未注册的模型: {key}，可选: {', '.join(models)}")
    cfg = models[key]
    tier = cfg.get("hard_price_tier")
    return ModelSpec(
        key=key,
        model=cfg.get("model", key),
        base_url=resolve_base_url(
            cfg.get("base_url_env", ""), cfg.get("default_base_url", "")
        ),
        api_key=resolve_api_key(cfg.get("api_key_env", "")) or "sk-placeholder",
        context_window=int(cfg.get("context_window", 131072)),
        max_output=int(cfg.get("max_output", 8192)),
        price_in=float(cfg.get("price_in", 0)),
        price_out=float(cfg.get("price_out", 0)),
        price_cache_in=float(cfg.get("price_cache_in", 0)),
        local=bool(cfg.get("local", False)),
        disable_thinking=bool(cfg.get("disable_thinking", False)),
        hard_price_tier=int(tier) if tier else None,
    )


def build_chat_model(
    key: str,
    *,
    temperature: float = 0.2,
    streaming: bool = False,
) -> ChatOpenAI:
    spec = get_spec(key)
    extra_body: dict[str, Any] = {}
    if spec.disable_thinking:
        # MiniMax 系关思考；其他厂商会忽略未知字段
        extra_body["thinking"] = {"type": "disabled"}
    kwargs: dict[str, Any] = dict(
        model=spec.model,
        base_url=spec.base_url,
        api_key=spec.api_key,
        temperature=temperature,
        max_tokens=min(spec.max_output, 8192),
        streaming=streaming,
        timeout=120,
        max_retries=2,
    )
    if extra_body:
        kwargs["extra_body"] = extra_body
    return ChatOpenAI(**kwargs)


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
    """进程内累计用量，线程安全。生产环境应换成外部计量服务。"""

    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    calls: int = 0
    cost_cny: float = 0.0

    def record(self, key: str, usage: dict[str, Any] | None) -> None:
        if not usage:
            return
        spec = get_spec(key)
        inp = int(usage.get("input_tokens") or 0)
        out = int(usage.get("output_tokens") or 0)
        cached = int((usage.get("input_token_details") or {}).get("cache_read") or 0)
        cost = (
            (inp - cached) * spec.price_in / 1_000_000
            + cached * spec.price_cache_in / 1_000_000
            + out * spec.price_out / 1_000_000
        )
        with self._lock:
            self.input_tokens += inp
            self.output_tokens += out
            self.cached_tokens += cached
            self.calls += 1
            self.cost_cny += cost

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            denom = self.input_tokens or 1
            return {
                "calls": self.calls,
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "cached_tokens": self.cached_tokens,
                "cache_hit_rate": round(self.cached_tokens / denom, 4),
                "cost_cny": round(self.cost_cny, 6),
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
