from __future__ import annotations

import json
import random
import socket
import ssl
import time
import uuid
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from importlib.metadata import version
from typing import Any, NamedTuple, TypeVar
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import getproxies, proxy_bypass

import urllib3
from pydantic import TypeAdapter, ValidationError
from pydantic_core import to_json

from subimage._auth import TemporarySignInError, Tokens
from subimage._deprecation import warn_if_deprecated
from subimage._errors import (
    APIConnectionError,
    APIError,
    EndpointRetiredError,
    FieldError,
    NotFoundError,
    RevisionConflictError,
    SecretLostError,
    SignInError,
    SubimageError,
)
from subimage._model import Model, sendable

T = TypeVar("T")


class Message(Model):
    """An answer that says nothing but that the call worked."""

    message: str


_FIRST_WAIT = 1.0
_LONGEST_WAIT = 30.0

# To send the request sooner than the server asked can't work, so a longer Retry-After
# ends the call.
_LONGEST_RETRY_AFTER = 120.0

_TEMPORARY_STATUSES = (429, 502, 503, 504)
_REPEATABLE_METHODS = ("GET", "HEAD", "PUT", "DELETE")

# The API refuses these requests before it changes anything, and accepts them later.
_NOT_APPLIED_CODES = ("idempotency_key_in_use", "credential_secret_changing")

# An earlier try with the same key is still running, or stopped halfway.
_UNFINISHED_CODES = ("idempotency_key_in_use", "idempotency_item_missing")


class _Request(NamedTuple):
    method: str
    path: str
    """Path template, which names the operation in a deprecation warning."""
    url: str
    headers: dict[str, str]
    body: str | None
    timeout: float
    max_retries: int
    text_errors: Sequence[int]
    """Statuses that the operation answers in plain text."""
    reads: bool
    """Whether this is a POST that changes nothing."""

    @property
    def changes_data(self) -> bool:
        return self.method not in ("GET", "HEAD") and not self.reads

    @property
    def repeatable(self) -> bool:
        return (
            self.reads
            or self.method in _REPEATABLE_METHODS
            or "Idempotency-Key" in self.headers
        )


class _Failure(Exception):
    """One try failed. The error is what the caller sees if no other try works."""

    def __init__(
        self, error: SubimageError, repeat: bool, retry_after: str | None = None
    ) -> None:
        self.error = error
        self.repeat = repeat
        self.retry_after = _seconds(retry_after)


class Transport:
    """Signs requests, repeats the ones that are safe to repeat, and reads the answers."""

    def __init__(
        self,
        endpoint: str,
        client_id: str,
        client_secret: str,
        token_url: str,
        timeout: float,
        max_retries: int,
    ) -> None:
        self._endpoint = endpoint
        self._timeout = timeout
        self._max_retries = _checked(max_retries)
        self._http = _pool(endpoint, timeout)
        self._sign_in_http = _pool(token_url, timeout)
        self._tokens = Tokens(self._sign_in_http, token_url, client_id, client_secret)
        self._user_agent = f"subimage-python/{version('subimage')}"

    def close(self) -> None:
        self._http.clear()
        self._sign_in_http.clear()

    def call(
        self,
        method: str,
        path: str,
        returns: type[T],
        *,
        path_params: Mapping[str, str] | None = None,
        query: Mapping[str, Any] | None = None,
        headers: Mapping[str, str | None] | None = None,
        body: Model | None = None,
        reads: bool = False,
        shown_once: str | None = None,
        text_errors: Sequence[int] = (),
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> T:
        url = self._endpoint + _fill(path, path_params or {})
        if pairs := _query_pairs(query or {}):
            url += "?" + urlencode(pairs)
        sent = {"User-Agent": self._user_agent}
        for name, value in (headers or {}).items():
            if value is None and name == "Idempotency-Key":
                value = str(uuid.uuid4())
            if value is not None:
                sent[name] = value
        payload = None
        if body is not None:
            sent["Content-Type"] = "application/json"
            payload = to_json(sendable(body)).decode()

        if max_retries is None:
            max_retries = self._max_retries
        request = _Request(
            method,
            path,
            url,
            sent,
            payload,
            self._timeout if timeout is None else timeout,
            _checked(max_retries),
            text_errors,
            reads,
        )
        response = self._send(request)
        try:
            answer = _read(response, returns)
        except SubimageError as error:
            error.may_have_applied &= request.changes_data
            raise
        if shown_once and getattr(answer, shown_once) is None:
            raise SecretLostError(answer)
        return answer

    def _send(self, request: _Request) -> urllib3.BaseHTTPResponse:
        may_have_applied = False
        for attempt in range(request.max_retries + 1):
            try:
                return self._try(request)
            except _Failure as failure:
                error = failure.error
                may_have_applied |= error.may_have_applied and request.changes_data
                wait = _wait(attempt, failure.retry_after)
                if not failure.repeat or attempt == request.max_retries or wait is None:
                    error.may_have_applied = may_have_applied
                    raise error from error.__cause__
            time.sleep(wait)
        raise AssertionError("unreachable")

    def _try(self, request: _Request) -> urllib3.BaseHTTPResponse:
        token = self._sign_in()
        response = None
        try:
            # A redirect would send the token to an address that nobody configured.
            response = self._http.request(
                request.method,
                request.url,
                headers={**request.headers, "Authorization": f"Bearer {token}"},
                body=request.body,
                timeout=request.timeout,
                redirect=False,
                preload_content=False,
            )
            # The body is read here so that a connection lost halfway is a failed try.
            _ = response.data
        except urllib3.exceptions.HTTPError as cause:
            error = APIConnectionError(f"Can't reach Subimage: {cause}")
            repeat = request.repeatable and _is_temporary(cause)
            if (
                response is not None
                and 200 <= response.status < 300
                and isinstance(cause, urllib3.exceptions.ReadTimeoutError)
            ):
                error = APIConnectionError(f"The response stopped halfway: {cause}")
                # The response of a read can be a large one, and the next try would start
                # it again from the beginning.
                repeat = repeat and request.changes_data
            error.__cause__ = cause
            error.may_have_applied = True
            raise _Failure(error, repeat) from None
        warn_if_deprecated(request.method, request.path, response.headers)
        if 200 <= response.status < 300:
            return response
        refusal = _refusal(response, request.text_errors)
        repeat = (
            refusal.status_code == 429
            or refusal.code in _NOT_APPLIED_CODES
            or (request.repeatable and refusal.status_code in _TEMPORARY_STATUSES)
        )
        raise _Failure(refusal, repeat, response.headers.get("Retry-After"))

    def _sign_in(self) -> str:
        try:
            return self._tokens.get()
        except TemporarySignInError as error:
            raise _Failure(error, True, error.retry_after) from None
        except SignInError as error:
            raise _Failure(error, False) from None
        except urllib3.exceptions.HTTPError as cause:
            unreachable = SignInError(f"Can't reach the sign-in service: {cause}")
            unreachable.__cause__ = cause
            raise _Failure(unreachable, _is_temporary(cause)) from None


def _checked(max_retries: int) -> int:
    if max_retries < 0:
        raise ValueError("max_retries can't be negative")
    return max_retries


def _pool(url: str, timeout: float) -> urllib3.PoolManager:
    """Make a connection pool that uses the proxy from the environment, if one is set."""
    address = urlsplit(url)
    proxy = getproxies().get(address.scheme)
    # urllib3's own retries don't know which requests are safe to repeat.
    if proxy and not proxy_bypass(address.netloc):
        proxy = proxy if "://" in proxy else f"http://{proxy}"
        credentials = urlsplit(proxy)
        proxy_headers = None
        if credentials.username:
            proxy_headers = urllib3.make_headers(
                proxy_basic_auth=f"{credentials.username}:{credentials.password or ''}"
            )
        return urllib3.ProxyManager(
            proxy,
            proxy_headers=proxy_headers,
            retries=False,
            timeout=timeout,
            maxsize=10,
        )
    return urllib3.PoolManager(retries=False, timeout=timeout, maxsize=10)


def _fill(path: str, values: Mapping[str, str]) -> str:
    for name, value in values.items():
        # Each of these would call another operation, such as the one for the whole list.
        if value in ("", ".", ".."):
            raise ValueError(f"{name} can't be {value!r}")
        path = path.replace("{" + name + "}", quote(value, safe=""))
    return path


def _query_pairs(query: Mapping[str, Any]) -> list[tuple[str, str]]:
    pairs = []
    for name, value in query.items():
        for item in (
            value
            if isinstance(value, Sequence) and not isinstance(value, str)
            else [value]
        ):
            if isinstance(item, bool):
                item = str(item).lower()
            elif isinstance(item, (date, datetime)):
                item = item.isoformat()
            if item is not None:
                pairs.append((name, str(item)))
    return pairs


def _read(response: urllib3.BaseHTTPResponse, returns: type[T]) -> T:
    media_type = _media_type(response)
    if returns is str and media_type == "text/plain":
        return response.data.decode()  # type: ignore[return-value]
    # A successful answer in another format comes from a web page or a proxy.
    if media_type != "application/json" and not media_type.endswith("+json"):
        raise _refusal(response)
    try:
        return TypeAdapter(returns).validate_json(response.data)
    except ValidationError as error:
        problems = error.errors(
            include_url=False, include_context=False, include_input=False
        )
    # This isn't raised from the validation error, which keeps the whole response: a
    # tool that reports errors would show the secrets in it.
    places = ", ".join(
        f"{'.'.join(map(str, problem['loc'])) or 'the response'}: {problem['type']}"
        for problem in problems[:3]
    )
    failure = APIError(
        f"The SDK can't read the response ({places}). Upgrade the Subimage SDK",
        status_code=response.status,
    )
    failure.may_have_applied = True
    raise failure


def _media_type(response: urllib3.BaseHTTPResponse) -> str:
    return response.headers.get("Content-Type", "").split(";")[0].strip().lower()


def _refusal(
    response: urllib3.BaseHTTPResponse, text_errors: Sequence[int] = ()
) -> APIError:
    status = response.status
    if status in text_errors and _media_type(response) == "text/plain":
        text = response.data.decode(errors="replace").strip()
        kind = NotFoundError if status == 404 else APIError
        refusal = kind(text or "Subimage refused the request.", status_code=status)
        refusal.may_have_applied = status >= 500
        return refusal
    try:
        body = json.loads(response.data)
    except ValueError:
        body = None
    # Gateways answer in JSON too. Only the API says "success": false.
    if (
        not isinstance(body, dict)
        or body.get("success") is not False
        or not isinstance(body.get("error"), str)
    ):
        text = (
            "The endpoint didn't answer as the Subimage API does. "
            "Check that it's your tenant's address"
        )
        if status == 404:
            text += ". If it is, your tenant needs a newer version of Subimage"
        error = APIError(text, status_code=status)
        error.may_have_applied = status < 300 or status >= 500
        return error

    code = body["error"]
    details = body.get("details")
    details = details if isinstance(details, dict) else None
    kind = APIError
    if code == "endpoint_retired":
        kind = EndpointRetiredError
    elif code in ("configuration_changed", "credential_changed"):
        kind = RevisionConflictError
    elif status == 404:
        kind = NotFoundError
    refusal = kind(
        str(body.get("message") or "Subimage refused the request."),
        status_code=status,
        code=code,
        fields=_field_errors(details or {}),
        details=details,
    )
    refusal.may_have_applied = status >= 500 or code in _UNFINISHED_CODES
    return refusal


def _field_errors(details: dict[str, Any]) -> tuple[FieldError, ...]:
    fields = []
    for key in ("errors", "validation_errors"):
        entries = details.get(key)
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, dict) and isinstance(entry.get("loc"), list):
                path = ".".join(str(part) for part in entry["loc"])
                fields.append(FieldError(path, str(entry.get("msg", ""))))
                # This is the value that was sent, which can be a secret.
                entry.pop("input", None)
    return tuple(fields)


def _is_temporary(error: Exception) -> bool:
    """Leave out the errors that a wrong address causes, so that a typo fails at once."""
    if isinstance(error, urllib3.exceptions.NameResolutionError):
        cause = error.__cause__
        return isinstance(cause, socket.gaierror) and cause.errno == socket.EAI_AGAIN
    if isinstance(error, urllib3.exceptions.ProxyError):
        return _is_temporary(error.original_error)
    return not any(
        isinstance(cause, ssl.SSLCertVerificationError) for cause in error.args
    )


def _seconds(retry_after: str | None) -> float:
    if not retry_after:
        return 0.0
    try:
        return max(0.0, float(int(retry_after)))
    except ValueError:
        pass
    try:
        at = parsedate_to_datetime(retry_after)
    except (TypeError, ValueError):
        return 0.0
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return max(0.0, (at - datetime.now(timezone.utc)).total_seconds())


def _wait(attempt: int, retry_after: float) -> float | None:
    """Return how long to wait before the next try, or None to give up."""
    if retry_after > _LONGEST_RETRY_AFTER:
        return None
    wait = min(_FIRST_WAIT * 2**attempt, _LONGEST_WAIT)
    # Without the random part, requests that fail together would come back together.
    return max(wait / 2 + random.uniform(0, wait / 2), retry_after)
