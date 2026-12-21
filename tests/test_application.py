from datetime import UTC, datetime, timedelta

from quotaweave.adapters import OpenAIProjectRateLimitClient
from quotaweave.adapters.http import JsonHttpResponse
from quotaweave.application import QuotaWeave
from quotaweave.domain.evidence import (
    AssessmentState,
    CollectionMethod,
    Evidence,
    EvidenceKind,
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
