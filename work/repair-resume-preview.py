"""Disposable local preview for explicit reauthorization and cycle resumption."""
from pathlib import Path
import sys
import tempfile

import pytest
import uvicorn

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tests"))
import test_repair_resume as fixture

patch=pytest.MonkeyPatch()
base=Path(tempfile.mkdtemp(prefix="oneagent-repair-resume-ui-"))
factory=fixture.factory.__wrapped__(base,patch)
case,paused=fixture.paused_for_authorization(factory)
fixture.new_tools()
print("SYNTHETIC_HOME",base,flush=True)
uvicorn.run(fixture.app,host="127.0.0.1",port=8883,log_level="warning")
