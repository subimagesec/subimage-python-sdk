from __future__ import annotations

from typing import Any, NamedTuple

UPGRADE = "Upgrade the Subimage SDK to a version that uses the replacement."


class SubimageError(Exception):
    """Every error that a request to Subimage can raise."""

    may_have_applied: bool = False
    """Whether Subimage can have made the change although the call failed.

    Read the item before you try again, so that you don't make it twice.
    """


class SignInError(SubimageError):
    """Subimage didn't issue an access token, so the request was never sent."""


class APIConnectionError(SubimageError):
    """The connection failed before the SDK had a whole response."""


class FieldError(NamedTuple):
    """What is wrong with one value in a request."""

    path: str
    """Where the value is, such as `body.clusters.0.name`."""
    message: str


class APIError(SubimageError):
    """Subimage refused a request."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        code: str = "",
        fields: tuple[FieldError, ...] = (),
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        """Explanation for a person. The text can change."""
        self.status_code = status_code
        self.code = code
        """Stable name of the error. Empty when something else answered, such as a proxy."""
        self.fields = fields
        self.details = details
        """More about the error. It isn't part of the text of the exception, because it
        can name your assets, and exceptions end up in logs."""

    def __str__(self) -> str:
        reason = f"HTTP {self.status_code}" + (f", {self.code}" if self.code else "")
        lines = [f"{self.message.rstrip('.')} ({reason})"]
        lines += [f"- {each.path}: {each.message}" for each in self.fields]
        return "\n".join(lines)


class NotFoundError(APIError):
    """The item doesn't exist.

    A 404 from something other than the API, such as a proxy, is a plain `APIError`. So is
    one from a tenant whose version of Subimage doesn't have the operation.
    """


class RevisionConflictError(APIError):
    """Somebody changed the item after you read the revision that you expected.

    Read the item again.
    """


class EndpointRetiredError(APIError):
    """Subimage removed the operation. Upgrade the SDK."""

    @property
    def replacement(self) -> str | None:
        """The operation to use instead, such as `GET /api/outposts`."""
        value = (self.details or {}).get("replacement")
        return value if isinstance(value, str) else None

    def __str__(self) -> str:
        text = f"{super().__str__()}."
        if self.replacement:
            text += f" Its replacement is {self.replacement}."
        return f"{text} {UPGRADE}"


class SecretLostError(SubimageError):
    """Subimage created the item, but the response with its secret was lost.

    Subimage shows a secret only once. To get a new one, rotate the secret of the item, or
    delete the item and create it again.
    """

    may_have_applied = True

    def __init__(self, item: Any) -> None:
        super().__init__(
            "Subimage created the item, but the response with its secret was lost, and "
            "Subimage shows a secret only once. Rotate the secret, or delete the item "
            "and create it again."
        )
        self.item = item
        """The item, without its secret."""
