"""Pure contracts for explicitly scoped sales data processing."""
from typing import Literal
from pydantic import Field, model_validator
from .records import Record

MAX_SALES_BYTES = 8 * 1024 * 1024
MAX_SALES_ROWS = 100000

class SalesPolicy(Record):
    order_column: str = Field(min_length=1, max_length=100)
    amount_column: str = Field(min_length=1, max_length=100)
    currency: Literal["CNY"]
    currency_column: str | None
    duplicate_rule: Literal["same_order_same_amount"]
    invalid_policy: Literal["exclude_and_report"]
    allow_negative: bool = Field(strict=True)

    @model_validator(mode="after")
    def distinct_columns(self):
        columns = [self.order_column,self.amount_column] + ([self.currency_column] if self.currency_column is not None else [])
        if len(set(columns)) != len(columns) or any(not c.strip() or len(c)>100 for c in columns):
            raise ValueError("sales columns must be nonblank and distinct")
        return self

class SummarizeSalesCsvRequest(Record):
    path: str = Field(min_length=1)
    expected_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    policy: SalesPolicy

class SalesAnomaly(Record):
    record: int = Field(ge=2, strict=True)
    reason: Literal["missing_order", "invalid_amount", "negative_not_allowed"]

class SalesReport(Record):
    schema_version: Literal[1] = 1
    source_path: str
    source_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_size_bytes: int = Field(ge=0, le=MAX_SALES_BYTES, strict=True)
    policy: SalesPolicy
    input_rows: int = Field(ge=0, le=MAX_SALES_ROWS, strict=True)
    valid_orders: int = Field(ge=0, strict=True)
    duplicate_rows: int = Field(ge=0, strict=True)
    invalid_rows: int = Field(ge=0, strict=True)
    total_cny: str = Field(pattern=r"^-?[0-9]+\.[0-9]{2}$")
    anomalies: tuple[SalesAnomaly,...] = Field(max_length=20)
    anomalies_truncated: bool = Field(strict=True)

    @model_validator(mode="after")
    def reconciled_counts(self):
        if self.input_rows != self.valid_orders+self.duplicate_rows+self.invalid_rows:
            raise ValueError("sales row counts do not reconcile")
        if len(self.anomalies) != min(20,self.invalid_rows) or self.anomalies_truncated != (self.invalid_rows>20):
            raise ValueError("sales anomaly sample does not reconcile")
        return self

class SalesSummaryOutput(Record):
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    total_bytes: int = Field(ge=0, le=MAX_SALES_BYTES, strict=True)
    report_json: str
