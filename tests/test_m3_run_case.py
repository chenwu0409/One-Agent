"""M3 段 3：本产品侧运行脚本的回归。

这些测试守住脚本里两件容易悄悄坏掉的事：

1. **合并证据要读得到**：合并成功时产品会写下合并证据，脚本必须能把它读出来
   （此前脚本自己写了一条 SQL，按错了列的形状，只有在"合并真的成功"时才崩——
   也就是失败的那次运行看不出来，批次跑通了才暴露）。
2. **没写证据就说没有**：读不到证据不是猜一个"合了几份"，是记为空。
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_script():
    sys_path = str(ROOT / "scripts")
    import sys

    if sys_path not in sys.path:
        sys.path.insert(0, sys_path)
    spec = importlib.util.spec_from_file_location(
        "m3_run_case", ROOT / "scripts" / "m3_run_case.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_store(tmp_path, monkeypatch):
    from apcore.capabilities import default_registry
    from apcore.tasks.models import RevisionSpec
    from apcore.tasks.planning import PlanProposal, StepSpec
    from apcore.tasks.store import TaskStore

    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    store = TaskStore()
    task = store.create_task("并行交付", RevisionSpec(request_text="并行处理并合并",
                                                     objective="并行交付", criteria=("交付",)))
    step = StepSpec(id="write", objective="写文件", capability="write_file",
                     acceptance_ids=("criterion-1",),
                     inputs={"path": {"kind": "literal", "value": "out.txt"},
                             "content": {"kind": "literal", "value": "内容"}})
    plan = store.create_plan(task.task_id, task.current_revision_id,
                             PlanProposal(rationale="写一份文件", steps=(step,)),
                             default_registry().keys())
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    return store, task, run


def test_the_merge_evidence_is_read_from_the_product(tmp_path, monkeypatch):
    """合并证据按产品自己写的形状读出来，不另造一份。"""
    from apcore.tasks.merge import MergeEvidence

    script = load_script()
    store, task, run = make_store(tmp_path, monkeypatch)
    store.record_merge_evidence(run.run_id, "merge-1", MergeEvidence(
        parts=2, conflicts=("同一来源重复出现且金额相同",), conflict_rule_applied="sales_summary_total"))
    read = script.merge_evidence(store, run.run_id)
    assert read["parts"] == 2
    assert read["conflicts"] == ["同一来源重复出现且金额相同"]
    assert read["conflict_rule_applied"] == "sales_summary_total"


def test_a_run_without_merge_evidence_reads_as_empty(tmp_path, monkeypatch):
    """读不到证据不猜：记为空，等同于"没有合并发生过"。"""
    script = load_script()
    store, _task, run = make_store(tmp_path, monkeypatch)
    assert script.merge_evidence(store, run.run_id) == {
        "parts": 0, "conflicts": [], "conflict_rule_applied": None}
