from __future__ import annotations

from typing import Any

import pytest

import subimage
from conftest import Answer, FakeSubimage


def page(*names: str, **rest: Any) -> Answer:
    items = [
        {
            "scope_id": name,
            "slug": name,
            "name": name,
            "filter": {"conditions": []},
            "created_at": "2026-12-31T00:00:00Z",
            "updated_at": "2026-12-31T00:00:00Z",
        }
        for name in names
    ]
    return Answer(body={"items": items, "limit": 2, "offset": 0, **rest})


def test_a_list_reads_every_page_with_the_same_filters(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [page("a", "b", total_count=3), page("c", total_count=3)]

    names = [scope.name for scope in client.scopes.list(limit=2)]

    assert names == ["a", "b", "c"]
    assert [request.query for request in api.requests] == [
        [("limit", "2"), ("offset", "0")],
        [("limit", "2"), ("offset", "2")],
    ]


def test_a_list_reads_a_page_only_when_the_loop_gets_there(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [page("a", "b", total_count=3)]

    scopes = client.scopes.list(offset=1)
    assert api.requests == []

    next(scopes)
    assert [request.query for request in api.requests] == [
        [("limit", "1000"), ("offset", "1")]
    ]


def test_a_list_that_shrinks_ends(api: FakeSubimage, client: subimage.Client) -> None:
    api.answers = [page("a", total_count=3), page(total_count=3)]

    assert len(list(client.scopes.list())) == 1


def test_a_list_without_a_total_ends_at_an_empty_page(
    api: FakeSubimage, client: subimage.Client
) -> None:
    empty = Answer(body={"items": [], "limit": 2, "offset": 0})
    api.answers = [empty]

    assert list(client.findings.list("rule-1")) == []
    assert len(api.requests) == 1


def test_the_audit_log_continues_after_an_empty_page(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [
        Answer(body={"items": [], "limit": 2, "next_cursor": "second"}),
        Answer(body={"items": [], "limit": 2, "next_cursor": None}),
    ]

    assert list(client.audit_events.list()) == []
    assert [request.query for request in api.requests] == [
        [("limit", "1000")],
        [("limit", "1000"), ("cursor", "second")],
    ]


def test_a_list_whose_cursors_go_round_in_a_circle_ends(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [
        Answer(body={"items": [], "limit": 2, "next_cursor": "a"}),
        Answer(body={"items": [], "limit": 2, "next_cursor": "b"}),
        Answer(body={"items": [], "limit": 2, "next_cursor": "a"}),
    ]

    with pytest.raises(subimage.SubimageError, match="doesn't end"):
        list(client.audit_events.list())


def test_one_page_has_the_size_that_the_api_chooses(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [page("a", total_count=1)]

    client.scopes.list_page()

    assert api.requests[0].query == []


def test_a_page_has_the_total_and_what_else_the_api_counts(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [
        Answer(body={"items": [], "total_count": 7, "metadata": {"open_count": 5}})
    ]

    issues = client.issues.list_page()

    assert (issues.total, issues.open_count, issues.closed_count) == (7, 5, 0)


def test_a_list_without_pages_counts_its_items(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [Answer(body={"items": [{"username": "reader"}]})]

    assert client.neo4j_users.list_page().total == 1
