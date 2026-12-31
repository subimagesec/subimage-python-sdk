from __future__ import annotations

import socket
from dataclasses import replace
from uuid import UUID

import pytest

import subimage
from conftest import Answer, FakeSubimage, refusal
from subimage import models

NO_SCOPES = Answer(body={"items": [], "limit": 100, "offset": 0, "total_count": 0})
UNAVAILABLE = Answer(503, "Service Unavailable", content_type="text/plain")
SAVED = Answer(body={"success": True, "message": "Saved."})
SCOPE = models.ScopeCreateParams(
    name="Example", filter=models.ScopeFilter(conditions=[])
)
KEY = "Idempotency-Key"


def test_a_read_is_tried_again_with_longer_waits(
    api: FakeSubimage, client: subimage.Client, waits: list[float]
) -> None:
    api.answers = [UNAVAILABLE]

    with pytest.raises(subimage.APIError) as error:
        client.scopes.list_page()

    assert error.value.status_code == 503
    assert not error.value.may_have_applied
    assert len(api.requests) == 4
    for wait, longest in zip(waits, [1, 2, 4], strict=True):
        assert longest / 2 <= wait <= longest


def test_the_number_of_retries_can_change(
    api: FakeSubimage, waits: list[float]
) -> None:
    api.answers = [UNAVAILABLE]

    with api.client(max_retries=8) as client:
        for max_retries in (None, 0):
            with pytest.raises(subimage.APIError):
                client.scopes.list_page(max_retries=max_retries)

    assert len(api.requests) == 9 + 1
    assert max(waits) <= 30


def test_a_lost_connection_is_tried_again(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [Answer(hang_up=True), NO_SCOPES]

    assert client.scopes.list_page().items == []


def test_a_read_that_stops_halfway_is_not_started_again(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [replace(NO_SCOPES, stalls=True), NO_SCOPES]

    with pytest.raises(subimage.APIConnectionError, match="stopped halfway") as error:
        client.scopes.list_page(timeout=0.2)

    assert len(api.requests) == 1
    assert not error.value.may_have_applied


def test_a_read_that_never_begins_is_tried_again(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [Answer(is_silent=True), NO_SCOPES]

    assert client.scopes.list_page(timeout=0.2).items == []
    assert len(api.requests) == 2


@pytest.mark.parametrize(
    "answer", [replace(SAVED, stalls=True), replace(UNAVAILABLE, stalls=True)]
)
def test_a_repeatable_change_that_stops_halfway_is_tried_again(
    api: FakeSubimage, client: subimage.Client, answer: Answer
) -> None:
    api.answers = [answer, SAVED]

    client.scopes.delete("example", timeout=0.2)

    assert len(api.requests) == 2


def test_a_create_repeats_with_one_key_and_the_next_create_has_another(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [
        UNAVAILABLE,
        refusal(409, "idempotency_key_in_use"),
        refusal(400, "no"),
    ]

    for _ in range(2):
        with pytest.raises(subimage.APIError):
            client.scopes.create(SCOPE)

    keys = [request.headers[KEY] for request in api.requests]
    assert keys[0] == keys[1] == keys[2] != keys[3]
    assert UUID(keys[0])


def test_the_callers_key_is_sent(api: FakeSubimage, client: subimage.Client) -> None:
    api.answers = [refusal(400, "no")]

    with pytest.raises(subimage.APIError):
        client.scopes.create(SCOPE, idempotency_key="my-own-key-000001")

    assert api.requests[0].headers[KEY] == "my-own-key-000001"


def test_a_create_whose_secret_was_lost_says_so_and_gives_the_item(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [
        Answer(hang_up=True),
        Answer(body={"username": "reader", "password": None}),
    ]

    with pytest.raises(subimage.SecretLostError) as error:
        client.neo4j_users.create(models.Neo4jUserCreateParams(username="reader"))

    assert error.value.item.username == "reader"
    assert error.value.may_have_applied


@pytest.mark.parametrize("answer", [UNAVAILABLE, Answer(hang_up=True)])
def test_a_change_without_a_key_is_not_repeated(
    api: FakeSubimage, client: subimage.Client, answer: Answer
) -> None:
    api.answers = [answer]

    with pytest.raises(subimage.SubimageError) as error:
        client.scopes.update("scope-1", models.ScopeUpdateParams(name="New"))

    assert len(api.requests) == 1
    assert error.value.may_have_applied


@pytest.mark.parametrize("answer", [UNAVAILABLE, Answer(hang_up=True)])
def test_a_post_that_only_reads_is_repeated(
    api: FakeSubimage, client: subimage.Client, answer: Answer
) -> None:
    api.answers = [answer]

    with pytest.raises(subimage.SubimageError) as error:
        client.graph.query(models.GraphQueryParams(query="RETURN 1"))

    assert len(api.requests) == 4
    assert not error.value.may_have_applied


def test_a_read_with_an_unreadable_answer_changed_nothing(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [Answer(body={"items": "none"})]

    with pytest.raises(subimage.APIError) as error:
        client.scopes.list_page()

    assert not error.value.may_have_applied


def test_a_change_that_was_refused_for_now_is_repeated(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [refusal(429, "rate_limited"), refusal(400, "no")]

    with pytest.raises(subimage.APIError) as error:
        client.scopes.update("scope-1", models.ScopeUpdateParams(name="New"))

    assert len(api.requests) == 2
    assert not error.value.may_have_applied


def test_an_earlier_try_can_have_applied_the_change(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [UNAVAILABLE, refusal(404, "not_found")]

    with pytest.raises(subimage.APIError) as error:
        client.scopes.delete("scope-1")

    assert error.value.code == "not_found"
    assert error.value.may_have_applied


@pytest.mark.parametrize(("status", "tries"), [(400, 1), (500, 1), (502, 4), (504, 4)])
def test_only_temporary_failures_are_repeated(
    api: FakeSubimage, client: subimage.Client, status: int, tries: int
) -> None:
    api.answers = [refusal(status, "failed")]

    with pytest.raises(subimage.APIError):
        client.scopes.list_page()

    assert len(api.requests) == tries


def test_waits_as_long_as_the_server_asks(
    api: FakeSubimage, client: subimage.Client, waits: list[float]
) -> None:
    api.answers = [Answer(429, {}, {"Retry-After": "90"}), NO_SCOPES]

    client.scopes.list_page()

    assert waits == [90]


def test_gives_up_when_the_server_asks_for_too_long(
    api: FakeSubimage, client: subimage.Client, waits: list[float]
) -> None:
    api.answers = [Answer(429, {}, {"Retry-After": "121"})]

    with pytest.raises(subimage.APIError):
        client.scopes.list_page()

    assert waits == []


def test_a_sign_in_that_can_work_later_is_repeated(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.sign_in_answers.insert(0, UNAVAILABLE)
    api.answers = [SAVED]

    client.scopes.delete("scope-1")

    assert len(api.sign_ins) == 2


def test_an_unknown_host_name_fails_at_once(
    monkeypatch: pytest.MonkeyPatch, waits: list[float]
) -> None:
    def unknown(*_: object, **__: object) -> None:
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")

    monkeypatch.setattr(socket, "getaddrinfo", unknown)

    with pytest.raises(subimage.SignInError):
        subimage.Client("https://typo.example", "id", "secret").scopes.list_page()

    assert waits == []
