"""Disposable localhost UI test: explicit synthetic models and material only."""
from pathlib import Path
import sys
import tempfile
import socket

import pytest
import uvicorn

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tests"))
from test_semantic_review_input import material
from test_semantic_review_jobs import grant,response
from apcore.fake import ScriptedChatModel
from apcore.tasks.models import RunStatus
from apcore.verification import review_jobs

patch = pytest.MonkeyPatch()
base = Path(tempfile.mkdtemp(prefix="oneagent-semantic-ui-"))
store,initial,_,root,_,spec = material.__wrapped__(base,patch)
for title in ("语义评审离线未知演练","语义评审实际接口演练（脚本模型）"):
    task = store.create_task(title,spec,project_id=initial.project_id)
    run = store.create_run(task.task_id,task.current_revision_id,"test")
    store.finish_run(store.claim_run(run.run_id,"preview",60),RunStatus.ENDED)
approval = grant()
original = review_jobs.run_review_job
synthetic = ScriptedChatModel(script=[response()])

def controlled_run(store,job_id):
    job = review_jobs.get_review_job(store,job_id)
    before = synthetic.cursor
    result = original(store,job_id,model_factory=None if job.dry else lambda _:synthetic)
    if synthetic.cursor != before:
        (base/"synthetic-model-calls.txt").write_text(str(synthetic.cursor),encoding="utf-8")
    return result

patch.setattr(review_jobs,"run_review_job",controlled_run)
print("SYNTHETIC_HOME",base,flush=True)
from apcore.api import app
listener = socket.socket()
listener.bind(("127.0.0.1",0))
print("SYNTHETIC_URL http://127.0.0.1:"+str(listener.getsockname()[1]),flush=True)
uvicorn.Server(uvicorn.Config(app,log_level="warning")).run(sockets=[listener])
