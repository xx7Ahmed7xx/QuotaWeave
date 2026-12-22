"""Complete mocked local workflow; no real credentials or network calls."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from quotaweave.adapters import (
    OpenAIProjectRateLimitClient,
    OpenAIResponseEvidenceAdapter,
)
from quotaweave.adapters.http import JsonHttpResponse
from quotaweave.application import QuotaWeave
from quotaweave.domain.evidence import AssessmentState
from quotaweave.profiles import CredentialReference, ProfileFile, ProviderProfile
from quotaweave.storage.sqlite import SQLiteStorage


class MockOpenAITransport:
    """Return a documented response shape without making a provider request."""

    def get(self, _url: str, *, headers: dict[str, str], timeout: float) -> JsonHttpResponse:
        assert headers["Authorization"] == "Bearer mock-only-not-a-real-key"
        assert timeout > 0
        return JsonHttpResponse(
            200,
            {},
            b'{"data":[{"model":"gpt-demo",'
            b'"max_requests_per_1_minute":60,'
            b'"batch_1_day_max_input_tokens":500000}]}',
        )


def main() -> None:
    """Create a profile, mock a check, ingest observations, and explain state."""
    with TemporaryDirectory(prefix="quotaweave-first-use-") as temporary:
        root = Path(temporary)
        profiles = ProfileFile(root / "profiles.json")
        storage_path = root / "quotaweave.sqlite3"
        service = QuotaWeave(
            storage=SQLiteStorage(storage_path),
            profile_file=profiles,
            environ={"QUOTAWEAVE_DEMO_ADMIN_KEY": "mock-only-not-a-real-key"},
            openai_client=OpenAIProjectRateLimitClient(
                transport=MockOpenAITransport(), sleep=lambda _seconds: None
            ),
        )
        profile = ProviderProfile(
            profile_id="demo",
            provider="openai",
            credentials={
                "admin_api_key": CredentialReference(
                    "environment", "QUOTAWEAVE_DEMO_ADMIN_KEY"
                )
            },
            scope_type="project",
            scope_id="proj-demo",
        )
        service.save_profile(profile)
        print("Created non-secret profile with an explicit environment reference.")

        check = service.check_profile("demo")
        print(
            "Mocked admin check:", check.result.state.value,
            f"({check.persisted_count} configured-limit evidence record(s))",
        )

        adapter = OpenAIResponseEvidenceAdapter()
        now = datetime.now(UTC)
        headers = {
            "x-ratelimit-limit-requests": "60",
            "x-ratelimit-remaining-requests": "50",
            "x-ratelimit-reset-requests": "30s",
            "x-ratelimit-limit-tokens": "10000",
            "x-ratelimit-remaining-tokens": "9000",
            "x-ratelimit-reset-tokens": "30s",
        }
        response_scope = "project:proj-demo/model:gpt-demo"
        for evidence in adapter.observe_evidence(
            headers,
            now,
            scope_id=response_scope,
            profile_id="demo",
            provenance="https://api.openai.com/v1/chat/completions",
        ):
            service.record_evidence(evidence)
        stale_scope = "project:proj-demo/model:gpt-stale"
        for evidence in adapter.observe_evidence(
            headers,
            now - timedelta(hours=2),
            scope_id=stale_scope,
            profile_id="demo",
            provenance="https://api.openai.com/v1/chat/completions",
        ):
            service.record_evidence(evidence)

        rebuilt = service.rebuild_assessments(
            now=now,
            max_age=timedelta(minutes=10),
            limited_at_or_below=0.1,
        )
        print(f"Persisted passive response evidence and rebuilt {rebuilt} assessments.")

        configured = service.assessment("openai", "model:gpt-demo", "project:proj-demo")
        current = service.assessment("openai", "requests_per_window", response_scope)
        stale = service.assessment("openai", "requests_per_window", stale_scope)
        for label, assessment in (
            ("Configured limit only", configured),
            ("Recent response headers", current),
            ("Old response headers", stale),
        ):
            if assessment is None:
                raise RuntimeError(f"expected {label} assessment")
            print(f"{label}: {assessment.state.value} — {assessment.reason}")
            print("  evidence:", ", ".join(assessment.evidence_ids))
        assert configured is not None and configured.state == AssessmentState.UNKNOWN
        assert current is not None and current.state == AssessmentState.AVAILABLE
        assert stale is not None and stale.state == AssessmentState.STALE

        recent_history = service.evidence("openai", "requests_per_window", response_scope)
        print(
            "Recent evidence provenance:", recent_history[0].method.value,
            "profile:", recent_history[0].profile_id,
        )
        print("Source reference:", recent_history[0].provenance)
        service.storage.close()


if __name__ == "__main__":
    main()
