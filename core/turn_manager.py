"""Turn management: rotating fixed-direction cycle over alive players."""

import random


class TurnManager:
    """Tracks seat order and the current seat. Dead seats are skipped and
    removed from the cycle. The starter of a match can exclude the starter
    of the previous match so the same player doesn't always begin."""

    def __init__(self, seats, rng=None, exclude_starter=None):
        self.order = [int(s) for s in seats]
        self._rng = rng if rng is not None else random.Random()
        candidates = [s for s in self.order if s != exclude_starter]
        if not candidates:
            candidates = list(self.order)
        starter = self._rng.choice(candidates)
        self._current = starter
        self.starter = starter

    # ------------------------------------------------------------------
    @property
    def current_seat(self):
        return self._current

    def alive_seats(self, status_of):
        """Seats that are still alive, in table order."""
        return [s for s in self.order if status_of(s)]

    # ------------------------------------------------------------------
    def advance(self, status_of):
        """Move the turn to the next alive seat in fixed direction.

        `status_of(seat)` must return True when the seat may play.
        Returns the new current seat, or None when fewer than two seats
        are alive (match should end instead).
        """
        alive = self.alive_seats(status_of)
        if len(alive) < 2:
            return None
        idx = self.order.index(self._current)
        for step in range(1, len(self.order) + 1):
            candidate = self.order[(idx + step) % len(self.order)]
            if status_of(candidate):
                self._current = candidate
                return candidate
        return None  # pragma: no cover - unreachable

    def remove_seat(self, seat, status_of):
        """Drop a seat from the cycle (player died / disconnected).

        If it was the current seat, the turn moves to the next alive seat.
        """
        seat = int(seat)
        if seat not in self.order:
            return self._current  # unknown seat: no-op
        was_current = (seat == self._current)
        if was_current:
            return self.advance(status_of)
        return self._current
