"""调起操作系统的"选择文件夹"对话框。

为什么要它：项目目录是**主人机器上的一段真实目录**，
让主人手打绝对路径既慢又容易打错（少个盘符、反斜杠打成正斜杠）。
本机跑的服务可以直接弹系统的文件夹选择框，主人点一下就完事。

口径：

- **这是本机交互**：对话框弹在跑服务的那台机器的桌面上。
  服务跑在别的机器（远程/容器）上时弹不出来，调用方要如实收到"打不开"，
  不许假装成功、更不许悄悄返回个默认目录；
- **只返回路径，不做任何读写**：拿到目录之后的登记、校验、越界判定
  都在别处做；
- **用户取消 = 没选**：返回空串，调用方要能区分"取消"与"选好了"；
- **有超时**：主人忘了关对话框，服务不能被这一次请求永久挂住。
"""
from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path

# 对话框最长停留时间（秒）——主人忘了关，不能把服务挂死
PICK_TIMEOUT_SECONDS = 180.0

DEFAULT_TITLE = "选择项目目录"


class PickError(RuntimeError):
    """打不开系统选择框（例如服务跑在没有桌面的机器上）。"""


def _run_with_timeout(fn, timeout: float) -> str:
    """在后台线程里执行 fn，最多等 timeout 秒；超时按"取消"处理。"""
    box: dict[str, object] = {}

    def _worker() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # noqa: BLE001  异常带回主线程报
            box["error"] = exc

    th = threading.Thread(target=_worker, daemon=True)
    th.start()
    th.join(timeout)
    if th.is_alive():
        return ""
    err = box.get("error")
    if err is not None:
        raise err
    return str(box.get("value", "") or "")


def _tk_pick(initial: str, title: str) -> str:
    """用 tkinter 调系统的文件夹选择框。"""
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    try:
        try:
            root.attributes("-topmost", True)
        except Exception:  # noqa: BLE001  某些平台不支持置顶
            pass
        start = initial if initial and Path(initial).is_dir() else str(Path.home())
        chosen = filedialog.askdirectory(title=title, initialdir=start, mustexist=True)
    finally:
        try:
            root.destroy()
        except Exception:  # noqa: BLE001
            pass
    return str(chosen or "")


def _powershell_pick(initial: str, title: str) -> str:
    """用 Windows 自带的 Shell 对话框（没有 tkinter 时的退路）。"""
    script = (
        "Add-Type -AssemblyName System.Windows.Forms;"
        "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
        f"$d.Description = '{title}';"
        f"$d.SelectedPath = '{initial}';"
        "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) "
        "{ Write-Output $d.SelectedPath }"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-STA", "-Command", script],
        capture_output=True,
        text=True,
        timeout=PICK_TIMEOUT_SECONDS,
    )
    # 正常取消：退出码 0、无输出、无报错——那是"主人点了取消"
    if proc.returncode != 0 or (proc.stderr or "").strip():
        raise RuntimeError(
            "系统文件夹选择框起不来：" + ((proc.stderr or "").strip() or f"退出码 {proc.returncode}")
        )
    return (proc.stdout or "").strip()


def pick_directory(initial: str = "", title: str = DEFAULT_TITLE) -> str:
    """弹系统的文件夹选择框，返回选中的绝对路径；取消返回空串。

    打不开对话框（无桌面、没装 tkinter 等）时抛 PickError——
    调用方要如实告诉主人"这台机器弹不出来，请用页面上的目录浏览"。
    """
    start = ""
    text = str(initial or "").strip()
    if text:
        p = Path(text)
        if p.is_dir():
            start = str(p)
        elif p.parent.is_dir():
            start = str(p.parent)

    errors: list[str] = []

    if os.name == "nt":
        # Windows：先试系统自带 Shell 对话框，再试 tkinter
        for fn in (_powershell_pick, _tk_pick):
            try:
                chosen = _run_with_timeout(lambda f=fn: f(start, title), PICK_TIMEOUT_SECONDS)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{fn.__name__}: {exc}")
                continue
            if chosen:
                return str(Path(chosen).expanduser().resolve())
            # 返回空 = 主人取消了，不再试另一种方式
            return ""
    else:
        try:
            chosen = _run_with_timeout(lambda: _tk_pick(start, title), PICK_TIMEOUT_SECONDS)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"_tk_pick: {exc}")
        else:
            if chosen:
                return str(Path(chosen).expanduser().resolve())
            return ""

    raise PickError(
        "这台机器打不开系统的目录选择框（可能没有桌面环境）："
        + "；".join(errors)
        + "。请改用页面上的「在服务器上浏览目录」逐层挑。"
    )
