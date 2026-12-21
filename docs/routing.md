# Independent routing

`quotaweave.routing.plan_route` is a pure decision function. It accepts an
explicit list of `RouteCandidate` values, optional `RouteConstraints`, and a
ranking preference (`priority`, `cost`, or `locality`). It does not query
providers, execute model requests, or depend on LiteLLM.

Candidates carry deployment identity, provider/resource, an assessment state,
locality, optional cost, capability labels, priority, and optional evidence
and scope references. Constraints can require capabilities, limit localities,
cap cost, and explicitly opt into unknown availability. Stale, exhausted,
temporarily unavailable, and failure states are excluded.

The returned immutable `RoutePlan` contains the selected candidate, a stable
ranked list, reasons for every rejected candidate, and a `CandidateEvaluation`
for each input. Each evaluation preserves its candidate's assessment state,
evidence ID, scope ID, freshness label, the applied preference, and any
rejection reasons. Cost ranking puts known
lower cost first; equal values use priority then candidate ID. Priority and
locality ties are resolved by candidate ID. Candidate IDs must be unique.

Availability and evidence freshness are caller-supplied snapshots. A route
plan is advisory and never reserves quota; a provider may change state before
the caller executes a request. Execution, retries, cooldowns, and fallback
remain responsibilities of a proxy or later optional gateway. The plan keeps
evidence/scope identifiers for explanation, but this initial API does not
automatically join assessment storage or validate evidence freshness.
