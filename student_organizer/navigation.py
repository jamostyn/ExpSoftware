"""The Back and Forward buttons of the main window, their keys, and the history behind them
(history.py). It knows no places and no widgets of the app: it is given ``here()`` (where the
person is now, or None when there is nowhere to record), ``show(place)`` (go there) and
``exists(place)`` (whether it can still be shown).

Back and Forward only move; they never change, save or lose anything. Going Back from a place
that was reached without being recorded (the list filter moved the selection) first records
that place, so Forward comes back to it.
"""

from __future__ import annotations

from tkinter import ttk

from .compat import BACK_FORWARD_KEYS
from .history import History


class BackForward:
    def __init__(self, master, here, show, exists):
        self.here, self.show = here, show
        self.history = History(exists)
        self.bar = ttk.Frame(master)
        self.back_button = ttk.Button(self.bar, text="Back", command=self.back)
        self.back_button.pack(side="left")
        self.forward_button = ttk.Button(self.bar, text="Forward", command=self.forward)
        self.forward_button.pack(side="left", padx=(4, 0))
        self.refresh()

    def bind_keys(self, window) -> None:
        """Keys on the main window; a dialog is another window, so they never reach it."""
        for key, command in zip(BACK_FORWARD_KEYS, (self.back, self.forward)):
            window.bind(key, lambda _event, command=command: (command(), "break")[1])

    def reset(self) -> None:
        """Forget everything (another data folder was opened: its ids mean other things)."""
        self.history.clear()
        self.visit()

    def visit(self) -> None:
        """Record where the person is now (nothing when it is the same place)."""
        place = self.here()
        if place is not None:
            self.history.visit(place)
        self.refresh()

    def back(self) -> None:
        self._record_if_new()
        self._go(self.history.back())

    def forward(self) -> None:
        self._go(self.history.forward())

    def _record_if_new(self) -> None:
        place = self.here()
        if place is not None and place != self.history.current:
            self.history.visit(place)

    def _go(self, place) -> None:
        if place is not None:
            self.show(place)
        self.refresh()

    def refresh(self) -> None:
        """Grey a button when there is nowhere to go. Back also counts the place on screen when
        it was not recorded (it would be recorded by going Back)."""
        self._enable(self.back_button, self.history.can_back(self.here()))
        self._enable(self.forward_button, self.history.can_forward())

    @staticmethod
    def _enable(button, on: bool) -> None:
        button.state(["!disabled" if on else "disabled"])
