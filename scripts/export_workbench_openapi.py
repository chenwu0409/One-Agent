"""导出工作台与多身份接口的 OpenAPI 快照（Electron 客户端离线接入用）。

用途：Electron 客户端开工时，除了在线看 `/docs` 与 `/openapi.json`，
还可以直接读仓库里这份**离线快照**，据此生成客户端类型或写对接说明。

只导出**本包涉及的这批路径**及其依赖的 schema——不是整份应用的全量 OpenAPI，
免得把与本包无关的接口也拖进来（那些属于别的契约，各有各的文档）。

用法：
    .venv\\Scripts\\python.exe scripts\\export_workbench_openapi.py            # 写入快照
    .venv\\Scripts\\python.exe scripts\\export_workbench_openapi.py --check    # 只核对是否漂移
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "docs" / "contracts" / "workbench-openapi.json"

#: 本包对外的路径（归属、可见性、双视图、上传）。
PATHS = (
    "/v1/me",
    # 设置页两个配置位：服务来源（地址 + 密钥）与模型（只填模型名）。
    "/v1/providers/test",
    "/v1/models",
    "/v1/models/test",
    "/v1/models/custom",
    "/v1/credentials",
    "/v1/credentials/{provider}",
    "/v3/workbench/projects",
    "/v3/workbench/projects/{project_id}",
    "/v3/workbench/projects/{project_id}/conversations",
    "/v3/workbench/conversations/{conversation_id}",
    "/v3/workbench/conversations/{conversation_id}/messages",
    "/v3/workbench/conversations/{conversation_id}/rename",
    "/v3/workbench/projects/{project_id}/files",
    "/v3/workbench/projects/{project_id}/files/preview",
    "/v3/workbench/projects/{project_id}/files/image",
    # 换/绑项目的本机目录（所有者 2026-12-17 裁决二：没绑目录不卡住，但用户想迁就帮他迁）。
    "/v3/workbench/projects/{project_id}/folder",
    "/v3/workbench/projects/{project_id}/file-proposals",
    "/v3/workbench/file-proposals/{proposal_id}",
    "/v3/workbench/file-proposals/{proposal_id}/apply",
    "/v3/workbench/tasks/{task_id}/progress",
    "/v3/workbench/tasks/{task_id}/revisions",
    # 归档与软删（契约 v46 第四十五节）。
    "/v3/workbench/tasks/{task_id}",
    "/v3/workbench/tasks/{task_id}/archive",
    "/v3/workbench/tasks/{task_id}/unarchive",
    "/v3/workbench/tasks/{task_id}/restore",
    "/v3/workbench/tasks/{task_id}/start-requests",
    "/v3/workbench/start-requests/{request_id}/release",
    "/v3/workbench/tasks/{task_id}/decisions",
    "/v3/workbench/decisions",
    "/v3/workbench/deliveries/{delivery_id}/review",
    "/v3/workbench/deliveries/{delivery_id}/accept",
    "/v3/tasks",
    "/v3/tasks/{task_id}",
    "/v3/tasks/{task_id}/runs",
    "/v3/runs/{run_id}",
    "/v3/runs/{run_id}/deliveries",
    "/v3/deliveries/{delivery_id}",
    "/v3/intake-sessions",
    "/v3/intake-sessions/{session_id}",
    "/v3/uploads",
    "/v3/uploads/{upload_id}",
    "/v3/uploads/{upload_id}/content",
    "/v3/uploads/{upload_id}/deletions",
)


def _collect_refs(node: object, found: set[str]) -> None:
    """把 schema 里用到的 $ref 全部收集起来（只进不出，按引用名）。"""
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
            found.add(ref.rsplit("/", 1)[-1])
        for value in node.values():
            _collect_refs(value, found)
    elif isinstance(node, list):
        for item in node:
            _collect_refs(item, found)


def build_snapshot() -> dict:
    """构造本包路径的 OpenAPI 片段（含依赖的 schema）。"""
    sys.path.insert(0, str(ROOT / "src"))
    from apcore.api import app  # noqa: PLC0415  （延迟导入：不导入产品也能读快照文件）

    full = app.openapi()
    available = full["paths"]
    paths = {path: available[path] for path in PATHS if path in available}
    missing = [path for path in PATHS if path not in available]
    if missing:
        raise SystemExit(f"实现里没有这些路径：{missing}")
    names: set[str] = set()
    _collect_refs(paths, names)
    schemas = full.get("components", {}).get("schemas", {})
    # 闭包：被引用的 schema 自己还可能引用别的 schema。
    pending = list(names)
    while pending:
        name = pending.pop()
        schema = schemas.get(name)
        if schema is None:
            continue
        before = set(names)
        _collect_refs(schema, names)
        pending.extend(names - before)
    snapshot = {
        "openapi": full.get("openapi", "3.1.0"),
        "info": {
            "title": "One Agent 工作台与多身份接口（客户端接入用）",
            "version": "1.0",
            "description": (
                "本文件是工作台与多身份包（后台口径）的**离线快照**，由 "
                "scripts/export_workbench_openapi.py 从运行中的 FastAPI 应用生成。"
                "逐条说明见 docs/contracts/workbench-multi-identity.md；"
                "在线查看：http://127.0.0.1:8000/docs 与 /openapi.json。"
            ),
        },
        "paths": paths,
        "components": {"schemas": {name: schemas[name] for name in sorted(names) if name in schemas}},
    }
    return snapshot


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--check", action="store_true",
                        help="只核对现有快照是否与当前实现一致（漂移即失败）")
    args = parser.parse_args()

    snapshot = build_snapshot()
    text = json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.check:
        if not args.out.is_file():
            print(f"{args.out}: 快照不存在")
            return 1
        if args.out.read_text(encoding="utf-8") != text:
            print(f"{args.out}: 快照与当前实现不一致，请重新导出")
            return 1
        print("工作台与多身份 OpenAPI 快照: PASS")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(text.encode("utf-8"))
    print(f"已写出 {args.out}（{len(snapshot['paths'])} 条路径）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
