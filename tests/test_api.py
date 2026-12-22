import json
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pytest

from quotaweave.adapters.http import JsonHttpResponse
from quotaweave.adapters.openai_admin import OpenAIProjectRateLimitClient
from quotaweave.api import LocalAPIServer, _status_record
from quotaweave.application import QuotaWeave
from quotaweave.domain.evidence import (
    CollectionMethod,
    Evidence,
    EvidenceKind,
    Measurement,
    MeasurementKind,
)
from quotaweave.domain.models import ObservationSource, QuotaStatus
from quotaweave.profiles import ProfileFile
from quotaweave.storage.memory import InMemoryStorage
from quotaweave.storage.sqlite import SQLiteStorage


def call_api(server, path, *, method="GET", body=None, token=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(
        f"http://127.0.0.1:{server.address[1]}{path}",
        data=data,
        headers=headers,
        method=method,
    )
    try:
        response = urlopen(request, timeout=3)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.loads(response.read())


def test_zero_limit_positive_usage_api_record_serializes_as_json_null():
    status = QuotaStatus(
        "provider", "requests", 0, 1, "requests", datetime(2025, 1, 1, tzinfo=UTC),
        ObservationSource.PROVIDER_REPORTED, 1.0,
    )
    record = _status_record(status)
    assert record["utilization"] is None
    assert json.loads(json.dumps(record, allow_nan=False))["utilization"] is None


def make_service(tmp_path, storage=None, *, environ=None, openai_client=None):
    return QuotaWeave(
        storage=storage if storage is not None else InMemoryStorage(),
        profile_file=ProfileFile(tmp_path / "profiles.json"),
        environ=environ,
        openai_client=openai_client,
    )


def test_local_api_serves_status_history_evidence_and_assessment(tmp_path):
    now = datetime.now(UTC)
    status = QuotaStatus(
        "openai", "requests", 100, 60, "requests", now,
        ObservationSource.PROVIDER_REPORTED, 1.0,
    )
    evidence = Evidence(
        "openai", "model:gpt-test", "Project:ABC", EvidenceKind.PROVIDER_REPORTED,
        CollectionMethod.RESPONSE_HEADER, now, now, 1.0,
        measurements=(
            Measurement("limit", MeasurementKind.LIMIT, "requests", 100),
            Measurement("used", MeasurementKind.USED, "requests", 60),
        ),
    )
    with SQLiteStorage(tmp_path / "api.db") as storage:
        storage.save(status)
        storage.save_evidence(evidence)
        storage.rebuild_assessments(now=now, max_age=timedelta(hours=1))

        with LocalAPIServer(make_service(tmp_path, storage), port=0) as server:
            code, health = call_api(server, "/api/v1/health")
            assert code == 200
            assert health == {"api_version": "v1", "status": "ok"}

            code, statuses = call_api(server, "/api/v1/statuses")
            assert code == 200
            assert statuses["statuses"][0]["remaining"] == 40
            code, current = call_api(server, "/api/v1/statuses/openai/requests")
            assert code == 200
            assert current["provider"] == "openai"
            query = urlencode({"provider": "openai", "resource": "requests"})
            code, history = call_api(server, f"/api/v1/history?{query}")
            assert code == 200
            assert len(history["observations"]) == 1

            query = urlencode(
                {"provider": "openai", "resource": "model:gpt-test", "scope": "Project:ABC"}
            )
            code, records = call_api(server, f"/api/v1/evidence?{query}")
            assert code == 200
            assert records["evidence"][0]["scope_id"] == "Project:ABC"
            code, assessment = call_api(server, f"/api/v1/assessments?{query}")
            assert code == 200
            assert assessment["state"] == "available"


def test_profile_api_creates_non_secret_profile_and_rejects_duplicate(tmp_path):
    service = make_service(tmp_path)
    profile = {
        "id": "work",
        "provider": "openai",
        "credentials": {
            "admin_api_key": {"source": "environment", "name": "OPENAI_ADMIN_KEY"}
        },
        "scope": {"type": "project", "id": "project-1"},
        "settings": {},
    }
    with LocalAPIServer(service, port=0) as server:
        code, created = call_api(server, "/api/v1/profiles", method="POST", body=profile)
        assert code == 201
        assert created["credentials"]["admin_api_key"]["name"] == "OPENAI_ADMIN_KEY"
        code, listed = call_api(server, "/api/v1/profiles")
        assert code == 200
        assert listed["profiles"] == [created]
        code, duplicate = call_api(server, "/api/v1/profiles", method="POST", body=profile)
        assert code == 409
        assert duplicate["error"]["code"] == "already_exists"
        invalid = {**profile, "settings": {"api_key": "sentinel-secret-value"}}
        code, failure = call_api(server, "/api/v1/profiles", method="POST", body=invalid)
        assert code == 400
        assert "sentinel-secret-value" not in json.dumps(failure)


def test_profile_check_api_uses_explicit_reference_and_returns_evidence(tmp_path):
    class FakeTransport:
        def get(self, url, *, headers, timeout):
            assert headers["Authorization"] == "Bearer test-secret-admin-key"
            return JsonHttpResponse(
                200, {}, b'{"data":[{"model":"gpt-test","max_requests_per_1_minute":60}]}'
            )

    client = OpenAIProjectRateLimitClient(transport=FakeTransport(), sleep=lambda _: None)
    service = make_service(
        tmp_path,
        environ={"OPENAI_ADMIN_KEY": "test-secret-admin-key"},
        openai_client=client,
    )
    profile = {
        "id": "work",
        "provider": "openai",
        "credentials": {
            "admin_api_key": {"source": "environment", "name": "OPENAI_ADMIN_KEY"}
        },
        "scope": {"type": "project", "id": "project-1"},
        "settings": {},
    }
    with LocalAPIServer(service, port=0) as server:
        assert call_api(server, "/api/v1/profiles", method="POST", body=profile)[0] == 201
        code, result = call_api(
            server, "/api/v1/profiles/work/check", method="POST", body={}
        )
        assert code == 200
        assert result["state"] == "success"
        assert result["persisted_count"] == 1
        assert "test-secret-admin-key" not in json.dumps(result)


def test_api_ingests_evidence_with_scope_provenance_auth_and_idempotency(tmp_path):
    now = datetime.now(UTC).isoformat()
    body = {
        "provider": "openai",
        "resource": "requests_per_window",
        "scope_id": "project:demo/model:gpt-test",
        "profile_id": "demo",
        "kind": "provider_reported",
        "method": "response_header",
        "observed_at": now,
        "collected_at": now,
        "confidence": 1.0,
        "provenance": "https://provider.example/response-metadata",
        "measurements": [
            {
                "name": "limit", "kind": "limit", "unit": "requests",
                "value": "60", "window_seconds": 60, "reset_at": None,
            },
            {
                "name": "used", "kind": "used", "unit": "requests",
                "value": "13", "window_seconds": 60, "reset_at": None,
            },
        ],
    }
    token = "m9-api-ingestion-test-token-with-over-32-chars"
    with SQLiteStorage(tmp_path / "evidence-api.db") as storage:
        service = make_service(tmp_path, storage)
        with LocalAPIServer(service, token=token, port=0) as server:
            code, denied = call_api(server, "/api/v1/evidence", method="POST", body=body)
            assert code == 401
            assert denied["error"]["code"] == "unauthorized"

            code, created = call_api(
                server, "/api/v1/evidence", method="POST", body=body, token=token
            )
            assert code == 201
            assert created["created"] is True
            assert created["evidence"]["scope_id"] == "project:demo/model:gpt-test"
            assert created["evidence"]["profile_id"] == "demo"
            assert created["evidence"]["provenance"] == body["provenance"]

            code, duplicate = call_api(
                server, "/api/v1/evidence", method="POST", body=body, token=token
            )
            assert code == 200
            assert duplicate["created"] is False

            query = urlencode(
                {
                    "provider": "openai",
                    "resource": "requests_per_window",
                    "scope": "project:demo/model:gpt-test",
                }
            )
            assert call_api(server, f"/api/v1/evidence?{query}", token=token)[1][
                "evidence"
            ][0]["id"] == created["evidence"]["id"]
            assert call_api(
                server,
                "/api/v1/assessments/rebuild",
                method="POST",
                body={"max_age_seconds": 300},
                token=token,
            )[1]["rebuilt"] == 1
            assessment = call_api(server, f"/api/v1/assessments?{query}", token=token)[1]
            assert assessment["state"] == "available"


def test_api_evidence_ingestion_rejects_invalid_values_without_persistence(tmp_path):
    now = datetime.now(UTC).isoformat()
    body = {
        "provider": "openai", "resource": "requests_per_window", "scope_id": "project:demo",
        "kind": "provider_reported", "method": "response_header", "observed_at": now,
        "collected_at": now, "confidence": True, "measurements": [],
    }
    with SQLiteStorage(tmp_path / "invalid-evidence-api.db") as storage:
        with LocalAPIServer(make_service(tmp_path, storage), port=0) as server:
            code, result = call_api(server, "/api/v1/evidence", method="POST", body=body)
            assert code == 400
            assert result["error"]["code"] == "invalid_evidence"
            assert storage.list_evidence("openai", "requests_per_window", "project:demo") == []

            body["confidence"] = 1.0
            body["provenance"] = "Bearer test-only-placeholder"
            code, result = call_api(server, "/api/v1/evidence", method="POST", body=body)
            assert code == 400
            assert result["error"]["code"] == "invalid_evidence"
            assert "test-only-placeholder" not in json.dumps(result)


def test_api_authentication_and_non_loopback_policy(tmp_path):
    service = make_service(tmp_path)
    token = "randomized-test-token-with-at-least-32-characters"
    with pytest.raises(ValueError, match="non-loopback"):
        LocalAPIServer(service, host="0.0.0.0", port=0)
    with pytest.raises(ValueError, match="non-loopback"):
        LocalAPIServer(service, host="0.0.0.0", token=token, port=0)
    with pytest.raises(ValueError, match="32 characters"):
        LocalAPIServer(service, token="short", port=0)
    with LocalAPIServer(service, token=token, port=0) as server:
        code, denied = call_api(server, "/api/v1/health")
        assert code == 401
        assert token not in json.dumps(denied)
        code, denied = call_api(server, "/api/v1/health", token="wrong-token")
        assert code == 401
        code, allowed = call_api(server, "/api/v1/health", token=token)
        assert code == 200
        assert allowed["status"] == "ok"


def test_api_rejects_invalid_queries_bodies_and_unknown_routes(tmp_path):
    with LocalAPIServer(make_service(tmp_path), port=0) as server:
        code, missing = call_api(server, "/api/v1/evidence?provider=openai")
        assert code == 400
        assert missing["error"]["code"] == "invalid_request"
        code, unknown = call_api(server, "/api/v9/health")
        assert code == 404
        code, invalid_body = call_api(
            server, "/api/v1/assessments/rebuild", method="POST", body={"max_age_seconds": -1}
        )
        assert code == 400
        assert invalid_body["error"]["code"] == "invalid_request"
        connection = HTTPConnection("127.0.0.1", server.address[1], timeout=3)
        connection.putrequest("POST", "/api/v1/assessments/rebuild")
        connection.putheader("Content-Type", "application/json")
        connection.putheader("Content-Length", str(64 * 1024 + 1))
        connection.endheaders()
        response = connection.getresponse()
        large_body = json.loads(response.read())
        connection.close()
        assert response.status == 413
        assert large_body["error"]["code"] == "body_too_large"
        code, missing_profile = call_api(server, "/api/v1/profiles/missing")
        assert code == 404
