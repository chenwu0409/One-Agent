"""项目（本地目录）的真服务实测。

对着**真的 HTTP 服务**跑一遍，证明控制台上那件事真的能办成：
能登记项目、能浏览目录、能在项目里开对话且 Agent 读的是项目里的文件、
能导出排障材料、注销项目不动磁盘。

跑法：
    # 1) 起服务（另开终端；指向临时目录，别污染真的 .agent/）
    $env:AP_HOME = "<临时目录>"
    python -m uvicorn apcore.api:app --host 127.0.0.1 --port 8026
    # 2) 跑实测
    python scripts/verify_projects_live.py --home "<同一个临时目录>" ^
        --project-dir "<另一个临时目录下的项目子目录>"
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

BASE = "http://127.0.0.1:8026"

_failures: list[str] = []


def check(label: str, ok: bool, detail: str = "") -> bool:
    mark = "[PASS]" if ok else "[FAIL]"
    print(f"  {mark} {label}" + (f"  {detail}" if detail else ""))
    if not ok:
        _failures.append(label)
    return ok


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", default="", help="服务用的临时数据目录")
    parser.add_argument("--project-dir", default="", help="当成项目的那段本地目录")
    parser.add_argument("--base", default=BASE, help="服务地址")
    args = parser.parse_args()
    if args.home:
        os.environ["AP_HOME"] = args.home

    from apcore.sdk import ApcoreClient

    client = ApcoreClient(base_url=args.base)

    print("A. 页面与薄客户端")
    with urllib.request.urlopen(args.base + "/", timeout=10) as resp:
        html = resp.read().decode("utf-8")
    check("有项目标签页", 'id="tab-projects"' in html and 'id="panel-projects"' in html)
    check("有项目下拉", 'id="composer-project"' in html)
    check("有导出排障材料入口", "exportDiagnostics()" in html)
    with urllib.request.urlopen(args.base + "/static/ap-client.js", timeout=10) as resp:
        js = resp.read().decode("utf-8")
    for method in (
        "projectList",
        "projectCreate",
        "projectDelete",
        "projectDirs",
        "projectOfThread",
        "diagnostics",
    ):
        check(f"薄客户端有 {method}", method in js)

    print("B. 登记项目")
    project_dir = Path(args.project_dir) if args.project_dir else Path.cwd()
    project_dir.mkdir(parents=True, exist_ok=True)
    marker = project_dir / "README.md"
    if not marker.exists():
        marker.write_text("# 真实服务实测用的项目目录\n", encoding="utf-8")

    try:
        client.create_project("不存在的目录", str(project_dir / "no-such-dir"))
    except Exception as exc:  # noqa: BLE001
        check("目录不存在当场拒", True, type(exc).__name__)
    else:
        check("目录不存在当场拒", False, "居然登记成功了")

    item = client.create_project("实测项目", str(project_dir))
    check("登记成功", bool(item.id), item.id)
    check("工作目录指向那段目录", item.root == str(project_dir.resolve()), item.root)

    print("C. 浏览目录")
    (project_dir / "src").mkdir(exist_ok=True)
    dirs = client.list_project_dirs(str(project_dir))
    check("能列出子目录", "src" in [d.name for d in dirs])

    print("D. 在项目里开一轮对话（离线假模型，不花钱）")
    result = client.run("读一下项目里的 README", dry=True, tools=True, project_id=item.id)
    check("对话发起成功", bool(result.thread_id), result.thread_id)
    bound = client.project_of_thread(result.thread_id)
    check("对话绑在这个项目上", bound is not None and bound.id == item.id)

    # 刚提交时状态还没落盘，线程查不到是正常的——等它出现并跑完
    from apcore.sdk import NotFoundError

    state = None
    for _ in range(120):
        try:
            state = client.thread_state(result.thread_id)
        except NotFoundError:
            state = None
            time.sleep(0.1)
            continue
        if state.done:
            break
        time.sleep(0.1)
    check("这一轮跑完了", state is not None and state.done)
    tool_texts = [
        str(m.content) for m in (state.messages if state else []) if m.type == "tool"
    ]
    check(
        "Agent 读的是项目里的文件",
        any("真实服务实测" in t for t in tool_texts),
        str(tool_texts)[:200],
    )

    print("E. 排障材料")
    content = client.diagnostics(result.thread_id)
    check("能导出排障材料", bool(content))
    check("材料里写了项目", item.id in content, "")
    check("材料里写了对话原文", "读一下项目里的 README" in content, "")

    print("F. 注销项目")
    client.delete_project(item.id)
    check("台账里没有了", all(p.id != item.id for p in client.list_projects()))
    check("磁盘上的目录没动", marker.exists() and marker.read_text(encoding="utf-8").strip() != "")

    print()
    if _failures:
        print("失败项：" + "、".join(_failures))
        return 1
    print("结论：全部通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
