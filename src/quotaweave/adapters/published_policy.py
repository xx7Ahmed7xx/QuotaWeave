"""Explicit normalization of user-verified published provider policy values."""

from datetime import datetime

from quotaweave.domain.evidence import (
    CollectionMethod,
    Evidence,
    EvidenceKind,
    Measurement,
)


class PublishedPolicyEvidenceAdapter:
    """Build evidence from supplied documented values without scraping.

    The caller is responsible for extracting values from an official/public
    source and passing a safe provenance URL or document reference. The result
    is explicitly published-policy evidence, never live remaining quota.
    """

    def create(
        self,
        *,
        provider: str,
        resource: str,
        scope_id: str,
        measurements: tuple[Measurement, ...],
        provenance: str,
        collected_at: datetime,
        confidence: float = 0.7,
        profile_id: str | None = None,
    ) -> Evidence:
        """Create a non-secret evidence record from explicit documented data."""
        if not provenance.strip():
            raise ValueError("published policy provenance is required")
        if not measurements:
            raise ValueError("published policy requires at least one measurement")
        return Evidence(
            provider=provider,
            resource=resource,
            scope_id=scope_id,
            profile_id=profile_id,
            kind=EvidenceKind.PUBLISHED_POLICY,
            method=CollectionMethod.DOCUMENTATION,
            observed_at=collected_at,
            collected_at=collected_at,
            confidence=confidence,
            measurements=measurements,
            provenance=provenance,
        )
