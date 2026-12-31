from __future__ import annotations

import pytest

import subimage
from conftest import Answer, FakeSubimage, refusal
from subimage import models

NO_SCOPES = Answer(body={"items": [], "limit": 100, "offset": 0, "total_count": 0})
SAVED = Answer(body={"success": True, "message": "Saved."})


def test_signs_in_once_and_sends_the_token(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [NO_SCOPES]

    client.scopes.list_page(limit=5)
    client.scopes.list_page()

    assert api.sign_ins == [
        {
            "grant_type": "client_credentials",
            "client_id": "client-id",
            "client_secret": "client-secret",
        }
    ]
    first, second = api.requests
    assert (first.method, first.path, first.query) == (
        "GET",
        "/api/scopes",
        [("limit", "5")],
    )
    assert second.query == []
    assert first.headers["Authorization"] == "Bearer token-1"
    assert first.headers["User-Agent"].startswith("subimage-python/")


def test_replaces_a_token_that_is_about_to_expire(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [NO_SCOPES]
    api.sign_in_answers = [
        Answer(body={"access_token": "old", "expires_in": 9}),
        Answer(body={"access_token": "new", "expires_in": 3600}),
    ]

    client.scopes.list_page()
    client.scopes.list_page()

    assert [each.headers["Authorization"] for each in api.requests] == [
        "Bearer old",
        "Bearer new",
    ]


def test_settings_come_from_the_environment(
    api: FakeSubimage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SUBIMAGE_ENDPOINT", f"{api.endpoint}/")
    monkeypatch.setenv("SUBIMAGE_CLIENT_ID", "env-id")
    monkeypatch.setenv("SUBIMAGE_CLIENT_SECRET", "env-secret")
    monkeypatch.setenv("SUBIMAGE_TOKEN_URL", f"{api.endpoint}/oauth2/token")
    api.answers = [NO_SCOPES]

    with subimage.Client() as client:
        client.scopes.list_page()

    assert api.sign_ins[0]["client_id"] == "env-id"


def test_requests_go_through_the_proxy_from_the_environment(
    api: FakeSubimage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("http_proxy", api.endpoint)
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    api.answers = [NO_SCOPES]
    nowhere = "http://localhost:1"

    with subimage.Client(
        nowhere, "id", "secret", token_url=f"{nowhere}/oauth2/token"
    ) as c:
        c.scopes.list_page()

    assert len(api.sign_ins) == 1
    assert api.requests[0].headers["Host"] == "localhost:1"


def test_names_the_setting_that_is_missing() -> None:
    with pytest.raises(ValueError, match="SUBIMAGE_CLIENT_ID"):
        subimage.Client("https://example.subimage.io")


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://example.subimage.io",
        "http://127.example.com",
        "https://example.subimage.io/api",
        "https://user:hunter2@example.subimage.io",
        "https://example.subimage.io?tenant=a",
        "example.subimage.io",
    ],
)
def test_refuses_an_address_that_would_leak_the_token(endpoint: str) -> None:
    with pytest.raises(ValueError) as error:
        subimage.Client(endpoint, "id", "secret")

    assert "hunter2" not in str(error.value)


def test_patch_sends_only_the_fields_that_the_caller_set(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [refusal(404, "not_found")]

    with pytest.raises(subimage.APIError):
        client.configurations.update(
            "configuration-1",
            models.ConfigurationUpdateParams(outpost_id=None, enabled=True),
        )

    [request] = api.requests
    assert request.method == "PATCH"
    assert request.body == {"outpost_id": None, "enabled": True}


def test_none_is_sent_only_where_it_means_something(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [refusal(404, "not_found")]

    with pytest.raises(subimage.APIError):
        client.configurations.update(
            "configuration-1",
            models.ConfigurationUpdateParams(
                enabled=None,
                target_outpost_ids=None,
                bindings=[models.BindingParams(slot="main", credential_id=None)],
            ),
        )
    with pytest.raises(subimage.APIError):
        client.credentials.replace(
            "credential-1", models.CredentialReplaceParams(name=None, state={"a": None})
        )

    assert [request.body for request in api.requests] == [
        {"target_outpost_ids": None, "bindings": [{"slot": "main"}]},
        {"name": None, "state": {"a": None}},
    ]


def test_a_variant_of_a_union_says_which_one_it_is(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [refusal(404, "not_found")]
    target = models.AKSClusterTarget(resource_id="/subscriptions/example")

    with pytest.raises(subimage.APIError):
        client.outposts.update(
            "outpost-1", models.OutpostUpdateParams(hostname="example", target=target)
        )

    assert api.requests[0].body == {
        "hostname": "example",
        "target": {"kind": "aks_cluster", "resource_id": "/subscriptions/example"},
    }


def test_a_path_value_stays_in_its_own_segment(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [SAVED]

    client.scopes.delete("a/../b?c")

    assert api.requests[0].path == "/api/scopes/a%2F..%2Fb%3Fc"


@pytest.mark.parametrize("scope_id", ["", ".", ".."])
def test_a_path_value_that_names_another_operation_is_refused(
    api: FakeSubimage, client: subimage.Client, scope_id: str
) -> None:
    with pytest.raises(ValueError, match="scope_id"):
        client.scopes.delete(scope_id)

    assert api.requests == []
