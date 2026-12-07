"""Disposable UI fixture: an explicit offline scripted repair, never a real model."""
from pathlib import Path
import sys
import tempfile
from datetime import datetime, timedelta, timezone

import pytest
import uvicorn
from langchain_core.messages import AIMessage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import test_repair_planning as fixture
from apcore.tasks import planning_jobs
from apcore.sdk.client import LocalClient
from apcore.tenancy import tenant_scope

patch = pytest.MonkeyPatch()
base = Path(tempfile.mkdtemp(prefix="oneagent-repair-ui-"))
factory = fixture.factory.__wrapped__(base, patch)
store, _, task, run, _, _, _, failed, _ = fixture.failed_case(factory)
fixture.preauth.register(scope=["model.m27", "tool.write_file.*"], max_calls=10,
    expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(), source="界面合成修复演练")
original = planning_jobs._offline_model
def synthetic_model(store, job):
    if job.repair_delivery_id == failed.delivery_id:
        return fixture.ScriptedChatModel(script=[AIMessage(content=fixture.repaired_plan(failed).model_dump_json())])
    return original(store, job)
planning_jobs._offline_model = synthetic_model
print("SYNTHETIC_HOME", base, flush=True)
uvicorn.run(fixture.app, host="127.0.0.1", port=8882, log_level="warning")
