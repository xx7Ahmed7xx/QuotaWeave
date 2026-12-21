from decimal import Decimal

import pytest

from quotaweave.domain.evidence import AssessmentState
from quotaweave.routing import Locality, RouteCandidate, RouteConstraints, plan_route


def candidate(name, *, state=AssessmentState.AVAILABLE, **kwargs):
    return RouteCandidate(name, "provider", name, state, **kwargs)


def test_priority_ranking_is_deterministic_and_explained():
    result = plan_route([candidate("later", priority=2), candidate("first", priority=1)])
    assert result.selected.candidate_id == "first"
    assert [item.candidate_id for item in result.ranked] == ["first", "later"]
    assert "advisory" in result.explanation
    assert result.evaluations[0].preference == "priority"


def test_cost_capability_locality_and_local_preference():
    local = candidate(
        "local", locality=Locality.LOCAL, cost_per_unit=0.2, capabilities=frozenset({"vision"})
    )
    cloud = candidate(
        "cloud", locality=Locality.CLOUD, cost_per_unit=0.1, capabilities=frozenset({"vision"})
    )
    result = plan_route(
        [cloud, local],
        constraints=RouteConstraints(
            required_capabilities=frozenset({"vision"}),
            allowed_localities=frozenset({Locality.LOCAL, Locality.CLOUD}),
            max_cost_per_unit=Decimal("0.25"),
        ),
        preference="locality",
    )
    assert result.selected == local


@pytest.mark.parametrize(
    "state", [AssessmentState.UNKNOWN, AssessmentState.STALE, AssessmentState.EXHAUSTED]
)
def test_unknown_stale_or_exhausted_candidates_are_rejected(state):
    result = plan_route([candidate("no", state=state)])
    assert result.selected is None
    assert result.rejected[0][0] == "no"
    evaluation = result.evaluations[0]
    assert evaluation.candidate.evidence_id is None
    assert not evaluation.eligible
    assert evaluation.reasons


def test_unknown_may_be_explicitly_allowed_but_stale_may_not():
    result = plan_route(
        [candidate("unknown", state=AssessmentState.UNKNOWN)],
        constraints=RouteConstraints(allow_unknown_availability=True),
    )
    assert result.selected.candidate_id == "unknown"
    assert (
        plan_route(
            [candidate("stale", state=AssessmentState.STALE)],
            constraints=RouteConstraints(allow_unknown_availability=True),
        ).selected
        is None
    )


def test_missing_cost_is_rejected_with_maximum_and_ties_break_by_id():
    result = plan_route(
        [
            candidate("z", cost_per_unit=1),
            candidate("a", cost_per_unit=1),
            candidate("unknown-cost"),
        ],
        constraints=RouteConstraints(max_cost_per_unit=1),
        preference="cost",
    )
    assert result.selected.candidate_id == "a"
    assert result.rejected == (
        ("unknown-cost", ("cost is unknown or exceeds the configured maximum",)),
    )


def test_invalid_candidates_or_preference_are_rejected():
    with pytest.raises(ValueError, match="unique"):
        plan_route([candidate("same"), candidate("same")])
    with pytest.raises(ValueError, match="preference"):
        plan_route([], preference="random")
    with pytest.raises(ValueError, match="cost"):
        candidate("bad", cost_per_unit=-1)


def test_no_candidate_plan_has_clear_explanation():
    result = plan_route([])
    assert result.selected is None
    assert "no candidate" in result.explanation
