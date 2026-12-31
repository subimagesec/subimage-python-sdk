from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from typing import Any, Protocol, TypeVar

from subimage._errors import SubimageError
from subimage._model import Page

T = TypeVar("T")
AnyPage = TypeVar("AnyPage", bound=Page[Any])
T_co = TypeVar("T_co", covariant=True)


class CursorPage(Protocol[T_co]):
    @property
    def items(self) -> Sequence[T_co]: ...

    @property
    def next_cursor(self) -> str | None: ...


def by_offset(read: Callable[[int], Page[T]], start: int | None) -> Iterator[T]:
    offset = start or 0
    while True:
        page = read(offset)
        yield from page.items
        offset += len(page.items)
        # A few lists don't say how many items there are. They end at an empty page.
        if not page.items or (page.total is not None and offset >= page.total):
            return


def by_cursor(
    read: Callable[[str | None], CursorPage[T]], start: str | None
) -> Iterator[T]:
    cursor = start
    seen = {start}
    while True:
        # A page can be empty although there is another one.
        page = read(cursor)
        yield from page.items
        cursor = page.next_cursor
        if not cursor:
            return
        if cursor in seen:
            raise SubimageError(
                "The list doesn't end, because a page leads back to an earlier one."
            )
        seen.add(cursor)


def counted(page: AnyPage) -> AnyPage:
    """Fill in the total of a list that the API doesn't split into pages."""
    page.total = len(page.items)
    return page


def whole(read: Callable[[], Page[T]]) -> Iterator[T]:
    """Read a list that the API doesn't split into pages."""
    yield from read().items
