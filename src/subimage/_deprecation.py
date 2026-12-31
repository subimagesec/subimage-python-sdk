from __future__ import annotations

import re
import sys
import threading
import warnings
from collections.abc import Mapping
from email.utils import parsedate_to_datetime
from pathlib import Path

from subimage._errors import UPGRADE

_PACKAGE = str(Path(__file__).parent)
_SUCCESSOR = re.compile(r'<([^>]*)>\s*;[^,]*\brel="?successor-version\b')

_warned: set[tuple[str, str]] = set()
_lock = threading.Lock()


class DeprecatedOperationWarning(FutureWarning):
    """Subimage will remove an operation that this program calls.

    This is a FutureWarning because Python hides a DeprecationWarning from everybody but
    the author of the calling module.
    """


def warn_if_deprecated(method: str, path: str, headers: Mapping[str, str]) -> None:
    """Warn once in each process for an operation that is deprecated."""
    if "Deprecation" not in headers:
        return
    with _lock:
        if (method, path) in _warned:
            return
        _warned.add((method, path))

    text = f"{method} {path} is deprecated"
    if sunset := headers.get("Sunset"):
        text += f" and stops working after {_date(sunset)}"
    text += "."
    if successor := _successor(headers.get("Link", "")):
        text += f" Its replacement is {successor}."
    warnings.warn(
        f"{text} {UPGRADE}", DeprecatedOperationWarning, stacklevel=_caller_level()
    )


def _date(value: str) -> str:
    try:
        return parsedate_to_datetime(value).date().isoformat()
    except (TypeError, ValueError):
        return value


def _successor(link: str) -> str | None:
    # The query repeats what the caller asked for, which doesn't belong in a log.
    found = _SUCCESSOR.search(link)
    return found.group(1).split("?", 1)[0] if found else None


def _caller_level() -> int:
    """Return the stack level of the line that called the SDK."""
    # `skip_file_prefixes` does this, but only from Python 3.12.
    level, frame = 2, sys._getframe(2)
    while frame.f_back and frame.f_code.co_filename.startswith(_PACKAGE):
        level, frame = level + 1, frame.f_back
    return level
