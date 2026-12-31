from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest

from compare_sdks import differences, go_facts, python_facts
from generate import SPEC, generate
from names import NAMES, read_names


def problems(
    change: Callable[[dict[str, Any]], object] = lambda spec: None,
    names: Callable[[str], str] = lambda text: text,
) -> str:
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    change(spec)
    text = names(NAMES.read_text(encoding="utf-8"))
    with pytest.raises(SystemExit) as stopped:
        generate(spec, read_names(text))
    return str(stopped.value)


def properties(spec: dict[str, Any], schema: str) -> dict[str, Any]:
    fields: dict[str, Any] = spec["components"]["schemas"][schema]["properties"]
    return fields


def add_operation(spec: dict[str, Any], method: str = "get") -> None:
    current = spec["paths"]["/api/scopes/{scope_id}"]["get"]
    spec["paths"]["/api/new/{scope_id}"] = {method: {**current, "operationId": "new"}}


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (add_operation, "[operations] has no name for new: GET /api/new/{scope_id}"),
        (
            lambda spec: properties(spec, "ScopeResponse").update(
                color={"type": "string", "enum": ["red", "blue"]}
            ),
            "[enums] has no name for the values of ScopeResponse.color: red, blue",
        ),
        (
            lambda spec: properties(spec, "ScopeResponse").update(
                api_token={"type": "string"}
            ),
            "ScopeResponse.api_token looks like a secret",
        ),
        (
            lambda spec: properties(spec, "ScopeUpdateRequest").update(
                color={"anyOf": [{"type": "string"}, {"type": "null"}]}
            ),
            "[nullable] doesn't say whether null in ScopeUpdateRequest.color",
        ),
        (
            lambda spec: spec["paths"].pop("/api/search"),
            "[operations] has search_find_entities, which the specification doesn't",
        ),
        (
            lambda spec: add_operation(spec, "head"),
            "[operations] has no name for new: HEAD /api/new/{scope_id}",
        ),
        (
            lambda spec: properties(spec, "MessageResponse").update(
                job_id={"type": "string"}
            ),
            "[types] has no type for MessageResponse, which has more than a message",
        ),
    ],
)
def test_stops_when_the_names_have_to_decide_something(
    change: Callable[[dict[str, Any]], object], problem: str
) -> None:
    assert problem in problems(change)


def test_stops_when_a_schema_has_no_name() -> None:
    def without_scope(text: str) -> str:
        lines = text.splitlines()
        return "\n".join(
            line for line in lines if line.split()[:1] != ["ScopeResponse"]
        )

    assert "[types] has no name for the schema ScopeResponse" in problems(
        names=without_scope
    )


def test_stops_when_a_union_leads_back_to_itself() -> None:
    def circle(spec: dict[str, Any]) -> None:
        target = properties(spec, "OutpostResponse")["target"]
        properties(spec, "ServerTarget")["behind"] = target

    named = (
        "\n[unions]\nOutpostTarget ServerTarget.behind\n"
        "[nullable]\nServerTarget.behind no\n"
    )
    assert "The union OutpostTarget has a variant that leads back" in problems(
        circle, lambda text: text + named
    )


def test_stops_when_only_the_names_have_a_set_of_values() -> None:
    assert "[enums] has Ghost, which the specification doesn't use" in problems(
        names=lambda text: text + "\n[enums]\nGhost +boo\n"
    )


def test_the_comparison_reads_the_code_of_the_go_sdk() -> None:
    go = go_facts(
        "type Search struct {\n"
        '\tID   string         `json:"search_id"`\n'
        '\tNote Nullable[string] `json:"note,omitzero"`\n'
        "}\n",
        "func (s *ScopesService) Delete(ctx context.Context, scopeID string, "
        "options ...RequestOption) error {\n\treturn nil\n}\n",
    )
    python = python_facts()

    assert go["type Search"] == {"id = search_id", "note = note can be null"}
    assert go["method Scopes.delete"] == python["method Scopes.delete"]
    assert "only in Go: type Search" in differences(go, python)
