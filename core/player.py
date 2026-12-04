"""Player model for Shakcock Roulette game engine."""

from enum import Enum

from core import items as item_catalog


class PlayerStatus(Enum):
    ALIVE = "ALIVE"
    DEAD = "DEAD"


class Player:
    """A single participant seated at the table.

    Seats are 1-based and assigned by the match manager. Hearts decrease
    only through the engine (host-authoritative); the frontend never
    mutates player state. The inventory is also host-authoritative: items
    are added/removed only by the match manager.
    """

    def __init__(self, name, seat, hearts, inventory=None, lives=0,
                 avatar=None):
        if not name or not str(name).strip():
            raise ValueError("player name must be a non-empty string")
        self.name = str(name).strip()
        self.seat = int(seat)
        self.max_hearts = int(hearts)
        self.hearts = int(hearts)
        self.status = PlayerStatus.ALIVE
        self.lives = max(0, int(lives))  # extra revives left this match
        self.revives_used = 0
        self.avatar = avatar  # stage 9: avatar id, cosmetic only
        self.inventory = []
        self.sawed_off = False   # next shot deals 2 damage (knife)
        self.loop_active = False  # keep the turn after the next shot (loop)
        # stage 9: per-match counters feeding local profile stats
        self.shots_fired = 0
        self.live_hits = 0
        self.damage_dealt = 0
        self.damage_taken = 0
        self.items_used = 0
        self.kills = 0
        self.knife_kills = 0
        for item_id in inventory or []:
            self.add_item(item_id)

    # ------------------------------------------------------------------
    @property
    def is_alive(self):
        return self.status == PlayerStatus.ALIVE

    def take_damage(self, amount=1):
        """Remove `amount` hearts. A player at zero hearts is dead."""
        if not self.is_alive:
            return False
        self.hearts = max(0, self.hearts - max(1, int(amount)))
        if self.hearts == 0:
            self.status = PlayerStatus.DEAD
            self.clear_effects()
        return True

    def heal(self, amount=1):
        """Restore up to `amount` hearts without exceeding max_hearts."""
        if not self.is_alive:
            return 0
        before = self.hearts
        self.hearts = min(self.max_hearts, self.hearts + max(0, int(amount)))
        return self.hearts - before

    def revive(self, hearts):
        """Consume one life and return to play. Returns True on success."""
        if self.lives <= 0:
            return False
        self.lives -= 1
        self.revives_used += 1
        self.status = PlayerStatus.ALIVE
        self.hearts = min(self.max_hearts, max(1, int(hearts)))
        self.clear_effects()
        return True

    # ------------------------------------------------------------------
    # Inventory
    # ------------------------------------------------------------------
    def add_item(self, item_id, max_slots=None):
        """Add one item instance. Returns False for bad IDs / full inventory."""
        item_id = item_catalog.normalize(item_id)
        if item_id is None:
            return False
        if max_slots is not None and len(self.inventory) >= int(max_slots):
            return False
        self.inventory.append(item_id)
        return True

    def remove_item(self, item_id):
        """Remove one instance; returns True when it was present."""
        item_id = item_catalog.normalize(item_id)
        if item_id is None or item_id not in self.inventory:
            return False
        self.inventory.remove(item_id)
        return True

    def has_item(self, item_id):
        item_id = item_catalog.normalize(item_id)
        return item_id is not None and item_id in self.inventory

    def clear_effects(self):
        self.sawed_off = False
        self.loop_active = False

    # ------------------------------------------------------------------
    def reset(self, hearts, keep_inventory=True, lives=0):
        """Restore a player for a new round/match.

        Inventory is kept by default because items are earned between
        hands; set `keep_inventory=False` for a completely fresh start.
        Lives and revives_used are reset for every new match.
        """
        self.max_hearts = int(hearts)
        self.hearts = int(hearts)
        self.status = PlayerStatus.ALIVE
        self.lives = max(0, int(lives))
        self.revives_used = 0
        self.clear_effects()
        self.shots_fired = 0
        self.live_hits = 0
        self.damage_dealt = 0
        self.damage_taken = 0
        self.items_used = 0
        self.kills = 0
        self.knife_kills = 0
        if not keep_inventory:
            self.inventory = []

    # ------------------------------------------------------------------
    def to_public_dict(self):
        """Safe representation for the UI/network (no hidden info exists here)."""
        dead = self.status == PlayerStatus.DEAD
        return {
            "name": self.name,
            "seat": self.seat,
            "hearts": None if dead else self.hearts,
            "max_hearts": self.max_hearts,
            "lives": self.lives,
            "revives_used": self.revives_used,
            "avatar": self.avatar,
            "status": self.status.value,
            "inventory": list(self.inventory),
            "sawed_off": self.sawed_off,
            "loop_active": self.loop_active,
        }
