"""Capability selection: what was chosen, why, what was given up, and where to retreat.

One module, one shape. The runtime produces these records; the plan carries them;
the evaluation layer judges the very same records. Nothing here decides a verdict.

Two rules this module keeps:

* the availability outcome is checked **by the product**, never claimed by the model
  or by a client — a caller that says "this capability is fine" is not believed;
* a step that picked a capability the catalog reports as unavailable still gets a
  retreat path, because stopping without saying where to go next is not a decision.
"""
from ..capabilities import CapabilityAvailability, CapabilityChoice, CapabilityRegistry

# The product's own retreat path, used when the planner did not declare one.
HUMAN_DECISION_FALLBACK = "停下要人决定：由人指定改用哪个能力，或人工完成这一步"

_CHECK = {"available": "passed", "unavailable": "failed", "not_observed": "not_observed"}


class CapabilitySelectionError(ValueError):
    """The plan does not say why it chose a capability."""

    code = "capability_selection_missing"


def check(registry: CapabilityRegistry, capability: str, version: str,
          scope: str | None = None) -> CapabilityAvailability:
    """Ask the catalog whether this capability can be used right now."""
    return registry.availability(capability, version, scope)


def evaluate_selection(registry: CapabilityRegistry, proposal) -> tuple[CapabilityChoice, ...]:
    """Read each step's stated reason and the catalog's own availability check.

    Raises `CapabilitySelectionError` when a step does not say why it chose what it
    chose: an unexplained choice cannot be reviewed, so it is not admitted.
    """
    choices: list[CapabilityChoice] = []
    for step in proposal.steps:
        selection = step.selection
        if selection is None or not selection.chosen_because.strip():
            raise CapabilitySelectionError(
                f"step {step.id} does not say why it chose {step.capability}")
        availability = registry.availability(step.capability, step.capability_version)
        outcome = _CHECK[availability.status]
        fallback = selection.fallback
        if outcome == "failed" and not fallback.strip():
            fallback = HUMAN_DECISION_FALLBACK
        choices.append(CapabilityChoice(
            capability=step.capability, version=step.capability_version,
            availability_check=outcome, chosen_because=selection.chosen_because,
            rejected=selection.rejected, fallback=fallback, fallback_used=False))
    return tuple(choices)


def export(plan, registry: CapabilityRegistry | None = None, *,
           scope: str | None = None) -> tuple[CapabilityChoice, ...]:
    """The selection evidence of a plan, re-checked against the catalog now.

    The plan stores what was checked when the plan was made; a run reports what is
    true when it runs. Both come from the same check, so a reader can recompute.
    """
    stored = tuple(getattr(plan, "capability_selection", ()) or ())
    if registry is None:
        return stored
    out: list[CapabilityChoice] = []
    for item in stored:
        availability = registry.availability(item.capability, item.version, scope)
        outcome = _CHECK[availability.status]
        fallback = item.fallback
        if outcome == "failed" and not fallback.strip():
            fallback = HUMAN_DECISION_FALLBACK
        out.append(item.model_copy(update={"availability_check": outcome, "fallback": fallback}))
    return tuple(out)
