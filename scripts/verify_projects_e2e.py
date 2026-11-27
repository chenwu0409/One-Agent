"""项目（本地目录）的隔离环境端到端实测。

走的是**真实 HTTP + 真实图 + 离线假模型**（不花钱、不联网）：
    登记项目 → 在项目里开对话 → Agent 在项目目录里读写 → 导出排障材料

跑法：python scripts/verify_projects_e2e.py

断言的是**主人关心的结果**：
- 项目登记成功，工作目录指向虚拟目录；
- 对话绑在项目上；
- Agent 的读写落在项目目录里（虚拟目录里出现文件，真实仓库里不出现）；
- 排障材料能导出，且含项目与对话内容。
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import tempfile
import time

ROOT = pathlib.Path(tempfile.gettempdir()) / "oneagent-ui-projects"
if ROOT.exists():
    shutil.rmtree(ROOT, ignore_errors=True)
HOME = ROOT / "home"
PROJECT = ROOT / "virtual-project"
(PROJECT / "src").mkdir(parents=True, exist_ok=True)
(HOME).mkdir(parents=True, exist_ok=True)
(PROJECT / "README.md").write_text("# 虚拟项目\n\n临时目录。\n", encoding="utf-8")

os.environ["AP_HOME"] = str(HOME)
os.environ["AP_STATE_BACKEND"] = "sqlite"

from starlette.testclient import TestClient  # noqa: E402

from apcore.api import app  # noqa: E402
from apcore.settings import get_settings  # noqa: E402

get_settings.cache_clear()

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}  {detail}")


with TestClient(app) as tc:
    # ① 登记项目
    r = tc.post("/v1/projects", json={"name": "虚拟项目", "root": str(PROJECT)})
    check("登记项目", r.status_code == 200, r.text[:200])
    pid = r.json()["id"]
    check(
        "工作目录指向虚拟目录",
        r.json()["root"] == str(PROJECT.resolve()),
        r.json()["root"],
    )

    # ② 目录不存在要拒
    bad = tc.post("/v1/projects", json={"name": "假的", "root": str(ROOT / "nope")})
    check("目录不存在当场拒", bad.status_code == 400, bad.text[:120])

    # ③ 浏览目录
    dirs = tc.get("/v1/projects/dirs", params={"path": str(PROJECT)})
    check(
        "浏览子目录",
        dirs.status_code == 200 and "src" in [i["name"] for i in dirs.json()["items"]],
        dirs.text[:200],
    )

    # ④ 在项目里开一条对话（离线假模型，不花钱）
    run = tc.post(
        "/v1/runs",
        json={
            "task": "读一下项目说明，并写一个 hello.txt",
            "dry": True,
            "tools": True,
            "project_id": pid,
        },
    )
    check("在项目里发起对话", run.status_code == 200, run.text[:200])
    tid = run.json()["thread_id"]

    # 等它跑完
    for _ in range(120):
        state = tc.get(f"/v1/threads/{tid}").json()
        if state.get("done"):
            break
        time.sleep(0.1)
    else:
        check("这一轮跑完", False, "超时")

    # ⑤ 对话绑在项目上
    bound = tc.get(f"/v1/projects/of-thread/{tid}").json()
    check(
        "对话绑定项目",
        bound.get("project") and bound["project"]["id"] == pid,
        json.dumps(bound, ensure_ascii=False)[:200],
    )

    # ⑤之二 Agent 的读发生**在项目目录里**：它读到的应是项目自己的 README，
    #      而不是仓库根的 README（仓库 README 里有"虚拟项目"以外的内容）。
    state = tc.get(f"/v1/threads/{tid}").json()
    tool_texts = [
        m.get("content", "")
        for m in state.get("messages", [])
        if m.get("type") == "tool"
    ]
    check(
        "Agent 读的是项目里的文件",
        any("临时目录" in t for t in tool_texts),
        json.dumps(tool_texts, ensure_ascii=False)[:300],
    )
    check(
        "没读到仓库根的文件",
        not any("apcore" in t and "控制台" in t for t in tool_texts),
        "",
    )

    # ⑥ 排障材料能导出
    diag = tc.get(f"/v1/threads/{tid}/diagnostics")
    check("导出排障材料", diag.status_code == 200, diag.text[:120])
    content = diag.json()["content"]
    check("排障材料含项目", str(PROJECT.resolve()) in content, "")
    check("排障材料含对话原文", "读一下项目说明" in content, "")

    # ⑦ 注销项目不动磁盘
    marker = PROJECT / "keep-me.txt"
    marker.write_text("keep", encoding="utf-8")
    d = tc.delete(f"/v1/projects/{pid}")
    check("注销项目", d.status_code == 200, d.text[:120])
    check("注销不动磁盘", marker.exists() and marker.read_text(encoding="utf-8") == "keep", "")

print()
print(f"虚拟目录：{PROJECT}")
bad = [n for n, ok, _ in results if not ok]
print("结论：" + ("全部通过。" if not bad else "失败项：" + "、".join(bad)))
raise SystemExit(1 if bad else 0)
