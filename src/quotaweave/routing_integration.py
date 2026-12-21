"""Provider-independent contract for host-platform candidate filtering."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from quotaweave.domain.evidence import AssessmentState
from quotaweave.routing import RouteCandidate, RouteConstraints, RoutePlan, plan_route


@dataclass(frozen=True, slots=True)
class IntegrationCandidate:
    """Host candidate ID and optional QuotaWeave availability/ranking signal.

    A missing signal means QuotaWeave has no authoritative status and the host
    must retain responsibility for deciding whether the candidate can run.
    """

    platform_id: str
    route_candidate: RouteCandidate | None

    def __post_init__(self) -> None:
        if not self.platform_id.strip():
            raise ValueError("platform_id cannot be empty")


@dataclass(frozen=True, slots=True)
class IntegrationDecision:
    """Plan, IDs safe to pass to the host, and whether filtering failed open."""

    plan: RoutePlan
    retained_platform_ids: tuple[str, ...]
    excluded_platform_ids: tuple[str, ...]
    fail_open: bool
    explanation: str


class RoutingIntegration(Protocol):
    """Provider-independent host integration contract."""

    def evaluate(self, candidates: Sequence[IntegrationCandidate]) -> IntegrationDecision:
        """Evaluate one host pool without executing or reserving a route."""


@dataclass(frozen=True, slots=True)
class ConservativeRoutingIntegration:
    """Rank quota-aware candidates and exclude only explicit exhaustion.

    Unknown, stale, unsupported, or failed checks and candidates without a
    signal remain in the host pool. If every candidate appears exhausted, the
    original pool is retained so the host can apply its own cooldown and
    fallback behavior instead of QuotaWeave turning a signal into a hard stop.
    """

    preference: str = "priority"
    constraints: RouteConstraints = RouteConstraints(
        allow_unknown_availability=True,
        allow_stale_availability=True,
    )

    def evaluate(self, candidates: Sequence[IntegrationCandidate]) -> IntegrationDecision:
        platform_ids = [item.platform_id for item in candidates]
        if len(platform_ids) != len(set(platform_ids)):
            raise ValueError("platform candidate IDs must be unique")
        signals = [item.route_candidate for item in candidates if item.route_candidate]
        plan = plan_route(signals, constraints=self.constraints, preference=self.preference)
        evaluation_by_id = {item.candidate.candidate_id: item for item in plan.evaluations}
        excluded_by_policy: set[str] = set()
        exhausted_ids: set[str] = set()
        hard_constraint_ids: set[str] = set()
        for item in candidates:
            candidate = item.route_candidate
            if candidate is None:
                continue
            evaluation = evaluation_by_id[candidate.candidate_id]
            if candidate.state == AssessmentState.EXHAUSTED:
                exhausted_ids.add(item.platform_id)
            hard_constraint_failed = any(
                reason
                in {
                    "required capabilities are missing",
                    "locality is not allowed",
                    "cost is unknown or exceeds the configured maximum",
                }
                for reason in evaluation.reasons
            )
            if candidate.state == AssessmentState.EXHAUSTED or hard_constraint_failed:
                excluded_by_policy.add(item.platform_id)
            if hard_constraint_failed:
                hard_constraint_ids.add(item.platform_id)
        retained = tuple(item for item in platform_ids if item not in excluded_by_policy)
        fail_open = (
            not retained
            and bool(platform_ids)
            and exhausted_ids == set(platform_ids)
            and not hard_constraint_ids
        )
        if fail_open:
            retained = tuple(platform_ids)
            excluded: tuple[str, ...] = ()
            reason = "all signals were exhausted; preserved host pool for native fallback"
        else:
            excluded = tuple(item for item in platform_ids if item in excluded_by_policy)
            reason = (
                "excluded candidates by explicit quota or user constraints; "
                "host selects and executes"
                if excluded
                else "no authoritative exhausted signal; host selection remains unchanged"
            )
        return IntegrationDecision(plan, retained, excluded, fail_open, reason)
