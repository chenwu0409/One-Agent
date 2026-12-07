"""Disposable offline browser fixture; no user data or external model calls."""
import importlib.util
from pathlib import Path
import tempfile

import pytest
import uvicorn

spec = importlib.util.spec_from_file_location("automatic_test_fixture", Path(__file__).resolve().parents[1] / "tests/test_automatic_verification.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
patch = pytest.MonkeyPatch()
base = Path(tempfile.mkdtemp(prefix="oneagent-auto-ui-"))
factory = module.factory.__wrapped__(base, patch)
store, _, _, run, _, _ = factory()
module.supervise_once(store, run.run_id, owner="offline-ui-fixture")
method = module.ArtifactRequirement(path="sales.csv", criterion=module.IndependentReview(id="criterion-1", reason="业务含义尚需独立评审"))
store, _, _, run, _, _ = factory(checks=(method,))
module.supervise_once(store, run.run_id, owner="offline-ui-fixture")
print("SYNTHETIC_HOME", base, flush=True)
uvicorn.run(module.app, host="127.0.0.1", port=8881, log_level="warning")
