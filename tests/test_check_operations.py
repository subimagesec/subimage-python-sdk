from __future__ import annotations

from check_operations import client_operations, problems
from generate import PACKAGE


def test_finds_the_operations_that_the_api_deprecated_or_removed() -> None:
    used = client_operations(PACKAGE / "resources")
    assert ("GET", "/api/scopes") in used

    found = problems(
        [("GET", "/api/current"), ("GET", "/api/old"), ("DELETE", "/api/current")],
        {
            "paths": {
                "/api/current": {"get": {}},
                "/api/old": {"get": {"deprecated": True, "x-sunset": "2027-06-30"}},
            }
        },
    )

    assert found == [
        "GET /api/old is deprecated, and works until 2027-06-30",
        "DELETE /api/current was removed",
    ]
