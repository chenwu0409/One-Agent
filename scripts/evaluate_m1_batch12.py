"""Frozen Intake-only recovery evaluation; --preflight is entirely offline."""
import argparse
from datetime import datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import time
import uuid

CARRIED=72654
HISTORICAL_BASE=25607
CEILING=100000
INPUT_BOUND=20000
OUTPUT_CAP=2500
MODEL_NAME="MiniMax-M2.7-highspeed"
PROTOCOL="docs/eval/one-agent-upgrade/M1/B05-INTAKE-RECOVERY-PROTOCOL.md"


def admission_kind(snapshot,wire_bytes):
    """Conservative gate before entering product modelcall; no ledger mutation."""
    try:
        spent=snapshot["spent"]["total_tokens"];held=snapshot["reserved"]["total_tokens"]
        pending=snapshot["pending_calls"];unknown=snapshot["unknown_calls"]
        if any(type(v) is not int or v<0 for v in (spent,held,pending,unknown)):
            return "control_unavailable"
    except (KeyError,TypeError):return "control_unavailable"
    if pending or unknown:return "control_unavailable"
    if type(wire_bytes) is not int or wire_bytes<0:return "control_unavailable"
    if wire_bytes+512>INPUT_BOUND:return "context_exceeded"
    if spent+held+INPUT_BOUND+OUTPUT_CAP>CEILING-CARRIED:return "budget_exhausted"
    return None


def reconcile_usage(snapshot, phases):
    """Compare independent HTTP receipts with the product ledger, never infer zero."""
    totals={"input_tokens":0,"output_tokens":0,"total_tokens":0,"calls":0}
    for phase in phases:
        requests=phase.get("requests")
        if type(requests) is not int or requests not in (0,1):return False
        if not requests:continue
        usage=phase.get("usage")
        if phase.get("http_status")!=200 or not isinstance(usage,dict):return False
        values=[usage.get(k) for k in ("prompt_tokens","completion_tokens","total_tokens")]
        if any(type(v) is not int or v<0 for v in values) or sum(values[:2])!=values[2]:return False
        for name,value in zip(("input_tokens","output_tokens","total_tokens"),values):totals[name]+=value
        totals["calls"]+=1
    try:
        return (type(snapshot["pending_calls"]) is int and snapshot["pending_calls"]==0
            and type(snapshot["unknown_calls"]) is int and snapshot["unknown_calls"]==0
            and all(type(snapshot["spent"][k]) is int and snapshot["spent"][k]==v for k,v in totals.items()))
    except (KeyError,TypeError):return False


def measure(messages):
    import httpx
    from langchain_openai import ChatOpenAI
    measured={}
    def capture(request):
        measured.update(wire_bytes=len(request.content),request_digest=hashlib.sha256(request.content).hexdigest())
        return httpx.Response(200,json={"id":"zero-network","object":"chat.completion","model":MODEL_NAME,
            "choices":[{"index":0,"message":{"role":"assistant","content":"{}"},"finish_reason":"stop"}],
            "usage":{"prompt_tokens":0,"completion_tokens":0,"total_tokens":0}})
    with httpx.Client(transport=httpx.MockTransport(capture)) as client:
        model=ChatOpenAI(model=MODEL_NAME,api_key="synthetic-measurement",base_url="https://offline.invalid/v1",
            temperature=0,max_tokens=OUTPUT_CAP,max_retries=0,streaming=False,http_client=client)
        model.bind(extra_body={"reasoning_split":True}).invoke(messages)
    return measured


def fingerprints(root,base):
    snapshot=json.loads((base/"B05-FILES.json").read_text(encoding="utf-8"))
    files=set(snapshot["files"]) | {"scripts/evaluate_m1_batch12.py","tests/test_evaluate_m1_batch12.py",PROTOCOL,"requirements.lock.txt","config/models.yaml","config/budgets.yaml"}
    result={}
    for name in sorted(files):
        path=(root/name).resolve()
        if not path.is_relative_to(root):raise RuntimeError("source path escaped repository")
        result[name]=hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--preflight",action="store_true");modes.add_argument("--run",action="store_true")
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1];base=root/"docs/eval/one-agent-upgrade/M1"
    output=base/("B05-INTAKE-RECOVERY-PREFLIGHT.json" if args.preflight else "B05-LIVE-BATCH12.json")
    preflight_path=base/"B05-INTAKE-RECOVERY-PREFLIGHT.json"
    if output.exists():parser.error("existing result must be reconciled; never overwrite or rerun")
    prior_path=base/"B05-LIVE-BATCH11.json";prior=json.loads(prior_path.read_text(encoding="utf-8"))
    if not prior["usage_known"] or prior["new_total_tokens"]!=CARRIED or prior["overall_total_tokens"]!=HISTORICAL_BASE+CARRIED:
        parser.error("prior actual usage requires reconciliation")
    if any(int(p.stem.removeprefix("B05-LIVE-BATCH"))>11 for p in base.glob("B05-LIVE-BATCH*.json")):
        parser.error("newer live evidence exists; inspect it first")
    identities=fingerprints(root,base)
    prior_case=prior["cases"][0]
    frozen={"request_text":prior_case["session"]["request_text"],"sources":prior_case["session"]["sources"]}
    input_digest=hashlib.sha256(json.dumps(frozen,sort_keys=True,ensure_ascii=False).encode("utf-8")).hexdigest()
    if args.run:
        if not preflight_path.exists():parser.error("zero-network preflight is required")
        previous=json.loads(preflight_path.read_text(encoding="utf-8"))
        if previous["source_identities"]!=identities or previous["input_digest"]!=input_digest or not previous["admitted"]:
            parser.error("preflight differs or was not admitted")
    key="synthetic-measurement";endpoint="https://offline.invalid/v1"
    if args.run:
        from apcore.credentials import effective_credential
        from apcore.settings import get_settings
        credential=effective_credential("minimax")
        key=credential.api_key or get_settings().minimax_api_key
        endpoint=(credential.base_url or get_settings().minimax_base_url).rstrip("/")
        if not key.startswith("sk-cp-") or endpoint!="https://api.minimax.chat/v1":parser.error("inspected Token Plan credential/endpoint unavailable")
    artifacts=Path(os.environ["USERPROFILE"])/"Documents"/"Codex"/"oneagent-eval"/("batch12-"+uuid.uuid4().hex)
    artifacts.mkdir(parents=True)
    os.environ["AP_HOME"]=str(artifacts/"runtime");os.environ["AP_TRACE"]="0";os.environ["AP_MAEF_OFFLINE"]="1"
    from apcore import budget,models,preauth,projects,modelcall
    from apcore.settings import get_settings,load_budgets_config
    from apcore.sdk.client import LocalClient
    from apcore.tasks.api_models import CreateIntakeSessionRequest,CreateIntakeAttemptRequest
    from apcore.tasks.models import SourceRef
    from apcore.tasks.intake import _intake_payload
    from apcore.tasks.store import TaskStore
    from apcore.tasks.intake_proposals import IntakeAdapter
    from apcore.tasks.proposal_runtime import _attempts
    get_settings.cache_clear()
    cfg=load_budgets_config();cfg["limits"]["task_budget"]={"max_total_tokens":CEILING-CARRIED}
    cfg["budgets"]["m27"]["output_reserve"]=OUTPUT_CAP
    spec=models.register_runtime_model(model=MODEL_NAME,base_url=endpoint,api_key=key,provider_key="minimax",context_window=INPUT_BOUND,max_output=OUTPUT_CAP)
    workspace=artifacts/"workspace";workspace.mkdir()
    sources=tuple(SourceRef.model_validate(s) for s in frozen["sources"])
    if len(sources)!=1 or sources[0].location!="options.txt":raise RuntimeError("unexpected frozen source layout")
    (workspace/"options.txt").write_bytes(sources[0].excerpt.encode("utf-8"))
    project=projects.create_project(name="frozen RESEARCH-02 intake recovery",root=str(workspace))
    client=LocalClient();store=TaskStore()
    session=client.create_intake_session(CreateIntakeSessionRequest(client_request_id="batch12-research02",
        request_text=frozen["request_text"],sources=sources,project_id=project.id))
    payload=_intake_payload(session.request_text,session.sources)
    measured=measure(payload)
    initial=budget.snapshot(session.reserved_task_id)
    admitted=admission_kind(initial,measured["wire_bytes"]) is None
    if args.run and measured!=previous["first_measurement"]:
        parser.error("first serialized request differs from frozen preflight")
    if args.run and not admitted:parser.error("current local ledger or request cannot be admitted")
    record={"status":"preflight_complete" if args.preflight else "prepared","mode":"intake_only_one_correction",
        "model":MODEL_NAME,"temperature":0,"input_bound":INPUT_BOUND,"output_cap":OUTPUT_CAP,"max_dispatches":2,
        "carried_current_tokens":CARRIED,"historical_base":HISTORICAL_BASE,"authorized_ceiling":CEILING,
        "remaining_before":CEILING-CARRIED,"input_digest":input_digest,"frozen_input":frozen,
        "prior_report_digest":hashlib.sha256(prior_path.read_bytes()).hexdigest(),"source_identities":identities,
        "first_measurement":measured,"admitted":admitted,"runtime_root":str(artifacts),"task_id":session.reserved_task_id,
        "phases":[],"new_total_tokens":CARRIED,"overall_total_tokens":HISTORICAL_BASE+CARRIED,"actual_new_tokens":0,
        "usage_known":True,"quality_score":None,"cost_cny":None,"supervision_seconds":None,"independent_review":"not_performed",
        "m1_status":"not_accepted","human_acceptance":None}
    if prior.get("phases"):record["first_wire_matches_prior"]=measured["request_digest"]==prior["phases"][0].get("request_digest")
    def save():
        data=json.dumps(record,ensure_ascii=False,indent=2)
        if args.run and key in data:raise RuntimeError("secret in evidence")
        pending=output.with_suffix(".pending.json")
        pending.write_text(data+"\n",encoding="utf-8")
        os.replace(pending,output)
    # An exclusive marker prevents a second process from starting the same baseline.
    with output.open("x",encoding="utf-8") as marker:marker.write("{}\n")
    save()
    if args.preflight:
        print(json.dumps({"mode":"preflight","admitted":admitted,"provider_requests":0,"first_wire_matches_prior":record.get("first_wire_matches_prior"),"wire_bytes":measured["wire_bytes"],"fixed_reservation":INPUT_BOUND+OUTPUT_CAP}));return int(not admitted)
    # Archive only this explicit source set before any paid call; no credential stores.
    archive=artifacts/"sources"
    for name,digest in identities.items():
        data=(root/name).read_bytes()
        if key.encode() in data:raise RuntimeError("secret in source archive")
        target=(archive/name).resolve()
        if not target.is_relative_to(archive.resolve()):raise RuntimeError("archive path escaped root")
        target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
        if hashlib.sha256(data).hexdigest()!=digest:raise RuntimeError("source changed before archive")
    import httpx
    from langchain_openai import ChatOpenAI
    original_ctor=ChatOpenAI;original_call=modelcall.call_model;current=None
    started=time.monotonic()
    def guard(request):
        if (current is None or current["requests"] or str(request.url)!=endpoint+"/chat/completions"
                or hashlib.sha256(request.content).hexdigest()!=current["request_digest"]):
            raise RuntimeError("request differs from its frozen measurement")
        snapshot=budget.snapshot(session.reserved_task_id)
        if snapshot["unknown_calls"] or snapshot["spent"]["total_tokens"]+snapshot["reserved"]["total_tokens"]>CEILING-CARRIED:
            raise RuntimeError("aggregate reservation exceeds authorized allowance")
        current["requests"]=1;current["status"]="dispatched_usage_unknown";save()
    def received(response):
        response.read();current["http_status"]=response.status_code
        if response.status_code==200:
            data=response.json();current["response_model"]=data.get("model");current["usage"]=data.get("usage")
            choices=data.get("choices",[]);current["finish_reason"]=choices[0].get("finish_reason") if choices else None
        save()
    grant=preauth.register(scope=["model."+spec.key],max_calls=2,
        expires_at=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat(),source="user-approved cumulative 100000 token ceiling; frozen BATCH12 Intake-only max two calls",granted_by="user")
    ticket=client.create_intake_attempt(session.session_id,CreateIntakeAttemptRequest(client_request_id="one-owner",
        expected_version=session.version,preauth_id=grant.id,model_key=spec.key,proposal_recovery="one_correction"))
    record["ticket"]=ticket.model_dump(mode="json");save()
    with httpx.Client(timeout=60,follow_redirects=False,trust_env=False,event_hooks={"request":[guard],"response":[received]}) as live:
        def factory(**kwargs):return original_ctor(**{**kwargs,"http_client":live,"temperature":0,"timeout":60,"max_retries":0})
        def bounded_call(**kwargs):
            nonlocal current
            if len(record["phases"])>=2:raise RuntimeError("third evaluation call forbidden")
            if kwargs["budget_task_id"]!=session.reserved_task_id or kwargs["key"]!=spec.key:raise RuntimeError("model/task identity changed")
            if fingerprints(root,base)!=identities:raise RuntimeError("source changed")
            wire=measure(kwargs["payload"])
            current={"sequence":len(record["phases"])+1,**wire,"input_upper_bound":wire["wire_bytes"]+512,
                "fixed_reservation":INPUT_BOUND+OUTPUT_CAP,"requests":0,"status":"measured"}
            record["phases"].append(current);save()
            snapshot=budget.snapshot(session.reserved_task_id)
            kind=admission_kind(snapshot,wire["wire_bytes"])
            if any(p.get("response_model") not in (None,MODEL_NAME) for p in record["phases"]):kind="control_unavailable"
            if kind:
                current["status"]="not_dispatched_control";current["kind"]=kind;save()
                return modelcall.CallOutcome(ok=False,kind=kind,dispatch_state="not_dispatched")
            print(json.dumps({"phase":current["sequence"],"status":"admitted","already_spent":snapshot["spent"]["total_tokens"]}),flush=True)
            outcome=original_call(**kwargs)
            current["kind"]=outcome.kind;current["status"]="known_result" if outcome.ok else "controlled_result"
            current["after_tokens"]=budget.snapshot(session.reserved_task_id)["spent"]["total_tokens"];save()
            return outcome
        models.ChatOpenAI=factory;modelcall.call_model=bounded_call
        try:
            record["status"]="running";save()
            result=client.execute_intake_attempt(ticket.attempt_id)
            record["attempt"]=result.model_dump(mode="json")
            if result.draft_id:record["draft"]=client.get_intake_draft(result.draft_id).model_dump(mode="json")
            with store._connection() as conn:
                attempts=_attempts(conn,IntakeAdapter().read(store,ticket.attempt_id,conn))
            record["proposal_attempts"]=[a.model_dump(mode="json",exclude={"input_messages","response_text"}) for a in attempts]
            record["correction_effect"]=("not_needed" if len(attempts)==1 and attempts[0].status=="admitted" else
                "invalid_then_admitted" if len(attempts)==2 and attempts[0].status=="invalid" and attempts[1].status=="admitted" else "not_demonstrated")
            record["status"]="completed_with_recorded_result"
        except Exception as exc:
            record["status"]="stopped";record["error_type"]=type(exc).__name__
        finally:
            models.ChatOpenAI=original_ctor;modelcall.call_model=original_call
            snapshot=budget.snapshot(session.reserved_task_id);record["budget_snapshot"]=snapshot
            record["actual_new_tokens"]=snapshot["spent"]["total_tokens"]
            record["new_total_tokens"]=CARRIED+record["actual_new_tokens"]
            record["overall_total_tokens"]=HISTORICAL_BASE+record["new_total_tokens"]
            record["usage_known"]=reconcile_usage(snapshot,record["phases"])
            record["known_minimum_tokens"]=record["actual_new_tokens"]
            record["reserved_unknown_tokens"]=snapshot["reserved"]["total_tokens"]
            record["reservation_bounds_observed"]=all(
                p.get("usage",{}).get("prompt_tokens",0)<=INPUT_BOUND
                and p.get("usage",{}).get("completion_tokens",0)<=OUTPUT_CAP for p in record["phases"] if isinstance(p.get("usage"),dict))
            record["elapsed_seconds"]=round(time.monotonic()-started,3)
            record["source_identities_unchanged"]=fingerprints(root,base)==identities
            if not record["usage_known"]:record["status"]="stopped_usage_unresolved"
            elif not record["reservation_bounds_observed"]:record["status"]="stopped_provider_bounds_exceeded"
            if any(p.get("response_model") not in (None,MODEL_NAME) for p in record["phases"]):record["status"]="stopped_model_identity_changed"
            save()
    print(json.dumps({"status":record["status"],"actual_new_tokens":record["actual_new_tokens"],"new_total_tokens":record["new_total_tokens"],"usage_known":record["usage_known"],"correction_effect":record.get("correction_effect")},ensure_ascii=False),flush=True)
    return int(record["status"].startswith("stopped"))


if __name__=="__main__":raise SystemExit(main())
