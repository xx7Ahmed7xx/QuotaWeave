"""Versioned local HTTP API over the shared QuotaWeave application services."""

from __future__ import annotations

import hmac
import ipaddress
import json
import math
import threading
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from quotaweave.application import ApplicationError, QuotaWeave
from quotaweave.domain.evidence import (
    Assessment,
    CollectionMethod,
    Evidence,
    EvidenceKind,
    Measurement,
    MeasurementKind,
)
from quotaweave.domain.models import QuotaStatus
from quotaweave.profiles import ProfileConfig, ProfileConfigError, ProviderProfile

_API_PREFIX = "/api/v1"
_MAX_BODY_BYTES = 64 * 1024


class _ApiProblem(Exception):
    def __init__(self, status: HTTPStatus, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class _LocalHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class LocalAPIServer:
    """Serve the application facade on loopback by default.

    The server binds only to an IPv4 loopback address because it does not
    provide TLS. Supplying ``token`` requires a minimum of 32 characters and
    protects every endpoint with constant-time bearer-token comparison. The
    server never accepts raw provider credentials; profiles contain references.
    """

    def __init__(
        self,
        service: QuotaWeave,
        *,
        host: str = "127.0.0.1",
        port: int = 8765,
        token: str | None = None,
    ) -> None:
        if not 0 <= port <= 65535:
            raise ValueError("port must be between 0 and 65535")
        if token is not None and len(token) < 32:
            raise ValueError("API bearer token must be at least 32 characters")
        if token is not None and (not token.isascii() or any(char.isspace() for char in token)):
            raise ValueError("API bearer token must be non-whitespace ASCII")
        if not _is_loopback_host(host):
            raise ValueError("non-loopback API binds are not supported")

        self.service = service
        self.host = host
        self.token = token
        handler = _handler_for(service, token)
        self._server = _LocalHTTPServer((host, port), handler)
        self._thread: threading.Thread | None = None

    @property
    def address(self) -> tuple[str, int]:
        """Return the actual bound address, including an ephemeral port."""
        host, port = self._server.server_address[:2]
        return str(host), int(port)

    def serve_forever(self) -> None:
        """Run the server on the calling thread until shutdown."""
        self._server.serve_forever()

    def start(self) -> LocalAPIServer:
        """Start a daemon server thread and return this server."""
        if self._thread is not None:
            raise RuntimeError("API server has already been started")
        self._thread = threading.Thread(
            target=self.serve_forever, name="quotaweave-http", daemon=True
        )
        self._thread.start()
        return self

    def close(self) -> None:
        """Stop the server and release its listening socket."""
        if self._thread is not None:
            self._server.shutdown()
            self._thread.join(timeout=5)
            self._thread = None
        self._server.server_close()

    def __enter__(self) -> LocalAPIServer:
        return self.start()

    def __exit__(self, *_: object) -> None:
        self.close()


def _handler_for(service: QuotaWeave, token: str | None) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "QuotaWeave"
        sys_version = ""

        def log_message(self, _format: str, *args: object) -> None:
            # Avoid logging request paths or any client-supplied header values.
            return

        def do_GET(self) -> None:  # noqa: N802
            self._handle("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._handle("POST")

        def do_DELETE(self) -> None:  # noqa: N802
            self._handle("DELETE")

        def do_PUT(self) -> None:  # noqa: N802
            self._handle("PUT")

        def do_PATCH(self) -> None:  # noqa: N802
            self._handle("PATCH")

        def _handle(self, method: str) -> None:
            if token is not None and not self._authorized():
                self._send_error(
                    HTTPStatus.UNAUTHORIZED,
                    "unauthorized",
                    "a valid bearer token is required",
                    extra_headers={"WWW-Authenticate": "Bearer"},
                )
                return
            try:
                split = urlsplit(self.path)
                if not split.path.startswith(_API_PREFIX + "/"):
                    raise _ApiProblem(HTTPStatus.NOT_FOUND, "not_found", "route not found")
                route = split.path[len(_API_PREFIX) :]
                query = parse_qs(split.query, keep_blank_values=True)
                if method == "GET":
                    payload = self._get(route, query)
                    self._send_json(HTTPStatus.OK, payload)
                elif method == "POST":
                    body = self._read_json()
                    status, payload = self._post(route, body)
                    self._send_json(status, payload)
                else:
                    self._send_error(
                        HTTPStatus.METHOD_NOT_ALLOWED,
                        "method_not_allowed",
                        "HTTP method is not supported",
                        extra_headers={"Allow": "GET, POST"},
                    )
            except _ApiProblem as problem:
                self._send_error(problem.status, problem.code, problem.message)
            except ProfileConfigError as error:
                self._send_error(HTTPStatus.BAD_REQUEST, "invalid_profile", str(error))
            except ApplicationError as error:
                if str(error) == "profile not found":
                    self._send_error(HTTPStatus.NOT_FOUND, "not_found", "profile not found")
                else:
                    self._send_error(HTTPStatus.BAD_REQUEST, "invalid_request", str(error))
            except (OSError, RuntimeError, ValueError):
                # Do not reflect internal exception text: a dependency or
                # provider transport must not leak credentials or raw payloads.
                self._send_error(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    "internal_error",
                    "request could not be completed",
                )
            except Exception:
                self._send_error(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    "internal_error",
                    "request could not be completed",
                )

        def _authorized(self) -> bool:
            header = self.headers.get("Authorization", "")
            scheme, separator, supplied = header.partition(" ")
            return (
                separator == " "
                and scheme.casefold() == "bearer"
                and hmac.compare_digest(supplied.strip(), token or "")
            )

        def _get(self, route: str, query: dict[str, list[str]]) -> object:
            if route == "/health":
                return {"status": "ok", "api_version": "v1"}
            if route == "/profiles":
                return {"profiles": [_profile_record(p) for p in service.list_profiles()]}
            if route.startswith("/profiles/"):
                profile_id = unquote(route.removeprefix("/profiles/"))
                if "/" in profile_id or not profile_id:
                    raise _ApiProblem(HTTPStatus.NOT_FOUND, "not_found", "route not found")
                return _profile_record(service.get_profile(profile_id))
            if route == "/statuses":
                return {"statuses": [_status_record(item) for item in service.list_statuses()]}
            if route.startswith("/statuses/"):
                parts = route.removeprefix("/statuses/").split("/", maxsplit=1)
                if len(parts) != 2:
                    raise _ApiProblem(HTTPStatus.NOT_FOUND, "not_found", "route not found")
                status = service.get_status(unquote(parts[0]), unquote(parts[1]))
                if status is None:
                    raise _ApiProblem(HTTPStatus.NOT_FOUND, "not_found", "status not found")
                return _status_record(status)
            if route == "/history":
                provider, resource = _required_query(query, "provider", "resource")
                return {
                    "observations": [
                        _status_record(item) for item in service.history(provider, resource)
                    ]
                }
            if route == "/evidence":
                provider, resource, scope = _required_query(
                    query, "provider", "resource", "scope"
                )
                return {
                    "evidence": [
                        _evidence_record(item)
                        for item in service.evidence(provider, resource, scope)
                    ]
                }
            if route == "/assessments":
                provider, resource, scope = _required_query(
                    query, "provider", "resource", "scope"
                )
                result = service.assessment(provider, resource, scope)
                if result is None:
                    raise _ApiProblem(HTTPStatus.NOT_FOUND, "not_found", "assessment not found")
                return _assessment_record(result)
            if route.endswith("/check") and route.startswith("/profiles/"):
                raise _ApiProblem(
                    HTTPStatus.METHOD_NOT_ALLOWED,
                    "method_not_allowed",
                    "provider checks require POST",
                )
            if route == "/assessments/rebuild":
                raise _ApiProblem(
                    HTTPStatus.METHOD_NOT_ALLOWED,
                    "method_not_allowed",
                    "assessment rebuild requires POST",
                )
            raise _ApiProblem(HTTPStatus.NOT_FOUND, "not_found", "route not found")

        def _post(self, route: str, body: dict[str, Any]) -> tuple[HTTPStatus, object]:
            if route == "/profiles":
                if set(body) != {"id", "provider", "credentials", "scope", "settings"}:
                    raise _ApiProblem(
                        HTTPStatus.BAD_REQUEST,
                        "invalid_profile",
                        "profile must contain id, provider, credentials, scope and settings",
                    )
                parsed = ProfileConfig.from_dict({"version": 1, "profiles": [body]})
                profile = parsed.profiles[0]
                if any(item.profile_id == profile.profile_id for item in service.list_profiles()):
                    raise _ApiProblem(
                        HTTPStatus.CONFLICT, "already_exists", "profile already exists"
                    )
                service.save_profile(profile)
                return HTTPStatus.CREATED, _profile_record(profile)
            if route == "/evidence":
                evidence = _parse_evidence(body)
                created = service.record_evidence(evidence)
                return (HTTPStatus.CREATED if created else HTTPStatus.OK), {
                    "created": created,
                    "evidence": _evidence_record(evidence),
                }
            if route.startswith("/profiles/") and route.endswith("/check"):
                profile_id = unquote(route.removeprefix("/profiles/").removesuffix("/check"))
                if not profile_id or "/" in profile_id or body:
                    raise _ApiProblem(
                        HTTPStatus.BAD_REQUEST,
                        "invalid_request",
                        "provider check takes no request body",
                    )
                run = service.check_profile(profile_id)
                return HTTPStatus.OK, {
                    "profile": run.profile_id,
                    "provider": run.result.provider,
                    "state": run.result.state.value,
                    "reason": run.result.reason,
                    "persisted_count": run.persisted_count,
                    "evidence": [_evidence_record(item) for item in run.result.evidence],
                }
            if route == "/assessments/rebuild":
                age = body.get("max_age_seconds")
                threshold = body.get("limited_at_or_below", 0.1)
                if (
                    set(body) - {"max_age_seconds", "limited_at_or_below"}
                    or not isinstance(age, (int, float))
                    or isinstance(age, bool)
                    or not _finite_number(age)
                    or age < 0
                    or age > timedelta.max.total_seconds()
                    or not isinstance(threshold, (int, float))
                    or isinstance(threshold, bool)
                    or not _finite_number(threshold)
                    or not 0 <= threshold <= 1
                ):
                    raise _ApiProblem(
                        HTTPStatus.BAD_REQUEST,
                        "invalid_request",
                        "max_age_seconds and limited_at_or_below must be valid numbers",
                    )
                count = service.rebuild_assessments(
                    now=datetime.now(UTC),
                    max_age=timedelta(seconds=age),
                    limited_at_or_below=threshold,
                )
                return HTTPStatus.OK, {"rebuilt": count}
            raise _ApiProblem(HTTPStatus.NOT_FOUND, "not_found", "route not found")

        def _read_json(self) -> dict[str, Any]:
            if self.headers.get_content_type() != "application/json":
                raise _ApiProblem(
                    HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                    "unsupported_media_type",
                    "request body must use application/json",
                )
            raw_length = self.headers.get("Content-Length")
            try:
                length = int(raw_length or "")
            except ValueError:
                raise _ApiProblem(
                    HTTPStatus.LENGTH_REQUIRED, "length_required", "Content-Length is required"
                ) from None
            if length < 0:
                raise _ApiProblem(HTTPStatus.BAD_REQUEST, "invalid_request", "invalid body length")
            if length > _MAX_BODY_BYTES:
                raise _ApiProblem(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    "body_too_large",
                    "request body exceeds the 64 KiB limit",
                )
            try:
                value = json.loads(self.rfile.read(length))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise _ApiProblem(
                    HTTPStatus.BAD_REQUEST, "invalid_json", "request body must be valid JSON"
                ) from None
            if not isinstance(value, dict):
                raise _ApiProblem(
                    HTTPStatus.BAD_REQUEST, "invalid_json", "request body must be a JSON object"
                )
            return value

        def _send_error(
            self,
            status: HTTPStatus,
            code: str,
            message: str,
            *,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            self._send_json(status, {"error": {"code": code, "message": message}}, extra_headers)

        def _send_json(
            self,
            status: HTTPStatus,
            payload: object,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            body = json.dumps(payload, indent=2, sort_keys=True, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for name, value in (extra_headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

    return Handler


def _is_loopback_host(host: str) -> bool:
    if host.casefold() == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
        return address.version == 4 and address.is_loopback
    except ValueError:
        return False


def _finite_number(value: int | float) -> bool:
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _required_query(query: dict[str, list[str]], *names: str) -> tuple[str, ...]:
    values: list[str] = []
    for name in names:
        entries = query.get(name)
        if entries is None or len(entries) != 1 or not entries[0].strip():
            raise _ApiProblem(
                HTTPStatus.BAD_REQUEST,
                "invalid_request",
                f"query parameter {name} must be supplied exactly once",
            )
        values.append(entries[0])
    return tuple(values)


def _profile_record(profile: ProviderProfile) -> dict[str, object]:
    return {
        "id": profile.profile_id,
        "provider": profile.provider,
        "credentials": {
            name: {"source": reference.source, "name": reference.name}
            for name, reference in sorted(profile.credentials.items())
        },
        "scope": {"type": profile.scope_type, "id": profile.scope_id},
        "settings": profile.settings,
    }


def _parse_evidence(body: dict[str, Any]) -> Evidence:
    """Parse a strict, non-secret rich evidence request payload."""
    required = {
        "provider",
        "resource",
        "scope_id",
        "kind",
        "method",
        "observed_at",
        "collected_at",
        "confidence",
        "measurements",
    }
    optional = {"profile_id", "provenance"}
    if not required <= body.keys() or body.keys() - required - optional:
        raise _ApiProblem(
            HTTPStatus.BAD_REQUEST,
            "invalid_evidence",
            "evidence fields are missing or unsupported",
        )
    try:
        confidence = body["confidence"]
        if type(confidence) not in {int, float} or not _finite_number(confidence):
            raise ValueError
        if not isinstance(body["measurements"], list):
            raise ValueError
        measurements = []
        for item in body["measurements"]:
            if not isinstance(item, dict) or set(item) != {
                "name", "kind", "unit", "value", "window_seconds", "reset_at"
            }:
                raise ValueError
            value = item["value"]
            if value is not None:
                if isinstance(value, bool) or not isinstance(value, (str, int, float)):
                    raise ValueError
                value = Decimal(str(value))
            window = item["window_seconds"]
            if window is not None and type(window) is not int:
                raise ValueError
            reset_at = item["reset_at"]
            if reset_at is not None:
                if not isinstance(reset_at, str):
                    raise ValueError
                reset_at = datetime.fromisoformat(reset_at)
            measurements.append(
                Measurement(
                    name=item["name"],
                    kind=MeasurementKind(item["kind"]),
                    unit=item["unit"],
                    value=value,
                    window_seconds=window,
                    reset_at=reset_at,
                )
            )
        for field in ("provider", "resource", "scope_id"):
            if not isinstance(body[field], str):
                raise ValueError
        profile_id = body.get("profile_id")
        provenance = body.get("provenance")
        if profile_id is not None and not isinstance(profile_id, str):
            raise ValueError
        if provenance is not None and not isinstance(provenance, str):
            raise ValueError
        return Evidence(
            provider=body["provider"],
            resource=body["resource"],
            scope_id=body["scope_id"],
            kind=EvidenceKind(body["kind"]),
            method=CollectionMethod(body["method"]),
            observed_at=_parse_timestamp(body["observed_at"]),
            collected_at=_parse_timestamp(body["collected_at"]),
            confidence=float(confidence),
            measurements=tuple(measurements),
            profile_id=profile_id,
            provenance=provenance,
        )
    except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError, OverflowError):
        raise _ApiProblem(
            HTTPStatus.BAD_REQUEST,
            "invalid_evidence",
            "evidence failed domain validation",
        ) from None


def _parse_timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp must be a string")
    return datetime.fromisoformat(value)


def _status_record(status: QuotaStatus) -> dict[str, object]:
    return {
        "provider": status.provider,
        "resource": status.resource,
        "limit": status.limit,
        "used": status.used,
        "remaining": status.remaining,
        "overage": status.overage,
        "unit": status.unit,
        "observed_at": status.observed_at.isoformat(),
        "reset_at": status.reset_at.isoformat() if status.reset_at else None,
        "source": status.source.value,
        "confidence": status.confidence,
        "utilization": status.utilization,
    }


def _evidence_record(evidence: Evidence) -> dict[str, object]:
    return {
        "id": evidence.identity,
        "provider": evidence.provider,
        "resource": evidence.resource,
        "scope_id": evidence.scope_id,
        "profile_id": evidence.profile_id,
        "kind": evidence.kind.value,
        "method": evidence.method.value,
        "observed_at": evidence.observed_at.isoformat(),
        "collected_at": evidence.collected_at.isoformat(),
        "confidence": evidence.confidence,
        "provenance": evidence.provenance,
        "measurements": [
            {
                "name": item.name,
                "kind": item.kind.value,
                "unit": item.unit,
                "value": str(item.value) if item.value is not None else None,
                "window_seconds": item.window_seconds,
                "reset_at": item.reset_at.isoformat() if item.reset_at else None,
            }
            for item in evidence.measurements
        ],
    }


def _assessment_record(assessment: Assessment) -> dict[str, object]:
    return {
        "provider": assessment.provider,
        "resource": assessment.resource,
        "scope_id": assessment.scope_id,
        "state": assessment.state.value,
        "evidence_ids": list(assessment.evidence_ids),
        "reason": assessment.reason,
        "assessed_at": assessment.assessed_at.isoformat(),
        "max_age_seconds": assessment.max_age.total_seconds()
        if assessment.max_age is not None else None,
        "limited_at_or_below": assessment.limited_at_or_below,
    }
