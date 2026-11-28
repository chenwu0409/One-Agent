"""工具层：文件读写、受控 shell、账本写入。

三条纪律：
1. 大输出落盘，只回预览，并明确提示不能从预览推断成功。
2. 危险命令先拦后问，不依赖模型自觉。
3. 写文件即登记产物，产物清单由系统生成，不让模型手写。
"""
from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path
from typing import Any

from langchain_core.tools import tool

from .memory import layers
from .settings import get_settings

MAX_INLINE = 8000
SHELL_PREVIEW = 1200
_MAX_FETCH_BYTES = 1_000_000  # 单次联网取数最多读 1MB

# 工具层的最后一道网：这些命令名出现就拒（整词连续出现才算）。
# 与 config/sandbox.yaml 的 shell.deny_commands 同口径，
# 那份是配置（可按租户/场景改），这份是代码里的兜底（配置读不到时也拦得住）。
#
# 注意：只认**整词**。URL 里的查询参数（`?format=%l`）不是命令名——
# 按整串正则匹配会把一次正常的联网查询误判成"要格式化磁盘"。
DENY_COMMANDS: list[list[str]] = [
    ["format"],
    ["rm", "-rf"],
    ["del", "/f"],
    ["rd", "/s"],
    ["git", "push"],
    ["shutdown"],
    ["reg", "delete"],
    ["mkfs"],
]


def _current_scope() -> str:
    """当前这次工具调用属于哪个 thread（图运行时才能取到）。

    取不到就返回空串——那说明这次调用不在图里（自检、单测、直接调用），
    按默认根处理，不猜。
    """
    try:
        from langgraph.config import get_config

        cfg = get_config() or {}
        return str((cfg.get("configurable") or {}).get("thread_id") or "")
    except Exception:  # noqa: BLE001 脱离图运行时退化成默认根
        return ""


def _root() -> Path:
    """这次工具调用的落脚点：项目目录优先，没有就用仓库本身。

    落脚点跟着**当前 thread 绑定的项目**走：同一个进程里跑两条对话，
    各自的读写范围互不干扰（项目 A 的对话碰不到项目 B 的目录）。
    """
    from .runtime_ctx import get_workspace

    scope = _current_scope()
    workspace = get_workspace(scope)
    if workspace:
        return Path(workspace)
    return get_settings().project_root


def _safe_path(raw: str) -> Path:
    p = Path(raw)
    if not p.is_absolute():
        p = _root() / p
    p = p.resolve()
    root = _root()
    if root not in p.parents and p != root:
        raise ValueError(f"路径越界，只允许访问项目目录: {p}")
    return p


def _spill(name: str, text: str) -> Path:
    # 落盘位置跟着当前租户走：不同租户的大文件输出不混在一起
    from .settings import ensure_home

    folder = ensure_home() / "archive"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def _preview(text: str, limit: int = SHELL_PREVIEW) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit // 2]
    tail = text[-limit // 2 :]
    return f"{head}\n...[中间省略 {len(text) - limit} 字符]...\n{tail}"


def _command_words_hit(command: str, words: list[str]) -> bool:
    """命令里是否出现了这一串命令名（**整词连续**出现才算）。"""
    tokens = re.findall(r"\S+", command)
    n = len(words)
    if n == 0 or len(tokens) < n:
        return False
    for i in range(len(tokens) - n + 1):
        if all(tokens[i + j].lower() == words[j].lower() for j in range(n)):
            return True
    return False


def _bash_isms(command: str) -> bool:
    """命令里有没有 bash 的写法（在这台 Windows 机器上不成立）。"""
    return "$?" in command or "; " in command or " ;" in command


@tool
def http_fetch(url: str, timeout_seconds: int = 20, max_chars: int = MAX_INLINE) -> str:
    """按网址取回内容（只读，不改任何东西，也不带任何身份信息）。

    什么时候用：查天气、查资料、读一个公开接口——凡是"给个网址拿内容"的事。
    为什么不走 shell：这台机器的命令行是 Windows 的 cmd，会把带 `&` 的网址拆坏，
    也会把 `;` 当普通字符粘在参数后面；这里直接发请求，网址原样送达。

    参数：
    - url：http:// 或 https:// 开头的完整网址
    - timeout_seconds：超时秒数（默认 20）
    - max_chars：最多回多少字符（超出的落盘，只回预览）

    返回：状态码 + 内容。接口报错时**错误说明也会带回来**（那才是有用的信息）。
    """
    import urllib.error
    import urllib.request

    raw = str(url or "").strip()
    if not raw:
        return "网址不能空：要给一个 http:// 或 https:// 开头的地址。"
    if not raw.lower().startswith(("http://", "https://")):
        return f"只支持 http:// 或 https:// 的网址（收到的是 {raw[:60]}）。"
    allowed = _allowed_domains()
    if allowed:
        host = raw.split("//", 1)[-1].split("/", 1)[0].split("@")[-1].split(":")[0].lower()
        if not any(host == d or host.endswith("." + d) for d in allowed):
            return (
                f"这个域名不在允许联网取数的名单里：{host}。"
                f"允许的是：{'、'.join(allowed)}"
            )

    req = urllib.request.Request(
        raw,
        headers={"User-Agent": "apcore-agent/1.0 (+read-only fetch)"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=max(1, int(timeout_seconds))) as resp:
            status = int(getattr(resp, "status", 0) or 0)
            content_type = str(resp.headers.get("Content-Type", "") or "")
            body = resp.read(_MAX_FETCH_BYTES)
    except urllib.error.HTTPError as exc:
        # 接口自己报的错（400/404…）也要带回：那句话才是有用的信息
        try:
            body = exc.read(_MAX_FETCH_BYTES)
        except Exception:  # noqa: BLE001 读不到正文就只报状态码
            body = b""
        text = body.decode("utf-8", errors="replace")
        if len(text) > max_chars:
            spill = _spill(f"http-{hashlib.sha1(text.encode()).hexdigest()[:10]}.txt", text)
            text = _preview(text, max_chars)
            return f"[HTTP {exc.code}] 内容过长已落盘: {spill}\n{text}"
        return f"[HTTP {exc.code}] {text}"
    except urllib.error.URLError as exc:
        return f"取不到内容：{exc.reason}（网址：{raw[:120]}）"
    except Exception as exc:  # noqa: BLE001 网络异常一律如实报，不编内容
        return f"取不到内容：{exc}（网址：{raw[:120]}）"

    text = body.decode("utf-8", errors="replace")
    head = f"[HTTP {status} {content_type}]" if content_type else f"[HTTP {status}]"
    if len(text) > max_chars:
        spill = _spill(f"http-{hashlib.sha1(text.encode()).hexdigest()[:10]}.txt", text)
        return (
            f"{head} 内容过长已落盘: {spill}（共 {len(text)} 字符）\n"
            "注意：不能从预览推断内容完整或正确。\n"
            + _preview(text, max_chars)
        )
    return f"{head}\n{text}"


def _allowed_domains() -> list[str]:
    """允许联网取数的域名（空 = 不限）。

    口径写在 config/sandbox.yaml 的 network.allowed_domains，
    留空表示不限；填了就只有名单里的域名能取。
    """
    try:
        from .settings import load_sandbox_config

        rules = (load_sandbox_config().get("network", {}) or {})
    except Exception:  # noqa: BLE001 读不到配置就按"不限"处理
        return []
    return [str(x).strip().lower() for x in (rules.get("allowed_domains") or []) if str(x).strip()]


@tool
def read_file(path: str, max_chars: int = MAX_INLINE) -> str:
    """读取项目内文件的文本内容。超长内容会自动落盘，只回预览。"""
    target = _safe_path(path)
    if not target.exists():
        return f"文件不存在: {target}"
    if target.is_dir():
        entries = sorted(p.name for p in target.iterdir())
        return "目录内容: " + ", ".join(entries[:200])
    text = target.read_text(encoding="utf-8", errors="replace")
    if len(text) > max_chars:
        spill = _spill(f"read-{hashlib.sha1(text.encode()).hexdigest()[:10]}.txt", text)
        return (
            f"[大文件已落盘] {target} 共 {len(text)} 字符，完整内容: {spill}\n"
            "注意：不能从以下预览判断文件完整或正确。\n"
            + _preview(text)
        )
    return text


@tool
def write_file(path: str, content: str, purpose: str = "") -> str:
    """写入或覆盖项目内文件，并自动登记到产物清单。"""
    target = _safe_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    sha = hashlib.sha1(content.encode()).hexdigest()[:12]
    layers.register_artifact(str(target), purpose=purpose, sha=sha)
    return f"已写入 {target}，sha={sha}，已登记产物（verified=false）"


@tool
def run_shell(command: str, timeout_seconds: int = 120) -> str:
    """在项目目录执行受控命令。危险命令会被拦截；超长输出自动落盘。

    **这是 Windows 的命令行（cmd），不是 bash**——写法要按 Windows 的来：
    - 多条命令用 `&&` 连接；`;` **不是**分隔符（它会被当成普通字符粘在参数后面）；
    - 退出码用 `%ERRORLEVEL%`，`$?` 是 bash 的写法，在这里没有意义；
    - 带查询串的 URL（`?a=1&b=2`）要整体加引号，`&` 在引号里才不会被拆开；
    - 想按 URL 取数据，用 `http_fetch` 工具更省事（不走命令行，不会被引号坑）。
    """
    from .sandbox import deny_command_hit

    for words in DENY_COMMANDS:
        if _command_words_hit(command, words):
            return (
                f"命令被拦截（命中危险命令 {' '.join(words)}），"
                "请改用可回滚的方式或申请人工确认。"
            )
    hit = deny_command_hit(command)
    if hit:
        return f"命令被拦截（命中危险命令 {hit}），请改用可回滚的方式或申请人工确认。"
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=str(_root()),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        return f"命令超时（>{timeout_seconds}s），已终止。建议拆小步骤。"
    out = (proc.stdout or "") + (("\n[stderr]\n" + proc.stderr) if proc.stderr else "")
    hint = ""
    if proc.returncode != 0 and _bash_isms(command):
        hint = (
            "\n[提示] 这台机器的命令行是 Windows 的 cmd：`;` 不是命令分隔符"
            "（用 `&&`），退出码用 `%ERRORLEVEL%`（`$?` 在这里无效）。"
            "取网页数据建议直接用 http_fetch 工具。"
        )
    if len(out) > MAX_INLINE:
        spill = _spill(f"shell-{hashlib.sha1(out.encode()).hexdigest()[:10]}.log", out)
        return (
            f"[输出过大已落盘] 完整内容: {spill}，退出码 {proc.returncode}\n"
            "注意：不能从预览推断命令成功，必须依据退出码与完整日志。\n"
            + _preview(out)
        )
    return f"[exit={proc.returncode}]\n{out}{hint}"


@tool
def record_decision(title: str, conclusion: str, reason: str, rejected: str = "无") -> str:
    """把一条决策写入 L1 决策日志，防止压缩后只记得结论忘了理由。"""
    return "已记录 " + layers.append_decision(title, conclusion, reason, rejected)


@tool
def record_refuted(attempt: str, cause: str, evidence: str = "无") -> str:
    """把一条已验证不通的路径写入 L1 已证伪清单，避免重复劳动。"""
    return "已记录 " + layers.append_refuted(attempt, cause, evidence)


@tool
def delegate_task(
    role: str,
    objective: str,
    acceptance: str = "",
    inputs: str = "",
    constraints: str = "",
    task_id: str = "",
    notes: str = "",
) -> str:
    """把一个子任务委派给独立子 Agent 执行（编码/代码评审/测试）。

    什么时候用：主任务里有独立、边界清楚、能被单独验证的子任务时，
    委派出去比自己一口气做完更稳，也省主 Agent 的上下文。

    参数说明：
    - role：coder（编码）/ reviewer（代码评审）/ tester（测试）三者选一
    - objective：这个子 Agent 要达成的目标，一句话说清
    - acceptance：完成判据，每行一条
    - inputs：相关文件路径或证据指针，每行一条
    - constraints：必须遵守的硬约束，每行一条（会与 L0 宪法叠加）
    - task_id：子任务编号，默认 T1
    - notes：补充说明

    返回：结构化回执（结论、证据指针、未完成项、产出物、消耗 token）。
    """
    from .subagents.delegate import delegate_to_text, split_items

    request = {
        "role": role,
        "objective": objective,
        "acceptance": split_items(acceptance),
        "inputs": split_items(inputs),
        "constraints": split_items(constraints),
        "task_id": task_id or "T1",
        "notes": notes,
    }
    return delegate_to_text(request)


def all_tools() -> list[Any]:
    return [
        read_file,
        write_file,
        run_shell,
        http_fetch,
        record_decision,
        record_refuted,
        delegate_task,
    ]


def token_cost(tools: list[Any]) -> tuple[int, int]:
    """工具签名的 token 成本：返回 (校准后估算, 未校准估算)。

    工具签名是跟着请求一起发出去、也要计费的一部分。
    实测 6 个工具约 900 token——不算进载荷估算，一次调用的真实成本会被低估一半，
    预算闸门就形同虚设。所以每个绑了工具的调用都要把它算进去。
    """
    if not tools:
        return 0, 0
    import json

    from langchain_core.utils.function_calling import convert_to_openai_tool

    from .memory.assemble import estimate_tokens, raw_estimate_tokens

    schemas = [convert_to_openai_tool(t) for t in tools]
    text = json.dumps(schemas, ensure_ascii=False, default=str)
    return estimate_tokens(text), raw_estimate_tokens(text)
