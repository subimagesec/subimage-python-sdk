"""Calls every operation, with an answer from a newer version of the API."""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path
from typing import Any
from unittest.mock import sentinel

import pytest
from pydantic import BaseModel

import subimage
from conftest import Answer, FakeSubimage
from names import read_names, snake_case
from spec import drop_deprecated, operations, ref_name

SPEC = json.loads(
    (Path(__file__).parents[1] / "spec" / "openapi.json").read_text(encoding="utf-8")
)
drop_deprecated(SPEC)
NAMES = read_names()
# A page doesn't repeat what the caller asked for.
LEFT_OUT = {"limit", "offset"}
CURRENT = [
    pytest.param(method, path, operation, id=operation["operationId"])
    for method, path, operation in operations(SPEC)
]


def example(schema: dict[str, Any], inside: tuple[str, ...] = ()) -> Any:
    """Make a value for a schema, with values and fields that the SDK doesn't know."""
    if name := ref_name(schema):
        return example(SPEC["components"]["schemas"][name], (*inside, name))
    if branches := schema.get("anyOf") or schema.get("oneOf"):
        usable = [branch for branch in branches if ref_name(branch) not in inside]
        return example(usable[0], inside)
    if "enum" in schema:
        return "added-later"
    if "const" in schema:
        return schema["const"]
    if schema.get("format") == "date-time":
        return "2026-12-31T00:00:00Z"
    if schema.get("format") == "date":
        return "2026-12-31"
    if schema.get("type") == "array":
        return [example(each, inside) for each in item_schemas(schema["items"], inside)]
    if properties := schema.get("properties"):
        fields = {
            name: example(declared, inside) for name, declared in properties.items()
        }
        return {**fields, "added_later": True}
    if schema.get("type") == "object":
        values = schema.get("additionalProperties")
        return {"any": example(values if isinstance(values, dict) else {}, inside)}
    return {"string": "text", "integer": 1, "number": 1.5, "boolean": True}.get(
        schema.get("type", "")
    )


def item_schemas(
    items: dict[str, Any], inside: tuple[str, ...]
) -> list[dict[str, Any]]:
    """Return every variant that an array can hold, and one that the SDK doesn't know."""
    variants = items.get("anyOf") or items.get("oneOf") or [items]
    if len(variants) > 1:
        variants = [*variants, {"properties": {"type": {"const": "added-later"}}}]
    return [variant for variant in variants if ref_name(variant) not in inside]


def missing(sent: Any, read: Any) -> list[str]:
    """Return the paths of the values that were sent and that the SDK doesn't give back."""
    if isinstance(sent, dict):
        return [
            f"{name}.{rest}"
            for name, value in sent.items()
            if name != "added_later"
            for rest in missing(value, (read or {}).get(name, sentinel.nothing))
        ]
    if read == "**********":
        return []
    if isinstance(sent, list):
        return [
            rest for pair in zip(sent, read, strict=True) for rest in missing(*pair)
        ]
    return [] if sent == read else [f"{sent!r} was read as {read!r}"]


@pytest.mark.parametrize(("method", "path", "operation"), CURRENT)
def test_operation(
    api: FakeSubimage,
    client: subimage.Client,
    method: str,
    path: str,
    operation: dict[str, Any],
) -> None:
    [response] = [
        each for code, each in operation["responses"].items() if code[0] == "2"
    ]
    [(media_type, content)] = response["content"].items()
    named = NAMES.methods[operation["operationId"]]
    sent = example(content["schema"])
    if named.item:
        sent["items"] = [example({"$ref": f"#/components/schemas/{named.item}"})]
    api.answers = [Answer(200, sent, content_type=media_type)]
    name = snake_case(named.name) + ("_page" if named.is_list else "")
    function = getattr(getattr(client, snake_case(named.service)), name)
    arguments: dict[str, Any] = {
        name: "value"
        for name, parameter in inspect.signature(function).parameters.items()
        if parameter.default is inspect.Parameter.empty
    }
    if "params" in arguments:
        arguments["params"] = subimage.models.ScopeUpdateParams(name="Any body")

    read = function(**arguments)

    [request] = api.requests
    assert request.method == method
    assert request.path == re.sub(r"\{\w+\}", "value", path)
    if read is None:
        assert sent.keys() <= {"success", "message", "error", "added_later"}
        return
    if named.is_list:
        sent = {name: value for name, value in sent.items() if name not in LEFT_OUT}
        if "metadata" in sent and "metadata" not in type(read).model_fields:
            # The counts of an issue page are fields of the page itself.
            sent.update(sent.pop("metadata"))
    if isinstance(read, BaseModel):
        read = read.model_dump(mode="json", by_alias=True)
    assert missing(sent, read) == []
