import pytest

from quotaweave.domain.evidence import AssessmentState
from quotaweave.routing import RouteCandidate, RouteConstraints
from quotaweave.routing_integration import (
    ConservativeRoutingIntegration,
    IntegrationCandidate,
)


def signal(candidate_id, state):
    return RouteCandidate(candidate_id, "openai", candidate_id, state)


def test_contract_excludes_only_explicit_exhaustion():
    contract = ConservativeRoutingIntegration()
    decision = contract.evaluate(
        [
            IntegrationCandidate("available", signal("available", AssessmentState.AVAILABLE)),
            IntegrationCandidate("limited", signal("limited", AssessmentState.LIMITED)),
            IntegrationCandidate("unknown", signal("unknown", AssessmentState.UNKNOWN)),
            IntegrationCandidate("stale", signal("stale", AssessmentState.STALE)),
            IntegrationCandidate("unmapped", None),
            IntegrationCandidate("exhausted", signal("exhausted", AssessmentState.EXHAUSTED)),
        ]
    )
    assert decision.retained_platform_ids == (
        "available",
        "limited",
        "unknown",
        "stale",
        "unmapped",
    )
    assert decision.excluded_platform_ids == ("exhausted",)
    assert not decision.fail_open


def test_empty_and_all_exhausted_pools_preserve_native_fallback_behavior():
    contract = ConservativeRoutingIntegration()
    empty = contract.evaluate([])
    assert empty.retained_platform_ids == ()
    assert not empty.fail_open

    candidates = [
        IntegrationCandidate("a", signal("a", AssessmentState.EXHAUSTED)),
        IntegrationCandidate("b", signal("b", AssessmentState.EXHAUSTED)),
    ]
    decision = contract.evaluate(candidates)
    assert decision.retained_platform_ids == ("a", "b")
    assert decision.excluded_platform_ids == ()
    assert decision.fail_open
    assert "native fallback" in decision.explanation


def test_duplicate_host_candidate_ids_are_invalid():
    contract = ConservativeRoutingIntegration()
    repeated = IntegrationCandidate("same", None)
    with pytest.raises(ValueError, match="unique"):
        contract.evaluate([repeated, repeated])


def test_deployment_additions_without_quota_metadata_are_preserved():
    contract = ConservativeRoutingIntegration()
    decision = contract.evaluate(
        [
            IntegrationCandidate("deployment-v1", signal("v1", AssessmentState.AVAILABLE)),
            IntegrationCandidate("deployment-v2", None),
        ]
    )
    assert decision.retained_platform_ids == ("deployment-v1", "deployment-v2")
    assert decision.plan.selected.candidate_id == "v1"


def test_explicit_capability_constraint_is_applied_as_a_hard_filter():
    contract = ConservativeRoutingIntegration(
        constraints=RouteConstraints(required_capabilities=frozenset({"vision"}))
    )
    decision = contract.evaluate(
        [
            IntegrationCandidate(
                "vision-model",
                RouteCandidate(
                    "vision",
                    "openai",
                    "vision",
                    AssessmentState.AVAILABLE,
                    capabilities=frozenset({"vision"}),
                ),
            ),
            IntegrationCandidate("text-model", signal("text", AssessmentState.AVAILABLE)),
        ]
    )
    assert decision.retained_platform_ids == ("vision-model",)
    assert decision.excluded_platform_ids == ("text-model",)
    assert not decision.fail_open


def test_exhausted_signal_does_not_override_explicit_user_constraint():
    contract = ConservativeRoutingIntegration(
        constraints=RouteConstraints(required_capabilities=frozenset({"vision"}))
    )
    decision = contract.evaluate(
        [IntegrationCandidate("limited", signal("limited", AssessmentState.EXHAUSTED))]
    )
    assert decision.retained_platform_ids == ()
    assert decision.excluded_platform_ids == ("limited",)
    assert not decision.fail_open
