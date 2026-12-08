"""Plan contracts and deterministic admission checks; no autonomous dispatch."""
from collections.abc import Mapping
import json
import re
from decimal import Decimal
from typing import Annotated, TYPE_CHECKING, Literal
from uuid import uuid4

from pydantic import Field, JsonValue, field_validator, model_validator

from ..capabilities import CapabilityChoice, RejectedCapability
from .models import Record, Revision

if TYPE_CHECKING:
    from ..capabilities import CapabilityRegistry


CONDITION_FACT_PATTERN = re.compile(r"^(?P<step>.+)\.(?P<kind>succeeded|output)$")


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


def resolve_condition_target(fact: str) -> tuple[str, str] | None:
    """Split a condition fact into the step it refers to and the fact kind.

    The runtime resolves a condition by exact fact key, so only ``<step>.succeeded``
    and ``<step>.output`` can ever be resolved. Anything else is prose.
    """
    match = CONDITION_FACT_PATTERN.match(fact.strip())
    if match is None:
        return None
    return match.group("step"), match.group("kind")


class Condition(Record):
    fact: str = Field(min_length=1)
    equals: str | bool | int
    output_pointer: tuple[str | int, ...] = Field(default=(), max_length=16, exclude_if=lambda value: not value)

    @model_validator(mode="before")
    @classmethod
    def normalize_fact(cls, value):
        """Keep the fact spellings the runtime can resolve and repair one mechanical slip.

        A model that writes ``read.output.eof`` means the same thing as the fact
        ``read.output`` with the pointer ``eof``; both spellings are accepted. A fact
        that already carries a pointer is left alone so the schema check can reject it.
        """
        if not isinstance(value, dict):
            return value
        fact = value.get("fact")
        if not isinstance(fact, str):
            return value
        fact = fact.strip()
        pointer = value.get("output_pointer")
        marker = fact.rfind(".output")
        if marker > 0:
            head = fact[:marker]
            tail = fact[marker + len(".output"):]
            if tail.startswith(".") and tail.strip("."):
                segments = [part for part in tail[1:].split(".") if part]
                if segments and pointer in (None, (), [], ""):
                    value = {**value, "fact": head + ".output", "output_pointer": segments}
                    return value
                if segments:
                    # 事实与 output_pointer 同时表达了同一段路径，无法确定先后，保持原样交给校验拒绝。
                    return value
            return {**value, "fact": head + ".output"}
        return {**value, "fact": fact}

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
        target = resolve_condition_target(self.fact)
        if self.output_pointer and (target is None or target[1] != "output"):
            raise ValueError("condition output pointer requires an output fact")
        return self


class StepSelection(Record):
    """The planner's own account of this choice: why this capability, what it gave up.

    The availability outcome is **not** part of this record: it is checked by the
    product, not claimed by the model.
    """

    chosen_because: str = Field(min_length=1)
    rejected: tuple[RejectedCapability, ...] = ()
    fallback: str = ""


class StepSpec(Record):
    id: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    capability: str = Field(min_length=1)
    capability_version: str = Field(default="v1", min_length=1)
    depends_on: tuple[str, ...] = ()
    condition: Condition | None = None
    acceptance_ids: tuple[str, ...] = Field(min_length=1)
    inputs: dict[str, InputBinding] = Field(default_factory=dict)
    selection: StepSelection | None = None
    # 并行分支：同一分支内的步骤按计划顺序串行，不同分支可以并发。
    branch: str = Field(default="", max_length=64)
    # 合并步骤要合并哪几份分支结果（必须是依赖祖先，且来自不同分支）。
    merges: tuple[str, ...] = ()

    @field_validator("branch")
    @classmethod
    def clean_branch(cls, value):
        return str(value or "").strip()

    @field_validator("merges")
    @classmethod
    def distinct_parts(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("merge parts must be distinct")
        if any(not item.strip() for item in value):
            raise ValueError("merge part must not be blank")
        return value


def normalize_condition_facts(steps: list) -> list:
    """Rewrite prose condition facts into the exact fact key the runtime can resolve.

    A model that writes the fact as prose ("读取 discount.py 成功") has expressed a real
    dependency, not a new fact. When the intended dependency is unambiguous — the step
    names exactly one dependency ancestor, or the prose names exactly one of them — the
    fact is rewritten to that ancestor's own fact key. Ambiguous cases are left alone so
    the schema check rejects them instead of guessing.
    """
    by_id = {step.get("id"): step for step in steps if isinstance(step, dict)}

    def lineage(step: dict) -> list[str]:
        seen: set[str] = set()
        queue = [parent for parent in (step.get("depends_on") or []) if isinstance(parent, str)]
        while queue:
            parent = queue.pop()
            if parent in seen:
                continue
            seen.add(parent)
            parent_step = by_id.get(parent)
            if isinstance(parent_step, dict):
                queue.extend(item for item in (parent_step.get("depends_on") or [])
                             if isinstance(item, str))
        return sorted(seen)

    for step in steps:
        if not isinstance(step, dict):
            continue
        condition = step.get("condition")
        if not isinstance(condition, dict):
            continue
        fact = condition.get("fact")
        if not isinstance(fact, str) or resolve_condition_target(fact) is not None:
            continue
        pointer = condition.get("output_pointer")
        pointer = tuple(pointer) if isinstance(pointer, (list, tuple)) else ()
        ancestors = lineage(step)
        mentioned = [item for item in ancestors if item and item in fact]
        if len(mentioned) == 1:
            target = mentioned[0]
        elif len(ancestors) == 1:
            target = ancestors[0]
        else:
            continue
        if not pointer or pointer == ("succeeded",):
            condition["fact"] = f"{target}.succeeded"
            condition["output_pointer"] = []
        else:
            condition["fact"] = f"{target}.output"
        step["condition"] = condition
    return steps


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
    # Filled by the product (never by the model or the client): what each step chose,
    # what was checked about it, what was given up and where the retreat path leads.
    capability_selection: tuple[CapabilityChoice, ...] = ()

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


def _check_capability_selection(proposal: PlanProposal,
                                selection: tuple[CapabilityChoice, ...]) -> None:
    """Every step must carry a selection record a reader can recompute.

    A record that claims a failed availability check without a retreat path is
    refused: stopping without saying where to go next is not a decision.
    """
    if not selection:
        return
    if len(selection) != len(proposal.steps):
        raise ValueError("capability selection must cover every step")
    # Two steps may pick the same capability; each record serves one step.
    unmatched = list(selection)
    for step in proposal.steps:
        match = next((item for item in unmatched
                      if item.capability == step.capability and item.version == step.capability_version), None)
        if match is None:
            raise ValueError("capability selection must cover every step")
        unmatched.remove(match)
        if not match.chosen_because.strip():
            raise ValueError("capability selection needs a reason")
        if match.availability_check == "failed" and not match.fallback.strip():
            raise ValueError("unavailable capability needs a fallback")


def validate_plan(proposal: PlanProposal, revision: Revision,
                  available_capabilities: set[str], *,
                  capability_selection: tuple[CapabilityChoice, ...] = ()) -> ValidatedPlan:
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
    _check_capability_selection(proposal, capability_selection)
    completed: set[str] = set()
    pending = set(steps)
    while pending:
        ready = {identity for identity in pending if set(steps[identity].depends_on) <= completed}
        if not ready:
            raise ValueError("cyclic plan dependency")
        completed.update(ready)
        pending.difference_update(ready)
    for step in proposal.steps:
        ancestors = _dependency_ancestors(step, steps)
        if any(isinstance(binding, StepOutputInput) and binding.step_id not in ancestors
               for binding in step.inputs.values()):
            raise ValueError("output input must reference a dependency ancestor")
        if step.condition and step.condition.fact.endswith((".output", ".succeeded")):
            if step.condition.fact.rsplit(".", 1)[0] not in ancestors:
                raise ValueError("condition fact must reference a dependency ancestor")
        _check_merge_declaration(step, steps, ancestors)
    return ValidatedPlan(**{**proposal.model_dump(), "capability_selection": capability_selection},
                           plan_id=uuid4().hex, revision_id=revision.revision_id, task_id=revision.task_id)


#: 每条合并声明硬约束的拒绝原因。准入与诊断共用这一处说法。
MERGE_DECLARATION_MESSAGES = {
    "merge_capability": "merge step must use the merge capability",
    "merge_parts_too_few": "a merge needs at least two parts",
    "unknown_merge_part": "unknown merge part",
    "merge_part_not_ancestor": "merge part must be a dependency ancestor",
    "merge_parts_same_branch": "merge parts must come from different branches",
    "merge_rule_not_literal": "merge rule must be a literal",
    "unknown_merge_rule": "unknown merge rule",
    "merge_part_output_unreadable": "merge rule cannot read the output of a merged step",
}


def _dependency_ancestors(step: StepSpec, steps: dict[str, StepSpec]) -> set[str]:
    """Every step this one transitively depends on."""
    ancestors = set(step.depends_on)
    pending_ancestors = list(ancestors)
    while pending_ancestors:
        for parent in steps[pending_ancestors.pop()].depends_on:
            if parent not in ancestors:
                ancestors.add(parent)
                pending_ancestors.append(parent)
    return ancestors


def merge_declaration_problem(step: StepSpec, steps: dict[str, StepSpec],
                              ancestors: set[str]) -> tuple[str, tuple[str, ...]] | None:
    """The problem code for one step's merge declaration, or None when it is fine.

    A merge must be a real merge: the product's merge capability, at least two
    parts, parts that already succeeded (dependency ancestors), and parts coming
    from different branches — otherwise "a merge happened" would be self-declared.

    It must also be a merge the chosen rule can actually read: a rule that only
    understands sales summaries cannot merge two "file written" receipts. The
    rule and the branch step's capability are matched against one registry
    (``tasks/merge.py``), so admission and the runtime share one source.

    Returns ``(code, parts)``; the parts name the offending merged steps.
    """
    if not step.merges:
        return None
    from .merge import MERGE_CAPABILITY, merge_rule_reads, merge_rules

    if step.capability != MERGE_CAPABILITY:
        return ("merge_capability", ())
    if len(step.merges) < 2:
        return ("merge_parts_too_few", ())
    for part in step.merges:
        if part not in steps:
            return ("unknown_merge_part", (part,))
        if part not in ancestors:
            return ("merge_part_not_ancestor", (part,))
    if len({steps[part].branch for part in step.merges}) < 2:
        return ("merge_parts_same_branch", ())
    rule = step.inputs.get("rule")
    if not isinstance(rule, LiteralInput) or not isinstance(rule.value, str):
        return ("merge_rule_not_literal", ())
    if rule.value not in merge_rules():
        return ("unknown_merge_rule", ())
    unreadable = tuple(part for part in step.merges
                       if not merge_rule_reads(rule.value, steps[part].capability))
    if unreadable:
        return ("merge_part_output_unreadable", unreadable)
    return None


def merge_declaration_problems(proposal: "PlanProposal") -> tuple[tuple[int, str, tuple[str, ...]], ...]:
    """Locate every step whose merge declaration is invalid: (step index, code, parts)."""
    steps = {step.id: step for step in proposal.steps}
    problems: list[tuple[int, str, tuple[str, ...]]] = []
    for index, step in enumerate(proposal.steps):
        problem = merge_declaration_problem(step, steps, _dependency_ancestors(step, steps))
        if problem is not None:
            problems.append((index, problem[0], problem[1]))
    return tuple(problems)


def _check_merge_declaration(step: StepSpec, steps: dict[str, StepSpec],
                             ancestors: set[str]) -> None:
    """Reject a merge declaration that is not a real merge."""
    problem = merge_declaration_problem(step, steps, ancestors)
    if problem is None:
        return
    code, parts = problem
    if code == "merge_part_output_unreadable":
        from .merge import merge_rule_read_error

        rule = step.inputs["rule"].value
        raise ValueError(merge_rule_read_error(
            rule, tuple((part, steps[part].capability) for part in parts)))
    raise ValueError(MERGE_DECLARATION_MESSAGES[code])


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
