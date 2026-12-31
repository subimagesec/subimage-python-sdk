"""Fail when the client calls an operation that the specification deprecates or lacks."""

import json
import re
import sys
from pathlib import Path
from typing import Any

from generate import PACKAGE, SPEC
from spec import operations

_CALL = re.compile(r'_transport\.call\(\s*"([A-Z]+)",\s*"([^"]+)"')


def client_operations(directory: Path) -> list[tuple[str, str]]:
    return [
        (method, path)
        for file in sorted(directory.glob("*.py"))
        for method, path in _CALL.findall(file.read_text())
    ]


def problems(used: list[tuple[str, str]], spec: dict[str, Any]) -> list[str]:
    known = {(method, path): operation for method, path, operation in operations(spec)}
    found = []
    for method, path in used:
        operation = known.get((method, path))
        if operation is None:
            found.append(f"{method} {path} was removed")
        elif operation.get("deprecated"):
            sunset = operation.get("x-sunset", "a date that isn't set")
            found.append(f"{method} {path} is deprecated, and works until {sunset}")
    return found


def main() -> None:
    used = client_operations(PACKAGE / "resources")
    if not used:
        sys.exit("Found no operations in the client.")
    found = problems(used, json.loads(SPEC.read_text()))
    print(f"The client has {len(used)} operations. {len(found)} are out of date.")
    print("\n".join(f"- {problem}" for problem in found))
    sys.exit(bool(found))


if __name__ == "__main__":
    main()
