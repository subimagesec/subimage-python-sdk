from __future__ import annotations

from datetime import datetime, timezone

import pytest

from subimage import models


def test_a_misspelled_field_fails_before_the_request() -> None:
    with pytest.raises(ValueError, match="enabeld"):
        models.ConfigurationPatchRequest(enabeld=True)  # type: ignore[call-arg]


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


def test_a_time_without_a_zone_is_in_utc() -> None:
    user = models.Neo4jApiKeyResponse.model_validate(
        {"username": "reader", "created_at": "2026-12-31T00:00:00"}
    )

    assert user.created_at == datetime(2026, 12, 31, tzinfo=timezone.utc)


def test_reads_what_a_newer_api_returns() -> None:
    scope = models.ScopeCondition.model_validate(
        {"field": "added-later", "value": ["a"], "added_later": True}
    )

    assert scope.field == "added-later"
