"""M3 段 2：并行调度、结果合并、授权撤销、取消传播与共享资源隔离。

这些测试守住五件事：

1. **分支是车道**：同一条分支内按计划顺序串行，不同分支同时跑；依赖仍然有效；
2. **合并有据可查**：合了几份、发现了什么冲突、按哪条规则合的，都留下证据，
   合并产物落在磁盘上并且符合冻结的判定口径；
3. **冲突要么被规则解决并留痕，要么合并失败**（运行停下要人决定），不许悄悄挑一份；
4. **授权与停止向下传播**：父运行的授权被撤销，分支在动手之前就停；父运行停了，
   分支一起停；
5. **共享资源按路径串行**：两条分支写同一个文件时一个写完另一个再写。
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from apcore import cancel, preauth
from apcore.capabilities import default_registry
from apcore.execution.tools import ExecutionBlocked
from apcore.tasks.models import RevisionSpec, RunStatus
from apcore.tasks.orchestrator import execute_plan
from apcore.tasks.parallel import branch_scope
from apcore.tasks.planning import LiteralInput, PlanProposal, StepSpec
from apcore.tasks.store import TaskStore

REPO = Path(__file__).resolve().parents[1]

EAST_CSV = "order_id,amount,currency\nE1,10.00,CNY\nE2,20.00,CNY\nE1,10.00,CNY\nE3,-5.00,CNY\n"
WEST_CSV = "order_id,amount,currency\nW1,7.50,CNY\nW2,2.50,CNY\n"

POLICY = {"order_column": "order_id", "amount_column": "amount", "currency": "CNY",
          "currency_column": "currency", "duplicate_rule": "same_order_same_amount",
          "invalid_policy": "exclude_and_report", "allow_negative": False}


def grant(*scopes, calls=20):
    return preauth.register(scope=list(scopes),
                            expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
                            source="测试批准临时项目操作", max_calls=calls)


def make_plan(tmp_path, monkeypatch, steps, *, criteria=("交付",), files=None):
    """A task with a bound plan, ready to run. Returns (store, task, run, workspace)."""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    workspace = tmp_path / "project"
    workspace.mkdir()
    for name, content in (files or {}).items():
        # 字节就是字节：换行转换会改掉摘要，版本绑定就不成立了。
        (workspace / name).write_bytes(content.encode("utf-8"))
    store = TaskStore()
    task = store.create_task("并行交付", RevisionSpec(request_text="并行处理并合并",
                                                     objective="并行交付", criteria=criteria))
    plan = store.create_plan(task.task_id, task.current_revision_id,
                             PlanProposal(rationale="并行处理后合并", steps=tuple(steps)),
                             default_registry().keys())
    run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
    return store, task, run, workspace


def write_step(step_id, *, branch, path, content, depends_on=(), criterion="criterion-1"):
    return StepSpec(id=step_id, objective=f"写 {path}", capability="write_file", branch=branch,
                    depends_on=tuple(depends_on), acceptance_ids=(criterion,),
                    inputs={"path": LiteralInput(value=path), "content": LiteralInput(value=content)})


def summarize_step(step_id, *, branch, source, content, depends_on=(), criterion="criterion-1"):
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return StepSpec(id=step_id, objective=f"汇总 {source}", capability="summarize_sales_csv",
                    branch=branch, depends_on=tuple(depends_on), acceptance_ids=(criterion,),
                    inputs={"path": LiteralInput(value=source),
                            "expected_digest": LiteralInput(value=digest),
                            "policy": LiteralInput(value=dict(POLICY))})


def merge_step(step_id, *, parts, rule, path, depends_on, criterion="criterion-1"):
    return StepSpec(id=step_id, objective="合并分支结果", capability="merge_branch_outputs",
                    branch="", depends_on=tuple(depends_on), acceptance_ids=(criterion,),
                    merges=tuple(parts),
                    inputs={"path": LiteralInput(value=path), "rule": LiteralInput(value=rule)})


# ---------------------------------------------------------------- 车道与顺序


def test_two_branches_run_at_the_same_time(tmp_path, monkeypatch):
    """两条分支必须真的同时跑：如果被串行化，这个屏障会超时，测试就失败。"""
    from apcore import tools

    barrier = threading.Barrier(2, timeout=20)
    original = tools.write_file

    from langchain_core.tools import tool

    @tool(args_schema=original.args_schema)
    def gated_write_file(path: str, content: str, purpose: str = ""):
        barrier.wait()
        return original.invoke({"path": path, "content": content, "purpose": purpose})

    # 能力目录按工具名登记，所以这个替身还叫 write_file。
    gated_write_file.name = "write_file"
    monkeypatch.setattr(tools, "write_file", gated_write_file)

    store, _, run, workspace = make_plan(tmp_path, monkeypatch, [
        write_step("east", branch="east", path="east.txt", content="东"),
        write_step("west", branch="west", path="west.txt", content="西"),
    ])
    approval = grant("tool.write_file.*")
    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=approval.id)
    assert result.status == RunStatus.ENDED
    assert (workspace / "east.txt").read_text(encoding="utf-8") == "东"
    assert (workspace / "west.txt").read_text(encoding="utf-8") == "西"


def test_a_step_waits_for_every_branch_it_depends_on(tmp_path, monkeypatch):
    store, task, run, workspace = make_plan(tmp_path, monkeypatch, [
        write_step("east", branch="east", path="east.txt", content="东"),
        write_step("west", branch="west", path="west.txt", content="西"),
        write_step("join", branch="", path="joined.txt", content="合并", depends_on=("east", "west")),
    ])
    approval = grant("tool.write_file.*")
    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=approval.id)
    assert result.status == RunStatus.ENDED
    order = [event.object_id for event in store.events(task.task_id)
             if event.kind == "step.succeeded"]
    attempts = {attempt.step_id: attempt.attempt_id for attempt in _attempts(store, run.run_id)}
    assert order.index(attempts["join"]) > order.index(attempts["east"])
    assert order.index(attempts["join"]) > order.index(attempts["west"])


def _attempts(store, run_id):
    from apcore.tasks.progress import latest_steps

    return latest_steps(store, run_id)


# ------------------------------------------------------- 强制串行（内部对照）


def _record_writes(monkeypatch):
    """Replace write_file with a recorder: when each write happened, in which thread."""
    from apcore import tools

    original = tools.write_file
    log: list[tuple[str, int, float, float]] = []

    from langchain_core.tools import tool

    @tool(args_schema=original.args_schema)
    def recording_write_file(path: str, content: str, purpose: str = ""):
        start = time.monotonic()
        result = original.invoke({"path": path, "content": content, "purpose": purpose})
        log.append((path, threading.get_ident(), start, time.monotonic()))
        return result

    recording_write_file.name = "write_file"
    monkeypatch.setattr(tools, "write_file", recording_write_file)
    return log


def test_serial_mode_runs_the_same_plan_without_overlapping(tmp_path, monkeypatch):
    """强制串行：同一份计划，步骤一个接一个做，不重叠。

    这是协作收益的内部对照——变的只有"是否重叠"这一个变量。
    """
    log = _record_writes(monkeypatch)
    store, _, run, workspace = make_plan(tmp_path, monkeypatch, [
        write_step("east", branch="east", path="east.txt", content="东"),
        write_step("west", branch="west", path="west.txt", content="西"),
    ])
    approval = grant("tool.write_file.*")
    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=approval.id,
                          execution_mode="serial")
    assert result.status == RunStatus.ENDED
    assert sorted(path for path, _, _, _ in log) == ["east.txt", "west.txt"]
    threads = {thread for _, thread, _, _ in log}
    assert len(threads) == 1, "强制串行时步骤必须在同一个线程里顺序执行"
    first = min(log, key=lambda item: item[2])
    second = max(log, key=lambda item: item[2])
    assert first[3] <= second[2], "强制串行时两个分支的写入不许重叠"


def test_serial_mode_produces_the_same_artifacts_as_the_parallel_one(tmp_path, monkeypatch):
    """同一份计划，两种执行方式，产物必须一模一样。"""
    files = {"east.csv": EAST_CSV, "west.csv": WEST_CSV}

    def run(workspace_name: str, mode: str) -> dict:
        root = tmp_path / workspace_name
        root.mkdir()
        (root / "home").mkdir()
        monkeypatch.setenv("AP_HOME", str(root / "home"))
        store = TaskStore()
        task = store.create_task("对照", RevisionSpec(request_text="并行处理并合并",
                                                     objective="并行交付", criteria=("交付",)))
        plan = store.create_plan(task.task_id, task.current_revision_id,
                                 PlanProposal(rationale="并行处理后合并", steps=tuple([
                                     summarize_step("sum-east", branch="east", source="east.csv",
                                                    content=EAST_CSV),
                                     summarize_step("sum-west", branch="west", source="west.csv",
                                                    content=WEST_CSV),
                                     merge_step("merge", parts=("sum-east", "sum-west"),
                                                rule="sales_summary_total", path="merged.json",
                                                depends_on=("sum-east", "sum-west"))])),
                                 default_registry().keys())
        run = store.create_run(task.task_id, task.current_revision_id, "plan-v1", plan_id=plan.plan_id)
        workspace = root / "project"
        workspace.mkdir()
        for name, content in files.items():
            (workspace / name).write_bytes(content.encode("utf-8"))
        approval = grant("tool.summarize_sales_csv.*", "tool.merge_branch_outputs.*")
        result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                              workspace=workspace, preauth_id=approval.id, execution_mode=mode)
        assert result.status == RunStatus.ENDED
        merged = json.loads((workspace / "merged.json").read_text(encoding="utf-8"))
        return merged

    parallel = run("parallel", "parallel")
    serial = run("serial", "serial")
    assert parallel == serial


def test_the_request_shape_only_accepts_the_two_execution_modes():
    from apcore.tasks.api_models import ExecuteRunRequest

    assert ExecuteRunRequest(preauth_id="x").execution_mode == "parallel"
    assert ExecuteRunRequest(preauth_id="x", execution_mode="serial").execution_mode == "serial"
    with pytest.raises(Exception):
        ExecuteRunRequest(preauth_id="x", execution_mode="turbo")


# ------------------------------------------------------------------ 合并结果


def _sales_merge_plan(tmp_path, monkeypatch, *, same_source=False):
    files = {"east.csv": EAST_CSV, "west.csv": WEST_CSV}
    steps = [summarize_step("sum-east", branch="east", source="east.csv", content=EAST_CSV),
             summarize_step("sum-west", branch="west", source="east.csv" if same_source else "west.csv",
                            content=EAST_CSV if same_source else WEST_CSV),
             merge_step("merge", parts=("sum-east", "sum-west"), rule="sales_summary_total",
                        path="merged-sales-report.json", depends_on=("sum-east", "sum-west"))]
    return make_plan(tmp_path, monkeypatch, steps, files=files)


def test_merged_artifact_matches_the_frozen_business_check(tmp_path, monkeypatch):
    """合并产物落在磁盘上，而且符合冻结的判定口径（逐份总额与合计按分核对）。"""
    store, _, run, workspace = _sales_merge_plan(tmp_path, monkeypatch)
    approval = grant("tool.summarize_sales_csv.*", "tool.merge_branch_outputs.*")
    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=approval.id)
    assert result.status == RunStatus.ENDED

    merged = json.loads((workspace / "merged-sales-report.json").read_text(encoding="utf-8"))
    assert merged["schema_version"] == 1
    assert merged["parts"] == [{"source_path": "east.csv", "total_cny": "30.00"},
                                {"source_path": "west.csv", "total_cny": "10.00"}]
    assert merged["total_cny"] == "40.00"

    # 冻结的判定脚本对同一个产物必须同样判过。
    spec = importlib.util.spec_from_file_location(
        "m3_merge_business_check", REPO / "scripts" / "m3_merge_business_check.py")
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    cases = json.loads((REPO / "docs/eval/one-agent-upgrade/M3/M3-CASES.json").read_text(encoding="utf-8"))
    case = next(item for item in cases["new"] if item["case_id"] == "M3-PARA-01")
    criterion = next(item for item in case["criteria"] if item["id"] == "merged-report")
    outcome = checker.evaluate_case({"case_id": "M3-PARA-01", "criteria": [criterion]}, workspace)
    assert outcome["verdict"] == "passed", outcome


def test_merge_evidence_records_parts_conflicts_and_the_rule(tmp_path, monkeypatch):
    store, _, run, workspace = _sales_merge_plan(tmp_path, monkeypatch)
    approval = grant("tool.summarize_sales_csv.*", "tool.merge_branch_outputs.*")
    execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                 workspace=workspace, preauth_id=approval.id)
    evidence = store.merge_evidence(run.run_id)
    assert len(evidence) == 1
    assert evidence[0]["parts"] == 2
    assert evidence[0]["conflicts"] == []
    assert evidence[0]["conflict_rule_applied"] == "sales_summary_total"


def test_a_repeated_source_is_counted_once_and_the_conflict_is_kept(tmp_path, monkeypatch):
    """同一份来源重复出现且金额相同：按"只计一次"解决，但冲突必须留痕。"""
    store, _, run, workspace = _sales_merge_plan(tmp_path, monkeypatch, same_source=True)
    approval = grant("tool.summarize_sales_csv.*", "tool.merge_branch_outputs.*")
    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=approval.id)
    assert result.status == RunStatus.ENDED
    merged = json.loads((workspace / "merged-sales-report.json").read_text(encoding="utf-8"))
    assert merged["parts"] == [{"source_path": "east.csv", "total_cny": "30.00"}]
    assert merged["total_cny"] == "30.00"
    evidence = store.merge_evidence(run.run_id)
    assert evidence[0]["conflicts"], "同一来源重复出现必须留痕"
    assert evidence[0]["conflict_rule_applied"] == "sales_summary_total"


def test_an_unsettled_conflict_stops_the_run_and_waits_for_a_human(tmp_path, monkeypatch):
    """规则解决不了的冲突：合并失败，运行停下要人决定，不许悄悄挑一份当答案。"""
    store, _, run, workspace = make_plan(tmp_path, monkeypatch, [
        write_step("east", branch="east", path="east.txt", content="东"),
        write_step("west", branch="west", path="west.txt", content="西"),
        merge_step("merge", parts=("east", "west"), rule="require_identical_parts",
                   path="merged.json", depends_on=("east", "west")),
    ])
    approval = grant("tool.write_file.*", "tool.merge_branch_outputs.*")
    with pytest.raises(ExecutionBlocked):
        execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                    workspace=workspace, preauth_id=approval.id)
    assert not (workspace / "merged.json").exists()
    current = store.get_run(run.run_id)
    assert current.status == RunStatus.WAITING_DECISION
    assert current.problem.code == "merge_conflict_unresolved"


# ------------------------------------------------------- 授权撤销与停止传播


def test_a_revoked_authorization_stops_the_branch_before_it_acts(tmp_path, monkeypatch):
    store, _, run, workspace = make_plan(tmp_path, monkeypatch, [
        write_step("east", branch="east", path="east.txt", content="东"),
    ])
    approval = grant("tool.write_file.*")
    preauth.revoke(approval.id, reason="主人撤销了这次批准")
    with pytest.raises(ExecutionBlocked):
        execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                    workspace=workspace, preauth_id=approval.id)
    assert not (workspace / "east.txt").exists()
    assert store.run_actions(run.run_id) == ()
    current = store.get_run(run.run_id)
    assert current.status == RunStatus.WAITING_DECISION
    assert current.problem.code == "authorization_required"


def test_a_stopped_parent_run_stops_its_branches(tmp_path, monkeypatch):
    """父运行停下时，分支不接着往下做。"""
    store, _, run, workspace = make_plan(tmp_path, monkeypatch, [
        write_step("east", branch="east", path="east.txt", content="东"),
    ])
    approval = grant("tool.write_file.*")
    cancel.request_stop(run.run_id)
    try:
        with pytest.raises(ExecutionBlocked):
            execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                        workspace=workspace, preauth_id=approval.id)
    finally:
        cancel.clear_stop(run.run_id)
    assert not (workspace / "east.txt").exists()


def test_a_stop_reaches_the_child_scope(tmp_path, monkeypatch):
    """父停则子停：分支作用域挂在父运行下，叫停父运行时分支一起看见停止信号。"""
    parent_run_id = "run-parent"
    child = branch_scope(parent_run_id, "east")
    from apcore.tasks.parallel import link_scope

    link_scope(parent_run_id, child)
    assert child in cancel.children_of(parent_run_id)
    assert not cancel.stop_requested(child)
    cancel.request_stop(parent_run_id)
    try:
        assert cancel.stop_requested(child)
    finally:
        cancel.clear_stop(parent_run_id)


# --------------------------------------------------------- 预算与共享资源


def test_a_branch_spends_the_parent_task_budget(tmp_path, monkeypatch):
    """分支是子作用域，不是新任务：预算记在父任务账上，不另起一个池子。"""
    from apcore import runtime_ctx

    store, task, run, workspace = make_plan(tmp_path, monkeypatch, [
        write_step("east", branch="east", path="east.txt", content="东"),
        write_step("west", branch="west", path="west.txt", content="西"),
    ])
    approval = grant("tool.write_file.*")
    execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                 workspace=workspace, preauth_id=approval.id)
    for branch in ("east", "west"):
        assert runtime_ctx.get_budget_task(branch_scope(run.run_id, branch)) == task.task_id


def test_two_branches_writing_the_same_path_are_serialized(tmp_path, monkeypatch):
    """同一个文件被两条分支写：一个写完另一个再写，落盘内容不会互相搅在一起。"""
    store, _, run, workspace = make_plan(tmp_path, monkeypatch, [
        write_step("east", branch="east", path="shared.txt", content="东" * 200000),
        write_step("west", branch="west", path="shared.txt", content="西" * 200000),
    ])
    approval = grant("tool.write_file.*")
    result = execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                          workspace=workspace, preauth_id=approval.id)
    assert result.status == RunStatus.ENDED
    content = (workspace / "shared.txt").read_text(encoding="utf-8")
    assert content in {"东" * 200000, "西" * 200000}


# ------------------------------------------------------------ 计划声明的边界


def _merge_with(capability, *, parts, rule, path, depends_on, branches):
    """A step that claims to merge, with the pieces the product checks."""
    return StepSpec(id="merge", objective="合并分支结果", capability=capability, branch="",
                    depends_on=tuple(depends_on), acceptance_ids=("criterion-1",),
                    merges=tuple(parts),
                    inputs={"path": LiteralInput(value=path), "rule": LiteralInput(value=rule),
                            "content": LiteralInput(value="x")})


@pytest.mark.parametrize("capability,parts,rule,depends_on,branches,reason", [
    ("write_file", ("east", "west"), "sales_summary_total", ("east", "west"),
     {"east": "east", "west": "west"}, "merge step must use the merge capability"),
    ("merge_branch_outputs", ("east",), "sales_summary_total", ("east",),
     {"east": "east", "west": "west"}, "a merge needs at least two parts"),
    ("merge_branch_outputs", ("east", "west"), "sales_summary_total", ("east",),
     {"east": "east", "west": "west"}, "merge part must be a dependency ancestor"),
    ("merge_branch_outputs", ("east", "west"), "sales_summary_total", ("east", "west"),
     {"east": "east", "west": "east"}, "merge parts must come from different branches"),
    ("merge_branch_outputs", ("east", "west"), "no_such_rule", ("east", "west"),
     {"east": "east", "west": "west"}, "unknown merge rule"),
])
def test_a_merge_that_is_not_a_real_merge_is_refused(tmp_path, monkeypatch, capability, parts,
                                                       rule, depends_on, branches, reason):
    """自称"合并了"不算数：合并能力、份数、来源、规则都得对得上。"""
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    store = TaskStore()
    task = store.create_task("并行交付", RevisionSpec(request_text="并行处理并合并",
                                                     objective="并行交付", criteria=("交付",)))
    steps = [StepSpec(id=step_id, objective=f"写 {step_id}", capability="write_file",
                      branch=branches[step_id], acceptance_ids=("criterion-1",),
                      inputs={"path": LiteralInput(value=f"{step_id}.txt"),
                              "content": LiteralInput(value="内容")})
             for step_id in ("east", "west")]
    steps.append(_merge_with(capability, parts=parts, rule=rule, path="merged.json",
                              depends_on=depends_on, branches=branches))
    with pytest.raises(ValueError) as error:
        store.create_plan(task.task_id, task.current_revision_id,
                          PlanProposal(rationale="不合法的合并", steps=tuple(steps)),
                          default_registry().keys())
    assert reason in str(error.value)


def test_the_planner_is_told_which_merge_rules_exist():
    """规划模型必须能看见已登记的规则名，否则它只能凭空发明一个。"""
    from apcore.tasks.merge import merge_rules
    from apcore.tasks.planner import _planning_model_schema, planning_format_rules

    schema = _planning_model_schema(default_registry())
    branches = schema["$defs"]["StepSpec"]["allOf"][0]["oneOf"]
    merge_branch = next(branch for branch in branches
                        if branch["properties"]["capability"]["const"] == "merge_branch_outputs")
    advertised = merge_branch["properties"]["literal_inputs"]["properties"]["rule"]["enum"]
    assert sorted(advertised) == sorted(merge_rules())
    # 提示里也要写清同一份名单，别让两处说法各自演变。
    for name in merge_rules():
        assert name in planning_format_rules()


def test_an_unknown_merge_rule_is_reported_against_the_step_that_wrote_it():
    """非法规则名要指出是哪一步、哪个字段，不能只说"计划不合法"。"""
    from apcore.tasks.proposal_diagnostics import planning_diagnostic

    raw = json.dumps({"rationale": "并行合并", "steps": [
        {"id": "east", "objective": "写东", "capability": "write_file", "capability_version": "v1",
         "acceptance_ids": ["criterion-1"], "branch": "east",
         "literal_inputs": {"path": "east.txt", "content": "东"}, "output_inputs": {}},
        {"id": "west", "objective": "写西", "capability": "write_file", "capability_version": "v1",
         "acceptance_ids": ["criterion-1"], "branch": "west",
         "literal_inputs": {"path": "west.txt", "content": "西"}, "output_inputs": {}},
        {"id": "merge", "objective": "合并", "capability": "merge_branch_outputs",
         "capability_version": "v1", "acceptance_ids": ["criterion-1"], "branch": "",
         "depends_on": ["east", "west"], "merges": ["east", "west"],
         "literal_inputs": {"path": "merged.json", "rule": "sales-report-merge-v1"},
         "output_inputs": {}}]})
    diagnostic = planning_diagnostic(raw, "invalid planning proposal", default_registry())
    assert diagnostic.code == "invalid planning proposal"
    issues = {(issue.code, issue.location) for issue in diagnostic.issues}
    assert ("invalid_choice", ("steps", 2, "literal_inputs", "rule")) in issues


# -------------------------------------------- 规则读不懂被合并的产出（段 3 修复）


def _write_then_merge_plan(*, rule):
    """两条分支写文件，再用一条规则把它们合并起来（规则由参数决定）。"""
    steps = [StepSpec(id=step_id, objective=f"写 {step_id}", capability="write_file",
                      branch=step_id, acceptance_ids=("criterion-1",),
                      inputs={"path": LiteralInput(value=f"{step_id}.txt"),
                              "content": LiteralInput(value="内容")})
             for step_id in ("east", "west")]
    steps.append(merge_step("merge", parts=("east", "west"), rule=rule,
                             path="merged.json", depends_on=("east", "west")))
    return steps


def test_a_rule_that_cannot_read_the_parts_is_refused_at_admission(tmp_path, monkeypatch):
    """规则读不懂被合并的产出：计划准入就该拒，并说清是哪一步、缺什么。

    销售汇总规则只读得懂销售汇总步骤的结果；写文件步骤的产出是"已写入…"的
    回执，读不出金额。这种合并必须在动手之前被挡住，而不是跑到一半才失败。
    """
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    store = TaskStore()
    task = store.create_task("并行交付", RevisionSpec(request_text="并行处理并合并",
                                                      objective="并行交付", criteria=("交付",)))
    steps = _write_then_merge_plan(rule="sales_summary_total")
    with pytest.raises(ValueError) as error:
        store.create_plan(task.task_id, task.current_revision_id,
                          PlanProposal(rationale="读不懂的合并", steps=tuple(steps)),
                          default_registry().keys())
    message = str(error.value)
    assert "sales_summary_total" in message
    assert "east" in message and "west" in message
    assert "summarize_sales_csv" in message


def test_a_rule_that_reads_anything_may_merge_those_parts(tmp_path, monkeypatch):
    """同一个合并形状，换成"比各分支给的是不是同一份"的规则就该放行。

    拦截不能变成一刀切：规则读得懂的产出组合必须照旧能合并。
    """
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    store = TaskStore()
    task = store.create_task("并行交付", RevisionSpec(request_text="并行处理并合并",
                                                      objective="并行交付", criteria=("交付",)))
    steps = _write_then_merge_plan(rule="require_identical_parts")
    plan = store.create_plan(task.task_id, task.current_revision_id,
                             PlanProposal(rationale="比一致的合并", steps=tuple(steps)),
                             default_registry().keys())
    assert plan.plan_id


def test_the_diagnostic_names_the_merged_step_the_rule_cannot_read():
    """规则读不懂的合并，诊断要指到具体被合并的那一步。"""
    from apcore.tasks.proposal_diagnostics import planning_diagnostic

    raw = json.dumps({"rationale": "并行合并", "steps": [
        {"id": "east", "objective": "写东", "capability": "write_file", "capability_version": "v1",
         "acceptance_ids": ["criterion-1"], "branch": "east",
         "literal_inputs": {"path": "east.txt", "content": "东"}, "output_inputs": {}},
        {"id": "west", "objective": "写西", "capability": "write_file", "capability_version": "v1",
         "acceptance_ids": ["criterion-1"], "branch": "west",
         "literal_inputs": {"path": "west.txt", "content": "西"}, "output_inputs": {}},
        {"id": "merge", "objective": "合并", "capability": "merge_branch_outputs",
         "capability_version": "v1", "acceptance_ids": ["criterion-1"], "branch": "",
         "depends_on": ["east", "west"], "merges": ["east", "west"],
         "literal_inputs": {"path": "merged.json", "rule": "sales_summary_total"},
          "output_inputs": {}}]})
    diagnostic = planning_diagnostic(raw, "invalid planning proposal", default_registry())
    issues = {(issue.code, issue.location) for issue in diagnostic.issues}
    assert ("constraint", ("steps", 2, "merges", "east")) in issues


def test_an_unreadable_merge_output_has_its_own_reason(tmp_path, monkeypatch):
    """运行期规则读不出分支结果：给专门原因，不笼统说"待对账"。

    这是准入之后的第二道防线：形状是准入时看不出来的（例如能力后来换了产出），
    这时也要说清楚是"合并规则读不了分支结果"。
    """
    from apcore.tasks import merge as merge_module

    store, _, run, workspace = _sales_merge_plan(tmp_path, monkeypatch)

    def unreadable(rule, parts):
        raise merge_module.MergeOutputUnreadable("合并分支结果缺少销售汇总内容")

    monkeypatch.setattr(merge_module, "apply_merge", unreadable)
    approval = grant("tool.summarize_sales_csv.*", "tool.merge_branch_outputs.*")
    with pytest.raises(ExecutionBlocked):
        execute_plan(store, run.run_id, owner="worker", lease_seconds=60,
                     workspace=workspace, preauth_id=approval.id)
    assert not (workspace / "merged-sales-report.json").exists()
    current = store.get_run(run.run_id)
    assert current.problem.code == "merge_output_unreadable"
    assert current.problem.code != "action_reconciliation_required"


def test_each_merge_rule_says_what_it_can_read():
    """每条规则能读哪种产出：写在一处，准入、运行期与提示共用同一份。"""
    from apcore.tasks.merge import (MERGE_RULE_READS, merge_rule_expectation,
                                    merge_rule_reads, merge_rules)

    assert merge_rule_reads("sales_summary_total", "summarize_sales_csv")
    assert not merge_rule_reads("sales_summary_total", "write_file")
    assert merge_rule_reads("require_identical_parts", "write_file")
    for name in merge_rules():
        assert name in MERGE_RULE_READS
        assert merge_rule_expectation(name)


def test_the_planner_is_told_what_each_merge_rule_can_read():
    """提示里要写清每条规则能读哪种产出，否则模型还是会合并写文件的回执。"""
    from apcore.tasks.merge import merge_rule_expectation, merge_rules
    from apcore.tasks.planner import planning_format_rules

    text = planning_format_rules()
    for name in merge_rules():
        assert name in text
        assert merge_rule_expectation(name) in text
    assert "summarize_sales_csv" in text
