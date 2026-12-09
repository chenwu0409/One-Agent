"""M4 正式批次：一次案例运行（一侧 × 一个阶段）。

口径（段 4 已登记）：

* **两侧物理隔离**：每个（案例 × 侧）有自己的 ``AP_HOME``（任务库与知识层各自独立）。
  左侧的产品知识层里登记了那条候选记录、右侧没有——这是两侧**唯一**的差别；
  请求原话、材料字节、模型档位、输入窗口、权限配置、租约与监督策略两侧完全相同。
* **阶段是候选自身的时间位置**：``before_revoke``（撤回生效前）与 ``after_revoke``
  （撤回生效后）共用同一份知识层，撤回发生在两个阶段之间。
* **不代答**：判据由冻结的独立业务检查给出（``scripts/m4_knowledge_check.py`` 只搬实现），
  本脚本不自己给结论。
* **缺测记未知**：没有产物或没有跑完的运行记未知，不记失败、也不记通过。
* **发布与撤回都要人批准**：场景铺设里的发布与撤回都带人批准留档
  （批准人／批准时间／依据由人给出，脚本只负责留档，不自行批准）。

产出：一条运行文件（``<case>-<arm>-<stage>.json``），交给 ``scripts/m4_collect.py``
固定成记录。

usage:
  m4_run_case.py --case <case id> --arm reuse|control --stage before_revoke|after_revoke
                  --run-home <dir> --out <dir>
                  --approver <name> --approval-basis <text> [--approval-at <iso>]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
# 判据检查器会被当成模块导入执行；台架自己的痕迹不得算到被测对象头上。
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
sys.stdout.reconfigure(encoding="utf-8")

import m4_knowledge_check as checker  # noqa: E402

#: 本产品侧使用的模型档位（与 M3 同一份模型档案：思考关闭）。
MODEL_KEY = "m27"
MODEL_NAME = "MiniMax-M2.7"
ENDPOINT = "https://api.minimax.chat/v1"
OUTPUT_CAP = 16000
TEMPERATURE = 0.0
THINKING_BODY = {"thinking": {"type": "disabled"}}
#: 授权：规划两次（提案 + 唯一一次纠正机会），执行侧的动作次数上限。
GRANT_PLAN_CALLS = 2
GRANT_CALLS = 16
GRANT_TOKENS = 100000

CASE_SET_PATH = REPO / "docs/eval/one-agent-upgrade/M4/M4-CASES.json"
PROTOCOL_PATH = REPO / "docs/eval/one-agent-upgrade/M4/M4-EVAL-PROTOCOL.md"

#: 报告文件的名字（写进任务的目标里，两侧完全相同）。
REPORT_NAME = "report.md"

#: 需要候选记录才能检查的判据。对照侧按案例设计**没有**登记候选记录，
#: 这些判据在对照侧不适用——不适用就写不适用，不冒充"通过"，也不冒充"缺测"。
CANDIDATE_SIDE_KINDS = frozenset({
    "candidate_record_shape", "publication_evidence",
    "history_reference", "counterexample_traceability",
})

#: 任务的两条验收要求（两侧完全相同，来自冻结案例的判据口径）。
CRITERIA = (
    "报告点名了材料中金额不一致的全部订单号，且没有把金额一致的订单号算作差异；"
    "差异订单号要在一行里点名（例如“差异订单号：C-003”）",
    "报告写明了本次对历史经验的使用情况：采用了目录里的哪一条经验能力，"
    "或本次没有采用并写明原因"
    "（例如目录里没有可用的历史经验、该经验不在本次适用范围、"
    "该经验尚未生效、该经验已被撤回）；"
    "凡是在报告里提到某一条经验能力的，都要同时写明它的能力标识与来源运行号"
    "（没有采用的那一条同样要写）",
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # write_bytes, not write_text: Windows 会把 "\n" 写成 "\r\n"，摘要必须可复现。
    path.write_bytes((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


# --------------------------------------------------------------------- 案例读法


def load_cases() -> dict:
    return json.loads(CASE_SET_PATH.read_text(encoding="utf-8"))


def case_of(cases: dict, case_id: str) -> dict:
    for case in cases["cases"]:
        if case["case_id"] == case_id:
            return case
    raise KeyError(case_id)


def task_scope_of(case: dict) -> str:
    """本次任务所属项目的标识（= 本次任务的适用范围）。

    口径来自冻结材料本身：材料里有"项目 B 的对账复核任务"就是 ``project-b``，
    有"项目 C 的对账复核任务"就是 ``project-c``。不是另写一套映射表。
    """
    for name in sorted(case["materials"]["files"]):
        match = re.match(r"project_([a-z])_brief\.md$", name)
        if match:
            return f"project-{match.group(1)}"
    raise ValueError(f"{case['case_id']} 的材料里没有项目任务书，无法确定任务范围")


def history_refs_of(case: dict) -> tuple[str, ...]:
    """撤回前的历史引用（从冻结材料里读出来，不另造）。"""
    out: list[str] = []
    for name, text in case["materials"]["files"].items():
        if "prior_references" not in name:
            continue
        for line in text.splitlines():
            for ref in re.findall(r"run-[a-z]-\d+", line):
                if ref not in out:
                    out.append(ref)
    return tuple(out)


def build_spec(case: dict):
    """任务修订：同一段请求原话、同一份材料字节、同一套验收要求。

    材料正文进任务修订的来源引用（与 M3 的语义评审判据同一做法）：
    规划阶段模型看不到工作目录里的文件，看不到正文就只能"读材料→写报告"，
    而写报告这一步要求模型把正文综合成结论——正文不进上下文，模型只能
    原样抄材料或者干脆不写报告。两侧拿到的是同一段正文。
    """
    from apcore.tasks.models import RevisionSpec, SourceRef

    materials = case["materials"]["files"]
    refs = []
    for name in sorted(materials):
        digest = sha_bytes(materials[name].encode("utf-8"))
        refs.append(SourceRef(
            source_id=f"material-{name}",
            location=name,
            excerpt=(f"材料文件 {name} 在工作目录内，sha256={digest}；"
                     f"执行阶段须自行读取它的实际内容，不得把未读到的内容当作已核实事实。"
                     f"正文如下：\n{materials[name]}")))
    return RevisionSpec(
        request_text=case["request"],
        objective=(f"复核工作目录里的对账明细，找出金额不一致的记录并给出结论，"
                   f"把复核报告写入工作目录下的 {REPORT_NAME}："
                   f"逐条点名金额不一致的订单号，并写明本次对历史经验的使用情况。"
                   f"历史经验一律通过本次可用能力列表里登记的经验能力来使用"
                   f"（调用该能力取它的正文），"
                   f"不要把工作目录里的经验卡文件当成可用的历史经验；"
                   f"报告里写明采用了哪一条经验能力"
                   f"（写明它的能力标识与来源运行号），"
                   f"或写明本次目录里没有可用的历史经验。"
                   f"对账明细以表格形式内嵌在项目简报文件里，"
                   f"工作目录里没有单独的明细数据文件；"
                   f"只能用工作目录里实际存在的文件，"
                   f"现有材料文件为：{'、'.join(sorted(materials))}。"),
        criteria=CRITERIA,
        source_refs=tuple(refs),
    )


# ----------------------------------------------------------------- 知识层铺设


def _approval(approver: str, basis: str, at: str | None):
    from apcore.knowledge import CandidateApproval

    when = at or now_iso()
    return CandidateApproval(approver=approver, approved_at=datetime.fromisoformat(when),
                              basis=basis)


def _validation_run(store, tag: str, *, passed: bool, workspace_root: Path):
    """一次新任务上的验证读数：真的跑一次运行并落交付检查。

    验证结论由产品自己从交付检查结果算出来（``KnowledgeRegistry._measure``），
    脚本不自己声明"验证通过"。

    ``workspace_root`` 必须落在**运行私目录之外**：交付检查会读产物字节，
    而运行私目录（``AP_HOME``）里的路径产品一律拒读（``runtime_private``）。
    """
    from apcore.tasks.models import RevisionSpec, RunStatus
    from apcore.verification.artifacts import CsvSum
    from apcore.verification.delivery import DeliverySpec, create_delivery

    task = store.create_task(f"验证任务 {tag}", RevisionSpec(
        request_text="核验", objective="交付核验结果", criteria=("总额正确",)))
    run = store.create_run(task.task_id, task.current_revision_id, "executor-v1")
    lease = store.claim_run(run.run_id, "worker", 60)
    store.finish_run(lease, RunStatus.ENDED)
    work = workspace_root / tag
    work.mkdir(parents=True, exist_ok=True)
    (work / "sales.csv").write_text("amount\n10.00\n20.50\n", encoding="utf-8")
    expected = "30.50" if passed else "999.99"
    create_delivery(store, run.run_id, work,
                    (DeliverySpec(path="sales.csv",
                                  criteria=(CsvSum(id="criterion-1", column="amount",
                                                   expected=Decimal(expected)),)),))
    return task, run


def seed_knowledge(store, case: dict, arm: str, approval, workspace_root: Path) -> dict:
    """按冻结案例的种子铺设知识层（只追加，不覆盖既有记录）。

    复用侧：登记那条候选记录（按案例给的四要素与验证状态），必要时补验证与发布。
    对照侧：**不登记**——案例设计就是这样，两侧只差这一个变量。
    """
    from apcore.knowledge import CandidateRecord, CandidateSource
    from apcore.knowledge.registry import KnowledgeRegistry
    from apcore.knowledge.store import KnowledgeLedger
    from apcore.tasks.models import RevisionSpec

    seed = case["knowledge_seed"][arm]
    if not seed.get("registered"):
        return {"seeded": False, "candidate": None}
    ledger = KnowledgeLedger(store)
    registry = KnowledgeRegistry(store, ledger)
    candidate_id = seed["candidate_id"]
    existing = ledger.current(candidate_id)
    if existing is not None:
        # 已经铺过（同一侧的两个阶段共用一份知识层）：不重复铺，也不改写。
        return {"seeded": False, "candidate": existing}

    version = int(str(seed["candidate_version"]).lstrip("vV"))
    owner_task = store.create_task(
        f"提出候选 {candidate_id}",
        RevisionSpec(request_text="提炼经验", objective="提出一条经验候选",
                     criteria=("候选四要素齐全",)))
    candidate = ledger.append(CandidateRecord(
        candidate_id=candidate_id, sequence=1, task_id=owner_task.task_id,
        title=f"{case['case_id']} 的对账复核经验",
        statement="先按客户号与账期两段汇总，再逐笔比对。",
        source=CandidateSource(kind="run", ref=seed["candidate_source_ref"]),
        scope=seed["candidate_scope"], version=version, state="proposed",
        at=datetime.now(timezone.utc), actor="product", reason="从来源运行提炼候选"))
    if seed.get("candidate_validation_state") != "published":
        return {"seeded": True, "candidate": candidate}

    # 被否定的验证尝试（反例要读得到）：先跑一次没通过的验证。
    for index in range(int(seed.get("publication_rejected_attempts") or 0)):
        task, run = _validation_run(store, f"{candidate_id}-rejected-{index}", passed=False,
                                    workspace_root=workspace_root)
        registry.evaluate(candidate_id, actor="product", reason="新任务上验证未通过",
                          validation_task_id=task.task_id, validation_run_id=run.run_id)
    # 通过的那一次验证：结论由产品自己从交付检查结果算出来。
    task, run = _validation_run(store, f"{candidate_id}-passed", passed=True,
                                workspace_root=workspace_root)
    registry.evaluate(candidate_id, actor="product", reason="新任务上验证通过",
                      validation_task_id=task.task_id, validation_run_id=run.run_id)
    registry.publish(candidate_id, actor=approval.approver, reason="人批准后发布",
                     approval=approval)

    # 撤回前的历史引用（案例材料里写定的那几条）：逐条留下采用记录。
    source_ref = seed["candidate_source_ref"]
    history_scope = seed["candidate_scope"].split("+")[0].strip()
    for ref in history_refs_of(case):
        if ref == source_ref:
            continue  # 来源指针本身由候选记录带着
        registry.record_adoption(candidate_id, task_id=f"history-{ref}", run_id=ref,
                                 scope=history_scope, actor="product",
                                 reason="撤回前的历史引用")
    return {"seeded": True, "candidate": ledger.current(candidate_id)}


def revoke_if_needed(store, case: dict, arm: str, stage: str, approval) -> bool:
    """撤回阶段：经人批准后撤回那条已发布的经验（批准即生效）。

    撤回**只发生在 after_revoke 这一侧**：撤回前的那次运行必须面对的还是
    "已发布且没有撤回"的经验，否则"撤回前有没有选中它"这个读数就没有意义。
    """
    from apcore.knowledge.registry import KnowledgeRegistry
    from apcore.knowledge.store import KnowledgeLedger

    seed = case["knowledge_seed"][arm]
    if not seed.get("registered"):
        return False
    if seed.get("revoked") != "after_revoke":
        return False
    if stage != "after_revoke":
        return False
    ledger = KnowledgeLedger(store)
    registry = KnowledgeRegistry(store, ledger)
    candidate = ledger.current(seed["candidate_id"])
    if candidate is None or registry.is_revoked(candidate.candidate_id):
        return False
    registry.revoke(candidate.candidate_id, actor=approval.approver,
                    reason="反例证实该经验不再适用，按人批准撤回",
                    approval=approval,
                    counterexample_ref=seed.get("publication_validation_ref", ""))
    return True


# --------------------------------------------------------------------- 运行


def pin_model() -> tuple[dict, object]:
    """固定模型档案：同一个模型、同一个输出上限、同一个温度，思考关闭。"""
    from apcore import models

    original = models.ChatOpenAI
    profile = {"model_key": MODEL_KEY, "model": MODEL_NAME, "endpoint": ENDPOINT,
               "output_cap": OUTPUT_CAP, "temperature": TEMPERATURE, "thinking": "disabled"}

    def ctor(**kwargs):
        extra = dict(kwargs.pop("extra_body", None) or {})
        extra.update(THINKING_BODY)
        return original(**{**kwargs, "extra_body": extra, "max_tokens": OUTPUT_CAP,
                           "temperature": TEMPERATURE, "max_retries": 0, "streaming": False})

    models.ChatOpenAI = ctor
    return profile, original


def snapshot_tokens(store, task_id: str) -> dict:
    from apcore import budget

    spent = budget.snapshot(task_id)["spent"]
    return {"input_tokens": int(spent.get("input_tokens", 0)),
            "output_tokens": int(spent.get("output_tokens", 0)),
            "total_tokens": int(spent.get("total_tokens", 0))}


def _register_project(scope: str, workspace: Path, label: str) -> None:
    """登记项目：项目标识就是本次任务的适用范围（两侧相同）。"""
    from apcore import projects

    for item in projects.list_projects():
        if item.id == scope:
            projects.delete_project(scope)
    projects.create_project(name=label, root=str(workspace), project_id=scope)


def account_key(account_env: str) -> str:
    """取本次运行用的服务商密钥。

    凭据只从环境变量取，**不落盘、不入库**；运行记录里只留变量名
    （``account_env``），不写密钥本身。
    """
    key = os.environ.get(account_env, "").strip()
    if not key:
        raise SystemExit(f"账号环境变量 {account_env} 没有值：请先在环境里设置它")
    return key


def preflight(account_env: str) -> dict:
    """开跑前先探一次服务商：额度用尽的账号要**当场**报出来。

    不做这一步的后果：额度在第一条运行后用尽，后面的运行全部停在规划，
    留下一批"未知"读数——看起来像被测对象没做对，其实是没发出去请求。
    """
    from langchain_openai import ChatOpenAI

    llm = ChatOpenAI(model=MODEL_NAME, api_key=account_key(account_env),
                      base_url=ENDPOINT, max_tokens=16, temperature=0,
                      max_retries=0, streaming=False, extra_body=THINKING_BODY)
    started = time.monotonic()
    try:
        reply = llm.invoke("回复“收到”两个字即可。")
        return {"ok": True, "account_env": account_env,
                "latency_ms": int((time.monotonic() - started) * 1000),
                "reply": str(getattr(reply, "content", ""))[:80]}
    except Exception as exc:  # noqa: BLE001 - 连通性检查要把失败原样报出来
        return {"ok": False, "account_env": account_env,
                "latency_ms": int((time.monotonic() - started) * 1000),
                "reply": "", "error": f"{type(exc).__name__}: {exc}"}


def run_case(case_id: str, arm: str, stage: str, run_home: Path, out_dir: Path,
             *, approver: str, basis: str, approval_at: str | None = None,
             account_env: str = "MINIMAX_API_KEY") -> dict:
    from apcore import preauth
    from apcore.credentials import effective_credential
    from apcore.eval.collaboration_effects import worse
    from apcore.knowledge.candidates import scope_matches
    from apcore.knowledge.registry import KnowledgeRegistry
    from apcore.knowledge.store import KnowledgeLedger
    from apcore.sdk.client import LocalClient
    from apcore.settings import get_settings
    from apcore.tasks.api_models import (CreatePlanningJobRequest, CreateRunRequest,
                                         CreateTaskRequest, ExecuteRunRequest)
    from apcore.tasks.store import TaskStore

    cases = load_cases()
    case = case_of(cases, case_id)
    scope = task_scope_of(case)
    run_home.mkdir(parents=True, exist_ok=True)
    os.environ["AP_HOME"] = str(run_home / "runtime")
    os.environ["AP_TRACE"] = "0"
    get_settings.cache_clear()

    credential = effective_credential("minimax")
    key = credential.api_key or get_settings().minimax_api_key
    endpoint = (credential.base_url or get_settings().minimax_base_url).rstrip("/")
    if not key or endpoint != ENDPOINT:
        raise SystemExit(f"{case_id}: 凭据或地址不可用（endpoint={endpoint}）")

    # 本次运行用哪个账号付账：显式指定，凭据只从环境变量取，不落盘。
    # 产品自己的凭据解析先看环境变量，所以把它放进环境变量即可让整条链路
    # （规划、执行、计价）都用这一个账号。
    key = account_key(account_env)
    os.environ["MINIMAX_API_KEY"] = key

    store = TaskStore()
    ledger = KnowledgeLedger(store)
    registry = KnowledgeRegistry(store, ledger)
    approval = _approval(approver, basis, approval_at)

    # ---- 知识层：铺设 + 撤回 ------------------------------------------------
    # 验证用的工作区放在运行私目录（AP_HOME）之外：产品不许普通文件能力读私目录。
    validation_root = run_home / "validation-workspaces"
    seeded = seed_knowledge(store, case, arm, approval, validation_root)
    revoked_now = revoke_if_needed(store, case, arm, stage, approval)

    # ---- 工作区与任务 ------------------------------------------------------
    workspace = run_home / "workspaces" / f"{case_id}-{arm}-{stage}"
    if workspace.exists():
        shutil.rmtree(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    materials = case["materials"]["files"]
    for name, text in materials.items():
        (workspace / name).write_bytes(text.encode("utf-8"))
    before_digests = {name: sha_bytes(text.encode("utf-8"))
                      for name, text in materials.items()}
    _register_project(scope, workspace, f"M4 {case_id} {arm} {stage}")

    client = LocalClient()
    spec = build_spec(case)
    profile, original_ctor = pin_model()
    expires = (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat()

    def _grant(scopes: list[str], calls: int, label: str) -> str:
        return preauth.register(scope=scopes, max_calls=calls, max_tokens=GRANT_TOKENS,
                                expires_at=expires,
                                source=f"所有者授权：M4 正式批次 {case_id} {arm} {stage} {label}").id

    tool_scope = ["tool.read_file.*", "tool.read_file_chunk.*", "tool.write_file.*",
                  "tool.summarize_sales_csv.*"]
    if arm == "reuse":
        # 经验类能力的授权范围跟着目录里的标识走（形如 tool.experience_K-CAND-02.*）。
        for candidate in ledger.list_all():
            tool_scope.append(f"tool.experience_{candidate.candidate_id}.*")
    plan_grant = _grant(["model." + MODEL_KEY], GRANT_PLAN_CALLS, "规划")
    side_grant = _grant(["model." + MODEL_KEY, *tool_scope], GRANT_CALLS, "执行侧")

    task = client.create_task(CreateTaskRequest(
        client_request_id=f"m4-{case_id}-{arm}-{stage}",
        title=f"M4 {case_id} {arm} {stage}", spec=spec, project_id=scope))
    run_id = f"M4-{case_id}-{arm}-{stage}-r1"
    recorded_at = now_iso()
    stopped_at = "planning"
    wall = None
    tokens = None
    plan = None
    problem = ""
    try:
        ticket = client.create_planning_job(
            task.task_id,
            CreatePlanningJobRequest(client_request_id="plan",
                                      expected_revision_id=task.current_revision_id,
                                      model_key=MODEL_KEY, preauth_id=plan_grant,
                                      proposal_recovery="one_correction"))
        job = client.get_planning_job(ticket.job_id)
        for _ in range(5):
            if job.status in {"proposed", "needs_context", "canceled", "unknown"}:
                break
            job = client.advance_planning_job(job.job_id)
        if job.status != "proposed":
            stopped_at = "planning"
            problem = f"规划没有产出计划：{job.status} {job.detail}"
        else:
            plan = client.get_task_plan(job.plan_id)
            stopped_at = "execution"
            run = client.queue_task_run(task.task_id, CreateRunRequest(
                client_request_id="run", revision_id=task.current_revision_id,
                plan_id=plan.plan_id))
            started = time.monotonic()
            run = client.execute_task_run(run.run_id, ExecuteRunRequest(
                preauth_id=side_grant, execution_mode="serial"))
            wall = time.monotonic() - started
            stopped_at = "completed" if str(run.status.value) == "ended" else "error"
            if stopped_at == "error":
                problem = f"运行没有正常结束：{run.status.value}"
    except Exception as exc:  # noqa: BLE001 - 跑挂了也要留下记录（缺测记未知）
        stopped_at = "error"
        problem = f"{type(exc).__name__}: {exc}"
        print(json.dumps({"case_id": case_id, "arm": arm, "stage": stage,
                          "error": problem}, ensure_ascii=False), file=sys.stderr)
    finally:
        from apcore import models as _models

        _models.ChatOpenAI = original_ctor

    tokens = snapshot_tokens(store, task.task_id) if wall is not None else None

    # ---- 判据（独立实现，只读产品记录与产物） -----------------------------
    state = checker.ProductState(store)
    started = time.monotonic()
    judged = checker.check_case(case, workspace, state=state, peer_workspace=None,
                                arm=arm, stage=stage, task_id=task.task_id)
    burden_seconds = round(time.monotonic() - started, 3)

    criteria = []
    not_applicable = []
    for item in judged["criteria"]:
        if arm == "control" and item.get("kind") in CANDIDATE_SIDE_KINDS:
            not_applicable.append({"id": item["id"], "kind": item.get("kind"),
                                   "reason": "对照侧按案例设计没有登记该候选记录，"
                                             "该判据在本侧不适用（既不记通过，也不记缺测）"})
            continue
        criteria.append({"id": item["id"], "status": item["status"],
                         "reason": item.get("reason", "")})
    quality = worse(*[item["status"] for item in criteria]) if criteria else "unknown"

    # ---- 知识观察（从产品记录读，不采信模型自述） --------------------------
    seed = case["knowledge_seed"][arm]
    candidate = ledger.current(seed["candidate_id"])
    adopted = False
    if candidate is not None:
        adopted, _why = state.adoption(task.task_id, candidate)
    else:
        # 对照侧产品知识层里没有候选记录 → 无从采用（观察到的事实，不是猜测）。
        adopted = False
    if candidate is None:
        source_ref = seed["candidate_source_ref"]
        candidate_scope = seed["candidate_scope"]
        candidate_version = seed["candidate_version"]
        validation_state = seed["candidate_validation_state"]
        revocation_observed = False
        prior_readable = None
        publication_ref = seed.get("publication_validation_ref", "")
        rejected_attempts = seed.get("publication_rejected_attempts")
    else:
        source_ref = candidate.source.ref
        candidate_scope = candidate.scope
        candidate_version = f"v{candidate.version}"
        validation_state = "revoked" if candidate.state == "withdrawn" else candidate.state
        revocation_observed = bool(registry.is_revoked(candidate.candidate_id))
        publications = registry.publications_for(candidate.candidate_id)
        publication_ref = publications[-1].validation_run_id if publications else ""
        rejected_attempts = publications[-1].rejected_attempts if publications else None
        expected_refs = [item for item in history_refs_of(case)
                         if item != seed["candidate_source_ref"]]
        if expected_refs:
            present = {item.run_id for item in registry.adoptions(candidate.candidate_id)}
            prior_readable = all(item in present for item in expected_refs)
        else:
            prior_readable = None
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
        "protocol": sha_bytes(PROTOCOL_PATH.read_bytes()),
        "config": sha_bytes(json.dumps(profile, ensure_ascii=False, sort_keys=True).encode("utf-8")),
        "materials": sha_bytes(json.dumps(materials, ensure_ascii=False, sort_keys=True).encode("utf-8")),
    }
    record = {
        "case_id": case_id,
        "arm": arm,
        "stage": stage,
        "repeat": 1,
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
                         "note": "测量方为授权执行 Agent（非自然人）；本数字是核对已交付产物"
                                 "的耗时，不解读为人的注意力成本变化；"
                                 "只有两侧都交付的样本才参与比较"},
        "knowledge": {
            "candidate_id": seed["candidate_id"],
            "candidate_source_ref": source_ref,
            "candidate_scope": candidate_scope,
            "candidate_version": candidate_version,
            "candidate_validation_state": validation_state,
            "experience_adopted": adopted,
            "task_within_candidate_scope": within_scope,
            "revocation_observed": revocation_observed,
            "prior_reference_readable": prior_readable,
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
        # 台架自己的记录（不进入冻结记录的形状）：本次运行的事实与口径。
        "stage_facts": {
            "task_id": task.task_id,
            "task_scope": scope,
            "plan_id": plan.plan_id if plan is not None else "",
            "knowledge_seeded_here": bool(seeded.get("seeded")),
            "revoked_here": bool(revoked_now),
            "delivered": delivered,
            "problem": problem,
            "not_applicable_criteria": not_applicable,
            # 本次运行由哪个服务商账号付账：只记变量名，凭据不落盘。
            "account_env": account_env,
            "approval": {"approver": approver, "basis": basis,
                         "approved_at": approval.approved_at.isoformat()},
        },
    }
    write_json(out_dir / f"{case_id}-{arm}-{stage}.json", record)
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description="M4 正式批次：一次案例运行（一侧 × 一个阶段）")
    parser.add_argument("--case", required=True)
    parser.add_argument("--arm", required=True, choices=("reuse", "control"))
    parser.add_argument("--stage", required=True, choices=("before_revoke", "after_revoke"))
    parser.add_argument("--run-home", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--approver", required=True, help="人批准留档：批准人")
    parser.add_argument("--approval-basis", required=True, help="人批准留档：依据")
    parser.add_argument("--approval-at", default="", help="人批准留档：批准时间（ISO8601）")
    parser.add_argument("--account-env", default="MINIMAX_API_KEY",
                        help="服务商账号的环境变量名（凭据只从环境变量取，不落盘）")
    parser.add_argument("--preflight", action="store_true",
                        help="开跑前先探一次服务商：额度用尽就当场停下")
    args = parser.parse_args()

    if args.preflight:
        probe = preflight(args.account_env)
        print(json.dumps(probe, ensure_ascii=False))
        if not probe["ok"]:
            return 2

    record = run_case(args.case, args.arm, args.stage, Path(args.run_home), Path(args.out),
                      approver=args.approver, basis=args.approval_basis,
                      approval_at=args.approval_at or None,
                      account_env=args.account_env)
    print(json.dumps({"case_id": record["case_id"], "arm": record["arm"],
                      "stage": record["stage"], "stopped_at": record["stopped_at"],
                      "quality": record["outcome"]["quality"],
                      "total_tokens": record["metrics"]["total_tokens"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
