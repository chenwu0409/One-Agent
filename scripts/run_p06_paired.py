"""Drive the frozen M2-P06 paired evaluation: baseline and candidate phases in the frozen order.

Each case-phase runs in its own process with its own product root (baseline = frozen pre-change
copy, candidate = current worktree) and writes one append-only record. The ledger stops admission
when the batch cap or the authorized ceiling would be exceeded; remaining cases stay not_run.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p06_ledger

REPO = Path(__file__).resolve().parents[1]
PLAN_PATH = REPO / "docs/eval/one-agent-upgrade/M2/P06-CONFIG.json"
FROZEN = Path(r"C:\Users\<user>\Documents\Codex\oneagent-eval\m2-baseline-19eaf66375634aeab0a429b66dee8d1f\frozen")
BASELINE_COMMIT = "18d0233"
RECORDS_DIR = REPO / "docs/eval/one-agent-upgrade/M2/P06-RECORDS"
PYTHON = str(REPO / ".venv/Scripts/python.exe")


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def git_blob(rev: str, rel: str) -> bytes:
    return subprocess.run(["git", "-C", str(REPO), "cat-file", "blob", f"{rev}:{rel}"],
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
    body = "".join(f"{rel}\t{sha_bytes((root / rel).read_bytes())}\n" for rel in listing).encode("utf-8")
    return sha_bytes(body), len(listing)


def prepare_baseline(run_home: Path) -> Path:
    """Materialize a runnable baseline product root without touching the frozen copy."""
    target = run_home / "baseline-product"
    if target.exists():
        shutil.rmtree(target)
    (target / "config").mkdir(parents=True)
    shutil.copytree(FROZEN / "src", target / "src")
    if (FROZEN / "tests").is_dir():
        shutil.copytree(FROZEN / "tests", target / "tests")
    for rel in ("config/budgets.yaml", "config/sandbox.yaml", "config/maef.yaml",
                "pyproject.toml", "requirements.lock.txt"):
        shutil.copy2(FROZEN / rel, target / rel)
    for rel in ("config/models.yaml", "config/eval.yaml", "config/tenants.yaml",
                "config/redact.yaml", "config/scenarios.yaml", "config/mcp.yaml"):
        (target / rel).write_bytes(git_blob(BASELINE_COMMIT, rel))
    return target


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0, help="stop after N case-phase runs")
    parser.add_argument("--only", default="", help="comma separated case ids to run")
    parser.add_argument("--run-home", default="")
    parser.add_argument("--batch-cap", type=int, default=0,
                        help="0 = use the frozen batch cap from P06-CONFIG.json")
    args = parser.parse_args()

    plan = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
    run_home = Path(args.run_home) if args.run_home else (
        Path.home() / "Documents/Codex/oneagent-eval" / ("m2-p06-" + os.urandom(6).hex()))
    run_home.mkdir(parents=True, exist_ok=True)
    RECORDS_DIR.mkdir(parents=True, exist_ok=True)

    frozen_ledger = plan["config_manifest"]["resources"]["ledger"]
    spend = p06_ledger.load()
    spent_total = p06_ledger.spent_tokens(spend)
    # 口径：carried 是本批开始前承接的累计（冻结值 229428），ceiling 是总上限 500000；
    # batch_cap 是本批的完整额度（冻结值 270572），batch_used 是本批已花。
    # 两者等价地约束准入：carried + 本批已花 + 本批新花 <= ceiling。
    carried = int(spend["opening_carried_tokens"])
    ceiling = int(spend["ceiling_total_tokens"])
    # batch_cap 是本批的完整额度（冻结值）；batch_used 是本批已花。
    # 子进程按 batch_used + 本阶段新增 + 预留 与 batch_cap 比较；
    # 累计上限按 carried(承接) + batch_used + 本阶段新增 + 预留 与 ceiling 比较。
    # 两者等价，因为冻结的 batch_cap 恰为 ceiling 减承接值。
    batch_cap = args.batch_cap or int(frozen_ledger["batch_token_cap"])
    args.batch_cap = batch_cap
    # 传下去的 carried 是"本阶段开始前已消耗的累计"（承接值 + 本批已花），
    # 配合 ceiling 做累计上限准入；batch_used 单独约束本批额度。
    args.carried = carried
    args.ceiling = ceiling

    baseline_root = prepare_baseline(run_home)
    baseline_digest, baseline_count = source_digest(baseline_root)
    candidate_digest, candidate_count = source_digest(REPO)
    ledger = {
        "schema_version": 1,
        "run_home": str(run_home),
        "baseline_product_root": str(baseline_root),
        "baseline_source_digest": baseline_digest,
        "candidate_source_digest": candidate_digest,
        "baseline_files": baseline_count,
        "candidate_files": candidate_count,
        "protocol_digest": plan["protocol_digest"],
        "config_digest": plan["config_digest"],
        "carried": carried,
        "ceiling": ceiling,
        "batch_cap": batch_cap,
        "batch_used": p06_ledger.spent_tokens(spend),
        "runs": [],
        "started_at": time.time(),
    }
    if baseline_digest != plan["source_digest"]["baseline"]:
        print(json.dumps({"status": "baseline_source_digest_mismatch",
                          "expected": plan["source_digest"]["baseline"], "actual": baseline_digest},
                         ensure_ascii=False))
        return 2
    if candidate_digest != plan["source_digest"]["candidate"]:
        print(json.dumps({"status": "candidate_source_digest_mismatch",
                          "expected": plan["source_digest"]["candidate"], "actual": candidate_digest},
                         ensure_ascii=False))
        return 3

    def save():
        (run_home / "ledger.json").write_text(json.dumps(ledger, ensure_ascii=False, indent=2),
                                              encoding="utf-8", newline="\n")

    save()
    order = plan["execution_order"]
    if args.only:
        wanted = {item.strip() for item in args.only.split(",") if item.strip()}
        order = [item for item in order if item["case_id"] in wanted]
    if args.limit:
        order = order[:args.limit]

    for item in order:
        case_id, phase = item["case_id"], item["phase"]
        target = RECORDS_DIR / f"{case_id}-{phase}.json"
        if target.exists():
            ledger["runs"].append({"case_id": case_id, "phase": phase, "status": "already_recorded",
                                   "record": str(target)})
            save()
            continue
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        if phase == "baseline":
            env["PYTHONPATH"] = str(baseline_root / "src")
        else:
            env.pop("PYTHONPATH", None)
        command = [PYTHON, str(REPO / "scripts/evaluate_p06_paired.py"), "--case", case_id,
                   "--phase", phase, "--run-home", str(run_home), "--batch-used",
                   str(ledger["batch_used"]), "--batch-cap", str(args.batch_cap),
                   "--carried", str(args.carried), "--ceiling", str(args.ceiling)]
        started = time.time()
        completed = subprocess.run(command, env=env, cwd=str(REPO), capture_output=True, text=True,
                                   encoding="utf-8", errors="replace")
        record_path = run_home / "records" / f"{case_id}-{phase}.json"
        entry = {"case_id": case_id, "phase": phase, "exit_code": completed.returncode,
                 "elapsed_seconds": round(time.time() - started, 3),
                 "stdout_tail": completed.stdout[-2000:], "stderr_tail": completed.stderr[-2000:]}
        if record_path.exists():
            record = json.loads(record_path.read_text(encoding="utf-8"))
            entry["status"] = record.get("status")
            entry["new_tokens"] = record.get("new_tokens")
            entry["observation"] = record.get("observation")
            shutil.copy2(record_path, target)
            entry["record"] = str(target)
            spent = int(record.get("new_tokens") or 0)
            ledger["batch_used"] += spent
            ledger_entry = p06_ledger.append(
                spend, case_id=case_id, phase=phase, tokens=spent,
                kind="formal" if record.get("status") == "recorded" else "incomplete",
                record=str(target),
                note=f"status={record.get('status')}")
            p06_ledger.save(spend)
        else:
            entry["status"] = "no_record"
        ledger["runs"].append(entry)
        save()
        print(json.dumps({"case": case_id, "phase": phase, "status": entry.get("status"),
                          "new_tokens": entry.get("new_tokens"),
                          "batch_used": ledger["batch_used"]}, ensure_ascii=False), flush=True)

    ledger["ended_at"] = time.time()
    save()
    print(json.dumps({"status": "finished", "batch_used": ledger["batch_used"],
                      "runs": [{"case": r["case_id"], "phase": r["phase"], "status": r.get("status"),
                                "tokens": r.get("new_tokens")} for r in ledger["runs"]]},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
