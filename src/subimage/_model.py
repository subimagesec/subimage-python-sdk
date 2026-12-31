from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict


def _in_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


UTCDatetime = Annotated[datetime, AfterValidator(_in_utc)]


class Model(BaseModel):
    """Base of every model in `subimage.models`."""

    model_config = ConfigDict(
        populate_by_name=True,
        protected_namespaces=(),
        validate_assignment=True,
        # A validation error would otherwise print the value, which can be a secret.
        hide_input_in_errors=True,
    )

    def __repr_args__(self) -> Iterable[tuple[str | None, Any]]:
        # The secret of a request is a plain string. In a response, it's a SecretStr.
        for name, value in super().__repr_args__():
            yield name, "**********" if name == "secret" and value else value
