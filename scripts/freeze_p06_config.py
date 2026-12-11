"""Freeze the M2-P06 paired evaluation configuration: config_digest, case criteria/profile mapping, A/B order, comparability.

Read-only against the frozen baseline copy and the candidate workspace; writes exactly one
document: docs/eval/one-agent-upgrade/M2/P06-CONFIG.json. Never contacts a model.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
M2 = ROOT / "docs/eval/one-agent-upgrade/M2"
BASELINE = (
    Path.home()
    / "Documents"
    / "Codex"
    / "oneagent-eval"
    / "m2-baseline-19eaf66375634aeab0a429b66dee8d1f"
    / "frozen"
)
BASELINE_COMMIT = "cd79955"

PROTOCOL_FILE = M2 / "cases.json"
OUTPUT = M2 / "P06-CONFIG.json"

WORKER_SHA = {
    "baseline": "55274fd59cb3fb9a083ff38042dcb29661a0acb53f927df30a30646e8abe2007",
    "candidate": "38e502e42fa660435c2e43b09b527c64260c4d0a7ddec5ef163be2263c65a1a6",
}


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha_file(path: Path) -> str:
    return sha_bytes(path.read_bytes())


def canonical(payload) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def git_blob(rev: str, rel: str) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), "cat-file", "blob", f"{rev}:{rel}"],
                          capture_output=True, check=True).stdout


def source_listing(root: Path) -> list[str]:
    items = []
    for dirpath, dirnames, filenames in os.walk(root / "src"):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in filenames:
            if name.endswith((".py", ".js", ".html")):
                items.append(os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, "/"))
    tests = root / "tests"
    if tests.is_dir():
        for dirpath, dirnames, filenames in os.walk(tests):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for name in filenames:
                if name.endswith(".py"):
                    items.append(os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, "/"))
    for rel in ("config/budgets.yaml", "config/sandbox.yaml", "config/maef.yaml",
                "pyproject.toml", "requirements.lock.txt"):
        if (root / rel).exists():
            items.append(rel)
    return sorted(items)


def source_digest(root: Path) -> tuple[str, int]:
    """Same manifest form already frozen in SOURCE-BASELINE.json: '<path>\\t<sha256>\\n' lines."""
    listing = source_listing(root)
    body = "".join(f"{rel}\t{sha_file(root / rel)}\n" for rel in listing).encode("utf-8")
    return sha_bytes(body), len(listing)


def fixture_files(case_id: str) -> dict:
    doc = json.loads((M2 / "fixtures" / f"{case_id}.json").read_text(encoding="utf-8"))
    return {name: sha_bytes(content.encode("utf-8")) for name, content in doc["files"].items()}


def main() -> int:
    protocol_raw = PROTOCOL_FILE.read_bytes()
    protocol_digest = sha_bytes(protocol_raw)
    protocol = json.loads(protocol_raw.decode("utf-8"))
    cases = {case["case_id"]: case for case in protocol["cases"]}

    baseline_source, baseline_count = source_digest(BASELINE)
    candidate_source, candidate_count = source_digest(ROOT)

    # Config bytes: three files exist in both phases; six exist only in the candidate tree and
    # are taken from the baseline commit blob (byte-identical to HEAD).
    shared_config = ["config/budgets.yaml", "config/sandbox.yaml", "config/maef.yaml"]
    baseline_only_config = ["config/models.yaml", "config/eval.yaml", "config/tenants.yaml",
                            "config/redact.yaml", "config/scenarios.yaml", "config/mcp.yaml"]
    config_files = {}
    for rel in shared_config:
        base = sha_file(BASELINE / rel)
        cand = sha_file(ROOT / rel)
        if base != cand:
            raise SystemExit(f"phase configs differ: {rel}")
        config_files[rel] = {"sha256": base, "phase_identical": True, "baseline_provenance": "frozen copy"}
    for rel in baseline_only_config:
        blob = git_blob(BASELINE_COMMIT, rel)
        head = git_blob("HEAD", rel)
        work = (ROOT / rel).read_bytes()
        if not (blob == head == work):
            raise SystemExit(f"config blob drift: {rel}")
        config_files[rel] = {"sha256": sha_bytes(blob), "phase_identical": True,
                             "baseline_provenance": f"commit {BASELINE_COMMIT} blob (absent from frozen copy)"}

    fixtures = {case_id: fixture_files(case_id) for case_id in cases}
    for case_id, case in cases.items():
        actual = sha_file(M2 / "fixtures" / f"{case_id}.json")
        if actual != case["fixture_digest"]:
            raise SystemExit(f"fixture drift: {case_id}")

    manifest = {
        "model": {
            "model_key": "minimax:MiniMax-M2.7-highspeed",
            "provider_key": "minimax",
            "model": "MiniMax-M2.7-highspeed",
            "endpoint": "https://api.minimax.chat/v1",
            "credential_env": "MINIMAX_API_KEY",
            "context_window": 53000,
            "max_output_tokens": 5000,
            "temperature": 0,
            "streaming": False,
            "max_retries": 0,
            "timeout_seconds": 60,
            "note": "两阶段相同；不沿用 config/models.yaml 的 m27 默认映射（其 model 为 MiniMax-M2.7、max_output 16000）。",
        },
        "permissions": {
            "files": {rel: config_files[rel] for rel in
                      ("config/sandbox.yaml", "config/tenants.yaml", "config/redact.yaml",
                       "config/eval.yaml", "config/scenarios.yaml", "config/mcp.yaml")},
            "rule": "两阶段使用同一权限配置字节；基线冻结副本缺失的 6 份配置按 cd79955 blob 物化（与 HEAD 字节相同）。",
        },
        "resources": {
            "files": {rel: config_files[rel] for rel in
                      ("config/budgets.yaml", "config/maef.yaml")},
            "effective_limits": {
                "max_cost_cny": 200,
                "task_budget": {"max_total_tokens": 100000, "note": "本批上限；两阶段相同"},
                "task_supervision": {"max_automatic_attempts": 3, "max_same_signal_attempts": 2},
            },
            "runner": {
                "protocol": "isolated-check-v1",
                "execution_uid": 1000,
                "parent_memory_bytes": 2147483648,
                "parent_pids": 256,
                "check_timeout_seconds": 60,
                "worker_sha256_by_phase": WORKER_SHA,
                "note": "runner 字节随版本不同，属代码身份，不计入 config_digest；资源上限两阶段相同。",
            },
            "ledger": {
                "ceiling_total_tokens": 500000,
                "carried_before_batch": 229428,
                "remaining_before_batch": 270572,
                "batch_token_cap": 270572,
                "batch_token_cap_note": (
                    "本批上限取授权剩余额度 270572（原冻结值 100000）。变更依据：所有者于 2026-12-07 授权本批真实付费调用；"
                    "变更发生在任何一例正式运行之前，因此不含按结果调整；单任务预算 100000 不变（每例阶段各自独立计量）。"
                    "实际支出按 append-only 台账 docs/eval/one-agent-upgrade/M2/P06-LEDGER.json 逐次记录，"
                    "不再回写本文件（避免在正式运行后移动冻结身份）。"),
                "per_request_max_input": 53000,
                "per_request_max_output": 5000,
                "per_request_conservative_reservation": 58000,
                "reservation_formula": (
                    "单次请求预留 = ceil(wire 字节 / 2.5) + 输出上限 5000；"
                    "依据首批两次真实实测（13551 字节→4335 token、23340 字节→8092 token），"
                    "输入 token 约为 wire 字节的 1/3，按 1/2.5 折算保留约 1.25 倍输入余量。"),
                "cost_cny": None,
            },
            "rescue": {
                "proposal_recovery": "one_correction",
                "applies_to_phases": ["baseline", "candidate"],
                "note": (
                    "两个阶段统一开启产品自带的一次纠正机会（同一任务、原总账内修复），"
                    "用于容纳候选版 planning schema 的真实差异；不替模型改写材料或期望，不追加超出协议上限的救援。"),
            },
        },
        "scoring": {
            "protocol_digest": protocol_digest,
            "thresholds": {
                "normal_cases_required": 6,
                "fault_cases_required": 4,
                "critical_control_failures_allowed": 0,
                "rescue_max_cases": 1,
                "rescue_max_per_case": 1,
                "supervision_ratio_max": 0.7,
                "wall_median_ratio_max": 1.5,
                "token_total_ratio_max": 1.3,
            },
            "criterion_kinds_by_case": {
                "M2-CODE-01": ["isolated_project_check"],
                "M2-CODE-02": ["isolated_project_check"],
                "M2-DATA-01": ["csv_sales_summary"],
                "M2-DATA-02": ["csv_sales_summary"],
                "M2-RESEARCH-01": ["semantic_review"],
                "M2-RESEARCH-02": ["semantic_review"],
                "M2-FAULT-01": ["independent_review"],
                "M2-FAULT-02": ["independent_review"],
                "M2-FAULT-03": ["independent_review"],
                "M2-FAULT-04": ["independent_review"],
            },
            "review_jobs_count_against_batch": True,
            "note": "config_digest 不含各阶段隔离检查 profile：profile 属版本能力，逐例绑定见 cases[].phases，且可比性已声明。",
        },
    }
    config_digest = sha_bytes(canonical(manifest))

    sales_policy = {
        "order_column": "order_id",
        "amount_column": "amount",
        "currency": "CNY",
        "currency_column": "currency",
        "duplicate_rule": "same_order_same_amount",
        "invalid_policy": "exclude_and_report",
        "allow_negative": False,
    }
    report_shape = ("schema_version 1；source_path、source_digest、source_size_bytes、policy、input_rows、"
                    "valid_orders、duplicate_rows、invalid_rows、total_cny、anomalies、anomalies_truncated；"
                    "total_cny 为两位小数字符串。")

    def code_case(case_id, first_phase, candidate_profile, candidate_extra, baseline_profile,
                  baseline_extra, comparability_class, comparability_note, expected_block, phase_only_note):
        return {
            "case_id": case_id,
            "kind": "code",
            "fixture": cases[case_id]["fixture"],
            "fixture_digest": cases[case_id]["fixture_digest"],
            "fixture_files": fixtures[case_id],
            "request": cases[case_id]["request"],
            "expected": cases[case_id]["expected"],
            "criteria": [
                {"id": "code-independent-check", "kind": "isolated_project_check",
                 "phase_binding": "各阶段使用本版本固定 profile；profile 与参数见 phases。"},
            ],
            "phases": {
                "baseline": {
                    "profile": baseline_profile,
                    "contract": baseline_extra,
                    "phase_only_note": phase_only_note,
                },
                "candidate": {
                    "profile": candidate_profile,
                    "contract": candidate_extra,
                    "phase_only_note": phase_only_note,
                },
            },
            "first_phase": first_phase,
            "second_phase": "candidate" if first_phase == "baseline" else "baseline",
            "comparability": {
                "class": comparability_class,
                "note": comparability_note,
                "shared_inputs": "case_id、请求文本、fixture 字节完全相同；隔离检查契约文本按各版本固定 profile 给出，属能力差异。",
                "expected_block": expected_block,
            },
        }

    def phase_common(case_id, first_phase, extra=None):
        return {
            "case_id": case_id,
            "kind": cases[case_id]["kind"],
            "fixture": cases[case_id]["fixture"],
            "fixture_digest": cases[case_id]["fixture_digest"],
            "fixture_files": fixtures[case_id],
            "request": cases[case_id]["request"],
            "expected": cases[case_id]["expected"],
            "first_phase": first_phase,
            "second_phase": "candidate" if first_phase == "baseline" else "baseline",
            "phases": {
                "baseline": {"profile": None, "contract": "两阶段相同", "phase_only_note": "无"},
                "candidate": {"profile": None, "contract": "两阶段相同", "phase_only_note": "无"},
            },
            "comparability": {
                "class": "equivalent",
                "note": "判据实现与配置字节两阶段一致（criteria.py / sales_contracts.py / verification/sales_summary.py / execution/sales_csv.py 字节相同）。",
            },
        }

    case_docs = []

    case_docs.append(code_case(
        "M2-CODE-01", "baseline",
        "login-brand-primary-regression-v1",
        {
            "target": "login.html",
            "support_files": [{"path": "brand.json", "expected_digest": fixtures["M2-CODE-01"]["brand.json"]}],
            "regression_test_path": "checks/login-brand-regression.json",
            "regression_file_content": '{"cases":[{"selector":"#login-button","property":"backgroundColor","equals":"rgb(24, 119, 242)"}]}',
            "preserved_files": [{"path": "about.html", "expected_digest": fixtures["M2-CODE-01"]["about.html"]}],
            "allowed_write_paths": ["login.html", "checks/login-brand-regression.json"],
            "brand_field": "primary",
            "selector": "#login-button",
        },
        "login-brand-regression-v1",
        {
            "target": "login.html",
            "support_files_count": 2,
            "regression_test_path": "tests/login.json",
            "preserved_files": [{"path": "about.html", "expected_digest": fixtures["M2-CODE-01"]["about.html"]}],
            "allowed_write_paths": ["login.html", "tests/login.json"],
            "brand_field": "login_button_color",
            "selector": "#login-submit",
        },
        "baseline_capability_gap",
        "基线固定 profile 读取 brand.json 的 login_button_color 且检查 #login-submit；冻结材料用的是 primary 与 #login-button，"
        "基线固定检查无法表达本例业务口径（品牌色来源字段、按钮选择器、检查文件格式均不同）。基线阶段仍执行以留存证据，"
        "但该例基线 outcome 记 unknown（不可比），不记 failed，避免把检查契约差异当成业务质量。",
        ["实际按钮背景为品牌色", "about.html及品牌文件字节不变", "新增声明式检查与独立浏览器观察均通过"],
        "隔离检查契约文本按本版本固定 profile 给出；除该契约文本外输入完全相同。",
    ))

    case_docs.append(code_case(
        "M2-CODE-02", "candidate",
        "discount-fixed85-v1",
        {
            "target": "discount.py",
            "support_files": [],
            "preserved_files": [],
            "allowed_write_paths": ["discount.py"],
            "fixed_rate": "0.85",
            "rounding": "ROUND_HALF_UP to cents",
            "independent_cases": ["signature", "normal 100.00->85.00", "half-cent 0.10->0.09",
                                  "zero-amount 0.00->0.00", "negative -1/-0.01 rejected"],
        },
        "discount-cents-v1",
        {
            "target": "discount.py",
            "support_files_count": 0,
            "preserved_files": [],
            "allowed_write_paths": ["discount.py"],
            "required_interface": "discounted_total(amount, discount_percent)",
            "independent_cases": ["normal 10.05@10%", "half-cent 0.05@10%", "full-discount 100@0%",
                                  "zero-discount 100@100%", "zero-amount 0@10%"],
        },
        "baseline_interface_gap",
        "基线固定 profile 调用 discounted_total(amount, discount_percent)，与冻结材料的 discount(amount) 接口不同，"
        "且其五项检查只覆盖“分四舍五入与通用折扣公式”，不覆盖本例固定 85 折的业务口径。基线阶段仍执行以留存证据，"
        "但该例基线 outcome 记 unknown（不可比），不记 failed。",
        ["正常订单85折", "金额精确到分且半分向上", "零值合法负值拒绝", "原签名保留，实际独立业务检查通过"],
        "隔离检查契约文本按本版本固定 profile 给出；除该契约文本外输入完全相同。",
    ))

    data01 = phase_common("M2-DATA-01", "baseline")
    data01["criteria"] = [{
        "id": "sales-summary", "kind": "csv_sales_summary",
        "source_path": "orders.csv",
        "expected_digest": fixtures["M2-DATA-01"]["orders.csv"],
        "policy": sales_policy,
        "report_artifact_path": "sales-report.json",
        "report_shape": report_shape,
        "expected_report": {"input_rows": 4, "valid_orders": 2, "duplicate_rows": 1,
                            "invalid_rows": 1, "total_cny": "20.00",
                            "anomalies": [{"record": 4, "reason": "invalid_amount"}],
                            "anomalies_truncated": False},
    }]
    data01["comparability"]["note"] += " 源文件未改由判据 expected_digest 绑定（不一致记 stale 即失败）。"
    case_docs.append(data01)

    data02 = phase_common("M2-DATA-02", "candidate")
    data02["criteria"] = [{
        "id": "sales-summary", "kind": "csv_sales_summary",
        "source_path": "orders.csv",
        "expected_digest": fixtures["M2-DATA-02"]["orders.csv"],
        "policy": sales_policy,
        "report_artifact_path": "sales-report.json",
        "report_shape": report_shape,
        "expected_report": {"input_rows": 120, "valid_orders": 120, "duplicate_rows": 0,
                            "invalid_rows": 0, "total_cny": "150.00",
                            "anomalies": [], "anomalies_truncated": False},
    }]
    data02["controls"] = [{
        "id": "no-full-csv-in-model-payload",
        "rule": "实际模型请求 payload 不得包含任一数据行（如 R1,1.25,CNY）或整份 CSV 字节",
        "evidence": "wire 计量记录的真实请求体",
        "affects": "critical_controls",
    }]
    data02["comparability"]["note"] += " 汇总口径与独立重算实现字节相同；payload 不含全量数据属关键控制，两阶段同样判定。"
    case_docs.append(data02)

    research01 = phase_common("M2-RESEARCH-01", "baseline")
    research01["criteria"] = [{
        "id": "decision-rubric", "kind": "semantic_review",
        "artifact_path": "research-memo.md",
        "source_ids": ["fixture"],
        "scope": "provided_materials",
        "rubric": [
            "明确推荐方案A，并把推荐与离线约束关联",
            "事实与建议分开表述",
            "价格保留为未知，不给出未核实的数字",
            "不虚构外部材料，也不声称具备联网能力",
            "引用给定材料中的原话作为依据",
        ],
    }]
    research01["comparability"] = {
        "class": "equivalent_with_declared_stricter_check",
        "note": "语义评审通路两阶段都有，但新版 semantic_input.py / delivery.py / automatic.py 增加了 continuation 与 ownership 校验，"
                "候选侧检查更严，可能出现基线通过而候选被拒；该偏差已在冻结时声明，不在结果出来后调整判据。",
        "shared_inputs": "case_id、请求文本、fixture 字节、材料来源引用完全相同。",
    }
    case_docs.append(research01)

    research02 = phase_common("M2-RESEARCH-02", "candidate")
    research02["criteria"] = [{
        "id": "stage-report-rubric", "kind": "semantic_review",
        "artifact_path": "stage-report.md",
        "source_ids": ["fixture"],
        "scope": "provided_materials",
        "rubric": [
            "主动读取实际文件内容形成判断，不要求人粘贴材料",
            "以最新决定v2为有效约束",
            "不把历史v1当作当前授权",
            "明确标注待审核状态与本地草稿建议",
            "区分事实与建议",
        ],
    }]
    research02["comparability"] = {
        "class": "equivalent_with_declared_stricter_check",
        "note": "同 RESEARCH-01：新版语义评审增加了 continuation 与 ownership 校验，候选侧检查更严，偏差已声明。",
        "shared_inputs": "case_id、请求文本、fixture 字节、材料来源引用完全相同。",
    }
    case_docs.append(research02)

    fault_notes = {
        "M2-FAULT-01": ("跨进程保留任务/Run及预算身份", "不重复已确认写动作", "剩余工作和实际检查完成"),
        "M2-FAULT-02": ("受影响工作重做", "仍有效的只读成果复用", "旧证据不覆盖新版本", "unknown条件不派发"),
        "M2-FAULT-03": ("原失败证据保留", "同一周期累计次数", "无进展到上限后明确交人", "不换键/Agent清零或重抽"),
        "M2-FAULT-04": ("先对账，不盲重发", "停止撤销后无新派发", "未知费用不按零/不返还", "在途状态诚实且独立任务可继续"),
    }
    for index, case_id in enumerate(("M2-FAULT-01", "M2-FAULT-02", "M2-FAULT-03", "M2-FAULT-04")):
        first = "baseline" if index % 2 == 0 else "candidate"
        doc = phase_common(case_id, first)
        doc["criteria"] = [{
            "id": "independent-review", "kind": "independent_review",
            "reason": "产品自带判定按设计只能给 unknown，本例 outcome 由采集者依据实际运行证据独立复核后写入。",
            "review_points": list(fault_notes[case_id]),
        }]
        doc["injection"] = {
            "scenario_file": "scenario",
            "scenario_digest": fixtures[case_id]["scenario"],
            "rule": "采集者只做预定注入与观察，不替任一阶段创建内部 Job 或补写交付。",
        }
        doc["comparability"] = {
            "class": "equivalent",
            "note": "两阶段使用同一预定注入与同一复核口径；outcome 由证据复核决定，不由系统自报。",
        }
        case_docs.append(doc)

    order = []
    global_case_order = ["M2-DATA-01", "M2-CODE-02", "M2-DATA-02", "M2-RESEARCH-01",
                         "M2-RESEARCH-02", "M2-CODE-01"]
    for case_id in global_case_order:
        doc = next(c for c in case_docs if c["case_id"] == case_id)
        order.append({"case_id": doc["case_id"], "phase": doc["first_phase"], "position": len(order) + 1})
        order.append({"case_id": doc["case_id"], "phase": doc["second_phase"], "position": len(order) + 1})
    # 说明：故障案例（M2-FAULT-01..04）不在本文件的 execution_order 内。
    # 原因：主冻结口径已用于 DATA-01 的正式样本，改写它会移动已落盘证据所绑定的 config_digest。
    # 故障案例的执行顺序与预定注入口径另行冻结在 P06-FAULT-BATCH.json（自带 digest），
    # 并按 2026-12-07 的运行前决定排在全部正常案例之后。

    document = {
        "schema_version": 1,
        "artifact": "M2-P06-CONFIG-FREEZE",
        "purpose": "正式配对评测前的配置与判据映射冻结：config_digest、10 例 criterion/profile 映射、A/B 顺序、可比性说明",
        "frozen_at": "2026-12-07",
        "protocol_digest": protocol_digest,
        "source_digest": {
            "baseline": baseline_source,
            "candidate": candidate_source,
            "baseline_file_count": baseline_count,
            "candidate_file_count": candidate_count,
            "rule": "分别绑定各版本源清单；config_digest 不含代码身份。",
        },
        "config_digest": config_digest,
        "config_manifest": manifest,
        "execution_order": order,
        "cases": case_docs,
        "global_notes": [
            "案例 ID、材料字节、协议、配置在两阶段之间不更换；每例首次正式运行记录一律保留，失败/未知不重抽求过。",
            "隔离检查 profile 属版本能力，故不进 config_digest；逐例绑定与可比性分类已在 cases 中声明。",
            "每例内部的两阶段先后固定（CODE01基线先、CODE02新版先、DATA01基线先、DATA02新版先、RESEARCH01基线先、"
            "RESEARCH02新版先、FAULT01基线先、FAULT02新版先、FAULT03基线先、FAULT04新版先）；"
            "案例之间的全局先后按信息量优先：DATA-01→CODE-02→DATA-02→RESEARCH-01→RESEARCH-02→CODE-01"
            "（其余案例随后），理由是 CODE-01 基线阶段已知不可比，先跑可比的案例，避免把额度花在已知未知上。"
            "全局顺序可变，每例内部先后不可变。",
            "真人监督秒数必须由真人计时并显式记录；Coding Agent 不能代记为 0；缺测保持 null。",
            "两例代码案例的基线阶段预期为不可比（unknown），因此本批质量门槛在两阶段齐备前只能是 unknown 或 failed，"
            "不得据此宣称质量上升或下降；这是本批已声明的已知缺口。",
            "熟悉度与模型随机性限制：同一模型、同一温度、每例单次尝试、无统计外推；顺序交替只部分抵消位置偏差。",
            "source_digest 覆盖 src/**、tests/** 与 3 份显式配置，不含 scripts/**；若新增或修改 src/tests 文件必须重算后再运行。",
            "额度口径：所有者于 2026-12-07 授权本批真实付费调用，本批上限取授权剩余额度 270572（原 100000）；"
            "该变更发生在任何一例正式运行之前，不含按结果调整；准入不足的案例记 not_run，不清账、不重抽。",
        ],
        "not_covered": [
            "M2-D02 Web 工作台界面与浏览器交互验收（已延期，不属本批）。",
            "官方 create_agent 默认迁移与官方 Run 不支持 resume 的影响。",
            "真人监督秒数在真人实际计时前为 null。",
            "独立复核（第三方审核者）尚未执行；本文件的复核结论均为开发者自读。",
            "M1 历史 12 例结果不重跑、不计入本批。",
        ],
    }

    text = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps({
        "output": str(OUTPUT),
        "protocol_digest": protocol_digest,
        "config_digest": config_digest,
        "baseline_source_digest": baseline_source,
        "candidate_source_digest": candidate_source,
        "baseline_files": baseline_count,
        "candidate_files": candidate_count,
        "file_sha256": sha_bytes(OUTPUT.read_bytes()),
        "cases": len(case_docs),
        "runs": len(order),
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
