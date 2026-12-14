"""Back and Forward over the places a person has been, like a browser. No window code and nothing
specific to one app: a place is any value that compares with ``==`` (a tuple of page, item, view).

- ``visit(place)`` records going somewhere new: it drops the Forward steps. Going where you already
  are changes nothing, so the same place is never twice in a row.
- ``back()`` / ``forward()`` return the place to show, or None when there is nowhere to go. They
  only move along the list; they never change what the places hold.
- ``exists(place)`` (optional) says whether a place can still be shown (the item may have been
  deleted or filtered out). Places that can't are skipped, in both directions and in
  ``can_back`` / ``can_forward`` (what greys the buttons).
"""

from __future__ import annotations

from typing import Callable, Generic, Hashable, TypeVar

Place = TypeVar("Place", bound=Hashable)

LIMIT = 200         # places kept; the oldest are forgotten first


class History(Generic[Place]):
    def __init__(self, exists: Callable[[Place], bool] = lambda place: True, limit: int = LIMIT):
        self._exists, self._limit = exists, limit
        self._places: list[Place] = []
        self._at = -1

    @property
    def current(self) -> Place | None:
        return self._places[self._at] if self._places else None

    def visit(self, place: Place) -> bool:
        """Record going to a new place. False (nothing recorded) when it is where we already are."""
        if self._places and place == self.current:
            return False
        del self._places[self._at + 1:]
        self._places.append(place)
        if len(self._places) > self._limit:
            del self._places[0]
        self._at = len(self._places) - 1
        return True

    def _find(self, step: int) -> int | None:
        """Index of the nearest place in that direction that can still be shown and is not the
        current one."""
        i = self._at + step
        while 0 <= i < len(self._places):
            place = self._places[i]
            if place != self.current and self._exists(place):
                return i
            i += step
        return None

    def can_back(self, here: Place | None = None) -> bool:
        """Whether Back has somewhere to go. ``here``: the place on screen when it differs from
        the last one recorded (Back would record it first, then go to an earlier place)."""
        if here is not None and self._places and here != self.current:
            return any(p != here and self._exists(p) for p in self._places[:self._at + 1])
        return self._find(-1) is not None

    def can_forward(self) -> bool:
        return self._find(+1) is not None

    def back(self) -> Place | None:
        return self._move(-1)

    def forward(self) -> Place | None:
        return self._move(+1)

    def clear(self) -> None:
        self._places, self._at = [], -1

    def _move(self, step: int) -> Place | None:
        found = self._find(step)
        if found is None:
            return None
        self._at = found
        return self._places[found]
