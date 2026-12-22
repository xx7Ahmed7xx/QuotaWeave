# Domain and SQLite migration target

Status: schema v2 migration and its preservation/rollback tests are complete.
The scope remains the reference for later schema changes.

## Compatibility surfaces

`QuotaStatus`, `QuotaStorage.save/get/list_all`, and the existing v1
`observations` and `resolved_statuses` tables remain the compatibility surface
for the original single-value API. Existing rows and their content-derived
IDs are immutable. The v1 winner policy remains source authority, observation
time, confidence, then deterministic content tie-break.

## Target domain

The new domain separates:

- **Evidence**: one immutable collection or observation event, with normalized
  provider/resource, explicit non-secret scope/profile identity, evidence
  kind, collection method, event and collection timestamps, optional
  provenance reference, and confidence.
- **Measurement**: zero or more typed values attached to evidence. A value may
  be absent. Limit, used, and remaining are distinct metrics; unit, window,
  reset semantics and reset timestamp are explicit. Missing values remain
  missing; the model never derives remaining unless both limit and used are
  known and the caller requests a derived value.
- **Freshness**: an evaluation of evidence age against a caller-supplied
  policy. It does not change source authority or mutate evidence.
- **Assessment**: derived state such as available, limited, exhausted,
  unknown, unsupported, temporarily unavailable, auth failure, or stale, plus
  evidence references and an explanation. Assessments are rebuildable and
  are not evidence.

Evidence kinds distinguish provider-reported, published policy,
dashboard-derived, observed, and estimated/computed data. Collection method
and provenance explain how evidence was obtained; they do not elevate its
authority. Provider scope (organization, project, account, key, or other
provider-defined scope) is an explicit stable non-secret identifier.

## Additive schema v2

Keep v1 tables and triggers intact. Add `evidence_records` keyed by stable
content identity, `measurements` keyed by evidence plus metric/dimension, and
`assessments` keyed by provider/resource/scope. Each legacy v1 observation is backfilled as one evidence record and
one measurement group with `scope_id='legacy-unscoped'`,
`method='legacy_unknown'`, and no invented profile, collection time, or
provenance. Legacy observation IDs and raw values remain untouched.

New evidence is persisted only in v2 tables. Assessment rows store the selected
evidence identity, deterministic state/reason, evaluation time, freshness age,
and limited threshold. Evidence insertion invalidates only the matching derived
assessment. `rebuild_assessments()` atomically replaces projections from
history using explicit caller policy. v1 `get()` and
`list_all()` continue to expose v1 statuses. New scoped APIs require an
explicit scope and never merge profiles. A future unscoped convenience query
must return an explicit ambiguity error when multiple scoped results exist.

Evidence identity hashes canonical non-secret metadata and all measurements,
including UTC-normalized instants. Identical submissions are idempotent;
distinct conflicting evidence is retained. Credentials, authorization
headers, raw secret-bearing URLs, and response bodies are prohibited from
identity, provenance, and persistence.

## Transaction and compatibility rules

The v1-to-v2 migration runs under `BEGIN IMMEDIATE`; it creates tables,
backfills all v1 rows, validates counts/references, writes schema version 2
last, then commits. Failure rolls back to a valid v1 database. Future schema
versions are rejected without mutation. Each new evidence insert and its
measurements commit together. Assessment rebuild commits as a transaction and
never changes evidence history.

## Validation evidence and limitation

The repository's migration tests use explicitly synthetic temporary databases
that match the documented schema-v1 columns, checks, lookup index, resolved
status primary/foreign key, and observation immutability triggers. They verify preservation of
observation IDs, row values, timestamps, observation counts, resolved winner
IDs and reasons, and exercise rollback and reopen behavior. The test fixture is
not represented as a database captured from an installed release.

QuotaWeave has only been developed and tested locally; no earlier installed
version with real quota observations is known to exist. Therefore migration
from an actual historical installation has not been independently verified.
The synthetic tests provide schema-contract validation only. Do not claim
real-world legacy migration compatibility until a genuine, sanitized database
from a prior installation becomes available. Ambiguity handling is not
applicable to the current explicit-scope evidence read API; any future
unscoped resolver must fail on ambiguity. For an actual user database, use
`backup -> migrate -> validate -> reopen`.

## M2 implementation boundary

M2 adds provider-independent models and adapter ports while retaining the
existing `QuotaStatus` API. Active checks must use explicitly configured
profiles/credential references and documented endpoints, with bounded retries
and typed outcomes. Passive response observation remains caller-driven. A
provider that exposes configured limits but not live use reports only those
limits. Published pricing/free-tier policy and computed usage are not live
remaining quota. Dashboard scraping remains deferred/experimental.
