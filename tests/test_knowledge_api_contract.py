"""知识层对外 API 契约的回归：文档与实现不许漂移（M4 段 5 的接入面）。

三件事必须同时成立：

1. 实现里确实有 20 条 `/v3/knowledge/*` 路径；
2. 接入文档 `docs/contracts/knowledge-api.md` 逐条提到了这些路径；
3. 离线 OpenAPI 快照 `docs/contracts/knowledge-openapi.json` 与当前实现一致。

第 3 条防的是"改了接口忘了更新文档"——工作台（Electron）开工时照着快照接，
快照过期就是对接不上。改了 `/v3/knowledge/*` 之后必须重新导出：

    .venv\\Scripts\\python.exe scripts\\export_knowledge_openapi.py
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from apcore.api import app

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "contracts" / "knowledge-api.md"
SNAPSHOT = ROOT / "docs" / "contracts" / "knowledge-openapi.json"
PREFIX = "/v3/knowledge"

EXPECTED_PATHS = {
    "/v3/knowledge/candidates",
    "/v3/knowledge/candidates/{candidate_id}",
    "/v3/knowledge/experiences",
    "/v3/knowledge/experiences/{candidate_id}",
    "/v3/knowledge/candidates/{candidate_id}/revocations",
    "/v3/knowledge/candidates/{candidate_id}/adoptions",
    "/v3/knowledge/candidates/{candidate_id}/trials",
    "/v3/knowledge/candidates/{candidate_id}/uses",
    "/v3/knowledge/candidates/{candidate_id}/publish",
    "/v3/knowledge/candidates/{candidate_id}/revoke",
    "/v3/knowledge/assets",
    "/v3/knowledge/assets/export",
    # 队列第 1 项阶段一（知识契约 v9）：客户事实、业务线归集与检索。
    "/v3/knowledge/facts",
    "/v3/knowledge/facts/{fact_id}",
    "/v3/knowledge/facts/{fact_id}/confirm",
    "/v3/knowledge/facts/{fact_id}/revise",
    "/v3/knowledge/facts/{fact_id}/withdraw",
    "/v3/knowledge/facts/{fact_id}/references",
    "/v3/knowledge/business-lines",
    "/v3/knowledge/context",
}


def _exporter():
    spec = importlib.util.spec_from_file_location(
        "export_knowledge_openapi", ROOT / "scripts" / "export_knowledge_openapi.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_implementation_exposes_the_twenty_paths():
    paths = {path for path in app.openapi()["paths"] if path.startswith(PREFIX)}
    assert paths == EXPECTED_PATHS


def test_doc_mentions_every_path_and_the_three_ways_to_read_the_api():
    text = DOC.read_text(encoding="utf-8")
    for path in EXPECTED_PATHS:
        assert path in text, path
    # 接入方要能知道去哪看 API 文档：在线 /docs、机器可读 /openapi.json、离线快照。
    assert "/docs" in text
    assert "/openapi.json" in text
    assert "knowledge-openapi.json" in text


def test_offline_snapshot_matches_the_implementation():
    exporter = _exporter()
    expected = exporter.build_snapshot()
    import json

    actual = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert actual == expected, "离线快照已过期：请重新运行 scripts/export_knowledge_openapi.py"


def test_doc_states_the_visibility_and_approval_rules():
    """文档必须把"默认最紧""不返回空数据""人批准"这三条写在明处。"""
    text = DOC.read_text(encoding="utf-8")
    for phrase in ("默认只有创建者可见", "不返回空列表", "approve", "人批准留档"):
        assert phrase in text, phrase
