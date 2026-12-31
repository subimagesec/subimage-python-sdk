from __future__ import annotations

import pytest

from subimage import models


def test_a_misspelled_field_fails_before_the_request() -> None:
    with pytest.raises(ValueError, match="enabeld"):
        models.ConfigurationPatchRequest(enabeld=True)  # type: ignore[call-arg]


def test_a_misspelled_field_of_a_model_that_is_also_returned_reaches_the_api() -> None:
    condition = models.ScopeCondition(field="tenant", value=["a"], valeu=["b"])  # type: ignore[call-arg]

    assert condition.model_dump()["valeu"] == ["b"]


def test_secrets_stay_out_of_text() -> None:
    user = models.Neo4jApiKeyResponse.model_validate(
        {"username": "reader", "password": "hunter2"}
    )
    request = models.CredentialPatchRequest(secret="hunter2")

    assert "hunter2" not in f"{user!r} {user} {user.model_dump_json()} {request!r}"
    assert user.password and user.password.get_secret_value() == "hunter2"
    with pytest.raises(ValueError) as error:
        models.CredentialPatchRequest(secret=["hunter2"])  # type: ignore[arg-type]
    assert "hunter2" not in str(error.value)


@pytest.mark.parametrize("time", ["2026-12-31T00:00:00", "2026-12-31T02:00:00+02:00"])
def test_times_are_in_utc(time: str) -> None:
    user = models.Neo4jApiKeyResponse.model_validate(
        {"username": "reader", "created_at": time}
    )

    assert user.created_at
    assert user.created_at.isoformat() == "2026-12-31T00:00:00+00:00"


def test_reads_what_a_newer_api_returns() -> None:
    scope = models.ScopeCondition.model_validate(
        {"field": "added-later", "value": ["a"], "added_later": True}
    )

    assert scope.field == "added-later"
