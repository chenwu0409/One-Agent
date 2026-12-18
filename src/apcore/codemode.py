"""代码编排（Code Mode 等价物）：让模型写一小段 JS 去编排工具。

**为什么要有它**：早先模型编排工具只有一个办法——一轮里报好几个工具调用，
产品替它并行跑。差在两处：模型**看不到**并行的中间结果（每个工具的原始返回
都进上下文），也**不能**在中间加工（取回来的一堆东西没法先筛一遍再进上下文）。
OpenCode 的 Code Mode 就是解这个：模型写一小段 JS 自己去调工具，
中间值留在脚本里，只有最后 return 出来的那一份进上下文。

**四条纪律**（对齐 OpenCode 的那条授权面口径）：

1. **沙箱里没有文件系统、没有网络、没有定时器**，也不能 eval——
   脚本能碰到的只有「工具目录里列着的那些工具」。
2. **权限不由脚本说了算**：脚本里的每一次工具调用都回到后台，
   **过一遍现有的沙箱闸门**（`sandbox.classify`）——放行的才真跑，
   要人批准的直接告诉脚本"这里等不了人"。
3. **只在既有授权面里编排**：能编排的工具就是这一轮本来就绑给模型的那几个，
   一个不多（沿用 `sandbox`／`tool_gate` 口径，不另开一套）。
4. **中间值不进上下文**：脚本 return 的那一份才给模型；
   工具的原始返回只在脚本里流转。

**运行时**：一段受限的 JS 跑在独立进程里（`codemode_runner.mjs`，
Node 的 vm 沙箱 + 权限模型）。找不到可用的 JS 运行时时**如实说**，
不假装能做——这一层不做"降级凑合"。
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Sequence

from . import sandbox
from .tool_gate import tool_error_text

#: 跑脚本的那个 JS 文件（跟着包一起走）。
RUNNER = Path(__file__).with_name("codemode_runner.mjs")

#: 并行跑只读工具时最多几个同时跑。
MAX_PARALLEL = 4

#: 脚本里**不开放**编排的工具：
#: - `code_mode` 自己（不许递归）；
#: - `delegate_task`（委派在主图里有专门的编排：后台跑、先占位后回填，
#:   放进脚本里会绕开那套，回报也接不回来）。
BLOCKED_IN_CODEMODE = {"code_mode", "delegate_task"}

#: 可以**并行**跑的只读工具：读文件、读文档、读图、联网取数。
#:
#: 分界只有一条：**会不会改东西**。会改的（写文件、记台账、跑命令…）一律串行
#: ——并行会打架。这份名单与主图那份是同一份（主图从这儿取）。
PARALLEL_SAFE_TOOLS = frozenset(
    {
        "read_file",
        "read_file_chunk",
        "read_fetched",
        "read_document",
        "read_image",
        "http_fetch",
        "web_search",
        "weather_forecast",
        "summarize_sales_csv",
    }
)

_LAUNCHER_CACHE: dict[str, Any] = {}
_LAUNCHER_LOCK = threading.Lock()


# --------------------------------------------------------------------------
# 运行时（找得到一个能跑 JS 的东西）
# --------------------------------------------------------------------------


def _node_on_path() -> str | None:
    return shutil.which("node")


def _electron_as_node() -> str | None:
    """桌面端自带的 Electron 当 Node 用（`ELECTRON_RUN_AS_NODE=1`）。

    为什么要有这条退路：打包后的工作台**不带 node 命令**，
    但 Electron 自己就带一份 Node 运行时——用它就等于"开箱有"。
    """
    here = Path(__file__).resolve()
    for base in [here.parent.parent.parent, here.parent.parent]:
        candidate = base / "desktop" / "node_modules" / "electron" / "dist" / "electron.exe"
        if candidate.is_file():
            return str(candidate)
        candidate = base / "desktop" / "node_modules" / "electron" / "dist" / "electron"
        if candidate.is_file():
            return str(candidate)
    return None


def _node_major(version: str) -> int:
    digits = ""
    for ch in str(version or "").strip().lstrip("v"):
        if ch.isdigit():
            digits += ch
        else:
            break
    try:
        return int(digits)
    except ValueError:
        return 0


def _permission_args(command: list[str], env: dict[str, str]) -> list[str]:
    """能开权限模型就开（纵深防御：脚本就算逃出去也读不到文件、连不上网）。

    Node 23 起是 `--permission`，20～22 是实验版的 `--experimental-permission`，
    更早没有——没有就没有，不硬塞。
    """
    try:
        proc = subprocess.run(
            [*command, "--version"],
            capture_output=True,
            text=True,
            timeout=20,
            env=env,
        )
        version = (proc.stdout or "").strip()
    except Exception:  # noqa: BLE001  取不到版本就不开权限模型
        return []
    major = _node_major(version)
    flag = "--permission" if major >= 23 else ("--experimental-permission" if major >= 20 else "")
    if not flag:
        return []
    # 入口脚本自己得能读：只放行这一个文件。
    return [flag, f"--allow-fs-read={RUNNER}"]


def launcher() -> tuple[list[str], dict[str, str]] | None:
    """找得出一个能跑脚本的运行时吗？（命令 + 环境变量）"""
    with _LAUNCHER_LOCK:
        if "value" in _LAUNCHER_CACHE:
            return _LAUNCHER_CACHE["value"]

    value: tuple[list[str], dict[str, str]] | None = None
    override = str(os.environ.get("AP_CODE_MODE_NODE", "") or "").strip()
    if override and Path(override).is_file():
        value = ([override], dict(os.environ))
    else:
        node = _node_on_path()
        if node:
            # 环境变量要**整份**传过去：空环境会让 Node 起不来
            # （连随机数种子都读不到，启动就断言失败）。
            value = ([node], dict(os.environ))
        else:
            electron = _electron_as_node()
            if electron:
                value = ([electron], {**os.environ, "ELECTRON_RUN_AS_NODE": "1"})
    if value is not None:
        command, env = value
        value = (command + _permission_args(command, env), env)
    with _LAUNCHER_LOCK:
        _LAUNCHER_CACHE["value"] = value
    return value


def runtime_available() -> bool:
    """这一台机器上能不能做代码编排。"""
    return launcher() is not None and RUNNER.is_file()


def reset_runtime_cache() -> None:
    """清掉运行时的查找结果（测试用）。"""
    with _LAUNCHER_LOCK:
        _LAUNCHER_CACHE.clear()


# --------------------------------------------------------------------------
# 工具目录
# --------------------------------------------------------------------------


def _tool_params(tool: Any) -> dict[str, str]:
    """这个工具要哪些参数（名字 + 大致类型），给模型看。"""
    schema = getattr(tool, "args_schema", None)
    out: dict[str, str] = {}
    fields = getattr(schema, "model_fields", None)
    if isinstance(fields, dict):
        for name, field in fields.items():
            annotation = str(getattr(field, "annotation", "") or "")
            out[str(name)] = annotation.replace("typing.", "").replace("<class '", "").replace("'>", "")
    if not out:
        for name in (getattr(tool, "args", None) or {}):
            out[str(name)] = "any"
    return out


def build_catalog(tools: Sequence[Any]) -> dict[str, Any]:
    """这一轮能编排的工具目录（名字 → 说明 + 参数）。

    **只有这一轮本来就绑给模型的工具**——能编排的就是本来就能调的，
    一个不多（授权面不扩大）。
    """
    catalog: dict[str, Any] = {}
    for tool in tools or ():
        name = str(getattr(tool, "name", "") or "")
        if not name or name in BLOCKED_IN_CODEMODE:
            continue
        catalog[name] = {
            "description": str(getattr(tool, "description", "") or "")[:600],
            "params": _tool_params(tool),
        }
    return catalog


# --------------------------------------------------------------------------
# 跑一段脚本
# --------------------------------------------------------------------------


def _write_line(proc: subprocess.Popen, lock: threading.Lock, payload: dict[str, Any]) -> None:
    line = json.dumps(payload, ensure_ascii=False) + "\n"
    with lock:
        try:
            assert proc.stdin is not None  # noqa: S101  起进程时一定给了 stdin
            proc.stdin.write(line)
            proc.stdin.flush()
        except Exception:  # noqa: BLE001  管道关了就算了，错误会由超时兜住
            pass


def _execute_tool(
    tool: Any,
    name: str,
    args: dict[str, Any],
) -> tuple[bool, Any]:
    """跑一个已放行的工具调用，返回 (成功吗, 值)。"""
    try:
        out = tool.invoke(args)
    except Exception as exc:  # noqa: BLE001 失败也要让脚本知道原因
        return False, tool_error_text(exc)
    if isinstance(out, str):
        return True, out
    return True, str(out)


def run_script(
    code: str,
    tools: Sequence[Any],
    *,
    grants: dict[str, Any] | None = None,
    scope: str | None = None,
    timeout_seconds: int = 30,
    max_calls: int = 12,
    max_output_chars: int = 20000,
    readonly_names: Sequence[str] | None = None,
) -> str:
    """跑一段编排脚本，把**最后那一份结果**给模型。

    返回的就是给模型看的那段文字（出错时是人话，不是异常栈）。
    """
    if not runtime_available():
        return (
            "这一台机器上没有可用的 JavaScript 运行时，代码编排做不了。"
            "请改用普通的工具调用（一次报几个调用也可以并行）。"
        )
    catalog = build_catalog(tools)
    if not catalog:
        return (
            "这一轮没有可以编排的工具（工具目录是空的）。"
            "请直接用普通的工具调用。"
        )

    start = launcher()
    assert start is not None  # noqa: S101  上面的可用性判定已经保证
    command, env = start
    catalog_json = json.dumps(catalog, ensure_ascii=False)

    try:
        proc = subprocess.Popen(  # noqa: S603  命令是我们自己拼的，不是模型给的
            [*command, str(RUNNER)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
    except Exception as exc:  # noqa: BLE001 起不来就如实说
        return f"代码编排起不来运行时：{type(exc).__name__}: {exc}"

    tool_map = {str(getattr(t, "name", "")): t for t in tools or ()}
    stdin_lock = threading.Lock()
    # 并行名单：默认就是那份只读名单（不给就按只读名单算）。
    readonly = {
        str(n) for n in (readonly_names if readonly_names is not None else PARALLEL_SAFE_TOOLS)
    }
    calls: list[str] = []
    calls_lock = threading.Lock()
    deadline = time.monotonic() + max(5, int(timeout_seconds))

    def finish(message: str) -> str:
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
        return message

    def handle_call(message: dict[str, Any]) -> None:
        """脚本里的一次工具调用：过沙箱 → 真跑 → 把结果送回脚本。"""
        name = str(message.get("name", "") or "")
        call_id = str(message.get("id", "") or "")
        try:
            args = json.loads(str(message.get("argsJson", "") or "{}"))
        except Exception:  # noqa: BLE001
            args = {}
        if not isinstance(args, dict):
            args = {}
        with calls_lock:
            calls.append(name)
            count = len(calls)
        if count > max_calls:
            payload = {
                "ok": False,
                "error": f"工具调用次数超过上限（{max_calls} 次），这次不再执行。",
            }
            _write_line(proc, stdin_lock, {
                "kind": "result", "id": call_id, "payloadJson": json.dumps(payload, ensure_ascii=False)
            })
            return
        if name not in catalog or name not in tool_map:
            payload = {"ok": False, "error": f"工具不存在或不在这一轮的工具目录里：{name}"}
            _write_line(proc, stdin_lock, {
                "kind": "result", "id": call_id, "payloadJson": json.dumps(payload, ensure_ascii=False)
            })
            return
        decision = sandbox.classify(name, args, grants=grants, scope=scope)
        if decision.action == sandbox.DENY:
            payload = {"ok": False, "error": f"[未执行] {name}：{decision.reason}"}
        elif decision.action == sandbox.APPROVE:
            payload = {
                "ok": False,
                "error": (
                    f"{name} 需要人工确认，代码编排里等不了人——"
                    "请把它作为一次普通的工具调用单独调（那样才会问主人）。"
                ),
            }
        else:
            ok, value = _execute_tool(tool_map[name], name, args)
            payload = {"ok": ok, "value": value} if ok else {"ok": False, "error": value}
        _write_line(proc, stdin_lock, {
            "kind": "result", "id": call_id, "payloadJson": json.dumps(payload, ensure_ascii=False)
        })

    executor = ThreadPoolExecutor(max_workers=MAX_PARALLEL, thread_name_prefix="codemode")
    pending: list[Any] = []
    lines: "queue.Queue[str]" = queue.Queue()
    reader_done = threading.Event()

    def _reader() -> None:
        """后台读子进程的话——主线程要能一边等、一边看表（不然超时管不住）。"""
        try:
            assert proc.stdout is not None  # noqa: S101
            for raw in proc.stdout:
                lines.put(raw)
        except Exception:  # noqa: BLE001 管道断了就当读完了
            pass
        finally:
            reader_done.set()

    reader = threading.Thread(target=_reader, name="codemode-reader", daemon=True)
    reader.start()
    try:
        _write_line(proc, stdin_lock, {
            "kind": "start", "code": str(code or ""), "catalog": catalog_json
        })
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return finish(
                    f"代码编排超时（超过 {int(timeout_seconds)} 秒），已停掉。"
                    "请把脚本拆小一点再试。"
                )
            try:
                raw = lines.get(timeout=min(1.0, remaining))
            except queue.Empty:
                if reader_done.is_set() and lines.empty():
                    return finish("代码编排没有返回结果（运行时提前退出）。")
                continue
            line = raw.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except Exception:  # noqa: BLE001 不是协议行就当没看见
                continue
            kind = str(message.get("kind", "") or "")
            if kind == "call":
                name = str(message.get("name", "") or "")
                if name in readonly:
                    # 只读的并行跑：模型一次查几样东西时，等待时间就是省下来的时间。
                    pending.append(executor.submit(handle_call, message))
                else:
                    # 会改东西的照旧串行：两个动作同时改同一个文件会打架。
                    handle_call(message)
            elif kind == "done":
                value = str(message.get("valueJson", "") or "")
                try:
                    parsed = json.loads(value)
                except Exception:  # noqa: BLE001
                    parsed = None
                if isinstance(parsed, str):
                    # 脚本 return 的是一段文字 → 原样给模型（不套一层引号）。
                    text = parsed
                elif parsed is None:
                    text = value
                else:
                    text = json.dumps(parsed, ensure_ascii=False)
                if len(text) > max_output_chars:
                    text = text[:max_output_chars] + f"\n（已截断，原文 {len(text)} 字）"
                summary = ""
                with calls_lock:
                    if calls:
                        counted = {n: calls.count(n) for n in sorted(set(calls))}
                        summary = "（编排里调过：" + "、".join(
                            f"{n}×{c}" for n, c in counted.items()
                        ) + "）"
                return finish(text + ("\n" + summary if summary else ""))
            elif kind == "error":
                return finish(f"脚本执行出错：{str(message.get('message', '') or '未知错误')}")
    finally:
        for future in pending:
            future.cancel()
        executor.shutdown(wait=False)
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except Exception:  # noqa: BLE001
            pass
    return finish("代码编排没有返回结果。")


# --------------------------------------------------------------------------
# 给模型看的说明
# --------------------------------------------------------------------------


def tool_instructions(catalog: dict[str, Any]) -> str:
    """给模型的一段说明：脚本怎么写、边界在哪。"""
    lines = [
        "写一小段 JavaScript 去编排工具。规则：",
        "1. 只能调 tools 里的工具（下面列的就是全部）；参数是一个对象。",
        "2. 可以 await，也可以用 Promise.all 并行调几个只读工具。",
        "3. 工具的原始返回只在脚本里流转——**中间值不进上下文**；"
        "只有你 return 出来的那一份才会给模型看。",
        "4. 脚本里没有文件系统、没有网络、没有定时器，也不能 eval。",
        "5. 需要人工确认的工具在脚本里调不了（会明确告诉你），"
        "那种请作为一次普通的工具调用单独调。",
        "6. 用 return 给出结果；用 text(x) 把对象转成字符串。",
        "工具目录：",
    ]
    for name, info in (catalog or {}).items():
        params = ", ".join(f"{k}" for k in (info.get("params") or {}))
        desc = str(info.get("description", "") or "").strip().splitlines()
        first = desc[0] if desc else ""
        lines.append(f"- tools.{name}({{{params}}})：{first}")
    return "\n".join(lines)
