from __future__ import annotations

import os
from ipaddress import ip_address
from urllib.parse import urlsplit

from subimage._transport import Transport
from subimage.resources import Resources

_TOKEN_URL = "https://auth.subimage.io/oauth2/token"


class Client(Resources):
    """Calls the Subimage API of one tenant.

    A client signs in on its first request, and renews its access token when the token
    expires. You can share a client between threads.

    Args:
        endpoint: Address of your tenant, such as `https://example.subimage.io`.
            Defaults to the `SUBIMAGE_ENDPOINT` environment variable.
        client_id: Client ID of an API client. Defaults to `SUBIMAGE_CLIENT_ID`.
        client_secret: Client secret of the API client. Defaults to
            `SUBIMAGE_CLIENT_SECRET`.
        token_url: Where the client exchanges its secret for an access token. Defaults to
            `SUBIMAGE_TOKEN_URL`, and then to Subimage's sign-in service.
        timeout: Seconds to wait for a connection, and for each part of a response.
        max_retries: How many times to repeat a request that failed for a reason that can
            pass. 0 turns retries off.
    """

    def __init__(
        self,
        endpoint: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        *,
        token_url: str | None = None,
        timeout: float = 120.0,
        max_retries: int = 3,
    ) -> None:
        endpoint = _setting("endpoint", endpoint)
        address = _address("endpoint", endpoint)
        if urlsplit(address).path:
            raise ValueError(
                "The endpoint can't have a path. Use the address of your tenant, "
                "such as https://example.subimage.io."
            )
        self._transport = Transport(
            address,
            _setting("client_id", client_id),
            _setting("client_secret", client_secret),
            _address(
                "token_url",
                token_url or os.environ.get("SUBIMAGE_TOKEN_URL") or _TOKEN_URL,
            ),
            timeout,
            max_retries,
        )
        super().__init__(self._transport)

    def close(self) -> None:
        """Close the client's connections."""
        self._transport.close()

    def __enter__(self) -> Client:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def _setting(name: str, value: str | None) -> str:
    variable = f"SUBIMAGE_{name.upper()}"
    value = value or os.environ.get(variable)
    if not value:
        raise ValueError(f"Pass {name}, or set the {variable} environment variable.")
    return value


def _address(name: str, value: str) -> str:
    try:
        parts = urlsplit(value.strip().rstrip("/"))
        host, _ = parts.hostname, parts.port
    except ValueError:
        host = None
    # The value itself stays out of the message, because it can hold a password.
    if not host or parts.username is not None or parts.query or parts.fragment:
        raise ValueError(
            f"{name} isn't a valid address. Use a form such as https://example.subimage.io."
        )
    if parts.scheme != "https" and not (parts.scheme == "http" and _is_loopback(host)):
        raise ValueError(f"{name} must start with https://.")
    return parts.geturl()


def _is_loopback(host: str) -> bool:
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"
