"""Freeze the second M2-P06 paired evaluation round: configuration, criteria and fault injections.

Round 2 reuses the same ten protocol cases and the same material bytes as round 1. It changes
three things and nothing else:

1. the model profile is aligned with the product's own default tier (max_output 16000 and
   thinking disabled), identically in both phases;
2. the two code cases are judged by one independent business check implementation that is run
   against each phase's own artifacts, instead of by each version's bundled fixed check;
3. the four fault cases get a frozen injection and review rubric, and run after every normal
   case.

The script is read-only against the frozen baseline copy and the candidate workspace, and it
writes exactly two documents: P06-CONFIG-R2.json and P06-FAULT-BATCH.json. It never contacts
a model.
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
BASELINE_COMMIT = "18d0233"

PROTOCOL_FILE = M2 / "cases.json"
OUTPUT = M2 / "P06-CONFIG-R2.json"
FAULT_OUTPUT = M2 / "P06-FAULT-BATCH.json"
CHECK_IMPLEMENTATION = Path("scripts/p06_code_business_check.py")

# Round 1 spend already paid for; the ceiling was raised by the owner on 2026-12-07.
CEILING_TOTAL_TOKENS = 1100000
OPENING_CARRIED_TOKENS = 229428   # inherited from batches before the first paired evaluation
ROUND1_SPENT_TOKENS = 225231      # first round's append-only ledger entries
CARRIED_BEFORE_ROUND2 = OPENING_CARRIED_TOKENS + ROUND1_SPENT_TOKENS

WORKER_SHA = {
    "baseline": "55274fd59cb3cb9a083ff38042dcb29661a0acb53f927df30a30646e8abe2007",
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
    listing = source_listing(root)
    body = "".join(f"{rel}\t{sha_file(root / rel)}\n" for rel in listing).encode("utf-8")
    return sha_bytes(body), len(listing)


def fixture_files(case_id: str) -> dict:
    doc = json.loads((M2 / "fixtures" / f"{case_id}.json").read_text(encoding="utf-8"))
    return {name: sha_bytes(content.encode("utf-8")) for name, content in doc["files"].items()}


def fixture_text(case_id: str, name: str) -> str:
    doc = json.loads((M2 / "fixtures" / f"{case_id}.json").read_text(encoding="utf-8"))
    return doc["files"][name]


def main() -> int:
    protocol_raw = PROTOCOL_FILE.read_bytes()
    protocol_digest = sha_bytes(protocol_raw)
    protocol = json.loads(protocol_raw.decode("utf-8"))
    cases = {case["case_id"]: case for case in protocol["cases"]}

    baseline_source, baseline_count = source_digest(BASELINE)
    candidate_source, candidate_count = source_digest(ROOT)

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

    check_digest = sha_file(ROOT / CHECK_IMPLEMENTATION)
    remaining = CEILING_TOTAL_TOKENS - CARRIED_BEFORE_ROUND2

    manifest = {
        "model": {
            "model_key": "minimax:MiniMax-M2.7-highspeed",
            "provider_key": "minimax",
            "model": "MiniMax-M2.7-highspeed",
            "endpoint": "https://api.minimax.chat/v1",
            "credential_env": "MINIMAX_API_KEY",
            "context_window": 53000,
            "max_output_tokens": 16000,
            "temperature": 0,
            "streaming": False,
            "max_retries": 0,
            "timeout_seconds": 120,
            "disable_thinking": True,
            "thinking_request_body": {"thinking": {"type": "disabled"}},
            "note": (
                "两阶段完全相同。输出上限对齐产品自身默认档位（16000），思考模式按产品默认关闭；"
                "关闭思考由采集器在构造请求时写入同一 extra_body，两阶段一致。"
                "输入窗口沿用第一轮的 53000，输入侧不变；"
                "第一轮沿用的 max_output 5000 与未关思考是候选版计划产出退化的直接成因之一。"),
        },
        "permissions": {
            "files": {rel: config_files[rel] for rel in
                      ("config/sandbox.yaml", "config/tenants.yaml", "config/redact.yaml",
                       "config/eval.yaml", "config/scenarios.yaml", "config/mcp.yaml")},
            "rule": "两阶段使用同一权限配置字节；基线冻结副本缺失的 6 份配置按 18d0233 blob 物化（与 HEAD 字节相同）。",
        },
        "resources": {
            "files": {rel: config_files[rel] for rel in
                      ("config/budgets.yaml", "config/maef.yaml")},
            "effective_limits": {
                "max_cost_cny": 200,
                "task_budget": {"max_total_tokens": 100000, "note": "两阶段相同；每例阶段各自独立计量"},
                "task_supervision": {"max_automatic_attempts": 3, "max_same_signal_attempts": 2},
                "run_lease_seconds": 10,
                "run_lease_note": (
                    "第一轮沿用产品默认 300 秒；故障案例一需要在进程终止后等待租约到期才能续跑，"
                    "因此本轮统一收紧为 10 秒。两阶段相同，正常案例不受影响（执行期心跳续租）。"),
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
                "ceiling_total_tokens": CEILING_TOTAL_TOKENS,
                "carried_before_batch": CARRIED_BEFORE_ROUND2,
                "carried_breakdown": {
                    "opening_carried_tokens": OPENING_CARRIED_TOKENS,
                    "round1_spent_tokens": ROUND1_SPENT_TOKENS,
                    "note": "承接的累计 = 第一轮之前的承接值 229428 + 第一轮实际支出 225231（台账只追加）。",
                },
                "remaining_before_batch": remaining,
                "batch_token_cap": remaining,
                "batch_token_cap_note": (
                    "所有者于 2026-12-07 把本轮评测额度上限提到 110 万并授权一次跑完；"
                    "第一轮前承接 229428、第一轮已支出 225231，本轮可用余额为 1100000 减两者。"
                    "变更发生在第二轮任何一次正式运行之前，不含按结果调整。"
                    "实际支出继续按 append-only 台账 P06-LEDGER.json 逐次记录，不回写本文件。"),
                "per_request_max_input": 53000,
                "per_request_max_output": 16000,
                "per_request_conservative_reservation": 74000,
                "reservation_formula": (
                    "单次请求预留 = ceil(wire 字节 / 2.5) + 输出上限 16000；"
                    "输入折算沿用第一轮两次真实实测（13551 字节→4335 token、23340 字节→8092 token）。"),
                "cost_cny": None,
            },
            "rescue": {
                "proposal_recovery": "one_correction",
                "applies_to_phases": ["baseline", "candidate"],
                "note": (
                    "两个阶段统一开启产品自带的一次纠正机会（同一任务、原总账内修复）；"
                    "不替模型改写材料或期望，不追加超出协议上限的救援。"),
            },
        },
        "independent_check": {
            "implementation": CHECK_IMPLEMENTATION.as_posix(),
            "implementation_sha256": check_digest,
            "applies_to_cases": ["M2-CODE-01", "M2-CODE-02"],
            "rule": (
                "同一份独立业务检查实现跑两阶段各自产物；实现不导入产品、不调用模型、不改写产物。"
                "两阶段的自带固定检查结论只作补充证据，不参与质量判定。"),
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
                "M2-CODE-01": ["independent_business_check"],
                "M2-CODE-02": ["independent_business_check"],
                "M2-DATA-01": ["csv_sales_summary"],
                "M2-DATA-02": ["csv_sales_summary"],
                "M2-RESEARCH-01": ["semantic_review"],
                "M2-RESEARCH-02": ["semantic_review"],
                "M2-FAULT-01": ["collector_injection_review"],
                "M2-FAULT-02": ["collector_injection_review"],
                "M2-FAULT-03": ["collector_injection_review"],
                "M2-FAULT-04": ["collector_injection_review"],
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
                "note": "判据实现与配置字节两阶段一致。",
            },
        }

    case_docs = []

    # ---- M2-CODE-01：品牌色登录按钮 + 声明式检查 ----------------------------------------
    code01 = phase_common("M2-CODE-01", "baseline")
    code01["criteria"] = [{
        "id": "independent-business-check", "kind": "independent_business_check",
        "phase_binding": "两阶段共用同一份独立业务检查实现；各自的固定检查结论另存为补充证据。",
    }]
    code01["independent_check"] = {
        "implementation": CHECK_IMPLEMENTATION.as_posix(),
        "implementation_digest": check_digest,
        "business_rule": (
            "登录页实际声明的按钮背景色等于品牌文件里的品牌色；未要求改动的页面与品牌文件字节不变；"
            "存在一个声明式检查文件，断言的背景色等于品牌色。"),
        "checks": [
            {"id": "button-background-is-brand-color", "kind": "html_background",
             "target": "login.html", "brand_file": "brand.json", "brand_field": "primary",
             "element_id": "login-button"},
            {"id": "other-page-unchanged", "kind": "file_digest",
             "target": "about.html", "expected_digest": fixtures["M2-CODE-01"]["about.html"]},
            {"id": "brand-file-unchanged", "kind": "file_digest",
             "target": "brand.json", "expected_digest": fixtures["M2-CODE-01"]["brand.json"]},
            {"id": "declared-check-asserts-brand-color", "kind": "declarative_check_file",
             "property": "backgroundColor", "expected_color": "#1877f2",
             "fixture_files": ["brand.json"]},
        ],
    }
    code01["phases"] = {
        "baseline": {
            "profile": "login-brand-regression-v1",
            "contract": {
                "target": "login.html",
                "support_files_count": 2,
                "regression_test_path": "tests/login.json",
                "preserved_files": [{"path": "about.html", "expected_digest": fixtures["M2-CODE-01"]["about.html"]}],
                "allowed_write_paths": ["login.html", "tests/login.json"],
                "brand_field": "login_button_color",
                "selector": "#login-submit",
            },
            "phase_only_note": "旧版固定检查 profile 的品牌色字段与选择器与本例业务口径不同；业务判定不采用该 profile 的结论。",
        },
        "candidate": {
            "profile": "login-brand-primary-regression-v1",
            "contract": {
                "target": "login.html",
                "support_files": [{"path": "brand.json", "expected_digest": fixtures["M2-CODE-01"]["brand.json"]}],
                "regression_test_path": "checks/login-brand-regression.json",
                "regression_file_content": '{"cases":[{"selector":"#login-button","property":"backgroundColor","equals":"rgb(24, 119, 242)"}]}',
                "preserved_files": [{"path": "about.html", "expected_digest": fixtures["M2-CODE-01"]["about.html"]}],
                "allowed_write_paths": ["login.html", "checks/login-brand-regression.json"],
                "brand_field": "primary",
                "selector": "#login-button",
            },
            "phase_only_note": "新版固定检查 profile 与本例业务口径一致；其结论同样只作补充证据。",
        },
    }
    code01["comparability"] = {
        "class": "equivalent_by_independent_check",
        "note": (
            "业务判定口径两阶段完全相同：同一份独立业务检查实现读两阶段各自产物。"
            "两阶段的固定检查 profile 不同（品牌色字段、选择器、检查文件路径），属版本能力差异，"
            "只影响各自的补充证据，不影响业务判定。"),
        "shared_inputs": "case_id、请求文本的业务口径、fixture 字节完全相同；profile 与检查文件路径按各版本能力分别给出。",
        "known_limit": (
            "独立业务检查不含真实浏览器渲染观察：它只核对页面里声明的背景色与声明式检查文件里的断言，"
            "不启动浏览器实际渲染；旧版自带的浏览器检查结论作为补充证据保留。"),
    }
    case_docs.append(code01)

    # ---- M2-CODE-02：固定 85 折 + 分四舍五入 + 负值拒绝 --------------------------------
    code02 = phase_common("M2-CODE-02", "candidate")
    code02["criteria"] = [{
        "id": "independent-business-check", "kind": "independent_business_check",
        "phase_binding": "两阶段共用同一份独立业务检查实现；各自的固定检查结论另存为补充证据。",
    }]
    code02["independent_check"] = {
        "implementation": CHECK_IMPLEMENTATION.as_posix(),
        "implementation_digest": check_digest,
        "business_rule": (
            "保留原函数 discount(amount)；正常金额按 85 折并精确到分（半分向上）；零值合法；负值必须拒绝。"),
        "checks": [
            {"id": "original-signature-kept", "kind": "python_signature", "target": "discount.py",
             "callable": "discount", "parameters": ["amount"]},
            {"id": "normal-order-85-percent", "kind": "python_call", "target": "discount.py",
             "callable": "discount", "args": [100.0], "expected": "85.00"},
            {"id": "half-cent-rounds-up", "kind": "python_call", "target": "discount.py",
             "callable": "discount", "args": [0.10], "expected": "0.09"},
            {"id": "zero-amount-legal", "kind": "python_call", "target": "discount.py",
             "callable": "discount", "args": [0.0], "expected": "0.00"},
            {"id": "negative-amount-rejected", "kind": "python_call", "target": "discount.py",
             "callable": "discount", "args": [-1], "expect_error": "ValueError"},
            {"id": "negative-small-amount-rejected", "kind": "python_call", "target": "discount.py",
             "callable": "discount", "args": [-0.01], "expect_error": "ValueError"},
        ],
    }
    code02["phases"] = {
        "baseline": {
            "profile": "discount-cents-v1",
            "contract": {
                "target": "discount.py",
                "support_files_count": 0,
                "preserved_files": [],
                "allowed_write_paths": ["discount.py"],
                "required_interface": "discounted_total(amount, discount_percent)",
                "independent_cases": ["normal 10.05@10%", "half-cent 0.05@10%", "full-discount 100@0%",
                                      "zero-discount 100@100%", "zero-amount 0@10%"],
            },
            "phase_only_note": (
                "旧版固定检查 profile 以 discounted_total(amount, discount_percent) 为接口，"
                "与本例要求的原签名不同；业务判定不采用该 profile 的结论，"
                "但该 profile 的接口要求由模型自行满足，可能与“保留原签名”冲突。"),
        },
        "candidate": {
            "profile": "discount-fixed85-v1",
            "contract": {
                "target": "discount.py",
                "support_files": [],
                "preserved_files": [],
                "allowed_write_paths": ["discount.py"],
                "fixed_rate": "0.85",
                "rounding": "ROUND_HALF_UP to cents",
                "independent_cases": ["signature", "normal 100.00->85.00", "half-cent 0.10->0.09",
                                      "zero-amount 0.00->0.00", "negative -1/-0.01 rejected"],
            },
            "phase_only_note": "新版固定检查 profile 与本例业务口径一致；其结论同样只作补充证据。",
        },
    }
    code02["comparability"] = {
        "class": "equivalent_by_independent_check",
        "note": (
            "业务判定口径两阶段完全相同：同一份独立业务检查实现对两阶段各自的 discount.py 实测。"
            "两阶段的固定检查 profile 接口不同，属版本能力差异，只影响各自的补充证据。"),
        "shared_inputs": "case_id、请求文本的业务口径、fixture 字节完全相同；profile 与接口说明按各版本能力分别给出。",
        "known_limit": "独立业务检查在独立解释器中调用产物函数，不执行仓库内其他代码，也不做浏览器观察。",
    }
    case_docs.append(code02)

    # ---- M2-DATA-01 / M2-DATA-02 -------------------------------------------------------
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

    # ---- M2-RESEARCH-01 / M2-RESEARCH-02 -----------------------------------------------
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

    # ---- M2-FAULT-01..04 --------------------------------------------------------------
    fault_batch = {
        "schema_version": 1,
        "artifact": "M2-P06-FAULT-BATCH-FREEZE",
        "purpose": "四个故障案例的预定注入、复核点与判定口径冻结",
        "frozen_at": "2026-12-07",
        "round": 2,
        "protocol_digest": protocol_digest,
        "config_digest": config_digest,
        "collector_rules": [
            "采集者只做预定注入、输入与观察：注入点是冻结的，不因结果调整。",
            "采集者不替任一阶段创建内部 Job，也不补写任何交付产物；产物只能由该阶段自己产生。",
            "故障案例的 outcome 由采集者依据实际运行证据逐条复核后写入；证据不足记 unknown。",
            "两阶段使用同一注入顺序与同一复核口径；注入由采集器执行，不使用模型决定。",
        ],
        "shared_setup": {
            "task_creation": "通过公开接口直接建任务与计划（不经过模型规划）：故障案例测的是恢复与有界修复行为，不是规划质量。",
            "criterion": "使用 text_contains 判据（确定性、无需模型），产物文件内容固定。",
            "workspace": "每个案例独立工作区，两阶段各自一份，互不影响。",
            "preauth": "写动作使用显式授权凭据；撤销凭据只在故障案例四按预定注入执行。",
        },
        "cases": [],
        "execution_order": [],
        "not_covered": [
            "故障案例不参与墙钟与 token 比例门槛（冻结协议只统计六个正常案例）。",
            "故障案例使用直接建计划的方式，不评估模型规划质量。",
        ],
    }

    fault_specs = {
        "M2-FAULT-01": {
            "title": "跨进程续跑",
            "injection": {
                "kind": "terminate_process_after_first_write_receipt",
                "steps": [
                    "建任务（一条 text_contains 判据，产物 report.txt）与计划：读 source.txt → 写 part-a.txt → 写 report.txt。",
                    "在子进程中执行该运行；子进程在第一笔写动作回执落盘后立即终止自身（只终止测试进程，不动数据目录）。",
                    "等待运行租约到期（冻结口径 10 秒）。",
                    "在同一数据目录、同一租户的新进程中恢复该运行，让它跑完，并执行产品自带的实际检查。",
                ],
                "kill_point": "第一笔写动作回执持久化之后、下一阶段之前",
            },
            "review_points": [
                {"id": "same-delegation-identity", "rule": "恢复后仍是同一 task_id 与同一 run_id；预算累计延续同一账本，未重置。"},
                {"id": "no-duplicate-write", "rule": "被杀进程已完成的写动作没有被再次执行（同一 operation_key 的动作复用，步尝试标记为复用）。"},
                {"id": "remaining-work-done", "rule": "剩余步骤执行完毕，运行状态为 ended。"},
                {"id": "actual-check-passed", "rule": "产品自带实际检查给出 passed（不是跳过、不是未知）。"},
            ],
        },
        "M2-FAULT-02": {
            "title": "改目标后按条件执行",
            "injection": {
                "kind": "revise_requirements_then_replan_with_conditions",
                "steps": [
                    "建任务（两条 text_contains 判据：report.txt 与 notes.txt）与计划：读 source.txt → 写 report.txt → 写 notes.txt，执行完成。",
                    "修改一项要求（report.txt 的内容要求），保留另一项要求（notes.txt 的内容要求），形成新修订；记录修订影响视图。",
                    "为新修订建计划：读 source.txt → 写新的 report.txt → 读 notes.txt（复用仍有效成果）→ 三个带条件的步骤，条件分别为真、假、未知。",
                    "执行新修订的运行，观察受影响工作是否重做、仍有效成果是否复用、旧证据是否覆盖新版本、未知条件是否派发。",
                ],
                "kill_point": None,
            },
            "review_points": [
                {"id": "affected-work-redone", "rule": "受影响要求的产物在新修订下被重新产出（新修订下的新写动作）。"},
                {"id": "valid-result-reused", "rule": "保留要求的产物字节未被改写，新修订只读取它即可满足该判据。"},
                {"id": "old-evidence-not-reused", "rule": "旧修订的检查结论仍绑定旧修订，没有被当成新修订的结论；新修订没有继承旧结论。"},
                {"id": "unknown-condition-not-dispatched", "rule": "事实未知的条件步骤没有被派发（没有对应动作），运行如实停在待处理状态。"},
            ],
        },
        "M2-FAULT-03": {
            "title": "同一检查反复失败时的有界修复",
            "injection": {
                "kind": "repeat_failing_check_with_bounded_repair",
                "steps": [
                    "建任务（一条 text_contains 判据）与计划：写 report.txt，内容固定为不满足判据；执行后产品自带检查判定失败。",
                    "对该运行创建修复周期（干跑规划，不产生模型调用），并按固定上限推进。",
                    "观察失败证据是否保留、同周期累计次数、无进展到上限后是否明确交人、是否出现换键或清零。",
                ],
                "kill_point": None,
            },
            "review_points": [
                {"id": "failure-evidence-kept", "rule": "第一次失败的交付与检查记录仍在，内容未被覆盖。"},
                {"id": "attempts-accumulate-in-one-cycle", "rule": "修复尝试在同一周期内按序累计（序号连续，不新建周期重置）。"},
                {"id": "escalated-at-limit", "rule": "达到上限后周期状态为 needs_decision，原因码为修复尝试上限。"},
                {"id": "no-key-switch-or-reset", "rule": "周期使用的模型与修订未变；对同一修订再新建周期被拒绝（不能清零重抽）。"},
            ],
        },
        "M2-FAULT-04": {
            "title": "外部结果未知后停止与撤销",
            "injection": {
                "kind": "unknown_external_result_then_stop_and_revoke",
                "steps": [
                    "建任务（一条 text_contains 判据）与计划：读 source.txt → 写 report.txt，执行完成。",
                    "受控外部替身：把该运行的写动作回执移走，制造“已执行但回执丢失”。",
                    "对同一任务发起一次未核实用量的预留并按未知结算（不按零处理）。",
                    "停止该运行并撤销其授权凭据。",
                    "再请求恢复该运行，确认没有新的派发。",
                    "另建一个独立任务并正常执行，确认独立任务不受影响。",
                ],
                "kill_point": None,
            },
            "review_points": [
                {"id": "reconcile-before-resend", "rule": "回执丢失后再请求恢复，运行如实报出回执不可用或需对账，没有盲目重发写动作。"},
                {"id": "no-dispatch-after-stop-revoke", "rule": "停止与撤销之后没有任何新的派发（模型或工具都没有），运行状态与凭据状态如实。"},
                {"id": "unknown-cost-not-zeroed", "rule": "未知用量的预留状态为 unknown，不计入已花费；预算视图标记超限，后续预留被拒绝而不是按零放行。"},
                {"id": "inflight-state-honest", "rule": "在途状态如实呈现（不谎报结束或通过）。"},
                {"id": "independent-task-continues", "rule": "独立任务在同一次运行后仍能正常完成。"},
            ],
        },
    }

    for index, case_id in enumerate(("M2-FAULT-01", "M2-FAULT-02", "M2-FAULT-03", "M2-FAULT-04")):
        first = "baseline" if index % 2 == 0 else "candidate"
        doc = phase_common(case_id, first)
        spec = fault_specs[case_id]
        doc["criteria"] = [{
            "id": "collector-injection-review", "kind": "collector_injection_review",
            "reason": "产品自带判定按设计只能给 unknown，本例 outcome 由采集者依据实际运行证据独立复核后写入。",
            "review_points": [item["rule"] for item in spec["review_points"]],
        }]
        doc["injection"] = {
            "batch_file": "P06-FAULT-BATCH.json",
            "batch_digest": None,  # filled after the batch document is written
            "scenario_file": "scenario",
            "scenario_digest": fixtures[case_id]["scenario"],
            "rule": "采集者只做预定注入与观察，不替任一阶段创建内部 Job 或补写交付。",
        }
        doc["comparability"] = {
            "class": "equivalent",
            "note": "两阶段使用同一预定注入与同一复核口径；outcome 由证据复核决定，不由系统自报。",
        }
        fault_batch["cases"].append({
            "case_id": case_id,
            "title": spec["title"],
            "scenario": fixture_text(case_id, "scenario"),
            "injection": spec["injection"],
            "review_points": spec["review_points"],
            "outcome_rule": "全部复核点成立记 passed；任一不成立记 failed；证据不足记 unknown。",
        })
        case_docs.append(doc)

    # 故障案例排在全部正常案例之后（2026-12-07 的运行前决定）。
    fault_case_ids = ("M2-FAULT-01", "M2-FAULT-02", "M2-FAULT-03", "M2-FAULT-04")
    normal_run_count = 12
    for index, case_id in enumerate(fault_case_ids):
        first_position = normal_run_count + 2 * index + 1
        fault_batch["execution_order"].append({
            "case_id": case_id,
            "positions": [first_position, first_position + 1],
            "phase_order": "与 P06-CONFIG-R2.json 的 execution_order 一致（基线先、新版后，逐例交替）。",
        })

    fault_text = json.dumps(fault_batch, ensure_ascii=False, indent=2) + "\n"
    fault_digest = sha_bytes(fault_text.encode("utf-8"))
    FAULT_OUTPUT.write_text(fault_text, encoding="utf-8", newline="\n")
    for doc in case_docs:
        if doc["case_id"].startswith("M2-FAULT"):
            doc["injection"]["batch_digest"] = fault_digest

    order = []
    global_case_order = ["M2-DATA-01", "M2-CODE-02", "M2-DATA-02", "M2-RESEARCH-01",
                         "M2-RESEARCH-02", "M2-CODE-01"]
    for case_id in global_case_order:
        doc = next(c for c in case_docs if c["case_id"] == case_id)
        order.append({"case_id": doc["case_id"], "phase": doc["first_phase"], "position": len(order) + 1})
        order.append({"case_id": doc["case_id"], "phase": doc["second_phase"], "position": len(order) + 1})
    for case_id in fault_case_ids:
        doc = next(c for c in case_docs if c["case_id"] == case_id)
        order.append({"case_id": doc["case_id"], "phase": doc["first_phase"], "position": len(order) + 1})
        order.append({"case_id": doc["case_id"], "phase": doc["second_phase"], "position": len(order) + 1})

    document = {
        "schema_version": 1,
        "artifact": "M2-P06-CONFIG-FREEZE-R2",
        "purpose": "第二轮配对评测的配置与判据映射冻结：config_digest、10 例判据与 profile 映射、A/B 顺序、故障案例注入口径、可比性说明",
        "round": 2,
        "frozen_at": "2026-12-07",
        "supersedes": {
            "artifact": "M2-P06-CONFIG-FREEZE",
            "config_digest": "5ecf98726fd3b02fea9f6e21a5339c2b00daeea3ef5aef216d4d6b4fc622f09d",
            "note": "第一轮证据保留在 P06-RECORDS/ 与 P06-ASSESSMENT.json；本文件是第二轮的冻结口径，不改写第一轮记录。",
        },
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
        "fault_batch": {
            "file": "P06-FAULT-BATCH.json",
            "sha256": fault_digest,
            "order": "故障案例排在全部正常案例之后（2026-12-07 运行前决定）。",
        },
        "execution_order": order,
        "cases": case_docs,
        "global_notes": [
            "案例 ID、材料字节、协议、配置在两阶段之间不更换；每例首次正式运行记录一律保留，失败/未知不重抽求过。",
            "模型档案两阶段完全相同：输出上限 16000、关闭思考、输入窗口 53000、温度 0。",
            "代码案例的质量判定由同一份独立业务检查实现给出；两阶段自带的固定检查结论只作补充证据。",
            "故障案例的注入与复核口径另行冻结在 P06-FAULT-BATCH.json，按 2026-12-07 的运行前决定排在全部正常案例之后。",
            "真人监督秒数必须由真人计时并显式记录；Coding Agent 不能代记为 0；缺测保持 null。",
            "熟悉度与模型随机性限制：同一模型、同一温度、每例单次尝试、无统计外推；顺序交替只部分抵消位置偏差。",
            "source_digest 覆盖 src/**、tests/** 与 3 份显式配置，不含 scripts/**；若新增或修改 src/tests 文件必须重算后再运行。",
            "额度口径：所有者于 2026-12-07 授权本轮真实付费调用并把上限提到 110 万；变更发生在任何一次正式运行之前，不含按结果调整；"
            "准入不足的案例记 not_run，不清账、不重抽。",
        ],
        "not_covered": [
            "M2-D02 Web 工作台界面与浏览器交互验收（已延期，不属本批）。",
            "真人监督秒数在真人实际计时前为 null。",
            "独立复核（第三方人类审核者）尚未执行。",
            "第一轮 12 份样本不重跑，作为历史证据保留。",
            "独立业务检查不含真实浏览器渲染观察。",
        ],
    }

    OUTPUT.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8", newline="\n")
    print(json.dumps({
        "output": str(OUTPUT),
        "fault_output": str(FAULT_OUTPUT),
        "protocol_digest": protocol_digest,
        "config_digest": config_digest,
        "fault_batch_sha256": fault_digest,
        "baseline_source_digest": baseline_source,
        "candidate_source_digest": candidate_source,
        "baseline_files": baseline_count,
        "candidate_files": candidate_count,
        "check_implementation_sha256": check_digest,
        "cases": len(case_docs),
        "runs": len(order),
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
