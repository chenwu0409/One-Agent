"""工作台与多身份（后台口径）对外接口契约的回归：文档与实现不许漂移。

四件事必须同时成立：

1. 实现里确实有本包对外的这批路径（归属、可见性、双视图、上传）；
2. 契约文档 `docs/contracts/workbench-multi-identity.md` 逐条提到了这些路径；
3. 离线 OpenAPI 快照 `docs/contracts/workbench-openapi.json` 与当前实现一致；
4. 文档把"默认最紧""看不见是 403""同意凭据缺一即拒"这几条写在明处。

第 3 条防的是"改了接口忘了更新文档"——Electron 客户端开工时照着快照接，
快照过期就是对接不上。改了下列路径之后必须重新导出：

    .venv\\Scripts\\python.exe scripts\\export_workbench_openapi.py
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from apcore.api import app

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "contracts" / "workbench-multi-identity.md"
SNAPSHOT = ROOT / "docs" / "contracts" / "workbench-openapi.json"

#: 本包对外的路径（与 scripts/export_workbench_openapi.py 的 PATHS 一致）。
EXPECTED_PATHS = {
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
    "/v3/workbench/tasks/{task_id}/start-requests",
    "/v3/workbench/start-requests/{request_id}/release",
    "/v3/workbench/tasks/{task_id}/decisions",
    "/v3/workbench/conversations/{conversation_id}/rename",
    # 换/绑项目的本机目录（裁决二：没绑目录不卡住，但用户想迁就帮他迁）。
    "/v3/workbench/projects/{project_id}/folder",
    # 设置页两个配置位：服务来源（地址 + 密钥）与模型（只填模型名）。
    "/v1/providers/test",
    "/v1/models",
}


def _exporter():
    spec = importlib.util.spec_from_file_location(
        "export_workbench_openapi", ROOT / "scripts" / "export_workbench_openapi.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_implementation_exposes_the_package_paths():
    paths = set(app.openapi()["paths"])
    missing = EXPECTED_PATHS - paths
    assert not missing, f"实现里缺这些路径：{sorted(missing)}"


def test_doc_mentions_every_path_and_the_three_ways_to_read_the_api():
    text = DOC.read_text(encoding="utf-8")
    for path in EXPECTED_PATHS:
        assert path in text, path
    # 接入方要能知道去哪看 API 文档：在线 /docs、机器可读 /openapi.json、离线快照。
    assert "/docs" in text
    assert "/openapi.json" in text
    assert "workbench-openapi.json" in text


def test_offline_snapshot_matches_the_implementation():
    exporter = _exporter()
    expected = exporter.build_snapshot()

    actual = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert actual == expected, "离线快照已过期：请重新运行 scripts/export_workbench_openapi.py"


def test_doc_states_the_visibility_and_consent_rules():
    """文档必须把"默认最紧""403 而不是空数据""同意凭据"这几条写在明处。"""
    text = DOC.read_text(encoding="utf-8")
    for phrase in ("默认最紧", "仅创建者可见", "forbidden", "not_found", "approve",
                   "归属未标注", "同意凭据", "撤回即删", "未标注档位"):
        assert phrase in text, phrase


#: 既有只读入口（本次新增 view 查询参数的那批）。
VIEW_PATHS = {
    "/v3/tasks",
    "/v3/tasks/{task_id}",
    "/v3/tasks/{task_id}/runs",
    "/v3/runs/{run_id}",
    "/v3/runs/{run_id}/deliveries",
    "/v3/deliveries/{delivery_id}",
    "/v3/intake-sessions",
    "/v3/intake-sessions/{session_id}",
}


def test_read_paths_carry_the_view_parameter():
    """既有只读入口都支持 view 参数（不传＝按身份判定）。"""
    spec = app.openapi()
    for path in VIEW_PATHS:
        operation = spec["paths"][path]["get"]
        params = {param["name"] for param in operation.get("parameters", [])}
        assert "view" in params, path
