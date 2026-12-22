"""Small bounded JSON HTTP transport for explicit active provider checks."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


@dataclass(frozen=True, slots=True)
class JsonHttpResponse:
    """HTTP status, response headers, and bounded body bytes."""

    status_code: int
    headers: Mapping[str, str]
    body: bytes


class HttpTransport(Protocol):
    """Minimal GET transport that must not log authorization headers."""

    def get(
        self, url: str, *, headers: Mapping[str, str], timeout: float
    ) -> JsonHttpResponse: ...


class UrllibJsonTransport:
    """Standard-library transport with fixed body cap and redacted failures."""

    def __init__(self, *, max_response_bytes: int = 2_000_000) -> None:
        if max_response_bytes < 1:
            raise ValueError("max_response_bytes must be positive")
        self.max_response_bytes = max_response_bytes

    def get(
        self, url: str, *, headers: Mapping[str, str], timeout: float
    ) -> JsonHttpResponse:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        request = Request(url, headers=dict(headers), method="GET")
        try:
            # Provider requests may carry bearer credentials. Do not follow
            # redirects, even same-origin ones: callers can handle a returned
            # 3xx explicitly without risking an origin-changing redirect.
            opener = build_opener(_RejectRedirects())
            with opener.open(request, timeout=timeout) as response:
                body = response.read(self.max_response_bytes + 1)
                if len(body) > self.max_response_bytes:
                    return JsonHttpResponse(502, {}, b"")
                return JsonHttpResponse(response.status, dict(response.headers.items()), body)
        except HTTPError as error:
            body = error.read(self.max_response_bytes + 1)
            if len(body) > self.max_response_bytes:
                body = b""
            return JsonHttpResponse(error.code, dict(error.headers.items()), body)
        except (URLError, TimeoutError, OSError):
            # Do not preserve exception strings: lower-level exceptions may
            # contain URLs or other request details.
            return JsonHttpResponse(503, {}, b"")


class _RejectRedirects(HTTPRedirectHandler):
    """Surface redirects as HTTP errors instead of forwarding request headers."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None
