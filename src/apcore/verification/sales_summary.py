"""Independent cents-based reconciliation against actual versioned source bytes."""
import csv
import hashlib
import io
import re
from uuid import uuid4
from ..sales_contracts import MAX_SALES_BYTES,MAX_SALES_ROWS,SalesReport


def verify_sales_report(workspace, report_raw, criterion):
    from .artifacts import _path,ArtifactSnapshot
    target=_path(workspace,criterion.source_path)
    with target.open("rb") as stream:
        raw=stream.read(MAX_SALES_BYTES+1)
    if len(raw)>MAX_SALES_BYTES:
        raise ValueError("sales source exceeds byte limit")
    digest=hashlib.sha256(raw).hexdigest()
    source_path=target.relative_to(workspace.resolve()).as_posix()
    snapshot=ArtifactSnapshot(artifact_id=uuid4().hex,path=source_path,
        digest=digest,size_bytes=len(raw))
    if digest!=criterion.expected_digest:
        return "stale","sales source differs from the revision-bound input",(snapshot,)
    report=SalesReport.model_validate_json(report_raw)
    policy=criterion.policy
    reader=csv.reader(io.StringIO(raw.decode("utf-8-sig")),strict=True)
    header=next(reader,None)
    needed=[policy.order_column,policy.amount_column]+([policy.currency_column] if policy.currency_column else [])
    if not header or len(header)>100 or len(header)!=len(set(header)) or any(not h.strip() for h in header) or any(c not in header for c in needed):
        raise ValueError("independent sales header invalid")
    order_index=header.index(policy.order_column);amount_index=header.index(policy.amount_column)
    currency_index=header.index(policy.currency_column) if policy.currency_column else None
    ledger={};count=duplicates=invalid=0;sample=[]
    for values in reader:
        if not values:  # Match CSV logical records, not physical blank lines.
            continue
        count+=1
        record=count+1
        if count>MAX_SALES_ROWS or len(values)!=len(header):
            raise ValueError("independent sales shape or count invalid")
        if currency_index is not None and values[currency_index].strip()!=policy.currency:
            raise ValueError("independent currency unresolved")
        identity=values[order_index].strip();text=values[amount_index].strip();reason=None
        match=re.fullmatch(r"(-?)(0|[1-9][0-9]{0,11})(?:\.([0-9]{1,2}))?",text)
        if not identity:
            reason="missing_order"
        elif match is None:
            reason="invalid_amount"
        else:
            cents=int(match[2])*100+int((match[3] or "").ljust(2,"0"))
            cents=-cents if match[1] else cents
            if cents<0 and not policy.allow_negative:
                reason="negative_not_allowed"
        if reason is not None:
            invalid+=1
            if len(sample)<20:
                sample.append({"record":record,"reason":reason})
            continue
        if identity in ledger:
            if ledger[identity]!=cents:
                raise ValueError("independent duplicate conflict unresolved")
            duplicates+=1
        else:
            ledger[identity]=cents
    total=sum(ledger.values())
    amount=("-" if total<0 else "")+str(abs(total)//100)+"."+str(abs(total)%100).zfill(2)
    expected={"source_path":source_path,"source_digest":digest,"source_size_bytes":len(raw),
        "policy":policy.model_dump(mode="json"),"input_rows":count,"valid_orders":len(ledger),
        "duplicate_rows":duplicates,"invalid_rows":invalid,"total_cny":amount,
        "anomalies":sample,"anomalies_truncated":invalid>20,"schema_version":1}
    matched=report.model_dump(mode="json")==expected
    return ("passed" if matched else "failed"),"independent integer-cent reconciliation of source, policy, counts, amount and anomalies",(snapshot,)
