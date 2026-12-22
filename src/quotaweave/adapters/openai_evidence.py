"""Evidence adapter for passive OpenAI response-header observations."""

from collections.abc import Mapping
from datetime import datetime

from quotaweave.adapters.openai import OpenAIRateLimitAdapter
from quotaweave.domain.evidence import (
    CollectionMethod,
    Evidence,
    EvidenceKind,
    Measurement,
    MeasurementKind,
)


class OpenAIResponseEvidenceAdapter:
    """Map caller-supplied rate-limit headers into scoped rich evidence."""

    def __init__(self, parser: OpenAIRateLimitAdapter | None = None) -> None:
        self._parser = parser if parser is not None else OpenAIRateLimitAdapter()

    def observe_evidence(
        self,
        headers: Mapping[str, str],
        observed_at: datetime,
        *,
        scope_id: str,
        profile_id: str | None = None,
        provenance: str | None = None,
    ) -> tuple[Evidence, ...]:
        """Return one evidence record per supported rate-limit dimension."""
        if not scope_id.strip():
            raise ValueError("scope_id cannot be empty")
        result = self._parser.observe(headers, observed_at)
        records = []
        for status in result.observations:
            measurements = [
                Measurement("limit", MeasurementKind.LIMIT, status.unit, status.limit),
                Measurement("used", MeasurementKind.USED, status.unit, status.used),
            ]
            records.append(
                Evidence(
                    provider=status.provider,
                    resource=status.resource,
                    scope_id=scope_id,
                    profile_id=profile_id,
                    kind=EvidenceKind.PROVIDER_REPORTED,
                    method=CollectionMethod.RESPONSE_HEADER,
                    observed_at=observed_at,
                    collected_at=observed_at,
                    confidence=status.confidence,
                    measurements=tuple(
                        Measurement(
                            item.name,
                            item.kind,
                            item.unit,
                            item.value,
                            item.window_seconds,
                            status.reset_at,
                        )
                        for item in measurements
                    ),
                    provenance=provenance,
                )
            )
        return tuple(records)
