"""Trusted capability registration; schemas are generated from actual input models.

A catalog entry says **what** a capability is. It does not say whether the capability
can be used *right now* — that is a separate question, answered by an availability check
that runs against the product's own policy (`config/sandbox.yaml` plus the run's scope).
Keeping the two apart matters: a directory that lists a capability is not a promise that
the capability works, and M3's rule "缺省不冒充事实" applies to the catalog too.

Three availability states, and the middle one is deliberately absent:

* ``available`` — the capability can be used now (the policy says so, and the reason says
  whether a human approval is still needed before the call goes through);
* ``unavailable`` — the capability is known to be unusable now (policy forbids it, or the
  capability itself is not there);
* ``not_observed`` — nobody checked, or the check could not be completed. This is not the
  same as "unavailable": a missing observation must never be reported as a failure, and
  never as a success either.

The selection record (`CapabilityChoice`) is the product's own account of one decision:
which capability was picked, what was checked about it, what was given up and why, and
where the retreat path leads. It is defined here — next to the catalog it describes — so
that the runtime, the storage layer and the evaluation layer all speak one shape.
"""
from dataclasses import dataclass
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, TypeAdapter

from .tasks.models import Record


AvailabilityStatus = Literal["available", "unavailable", "not_observed"]

# The check outcome that travels with a selection record.
AvailabilityCheck = Literal["passed", "failed", "not_observed"]


class CapabilityAvailability(Record):
    """Whether this capability can actually be used right now, and why."""

    capability: str = Field(min_length=1)
    version: str = ""
    status: AvailabilityStatus
    reason: str = Field(min_length=1)


class RejectedCapability(Record):
    """One capability that was given up, and the reason it was given up."""

    capability: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class CapabilityChoice(Record):
    """One capability decision, with the reason a reader can recompute."""

    capability: str = Field(min_length=1)
    version: str = ""
    availability_check: AvailabilityCheck = "not_observed"
    chosen_because: str = ""
    rejected: tuple[RejectedCapability, ...] = ()
    fallback: str = ""
    fallback_used: bool = Field(default=False, strict=True)


class CapabilityView(Record):
    id: str
    version: str
    kind: Literal["tool", "skill", "mcp", "agent"]
    description: str
    required_permissions: tuple[str, ...]
    side_effect: Literal["none", "local_write", "external_write"]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    availability: CapabilityAvailability


@dataclass(frozen=True)
class RegisteredCapability:
    id: str
    version: str
    kind: Literal["tool", "skill", "mcp", "agent"]
    description: str
    required_permissions: tuple[str, ...]
    side_effect: Literal["none", "local_write", "external_write"]
    input_model: type[BaseModel]
    output_type: Any
    tool: Any
    # Optional probe: given the run's scope (场景名, None means "no extra scope"),
    # answer (status, reason). Probes must be side-effect free.
    availability_probe: Callable[[str | None], tuple[str, str]] | None = None

    def availability(self, scope: str | None = None) -> CapabilityAvailability:
        if self.availability_probe is None:
            return CapabilityAvailability(capability=self.id, version=self.version,
                status="not_observed", reason="未登记可用性探针，本轮未观察到该能力是否可用")
        try:
            status, reason = self.availability_probe(scope)
        except Exception as exc:  # noqa: BLE001 a failed probe is an unobserved check
            return CapabilityAvailability(capability=self.id, version=self.version,
                status="not_observed", reason=f"可用性检查未完成：{type(exc).__name__}: {exc}")
        if status not in {"available", "unavailable", "not_observed"}:
            raise ValueError("availability probe must answer a known status")
        return CapabilityAvailability(capability=self.id, version=self.version,
            status=status, reason=str(reason) or "未给出理由")

    def view(self, scope: str | None = None) -> CapabilityView:
        return CapabilityView(id=self.id, version=self.version, kind=self.kind,
            description=self.description, required_permissions=self.required_permissions,
            side_effect=self.side_effect, input_schema=self.input_model.model_json_schema(),
            output_schema=TypeAdapter(self.output_type).json_schema(),
            availability=self.availability(scope))


class CapabilityRegistry:
    def __init__(self):
        self._items: dict[tuple[str, str], RegisteredCapability] = {}

    def register(self, capability: RegisteredCapability) -> None:
        key = (capability.id, capability.version)
        if not all(part.strip() and "@" not in part for part in key):
            raise ValueError("capability id and version must be nonempty and contain no @")
        if key in self._items:
            raise ValueError("duplicate capability version")
        capability.view()  # Validate serializable schemas and declared metadata before publication.
        self._items[key] = capability

    def get(self, identity: str, version: str) -> RegisteredCapability:
        try:
            return self._items[(identity, version)]
        except KeyError as exc:
            raise ValueError("capability version is not registered") from exc

    def keys(self) -> set[str]:
        return {identity + "@" + version for identity, version in self._items}

    def views(self, scope: str | None = None) -> tuple[CapabilityView, ...]:
        return tuple(item.view(scope) for _, item in sorted(self._items.items()))

    def availability(self, identity: str, version: str,
                     scope: str | None = None) -> CapabilityAvailability:
        return self.get(identity, version).availability(scope)

    def availability_map(self, scope: str | None = None) -> dict[str, CapabilityAvailability]:
        return {f"{item.id}@{item.version}": item.availability(scope)
                for _, item in sorted(self._items.items())}

    def validate_input(self, identity: str, version: str, values: dict[str, Any]) -> BaseModel:
        capability = self.get(identity, version)
        if set(values) - set(capability.input_model.model_fields):
            raise ValueError("unknown capability input field")
        return capability.input_model.model_validate(values)


def _policy_probe(tool_name: str) -> Callable[[str | None], tuple[str, str]]:
    """Ask the product's own tool policy whether this capability can be used now.

    The sandbox configuration is the single source of truth for tool policy
    (`config/sandbox.yaml`, with the tenant and scope layers on top). This probe
    deliberately asks the same question the gateway asks, so the catalog cannot
    disagree with the gate.
    """
    def probe(scope: str | None) -> tuple[str, str]:
        from . import sandbox

        decision = sandbox.classify(tool_name, {}, scope=scope)
        if decision.action == sandbox.DENY:
            return ("unavailable", decision.reason or "工具口径禁止使用该能力")
        if decision.action == sandbox.APPROVE:
            return ("available", f"工具口径：需人工批准后放行（{decision.reason or '按最严口径处理'}）")
        return ("available", f"工具口径：自动放行（{decision.reason or '只读免审'}）")
    return probe


def default_registry() -> CapabilityRegistry:
    from .tools import read_file, write_file
    registry = CapabilityRegistry()
    for tool, permission, effect in ((read_file, "file.read", "none"), (write_file, "file.write", "local_write")):
        registry.register(RegisteredCapability(id=tool.name, version="v1", kind="tool",
            description=tool.description, required_permissions=(permission,), side_effect=effect,
            input_model=tool.args_schema, output_type=str, tool=tool,
            availability_probe=_policy_probe(tool.name)))
    from .tools import read_file_chunk
    from .execution.file_chunks import ReadFileChunkRequest,TextChunk
    registry.register(RegisteredCapability(id="read_file_chunk",version="v1",kind="tool",
        description=read_file_chunk.description,required_permissions=("file.read",),side_effect="none",
        input_model=ReadFileChunkRequest,output_type=TextChunk,tool=read_file_chunk,
        availability_probe=_policy_probe("read_file_chunk")))
    from .tools import summarize_sales_csv
    from .sales_contracts import SummarizeSalesCsvRequest,SalesSummaryOutput
    registry.register(RegisteredCapability(id="summarize_sales_csv",version="v1",kind="tool",
        description=summarize_sales_csv.description,required_permissions=("file.read",),side_effect="none",
        input_model=SummarizeSalesCsvRequest,output_type=SalesSummaryOutput,tool=summarize_sales_csv,
        availability_probe=_policy_probe("summarize_sales_csv")))
    # The merge capability: parallel branches are combined here, under a rule the
    # product implements. It is part of the parallel mechanism (M3 段 2), not an
    # enterprise capability: the rule set lives in ``apcore.tasks.merge``.
    from .tasks.merge import (MERGE_CAPABILITY, MergeBranchOutputsOutput,
                              MergeBranchOutputsRequest, merge_branch_outputs)
    registry.register(RegisteredCapability(id=MERGE_CAPABILITY,version="v1",kind="tool",
        description=merge_branch_outputs.description,required_permissions=("file.write",),
        side_effect="local_write",input_model=MergeBranchOutputsRequest,
        output_type=MergeBranchOutputsOutput,tool=merge_branch_outputs,
        availability_probe=_policy_probe(MERGE_CAPABILITY)))
    return registry
