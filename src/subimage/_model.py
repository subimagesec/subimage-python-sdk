from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Annotated, Any, ClassVar, Generic, Literal, TypeVar, get_origin

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

T = TypeVar("T")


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

    # The fields where None isn't the same as leaving the field out.
    _nullable: ClassVar[frozenset[str]] = frozenset()

    def __repr_args__(self) -> Iterable[tuple[str | None, Any]]:
        # The secret of a request is a plain string. In a response, it's a SecretStr.
        for name, value in super().__repr_args__():
            yield name, "**********" if name == "secret" and value else value


class Page(Model, Generic[T]):
    """One page of a list."""

    items: list[T]
    """The items of this page."""
    total: int | None = Field(
        None, validation_alias="total_count", serialization_alias="total_count"
    )
    """How many items the whole list has. `None` if Subimage doesn't say."""


def sendable(value: Any) -> Any:
    """Return what a request sends for a value.

    A field that the caller left out isn't sent, so it keeps its value in an update.
    Except where a model says otherwise, None is another way to leave a field out.
    """
    if isinstance(value, dict):
        return {key: sendable(each) for key, each in value.items()}
    if isinstance(value, (list, tuple)):
        return [sendable(each) for each in value]
    if not isinstance(value, Model):
        return value
    sent = dict(value.model_extra or {})
    for name, field in type(value).model_fields.items():
        content = getattr(value, name)
        # This one says which variant of a union the value is.
        is_tag = get_origin(field.annotation) is Literal
        if name not in value.model_fields_set and not is_tag:
            continue
        if content is None and not field.is_required() and name not in value._nullable:
            continue
        sent[field.serialization_alias or name] = content
    return {name: sendable(content) for name, content in sent.items()}
