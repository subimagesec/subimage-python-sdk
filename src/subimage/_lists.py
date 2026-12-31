from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from typing import Protocol, TypeVar

T_co = TypeVar("T_co", covariant=True)
T = TypeVar("T")


class Page(Protocol[T_co]):
    @property
    def items(self) -> Sequence[T_co]: ...


class CursorPage(Page[T_co], Protocol[T_co]):
    @property
    def next_cursor(self) -> str | None: ...


def by_offset(read: Callable[[int], Page[T]], start: int | None) -> Iterator[T]:
    offset = start or 0
    while True:
        page = read(offset)
        yield from page.items
        offset += len(page.items)
        # A few lists don't say how many items there are. They end at an empty page.
        total = getattr(page, "total_count", None)
        if not page.items or (total is not None and offset >= total):
            return


def by_cursor(
    read: Callable[[str | None], CursorPage[T]], start: str | None
) -> Iterator[T]:
    cursor = start
    while True:
        # A page can be empty although there is another one.
        page = read(cursor)
        yield from page.items
        cursor = page.next_cursor
        if not cursor:
            return


def whole(read: Callable[[], Page[T]]) -> Iterator[T]:
    """Read a list that the API doesn't split into pages."""
    yield from read().items
