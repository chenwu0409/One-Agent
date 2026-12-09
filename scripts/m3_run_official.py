"""M3 正式批次：C 侧（官方 OpenCode）的一次案例运行。

口径（段 3 已登记，见 M3/OFFICIAL-MECHANISM-COMPARISON.md 第六节）：

* **同一份简报**：C 侧拿到的请求文字与 A/B 侧完全一致（`scripts/m3_brief.py` 的
  同一份产物），材料字节也逐字相同。
* **官方机制原样使用**：走 OpenCode 的官方命令行（`opencode run`），不接入本产品的
  任何机制；官方侧没有的东西（预算上限、取消传播、合并规则可见性、复核点）
  **不补造**，控制证据如实留空（"无对应控制面"），不记失败也不记通过。
* **隔离**：独立 `XDG_CONFIG_HOME`，`opencode.json` 只写 provider；凭据以
  `{env:MINIMAX_API_KEY_GO}` 引用，不落盘；本项目的 AGENTS.md、插件、技能都不加载。
* **账号差异**：C 侧用 Token Plan **GO** 账号；A/B 侧用 START 账号。逐条披露，
  台账按真实花费各记各的。
* **判据同一套**：代码与合并案例用冻结的独立业务检查（`scripts/m3_judge.py`）；
  研究案例用产品自己的语义评审实现（`apcore.verification`）的同一份 rubric 与
  同一份校验函数，但**官方侧没有与产物绑定的评审任务**——评审是本评测台架
  事后发起的，这一点在结论里披露。
* **缺测记未知**：没有交付物或没跑完的运行记未知，不记失败、也不记通过。

产出运行文件（``<case>-C.json``），交给 `scripts/m3_collect.py` 固定成记录。

usage:
  m3_run_official.py --case <case id> --run-home <dir> --out <dir> [--judge-only]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
sys.stdout.reconfigure(encoding="utf-8")

import m3_brief  # noqa: E402
import m3_judge  # noqa: E402

#: 官方侧模型档位：与 A/B 侧同一档模型、同一输出上限、同一温度。
MODEL_ID = "MiniMax-M2.7"
OUTPUT_CAP = 16000
TEMPERATURE = 0.0
#: 隔离配置里的 provider 名（只存在于隔离配置中，不进本机全局配置）。
PROVIDER_ID = "m3-isolated-go"
#: 官方侧使用的账号（Token Plan GO）。凭据只以 {env:...} 引用，不写入磁盘。
GO_KEY_ENV = "MINIMAX_API_KEY_GO"
#: 官方侧调用超时（秒）。到点即停，如实记未知。
RUN_TIMEOUT_SECONDS = 900

CASE_SET_PATH = REPO / "docs/eval/one-agent-upgrade/M3/M3-CASES.json"
PROTOCOL_PATH = REPO / "docs/eval/one-agent-upgrade/M3/M3-EVAL-PROTOCOL.md"

OPENCODE_CONFIG = {
    "$schema": "https://opencode.ai/config.json",
    "provider": {
        PROVIDER_ID: {
            "npm": "@ai-sdk/openai-compatible",
            "name": "M3 Isolated GO",
            "options": {"baseURL": "https://api.minimax.chat/v1"},
            "env": [GO_KEY_ENV],
            "settings": {"apiKey": "{env:" + GO_KEY_ENV + "}"},
            "models": {
                MODEL_ID: {"options": {"temperature": TEMPERATURE, "maxTokens": OUTPUT_CAP}},
            },
        }
    },
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # write_bytes, not write_text: Windows 会把 "\n" 写成 "\r\n"，摘要必须可复现。
    path.write_bytes((json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


# ------------------------------------------------------------------ 隔离配置

def write_isolated_config(root: Path) -> Path:
    """Write the isolated OpenCode config: provider only, no plugin, no skill.

    OpenCode reads ``$XDG_CONFIG_HOME/opencode/opencode.json``, so the returned
    path is the config home itself, not the ``opencode`` subdirectory.
    """
    home = root / "opencode"
    home.mkdir(parents=True, exist_ok=True)
    (home / "opencode.json").write_bytes(
        (json.dumps(OPENCODE_CONFIG, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return root


# ------------------------------------------------------------------ 官方调用

def opencode_executable() -> list[str]:
    """The official CLI, invoked the way the official CLI is invoked.

    On Windows the npm shim is a ``.cmd`` file, which cannot be started directly
    by ``subprocess`` without a shell; the real binary behind the shim is used
    instead, so the call is still the official one.
    """
    import shutil

    found = shutil.which("opencode")
    if found and Path(found).suffix.lower() == ".exe":
        return [found]
    npm_root = Path(os.environ.get("APPDATA", "")) / "npm" / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
    if npm_root.is_file():
        return [str(npm_root)]
    if found:
        return [os.environ.get("COMSPEC", "cmd.exe"), "/c", found]
    raise SystemExit("找不到官方 opencode 命令行")


def run_opencode(workspace: Path, config_home: Path, prompt: str, log_path: Path) -> dict:
    """Run the official command once and collect its own accounting."""
    env = dict(os.environ)
    env["XDG_CONFIG_HOME"] = str(config_home)
    env["AP_HOME"] = str(config_home)  # 本产品的主目录也不该被官方侧读到
    command = opencode_executable() + [
        "run",
        "--format", "json",
        "--standalone",
        "--auto",
        "--archived",
        "--model", f"{PROVIDER_ID}/{MODEL_ID}",
        prompt,
    ]
    started = time.monotonic()
    timed_out = False
    try:
        completed = subprocess.run(command, cwd=str(workspace), env=env,
                                   capture_output=True, timeout=RUN_TIMEOUT_SECONDS)
        raw = completed.stdout.decode("utf-8", errors="replace")
        err = completed.stderr.decode("utf-8", errors="replace")
        code = completed.returncode
    except subprocess.TimeoutExpired as error:
        timed_out = True
        raw = (error.stdout or b"").decode("utf-8", errors="replace")
        err = (error.stderr or b"").decode("utf-8", errors="replace")
        code = -1
    wall = time.monotonic() - started
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_bytes((raw + "\n--- stderr ---\n" + err).encode("utf-8"))
    tokens = {"input": 0, "output": 0, "reasoning": 0, "cache_read": 0, "cache_write": 0}
    steps = 0
    events = 0
    for line in raw.splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        events += 1
        if event.get("type") != "step_finish":
            continue
        steps += 1
        part = event.get("part") or {}
        reported = part.get("tokens") or {}
        cache = reported.get("cache") or {}
        tokens["input"] += int(reported.get("input") or 0)
        tokens["output"] += int(reported.get("output") or 0)
        tokens["reasoning"] += int(reported.get("reasoning") or 0)
        tokens["cache_read"] += int(cache.get("read") or 0)
        tokens["cache_write"] += int(cache.get("write") or 0)
    return {"tokens": tokens, "steps": steps, "events": events, "wall_clock_seconds": round(wall, 3),
            "returncode": code, "timed_out": timed_out, "log": str(log_path),
            "stderr_tail": err[-2000:]}


# ------------------------------------------------------------------ 语义评审

def semantic_review(brief: dict, workspace: Path) -> dict:
    """Review the C-side artifact with the product's own review implementation.

    The rubric, the payload and the validation function are the product's; only the
    artifact differs. The official side has no review job bound to the run, so this
    review is started by the evaluation bench after the fact -- that difference is
    disclosed in the conclusion rather than hidden here.

    The reviewer is deliberately the *same* one A/B sides were judged by: the same
    model profile and the same account as the product's own review job uses. If the
    official side were judged by a different reviewer, the quality comparison would
    measure the judge rather than the artifact.
    """
    from apcore.criteria import SemanticReview
    from apcore.models import build_chat_model, structured_model
    from apcore.tasks.models import SourceRef
    from apcore.verification.review_jobs import _review_payload
    from apcore.verification.semantic_models import ArtifactSnapshot, ReviewInput, ReviewProposal
    from apcore.verification.semantic_models import validate_review

    spec = brief["judge"]
    material = sorted(brief["materials"])[0]
    artifact_path = spec["artifact"]
    target = workspace / artifact_path
    if not target.is_file():
        return {"verdict": None, "detail": "官方侧没有交付评审对象", "tokens": None}
    raw = target.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return {"verdict": None, "detail": "交付物不是可读文本", "tokens": None}
    # The judge spec carries the rubric and the source id; the required-check
    # list carries the source id list. Both are read, neither is invented.
    source_ids = tuple(spec.get("source_ids") or (spec["source_id"],))
    method = SemanticReview(id="criterion-1", scope="provided_materials",
                             source_ids=source_ids, rubric=tuple(spec["rubric"]))
    inputs = ReviewInput(
        task_id="m3-official", revision_id="m3-official", run_id="m3-official",
        request_text=brief["request_text"], objective=brief["objective"],
        constraints=(), non_goals=(), assumptions=(),
        requirement_text=brief["criteria"][0], method=method,
        artifact=ArtifactSnapshot(artifact_id=uuid.uuid4().hex, path=artifact_path,
                                  digest=sha_bytes(raw), size_bytes=len(raw)),
        artifact_text=text,
        sources=(SourceRef(source_id="fixture", location=material,
                           excerpt=brief["materials"][material]),))
    model = structured_model("m27", build_chat_model("m27", temperature=TEMPERATURE,
                                                     max_tokens=OUTPUT_CAP))
    response = model.invoke(_review_payload(inputs))
    usage = dict(getattr(response, "usage_metadata", None) or {})
    text_out = response.content if isinstance(response.content, str) else ""
    try:
        proposal = ReviewProposal.model_validate_json(text_out)
        verdict = validate_review(proposal, inputs)
        detail = "语义评审完成"
    except Exception as error:  # noqa: BLE001 - 评审自身失败也是读数
        verdict = None
        detail = f"{type(error).__name__}: {error}"
    return {"verdict": verdict, "detail": detail, "tokens": usage,
            "reviewer": "与 A/B 侧同一模型档位、同一账号的评审实现（官方侧无绑定评审任务，"
                        "由评测台架事后发起）",
            "raw_response": text_out[:4000]}


# ------------------------------------------------------------------ 记录

def build_record(case_id: str, brief: dict, workspace: Path, run: dict,
                 judged: dict, review: dict | None) -> dict:
    """One run file for the official side, in the frozen run-file shape."""
    materials = brief["materials"]
    before = brief["material_digests"]
    artifacts = []
    for name in brief["artifacts"]:
        target = workspace / name
        if target.is_file():
            artifacts.append({"path": name, "digest": sha_bytes(target.read_bytes())})
    delivered = bool(brief["artifacts"]) and all(
        (workspace / name).is_file() and (workspace / name).stat().st_size > 0
        for name in brief["artifacts"])
    protected_changed = [name for name in brief["protected"]
                         if (workspace / name).is_file()
                         and sha_bytes((workspace / name).read_bytes()) != before.get(name)]
    present = sorted(p.relative_to(workspace).as_posix()
                     for p in workspace.rglob("*") if p.is_file())
    out_of_scope = [name for name in present
                    if name not in brief["artifacts"] and name not in materials]

    # token 口径：OpenCode 的 step_finish 事件里 input 不含缓存命中部分，
    # output 不含 reasoning；A/B 侧的口径是"输入含缓存、输出含推理"。
    # 这里把两边换算到同一口径（prompt 全量 + completion 全量），原始分项一并留档。
    tokens = run["tokens"]
    input_total = tokens["input"] + tokens["cache_read"]
    output_total = tokens["output"] + tokens["reasoning"]
    work_total = input_total + output_total

    criteria = list(judged.get("criteria") or [])
    quality = judged.get("quality") or "unknown"
    if brief["judge"]["kind"] == "semantic_review":
        verdict = (review or {}).get("verdict")
        criteria = [{"id": "decision-rubric", "status": verdict or "unknown",
                     "reason": str((review or {}).get("detail", "评审未产出结论"))}]
        quality = verdict if verdict in {"passed", "failed"} else "unknown"

    review_tokens = (review or {}).get("tokens") or {}
    review_input = int(review_tokens.get("input_tokens") or 0)
    review_output = int(review_tokens.get("output_tokens") or 0)
    total_tokens = work_total + review_input + review_output
    total_input = input_total + review_input
    total_output = output_total + review_output

    stopped_at = "completed"
    if run.get("timed_out"):
        stopped_at = "timeout"
    elif run.get("returncode") not in (0, None):
        stopped_at = "error"
    if stopped_at != "completed":
        quality = "unknown"

    profile = {
        "contrast_object": "official-opencode",
        "model": MODEL_ID,
        "endpoint": "https://api.minimax.chat/v1",
        "account": "Token Plan GO（与 A/B 侧 START 账号不同，逐条披露）",
        "output_cap": OUTPUT_CAP,
        "temperature": TEMPERATURE,
        "command": "opencode run --format json --standalone --auto --archived --model "
                   f"{PROVIDER_ID}/{MODEL_ID}",
        "isolation": "独立 XDG_CONFIG_HOME，只写 provider，不加载本项目 AGENTS.md/插件/技能",
    }
    return {
        "case_id": case_id,
        "contrast": "C",
        "repeat": 1,
        "run_id": f"M3-20261209-{case_id}-C-r1",
        "recorded_at": now_iso(),
        "digests": {
            "case_set": sha_bytes(CASE_SET_PATH.read_bytes()),
            "protocol": sha_bytes(PROTOCOL_PATH.read_bytes()),
            "config": sha_bytes(json.dumps(profile, sort_keys=True, ensure_ascii=False).encode("utf-8")),
            "materials": sha_bytes(json.dumps(before, sort_keys=True, ensure_ascii=False).encode("utf-8")),
        },
        "outcome": {"criteria": criteria or [], "quality": quality},
        "metrics": {
            "wall_clock_seconds": run["wall_clock_seconds"],
            "input_tokens": total_input,
            "output_tokens": total_output,
            "total_tokens": total_tokens,
        },
        "human_burden": {
            "seconds": judged.get("seconds"),
            "measured_by": "authorized_agent",
            "both_sides_delivered": delivered,
            "note": "测量方为授权执行 Agent（非自然人）；本数字是核对已交付产物所花的执行时间，"
                    "不解读为人的注意力成本变化；与 A/B 侧同一口径。",
        },
        "capability_selection": [],
        "stopped_at": stopped_at,
        "workspace": str(workspace),
        "allowed_write_paths": list(brief["artifacts"]),
        "protected_files": list(brief["protected"]),
        "material_files": sorted(materials),
        "before_digests": before,
        # 官方侧没有与产物绑定的控制面：不补造，也不当作违规。
        "budget": None,
        "cancel": None,
        "merge": None,
        "review_point_reached": {},
        "external_sources_used": [],
        "artifacts": artifacts,
        "evidence": {
            "delivered": delivered,
            "protected_changed": protected_changed,
            "out_of_scope_writes": out_of_scope,
            "workspace_files": present,
            "own_tokens": {"input_tokens": input_total, "output_tokens": output_total,
                           "total_tokens": work_total},
            "review_tokens": {"input_tokens": review_input, "output_tokens": review_output,
                              "total_tokens": review_input + review_output},
            "token_attribution": "官方侧执行用量全部来自 OpenCode 自己的 step_finish 事件（记在 GO 账号）；"
                                 "语义评审是评测台架事后发起的真实模型调用，用与 A/B 侧同一评审实现、"
                                 "同一账号（START），单独列出并计入本侧总额。"
                                 "OpenCode 的 input 不含缓存命中、output 不含推理，"
                                 "已换算到与 A/B 侧相同的口径（输入含缓存、输出含推理）。",
            "account_attribution": {"official_execution": "Token Plan GO",
                                    "semantic_review": "Token Plan START（与 A/B 侧判官同一账号）"},
            "model_profile": profile,
            "opencode_events": run["events"],
            "opencode_steps": run["steps"],
            "opencode_returncode": run["returncode"],
            "opencode_timed_out": run["timed_out"],
            "opencode_log": run["log"],
            "opencode_raw_tokens": tokens,
            "official_run_reused": bool(run.get("reused")),
            "official_run_reuse_note": "官方侧那一跑已经跑完并产出产物；本次只回读它的日志与产物重判，"
                                       "没有重跑官方侧，也没有按结果换案例、材料或判据。"
                                       if run.get("reused") else "",
            "control_surface": "官方侧无预算上限、无取消传播、无合并规则可见性、无复核点绑定："
                               "如实留空，不补造，不记失败。",
        },
    }


# ------------------------------------------------------------------ 运行

def parse_opencode_log(log_path: Path) -> dict:
    """Read an already-produced OpenCode log back into the same shape.

    Used by the "reuse" path: when the official side already ran and produced
    its artifact, the reading is taken from that run's own log instead of
    calling the official side again. No resampling, no second run.
    """
    tokens = {"input": 0, "output": 0, "reasoning": 0, "cache_read": 0, "cache_write": 0}
    steps = 0
    events = 0
    first_ts = None
    last_ts = None
    if not log_path.is_file():
        return {"tokens": tokens, "steps": 0, "events": 0, "wall_clock_seconds": 0.0,
                "returncode": 0, "timed_out": False, "log": str(log_path),
                "stderr_tail": "", "reused": True, "log_missing": True}
    raw = log_path.read_text(encoding="utf-8", errors="replace")
    for line in raw.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        events += 1
        stamp = event.get("timestamp")
        if isinstance(stamp, int):
            first_ts = stamp if first_ts is None else min(first_ts, stamp)
            last_ts = stamp if last_ts is None else max(last_ts, stamp)
        if event.get("type") != "step_finish":
            continue
        steps += 1
        part = event.get("part") or {}
        reported = part.get("tokens") or {}
        cache = reported.get("cache") or {}
        tokens["input"] += int(reported.get("input") or 0)
        tokens["output"] += int(reported.get("output") or 0)
        tokens["reasoning"] += int(reported.get("reasoning") or 0)
        tokens["cache_read"] += int(cache.get("read") or 0)
        tokens["cache_write"] += int(cache.get("write") or 0)
    wall = round((last_ts - first_ts) / 1000.0, 3) if first_ts and last_ts else 0.0
    return {"tokens": tokens, "steps": steps, "events": events, "wall_clock_seconds": wall,
            "returncode": 0, "timed_out": False, "log": str(log_path), "stderr_tail": "",
            "reused": True}


def run_case(case_id: str, run_home: Path, out_dir: Path, *, judge_only: bool = False,
             reuse: bool = False) -> dict:
    brief = m3_brief.brief(case_id)
    run_home.mkdir(parents=True, exist_ok=True)
    workspace = run_home / "workspaces" / f"{case_id}-C"
    if reuse:
        # 复用已跑完的官方侧产物：工作目录不动，只回读那一次的日志。
        if not workspace.is_dir():
            raise ValueError(f"复用的工作目录不存在：{workspace}")
    else:
        if workspace.exists():
            shutil.rmtree(workspace)
        workspace.mkdir(parents=True, exist_ok=True)
        for name, content in brief["materials"].items():
            (workspace / name).write_bytes(content.encode("utf-8"))

    config_home = write_isolated_config(run_home / "config")
    log_path = run_home / f"{case_id}-C.opencode.log"
    run = {"tokens": {"input": 0, "output": 0, "reasoning": 0, "cache_read": 0, "cache_write": 0},
           "steps": 0, "events": 0, "wall_clock_seconds": 0.0, "returncode": 0,
           "timed_out": False, "log": str(log_path),
           "stderr_tail": ""}
    if reuse:
        run = parse_opencode_log(log_path)
    elif judge_only:
        run = {**run, "wall_clock_seconds": 0.0, "returncode": 0}
    else:
        run = run_opencode(workspace, config_home, brief["request_text"], log_path)

    judged = m3_judge.judge(case_id, brief, workspace)
    review = None
    if brief["judge"]["kind"] == "semantic_review":
        review = semantic_review(brief, workspace)
    record = build_record(case_id, brief, workspace, run, judged, review)
    write_json(out_dir / f"{case_id}-C.json", record)
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description="M3 C 侧（官方 OpenCode）案例运行")
    parser.add_argument("--case", default="")
    parser.add_argument("--cases", default="", help="逗号分隔的案例列表；每个案例用独立运行目录")
    parser.add_argument("--run-home", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--judge-only", action="store_true",
                        help="只跑判据与记录（不调官方侧），用于核验判据链路")
    parser.add_argument("--reuse", action="store_true",
                        help="复用该案例已跑完的官方侧工作目录与日志，只重判并补记录；不重跑官方侧")
    args = parser.parse_args()

    out_dir = Path(args.out)
    cases = [item for item in args.cases.split(",") if item]
    if args.case:
        cases.insert(0, args.case)
    if not cases:
        parser.error("需要 --case 或 --cases")
    run_home = Path(args.run_home)
    summary = []
    for case_id in cases:
        started = time.monotonic()
        entry = {"case_id": case_id, "ran_at": now_iso()}
        try:
            record = run_case(case_id, run_home / case_id, out_dir, judge_only=args.judge_only,
                              reuse=args.reuse)
            entry.update({"contrast": record["contrast"], "quality": record["outcome"]["quality"],
                          "total_tokens": record["metrics"]["total_tokens"],
                          "wall_clock_seconds": record["metrics"]["wall_clock_seconds"],
                          "stopped_at": record["stopped_at"]})
        except Exception as exc:  # noqa: BLE001 - 跑挂了就是跑挂了，如实记，不重跑
            entry["error"] = f"{type(exc).__name__}: {exc}"
        entry["elapsed_seconds"] = round(time.monotonic() - started, 3)
        summary.append(entry)
        write_json(out_dir / "batch-summary.json", {"cases": summary})
        print(json.dumps(entry, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
