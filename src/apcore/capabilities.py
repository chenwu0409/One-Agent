"""Trusted capability registration; schemas are generated from actual input models."""
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, TypeAdapter

from .tasks.models import Record


class CapabilityView(Record):
    id: str
    version: str
    kind: Literal["tool", "skill", "mcp", "agent"]
    description: str
    required_permissions: tuple[str, ...]
    side_effect: Literal["none", "local_write", "external_write"]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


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

    def view(self) -> CapabilityView:
        return CapabilityView(id=self.id, version=self.version, kind=self.kind,
            description=self.description, required_permissions=self.required_permissions,
            side_effect=self.side_effect, input_schema=self.input_model.model_json_schema(),
            output_schema=TypeAdapter(self.output_type).json_schema())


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

    def views(self) -> tuple[CapabilityView, ...]:
        return tuple(item.view() for _, item in sorted(self._items.items()))

    def validate_input(self, identity: str, version: str, values: dict[str, Any]) -> BaseModel:
        capability = self.get(identity, version)
        if set(values) - set(capability.input_model.model_fields):
            raise ValueError("unknown capability input field")
        return capability.input_model.model_validate(values)


def default_registry() -> CapabilityRegistry:
    from .tools import read_file, write_file
    registry = CapabilityRegistry()
    for tool, permission, effect in ((read_file, "file.read", "none"), (write_file, "file.write", "local_write")):
        registry.register(RegisteredCapability(id=tool.name, version="v1", kind="tool",
            description=tool.description, required_permissions=(permission,), side_effect=effect,
            input_model=tool.args_schema, output_type=str, tool=tool))
    from .tools import read_file_chunk
    from .execution.file_chunks import ReadFileChunkRequest,TextChunk
    registry.register(RegisteredCapability(id="read_file_chunk",version="v1",kind="tool",
        description=read_file_chunk.description,required_permissions=("file.read",),side_effect="none",
        input_model=ReadFileChunkRequest,output_type=TextChunk,tool=read_file_chunk))
    from .tools import summarize_sales_csv
    from .sales_contracts import SummarizeSalesCsvRequest,SalesSummaryOutput
    registry.register(RegisteredCapability(id="summarize_sales_csv",version="v1",kind="tool",
        description=summarize_sales_csv.description,required_permissions=("file.read",),side_effect="none",
        input_model=SummarizeSalesCsvRequest,output_type=SalesSummaryOutput,tool=summarize_sales_csv))
    return registry
