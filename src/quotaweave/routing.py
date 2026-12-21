"""Deterministic provider-independent route planning; never executes inference."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from quotaweave.domain.evidence import AssessmentState


class Locality(StrEnum):
    """Where a candidate executes."""

    LOCAL = "local"
    CLOUD = "cloud"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class RouteCandidate:
    """One explicitly configured inference destination and its current signals."""

    candidate_id: str
    provider: str
    resource: str
    state: AssessmentState
    locality: Locality = Locality.UNKNOWN
    cost_per_unit: Decimal | int | float | None = None
    capabilities: frozenset[str] = frozenset()
    priority: int = 100
    evidence_id: str | None = None
    scope_id: str | None = None
    freshness: str = "unknown"

    def __post_init__(self) -> None:
        for name in ("candidate_id", "provider", "resource"):
            value = getattr(self, name)
            if not value.strip():
                raise ValueError(f"{name} cannot be empty")
            object.__setattr__(self, name, value.strip().casefold())
        if self.priority < 0:
            raise ValueError("priority cannot be negative")
        if self.cost_per_unit is not None:
            try:
                cost = Decimal(str(self.cost_per_unit))
            except (InvalidOperation, ValueError) as error:
                raise ValueError("cost_per_unit must be finite and non-negative") from error
            if not cost.is_finite() or cost < 0:
                raise ValueError("cost_per_unit must be finite and non-negative")
            object.__setattr__(self, "cost_per_unit", cost)
        if any(not item.strip() for item in self.capabilities):
            raise ValueError("capabilities cannot contain empty values")
        object.__setattr__(
            self,
            "capabilities",
            frozenset(x.strip().casefold() for x in self.capabilities),
        )
        if self.scope_id is not None:
            object.__setattr__(self, "scope_id", self.scope_id.strip())


@dataclass(frozen=True, slots=True)
class RouteConstraints:
    """User constraints applied before candidate ranking."""

    required_capabilities: frozenset[str] = frozenset()
    allowed_localities: frozenset[Locality] = frozenset()
    max_cost_per_unit: Decimal | int | float | None = None
    allow_unknown_availability: bool = False
    allow_stale_availability: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "required_capabilities",
            frozenset(x.strip().casefold() for x in self.required_capabilities),
        )
        if self.max_cost_per_unit is not None:
            try:
                maximum = Decimal(str(self.max_cost_per_unit))
            except (InvalidOperation, ValueError) as error:
                raise ValueError("max_cost_per_unit must be finite and non-negative") from error
            if not maximum.is_finite() or maximum < 0:
                raise ValueError("max_cost_per_unit must be finite and non-negative")
            object.__setattr__(self, "max_cost_per_unit", maximum)


@dataclass(frozen=True, slots=True)
class CandidateEvaluation:
    """Explainability record for one candidate, whether accepted or rejected."""

    candidate: RouteCandidate
    eligible: bool
    reasons: tuple[str, ...]
    preference: str


@dataclass(frozen=True, slots=True)
class RoutePlan:
    """A selected candidate, stable ranked alternatives, and all rejection reasons."""

    selected: RouteCandidate | None
    ranked: tuple[RouteCandidate, ...]
    rejected: tuple[tuple[str, tuple[str, ...]], ...]
    evaluations: tuple[CandidateEvaluation, ...]
    explanation: str


def plan_route(
    candidates: tuple[RouteCandidate, ...] | list[RouteCandidate],
    *,
    constraints: RouteConstraints = RouteConstraints(),
    preference: str = "priority",
) -> RoutePlan:
    """Choose a route deterministically from explicit candidates and constraints.

    Unknown/stale candidates are excluded by default. This is a point-in-time
    advisory decision; it is not a quota reservation or availability guarantee.
    """
    if preference not in {"priority", "cost", "locality"}:
        raise ValueError("preference must be priority, cost, or locality")
    ids = [item.candidate_id for item in candidates]
    if len(ids) != len(set(ids)):
        raise ValueError("candidate IDs must be unique")
    rejected: list[tuple[str, tuple[str, ...]]] = []
    evaluations: list[CandidateEvaluation] = []
    eligible: list[RouteCandidate] = []
    positive = {AssessmentState.AVAILABLE, AssessmentState.LIMITED}
    for item in candidates:
        reasons: list[str] = []
        if item.state not in positive:
            if item.state == AssessmentState.UNKNOWN and constraints.allow_unknown_availability:
                pass
            elif item.state == AssessmentState.STALE and constraints.allow_stale_availability:
                pass
            else:
                reasons.append(f"availability is {item.state.value}")
        if not constraints.required_capabilities <= item.capabilities:
            reasons.append("required capabilities are missing")
        if constraints.allowed_localities and item.locality not in constraints.allowed_localities:
            reasons.append("locality is not allowed")
        if constraints.max_cost_per_unit is not None and (
            item.cost_per_unit is None or item.cost_per_unit > constraints.max_cost_per_unit
        ):
            reasons.append("cost is unknown or exceeds the configured maximum")
        if reasons:
            rejected.append((item.candidate_id, tuple(reasons)))
        else:
            eligible.append(item)
        evaluations.append(CandidateEvaluation(item, not reasons, tuple(reasons), preference))
    if preference == "cost":

        def key(item: RouteCandidate) -> tuple[bool, Decimal, int, str]:
            return (
                item.cost_per_unit is None,
                item.cost_per_unit or Decimal(0),
                item.priority,
                item.candidate_id,
            )
    elif preference == "locality":

        def key(item: RouteCandidate) -> tuple[bool, int, str]:
            return (item.locality != Locality.LOCAL, item.priority, item.candidate_id)
    else:

        def key(item: RouteCandidate) -> tuple[int, str]:
            return (item.priority, item.candidate_id)

    ranked = tuple(sorted(eligible, key=key))
    selected = ranked[0] if ranked else None
    explanation = (
        f"selected {selected.candidate_id} by {preference} preference; availability is advisory"
        if selected
        else "no candidate satisfies the configured constraints and availability policy"
    )
    return RoutePlan(
        selected,
        ranked,
        tuple(sorted(rejected)),
        tuple(sorted(evaluations, key=lambda entry: entry.candidate.candidate_id)),
        explanation,
    )
