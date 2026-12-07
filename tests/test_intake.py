import json

import pytest
from langchain_core.messages import AIMessage

from apcore.fake import ScriptedChatModel
from apcore.tasks.intake import SourceRef, interpret


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AP_HOME", str(tmp_path))


def run(gaps=(), raw=None):
    proposal = {"objective":"生成报告", "constraints":["仅使用提供资料"],
                "criteria":["事实可追溯"], "gaps":gaps}
    model = ScriptedChatModel(script=[AIMessage(content=raw if raw is not None else json.dumps(proposal))])
    return interpret("  用户原话保留  ", (SourceRef(source_id="s1", location="input.txt", excerpt="材料"),),
                     model=model, model_key="m27", task_id="intake-test")


@pytest.mark.parametrize("strategy,impact,reversible,assumption,status", [
    ("lookup", "low", True, None, "needs_lookup"),
    ("ask", "high", False, None, "needs_decision"),
    ("assume", "low", True, "先用草稿标题", "draft"),
    ("assume", "high", True, "替用户承诺", "unknown"),
    ("assume", "low", False, "无法撤回", "unknown"),
])
def test_gap_policy(strategy, impact, reversible, assumption, status):
    result = run([dict(question="缺口", strategy=strategy, impact=impact,
                       reversible=reversible, assumption=assumption, source_ids=["s1"])])
    assert result.status == status
    assert result.request_text == "  用户原话保留  "


def test_hallucinated_source_and_malformed_output_fail_closed():
    gap = dict(question="缺口", strategy="lookup", impact="low", reversible=True, source_ids=["invented"])
    assert run([gap]).status == "unknown"
    assert run(raw="完成了").status == "unknown"
    assert run(raw='{"objective":"已授权"}').proposal is None


def test_plain_draft_does_not_imply_execution():
    result = run()
    assert result.status == "draft"
    assert "no execution" in result.detail


def test_draft_persistence_does_not_create_task_or_approval(tmp_path):
    from apcore.tasks.store import TaskStore, NotFound
    import sqlite3

    path = tmp_path / "drafts.sqlite"
    result = run()
    draft = TaskStore(path).save_draft(result)
    assert TaskStore(path).get_draft(draft.draft_id).result == result
    with pytest.raises(NotFound):
        TaskStore(path).get_task(draft.draft_id)
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 0


def test_confirmation_is_idempotent_but_never_starts_execution(tmp_path):
    from apcore.tasks.store import TaskStore, Conflict
    store = TaskStore(tmp_path / "drafts.sqlite")
    draft = store.save_draft(run())
    task = store.confirm_draft(draft.draft_id, "标题", "one")
    assert store.confirm_draft(draft.draft_id, "标题", "one") == task
    assert store.get_revision(task.current_revision_id).request_text == draft.result.request_text
    assert store.events(task.task_id)[-1].object_id == draft.draft_id
    with pytest.raises(Conflict):
        store.confirm_draft(draft.draft_id, "标题", "another")
    assert all(not event.kind.startswith("run.") for event in store.events(task.task_id))


def test_unresolved_draft_cannot_be_confirmed(tmp_path):
    from apcore.tasks.store import TaskStore, Conflict
    store = TaskStore(tmp_path / "drafts.sqlite")
    result = run([dict(question="重大决定", strategy="ask", impact="high", reversible=False)])
    draft = store.save_draft(result)
    with pytest.raises(Conflict):
        store.confirm_draft(draft.draft_id, "标题", "one")


def test_model_check_without_id_gets_only_server_assigned_position_identity():
    from apcore.tasks.intake import _proposal_from_model
    raw={"objective":"report", "constraints":[], "criteria":["opens", "facts"], "gaps":[],
        "required_checks":[{"path":"report.txt","criterion":{"kind":"text_contains","text":"facts"}},
            {"path":"report.txt","criterion":{"kind":"independent_review","reason":"manual review needed"}}]}
    proposal=_proposal_from_model(json.dumps(raw))
    assert tuple(c.criterion.id for c in proposal.required_checks)==("criterion-1","criterion-2")
    assert proposal.required_checks[0].criterion.text=="facts"
    assert proposal.required_checks[1].criterion.reason=="manual review needed"


@pytest.mark.parametrize("ids", [("bad-id","criterion-2"),(None,"criterion-2"),("criterion-1",None)])
def test_explicit_wrong_or_mixed_model_identity_is_never_reassigned(ids):
    from apcore.tasks.intake import _proposal_from_model
    raw={"objective":"report", "constraints":[], "criteria":["one","two"], "gaps":[],
        "required_checks":[{"path":"report.txt","criterion":{"kind":"text_contains","text":"one"}},
            {"path":"report.txt","criterion":{"kind":"text_contains","text":"two"}}]}
    for check,identity in zip(raw["required_checks"],ids):
        if identity is not None: check["criterion"]["id"]=identity
    with pytest.raises(ValueError):
        proposal=_proposal_from_model(json.dumps(raw))
        from apcore.tasks.intake import proposal_spec
        proposal_spec("report",proposal,())


def test_interpret_assigns_missing_check_identity_but_never_repairs_explicit_bad_id():
    proposal = {"objective":"report", "constraints":[], "criteria":["contains facts"], "gaps":[],
        "required_checks":[{"path":"report.txt", "criterion":{"kind":"text_contains", "text":"facts"}}]}
    result = run(raw=json.dumps(proposal))
    assert result.status == "draft"
    assert result.proposal.required_checks[0].criterion.id == "criterion-1"
    proposal["required_checks"][0]["criterion"]["id"] = "report_progress_summary_review"
    assert run(raw=json.dumps(proposal)).status == "unknown"
    proposal["required_checks"][0]["criterion"]["id"] = "criterion-1"
    assert run(raw=json.dumps(proposal)).status == "draft"
    proposal["criteria"].append("another requirement")
    del proposal["required_checks"][0]["criterion"]["id"]
    assert run(raw=json.dumps(proposal)).status == "unknown"


def test_model_schema_pairs_each_statement_with_its_method_without_changing_public_types():
    from apcore.tasks.intake import IntakeProposal, _intake_payload
    canonical = IntakeProposal.model_json_schema()
    prompt = _intake_payload("report", ())[0].content
    generated = json.loads(prompt.split("schema:", 1)[1])
    assert "required_checks" not in generated["properties"]
    pair = generated["properties"]["criteria"]["items"]
    assert pair["required"] == ["statement", "check"]
    assert pair["additionalProperties"] is False
    assert pair["properties"]["statement"] == canonical["properties"]["criteria"]["items"]
    assert pair["properties"]["check"]["anyOf"] == [
        canonical["properties"]["required_checks"]["items"], {"type": "null"}]
    variants = {b["$ref"].rsplit("/", 1)[1] for b in canonical["$defs"]["ArtifactRequirement"]["properties"]["criterion"]["oneOf"]}
    for name, original in canonical["$defs"].items():
        expected = json.loads(json.dumps(original))
        if name in variants:
            del expected["properties"]["id"]
            expected["required"].remove("id")
        assert generated["$defs"][name] == expected
    assert IntakeProposal.model_json_schema() == canonical


def paired_proposal():
    return {"objective":"report", "constraints":[], "gaps":[], "criteria":[
        {"statement":"contains facts", "check":{"path":"report.txt", "criterion":{"kind":"text_contains", "text":"facts"}}},
        {"statement":"facts need independent judgment", "check":{"path":"report.txt", "criterion":{"kind":"independent_review", "reason":"human review required"}}}]}


def test_paired_model_proposal_preserves_statement_method_relationship_and_unknown_methods():
    proposal = paired_proposal()
    result = run(raw=json.dumps(proposal))
    assert result.status == "draft"
    assert result.proposal.criteria == ("contains facts", "facts need independent judgment")
    assert tuple(check.criterion.id for check in result.proposal.required_checks) == ("criterion-1", "criterion-2")
    assert result.proposal.required_checks[0].criterion.text == "facts"
    assert result.proposal.required_checks[1].criterion.reason == "human review required"
    for criterion in proposal["criteria"]:
        criterion["check"] = None
    result = run(raw=json.dumps(proposal))
    assert result.status == "draft"
    assert result.proposal.required_checks == ()


@pytest.mark.parametrize("invalid", ["partial", "dual", "mixed", "unknown_field", "explicit_id", "null_id", "missing_check"])
def test_paired_proposals_never_infer_or_discard_a_missing_relationship(invalid):
    proposal = paired_proposal()
    if invalid == "partial": proposal["criteria"][1]["check"] = None
    elif invalid == "dual": proposal["required_checks"] = []
    elif invalid == "mixed": proposal["criteria"][1] = "another criterion"
    elif invalid == "unknown_field": proposal["criteria"][0]["approved"] = True
    elif invalid == "explicit_id": proposal["criteria"][0]["check"]["criterion"]["id"] = "criterion-1"
    elif invalid == "null_id": proposal["criteria"][0]["check"]["criterion"]["id"] = None
    elif invalid == "missing_check": del proposal["criteria"][0]["check"]
    assert run(raw=json.dumps(proposal)).status == "unknown"


@pytest.mark.parametrize("strategy", ["lookup", "ask", "assume"])
@pytest.mark.parametrize("impact", ["low", "high"])
@pytest.mark.parametrize("reversible", [True, False])
@pytest.mark.parametrize("assumption", [None, "", "  ", "reversible title"])
def test_gap_generated_schema_and_runtime_agree_on_existing_policy(strategy, impact, reversible, assumption):
    from jsonschema import Draft202012Validator
    from apcore.tasks.intake import Gap, _intake_model_schema
    candidate = dict(question="missing policy", strategy=strategy, impact=impact,
                     reversible=reversible, assumption=assumption)
    expected = (impact != "high" or strategy == "ask") and (
        strategy != "assume" or reversible and bool(assumption and assumption.strip()))
    schema = _intake_model_schema()["$defs"]["Gap"]
    assert Draft202012Validator(schema).is_valid(candidate) == expected
    try:
        Gap.model_validate(candidate)
        accepted = True
    except ValueError:
        accepted = False
    assert accepted == expected
