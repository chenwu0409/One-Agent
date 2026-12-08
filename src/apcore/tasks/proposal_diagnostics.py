"""Bounded field evidence from canonical decoders; no input values or free error text."""
import json
from pydantic import ValidationError

from .proposal_runtime import INVALID,ProposalDiagnostic,ProposalIssue


def _schema_names(*schemas):
    fields=set();tags=set()
    def visit(value):
        if isinstance(value,dict):
            properties=value.get("properties",{})
            fields.update(k for k in properties if isinstance(k,str) and len(k)<=80)
            kind=properties.get("kind",{})
            if isinstance(kind,dict) and isinstance(kind.get("const"),str):tags.add(kind["const"])
            for child in value.values():visit(child)
        elif isinstance(value,list):
            for child in value:visit(child)
    for schema in schemas:visit(schema)
    return fields,tags


def _path(location,fields):
    result=[]
    for part in location:
        if type(part) is int and 0<=part<=1000000:result.append(part)
        elif type(part) is str and part in fields:result.append(part)
        else:result.append("<field>")
        if len(result)==16:break
    return tuple(result)


def _code(kind):
    if kind in {"missing","extra_forbidden"}:return kind
    if kind in {"literal_error","enum","union_tag_invalid","union_tag_not_found"}:return "invalid_choice"
    if kind.endswith("_type"):return "type_mismatch"
    return "constraint"


def _errors(error,fields,mapper=lambda p:p):
    issues=[];seen=set()
    for item in error.errors(include_input=False,include_context=False,include_url=False):
        code=_code(item["type"])
        path=_path(mapper(tuple(item["loc"])),fields)
        if (code,path) in seen:continue
        seen.add((code,path));issues.append(ProposalIssue(code=code,location=path))
        if len(issues)==8:break
    return issues


def _diagnostic(code,issues):
    return ProposalDiagnostic(category=INVALID[code],code=code,issues=tuple(issues[:8]))


def _syntax(code,error):
    return _diagnostic(code,[ProposalIssue(code="invalid_json",line=error.lineno,column=error.colno)])


def intake_diagnostic(raw,code):
    from .intake import IntakeProposal,_intake_model_schema,_proposal_from_model
    fields,tags=_schema_names(IntakeProposal.model_json_schema(),_intake_model_schema())
    try:data=json.loads(raw)
    except json.JSONDecodeError as error:return _syntax(code,error)
    paired=isinstance(data,dict) and isinstance(data.get("criteria"),list) and data["criteria"] and all(isinstance(v,dict) for v in data["criteria"])
    def locate(path):
        if len(path)>=4 and path[0]=="required_checks" and path[2]=="criterion" and path[3] in tags:
            path=(*path[:3],*path[4:])
        if paired and len(path)>=2 and path[0]=="required_checks" and type(path[1]) is int:
            return ("criteria",path[1],"check",*path[2:])
        return path
    try:_proposal_from_model(raw)
    except ValidationError as error:return _diagnostic(code,_errors(error,fields,locate))
    except (ValueError,TypeError):return _diagnostic(code,[ProposalIssue(code="constraint")])
    return _diagnostic(code,[ProposalIssue(code="invalid_plan")])


def planning_diagnostic(raw,code,registry):
    from .planner import ModelBindingError,_plan_from_model,_planning_model_schema
    from .planning import PlanProposal,StepOutputInput,merge_declaration_problems
    schemas=[PlanProposal.model_json_schema(),_planning_model_schema(registry)]
    for identity in registry.keys():
        name,version=identity.rsplit("@",1)
        schemas.append(registry.get(name,version).input_model.model_json_schema())
    fields,tags=_schema_names(*schemas)
    try:data=json.loads(raw)
    except json.JSONDecodeError as error:return _syntax(code,error)
    steps=data.get("steps",[]) if isinstance(data,dict) else []
    if not isinstance(steps,list):steps=[]
    def locate(path):
        if len(path)>=4 and path[0]=="steps" and type(path[1]) is int and path[2]=="inputs" and path[1]<len(steps):
            step=steps[path[1]];name=path[3];tail=path[4:]
            if isinstance(step,dict):
                literals=step.get("literal_inputs",{});outputs=step.get("output_inputs",{})
                if isinstance(literals,dict) and name in literals:
                    if tail[:2]==("literal","value"):tail=tail[2:]
                    elif tail[:1]==("value",):tail=tail[1:]
                    return ("steps",path[1],"literal_inputs",name,*tail)
                if isinstance(outputs,dict) and name in outputs:
                    if tail[:1]==("step_output",):tail=tail[1:]
                    return ("steps",path[1],"output_inputs",name,*tail)
                if tail and tail[0] in tags:
                    return (*path[:4],*tail[1:])
        return path
    try:proposal=_plan_from_model(raw)
    except ModelBindingError:
        issues=[]
        for index,step in enumerate(steps):
            if not isinstance(step,dict):continue
            present=[key for key in ("literal_inputs","output_inputs") if key in step]
            if "inputs" in step and present:
                for key in ("inputs",*present):issues.append(ProposalIssue(code="ambiguous_input",location=("steps",index,key)))
            literals=step.get("literal_inputs",{});outputs=step.get("output_inputs",{})
            for key,value in (("literal_inputs",literals),("output_inputs",outputs)):
                if not isinstance(value,dict):issues.append(ProposalIssue(code="type_mismatch",location=("steps",index,key)))
            if isinstance(literals,dict) and isinstance(outputs,dict):
                for name in sorted(literals.keys() & outputs.keys()):
                    for key in ("literal_inputs","output_inputs"):
                        issues.append(ProposalIssue(code="ambiguous_input",location=_path(("steps",index,key,name),fields)))
                    if len(issues)>=8:break
            if len(issues)>=8:break
        return _diagnostic(code,issues or [ProposalIssue(code="ambiguous_input")])
    except ValidationError as error:
        # A projected reference is validated by StepOutputInput before the whole Plan.
        # Reuse that validator to retain its actual owning step/parameter location.
        for index,step in enumerate(steps):
            outputs=step.get("output_inputs") if isinstance(step,dict) else None
            if isinstance(outputs,dict):
                for name,reference in outputs.items():
                    try:StepOutputInput.model_validate(reference)
                    except ValidationError as reference_error:
                        return _diagnostic(code,_errors(reference_error,fields,
                            lambda p:("steps",index,"output_inputs",name,*p)))
        return _diagnostic(code,_errors(error,fields,locate))
    except (ValueError,TypeError):return _diagnostic(code,[ProposalIssue(code="constraint")])
    # The plan parsed; the rejection is a domain/graph one. Merge declarations
    # are checked here too, so the feedback names the offending step and field
    # instead of only saying "the plan is invalid".
    issues=[]
    for index,problem,parts in merge_declaration_problems(proposal):
        if problem=="unknown_merge_rule":
            issues.append(ProposalIssue(code="invalid_choice",
                location=("steps",index,"literal_inputs","rule")))
        elif problem=="merge_rule_not_literal":
            issues.append(ProposalIssue(code="type_mismatch",
                location=("steps",index,"literal_inputs","rule")))
        elif problem=="merge_part_output_unreadable" and parts:
            # Name every merged step the rule cannot read, not just "the plan".
            for part in parts:
                issues.append(ProposalIssue(code="constraint",
                    location=("steps",index,"merges",part)))
        else:
            issues.append(ProposalIssue(code="constraint",
                location=("steps",index,"merges")))
        if len(issues)>=8:break
    if issues:return _diagnostic(code,issues)
    # Domain/graph/repair rejection without a structured field error stays coarse.
    return _diagnostic(code,[ProposalIssue(code="invalid_plan")])
