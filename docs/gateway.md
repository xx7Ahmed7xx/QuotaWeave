# Optional inference gateway

The gateway is an optional execution layer for applications that want
QuotaWeave to execute an already-planned inference route. It is not required
by the core, SDK, CLI, API, routing engine, or LiteLLM integration.

From the project checkout, install the extra in the active environment:

```powershell
python -m pip install -e ".[gateway]"
```

## Basic use

Create a normal M5 route plan, map each opaque candidate ID to an adapter, and
pass the plan and an OpenAI-compatible chat-completion payload to the
gateway. The gateway tries candidates in the plan's ranked order.
The candidate's `resource` is the authoritative outbound model value. Any
caller-supplied `model` field is overwritten so it cannot silently bypass the
selected route. A candidate without a mapped adapter is recorded as
`adapter_unavailable`, then normal ranked fallback continues.
`GatewayResponse.fallback_used` is true when the successful candidate differs
from `RoutePlan.selected`. Candidate input order does not define the initial
route; the planner's ranking (including priority) does. Skipped or failed
selected candidates retain their attempt codes in the returned or raised
attempt report.

```python
from quotaweave.gateway import OpenAICompatibleAdapter, QuotaWeaveGateway

async def call(route_plan, api_key):
    adapter = OpenAICompatibleAdapter(
        "https://api.example/v1",
        api_key=api_key,  # supply from your application secret source
    )
    gateway = QuotaWeaveGateway({"deployment-a": adapter}, max_retries=1)
    try:
        result = await gateway.complete(
            route_plan, {"messages": [{"role": "user", "content": "Hi"}]}
        )
        return result.response
    finally:
        await adapter.aclose()
```

Callers supply keys directly. QuotaWeave does not discover `.env` files,
resolve credential references for the gateway, or persist these values. Keys
are held in memory and sent only as bearer authorization to the configured
endpoint. Remote endpoints require HTTPS. Plain HTTP is accepted only for
`localhost`, `127.0.0.1`, or `::1` local runtimes. URLs containing userinfo,
query strings, or fragments are rejected.

## Retry, fallback, and streaming

The gateway uses the M5 plan as a snapshot and does not reserve quota. It
retries timeouts, transport errors, HTTP 429, and HTTP 5xx responses up to the
configured per-candidate retry limit (0–10). Other HTTP failures move to the
next candidate. Errors returned to callers contain safe status classifications
and attempt metadata, not provider response bodies or credentials.

Request and response transforms are optional synchronous callables. Transform
failures produce a generic `GatewayTransformError` without exposing exception
contents. Streaming yields raw response bytes. A retry or fallback can occur
before any bytes reach the caller; after output starts, the gateway will not
replay the request or splice another candidate's stream. Cancellation closes
the active stream. Internally created HTTP clients should be closed with
`aclose()`; clients passed to the adapter remain caller-owned.

## Scope and limitations

The initial adapter implements OpenAI-compatible `/chat/completions` requests
and byte streaming. There are no provider-specific request/response
translators, credential-store integration, automatic discovery, quota
reservation, live provider checks, or built-in rate-limit strategy. Mock
transport tests verify HTTP behavior; live inference is unverified. See
[`routing.md`](routing.md), [`ARCHITECTURE.md`](ARCHITECTURE.md), and
decision D-022 in [`DECISIONS.md`](DECISIONS.md).
