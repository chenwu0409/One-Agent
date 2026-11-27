"""在隔离环境里起一个控制台实例，供浏览器端到端实测。

用法：
    python scripts/serve_ui.py <临时目录> [端口]

- 数据目录指到 <临时目录>/home：不碰主人真实的 `.agent/`；
- <临时目录>/virtual-project 是一个临时"虚拟项目目录"：不碰任何真实仓库。

浏览器打开 http://127.0.0.1:<端口>/ 之后：
    切到「项目」标签 → 填名字与目录 → 登记 → 用它开新对话 → 勾「离线假模型」发消息
"""
from __future__ import annotations

import os
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
port = int(sys.argv[2]) if len(sys.argv) > 2 else 41431

home = root / "home"
project = root / "virtual-project"
home.mkdir(parents=True, exist_ok=True)
(project / "src").mkdir(parents=True, exist_ok=True)
if not (project / "README.md").exists():
    (project / "README.md").write_text(
        "# 虚拟项目\n\n这是一个用来自测的临时目录。\n", encoding="utf-8"
    )

os.environ["AP_HOME"] = str(home)
os.environ.setdefault("AP_STATE_BACKEND", "sqlite")

import uvicorn  # noqa: E402

from apcore.api import app  # noqa: E402

print(f"AP_HOME={home}", flush=True)
print(f"PROJECT={project}", flush=True)
print(f"打开 http://127.0.0.1:{port}/", flush=True)
uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
