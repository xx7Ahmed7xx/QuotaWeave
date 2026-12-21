"""Provider adapter contracts and implementations."""

from quotaweave.adapters.active import (
    ActiveCheckResult,
    ActiveProviderAdapter,
    CheckState,
    PassiveObservationAdapter,
    RetryPolicy,
    normalize_http_failure,
)
from quotaweave.adapters.contracts import (
    AdapterError,
    AdapterErrorCode,
    AdapterResult,
    QuotaProviderAdapter,
)
from quotaweave.adapters.openai import OpenAIRateLimitAdapter
from quotaweave.adapters.openai_admin import (
    OpenAIProjectRateLimitAdapter,
    OpenAIProjectRateLimitClient,
)
from quotaweave.adapters.openai_evidence import OpenAIResponseEvidenceAdapter
from quotaweave.adapters.published_policy import PublishedPolicyEvidenceAdapter

__all__ = [
    "AdapterError",
    "AdapterErrorCode",
    "AdapterResult",
    "ActiveCheckResult",
    "ActiveProviderAdapter",
    "CheckState",
    "OpenAIRateLimitAdapter",
    "OpenAIProjectRateLimitAdapter",
    "OpenAIProjectRateLimitClient",
    "OpenAIResponseEvidenceAdapter",
    "PassiveObservationAdapter",
    "PublishedPolicyEvidenceAdapter",
    "QuotaProviderAdapter",
    "RetryPolicy",
    "normalize_http_failure",
]
