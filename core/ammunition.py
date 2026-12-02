"""Ammunition system: magazine of live/blank shells.

Rules (stage 7 update — Buckshot-Roulette style):
- Magazine size is random between min_size and max_size (defaults 8..15).
- Composition is random, but bounded so a magazine is never degenerate:
    * at least 1 blank shell (the round can never be all-live),
    * at most 6 blank shells,
    * therefore at least size-6 live shells, and always >= 2 live shells
      for any size in the 8..15 range.
- Shell order is hidden from players; `to_public_dict` never leaks counts.
- The composition counts are exposed ONLY through `to_reveal_dict()`,
  which the match manager attaches to the public state right after a
  fresh magazine is loaded so the table can play the 3-second reveal
  animation ("this many live, this many blanks").
"""

import random
from collections import deque
from enum import Enum


class ShellType(Enum):
    LIVE = "LIVE"
    BLANK = "BLANK"


class Magazine:
    """Host-only state. `to_public_dict` must never leak composition."""

    def __init__(self, min_size=8, max_size=15, rng=None):
        if not (1 <= min_size <= max_size):
            raise ValueError("magazine bounds are invalid")
        self.min_size = int(min_size)
        self.max_size = int(max_size)
        self._rng = rng if rng is not None else random.Random()
        self._shells = deque()
        self._counts = {"LIVE": 0, "BLANK": 0}
        self.rebuild()

    # ------------------------------------------------------------------
    def _build_composition(self):
        """Random magazine honouring the stage-7 composition bounds:
        1 <= blanks <= 6 (so live >= size-6 >= 2 for sizes 8..15)."""
        size = self._rng.randint(self.min_size, self.max_size)
        max_blanks = min(6, size - 2)          # keep at least 2 live shells
        blanks = self._rng.randint(1, max_blanks)
        live = size - blanks                   # >= 2 by construction
        shells = [ShellType.LIVE] * live + [ShellType.BLANK] * blanks
        self._rng.shuffle(shells)
        return shells, {"LIVE": live, "BLANK": blanks}

    def rebuild(self):
        """Create a fresh random magazine (old order discarded)."""
        shells, counts = self._build_composition()
        self._shells = deque(shells)
        self._counts = counts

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

    def take(self):
        """Consume and return the next shell, or None if somehow empty."""
        if self.is_empty:
            return None
        return self._shells.popleft()

    # ------------------------------------------------------------------
    def to_reveal_dict(self):
        """Composition counts for the start-of-magazine reveal animation.

        This is safe to show because it is sent exactly ONCE per reload
        (the shells' ORDER stays hidden — players only learn totals,
        like Buckshot Roulette's loader screen).
        """
        return {
            "total": self._counts["LIVE"] + self._counts["BLANK"],
            "live": self._counts["LIVE"],
            "blank": self._counts["BLANK"],
        }

    def to_public_dict(self):
        """Client-safe info: nothing about counts or composition."""
        return {"loaded": not self.is_empty, "info": "unknown"}
