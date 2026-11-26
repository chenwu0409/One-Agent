"""MCP 工具接入层：把外部 MCP 服务器的工具接进 Agent，并交给沙箱管。

为什么单独一层：
MCP 服务器是别人写的，我们不知道它的工具到底会干什么。所以接进来的工具
一律走**同一道沙箱闸门**（sandbox.classify），口径写在 config/sandbox.yaml 的
`mcp:` 段里：

- 登记为只读的工具 → 自动放行；
- 登记为改动的工具 → 等人批；
- **没登记的工具 → 按最严口径处理（要审批）**，因为我们不知道它会干什么。

工具命名：`mcp__<服务器>__<工具>`。带命名空间是为了不和内置工具撞名
（外部服务器很常见地提供 read_file 这类名字）。

连接方式写在 config/mcp.yaml（唯一事实源）：stdio 起子进程，或 http 走远端。
连接失败不让整个图挂掉——记一条 trace，这个服务器的工具这次就当没有。
"""
from __future__ import annotations

import asyncio
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from .sandbox import mcp_tool_name, parse_mcp_tool_name
from .settings import load_mcp_config

PREFIX = "mcp__"

DEFAULT_CALL_TIMEOUT = 120.0
DEFAULT_CONNECT_TIMEOUT = 30.0


@dataclass
class ServerSpec:
    """一个 MCP 服务器的接入方式。"""

    name: str
    transport: str = "stdio"  # stdio | http | sse
    command: str = ""
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    cwd: str = ""
    url: str = ""
    enabled: bool = True

    @property
    def key(self) -> tuple[Any, ...]:
        return (
            self.name,
            self.transport,
            self.command,
            tuple(self.args),
            tuple(sorted(self.env.items())),
            self.cwd,
            self.url,
            self.enabled,
        )


@dataclass
class LoadResult:
    """一次加载的结果：拿到哪些工具、哪些服务器没连上。"""

    tools: list[Any] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _as_bool(value: Any, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def load_servers(config: dict[str, Any] | None = None) -> list[ServerSpec]:
    """读 MCP 服务器清单（config/mcp.yaml）。"""
    cfg = config if config is not None else load_mcp_config()
    raw = cfg.get("servers") or {}
    specs: list[ServerSpec] = []
    for name, spec in raw.items():
        if not isinstance(spec, dict):
            continue
        env = spec.get("env") or {}
        specs.append(
            ServerSpec(
                name=str(name),
                transport=str(spec.get("transport", "stdio")),
                command=str(spec.get("command", "")),
                args=[str(a) for a in (spec.get("args") or [])],
                env={str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {},
                cwd=str(spec.get("cwd", "")),
                url=str(spec.get("url", "")),
                enabled=_as_bool(spec.get("enabled", True), True),
            )
        )
    return specs


def enabled_servers(config: dict[str, Any] | None = None) -> list[ServerSpec]:
    """启用的服务器。默认全都不启用——要用先在配置里显式打开。"""
    return [s for s in load_servers(config) if s.enabled]


def tool_name(server: str, tool: str) -> str:
    """MCP 工具对外暴露的名字（与沙箱用的是同一套命名）。"""
    return mcp_tool_name(server, tool)


def parse_tool_name(name: str) -> tuple[str, str] | None:
    """从工具名里拆出 (服务器, 工具)；不是 MCP 工具就返回 None。"""
    return parse_mcp_tool_name(name)


def _resolve_command(command: str) -> str:
    """python / python3 用当前解释器跑，避免配置里写死路径。"""
    if command.lower() in {"python", "python3"}:
        return sys.executable
    return command


def _connection(spec: ServerSpec) -> dict[str, Any]:
    """把 ServerSpec 转成适配器要的连接参数。"""
    if spec.transport == "stdio":
        conn: dict[str, Any] = {
            "transport": "stdio",
            "command": _resolve_command(spec.command),
            "args": list(spec.args),
        }
        if spec.cwd:
            conn["cwd"] = spec.cwd
        if spec.env:
            # 继承当前环境，否则子进程拿不到 PATH 之类的基础环境
            conn["env"] = {**os.environ, **spec.env}
        return conn
    if not spec.url:
        raise ValueError(f"MCP 服务器 {spec.name} 用 {spec.transport} 接入但没给 url")
    return {"transport": spec.transport, "url": spec.url}


def _run_async(coro: Any, timeout: float) -> Any:
    """在同步代码里跑一个协程。

    图的节点是同步的，但 MCP 的客户端接口是异步的。这里把协程跑完取结果：
    - 当前线程没有事件循环 → 直接 asyncio.run；
    - 当前线程已经有事件循环（少见，但可能） → 另起一个线程跑，避免嵌套报错。
    """

    async def _with_timeout() -> Any:
        return await asyncio.wait_for(coro, timeout=timeout)

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_with_timeout())

    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, _with_timeout()).result()


def _normalize(out: Any) -> Any:
    """把 MCP 的内容块转成普通文本。

    MCP 工具返回的是内容块列表（text / image 等），直接丢给模型会很别扭。
    这里把文本块拼起来，其它类型的块只留一个说明，不假装看见了图片。
    """
    if not isinstance(out, list):
        return out
    texts: list[str] = []
    others: list[str] = []
    for block in out:
        if isinstance(block, dict):
            if block.get("type") == "text":
                texts.append(str(block.get("text", "")))
            else:
                others.append(str(block.get("type", "未知")))
        elif isinstance(block, str):
            texts.append(block)
        else:
            others.append(type(block).__name__)
    if not texts:
        return "（该工具没有返回文本内容）"
    text = "\n".join(t for t in texts if t)
    if others:
        text += f"\n（另有非文本内容：{', '.join(others)}）"
    return text


def _wrap(tool: Any, server: str, name: str, timeout: float) -> Any:
    """把适配器给的异步工具包成同步工具。

    适配器返回的工具只能 await 我们的执行器是同步的（tool.invoke），
    所以这里包一层：同步入口 → 异步调用 → 同步结果。
    """
    from langchain_core.tools import StructuredTool

    async def _acall(**kwargs: Any) -> Any:
        return await tool.ainvoke(kwargs)

    def _call(**kwargs: Any) -> Any:
        return _normalize(_run_async(_acall(**kwargs), timeout))

    return StructuredTool(
        name=name,
        description=tool.description or f"MCP 工具 {server}/{name}",
        args_schema=tool.args_schema,
        func=_call,
    )


_CACHE: dict[tuple[Any, ...], LoadResult] = {}


def clear_cache() -> None:
    """清掉加载缓存（自检与测试用）。"""
    _CACHE.clear()


def load_tools(
    servers: Sequence[ServerSpec] | None = None,
    *,
    timeout: float = DEFAULT_CALL_TIMEOUT,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    use_cache: bool = True,
) -> LoadResult:
    """连接 MCP 服务器，把它们的工具接进来。

    连不上的服务器记一条错误，不影响其它服务器，也不让整个图挂掉。
    """
    specs = list(servers) if servers is not None else enabled_servers()
    specs = [s for s in specs if s.enabled]
    if not specs:
        return LoadResult()

    key = tuple(s.key for s in specs)
    if use_cache and key in _CACHE:
        return _CACHE[key]

    result = LoadResult()
    if not specs:
        _CACHE[key] = result
        return result

    try:
        from langchain_mcp_adapters.client import MultiServerMCPClient
    except ImportError as exc:  # 依赖没装：当作没有 MCP 工具，而不是崩掉
        result.errors.append(f"未安装 MCP 依赖：{exc}")
        _CACHE[key] = result
        return result

    for spec in specs:
        try:
            connection = _connection(spec)
        except Exception as exc:  # noqa: BLE001  配置写错不该让整轮失败
            result.errors.append(f"{spec.name}: 配置有误：{exc}")
            continue

        # 一个服务器一个客户端：这样能确切知道每个工具属于哪个服务器，
        # 也避免一个服务器起不来拖垮其它服务器。
        client = MultiServerMCPClient({spec.name: connection})

        async def _fetch(client=client) -> list[Any]:
            return await client.get_tools()

        try:
            fetched = _run_async(_fetch(), connect_timeout)
        except Exception as exc:  # noqa: BLE001  服务器起不来是常事，记下来就行
            result.errors.append(f"{spec.name}: 连接失败：{type(exc).__name__}: {exc}")
            continue

        for tool in fetched:
            raw_name = str(getattr(tool, "name", "") or "")
            if not raw_name:
                continue
            name = tool_name(spec.name, raw_name)
            try:
                result.tools.append(_wrap(tool, spec.name, name, timeout))
            except Exception as exc:  # noqa: BLE001
                result.errors.append(f"{spec.name}/{raw_name}: 包装失败：{exc}")

    _CACHE[key] = result
    return result


def server_tools(spec: ServerSpec, **kwargs: Any) -> LoadResult:
    """只加载一个服务器的工具（自检与排查用）。"""
    kwargs.setdefault("use_cache", False)
    return load_tools([spec], **kwargs)


def describe_tools(servers: Sequence[ServerSpec] | None = None) -> list[dict[str, Any]]:
    """列出每个服务器提供了哪些工具（连不上也照列，标出来）。"""
    specs = list(servers) if servers is not None else enabled_servers()
    out: list[dict[str, Any]] = []
    for spec in specs:
        result = server_tools(spec)
        entry = {
            "server": spec.name,
            "transport": spec.transport,
            "connected": result.ok,
            "errors": list(result.errors),
            "tools": [t.name for t in result.tools],
        }
        out.append(entry)
    return out
