from __future__ import annotations

import warnings

import pytest

import subimage
from conftest import Answer, FakeSubimage, refusal

NO_SCOPES = {"items": [], "limit": 100, "offset": 0, "total_count": 0}
DEPRECATED = {
    "Deprecation": "@1788220800",
    "Sunset": "Wed, 30 Jun 2027 23:59:59 GMT",
    "Link": (
        '</successor-version>; rel="help"; title="successor-version", '
        '</api/new-scopes?limit=5>; rel="successor-version"'
    ),
}


def test_a_refusal_says_what_is_wrong_and_keeps_the_details_apart(
    api: FakeSubimage, client: subimage.Client
) -> None:
    errors = [{"loc": ["query", "limit"], "msg": "Field required", "input": "hunter2"}]
    api.answers = [
        refusal(422, "validation_error", "Bad request.", errors=errors, asset="db-1")
    ]

    with pytest.raises(subimage.APIError) as error:
        client.scopes.list_page()

    assert error.value.status_code == 422
    assert error.value.code == "validation_error"
    assert error.value.fields == (subimage.FieldError("query.limit", "Field required"),)
    assert error.value.details == {
        "errors": [{"loc": ["query", "limit"], "msg": "Field required"}],
        "asset": "db-1",
    }
    assert str(error.value) == (
        "Bad request (HTTP 422, validation_error)\n- query.limit: Field required"
    )


@pytest.mark.parametrize("status", [200, 404])
def test_an_answer_from_something_else_points_at_the_endpoint(
    api: FakeSubimage, client: subimage.Client, status: int
) -> None:
    api.answers = [Answer(status, "<html>", content_type="text/html")]

    with pytest.raises(subimage.APIError, match="tenant's address") as error:
        client.scopes.list_page()

    assert type(error.value) is subimage.APIError
    assert error.value.code == ""


def test_a_missing_log_is_not_found(api: FakeSubimage, client: subimage.Client) -> None:
    api.answers = [Answer(404, "Log not found.", content_type="text/plain")]

    with pytest.raises(subimage.NotFoundError, match="Log not found") as error:
        client.derived_jobs.get_log("job", "wave")

    assert error.value.status_code == 404


def test_a_failed_log_keeps_its_text(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [Answer(500, "Can't read the log.", content_type="text/plain")]

    with pytest.raises(subimage.APIError, match="Can't read the log") as error:
        client.derived_jobs.get_log("job", "wave")

    assert error.value.status_code == 500


def test_text_from_an_operation_that_answers_in_json_points_at_the_endpoint(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [Answer(404, "Not here.", content_type="text/plain")]

    with pytest.raises(subimage.APIError, match="tenant's address") as error:
        client.scopes.list_page()

    assert not isinstance(error.value, subimage.NotFoundError)


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        (refusal(404, "not_found"), subimage.NotFoundError),
        (refusal(409, "configuration_changed"), subimage.RevisionConflictError),
        (refusal(409, "credential_changed"), subimage.RevisionConflictError),
        (refusal(409, "scope_exists"), subimage.APIError),
    ],
)
def test_common_refusals_have_their_own_type(
    api: FakeSubimage, client: subimage.Client, answer: Answer, kind: type[Exception]
) -> None:
    api.answers = [answer]

    with pytest.raises(subimage.APIError) as error:
        client.scopes.list_page()

    assert type(error.value) is kind


def test_a_refused_sign_in_says_so_without_the_secret(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.sign_in_answers = [
        Answer(401, {"error": "invalid_client", "hint": "client-secret"})
    ]

    with pytest.raises(subimage.SignInError) as error:
        client.scopes.list_page()

    assert "HTTP 401, invalid_client" in str(error.value)
    assert "client-secret" not in str(error.value)
    assert api.requests == []


def test_a_redirect_is_not_followed(api: FakeSubimage, client: subimage.Client) -> None:
    api.answers = [Answer(302, {}, {"Location": f"{api.endpoint}/elsewhere"})]

    with pytest.raises(subimage.APIError):
        client.scopes.list_page()

    assert [request.path for request in api.requests] == ["/api/scopes"]


def test_the_secret_is_not_sent_to_a_redirect(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.sign_in_answers = [Answer(307, {}, {"Location": f"{api.endpoint}/elsewhere"})]

    with pytest.raises(subimage.SignInError):
        client.scopes.list_page()

    assert len(api.sign_ins) == 1
    assert api.requests == []


def test_a_retired_operation_says_to_upgrade_and_what_replaces_it(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [
        refusal(
            410,
            "endpoint_retired",
            "GET /api/scopes was removed.",
            replacement="GET /api/new-scopes",
        )
    ]

    with pytest.raises(subimage.EndpointRetiredError) as error:
        client.scopes.list_page()

    assert error.value.replacement == "GET /api/new-scopes"
    assert str(error.value) == (
        "GET /api/scopes was removed (HTTP 410, endpoint_retired). "
        "Its replacement is GET /api/new-scopes. "
        "Upgrade the Subimage SDK to a version that uses the replacement."
    )


def test_a_deprecated_operation_warns_once_at_the_callers_line(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [Answer(200, NO_SCOPES, DEPRECATED)]

    with pytest.warns(subimage.DeprecatedOperationWarning) as caught:
        client.scopes.list_page()
        client.scopes.list_page()

    [warning] = caught
    assert warning.filename == __file__
    assert str(warning.message) == (
        "GET /api/scopes is deprecated and stops working after 2027-06-30. "
        "Its replacement is /api/new-scopes. "
        "Upgrade the Subimage SDK to a version that uses the replacement."
    )


def test_the_warning_names_the_operation_and_not_the_item(
    api: FakeSubimage, client: subimage.Client
) -> None:
    saved = {"success": True, "message": "Deleted."}
    api.answers = [Answer(200, saved, {"Deprecation": "@1788220800"})]

    with pytest.warns(subimage.DeprecatedOperationWarning) as caught:
        client.scopes.delete("one")
        client.scopes.delete("two")

    [warning] = caught
    assert str(warning.message).startswith(
        "DELETE /api/scopes/{scope_id} is deprecated. "
    )


def test_a_current_operation_does_not_warn(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [Answer(200, NO_SCOPES)]

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        client.scopes.list_page()


def test_a_response_that_cannot_be_read_stays_out_of_the_error(
    api: FakeSubimage, client: subimage.Client
) -> None:
    api.answers = [Answer(body={"items": [{"username": 1, "password": "hunter2"}]})]

    with pytest.raises(subimage.APIError) as error:
        client.neo4j_users.list_page()

    assert "items.0.username: string_type" in str(error.value)
    assert "hunter2" not in f"{error.value!s} {error.value!r}"
    assert error.value.__cause__ is None
    assert error.value.__context__ is None
