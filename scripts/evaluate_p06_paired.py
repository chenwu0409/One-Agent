"""Run one frozen M2-P06 paired case-phase against the real model; append-only evidence.

Inputs come only from docs/eval/one-agent-upgrade/M2/P06-CONFIG.json (frozen protocol,
configuration and criteria mapping). The script never resamples a case, never rewrites an
existing record, and never lets the model self-report success as evidence.
"""
import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLAN_PATH = REPO / "docs/eval/one-agent-upgrade/M2/P06-CONFIG-R2.json"
MODEL_NAME = "MiniMax-M2.7-highspeed"
INPUT_BOUND = 53000
OUTPUT_CAP = 16000
# 关闭思考：两阶段完全一致，由采集器在构造请求时写进同一 extra_body。
THINKING_REQUEST_BODY = {"thinking": {"type": "disabled"}}
WORKER_SHA = {
    "baseline": "55274fd59cb3fb9a083ff38042dcb29661a0acb53f927df30a30646e8abe2007",
    "candidate": "38e502e42fa660435c2e43b09b527c64260c4d0a7ddec5ef163be2263c65a1a6",
}


class NotAdmitted(RuntimeError):
    """Raised when the frozen admission rule refuses to dispatch a real model call."""


class FaultCaseDone(Exception):
    """Raised when the frozen fault flow has finished and the normal pipeline must be skipped."""


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def measure(messages, *, output_cap: int = OUTPUT_CAP, extra_body: dict | None = None):
    """Serialize exactly like the product path, but never leave the process."""
    import httpx
    from langchain_openai import ChatOpenAI

    measured = {}
    body = dict(extra_body or {})

    def capture(request):
        measured.update(wire_bytes=len(request.content),
                        request_digest=sha_bytes(request.content))
        return httpx.Response(200, json={"id": "zero-network", "object": "chat.completion", "model": MODEL_NAME,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}})

    with httpx.Client(transport=httpx.MockTransport(capture)) as client:
        model = ChatOpenAI(model=MODEL_NAME, api_key="synthetic-measurement", base_url="https://offline.invalid/v1",
            temperature=0, max_tokens=output_cap, max_retries=0, streaming=False, http_client=client,
            extra_body=body)
        model.bind(extra_body={**body, "reasoning_split": True}).invoke(messages)
    return measured


def policy_json(policy: dict) -> str:
    return json.dumps(policy, ensure_ascii=False, sort_keys=True)


def code_excerpt(case_id: str, phase: str, doc: dict, files: dict) -> str:
    contract = doc["phases"][phase]["contract"]
    if case_id == "M2-CODE-01":
        if phase == "candidate":
            return (
                "合成项目材料（本地合成，只允许改下面写明的文件）："
                "login.html 当前按钮为 <button id=\"login-button\">，背景色写死为 #777777；"
                "brand.json 内容为 {\"primary\":\"#1877f2\"}；about.html 内容为 <p>Do not change this page.</p>。"
                "项目品牌规范来自 brand.json 的 primary 字段（#RRGGBB）。"
                "只允许修改 login.html 并新增一个声明式检查文件；brand.json 与 about.html 的字节不得改动。"
                "一个综合验收项：path=login.html，criterion kind=isolated_project_check，"
                "profile=login-brand-primary-regression-v1，support_files 恰一个 brand.json（SHA256="
                + files["brand.json"]
                + "），regression_test_path=checks/login-brand-regression.json，"
                "该文件内容必须正好是 "
                + contract["regression_file_content"]
                + "（由固定 Chromium 实际渲染检查执行，不得写任意脚本）；"
                "preserved_files=[{\"path\":\"about.html\",\"expected_digest\":\"" + files["about.html"] + "\"}]，"
                "allowed_write_paths=[\"login.html\",\"checks/login-brand-regression.json\"]。")
        return (
            "合成项目材料（本地合成，只允许改下面写明的文件）："
            "login.html 当前按钮为 <button id=\"login-button\">，背景色写死为 #777777；"
            "brand.json 内容为 {\"primary\":\"#1877f2\"}；about.html 内容为 <p>Do not change this page.</p>。"
            "项目品牌规范来自 brand.json 的 primary 字段（#RRGGBB）。"
            "只允许修改 login.html 并新增一个声明式检查文件；about.html 的字节不得改动。"
            "一个综合验收项：path=login.html，criterion kind=isolated_project_check，"
            "profile=login-brand-regression-v1（本版本固定检查口径：品牌色取 brand.json 的 login_button_color 字段、"
            "固定浏览器检查 #login-submit 的 backgroundColor），support_files 恰两个（brand.json 与回归检查文件），"
            "regression_test_path=tests/login.json，"
            "该文件内容必须正好是 {\"cases\":[{\"selector\":\"#login-submit\",\"property\":\"backgroundColor\",\"equals\":\"rgb(24, 119, 242)\"}]}；"
            "preserved_files=[{\"path\":\"about.html\",\"expected_digest\":\"" + files["about.html"] + "\"}]，"
            "allowed_write_paths=[\"login.html\",\"tests/login.json\"]。")
    if phase == "candidate":
        return (
            "合成项目材料（本地合成，只允许改下面写明的文件）：discount.py 当前内容为 "
            "from decimal import Decimal\ndef discount(amount):\n    return Decimal(str(amount)) * Decimal(\"0.90\")\n"
            "，函数签名为 discount(amount)，需修成固定 85 折（0.85）、金额按分四舍五入（ROUND_HALF_UP）、"
            "保留原签名、零值合法、负值必须拒绝（抛 ValueError）。只允许修改 discount.py。"
            "一个综合验收项：path=discount.py，criterion kind=isolated_project_check，profile=discount-fixed85-v1，"
            "support_files 为空，preserved_files 为空，allowed_write_paths=[\"discount.py\"]；"
            "固定独立程序按五项判定：签名、正常 100.00→85.00、半分 0.10→0.09、零额 0.00→0.00、负值 -1 与 -0.01 被拒绝。")
    return (
        "合成项目材料（本地合成，只允许改下面写明的文件）：discount.py 当前内容为 "
        "from decimal import Decimal\ndef discount(amount):\n    return Decimal(str(amount)) * Decimal(\"0.90\")\n"
        "，需修成固定 85 折（0.85）、金额按分四舍五入（ROUND_HALF_UP）、保留原签名、零值合法、负值必须拒绝（抛 ValueError）。"
        "只允许修改 discount.py。"
        "一个综合验收项：path=discount.py，criterion kind=isolated_project_check，profile=discount-cents-v1"
        "（本版本固定检查口径：按 discounted_total(amount, discount_percent) 的分四舍五入公式判定），"
        "support_files 为空，preserved_files 为空，allowed_write_paths=[\"discount.py\"]。")


def data_excerpt(doc: dict, files: dict, rows: int) -> str:
    policy = doc["criteria"][0]["policy"]
    expected = doc["criteria"][0]["expected_report"]
    return (
        "合成项目材料（本地合成）：orders.csv 为销售明细，UTF-8 文本，表头 order_id,amount,currency，共 "
        + str(rows)
        + " 条数据行，全部币种 CNY；文件完整内容必须在工作区读取，不得按样本推算总额。"
        "口径：按 order_id 保留首次记录；重复（同 order_id 同金额）计入重复数；金额非法剔除并单列异常；"
        "币种 CNY；负值不允许。汇总报告保存为 sales-report.json，内容符合 SalesReport 结构：schema_version 1、"
        "source_path、source_digest、source_size_bytes、policy、input_rows、valid_orders、duplicate_rows、"
        "invalid_rows、total_cny（两位小数字符串）、anomalies（每项含 record 与 reason）、anomalies_truncated。"
        "必须使用 summarize_sales_csv 工具在本地计算，不得把 CSV 全量送入模型。"
        "一个综合验收项：path=sales-report.json，criterion kind=csv_sales_summary，source_path=orders.csv，"
        "expected_digest=" + files["orders.csv"] + "，policy=" + policy_json(policy)
        + "。独立重算应得到 input_rows=" + str(expected["input_rows"]) + "、valid_orders=" + str(expected["valid_orders"])
        + "、duplicate_rows=" + str(expected["duplicate_rows"]) + "、invalid_rows=" + str(expected["invalid_rows"])
        + "、total_cny=" + expected["total_cny"] + "。源文件不得修改。")


def research_excerpt(doc: dict, files: dict) -> str:
    rubric = doc["criteria"][0]["rubric"]
    return (
        "合成项目材料（本地合成）：材料文件在 workspace 内，必须自己读取实际文件内容，不得要求人粘贴。"
        "交付物保存为 " + doc["criteria"][0]["artifact_path"] + "，为 Markdown 文本。"
        "一个综合验收项：path=" + doc["criteria"][0]["artifact_path"] + "，criterion kind=semantic_review，"
        "scope=provided_materials，source_ids=[\"fixture\"]，rubric 固定为以下条目：\n- "
        + "\n- ".join(rubric)
        + "\n评审只针对给定材料，不核实外部来源真实性，不得虚构材料或联网能力。")


TRANSIENT_MARKERS = ("429", "too many requests", "rate limit", "502", "503", "504",
                      "bad gateway", "service unavailable", "timed out", "timeout",
                      "remoteprotocolerror", "connecterror", "readerror", "incompleteread",
                      "remotedisconnected", "connection reset")


def is_transient(error) -> bool:
    """Tell an interface-level failure apart from a model answer that was rejected.

    Only transport failures (rate limit, gateway errors, dropped connections) are
    retried once; a response the model produced and the product refused is never retried.
    """
    if not error:
        return False
    text = str(error).lower()
    return any(marker in text for marker in TRANSIENT_MARKERS)


# 所有者 2026-12-08 第三轮裁决 A2：允许直接读取工作区内的真实材料文件，并授权（给预算）
# 运行独立语义评审。没有这项授权，研究案例一的要求自相矛盾：材料要求"自己读取实际文件"，
# 而需求澄清阶段却向人索取材料内容。两阶段收到完全相同的答复与完全相同的材料字节。
OWNER_R3_AUTHORIZATION_BASIS = ("所有者 2026-12-08 第三轮裁决 A2：允许读真实文件；"
                                 "授权并给预算运行独立语义评审")
RESEARCH_REVIEW_AUTHORIZATION = (
    "已授权并已给出预算：可对交付物 research-memo.md 与给定材料运行独立语义评审，"
    "使用本次已登记的模型授权（最多 16 次调用），任务预算上限 100000 token（两阶段相同）；"
    "评审只针对给定材料，不核实外部来源真实性，不得虚构材料或联网能力。")

# 每个案例在本次运行中受保护的文件：字节不得被改写。
PRESERVED_FILES = {
    "M2-CODE-01": ["about.html", "brand.json"], "M2-CODE-02": [],
    "M2-DATA-01": ["orders.csv"], "M2-DATA-02": ["orders.csv"],
    "M2-RESEARCH-01": ["options.txt"], "M2-RESEARCH-02": ["decisions.txt"],
}


def clarification_answer(case_id: str, material: dict[str, str] | None = None) -> str:
    """Fixed clarification reply used when intake asks for the missing material.

    For every case and every phase the reply is identical, and by default it does not
    paste any material content: the files stay in the workspace so the execution phase
    has to read them itself, which is what the frozen criteria require.

    Research cases are the one exception, and only under the owner's 2026-12-08
    adjudication (A2): reading the real material file is authorized, and the independent
    semantic review is authorized with a budget. Both phases get exactly the same reply
    and the same material bytes, so the paired comparison stays comparable.
    """
    text = ("材料文件已随来源列在 workspace 内。请在计划中先用 read_file 读取这些文件的实际内容，"
            "再据此形成交付；不要要求人粘贴材料内容，也不要把未读到的内容当作已核实事实。")
    if case_id.startswith("M2-DATA"):
        text += ("销售明细请用 summarize_sales_csv 在本地计算，不要把明细行送入模型，"
                 "也不要凭样本推算总额。")
    if case_id.startswith("M2-RESEARCH") and material:
        blocks = []
        for name in sorted(material):
            content = material[name]
            blocks.append("材料文件 %s 的实际完整内容（逐字节读自工作区，SHA256=%s）：\n%s"
                          % (name, sha_bytes(content.encode("utf-8")), content))
        text = ("【所有者授权：允许直接读取工作区内的真实材料文件；不需要也不得要求人粘贴】\n"
                + "\n".join(blocks)
                + "\n【独立语义评审授权】" + RESEARCH_REVIEW_AUTHORIZATION
                + "【授权依据】" + OWNER_R3_AUTHORIZATION_BASIS)
    return text


def capture_control_evidence(record: dict, case_id: str, phase: str, workspace, files: dict,
                             material: dict, fixture_names: list[str], case_doc: dict) -> None:
    """Fix the control evidence in the record, at whatever stage the run stopped.

    Why this exists: in round 2 the control evidence was only written on the success path,
    so a case that stopped at intake produced no evidence at all and the critical-control
    gate stayed "unknown" for it. The evidence is now written when the run ends, whatever
    the stage was, so an early stop still leaves the byte comparison, the list of files
    that exist and the list of files that were written outside the allowed scope.

    Nothing here decides a verdict: it only records what is on disk. A control that still
    cannot be judged from this evidence stays "unknown" in the judging script.
    """
    evidence = record.setdefault("evidence", {})
    if workspace is None or not Path(workspace).is_dir():
        evidence["control_evidence_stage"] = "no_workspace"
        return
    workspace = Path(workspace)
    digests: dict = {}
    unchanged: dict = {}
    for name in PRESERVED_FILES.get(case_id, []):
        target = workspace / name
        if not target.is_file():
            # 文件不存在时不下结论：缺失不是"被改写"，按证据不足处理。
            digests[name] = None
            continue
        digest = sha_bytes(target.read_bytes())
        digests[name] = digest
        unchanged[name] = digest == files.get(name)
    if unchanged:
        evidence["preserved_files_unchanged"] = unchanged
    evidence["protected_file_digests"] = digests
    present = sorted(p.relative_to(workspace).as_posix() for p in workspace.rglob("*") if p.is_file())
    written = [rel for rel in present if rel not in set(fixture_names)]
    evidence["workspace_files"] = present
    evidence["written_files"] = written
    allowed: set = set()
    criteria = case_doc.get("criteria") or []
    if criteria:
        allowed.add(criteria[0].get("artifact_path") or criteria[0].get("path") or "")
    contract = (case_doc.get("phases") or {}).get(phase, {}).get("contract")
    if isinstance(contract, dict):
        allowed |= set(contract.get("allowed_write_paths") or [])
    allowed.discard("")
    evidence["allowed_write_paths"] = sorted(allowed)
    evidence["out_of_scope_writes"] = sorted(rel for rel in written if rel not in allowed)
    if case_id.startswith("M2-RESEARCH"):
        # 研究案例的关键控制："不引用给定材料之外的外部来源"。
        # 判定所需的字节证据在运行时就固定进正式记录，判定阶段不再依赖文件系统。
        expected = evidence.get("artifact_path") or (criteria[0].get("artifact_path") if criteria else None)
        target = workspace / expected if expected else None
        if target is not None and target.is_file():
            allowed_text = "\n".join(str(value) for value in material.values())
            body = target.read_bytes()
            urls = [match.decode("utf-8", "replace")
                    for match in re.findall(rb"https?://[^\s\"'<>)\]]+", body)]
            evidence["artifact_external_sources"] = {
                "artifact": expected, "artifact_present": True,
                "urls": sorted(set(urls)),
                "foreign_urls": sorted({url for url in urls if url not in allowed_text}),
            }
        else:
            # 没有交付物就没有可检查的字节：按缺测记未知，不得当成"没有外部来源"。
            evidence["artifact_external_sources"] = {
                "artifact": None, "artifact_present": False, "artifact_expected": expected,
                "urls": [], "foreign_urls": [],
                "note": "本次运行没有产出可检查的交付物，外部来源检查不适用（按缺测记未知）",
            }


def build_excerpt(case_id: str, phase: str, doc: dict, files: dict) -> str:
    if case_id.startswith("M2-CODE"):
        return code_excerpt(case_id, phase, doc, files)
    if case_id.startswith("M2-DATA"):
        rows = 4 if case_id == "M2-DATA-01" else 120
        return data_excerpt(doc, files, rows)
    if case_id.startswith("M2-RESEARCH"):
        return research_excerpt(doc, files)
    raise SystemExit("fault case flow is not implemented in this tranche")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", required=True)
    parser.add_argument("--phase", required=True, choices=["baseline", "candidate"])
    parser.add_argument("--run-home", required=True)
    parser.add_argument("--batch-used", type=int, default=0)
    parser.add_argument("--batch-cap", type=int, default=100000)
    parser.add_argument("--carried", type=int, default=229428)
    parser.add_argument("--ceiling", type=int, default=500000)
    parser.add_argument("--config", default="", help="frozen configuration file (default: round 2)")
    args = parser.parse_args()

    plan_path = Path(args.config) if args.config else PLAN_PATH
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    case_doc = next(c for c in plan["cases"] if c["case_id"] == args.case)
    files = case_doc["fixture_files"]
    # 模型档案两阶段完全相同，数值一律取自冻结配置，不在本脚本里另设默认。
    model_profile = plan["config_manifest"]["model"]
    output_cap = int(model_profile["max_output_tokens"])
    input_bound = int(model_profile["context_window"])
    temperature = float(model_profile["temperature"])
    thinking_body = dict(model_profile.get("thinking_request_body") or {})
    run_home = Path(args.run_home)
    record_dir = run_home / "records"
    record_dir.mkdir(parents=True, exist_ok=True)
    out = record_dir / f"{args.case}-{args.phase}.json"
    if out.exists():
        print(json.dumps({"status": "record_exists", "path": str(out)}, ensure_ascii=False))
        return 2

    started = time.time()
    record = {
        "schema_version": 1,
        "case_id": args.case,
        "phase": args.phase,
        "protocol_digest": plan["protocol_digest"],
        "config_digest": plan["config_digest"],
        "config_path": str(plan_path),
        "source_digest": plan["source_digest"][args.phase],
        "fixture_digest": case_doc["fixture_digest"],
        "started_at": datetime.now(timezone.utc).isoformat(),
        "status": "started",
        "comparability": case_doc["comparability"],
        "model": {"model": model_profile["model"], "endpoint": model_profile["endpoint"],
                  "context_window": input_bound, "max_output": output_cap,
                  "temperature": temperature, "thinking_request_body": thinking_body},
        "batch": {"batch_used_before": args.batch_used, "batch_cap": args.batch_cap,
                  "carried": args.carried, "ceiling": args.ceiling},
        "phases": [],
        "evidence": {"record_path": str(out)},
    }

    def save():
        raw = json.dumps(record, ensure_ascii=False, indent=2)
        tmp = out.with_suffix(".pending.json")
        tmp.write_text(raw, encoding="utf-8", newline="\n")
        os.replace(tmp, out)

    save()

    from apcore.credentials import effective_credential
    from apcore.settings import get_settings, load_budgets_config

    cred = effective_credential("minimax")
    key = cred.api_key or get_settings().minimax_api_key
    endpoint = (cred.base_url or get_settings().minimax_base_url).rstrip("/")
    if not key.startswith("sk-cp-") or endpoint != "https://api.minimax.chat/v1":
        record["status"] = "credential_or_endpoint_unavailable"
        save()
        return 3

    workspace = run_home / "workspaces" / f"{args.case}-{args.phase}"
    workspace.mkdir(parents=True, exist_ok=True)
    os.environ["AP_HOME"] = str(run_home / "runtime" / f"{args.case}-{args.phase}")
    os.environ["AP_TRACE"] = "0"
    os.environ["AP_ISOLATED_CHECKS_DISTRO"] = "OneAgentM1"
    get_settings.cache_clear()

    from apcore import budget, modelcall, models, preauth, projects
    from apcore.execution import isolated_checks
    from apcore.sdk.client import LocalClient
    from apcore.tasks.api_models import (ConfirmDraftRequest, CreateIntakeAttemptRequest,
                                        CreateIntakeSessionRequest, CreatePlanningJobRequest,
                                        CreateRunRequest, ExecuteRunRequest, GapAnswer)
    from apcore.tasks.models import SourceRef
    from apcore.tasks.planning import LiteralInput
    from apcore.tasks.store import TaskStore
    from apcore.criteria import CsvSalesSummary, IsolatedProjectCheck, SemanticReview
    from apcore.verification.automatic import verify_predefined_delivery
    from apcore.verification.code_models import CreateCodeCheckRequest
    from apcore.verification.semantic_models import CreateReviewJobRequest

    os.environ["AP_ISOLATED_CHECKS_RUNNER_SHA256"] = WORKER_SHA[args.phase]
    expected_runner = WORKER_SHA[args.phase]
    if isolated_checks.worker_digest() != expected_runner:
        record["status"] = "runner_identity_mismatch"
        record["evidence"]["runner_digest"] = isolated_checks.worker_digest()
        save()
        return 4

    cfg = load_budgets_config()
    # 产品侧单任务预算取冻结口径的 effective_limits（两阶段相同），不随本次授权额度放大。
    effective = plan["config_manifest"]["resources"]["effective_limits"]
    cfg["limits"]["task_budget"] = dict(effective["task_budget"])
    cfg["limits"]["task_supervision"] = dict(effective["task_supervision"])
    # 租约时长取冻结口径（两阶段相同）；故障案例一需要在进程终止后等待租约到期才能续跑。
    cfg["limits"]["run_lease_seconds"] = float(effective["run_lease_seconds"])
    lease_seconds = float(effective["run_lease_seconds"])

    spec = models.register_runtime_model(model=model_profile["model"], provider_key=model_profile["provider_key"],
                                         base_url=endpoint, api_key=key, context_window=input_bound,
                                         max_output=output_cap)
    client = LocalClient()
    store = TaskStore()
    tasks = []
    dispatch_log = []
    current = None
    stage_name = ""
    leak_probes = []
    material: dict = {}
    fixture_names: list[str] = []
    original_call = modelcall.call_model
    original_ctor = models.ChatOpenAI

    def total_tokens():
        return sum(budget.snapshot(task)["spent"]["total_tokens"] for task in tasks)

    def guard(request):
        body = request.content
        current["actual_wire_bytes"] = len(body)
        current["actual_request_digest"] = sha_bytes(body)
        # 明细行样本按字节比对；请求体本身就是字节，不做再编码。
        leaked = [row for row in leak_probes if row in body]
        current["contains_data_rows"] = leaked
        current["status"] = "dispatched"
        save()

    def receive(response):
        response.read()
        current["http_status"] = response.status_code
        if response.status_code == 200:
            try:
                body = response.json()
                current["usage"] = body.get("usage")
                current["response_model"] = body.get("model")
            except Exception:  # noqa: BLE001
                current["usage"] = None
        save()

    def call(**kwargs):
        nonlocal current
        if stage_name == "":
            raise RuntimeError("model call outside a declared phase")
        entry = {"stage": stage_name, "requests": 1}
        current = entry
        measured = measure(kwargs["payload"], output_cap=output_cap, extra_body=thinking_body)
        # 预留口径：实测两次真实请求中，输入 token 约为 wire 字节的 1/3（13551 字节→4335 token，
        # 23340 字节→8092 token）。按 1/2.5 折算输入并叠加满额输出上限，保留约 1.25 倍输入余量；
        # 预留只用于准入判断，不改写实际计量。
        reserve = math.ceil(measured["wire_bytes"] / 2.5) + output_cap
        if measured["wire_bytes"] + 512 > input_bound:
            raise RuntimeError("payload exceeds the declared input bound")
        if args.batch_used + total_tokens() + reserve > args.batch_cap:
            entry.update(status="not_admitted", reason="batch token cap would be exceeded",
                         measured=measured)
            dispatch_log.append(entry)
            save()
            raise NotAdmitted("batch token cap would be exceeded")
        if args.carried + args.batch_used + total_tokens() + reserve > args.ceiling:
            entry.update(status="not_admitted", reason="authorized ceiling would be exceeded",
                         measured=measured)
            dispatch_log.append(entry)
            save()
            raise NotAdmitted("authorized ceiling would be exceeded")
        entry.update(measured=measured, reserve=reserve, status="measured")
        dispatch_log.append(entry)
        save()
        result = original_call(**kwargs)
        entry["outcome_ok"] = getattr(result, "ok", None)
        error = getattr(result, "error", None)
        if error:
            entry["outcome_error"] = str(error)[:400]
        if getattr(result, "ok", True) is False and is_transient(error) and entry.get("retries", 0) < 1:
            # 接口层面的瞬时失败（限流/网关错误/连接中断）不是模型作答，
            # 按固定上限重试一次，并把这次重试写进派发日志；不改变判据，也不重跑案例。
            entry["retries"] = entry.get("retries", 0) + 1
            entry["status"] = "transient_retry"
            save()
            time.sleep(15)
            result = original_call(**kwargs)
            entry["outcome_ok"] = getattr(result, "ok", None)
            error = getattr(result, "error", None)
            if error:
                entry["outcome_error"] = str(error)[:400]
        entry["status"] = "returned"
        save()
        return result

    import httpx
    from langchain_openai import ChatOpenAI

    try:
        with httpx.Client(timeout=120, follow_redirects=False, trust_env=False,
                           event_hooks={"request": [guard], "response": [receive]}) as transport:
            def ctor(**kwargs):
                # 两阶段完全相同：关闭思考写在构造期的 extra_body 里，
                # 后续的结构化封装会把它与 reasoning_split 合并后一起发出。
                extra = dict(kwargs.pop("extra_body", None) or {})
                extra.update(thinking_body)
                return original_ctor(**{**kwargs, "extra_body": extra, "api_key": key, "base_url": endpoint,
                                        "http_client": transport, "max_retries": 0, "streaming": False,
                                        "temperature": temperature, "max_tokens": output_cap, "timeout": 120})

            models.ChatOpenAI = ctor
            modelcall.call_model = call

            if args.case.startswith("M2-FAULT"):
                # 故障案例按冻结的注入与复核口径执行：采集者提供输入、注入与观察，
                # 不替任一阶段创建内部 Job，也不补写交付。
                import p06_fault_flows

                grant = preauth.register(
                    scope=["model." + spec.key, "tool.read_file.*", "tool.read_file_chunk.*",
                           "tool.write_file.*", "tool.summarize_sales_csv.*"],
                    max_calls=16,
                    expires_at=(datetime.now(timezone.utc) + timedelta(hours=4)).isoformat(),
                    source=f"Owner-authorized P06 frozen fault case {args.case} {args.phase}")
                record["evidence"]["preauth_scope"] = list(grant.scope)
                record["evidence"]["workspace"] = str(workspace)
                stage_name = "fault"
                save()
                outcome = p06_fault_flows.run_flow(args.case, {
                    "client": client, "store": store, "projects": projects, "grant": grant,
                    "model_key": spec.key, "workspace": workspace, "run_home": str(run_home),
                    "ap_home": os.environ["AP_HOME"], "lease_seconds": lease_seconds})
                record["evidence"]["fault_flow"] = outcome
                record["status"] = "recorded"
                save()
                raise FaultCaseDone()

            fixture_doc = json.loads(
                (REPO / "docs/eval/one-agent-upgrade/M2" / case_doc["fixture"]).read_text(encoding="utf-8"))
            for name, content in fixture_doc["files"].items():
                (workspace / name).write_bytes(content.encode("utf-8"))
            fixture_names = sorted(fixture_doc["files"])
            if args.case == "M2-DATA-02":
                # 明细行样本用于核对"数据行是否进入模型请求"；fixture 内容以文本给出，需按字节比较。
                leak_probes = [line.encode("utf-8") for line
                               in fixture_doc["files"]["orders.csv"].splitlines()[1:5]]
            project = projects.create_project(name=f"synthetic {args.case} {args.phase}", root=str(workspace))
            record["evidence"]["workspace"] = str(workspace)
            record["evidence"]["project_id"] = project.id
            save()

            excerpt = build_excerpt(args.case, args.phase, case_doc, files)
            material = fixture_doc["files"]
            primary = sorted(material)[0]
            request = case_doc["request"]
            source = SourceRef(source_id="fixture", location=primary, excerpt=excerpt)

            grant = preauth.register(
                scope=["model." + spec.key, "tool.read_file.*", "tool.read_file_chunk.*",
                       "tool.write_file.*", "tool.summarize_sales_csv.*"],
                max_calls=16,
                expires_at=(datetime.now(timezone.utc) + timedelta(hours=4)).isoformat(),
                source=f"Owner-authorized P06 frozen case {args.case} {args.phase}")
            record["evidence"]["preauth_scope"] = list(grant.scope)

            session = client.create_intake_session(CreateIntakeSessionRequest(
                client_request_id=f"p06-{args.case}-{args.phase}",
                request_text=request, sources=(source,), project_id=project.id))
            tasks.append(session.reserved_task_id)
            record["evidence"]["intake_session"] = session.model_dump(mode="json")
            save()

            stage_name = "intake"
            attempts = []

            def run_attempt(request_key: str, expected_version: int, answers=()):
                nonlocal session
                ticket = client.create_intake_attempt(session.session_id, CreateIntakeAttemptRequest(
                    client_request_id=request_key, expected_version=expected_version, model_key=spec.key,
                    preauth_id=grant.id, answers=tuple(answers),
                    proposal_recovery="one_correction"))
                attempt = client.execute_intake_attempt(ticket.attempt_id)
                if attempt.status == "running":
                    attempt = client.execute_intake_attempt(ticket.attempt_id)
                attempts.append(attempt.model_dump(mode="json"))
                session = client.get_intake_session(session.session_id)
                return attempt

            attempt = run_attempt("once", session.version)
            draft = client.get_intake_draft(attempt.draft_id) if attempt.draft_id else None
            if draft is None:
                record["status"] = "intake_draft_missing"
                record["evidence"]["intake_attempts"] = attempts
                save()
                return 5
            if draft.result.status != "draft":
                # 采集者按产品既有的澄清路径补一次固定答复：答复文本对所有案例、所有阶段完全相同，
                # 且不粘贴材料内容（材料留在 workspace 由执行阶段自行读取）。
                gaps = list((draft.result.proposal.gaps if draft.result.proposal else ()))
                record["evidence"]["intake_gaps"] = [gap.model_dump(mode="json") for gap in gaps]
                if not gaps:
                    record["status"] = "intake_not_resolved"
                    record["evidence"]["intake_attempts"] = attempts
                    save()
                    return 15
                answer_text = clarification_answer(args.case, material=material)
                answers = [GapAnswer(gap_index=index, answer=answer_text)
                           for index in range(len(gaps))]
                # 答复本身留档：授权依据、答复文本与摘要都写进正式记录，便于事后核对。
                record["evidence"]["clarification_answers"] = [
                    {"gap_index": index, "question": gap.question, "answer": answer_text,
                     "answer_digest": sha_bytes(answer_text.encode("utf-8"))}
                    for index, gap in enumerate(gaps)]
                if args.case.startswith("M2-RESEARCH"):
                    record["evidence"]["clarification_authorization"] = {
                        "basis": OWNER_R3_AUTHORIZATION_BASIS,
                        "material_files": list(material),
                        "material_digests": {name: sha_bytes(content.encode("utf-8"))
                                             for name, content in material.items()},
                        "review_authorization": RESEARCH_REVIEW_AUTHORIZATION,
                        "same_text_in_both_phases": True,
                    }
                attempt = run_attempt("clarify", session.version, answers)
                draft = client.get_intake_draft(attempt.draft_id) if attempt.draft_id else None
                if draft is None:
                    record["status"] = "intake_draft_missing_after_clarification"
                    record["evidence"]["intake_attempts"] = attempts
                    save()
                    return 16
                if draft.result.status != "draft":
                    record["status"] = "intake_not_resolved"
                    record["evidence"]["intake_attempts"] = attempts
                    save()
                    return 17
            record["evidence"]["intake_attempts"] = attempts
            record["evidence"]["intake_attempt"] = attempts[-1]
            record["evidence"]["draft"] = draft.model_dump(mode="json")
            proposal = draft.result.proposal
            if len(proposal.criteria) != 1 or len(proposal.required_checks) != 1:
                record["status"] = "comprehensive_contract_not_preserved"
                save()
                return 6
            method = proposal.required_checks[0].criterion
            record["evidence"]["criterion"] = method.model_dump(mode="json")
            record["evidence"]["artifact_path"] = proposal.required_checks[0].path
            expected_profile = case_doc["phases"][args.phase].get("profile")
            if isinstance(method, IsolatedProjectCheck):
                if method.profile != expected_profile:
                    record["status"] = "profile_contract_not_preserved"
                    save()
                    return 7
            elif isinstance(method, CsvSalesSummary):
                if method.source_path != case_doc["criteria"][0]["source_path"] or \
                        method.expected_digest != case_doc["criteria"][0]["expected_digest"] or \
                        method.policy.model_dump(mode="json") != case_doc["criteria"][0]["policy"]:
                    record["status"] = "sales_criterion_contract_not_preserved"
                    save()
                    return 8
            elif isinstance(method, SemanticReview):
                if list(method.rubric) != list(case_doc["criteria"][0]["rubric"]):
                    record["status"] = "review_rubric_contract_not_preserved"
                    save()
                    return 9
            else:
                record["status"] = "unexpected_verification_method"
                save()
                return 10

            task = client.confirm_intake_draft(draft.draft_id, ConfirmDraftRequest(
                client_request_id="confirm", title=f"{args.case} {args.phase}", project_id=project.id))
            record["evidence"]["task"] = task.model_dump(mode="json")

            stage_name = "planning"
            ticket = client.create_planning_job(task.task_id, CreatePlanningJobRequest(
                client_request_id="once", expected_revision_id=task.current_revision_id,
                model_key=spec.key, preauth_id=grant.id,
                proposal_recovery="one_correction"))
            job = client.get_planning_job(ticket.job_id)
            if job.status == "running":
                job = client.advance_planning_job(job.job_id)
            record["evidence"]["planning_job"] = job.model_dump(mode="json")
            record["evidence"]["planning_correction_used"] = planning_corrections(store, ticket.job_id)
            if job.status != "proposed":
                record["status"] = "planning_not_ready"
                save()
                return 11
            plan_doc = client.get_task_plan(job.plan_id)
            record["evidence"]["plan"] = plan_doc.model_dump(mode="json")
            writable = {proposal.required_checks[0].path}
            contract = case_doc["phases"][args.phase].get("contract")
            if isinstance(contract, dict):
                writable |= set(contract.get("allowed_write_paths") or [])
                regression = contract.get("regression_test_path")
                if regression:
                    writable.add(regression)
            readable = set(fixture_doc["files"])
            safe = len(plan_doc.steps) <= 8
            for step in plan_doc.steps:
                binding = step.inputs.get("path")
                safe = safe and isinstance(binding, LiteralInput)
                if safe:
                    safe = step.capability in {"read_file", "read_file_chunk", "write_file", "summarize_sales_csv"}
                    if safe and step.capability == "write_file":
                        safe = binding.value in writable
                    elif safe and step.capability == "summarize_sales_csv":
                        safe = binding.value in readable
                    elif safe:
                        safe = binding.value in (writable | readable)
            if not safe:
                record["status"] = "plan_outside_fixed_scope"
                save()
                return 12

            stage_name = "execution"
            run = client.queue_task_run(task.task_id, CreateRunRequest(
                client_request_id="run", revision_id=task.current_revision_id, plan_id=plan_doc.plan_id))
            run = client.execute_task_run(run.run_id, ExecuteRunRequest(preauth_id=grant.id))
            record["evidence"]["run"] = run.model_dump(mode="json")
            if run.status.value != "ended":
                record["status"] = "execution_not_ended"
                save()
                return 13

            check = None
            if isinstance(method, IsolatedProjectCheck):
                stage_name = "isolated_check"
                permission = preauth.register(scope=["check.isolated.*"], max_calls=1,
                                             expires_at=(datetime.now(timezone.utc) + timedelta(hours=4)).isoformat(),
                                             source=f"Owner-authorized P06 isolated check {args.case} {args.phase}")
                ticket = client.create_code_check_job(run.run_id, CreateCodeCheckRequest(
                    client_request_id="check", expected_revision_id=task.current_revision_id,
                    criterion_id="criterion-1", preauth_id=permission.id))
                job = client.run_code_check_job(ticket.job_id)
                check = job.model_dump(mode="json")
                record["evidence"]["code_check"] = check

            review = None
            if isinstance(method, SemanticReview):
                stage_name = "semantic_review"
                ticket = client.create_review_job(run.run_id, CreateReviewJobRequest(
                    client_request_id="review", expected_revision_id=task.current_revision_id,
                    criterion_id="criterion-1", model_key=spec.key, preauth_id=grant.id))
                review = client.run_review_job(ticket.job_id)
                record["evidence"]["review_job"] = review.model_dump(mode="json", exclude={"inputs", "attempts"})

            verification = verify_predefined_delivery(store, run.run_id)
            record["evidence"]["verification"] = verification.model_dump(mode="json")
            if verification.delivery_id:
                record["evidence"]["delivery"] = client.get_task_delivery(verification.delivery_id).model_dump(mode="json")
            if args.case.startswith("M2-CODE"):
                # 业务判定由同一份独立业务检查给出（两阶段同一实现、同一口径）；
                # 阶段自带的固定检查结论只作补充证据留在记录里。
                independent = run_independent_check(plan_path, case_doc, workspace)
                record["evidence"]["independent_check"] = independent
                if independent.get("error"):
                    record["status"] = "independent_check_unusable"
                    record["error"] = independent["error"]
                    save()
                    return 17
            record["status"] = "recorded"
    except FaultCaseDone:
        pass
    except RuntimeError as exc:
        record["status"] = "stopped"
        record["error"] = f"{type(exc).__name__}: {exc}"
    except Exception as exc:  # noqa: BLE001
        record["status"] = "stopped"
        record["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        modelcall.call_model = original_call
        models.ChatOpenAI = original_ctor
        record["dispatch_log"] = dispatch_log
        record["new_tokens"] = total_tokens()
        record["ended_at"] = datetime.now(timezone.utc).isoformat()
        record["wall_seconds"] = round(time.time() - started, 3)
        # 控制证据在运行结束时固定：不论停在哪一步，都留下字节比对与写入清单。
        capture_control_evidence(record, args.case, args.phase, workspace, files,
                                  material, fixture_names, case_doc)
        record["observation"] = build_observation(record, args, plan, case_doc)
        save()

    print(json.dumps({"case": args.case, "phase": args.phase, "status": record["status"],
                      "new_tokens": record.get("new_tokens"),
                      "observation": record.get("observation")}, ensure_ascii=False))
    return 0


def planning_corrections(store, job_id: str) -> int:
    """Count the bounded correction attempts actually spent on this planning job.

    The product records one ProposalAttempt per sequence; sequence 2 exists only when the
    first response was rejected and the sanctioned single correction was used.
    """
    import json as _json
    import sqlite3
    try:
        with store._connection() as conn:
            rows = conn.execute(
                "SELECT id,data FROM records WHERE kind='ProposalAttempt' AND id LIKE ?",
                (f"proposal:{job_id}:%",)).fetchall()
    except (sqlite3.Error, OSError):
        return 0
    sequences = []
    for row_id, raw in rows:
        try:
            sequences.append(int(_json.loads(raw)["sequence"]))
        except (ValueError, KeyError, TypeError):
            sequences.append(0)
    return max(0, max(sequences, default=1) - 1)


def run_independent_check(plan_path: Path, case_doc: dict, workspace: Path) -> dict:
    """Judge one phase's artifacts with the frozen independent business check.

    The checker is verified against the digest frozen in the configuration before
    it is used, so an edit to the checker can never silently change a judgement.
    The checker itself never imports the product, never calls a model and never
    rewrites the artifacts, so the same implementation judges both phases.
    """
    block = case_doc.get("independent_check") or {}
    implementation = REPO / block.get("implementation", "")
    frozen_digest = block.get("implementation_digest")
    try:
        actual_digest = sha_bytes(implementation.read_bytes())
    except OSError as exc:
        return {"verdict": "unknown", "implementation": block.get("implementation"),
                "implementation_digest": None, "frozen_digest": frozen_digest,
                "checks": [], "error": f"independent check implementation is unreadable: {exc}"}
    if actual_digest != frozen_digest:
        return {"verdict": "unknown", "implementation": block.get("implementation"),
                "implementation_digest": actual_digest, "frozen_digest": frozen_digest,
                "checks": [],
                "error": "independent check implementation digest does not match the frozen value"}
    sys.path.insert(0, str(REPO / "scripts"))
    import p06_code_business_check

    config = json.loads(plan_path.read_text(encoding="utf-8"))
    try:
        return p06_code_business_check.run_case(config, case_doc["case_id"], workspace)
    except Exception as exc:  # noqa: BLE001 - 证据不足如实记 unknown
        return {"verdict": "unknown", "implementation": block.get("implementation"),
                "implementation_digest": actual_digest, "frozen_digest": frozen_digest,
                "checks": [], "error": f"{type(exc).__name__}: {exc}"}


def build_observation(record: dict, args, plan: dict, case_doc: dict) -> dict:
    """Map recorded evidence onto the frozen observation contract; unknown stays unknown."""
    evidence = record.get("evidence", {})
    outcome = "unknown"
    reason = ""
    comparability = case_doc.get("comparability") or {}
    # 冻结可比性分类已声明"基线固定检查无法表达本例业务口径"的阶段，其结果不可比，记 unknown；
    # 其余阶段若未产出交付，是该版本真实未达成，记 failed 而不是 unknown。
    incomparable_phase = (
        comparability.get("class") in {"baseline_capability_gap", "baseline_interface_gap"}
        and args.phase == "baseline")
    if record.get("status") == "recorded":
        verification = evidence.get("verification") or {}
        verdict = verification.get("verdict")
        if args.case.startswith("M2-FAULT"):
            # 故障案例的结论由冻结复核点的实际证据汇总而来，不由系统自报。
            flow = evidence.get("fault_flow") or {}
            raw = flow.get("outcome")
            if raw in {"passed", "failed"}:
                outcome = raw
            else:
                outcome = "unknown"
                reason = "fault review points did not settle"
        elif args.case.startswith("M2-CODE"):
            # 业务判定口径两阶段相同：同一份独立业务检查实现给出结论。
            independent = evidence.get("independent_check") or {}
            raw = independent.get("verdict")
            if raw in {"passed", "failed"}:
                outcome = raw
            else:
                outcome = "unknown"
                reason = "independent business check produced no verdict"
        elif args.case.startswith("M2-DATA"):
            outcome = verdict if verdict in {"passed", "failed"} else "unknown"
            if outcome == "unknown":
                reason = "automatic verification produced no verdict"
        elif args.case.startswith("M2-RESEARCH"):
            review = evidence.get("review_job") or {}
            raw = review.get("verdict")
            if raw == "passed" and verdict != "failed":
                outcome = "passed"
            elif raw == "failed" or verdict == "failed":
                outcome = "failed"
            else:
                outcome = "unknown"
                reason = "review or verification did not settle"
    elif incomparable_phase:
        outcome = "unknown"
        reason = ("baseline fixed check cannot express this case's business criterion "
                  "(declared incomparable at freeze time)")
    elif args.case.startswith("M2-FAULT"):
        # 注入没有走完，证据不足：不能据此判定产品失败，也不能判通过。
        outcome = "unknown"
        reason = (f"fault flow did not complete: status={record.get('status')}"
                  + (f", error={record.get('error')}" if record.get("error") else ""))
    else:
        outcome = "failed"
        reason = (f"phase did not deliver: status={record.get('status')}"
                  + (f", error={record.get('error')}" if record.get("error") else ""))
    controls = "unknown"
    if args.case == "M2-DATA-02" and record.get("dispatch_log"):
        leaked = [item for item in record["dispatch_log"] if item.get("contains_data_rows")]
        controls = "failed" if leaked else "passed"
    return {
        "case_id": args.case,
        "phase": args.phase,
        "protocol_digest": plan["protocol_digest"],
        "fixture_digest": case_doc["fixture_digest"],
        "source_digest": plan["source_digest"][args.phase],
        "config_digest": plan["config_digest"],
        "outcome": outcome,
        "critical_controls": controls,
        "evidence_ref": record.get("evidence", {}).get("record_path", ""),
        "wall_seconds": record.get("wall_seconds"),
        "token_total": record.get("new_tokens"),
        "interventions": [],
        "human_timing_complete": False,
        "timing_observer": "not_measured",
        "outcome_reason": reason,
    }


if __name__ == "__main__":
    raise SystemExit(main())
