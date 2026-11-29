"""Event/announcement manager: keeps the full match event history."""

import time
from dataclasses import dataclass, field
from typing import List


@dataclass
class Event:
    seq: int
    kind: str          # e.g. "MATCH_STARTED", "TURN_CHANGED", "SHOT_FIRED"
    text: str          # Persian announcement text
    ts: float = field(default_factory=time.time)


class EventManager:
    """Append-only history. New events go to the end; never cleared between
    matches so the announcement history survives across games."""

    def __init__(self):
        self._history = []
        self._seq = 0

    def log(self, kind, text):
        self._seq += 1
        event = Event(seq=self._seq, kind=kind, text=text)
        self._history.append(event)
        return event

    @property
    def history(self):
        return list(self._history)

    def recent(self, count=10):
        """Last N events, oldest first (for the announcement board)."""
        return list(self._history[-count:])

    def total(self):
        return len(self._history)
