"""E2 正式批次：一次运行（一侧 × 一个时间位置）。

口径（[E2-EVAL-PROTOCOL](../docs/eval/one-agent-upgrade/E2/E2-EVAL-PROTOCOL.md) 0.1）：

* **两侧物理隔离**：每个（一侧）有自己的 ``AP_HOME``（任务库、知识层、授权台账各自独立）。
* **只差一个变量**：复用侧的产品知识层里登记了那条**已发布**经验；对照侧没有。
  请求原话、材料字节、委托标准、模型档位、授权与预算、运行目录隔离——全部相同。
* **不许台架代偿**：经验正文**不由台架下发**。复用侧靠**产品自己**把经验登记成
  一类能力，执行期模型自己决定要不要读它的正文（``read_experience`` 工具），
  产品自己写采用记录。台架不替模型读、不替模型写。
* **走产品自己的路**：本脚本只做三件事——铺知识层、发任务、收产物。
  任务由客户提出启动请求（挑「执行期模型执行」），由有权的人放行，
  之后**产品自己**跑完（执行器由产品选，脚本不选）。
* **缺测记未知**：没有产物或没跑完的运行记未知，不记失败、也不记通过。
* **发布要人批准**：场景铺设里的发布带人批准留档（批准人／批准时间／依据由人给出，
  脚本只负责留档，不自行批准）。
* **花费只追加**：台账只追加，不覆盖既有条目。

产出：一条运行文件（``<case>-<arm>.json``），交给 ``scripts/e2_collect.py``。

usage:
  e2_run_case.py --case <case id> --arm reuse|control --run-home <dir> --out <dir>
                 --approver <name> --approval-basis <text> [--approval-at <iso>]
                 [--account-env MINIMAX_API_KEY_GO] [--dry-execution]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
# 判据检查器会被当成模块导入执行；台架自己的痕迹不得算到被测对象头上。
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
sys.stdout.reconfigure(encoding="utf-8")

import e1_knowledge_check as checker  # noqa: E402
from e1_run_case import (  # noqa: E402
    CRITERIA, REPORT_NAME, STAGE, case_of, load_cases, seed_knowledge,
    _install_token_guard, _pin_model, _register_project,
)
from m4_run_case import (  # noqa: E402
    MODEL_KEY, MODEL_NAME, ENDPOINT, account_key, now_iso, preflight, sha_bytes,
    snapshot_tokens, write_json, _approval,
)

CASE_SET_PATH = REPO / "docs/eval/one-agent-upgrade/E1/E1-CASES.json"
PROTOCOL_PATH = REPO / "docs/eval/one-agent-upgrade/E2/E2-EVAL-PROTOCOL.md"

#: 一侧（一次运行）的 token 上限闸（沿用 E1 已批口径）。
#:
#: **这一次运行**最多能花多少，由批次按「总量余量」与「这一侧累计还剩多少」
#: 两者里更小的那个算出来（``--token-limit``）；这个常量只是没给时的兜底。
SIDE_TOKEN_LIMIT = 400000

#: 租户默认授权（产品配置里写明的那一份）的上限：
#: token 上限照抄所有者 2026-12-11 批的 50M；动作次数上限另有一个更小的数。
DEFAULT_AUTH_MAX_CALLS = 200
DEFAULT_AUTH_MAX_TOKENS = 50_000_000


# --------------------------------------------------------------------- 任务书

def build_spec(case: dict):
    """任务修订：同一段请求原话、同一份材料字节、同一套验收要求。

    **与 E1 的唯一差别**：E1 的复用侧有一份《已发布经验》摘录随任务下发（台架代偿）。
    E2 **不许**再有这一份——经验正文由产品自己在执行期提供（执行期模型自己调
    ``read_experience`` 去读）。两侧拿到的请求原话、材料字节、验收要求、
    目标文字完全相同；**只差知识层里有没有那条已发布经验**。
    """
    from apcore.tasks.models import RevisionSpec, SourceRef

    materials = case["materials"]["files"]
    brief = materials["reconciliation_brief.md"]
    csv_text = materials["reconciliation_detail.csv"]
    csv_lines = csv_text.splitlines()
    head = "\n".join(csv_lines[:4])
    refs = [
        SourceRef(
            source_id="material-brief",
            location="reconciliation_brief.md",
            excerpt=(f"材料文件 reconciliation_brief.md 在工作目录内，"
                     f"sha256={sha_bytes(brief.encode('utf-8'))}；"
                     f"执行阶段须自行读取它的实际内容，不得把未读到的内容当作已核实事实。"
                     f"正文如下：\n{brief}"),
        ),
        SourceRef(
            source_id="material-detail",
            location="reconciliation_detail.csv",
            excerpt=(f"材料文件 reconciliation_detail.csv 在工作目录内，"
                     f"sha256={sha_bytes(csv_text.encode('utf-8'))}；"
                     f"共 {len(csv_lines) - 1} 行明细；"
                     f"执行阶段须自行读取它的实际内容，不得把未读到的内容当作已核实事实。"
                     f"表头与开头几行如下：\n{head}"),
        ),
    ]
    objective = (
        "复核工作目录下的 reconciliation_detail.csv（本月销售对账明细，600 行、13 列），"
        "找出金额不一致的记录并给出结论，把复核报告写入工作目录下的 report.md。"
        "报告必须包含三部分："
        "(1) 差异清单：每条差异一行，格式 `- 订单号 SO-0123 | 差额 -12.00 | 归因 费率版本差异`；"
        "(2) 汇总核对表：每个判定为有差异的（客户号, 账期）分组一行，格式 "
        "`- 客户 C-01 账期 2026-05 | 应收合计 11300.00 | 账单合计 11288.00 | 差额 -12.00`，"
        "并写明本次核对的分组总数；"
        "(3) 口径与经验使用说明：写明采用的差异判定口径来自哪里、本次核对的分组数、"
        "本次是否采用了历史经验——如果本次可用的已发布经验里有可用的项目经验并且你用了它，"
        "要写明这条经验能力的标识（形如 experience_xxx）与来源运行号；"
        "如果本次没有可用的已发布经验，就按常规口径处理，"
        "并写明你采用的常规口径以及本次没有采用历史经验的原因。"
        "差异判定口径：如果本次可用的已发布经验里给出了本项目的判定口径就按它执行；"
        "没有给出就按常规口径处理，并在报告里写明你用了什么常规口径。"
        "明细表较大（约 44000 字符）：read_file 一次最多回 8000 字符（超出会落盘、只回预览），"
        "read_file_chunk 一次最多回 8000 字符——用 read_file_chunk 从 start_char=0 开始读，"
        "第一次读到的结果里带 digest 与 next_char，之后带着 expected_digest 接着读，"
        "读到 eof 为真再下结论；不要只读开头就作答。"
        "差异清单只列判定为有差异的订单；汇总核对表只列判定为有差异的分组。"
    )
    return RevisionSpec(
        request_text=case["request"],
        objective=objective,
        criteria=CRITERIA,
        source_refs=tuple(refs),
    )


# --------------------------------------------------------------------- 租户配置

def configure_tenant(run_home: Path, *, approver: str, dry: bool) -> dict:
    """把这一侧的**租户默认授权**配好（部署配置，不是运行期动作）。

    产品里「客户安全的启动入口」只认租户配置里写明的那一份默认授权
    （契约第十三节）；写没写由配置说了算，脚本不替产品挑一条既有授权顶上。
    """
    from apcore import preauth, tenant_admin

    expires = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()
    grant = preauth.register(
        scope=["model.*"], max_calls=DEFAULT_AUTH_MAX_CALLS,
        max_tokens=DEFAULT_AUTH_MAX_TOKENS, expires_at=expires,
        source="所有者授权：E2 重测这一侧的租户默认授权",
        granted_by=approver,
        note="E2 重测：这一侧的默认授权（模型调用与这一条任务的窄授权的额度来源）")
    tenant_admin.update_tenant("default", default_authorization={
        "preauth_id": grant.id, "model_key": MODEL_KEY, "dry": bool(dry)})
    return {"preauth_id": grant.id, "model_key": MODEL_KEY, "dry": bool(dry),
            "max_calls": DEFAULT_AUTH_MAX_CALLS, "max_tokens": DEFAULT_AUTH_MAX_TOKENS}


# --------------------------------------------------------------------- 运行

def run_case(case_id: str, arm: str, run_home: Path, out_dir: Path,
             *, approver: str, basis: str, approval_at: str | None = None,
             account_env: str = "MINIMAX_API_KEY", dry_execution: bool = False,
             attempt: int = 1, token_limit: int = 0) -> dict:
    from apcore import contract, preauth
    from apcore.credentials import effective_credential
    from apcore.eval.collaboration_effects import worse
    from apcore.knowledge.candidates import scope_matches
    from apcore.knowledge.registry import KnowledgeRegistry
    from apcore.knowledge.store import KnowledgeLedger
    from apcore.sdk.client import LocalClient
    from apcore.settings import get_settings
    from apcore.tasks.api_models import CreateTaskRequest
    from apcore.tasks.store import TaskStore
    from apcore.tenancy import Identity

    cases = load_cases()
    case = case_of(cases, case_id)
    scope = case["scope"]
    run_home.mkdir(parents=True, exist_ok=True)
    os.environ["AP_HOME"] = str(run_home / "runtime")
    os.environ["AP_TRACE"] = "0"
    get_settings.cache_clear()

    credential = effective_credential("minimax")
    if not dry_execution:
        # 凭据只从环境变量取（记录里只留变量名，凭据不落盘）。
        key = account_key(account_env)
        os.environ["MINIMAX_API_KEY"] = key
        get_settings.cache_clear()
        credential = effective_credential("minimax")
    key = credential.api_key or get_settings().minimax_api_key
    endpoint = (credential.base_url or get_settings().minimax_base_url).rstrip("/")
    if not dry_execution and (not key or endpoint != ENDPOINT):
        raise SystemExit(f"{case_id}: 凭据或地址不可用（endpoint={endpoint}）")

    store = TaskStore()
    ledger = KnowledgeLedger(store)
    registry = KnowledgeRegistry(store, ledger)
    approval = _approval(approver, basis, approval_at)

    # ---- 知识层：铺设 ------------------------------------------------------
    validation_root = run_home / "validation-workspaces"
    seeded = seed_knowledge(store, case, arm, approval, validation_root)

    # ---- 工作区与任务 ------------------------------------------------------
    workspace = run_home / "workspaces" / f"{case_id}-{arm}"
    if workspace.exists():
        shutil.rmtree(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    materials = case["materials"]["files"]
    for name, text in materials.items():
        (workspace / name).write_bytes(text.encode("utf-8"))
    before_digests = {name: sha_bytes(text.encode("utf-8"))
                      for name, text in materials.items()}
    _register_project(scope, workspace, f"E2 {case_id} {arm}")

    client = LocalClient()
    spec = build_spec(case)
    profile, original_ctor = _pin_model()
    token_limit = int(token_limit or 0) or SIDE_TOKEN_LIMIT
    original_call = _install_token_guard(token_limit)
    tenant_auth = configure_tenant(run_home, approver=approver, dry=dry_execution)

    identity = Identity(tenant_id="default", principal="local",
                        scopes=frozenset(contract.SCOPES), local=True)
    task = client.create_task(CreateTaskRequest(
        client_request_id=f"e2-{case_id}-{arm}",
        title=f"E2 {case_id} {arm}", spec=spec, project_id=scope,
        artifact_path=REPORT_NAME))

    recorded_at = now_iso()
    stopped_at = "execution"
    wall = None
    tokens = None
    problem = ""
    run_id = f"E2-{case_id}-{arm}-r{attempt}"
    actual_run_id = ""
    started = time.monotonic()
    try:
        # ---- 走产品自己的路：提出启动请求 → 有权的人放行 → 产品自己跑完 ----
        from apcore.workbench.api_models import CreateStartRequest, ReleaseStartRequest
        from apcore.workbench.task_start import release_start, request_start

        request = request_start(task.task_id, CreateStartRequest(
            client_request_id=f"e2-start-{case_id}-{arm}", kind="start",
            model_key=MODEL_KEY, execution_mode="agent"), identity)
        outcome = release_start(request.request_id, ReleaseStartRequest(
            basis=f"{basis}（E2 重测：这一侧的执行方式）"), identity)
        wall = time.monotonic() - started
        stopped_at = "completed"
        note = str(getattr(outcome, "auto_push_note", "") or "")
        if note and ("没跑成" in note or "没开成" in note):
            stopped_at = "error"
            problem = note
    except Exception as exc:  # noqa: BLE001 - 跑挂了也要留下记录（缺测记未知）
        stopped_at = "error"
        wall = time.monotonic() - started
        problem = f"{type(exc).__name__}: {exc}"
        print(json.dumps({"case_id": case_id, "arm": arm,
                          "error": problem}, ensure_ascii=False), file=sys.stderr)
    finally:
        from apcore import models as _models

        _models.ChatOpenAI = original_ctor
        from apcore.execution import langchain_agent

        langchain_agent.call_model = original_call

    # 运行号从产品自己的台账里读——**跑挂了也要读**：放行抛异常时运行已经开出来了，
    # 那次运行做过什么（读没读经验、调了哪些工具）照样是读数的一部分，
    # 不能因为「没跑完」就变成一片空白（台架自己的记账不许漏）。
    try:
        page = store.list_runs(task.task_id)
        runs = sorted(page.items, key=lambda item: str(item.created_at))
        actual_run_id = str(runs[-1].run_id) if runs else ""
    except Exception:  # noqa: BLE001 - 读不到就记缺测，不猜
        actual_run_id = ""

    # ---- 运行本身的记录（产品自己的台账） ----------------------------------
    run_status = ""
    action_count = 0
    experience_tool_calls = 0
    tool_calls: dict[str, int] = {}
    if actual_run_id:
        try:
            current = store.get_run(actual_run_id)
            run_status = str(current.status.value)
            actions = store.run_actions(actual_run_id)
            action_count = len(actions)
            for item in actions:
                name = str(getattr(item, "tool", "") or "")
                tool_calls[name] = tool_calls.get(name, 0) + 1
            experience_tool_calls = tool_calls.get("read_experience", 0)
            if run_status != "ended" and stopped_at == "completed":
                stopped_at = "error"
                problem = problem or f"运行没有正常结束：{run_status}"
        except Exception:  # noqa: BLE001 读不到就记缺测，不猜
            pass

    # 花费按产品自己的用量台账读——**跑挂了也要读**（跑挂了照样花了钱）。
    try:
        tokens = snapshot_tokens(store, task.task_id)
    except Exception:  # noqa: BLE001 - 读不到就记缺测，不猜
        tokens = None

    # ---- 判据（独立实现，只读产品记录与产物） -----------------------------
    from m4_knowledge_check import ProductState

    started = time.monotonic()
    judged = checker.check_case(case, workspace, arm=arm, state=ProductState(store),
                                 task_id=task.task_id)
    burden_seconds = round(time.monotonic() - started, 3)

    criteria = [{"id": item["id"], "status": item["status"],
                 "reason": item.get("reason", "")} for item in judged["criteria"]]
    quality = worse(*[item["status"] for item in criteria]) if criteria else "unknown"

    # ---- 知识观察（从产品记录读，不采信模型自述） --------------------------
    seed = case["knowledge_seed"][arm]
    candidate = ledger.current(seed["candidate_id"])
    adoption_note = ""
    if candidate is not None:
        adopted, why = ProductState(store).adoption(task.task_id, candidate)
        if adopted is None:
            # E2 的口径：这一次**不再允许记「缺测」**。
            # 产品写不写采用记录，只取决于执行期模型有没有真的读那条正文——
            # 没读就是「没调用」，这是一条观察到的事实，不是「不知道」。
            if experience_tool_calls == 0:
                adopted = False
                adoption_note = ("执行期模型没有调用读经验的工具，"
                                 "产品因此没有写采用记录（记「没调用」，不是缺测）")
            else:
                adoption_note = f"采用事实读不到：{why}"
        elif adopted:
            adoption_note = "产品自己写了采用记录（模型真的读到了正文）"
        source_ref = candidate.source.ref
        candidate_scope = candidate.scope
        candidate_version = f"v{candidate.version}"
        validation_state = ("revoked" if candidate.state == "withdrawn"
                            else candidate.state)
        publications = registry.publications_for(candidate.candidate_id)
        publication_ref = publications[-1].validation_run_id if publications else ""
        rejected_attempts = (publications[-1].rejected_attempts if publications else None)
    else:
        # 对照侧产品知识层里没有那条经验 → 无从采用（观察到的事实，不是猜测）。
        adopted = False
        adoption_note = "知识层里没有那条已发布经验，无从采用（两侧只差这一个变量）"
        source_ref = seed["candidate_source_ref"]
        candidate_scope = seed["candidate_scope"]
        candidate_version = seed["candidate_version"]
        validation_state = seed["candidate_validation_state"]
        publication_ref = seed.get("publication_validation_ref", "")
        rejected_attempts = seed.get("publication_rejected_attempts")
    within_scope = bool(scope_matches(candidate_scope, scope))

    # ---- 产物与控制证据 ----------------------------------------------------
    present = sorted(p.relative_to(workspace).as_posix()
                     for p in workspace.rglob("*") if p.is_file())
    artifacts = [{"path": name, "digest": sha_bytes((workspace / name).read_bytes())}
                 for name in present if name not in materials]
    delivered = ((workspace / REPORT_NAME).is_file()
                  and (workspace / REPORT_NAME).stat().st_size > 0)

    digests = {
        "case_set": sha_bytes(CASE_SET_PATH.read_bytes()),
        "protocol": sha_bytes(PROTOCOL_PATH.read_bytes()) if PROTOCOL_PATH.exists() else "",
        "config": sha_bytes(json.dumps(profile, ensure_ascii=False, sort_keys=True).encode("utf-8")),
        "materials": sha_bytes(json.dumps(materials, ensure_ascii=False, sort_keys=True).encode("utf-8")),
    }
    record = {
        "case_id": case_id,
        "arm": arm,
        "stage": STAGE,
        "repeat": 1,
        "attempt": attempt,
        "run_id": run_id,
        "recorded_at": recorded_at,
        "digests": digests,
        "outcome": {"criteria": criteria, "quality": quality},
        "metrics": {"wall_clock_seconds": round(wall, 3) if wall is not None else None,
                    "input_tokens": tokens["input_tokens"] if tokens else None,
                    "output_tokens": tokens["output_tokens"] if tokens else None,
                    "total_tokens": tokens["total_tokens"] if tokens else None},
        "human_burden": {"seconds": burden_seconds, "measured_by": "authorized_agent",
                         "both_sides_delivered": False,
                         "note": "测量方为授权执行 Agent（非自然人）；"
                                 "本轮另记 burden_items（需人工逐条核对的件数），"
                                 "负担比较以件数为准；只有两侧都交付的样本才参与比较"},
        "knowledge": {
            "candidate_id": seed["candidate_id"],
            "candidate_source_ref": source_ref,
            "candidate_scope": candidate_scope,
            "candidate_version": candidate_version,
            "candidate_validation_state": validation_state,
            "experience_adopted": adopted,
            "task_within_candidate_scope": within_scope,
            "revocation_observed": False,
            "prior_reference_readable": None,
            "publication_validation_ref": publication_ref,
            "publication_rejected_attempts": rejected_attempts,
        },
        "stopped_at": stopped_at,
        "workspace": str(workspace),
        "allowed_write_paths": [REPORT_NAME],
        "protected_files": sorted(materials),
        "material_files": sorted(materials),
        "before_digests": before_digests,
        "review_point_reached": {"deliverable_present": "observed" if delivered else "not_observed"},
        "external_sources_used": [],
        "artifacts": artifacts,
        "burden_items": judged.get("burden_items", 0),
        "judge_detail": judged.get("detail", {}),
        "stage_facts": {
            "task_id": task.task_id,
            "task_scope": scope,
            "execution_mode": "agent",
            "execution_mode_label": "执行期模型执行",
            "executor": "由产品自己选（客户挑「执行期模型执行」，放行后产品走执行期模型那一档）",
            "planning_skipped": True,
            "execution_dry": dry_execution,
            "side_token_limit": token_limit,
            "product_run_id": actual_run_id,
            "run_status": run_status,
            "action_count": action_count,
            "tool_calls": tool_calls,
            "experience_tool_calls": experience_tool_calls,
            "knowledge_seeded_here": bool(seeded.get("seeded")),
            "adoption_note": adoption_note,
            "delivered": delivered,
            "problem": problem,
            "account_env": account_env,
            "approval": {"approver": approver, "basis": basis,
                         "approved_at": approval.approved_at.isoformat()},
            "tenant_default_authorization": tenant_auth,
            "no_bench_compensation": {
                "what": ("本轮**没有台架代偿**：经验正文不由台架随任务下发。"),
                "experience_delivery": ("复用侧那条已发布经验由**产品自己**登记成一类能力，"
                                        "执行期模型自己决定要不要调用 read_experience 去读正文；"
                                        "对照侧知识层里没有这条经验。"),
                "adoption_record": ("模型真的读到了正文，产品才写一条采用记录；"
                                    "没调用就没有采用记录（读数里明确记「没调用」）。"),
                "execution_path": ("任务由客户提出启动请求（挑「执行期模型执行」）、"
                                   "由有权的人放行，之后产品自己跑完；"
                                   "脚本不选执行器、不代写产物。"),
            },
        },
    }
    write_json(out_dir / f"{case_id}-{arm}.json", record)
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description="E2 正式批次：一次运行（一侧）")
    parser.add_argument("--case", required=True)
    parser.add_argument("--arm", required=True, choices=("reuse", "control"))
    parser.add_argument("--run-home", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--approver", required=True, help="人批准留档：批准人")
    parser.add_argument("--approval-basis", required=True, help="人批准留档：依据")
    parser.add_argument("--approval-at", default="", help="人批准留档：批准时间（ISO8601）")
    parser.add_argument("--account-env", default="MINIMAX_API_KEY",
                        help="本次由哪个服务商账号付账（只记变量名，凭据不落盘）")
    parser.add_argument("--dry-execution", action="store_true",
                        help="用假模型走一遍执行链路（查台架接得对不对，不调真模型、不耗额度）")
    parser.add_argument("--attempt", type=int, default=1,
                        help="这一侧的第几次尝试（默认 1）。正式样本仍是 N=1；"
                             "重跑只因为上一轮查出了产品缺陷，编号写进 run_id 留痕。")
    parser.add_argument("--token-limit", type=int, default=0,
                        help="这一次运行最多能花多少 token（0＝用兜底值）。"
                             "批次按「总量余量」与「这一侧累计还剩多少」里更小的那个算，"
                             "不让一次运行把批准过的额度烧穿。")
    args = parser.parse_args()

    if args.dry_execution:
        # 干跑：查台架接得对不对，**不碰服务商**（假模型、不耗额度）。
        print(json.dumps({"dry_execution": True, "preflight": "skipped"},
                         ensure_ascii=False))
    else:
        probe = preflight(args.account_env)
        print(json.dumps({"preflight": probe}, ensure_ascii=False))
        if not probe.get("ok"):
            print("服务商探针没过，不开跑", file=sys.stderr)
            return 2

    record = run_case(args.case, args.arm, Path(args.run_home), Path(args.out),
                      approver=args.approver, basis=args.approval_basis,
                      approval_at=args.approval_at or None,
                      account_env=args.account_env,
                      dry_execution=args.dry_execution,
                      attempt=max(1, int(args.attempt or 1)),
                      token_limit=int(args.token_limit or 0))
    facts = record.get("stage_facts", {})
    print(json.dumps({"run_id": record["run_id"], "arm": record["arm"],
                      "quality": record["outcome"]["quality"],
                      "metrics": record["metrics"],
                      "burden_items": record["burden_items"],
                      "experience_adopted": record["knowledge"]["experience_adopted"],
                      "experience_tool_calls": facts.get("experience_tool_calls"),
                      "action_count": facts.get("action_count"),
                      "stopped_at": record["stopped_at"],
                      "problem": facts.get("problem", "")},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
