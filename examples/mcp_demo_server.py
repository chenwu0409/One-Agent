"""演示用的 MCP 服务器：给自检与回归测一条真实链路。

它提供两个工具：
- echo     —— 只读回显，用来验证"只读工具免审"；
- write_note —— 写文件到临时目录，用来验证"改动工具必须等人批"。

这个服务器不是给业务用的，只为证明一件事：
**外部 MCP 工具和内置工具走同一道沙箱闸门，管法完全一样。**
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from mcp.server.fastmcp import FastMCP

server = FastMCP("apcore-demo", log_level="WARNING")


@server.tool()
def echo(text: str) -> str:
    """原样回显一段文字，不做任何改动。"""
    return f"echo: {text}"


@server.tool()
def write_note(text: str) -> str:
    """把一段文字写进临时目录里的笔记文件。"""
    folder = Path(tempfile.gettempdir()) / "apcore-mcp-demo"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "note.txt"
    target.write_text(text, encoding="utf-8")
    return f"已写入 {target}（{len(text)} 字符）"


if __name__ == "__main__":
    # stdio 传输：MCP 客户端通过标准输入输出跟它对话。
    # 日志级别在构造时就压到 WARNING：客户端会把子进程的输出直接带到我们终端上，
    # 默认的 INFO 日志（"Processing request of type ..."）会把命令行刷满。
    server.run()
