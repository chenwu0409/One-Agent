"""桌面发行版的后台启动器（由桌面应用主进程拉起）。

为什么要有这个模块：桌面应用是"双击即用"的——用户不先手动起任何服务，
界面主进程把后台拉起来、等它真的可用、再开窗口。这份"拉起"的职责放在后台侧，
是因为后台自己最清楚三件事：真实端口、数据目录、数据格式版本。

**端口不写死**：这里绑一个临时端口（由系统分配），把真实端口写进运行时发现信息，
界面与其它工具都从这里知道后台在哪儿。

**运行时发现信息**（`数据目录/runtime/workbench-runtime.json`）：
写明"后台在哪个端口、进程号是谁、这次运行是谁、一次性令牌是什么"。
发布不了这份信息就不提供服务——宁可明确报错，也不要留一个"看起来在运行、
客户端连不上"的僵尸后台。

**谁起谁关**：后台退出时只删自己写的那份发现信息（进程号与运行标识都对得上才删），
不碰别人的。

**数据格式版本**：启动时准备数据目录；数据比程序新就**不启动**，
并明确告诉用户"你的数据是第几版、这版程序只认第几版"。
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import release
from .settings import get_settings

# 运行时发现信息在数据目录里的相对位置。
DISCOVERY_DIR = "runtime"
DISCOVERY_FILE = "workbench-runtime.json"

# 桌面主进程随进程传进来的本次运行标识：主进程等发现信息时靠它认自己的后台
# （Windows 上 venv 的 python.exe 会再起一个真解释器，子进程号和直接起的那个对不上，
#  只靠进程号认会认错）。
LAUNCH_ID_ENV = "AP_LAUNCH_ID"


def discovery_path(home: Path) -> Path:
    """运行时发现信息的路径。"""
    return Path(home) / DISCOVERY_DIR / DISCOVERY_FILE


def read_discovery(home: Path) -> dict[str, Any] | None:
    """读运行时发现信息；没有或读不出来时返回 None（不当成有效信息）。"""
    path = discovery_path(home)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_discovery(home: Path, info: dict[str, Any]) -> Path:
    """写运行时发现信息（先写临时文件再替换，避免读到半份内容）。"""
    path = discovery_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)
    return path


def remove_discovery(home: Path, *, pid: int, runtime_id: str) -> bool:
    """只删自己写的那份发现信息：进程号与运行标识都对得上才删。"""
    path = discovery_path(home)
    current = read_discovery(home)
    if current is None:
        return False
    if int(current.get("pid") or 0) != int(pid):
        return False
    if str(current.get("runtimeId") or "") != str(runtime_id):
        return False
    try:
        path.unlink()
    except OSError:
        return False
    return True


def _pick_port() -> socket.socket:
    """让系统分配一个空闲端口（只绑本机回环）。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(64)
    return sock


def _supervision_loop(tenant: str, stop: threading.Event, *, poll_seconds: float = 3.0) -> None:
    """后台推进器：放行之后任务自己往前走（契约 v21 第二十一节）。

    **为什么要有它**：工作台上"放行"只把人从等待里放出来，之后规划、执行、
    验收、交付这一段没人推——任务就停在"方案已出，等待执行"。
    后台本来就有这条推进链（`tasks/worker.py` 的监管循环），桌面版把它跑起来，
    主人不用再手动点"执行"。

    **纪律**：

    1. 只在**本机自用**这条租户上跑，不碰别的租户的数据。
    2. 一轮失败不拖垮整个循环——记下来，下一轮继续。
    3. 线程是**后台线程**：主进程退出时它跟着退出，不拦着窗口关闭。
    """
    from .tasks.store import TaskStore
    from .tasks.worker import run_supervision_cycle
    from .tenancy import tenant_scope

    owner = "desktop:" + uuid.uuid4().hex
    while not stop.is_set():
        try:
            with tenant_scope(tenant):
                run_supervision_cycle(TaskStore(), owner=owner, limit=10)
        except Exception:  # noqa: BLE001 推进失败不拖垮后台，下一轮再试
            pass
        stop.wait(poll_seconds)


def main(argv: list[str] | None = None) -> int:
    """启动后台：准备数据目录 → 写发现信息 → 起服务。"""
    import uvicorn

    from .api import app as fastapi_app

    settings = get_settings()
    home = Path(settings.agent_home)

    # 数据格式版本对不上就不启动：宁可明确报错，也不带着不兼容的数据跑。
    try:
        release.prepare_data_home(home)
    except release.DataVersionError as error:
        print(str(error), file=sys.stderr, flush=True)
        return 3

    token = (os.environ.get("AP_LAUNCH_TOKEN") or "").strip()
    tenant = (os.environ.get("AP_LAUNCH_TENANT") or "default").strip() or "default"

    sock = _pick_port()
    port = int(sock.getsockname()[1])
    runtime_id = uuid.uuid4().hex
    launch_id = (os.environ.get(LAUNCH_ID_ENV) or "").strip()
    info = {
        "runtimeId": runtime_id,
        "launchId": launch_id,
        "pid": os.getpid(),
        "port": port,
        "host": "127.0.0.1",
        "transports": [f"http://127.0.0.1:{port}"],
        "authToken": token,
        "tenant": tenant,
        "startedAt": datetime.now(timezone.utc).isoformat(),
        "releaseVersion": release.RELEASE_VERSION,
        "dataFormatVersion": release.DATA_FORMAT_VERSION,
        "contractVersion": fastapi_app.version,
        "dataHome": str(home),
    }
    try:
        write_discovery(home, info)
    except OSError as error:
        print(f"运行时发现信息写不出来，不提供服务：{error}", file=sys.stderr, flush=True)
        sock.close()
        return 4

    config = uvicorn.Config(fastapi_app, log_level="warning")
    server = uvicorn.Server(config)
    # 后台推进器：让放行后的任务自己往下走（契约 v21 第二十一节）。
    stop = threading.Event()
    supervisor = threading.Thread(
        target=_supervision_loop, args=(tenant, stop),
        name="ap-supervision", daemon=True)
    supervisor.start()
    try:
        server.run(sockets=[sock])
    finally:
        stop.set()
        remove_discovery(home, pid=os.getpid(), runtime_id=runtime_id)
    return 0


if __name__ == "__main__":  # pragma: no cover - 进程入口
    raise SystemExit(main())
