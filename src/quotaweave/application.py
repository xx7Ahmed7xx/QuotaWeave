"""Shared SDK/CLI application services for profiles and quota intelligence."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from quotaweave.adapters.active import ActiveCheckResult, CheckState
from quotaweave.adapters.openai_admin import OpenAIProjectRateLimitClient
from quotaweave.credentials import (
    CredentialError,
    CredentialStore,
    SystemCredentialStore,
    resolve_credential,
)
from quotaweave.domain.evidence import (
    Assessment,
    CollectionMethod,
    Evidence,
    EvidenceKind,
    Measurement,
    MeasurementKind,
)
from quotaweave.domain.models import QuotaStatus
from quotaweave.profiles import (
    CredentialReference,
    ProfileConfig,
    ProfileConfigError,
    ProfileFile,
    ProviderProfile,
)
from quotaweave.storage.contract import EvidenceStorage, QuotaStorage, SaveResult


class ApplicationStorage(QuotaStorage, EvidenceStorage, Protocol):
    """Storage features used by SDK and CLI application services."""


class ApplicationError(RuntimeError):
    """Safe application-level failure suitable for CLI/API reporting."""


@dataclass(frozen=True, slots=True)
class CheckRun:
    """Provider check result plus the count of evidence records persisted."""

    profile_id: str
    result: ActiveCheckResult
    persisted_count: int = 0


class QuotaWeave:
    """Shared application facade used directly by the SDK and CLI.

    The service accepts storage and credential dependencies so callers can use
    SQLite, in-memory storage, fake stores, or deployment-specific ports. No
    profile discovery or credential scanning occurs.
    """

    def __init__(
        self,
        *,
        storage: ApplicationStorage | None = None,
        profile_file: ProfileFile | None = None,
        credential_store: CredentialStore | None = None,
        environ: Mapping[str, str] | None = None,
        openai_client: OpenAIProjectRateLimitClient | None = None,
    ) -> None:
        self.storage = storage
        self.profile_file = profile_file
        self.credential_store = credential_store
        self.environ = os.environ if environ is None else environ
        self._openai_client = (
            openai_client if openai_client is not None else OpenAIProjectRateLimitClient()
        )

    def list_profiles(self) -> tuple[ProviderProfile, ...]:
        """List non-secret profiles from the explicitly selected file."""
        return self._profiles().profiles

    def get_profile(self, profile_id: str) -> ProviderProfile:
        """Return one configured profile or a safe not-found error."""
        profile = self._profiles().get(profile_id)
        if profile is None:
            raise ApplicationError("profile not found")
        return profile

    def save_profile(self, profile: ProviderProfile) -> None:
        """Add or replace validated non-secret profile metadata."""
        config = self._profiles()
        self._profile_file().save(config.put(profile))

    def remove_profile(self, profile_id: str, *, delete_credentials: bool = False) -> None:
        """Remove a profile; keyring deletion requires an explicit opt-in."""
        config = self._profiles()
        profile = config.get(profile_id)
        if profile is None:
            raise ApplicationError("profile not found")
        keyring_names = [
            reference.name
            for reference in profile.credentials.values()
            if reference.source == "keyring"
        ]
        if keyring_names and not delete_credentials:
            raise ApplicationError(
                "profile has keyring credentials; pass --delete-credentials to remove them"
            )
        self._profile_file().save(config.remove(profile.profile_id))
        if keyring_names:
            store = self._credential_store()
            try:
                for name in keyring_names:
                    store.delete(profile.profile_id, name)
            except CredentialError:
                raise ApplicationError(
                    "profile removed, but secure credential cleanup may be incomplete"
                ) from None

    def configure_credential(
        self,
        profile_id: str,
        name: str,
        *,
        value: str | None = None,
        environment_variable: str | None = None,
    ) -> CredentialReference:
        """Set a keyring value or an explicit environment-variable reference."""
        if bool(value) == bool(environment_variable):
            raise ApplicationError("provide exactly one credential value or environment reference")
        config = self._profiles()
        profile = config.get(profile_id)
        if profile is None:
            raise ApplicationError("profile not found")
        credentials = dict(profile.credentials)
        if environment_variable is not None:
            reference = CredentialReference("environment", environment_variable)
        else:
            reference = CredentialReference("keyring", name)
            store = self._credential_store()
            previous = store.get(profile.profile_id, name)
            store.set(profile.profile_id, name, value or "")
        updated = ProviderProfile(
            profile.profile_id,
            profile.provider,
            {**credentials, name: reference},
            profile.scope_type,
            profile.scope_id,
            profile.settings,
        )
        try:
            self._profile_file().save(config.put(updated))
        except (OSError, ProfileConfigError):
            if reference.source == "keyring":
                if previous is None:
                    store.delete(profile.profile_id, name)
                else:
                    store.set(profile.profile_id, name, previous)
            raise ApplicationError("profile configuration could not be saved") from None
        return reference

    def remove_credential(self, profile_id: str, name: str) -> None:
        """Remove a reference and then delete its keyring value when applicable."""
        config = self._profiles()
        profile = config.get(profile_id)
        if profile is None:
            raise ApplicationError("profile not found")
        credentials = dict(profile.credentials)
        reference = credentials.pop(name, None)
        if reference is None:
            raise ApplicationError("credential reference not found")
        updated = ProviderProfile(
            profile.profile_id,
            profile.provider,
            credentials,
            profile.scope_type,
            profile.scope_id,
            profile.settings,
        )
        self._profile_file().save(config.put(updated))
        if reference.source == "keyring":
            try:
                self._credential_store().delete(profile.profile_id, reference.name)
            except CredentialError:
                raise ApplicationError(
                    "credential reference removed, but secure credential cleanup may be incomplete"
                ) from None

    def check_profile(self, profile_id: str) -> CheckRun:
        """Run an explicitly configured provider check and persist its evidence."""
        profile = self.get_profile(profile_id)
        if profile.provider != "openai":
            return CheckRun(
                profile.profile_id,
                ActiveCheckResult(
                    profile.provider, CheckState.UNSUPPORTED,
                    reason="no active check adapter is registered for this provider",
                ),
            )
        if profile.scope_type != "project" or not profile.scope_id:
            return CheckRun(
                profile.profile_id,
                ActiveCheckResult(
                    profile.provider, CheckState.INVALID_RESPONSE,
                    reason="OpenAI admin checks require an explicit project scope",
                ),
            )
        try:
            api_key = resolve_credential(
                profile,
                "admin_api_key",
                store=self.credential_store,
                environ=self.environ,
            )
        except CredentialError:
            return CheckRun(
                profile.profile_id,
                ActiveCheckResult(
                    profile.provider,
                    CheckState.AUTH_FAILURE,
                    reason="configured admin credential is unavailable",
                ),
            )
        result = self._openai_client.check(
            profile.scope_id,
            api_key,
            profile_id=profile.profile_id,
        )
        persisted = 0
        if result.state == CheckState.SUCCESS:
            storage = self._evidence_storage()
            persisted = sum(storage.save_evidence(item) for item in result.evidence)
        return CheckRun(profile.profile_id, result, persisted)

    def record(self, status: QuotaStatus) -> SaveResult:
        """Record a compatible legacy quota status."""
        return self._quota_storage().save(status)

    def record_evidence(self, evidence: Evidence) -> bool:
        """Validate and persist one rich evidence item; return whether it was new.

        Saving new evidence invalidates the affected assessment. Rebuild it
        explicitly with the caller's freshness policy after ingestion.
        """
        if not isinstance(evidence, Evidence):
            raise ValueError("evidence must be an Evidence instance")
        if not isinstance(evidence.kind, EvidenceKind):
            raise ValueError("evidence kind is invalid")
        if not isinstance(evidence.method, CollectionMethod):
            raise ValueError("evidence collection method is invalid")
        if type(evidence.confidence) not in {int, float}:
            raise ValueError("evidence confidence must be a number")
        try:
            if any(not isinstance(item.kind, MeasurementKind) for item in evidence.measurements):
                raise ValueError("measurement kind is invalid")
            measurements = tuple(
                Measurement(
                    name=item.name,
                    kind=item.kind,
                    unit=item.unit,
                    value=item.value,
                    window_seconds=item.window_seconds,
                    reset_at=item.reset_at,
                )
                for item in evidence.measurements
            )
            validated = Evidence(
                provider=evidence.provider,
                resource=evidence.resource,
                scope_id=evidence.scope_id,
                kind=evidence.kind,
                method=evidence.method,
                observed_at=evidence.observed_at,
                collected_at=evidence.collected_at,
                confidence=float(evidence.confidence),
                measurements=measurements,
                profile_id=evidence.profile_id,
                provenance=evidence.provenance,
            )
        except (AttributeError, TypeError, ValueError) as error:
            raise ValueError("evidence failed domain validation") from error
        return self._evidence_storage().save_evidence(validated)

    def list_statuses(self) -> list[QuotaStatus]:
        """List compatible resolved statuses."""
        return self._quota_storage().list_all()

    def get_status(self, provider: str, resource: str) -> QuotaStatus | None:
        """Get one compatible resolved status."""
        return self._quota_storage().get(provider, resource)

    def history(self, provider: str, resource: str) -> list[QuotaStatus]:
        """Return legacy status history when the configured storage supports it."""
        storage = self._quota_storage()
        method = getattr(storage, "list_observations", None)
        if method is None:
            return []
        return method(provider, resource)

    def evidence(self, provider: str, resource: str, scope_id: str) -> list[Evidence]:
        """List evidence for one explicit scope."""
        return self._evidence_storage().list_evidence(provider, resource, scope_id)

    def assessment(self, provider: str, resource: str, scope_id: str) -> Assessment | None:
        """Get a previously rebuilt assessment for one explicit scope."""
        return self._evidence_storage().get_assessment(provider, resource, scope_id)

    def rebuild_assessments(
        self, *, now: datetime, max_age: timedelta, limited_at_or_below: float = 0.1
    ) -> int:
        """Rebuild the scoped assessment projection using explicit policy."""
        return self._evidence_storage().rebuild_assessments(
            now=now, max_age=max_age, limited_at_or_below=limited_at_or_below
        )

    def _profiles(self) -> ProfileConfig:
        return self._profile_file().load()

    def _profile_file(self) -> ProfileFile:
        if self.profile_file is None:
            raise ApplicationError("an explicit profile file is required")
        return self.profile_file

    def _credential_store(self) -> CredentialStore:
        return (
            self.credential_store
            if self.credential_store is not None
            else SystemCredentialStore()
        )

    def _quota_storage(self) -> ApplicationStorage:
        if self.storage is None:
            raise ApplicationError("storage is required for this operation")
        return self.storage

    def _evidence_storage(self) -> ApplicationStorage:
        if self.storage is None or not hasattr(self.storage, "list_evidence"):
            raise ApplicationError("configured storage does not support evidence history")
        return self.storage
