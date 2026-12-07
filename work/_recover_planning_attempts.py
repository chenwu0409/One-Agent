"""Reproduce the driver's post-processing block against the finished run, read-only."""
import json
import os
import traceback
from pathlib import Path

root = Path(r"F:\projects\oneagent")
base = root / "docs/eval/one-agent-upgrade/M1"
report = json.loads((base / "B05-LIVE-PLANNING1.json").read_text(encoding="utf-8"))
os.environ["AP_HOME"] = str(Path(report["runtime_root"]) / "runtime")
os.environ["AP_TRACE"] = "0"
os.environ["AP_MAEF_OFFLINE"] = "1"

from apcore.settings import get_settings
from apcore.tasks.planning_jobs import get_job
from apcore.tasks.proposal_attempts import _attempts
from apcore.tasks.store import TaskStore

get_settings.cache_clear()
store = TaskStore()
ticket = report["ticket"]
outcome = {}
try:
    with store._connection() as conn:
        job = get_job(store, ticket["job_id"])
        attempts = _attempts(conn, job)
    outcome["attempts"] = [a.model_dump(mode="json", exclude={"input_messages", "response_text"})
                            for a in attempts]
    outcome["ok"] = True
except Exception:
    outcome["ok"] = False
    outcome["traceback"] = traceback.format_exc()
print(json.dumps(outcome, ensure_ascii=False, indent=2, default=str))
