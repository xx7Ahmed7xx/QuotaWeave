from datetime import UTC, datetime, timedelta

import pytest

from quotaweave.adapters import OpenAIProjectRateLimitClient
from quotaweave.adapters.http import JsonHttpResponse
from quotaweave.application import QuotaWeave
from quotaweave.domain.evidence import (
    AssessmentState,
    CollectionMethod,
    Evidence,
    EvidenceKind,
    Measurement,
    MeasurementKind,
)
from quotaweave.profiles import CredentialReference, ProfileConfig, ProfileFile, ProviderProfile
from quotaweave.storage.memory import InMemoryStorage


def test_memory_storage_preserves_case_sensitive_scope_identifiers():
    storage = InMemoryStorage()
    common = dict(
        provider="p",
        resource="r",
        kind=EvidenceKind.PROVIDER_REPORTED,
        method=CollectionMethod.ACTIVE_API,
        observed_at=datetime(2025, 1, 1, tzinfo=UTC),
        collected_at=datetime(2025, 1, 1, tzinfo=UTC),
        confidence=1,
    )
    upper = Evidence(**common, scope_id="project:ABC")
    lower = Evidence(**common, scope_id="project:abc")

    assert storage.save_evidence(upper)
    assert storage.save_evidence(lower)
    assert storage.list_evidence("P", "R", "project:ABC") == [upper]
    assert storage.list_evidence("p", "r", "project:abc") == [lower]


class FakeTransport:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def get(self, url, *, headers, timeout):
        self.calls.append((url, headers, timeout))
        return JsonHttpResponse(200, {}, self.payload)


def create_profile_file(path, *, provider="openai", source="environment", scope_type="project"):
    profile = ProviderProfile(
        profile_id="primary",
        provider=provider,
        credentials={
            "admin_api_key": CredentialReference(
                source,
                "OPENAI_ADMIN_KEY" if source == "environment" else "admin_api_key",
            )
        },
        scope_type=scope_type,
        scope_id="project-test",
    )
    ProfileFile(path).save(ProfileConfig((profile,)))
    return profile


def test_profile_backed_check_resolves_explicit_env_and_persists_evidence(tmp_path):
    config_path = tmp_path / "profiles.json"
    database_storage = InMemoryStorage()
    secret = "private-admin-key-sentinel"
    create_profile_file(config_path)
    transport = FakeTransport(
        b'{"data":[{"model":"gpt-test","max_requests_per_1_minute":100}]}'
    )
    service = QuotaWeave(
        storage=database_storage,
        profile_file=ProfileFile(config_path),
        environ={"OPENAI_ADMIN_KEY": secret},
        openai_client=OpenAIProjectRateLimitClient(transport=transport, sleep=lambda _: None),
    )

    run = service.check_profile("PRIMARY")

    assert run.result.state.value == "success"
    assert run.persisted_count == 1
    assert run.result.evidence[0].scope_id == "project:project-test"
    assert transport.calls[0][1]["Authorization"] == f"Bearer {secret}"
    assert secret not in ProfileFile(config_path).path.read_text(encoding="utf-8")
    evidence = service.evidence("openai", "model:gpt-test", "project:project-test")
    assert len(evidence) == 1
    assert secret not in repr(evidence)
    assert service.rebuild_assessments(
        now=datetime.now(UTC), max_age=timedelta(hours=1)
    ) == 1
    assessment = service.assessment("openai", "model:gpt-test", "project:project-test")
    assert assessment.state == AssessmentState.UNKNOWN


def test_profile_backed_check_returns_typed_missing_credential_without_request(tmp_path):
    config_path = tmp_path / "profiles.json"
    create_profile_file(config_path)
    transport = FakeTransport(b'{"data":[]}')
    service = QuotaWeave(
        storage=InMemoryStorage(),
        profile_file=ProfileFile(config_path),
        environ={},
        openai_client=OpenAIProjectRateLimitClient(transport=transport),
    )
    run = service.check_profile("primary")
    assert run.result.state.value == "auth_failure"
    assert "credential" in run.result.reason
    assert transport.calls == []


def test_unsupported_provider_and_invalid_scope_do_not_resolve_credentials(tmp_path):
    unsupported_path = tmp_path / "unsupported.json"
    create_profile_file(unsupported_path, provider="future-provider")
    service = QuotaWeave(
        storage=InMemoryStorage(), profile_file=ProfileFile(unsupported_path), environ={}
    )
    assert service.check_profile("primary").result.state.value == "unsupported"

    invalid_scope_path = tmp_path / "bad-scope.json"
    create_profile_file(invalid_scope_path, scope_type="account")
    invalid_scope_service = QuotaWeave(
        storage=InMemoryStorage(), profile_file=ProfileFile(invalid_scope_path), environ={}
    )
    assert invalid_scope_service.check_profile("primary").result.state.value == "invalid_response"


def test_record_evidence_validates_persists_scope_provenance_and_invalidates_assessment():
    storage = InMemoryStorage()
    now = datetime.now(UTC)
    prior = Evidence(
        "openai", "requests_per_window", "project:one/model:gpt-test",
        EvidenceKind.PROVIDER_REPORTED, CollectionMethod.RESPONSE_HEADER,
        now - timedelta(minutes=1), now - timedelta(minutes=1), 1.0,
        measurements=(), profile_id="primary",
        provenance="https://docs.example/rate-limits",
    )
    storage.save_evidence(prior)
    storage.rebuild_assessments(now=now, max_age=timedelta(minutes=5))
    assert storage.get_assessment(
        "openai", "requests_per_window", "project:one/model:gpt-test"
    ) is not None

    service = QuotaWeave(storage=storage)
    incoming = Evidence(
        "OpenAI", "requests_per_window", "project:one/model:gpt-test",
        EvidenceKind.PROVIDER_REPORTED, CollectionMethod.RESPONSE_HEADER,
        now, now, 1.0,
        measurements=(
            Measurement("limit", MeasurementKind.LIMIT, "requests", 60, 60),
            Measurement("used", MeasurementKind.USED, "requests", 13, 60),
        ),
        profile_id="primary",
        provenance="https://provider.example/response-metadata",
    )

    assert service.record_evidence(incoming) is True
    assert service.record_evidence(incoming) is False
    assert storage.get_assessment(
        "openai", "requests_per_window", "project:one/model:gpt-test"
    ) is None
    stored = service.evidence("openai", "requests_per_window", "project:one/model:gpt-test")
    assert incoming in stored
    assert stored[-1].profile_id == "primary"
    assert stored[-1].provenance == "https://provider.example/response-metadata"
    assert service.rebuild_assessments(now=now, max_age=timedelta(minutes=5)) == 1
    assert storage.get_assessment(
        "openai", "requests_per_window", "project:one/model:gpt-test"
    ).state == AssessmentState.AVAILABLE


def test_record_evidence_rejects_invalid_or_non_evidence_input():
    service = QuotaWeave(storage=InMemoryStorage())
    with pytest.raises(ValueError, match="Evidence instance"):
        service.record_evidence({"provider": "openai"})

    evidence = Evidence(
        "openai", "requests_per_window", "project:one", EvidenceKind.OBSERVED,
        CollectionMethod.RESPONSE_HEADER, datetime.now(UTC), datetime.now(UTC), 0.5,
    )
    object.__setattr__(evidence, "confidence", True)
    with pytest.raises(ValueError, match="confidence"):
        service.record_evidence(evidence)


def test_falsey_custom_credential_store_and_openai_client_are_preserved():
    class FalseyCredentialStore:
        def __bool__(self):
            return False

    class FalseyOpenAIClient:
        def __bool__(self):
            return False

    credential_store = FalseyCredentialStore()
    openai_client = FalseyOpenAIClient()
    service = QuotaWeave(credential_store=credential_store, openai_client=openai_client)
    assert service._credential_store() is credential_store
    assert service._openai_client is openai_client
