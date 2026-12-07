"""Plan contracts and deterministic admission checks; no autonomous dispatch."""
from collections.abc import Mapping
import json
from decimal import Decimal
from typing import Annotated, TYPE_CHECKING, Literal
from uuid import uuid4

from pydantic import Field, JsonValue, field_validator, model_validator

from .models import Record, Revision

if TYPE_CHECKING:
    from ..capabilities import CapabilityRegistry


class LiteralInput(Record):
    kind: Literal["literal"] = "literal"
    value: JsonValue

    @field_validator("value")
    @classmethod
    def finite_json(cls, value):
        json.dumps(value, allow_nan=False)
        return value


class StepOutputInput(Record):
    kind: Literal["step_output"] = "step_output"
    step_id: str = Field(min_length=1)
    pointer: tuple[str | int, ...] = ()

    @field_validator("pointer", mode="before")
    @classmethod
    def valid_pointer(cls, value):
        if not isinstance(value, (list, tuple)) or any(
            type(part) not in (str, int) or (type(part) is int and part < 0) for part in value
        ):
            raise ValueError("output path requires string keys or nonnegative integer indices")
        return value


InputBinding = Annotated[LiteralInput | StepOutputInput, Field(discriminator="kind")]


class Condition(Record):
    fact: str = Field(min_length=1)
    equals: str | bool | int
    output_pointer: tuple[str | int, ...] = Field(default=(), max_length=16, exclude_if=lambda value: not value)

    @field_validator("output_pointer", mode="before")
    @classmethod
    def valid_output_pointer(cls, value):
        return StepOutputInput.valid_pointer(value)

    @field_validator("equals", mode="before")
    @classmethod
    def strict_scalar(cls, value):
        if type(value) not in (str, bool, int):
            raise ValueError("condition comparison requires a strict scalar")
        return value

    @model_validator(mode="after")
    def pointer_requires_output(self):
        if self.output_pointer and not self.fact.endswith(".output"):
            raise ValueError("condition output pointer requires an output fact")
        return self


class StepSpec(Record):
    id: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    capability: str = Field(min_length=1)
    capability_version: str = Field(default="v1", min_length=1)
    depends_on: tuple[str, ...] = ()
    condition: Condition | None = None
    acceptance_ids: tuple[str, ...] = Field(min_length=1)
    inputs: dict[str, InputBinding] = Field(default_factory=dict)


class CostRange(Record):
    lower: Decimal = Field(ge=0, allow_inf_nan=False)
    upper: Decimal = Field(ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def ordered(self):
        if self.upper < self.lower:
            raise ValueError("cost estimate upper bound is below lower bound")
        return self


class SolutionOption(Record):
    id: str = Field(min_length=1)
    approach: str = Field(min_length=1)
    assumptions: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()
    required_permissions: tuple[str, ...] = ()
    verification_method: str = Field(min_length=1)
    fallback: str = Field(min_length=1)
    estimated_cost_cny: CostRange | None = None


class RepairBasis(Record):
    source_delivery_id: str = Field(min_length=1, pattern=r".*\S.*")
    failed_criterion_ids: tuple[str, ...] = Field(min_length=1)
    cause_hypothesis: str = Field(min_length=1, pattern=r".*\S.*")
    strategy_change: str = Field(min_length=1, pattern=r".*\S.*")

    @field_validator("failed_criterion_ids")
    @classmethod
    def distinct_failures(cls, value):
        if len(set(value)) != len(value) or any(not item.strip() for item in value):
            raise ValueError("repair failures must have distinct nonblank identities")
        return value


class PlanProposal(Record):
    rationale: str = Field(min_length=1)
    steps: tuple[StepSpec, ...] = Field(min_length=1)
    options: tuple[SolutionOption, ...] = ()
    selected_option_id: str | None = None
    repair: RepairBasis | None = None

    @model_validator(mode="after")
    def valid_selection(self):
        identities = {option.id for option in self.options}
        if len(identities) != len(self.options):
            raise ValueError("duplicate solution option")
        if (identities and self.selected_option_id not in identities) or (not identities and self.selected_option_id is not None):
            raise ValueError("selected option must identify a supplied solution")
        return self


class ValidatedPlan(PlanProposal):
    plan_id: str
    revision_id: str
    task_id: str


class Readiness(Record):
    ready: tuple[str, ...]
    blocked: tuple[str, ...]
    skipped: tuple[str, ...]


def validate_plan(proposal: PlanProposal, revision: Revision,
                  available_capabilities: set[str]) -> ValidatedPlan:
    steps = {step.id: step for step in proposal.steps}
    if len(steps) != len(proposal.steps):
        raise ValueError("duplicate step identity")
    required = {f"criterion-{n}" for n in range(1, len(revision.criteria) + 1)}
    covered = {criterion for step in proposal.steps for criterion in step.acceptance_ids}
    if covered != required:
        raise ValueError("plan must cover exactly the revision acceptance requirements")
    for step in proposal.steps:
        if step.capability + "@" + step.capability_version not in available_capabilities:
            raise ValueError("unavailable capability")
        if any(dependency not in steps for dependency in step.depends_on):
            raise ValueError("unknown step dependency")
    completed: set[str] = set()
    pending = set(steps)
    while pending:
        ready = {identity for identity in pending if set(steps[identity].depends_on) <= completed}
        if not ready:
            raise ValueError("cyclic plan dependency")
        completed.update(ready)
        pending.difference_update(ready)
    for step in proposal.steps:
        ancestors = set(step.depends_on)
        pending_ancestors = list(ancestors)
        while pending_ancestors:
            for parent in steps[pending_ancestors.pop()].depends_on:
                if parent not in ancestors:
                    ancestors.add(parent)
                    pending_ancestors.append(parent)
        if any(isinstance(binding, StepOutputInput) and binding.step_id not in ancestors
               for binding in step.inputs.values()):
            raise ValueError("output input must reference a dependency ancestor")
        if step.condition and step.condition.fact.endswith((".output", ".succeeded")):
            if step.condition.fact.rsplit(".", 1)[0] not in ancestors:
                raise ValueError("condition fact must reference a dependency ancestor")
    return ValidatedPlan(**proposal.model_dump(), plan_id=uuid4().hex, revision_id=revision.revision_id, task_id=revision.task_id)


def resolve_inputs(step: StepSpec, outputs: Mapping[str, JsonValue],
                   registry: "CapabilityRegistry") -> dict[str, JsonValue]:
    """Resolve only actual successful outputs, then validate the executable payload."""
    values = {}
    for name, binding in step.inputs.items():
        if isinstance(binding, LiteralInput):
            values[name] = binding.value
            continue
        if binding.step_id not in outputs:
            raise ValueError("required successful step output is unavailable")
        value = outputs[binding.step_id]
        for part in binding.pointer:
            if isinstance(value, dict) and type(part) is str and part in value:
                value = value[part]
            elif isinstance(value, list) and type(part) is int and part < len(value):
                value = value[part]
            else:
                raise ValueError("step output path is unavailable")
        values[name] = value
    result = registry.validate_input(step.capability, step.capability_version, values).model_dump(mode="json")
    json.dumps(result, allow_nan=False)
    return result


def validate_executable_inputs(proposal: PlanProposal, registry: "CapabilityRegistry") -> None:
    """Check required bindings now; dynamic output types are checked after receipt."""
    for step in proposal.steps:
        fields = registry.get(step.capability, step.capability_version).input_model.model_fields
        if set(step.inputs) - set(fields) or any(field.is_required() and name not in step.inputs
                                               for name, field in fields.items()):
            raise ValueError("plan input bindings do not match capability fields")
        if all(isinstance(binding, LiteralInput) for binding in step.inputs.values()):
            resolve_inputs(step, {}, registry)


def ready_steps(plan: ValidatedPlan,
                statuses: Mapping[str, Literal["pending", "running", "succeeded", "failed", "skipped"]],
                facts: Mapping[str, JsonValue]) -> Readiness:
    known_ids = {step.id for step in plan.steps}
    if not set(statuses) <= known_ids or any(value not in {"pending", "running", "succeeded", "failed", "skipped"} for value in statuses.values()):
        raise ValueError("invalid step status snapshot")
    ready, blocked, skipped = [], [], []
    for step in plan.steps:
        if statuses.get(step.id, "pending") != "pending":
            continue
        if any(statuses.get(identity) == "skipped" for identity in step.depends_on):
            skipped.append(step.id)
            continue
        if any(statuses.get(identity) != "succeeded" for identity in step.depends_on):
            blocked.append(step.id)
            continue
        if step.condition:
            condition = step.condition
            value = facts.get(condition.fact)
            for part in condition.output_pointer:
                if isinstance(value, dict) and type(part) is str and part in value:
                    value = value[part]
                elif isinstance(value, list) and type(part) is int and part < len(value):
                    value = value[part]
                else:
                    value = None
                    break
            if type(value) is not type(condition.equals):
                blocked.append(step.id)
                continue
            if value != condition.equals:
                skipped.append(step.id)
                continue
        ready.append(step.id)
    return Readiness(ready=tuple(ready), blocked=tuple(blocked), skipped=tuple(skipped))
