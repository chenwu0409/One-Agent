"""Bounded read-only CSV processing; no model or command execution."""
import csv
from decimal import Decimal,Inexact,localcontext
import hashlib
import io
import re
from pathlib import Path
from ..decision_contracts import BusinessDecision,SalesBusinessDecisionRequired
from ..sales_contracts import (MAX_SALES_BYTES,MAX_SALES_ROWS,SalesAnomaly,SalesReport,
    SalesSummaryOutput,SummarizeSalesCsvRequest)


def summarize_sales(workspace: Path, target: Path, request: SummarizeSalesCsvRequest) -> SalesSummaryOutput:
    if not target.is_file():
        raise ValueError("sales source must be a file")
    with target.open("rb") as stream:
        raw = stream.read(MAX_SALES_BYTES+1)
    if len(raw)>MAX_SALES_BYTES:
        raise ValueError("sales source exceeds byte limit")
    digest=hashlib.sha256(raw).hexdigest()
    if digest!=request.expected_digest:
        raise ValueError("sales source version changed")
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")),strict=True)
    fields=reader.fieldnames
    policy=request.policy
    required={policy.order_column,policy.amount_column} | ({policy.currency_column} if policy.currency_column else set())
    if not fields or len(fields)>100 or len(set(fields))!=len(fields) or any(not f.strip() for f in fields) or not required<=set(fields):
        # 失败原因要**可操作**：模型得知道差的是哪一列、实际有哪些列，
        # 才能改参数重调（否则它只能干瞪眼，整次交付就废了）。
        missing=sorted(required-set(fields)) if fields else sorted(required)
        raise ValueError("sales CSV header invalid"
                         + (f": missing columns {missing}" if missing else "")
                         + (f"; available columns {list(fields)}" if fields else ""))
    seen={};rows=duplicates=invalid=0;anomalies=[]
    for record,row in enumerate(reader,2):
        rows+=1
        if rows>MAX_SALES_ROWS or None in row or any(v is None for v in row.values()):
            raise ValueError("sales CSV row shape or count invalid")
        if policy.currency_column and row[policy.currency_column].strip()!=policy.currency:
            raise SalesBusinessDecisionRequired(BusinessDecision(code="currency_policy_required",
                question="原数据币种与当前统计口径不一致。请确认统计范围或更正资料；当前能力不执行汇率换算。",
                path=target.relative_to(workspace.resolve()).as_posix(),digest=digest,size_bytes=len(raw),record_number=record))
        identity=row[policy.order_column].strip();amount_text=row[policy.amount_column].strip()
        reason=None
        if not identity:
            reason="missing_order"
        elif not re.fullmatch(r"-?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,2})?",amount_text):
            reason="invalid_amount"
        elif Decimal(amount_text)<0 and not policy.allow_negative:
            reason="negative_not_allowed"
        if reason:
            invalid+=1
            if len(anomalies)<20:
                anomalies.append(SalesAnomaly(record=record,reason=reason))
            continue
        amount=Decimal(amount_text)
        if identity in seen:
            if amount!=seen[identity]:
                raise SalesBusinessDecisionRequired(BusinessDecision(code="duplicate_policy_required",
                    question="同一订单存在不同金额。请确认保留口径或更正资料，不能自行选择金额。",
                    path=target.relative_to(workspace.resolve()).as_posix(),digest=digest,size_bytes=len(raw),record_number=record))
            duplicates+=1
        else:
            seen[identity]=amount
    with localcontext() as context:
        context.prec=28
        context.traps[Inexact]=True
        total=sum(seen.values(),Decimal(0))
    report=SalesReport(source_path=target.relative_to(workspace.resolve()).as_posix(),source_digest=digest,
        source_size_bytes=len(raw),policy=policy,input_rows=rows,valid_orders=len(seen),duplicate_rows=duplicates,
        invalid_rows=invalid,total_cny=format(total,".2f"),anomalies=tuple(anomalies),anomalies_truncated=invalid>20)
    return SalesSummaryOutput(digest=digest,total_bytes=len(raw),report_json=report.model_dump_json())
