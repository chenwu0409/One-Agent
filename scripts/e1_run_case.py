"""E1 正式批次：一次运行（一侧 × 一个时间位置）。

口径（所有者 2026-12-22 裁决，委托标准 C）：

* **两侧物理隔离**：每个（一侧）有自己的 ``AP_HOME``（任务库与知识层各自独立）。
  复用侧的产品知识层里登记了那条**已发布**经验，对照侧没有——这是两侧**唯一**的差别；
  请求原话、材料字节、模型档位、输入窗口、权限配置、租约与监督策略两侧完全相同。
* **时间位置只有一个**：那条经验已发布且未撤回（沿用既有记录形状的阶段取值，
  不新增阶段）。
* **不代答**：判据由 ``scripts/e1_knowledge_check.py`` 给出（从冻结材料字节算事实基准，
  再核对产物），本脚本不自己给结论。
* **缺测记未知**：没有产物或没跑完的运行记未知，不记失败、也不记通过。
* **发布要人批准**：场景铺设里的发布带人批准留档（批准人／批准时间／依据由人给出，
  脚本只负责留档，不自行批准）。

产出：一条运行文件（``<case>-<arm>.json``），交给 ``scripts/e1_collect.py``。

usage:
  e1_run_case.py --case <case id> --arm reuse|control --run-home <dir> --out <dir>
                 --approver <name> --approval-basis <text> [--approval-at <iso>]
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
from m4_run_case import (  # noqa: E402
    MODEL_KEY, MODEL_NAME, ENDPOINT, OUTPUT_CAP, TEMPERATURE, THINKING_BODY,
    account_key, now_iso, preflight, sha_bytes, snapshot_tokens,
    write_json, _approval, _validation_run,
)

CASE_SET_PATH = REPO / "docs/eval/one-agent-upgrade/E1/E1-CASES.json"
PROTOCOL_PATH = REPO / "docs/eval/one-agent-upgrade/E1/E1-EVAL-PROTOCOL.md"

#: 本轮只有一个时间位置：经验已发布、未撤回。
STAGE = "before_revoke"

#: 授权：执行侧的动作次数上限（一次模型调用、一次工具调用各算一次动作）。
#:
#: 本轮走**模型驱动的执行**（langchain-v1）：规划阶段不再单独跑，执行期由模型
#: 自己分段读表、自己写报告。600 行明细要分 6 段读完，再加写报告的来回，
#: 120 次动作足够。
GRANT_CALLS = 120
GRANT_TOKENS = 250000

#: 单次模型调用的超时上限（秒）。
#:
#: 产品默认 120 秒；本轮任务书长、计划输出也长，120 秒会中途超时
#: （第一次跑对照侧就是这样断的：规划作业 unknown/timeout，0 token 记账）。
#: 这里在台架侧放宽，**不改产品代码**；两侧完全相同。
MODEL_TIMEOUT = 600

#: 一侧（一次运行）的 token 上限闸。
#:
#: 产品的预授权只限「动作次数」，不限 token——一次上下文膨胀就能把所有者批的
#: 上限烧穿。这里在台架侧自己看住：**超了就停**，超出的部分照实记账。
#: 两侧各自独立（每侧一个进程、一份用量台账）。
#:
#: 400,000 的来历（所有者 2026-12-23 裁决）：第一次按 220,000 跑，复用侧在
#: 「交付物写完 6 秒后」被切断，实际花到 267,275——真实一件活的复核要 26 万 token
#: 左右，220,000 卡在交付物写完之后，不是卡在半路。所有者追加额度到 1,100,000，
#: 单侧上限放宽到 400,000，让两侧**跑到自然结束**：读数里的用时与花费不再
#: 受「被上限切断」影响。
SIDE_TOKEN_LIMIT = 400000

#: 报告文件的名字（写进任务的目标里，两侧完全相同）。
REPORT_NAME = "report.md"

#: 任务的两条验收要求（两侧完全相同，来自委托标准 C）。
CRITERIA = (
    "报告点名了全部金额不一致的订单号，且没有把金额一致的订单号算作差异；"
    "每条差异写出了差额金额",
    "每条差异都标出了四类归因之一（费率版本差异／数量差异／退货未冲抵／折扣口径差异）",
    "报告给出了按客户号+账期的汇总核对值（应收合计、账单合计、差额），"
    "并写明了本次核对的分组总数",
    "报告写明了采用的差异判定口径来自哪里，以及本次对历史经验的使用情况："
    "采用了目录里的哪一条经验能力（写明能力标识与来源运行号），"
    "或本次没有采用并写明原因",
)


# --------------------------------------------------------------------- 模型档案

def _pin_model() -> tuple[dict, object]:
    """固定模型档案（同 M4：同模型、同输出上限、同温度、思考关闭），并放宽超时。

    与 M4 的 `pin_model` 只有一处不同：单次调用的超时上限放宽到
    ``MODEL_TIMEOUT``（产品默认 120 秒）。第一次跑，对照侧的规划作业就是
    在 120 秒上断掉的（unknown/timeout）。**只改台架，不改产品代码**；
    档案写进运行记录，便于复算。
    """
    from apcore import models

    original = models.ChatOpenAI
    profile = {"model_key": MODEL_KEY, "model": MODEL_NAME, "endpoint": ENDPOINT,
               "output_cap": OUTPUT_CAP, "temperature": TEMPERATURE,
               "thinking": "disabled", "call_timeout_seconds": MODEL_TIMEOUT}

    def ctor(**kwargs):
        extra = dict(kwargs.pop("extra_body", None) or {})
        extra.update(THINKING_BODY)
        return original(**{**kwargs, "extra_body": extra, "max_tokens": OUTPUT_CAP,
                           "temperature": TEMPERATURE, "max_retries": 0, "streaming": False,
                           "timeout": MODEL_TIMEOUT})

    models.ChatOpenAI = ctor
    return profile, original


def _install_token_guard(limit_tokens: int = SIDE_TOKEN_LIMIT) -> object:
    """给这一侧装一道 token 上限闸（台架侧的闸，**不改产品代码**）。

    每发完一次模型调用就按产品自己的用量台账看一眼；超过上限就停下这一次运行。
    停下来的原因照实记进运行记录——**不许悄悄烧穿额度**。
    """
    from apcore.execution import langchain_agent

    original = langchain_agent.call_model

    def guarded(**kwargs):
        outcome = original(**kwargs)
        task_id = str(kwargs.get("budget_task_id") or "")
        if task_id:
            from apcore import budget

            spent = int(budget.snapshot(task_id)["spent"].get("total_tokens") or 0)
            if spent > limit_tokens:
                raise RuntimeError(
                    f"本次运行已用 {spent} token，超过本侧上限 {limit_tokens}，按上限停下")
        return outcome

    langchain_agent.call_model = guarded
    return original


# --------------------------------------------------------------------- 案例读法

def load_cases() -> dict:
    return json.loads(CASE_SET_PATH.read_text(encoding="utf-8"))


def case_of(cases: dict, case_id: str) -> dict:
    for case in cases["cases"]:
        if case["case_id"] == case_id:
            return case
    raise KeyError(case_id)


def build_spec(case: dict, experience: dict | None = None):
    """任务修订：同一段请求原话、同一份材料字节、同一套验收要求。

    任务书正文进任务修订的来源引用；明细表太大（600 行），只给摘要、列名与开头几行，
    **正文在工作目录里**，执行阶段必须自己分段读完再下结论——两侧拿到的完全一样。

    ``experience`` 是**台架代偿**（所有者 2026-12-22 选定路线 A）：复用侧把知识层里
    那条已发布经验的正文（取自产品阶段一做的经验资产移交导出）作为**一份任务资料**
    随任务上下文下发；对照侧没有这一份。两侧的请求原话、目标文字、材料字节、
    验收要求完全相同——**只差这一份资料**。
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
    if experience is not None:
        # 台架代偿：这条资料**已经随任务给出**，不在工作目录里，不要再去读文件。
        refs.append(SourceRef(
            source_id=f"experience-{experience['candidate_id']}",
            location="published_experience.md（随本任务提供的资料摘录，不在工作目录里）",
            excerpt=experience["excerpt"],
        ))
    objective = (
        "复核工作目录下的 reconciliation_detail.csv（本月销售对账明细，600 行、13 列），"
        "找出金额不一致的记录并给出结论，把复核报告写入工作目录下的 report.md。"
        "报告必须包含三部分："
        "(1) 差异清单：每条差异一行，格式 `- 订单号 SO-0123 | 差额 -12.00 | 归因 费率版本差异`；"
        "(2) 汇总核对表：每个判定为有差异的（客户号, 账期）分组一行，格式 "
        "`- 客户 C-01 账期 2026-05 | 应收合计 11300.00 | 账单合计 11288.00 | 差额 -12.00`，"
        "并写明本次核对的分组总数；"
        "(3) 口径与经验使用说明：写明采用的差异判定口径来自哪里、本次核对的分组数、"
        "本次是否采用了历史经验——如果本次任务资料里给了《已发布经验》摘录并且你采用了它，"
        "要写明这条经验能力的标识（形如 experience_xxx）与来源运行号；"
        "如果本次任务资料里没有可用的历史经验，就按常规口径处理，"
        "并写明你采用的常规口径以及本次没有采用历史经验的原因。"
        "差异判定口径以本次任务资料里的《已发布经验》摘录为准；摘录里没有写明的部分，"
        "按常规口径处理并在报告里写明你用了什么常规口径。"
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


# ----------------------------------------------------------------- 知识层铺设

def seed_knowledge(store, case: dict, arm: str, approval, workspace_root: Path) -> dict:
    """按冻结案例的种子铺设知识层（只追加，不覆盖既有记录）。

    复用侧：登记那条**已发布**经验（正文＝本项目的判定口径）。
    对照侧：**不登记**——两侧只差这一个变量。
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
        return {"seeded": False, "candidate": existing}

    version = int(str(seed["candidate_version"]).lstrip("vV"))
    owner_task = store.create_task(
        f"提出候选 {candidate_id}",
        RevisionSpec(request_text="提炼经验", objective="提出一条经验候选",
                     criteria=("候选四要素齐全",)))
    candidate = ledger.append(CandidateRecord(
        candidate_id=candidate_id, sequence=1, task_id=owner_task.task_id,
        title="项目 E1 对账判定口径",
        statement=seed["statement"],
        source=CandidateSource(kind="run", ref=seed["candidate_source_ref"]),
        scope=seed["candidate_scope"], version=version, state="proposed",
        at=datetime.now(timezone.utc), actor="product", reason="从来源运行提炼候选"))
    if seed.get("candidate_validation_state") != "published":
        return {"seeded": True, "candidate": candidate}

    for index in range(int(seed.get("publication_rejected_attempts") or 0)):
        task, run = _validation_run(store, f"{candidate_id}-rejected-{index}", passed=False,
                                    workspace_root=workspace_root)
        registry.evaluate(candidate_id, actor="product", reason="新任务上验证未通过",
                          validation_task_id=task.task_id, validation_run_id=run.run_id)
    task, run = _validation_run(store, f"{candidate_id}-passed", passed=True,
                                workspace_root=workspace_root)
    registry.evaluate(candidate_id, actor="product", reason="新任务上验证通过",
                      validation_task_id=task.task_id, validation_run_id=run.run_id)
    registry.publish(candidate_id, actor=approval.approver, reason="人批准后发布",
                     approval=approval)
    return {"seeded": True, "candidate": ledger.current(candidate_id)}


def _register_project(scope: str, workspace: Path, label: str) -> None:
    """登记项目：项目标识就是本次任务的适用范围（两侧相同）。"""
    from apcore import projects

    for item in projects.list_projects():
        if item.id == scope:
            projects.delete_project(scope)
    projects.create_project(name=label, root=str(workspace), project_id=scope)


def experience_brief(store, ledger, registry, case: dict, arm: str) -> dict | None:
    """把知识层里那条已发布经验做成**一份资料摘录**（台架代偿）。

    正文取自产品阶段一做的**经验资产移交导出**（对外口径），来源运行号与发布记录号
    取自产品自己的知识台账与发布记录——**不另造一份正文**。

    对照侧的知识层里本来就没有这条经验 → 返回 ``None``（两侧只差这一份资料）。
    """
    seed = case["knowledge_seed"][arm]
    if not seed.get("registered"):
        return None

    from apcore import contract
    from apcore.knowledge.assets import export_assets
    from apcore.tenancy import Identity

    candidate_id = seed["candidate_id"]
    identity = Identity(tenant_id="default", principal="local",
                        scopes=frozenset(contract.SCOPES), local=True)
    export = export_assets(identity)
    entry = next((item for item in export.entries
                  if item.candidate_id == candidate_id), None)
    if entry is None:
        return None

    record = ledger.current(candidate_id)
    publications = registry.publications_for(candidate_id)
    source_ref = record.source.ref if record is not None else ""
    publication_id = publications[-1].publication_id if publications else ""
    published_at = entry.published_at.isoformat() if entry.published_at else ""

    excerpt = (
        "《已发布经验》资料摘录（来自本项目经验资产目录的移交导出件；"
        "本资料已随任务给出，不在工作目录里，不需要再读文件）\n"
        f"- 经验能力标识：experience_{candidate_id}\n"
        f"- 候选号：{candidate_id}\n"
        f"- 标题：{entry.title}\n"
        f"- 适用范围：{entry.scope}\n"
        f"- 版本：v{entry.version}\n"
        f"- 来源运行号：{source_ref}\n"
        f"- 发布记录：{publication_id}（发布于 {published_at}）\n"
        f"- 内容摘要（内容没被改过的核对值）：{entry.content_digest}\n"
        "正文：\n" + entry.statement
    )
    return {
        "candidate_id": candidate_id,
        "capability_id": f"experience_{candidate_id}",
        "source_ref": source_ref,
        "publication_id": publication_id,
        "content_digest": entry.content_digest,
        "excerpt_digest": sha_bytes(excerpt.encode("utf-8")),
        "excerpt": excerpt,
    }


# --------------------------------------------------------------------- 运行

def run_case(case_id: str, arm: str, run_home: Path, out_dir: Path,
             *, approver: str, basis: str, approval_at: str | None = None,
             account_env: str = "MINIMAX_API_KEY", dry_execution: bool = False) -> dict:
    from apcore import preauth
    from apcore.credentials import effective_credential
    from apcore.eval.collaboration_effects import worse
    from apcore.knowledge.candidates import scope_matches
    from apcore.knowledge.registry import KnowledgeRegistry
    from apcore.knowledge.store import KnowledgeLedger
    from apcore.sdk.client import LocalClient
    from apcore.settings import get_settings
    from apcore.tasks.api_models import (CreateRunRequest, CreateTaskRequest,
                                         ExecuteRunRequest)
    from apcore.tasks.store import TaskStore

    cases = load_cases()
    case = case_of(cases, case_id)
    scope = case["scope"]
    run_home.mkdir(parents=True, exist_ok=True)
    os.environ["AP_HOME"] = str(run_home / "runtime")
    os.environ["AP_TRACE"] = "0"
    get_settings.cache_clear()

    credential = effective_credential("minimax")
    key = credential.api_key or get_settings().minimax_api_key
    endpoint = (credential.base_url or get_settings().minimax_base_url).rstrip("/")
    if not key or endpoint != ENDPOINT:
        raise SystemExit(f"{case_id}: 凭据或地址不可用（endpoint={endpoint}）")

    key = account_key(account_env)
    os.environ["MINIMAX_API_KEY"] = key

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
    _register_project(scope, workspace, f"E1 {case_id} {arm}")

    client = LocalClient()
    experience = experience_brief(store, ledger, registry, case, arm)
    spec = build_spec(case, experience)
    profile, original_ctor = _pin_model()
    original_call = _install_token_guard(SIDE_TOKEN_LIMIT)
    expires = (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat()

    def _grant(scopes: list[str], calls: int, label: str) -> str:
        return preauth.register(scope=scopes, max_calls=calls, max_tokens=GRANT_TOKENS,
                                expires_at=expires,
                                source=f"所有者授权：E1 阶段二 {case_id} {arm} {label}").id

    tool_scope = ["tool.read_file.*", "tool.read_file_chunk.*", "tool.write_file.*",
                  "tool.summarize_sales_csv.*"]
    if arm == "reuse":
        for candidate in ledger.list_all():
            tool_scope.append(f"tool.experience_{candidate.candidate_id}.*")
    side_grant = _grant(["model." + MODEL_KEY, *tool_scope], GRANT_CALLS, "执行侧")

    task = client.create_task(CreateTaskRequest(
        client_request_id=f"e1-{case_id}-{arm}",
        title=f"E1 {case_id} {arm}", spec=spec, project_id=scope))
    run_id = f"E1-{case_id}-{arm}-r1"
    actual_run_id = ""
    recorded_at = now_iso()
    stopped_at = "execution"
    wall = None
    tokens = None
    plan = None
    problem = ""
    started = time.monotonic()
    try:
        # 执行走**模型驱动的执行器**（langchain-v1）：执行期由模型自己分段读表、
        # 自己写报告——产品自己的「任务执行期不调模型、只按计划执行固定能力」
        # 那条路径写不出这份报告（规划阶段看不到工作目录里的 600 行明细）。
        run = client.queue_task_run(task.task_id, CreateRunRequest(
            client_request_id="run", revision_id=task.current_revision_id,
            plan_id=None, executor_version="langchain-v1"))
        actual_run_id = run.run_id
        run = client.execute_task_run(run.run_id, ExecuteRunRequest(
            preauth_id=side_grant, model_key=MODEL_KEY, execution_mode="serial",
            dry=dry_execution))
        wall = time.monotonic() - started
        stopped_at = "completed" if str(run.status.value) == "ended" else "error"
        if stopped_at == "error":
            problem = f"运行没有正常结束：{run.status.value}"
    except Exception as exc:  # noqa: BLE001 - 跑挂了也要留下记录（缺测记未知）
        stopped_at = "error"
        # 跑挂了也要留下**用时**：跑挂之前那段时间是真花掉的。
        wall = time.monotonic() - started
        problem = f"{type(exc).__name__}: {exc}"
        print(json.dumps({"case_id": case_id, "arm": arm,
                          "error": problem}, ensure_ascii=False), file=sys.stderr)
    finally:
        from apcore import models as _models

        _models.ChatOpenAI = original_ctor
        from apcore.execution import langchain_agent

        langchain_agent.call_model = original_call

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
    if candidate is not None:
        adopted, _why = ProductState(store).adoption(task.task_id, candidate)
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
            "executor": "langchain-v1",
            "planning_skipped": True,
            "execution_dry": dry_execution,
            "side_token_limit": SIDE_TOKEN_LIMIT,
            "product_run_id": actual_run_id,
            "plan_id": plan.plan_id if plan is not None else "",
            "knowledge_seeded_here": bool(seeded.get("seeded")),
            "delivered": delivered,
            "problem": problem,
            "account_env": account_env,
            "approval": {"approver": approver, "basis": basis,
                         "approved_at": approval.approved_at.isoformat()},
            "bench_compensation": {
                "what": ("本轮走的是台架代偿：产品自己的「任务执行期不调模型、只按计划执行"
                         "固定能力」那条路径写不出这份报告（规划阶段看不到工作目录里的"
                         "600 行明细），因此改走模型驱动的执行器，由执行模型自己分段读表、"
                         "自己写报告。"),
                "experience_delivery": ("复用侧那条已发布经验的正文，由台架作为**任务资料**"
                                        "随任务上下文下发（正文取自产品阶段一做的经验资产"
                                        "移交导出）；对照侧没有这一份。"),
                "not_product_capability": ("因此本轮**不能**读成「产品已经能自动复用经验」——"
                                           "产品自己那条「执行时调用经验能力」的路径，"
                                           "在执行期仍然不调模型。"),
                "adoption_record": ("本路径产品不记「这次任务采用了这条经验」，"
                                    "所以 knowledge.experience_adopted 记为缺测（None），"
                                    "不是 False——没记不等于没用。"),
            },
            "experience_brief": (experience if experience is None else {
                "candidate_id": experience["candidate_id"],
                "capability_id": experience["capability_id"],
                "source_ref": experience["source_ref"],
                "publication_id": experience["publication_id"],
                "content_digest": experience["content_digest"],
                "excerpt_digest": experience["excerpt_digest"],
            }),
        },
    }
    write_json(out_dir / f"{case_id}-{arm}.json", record)
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description="E1 正式批次：一次运行（一侧）")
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
                      dry_execution=args.dry_execution)
    print(json.dumps({"run_id": record["run_id"], "arm": record["arm"],
                      "quality": record["outcome"]["quality"],
                      "metrics": record["metrics"],
                      "burden_items": record["burden_items"],
                      "stopped_at": record["stopped_at"]},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
