"""生成依赖锁文件：header + pip freeze 输出。

用法：.\\.venv\\Scripts\\python.exe scripts\\make_lock.py
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = """# 依赖锁文件：精确锁定本仓库实测通过的依赖组合。
# 对应 pyproject.toml 声明的下界与上界；doctor 第 10 项按本文件逐项核对环境。
# 刷新方式：先 pip install -U <包名>，再重新生成本文件，然后跑 doctor 与 pytest。
# 另：项目自身要另装一次可编辑安装（.venv\Scripts\python.exe -m pip install -e .）——
# 否则另起的进程（子进程、后台）import 不到 apcore。
"""

out = subprocess.run(
    [sys.executable, "-m", "pip", "freeze"],
    capture_output=True,
    text=True,
    check=True,
).stdout.splitlines()

keep = [
    line
    for line in out
    if line.strip()
    and not line.startswith("#")
    and not line.startswith("-e ")
    and not line.startswith("file:")
    and "agent-platform" not in line
]

target = ROOT / "requirements.lock.txt"
target.write_text(HEADER + "\n".join(keep) + "\n", encoding="utf-8")
print(f"written {target} ({len(keep)} packages)")
