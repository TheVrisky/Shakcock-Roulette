"""Ammunition system: magazine of live/blank shells.

Rules (from the design document):
- Magazine size is random between min_size and max_size (defaults 4..8).
- Live/blank composition is random.
- The magazine is guaranteed to contain at least one shell of each type,
  so a round can never be degenerate (all-blank or all-live).
- Shell order is hidden from players; no counts are ever exposed publicly.
"""

import random
from collections import deque
from enum import Enum


class ShellType(Enum):
    LIVE = "LIVE"
    BLANK = "BLANK"


class Magazine:
    """Host-only state. `to_public_dict` must never leak composition."""

    def __init__(self, min_size=4, max_size=8, rng=None):
        if not (1 <= min_size <= max_size):
            raise ValueError("magazine bounds are invalid")
        self.min_size = int(min_size)
        self.max_size = int(max_size)
        self._rng = rng if rng is not None else random.Random()
        self._shells = deque()
        self.rebuild()

    # ------------------------------------------------------------------
    def _build_composition(self):
        size = self._rng.randint(self.min_size, self.max_size)
        # Guarantee at least one of each type, rest is fully random.
        shells = [ShellType.LIVE, ShellType.BLANK]
        shells.extend(self._rng.choice([ShellType.LIVE, ShellType.BLANK]) for _ in range(size - 2))
        self._rng.shuffle(shells)
        return shells

    def rebuild(self):
        """Create a fresh random magazine (old order discarded)."""
        self._shells = deque(self._build_composition())

    def ensure_loaded(self):
        """Rebuild automatically when the magazine ran empty."""
        if self.is_empty:
            self.rebuild()
            return True
        return False

    # ------------------------------------------------------------------
    @property
    def is_empty(self):
        return len(self._shells) == 0

    def remaining(self):
        return len(self._shells)

    def peek(self):
        """Next shell without consuming it (host-side inspection/tests)."""
        if self.is_empty:
            self.ensure_loaded()
        return self._shells[0]

    def peek_many(self, count):
        """Upcoming shells without consuming them (for the magnifier).

        Returns at most `count` shells. The magazine is rebuilt first when
        empty, exactly like a normal shot would do.
        """
        count = max(0, int(count))
        if self.is_empty:
            self.ensure_loaded()
        return list(self._shells)[:count]

    def take(self):
        """Consume and return the next shell, or None if somehow empty."""
        if self.is_empty:
            return None
        shell = self._shells.popleft()
        return shell

    # ------------------------------------------------------------------
    def to_public_dict(self):
        """Client-safe info: nothing about counts or composition."""
        return {"loaded": not self.is_empty, "info": "unknown"}
