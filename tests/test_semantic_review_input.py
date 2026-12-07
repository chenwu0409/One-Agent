import pytest

from apcore import projects
from apcore.criteria import ArtifactRequirement, SemanticReview, IndependentReview
from apcore.tasks.models import RevisionSpec, SourceRef, RunStatus
from apcore.tasks.store import TaskStore, Conflict
from apcore.verification.artifacts import capture, check
from apcore.verification.delivery import create_delivery, DeliverySpec, accept_delivery
from apcore.verification.semantic_input import load_review_input


@pytest.fixture
def material(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path / "home"))
    root = tmp_path / "project"
    root.mkdir()
    (root / "report.txt").write_text("Total is 30.50.",encoding="utf-8")
    project = projects.create_project(name="synthetic review",root=str(root))
    method = SemanticReview(id="criterion-1",rubric=("Match the given total",),source_ids=("ledger",))
    spec = RevisionSpec(request_text="Summarize the provided ledger",objective="Correct summary",criteria=("Summary agrees with ledger",),
        source_refs=(SourceRef(source_id="ledger",location="user excerpt",excerpt="Total: 30.50"),),
        required_checks=(ArtifactRequirement(path="report.txt",criterion=method),))
    store = TaskStore()
    task = store.create_task("review",spec,project_id=project.id)
    run = store.create_run(task.task_id,task.current_revision_id,"test")
    store.finish_run(store.claim_run(run.run_id,"test",60),RunStatus.ENDED)
    return store,task,run,root,method,spec


def test_load_reads_actual_file_not_execution_summary_and_stable_capture_identity(material):
    store,task,run,root,method,_ = material
    workspace, actual = load_review_input(store,run.run_id,"criterion-1")
    assert workspace == root.resolve()
    assert actual.artifact_text == "Total is 30.50." and actual.sources[0].excerpt == "Total: 30.50"
    assert actual.method == method and actual.task_id == task.task_id
    _, recaptured = load_review_input(store,run.run_id,"criterion-1")
    assert actual.artifact.artifact_id != recaptured.artifact.artifact_id
    assert actual.manifest_digest() == recaptured.manifest_digest()
    (root / "report.txt").write_text("Total is 3000.",encoding="utf-8")
    _, changed = load_review_input(store,run.run_id,"criterion-1")
    assert changed.manifest_digest() != actual.manifest_digest()


@pytest.mark.parametrize("raw", [b"x" * 65537,b"\xff\xfe\x00\x00"])
def test_large_or_nontext_artifact_is_not_silently_truncated(material,raw):
    store,_,run,root,_,_ = material
    (root / "report.txt").write_bytes(raw)
    with pytest.raises(Conflict):
        load_review_input(store,run.run_id,"criterion-1")


def test_missing_declared_source_rejected_before_saving_task(material):
    _,_,_,_,_,spec = material
    with pytest.raises(ValueError):
        RevisionSpec.model_validate({**spec.model_dump(),"source_refs":[]})


def test_new_method_without_independent_job_cannot_pass_or_weaken_old_review(material):
    store,_,run,root,method,_ = material
    delivery = create_delivery(store,run.run_id,root,(DeliverySpec(path="report.txt",criteria=(method,)),))
    assert delivery.check_basis == "revision_bound" and delivery.checks[0].verdict == "unknown"
    with pytest.raises(Conflict):
        accept_delivery(store,delivery.delivery_id,delivery.manifest_digest,root,"owner")
    old = check(root,capture(root,"report.txt"),IndependentReview(id="criterion-1",reason="Need independent review"))
    assert old.verdict == "unknown" and old.checker_version == "independent-review-unavailable-v1"


def test_old_revision_cannot_supply_new_review_input(material):
    store,task,run,_,_,spec = material
    store.revise(task.task_id,task.current_revision_id,spec)
    with pytest.raises(Conflict):
        load_review_input(store,run.run_id,"criterion-1")
