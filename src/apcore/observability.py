"""可观测与熔断：钱花在哪、什么时候该停下来。

两件事放在一起，因为它们是同一个问题的两面：

1. **按节点记账**——一次任务里，钱可能全花在某一次超长载荷的模型调用上，
   只看总数没有意义。这里按节点（compress / agent / tools / finalize）分别记：
   调了多少次、输入输出各多少 token、缓存读写了多少、折合多少钱。
2. **熔断**——连续失败的同一个工具、连续报错的模型接口、连续没有收益的压缩，
   都要在"重复浪费时间"之前停下来，并且明确告诉人为什么停。

记账口径全部来自模型返回的真实用量（usage_metadata），不是猜的：
- input_tokens：这一轮送进去的总量；
- cache_read：命中缓存、被按缓存价计费的部分；
- cache_creation：写进缓存的部分（按原价计，保守口径）；
- output_tokens：这一轮产出的部分。

缓存写入的单价在 config/models.yaml 里按模型配（price_cache_write）。
没配就按普通输入价算——宁可高估，不要低估成本。
"""
from __future__ import annotations

from typing import Any

# 节点名：与图里的节点一一对应
NODE_COMPRESS = "compress"
NODE_AGENT = "agent"
NODE_TOOLS = "tools"
NODE_FINALIZE = "finalize"

_COUNTERS = (
    "calls",
    "input_tokens",
    "output_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "estimated_tokens",
)


def _zero() -> dict[str, Any]:
    return {
        "calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "estimated_tokens": 0,
        "cost_cny": 0.0,
    }


def cost_of(key: str, usage: dict[str, Any] | None, *, round_cost: bool = True) -> dict[str, Any]:
    """一次模型调用的用量与成本。

    返回的字典同时是"这次调用花了多少"的答案，也是记账的原料。
    """
    out = _zero()
    if not usage:
        return out
    inp = int(usage.get("input_tokens") or 0)
    out_tokens = int(usage.get("output_tokens") or 0)
    details = usage.get("input_token_details") or {}
    cache_read = int(details.get("cache_read") or 0)
    cache_write = int(details.get("cache_creation") or 0)

    out["calls"] = 1
    out["input_tokens"] = inp
    out["output_tokens"] = out_tokens
    out["cache_read_tokens"] = cache_read
    out["cache_write_tokens"] = cache_write

    if not key:
        return out

    from .models import get_spec

    try:
        spec = get_spec(key)
    except KeyError:
        return out

    # 缓存命中的部分不重复按原价计费
    normal = max(inp - cache_read - cache_write, 0)
    price_cache_write = getattr(spec, "price_cache_write", 0.0) or spec.price_in
    cost = (
        normal * spec.price_in / 1_000_000
        + cache_read * spec.price_cache_in / 1_000_000
        + cache_write * price_cache_write / 1_000_000
        + out_tokens * spec.price_out / 1_000_000
    )
    # Display metrics retain their historic precision. Budget admission must
    # retain sub-microyuan consumption rather than repeatedly round it to zero.
    out["cost_cny"] = round(cost, 6) if round_cost else cost
    return out


def node_patch(
    key: str,
    usage: dict[str, Any] | None = None,
    *,
    estimated: int = 0,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """一次调用在某个节点上的记账增量。"""
    patch = cost_of(key, usage)
    patch["estimated_tokens"] = int(estimated or 0)
    if extra:
        patch.update(extra)
    return patch


def merge_nodes(base: dict[str, Any] | None, node: str, patch: dict[str, Any]) -> dict[str, Any]:
    """把一次记账并进某个节点的累计值。"""
    nodes = {k: dict(v) for k, v in (base or {}).items()}
    current = nodes.get(node) or _zero()
    merged = _zero()
    for field in _COUNTERS:
        merged[field] = int(current.get(field, 0) or 0) + int(patch.get(field, 0) or 0)
    merged["cost_cny"] = round(
        float(current.get("cost_cny", 0.0) or 0.0) + float(patch.get("cost_cny", 0.0) or 0.0), 6
    )
    # 非计数字段（例如压缩前后的 token）保留最后一次的值
    for field, value in current.items():
        if field not in merged:
            merged[field] = value
    for field, value in patch.items():
        if field not in merged and field not in ("cost_cny",):
            merged[field] = value
    nodes[node] = merged
    return nodes


def summarize(nodes: dict[str, Any] | None) -> dict[str, Any]:
    """按节点汇总：总量 + 每节点明细。"""
    out = {node: dict(stat) for node, stat in (nodes or {}).items()}
    total = _zero()
    for stat in out.values():
        for field in _COUNTERS:
            total[field] += int(stat.get(field, 0) or 0)
        total["cost_cny"] = round(total["cost_cny"] + float(stat.get("cost_cny", 0.0) or 0.0), 6)
    return {"nodes": out, "total": total}


# ---------------------------------------------------------------- 熔断


def tool_is_tripped(failures: dict[str, int] | None, tool: str, threshold: int) -> bool:
    """这个工具是不是已经连续失败太多次、不该再调了。"""
    if threshold <= 0:
        return False
    return int((failures or {}).get(tool, 0) or 0) >= threshold


def bump_tool_failure(failures: dict[str, int] | None, tool: str, failed: bool) -> dict[str, int]:
    """更新工具的连续失败计数。成功一次就清零——不是"一生失败"。"""
    out = dict(failures or {})
    if failed:
        out[tool] = int(out.get(tool, 0) or 0) + 1
    else:
        out.pop(tool, None)
    return out
