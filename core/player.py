"""Player model for Shakcock Roulette game engine."""

from enum import Enum


class PlayerStatus(Enum):
    ALIVE = "ALIVE"
    DEAD = "DEAD"


class Player:
    """A single participant seated at the table.

    Seats are 1-based and assigned by the match manager. Hearts decrease
    only through the engine (host-authoritative); the frontend never
    mutates player state.
    """

    def __init__(self, name, seat, hearts):
        if not name or not str(name).strip():
            raise ValueError("player name must be a non-empty string")
        self.name = str(name).strip()
        self.seat = int(seat)
        self.max_hearts = int(hearts)
        self.hearts = int(hearts)
        self.status = PlayerStatus.ALIVE

    # ------------------------------------------------------------------
    @property
    def is_alive(self):
        return self.status == PlayerStatus.ALIVE

    def take_damage(self):
        """Remove one heart. A player at zero hearts is dead."""
        if not self.is_alive:
            return False
        self.hearts = max(0, self.hearts - 1)
        if self.hearts == 0:
            self.status = PlayerStatus.DEAD
        return True

    def reset(self, hearts):
        """Restore a player for a new match."""
        self.max_hearts = int(hearts)
        self.hearts = int(hearts)
        self.status = PlayerStatus.ALIVE

    # ------------------------------------------------------------------
    def to_public_dict(self):
        """Safe representation for the UI/network (no hidden info exists here)."""
        dead = self.status == PlayerStatus.DEAD
        return {
            "name": self.name,
            "seat": self.seat,
            "hearts": None if dead else self.hearts,
            "max_hearts": self.max_hearts,
            "status": self.status.value,
        }
