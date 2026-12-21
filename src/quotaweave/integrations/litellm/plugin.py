"""LiteLLM adapter for QuotaWeave's provider-independent routing contract."""

from collections.abc import Mapping
from typing import Any, Protocol

from quotaweave.routing import RouteCandidate, RouteConstraints
from quotaweave.routing_integration import (
    ConservativeRoutingIntegration,
    IntegrationCandidate,
)

_SIGNAL_NAME = "quotaweave"


class _RoutingContext(Protocol):
    """Structural view of the optional platform's public routing context."""

    candidate_models: list[str]
    signals: dict[str, Any]


class LiteLLMQuotaWeavePlugin:
    """Filter explicit exhausted model candidates and publish route explanations.

    ``candidate_signals`` keys are the exact model identifiers present in
    LiteLLM ``RoutingContext.candidate_models``. Values are non-secret
    QuotaWeave route signals. Unmapped deployments remain available to
    LiteLLM. LiteLLM still performs health/cooldown checks, native selection,
    model execution, retries, and fallbacks.
    """

    def __init__(
        self,
        candidate_signals: Mapping[str, RouteCandidate],
        *,
        preference: str = "priority",
        constraints: RouteConstraints = RouteConstraints(
            allow_unknown_availability=True,
            allow_stale_availability=True,
        ),
    ) -> None:
        if any(not name.strip() for name in candidate_signals):
            raise ValueError("LiteLLM candidate identifiers cannot be empty")
        self._candidate_signals = dict(candidate_signals)
        self._integration = ConservativeRoutingIntegration(preference, constraints)

    async def run(self, context: _RoutingContext) -> _RoutingContext:
        """Apply conservative quota filtering and attach JSON-safe signals."""
        original = list(context.candidate_models)
        unique_names = tuple(dict.fromkeys(original))
        try:
            candidates = tuple(
                IntegrationCandidate(name, self._candidate_signals.get(name))
                for name in unique_names
            )
            decision = self._integration.evaluate(candidates)
        except ValueError:
            context.signals[_SIGNAL_NAME] = {
                "version": 1,
                "status": "not_applied",
                "reason": "candidate data failed validation; native selection preserved",
            }
            return context

        retained = set(decision.retained_platform_ids)
        context.candidate_models = [name for name in original if name in retained]
        context.signals[_SIGNAL_NAME] = {
            "version": 1,
            "status": "fail_open" if decision.fail_open else "applied",
            "preference": self._integration.preference,
            "ranked_candidate_ids": [item.candidate_id for item in decision.plan.ranked],
            "retained_candidate_ids": list(decision.retained_platform_ids),
            "excluded_candidate_ids": list(decision.excluded_platform_ids),
            "explanation": decision.explanation,
            "evaluations": [
                _evaluation_payload(item.candidate, item.eligible, item.reasons)
                for item in decision.plan.evaluations
            ],
            "unmapped_candidate_ids": [
                item.platform_id for item in candidates if item.route_candidate is None
            ],
        }
        return context


def _evaluation_payload(
    candidate: RouteCandidate, eligible: bool, reasons: tuple[str, ...]
) -> dict[str, Any]:
    """Return only non-secret decision metadata for LiteLLM signals/logging."""
    return {
        "candidate_id": candidate.candidate_id,
        "provider": candidate.provider,
        "resource": candidate.resource,
        "state": candidate.state.value,
        "evidence_id": candidate.evidence_id,
        "scope_id": candidate.scope_id,
        "freshness": candidate.freshness,
        "eligible": eligible,
        "reasons": list(reasons),
    }
