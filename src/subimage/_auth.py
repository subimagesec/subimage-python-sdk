from __future__ import annotations

import json
import re
import threading
import time
from urllib.parse import urlencode

import urllib3

from subimage._errors import SignInError

# A token that expires while a request is on its way would be refused.
_MARGIN_SECONDS = 10


class TemporarySignInError(SignInError):
    """The same sign-in can work later."""

    def __init__(self, message: str, retry_after: str | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class Tokens:
    """Gets one access token at a time, and shares it between threads."""

    def __init__(
        self,
        http: urllib3.PoolManager,
        token_url: str,
        client_id: str,
        client_secret: str,
    ) -> None:
        self._http = http
        self._token_url = token_url
        self._form = urlencode(
            {
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
            }
        )
        self._lock = threading.Lock()
        self._token = ""
        self._expires_at = 0.0

    def get(self) -> str:
        with self._lock:
            if time.time() >= self._expires_at:
                self._refresh()
            return self._token

    def _refresh(self) -> None:
        # The monotonic clock stops while a computer sleeps.
        started = time.time()
        response = self._http.request(
            "POST",
            self._token_url,
            body=self._form,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            redirect=False,
        )
        try:
            answer = json.loads(response.data)
        except ValueError:
            answer = None
        if not isinstance(answer, dict):
            answer = {}

        status = response.status
        if status in (429, 502, 503, 504):
            raise TemporarySignInError(
                f"The sign-in service is unavailable (HTTP {status}).",
                response.headers.get("Retry-After"),
            )
        token = answer.get("access_token")
        if status != 200 or not isinstance(token, str):
            reason = f"HTTP {status}"
            # Anything else in the answer can repeat what was sent.
            if re.fullmatch(r"[a-z_]{1,40}", str(answer.get("error", ""))):
                reason += f", {answer['error']}"
            raise SignInError(
                f"Can't sign in ({reason}). Check the client ID and the client secret, "
                "and that the API client still exists."
            )
        lifetime = answer.get("expires_in")
        self._token = token
        self._expires_at = started - _MARGIN_SECONDS
        if isinstance(lifetime, (int, float)):
            self._expires_at += lifetime
