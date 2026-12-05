"""Central game state container (host-side, never sent raw to clients)."""

from enum import Enum


class GamePhase(Enum):
    LOBBY = "LOBBY"
    PLAYING = "PLAYING"
    MATCH_ENDED = "MATCH_ENDED"
    SHOP = "SHOP"


class GameState:
    """Holds all authoritative state for one running game session."""

    def __init__(self, settings):
        self.settings = settings  # validated settings dict
        self.phase = GamePhase.LOBBY
        self.players = {}          # seat -> Player
        self.magazine = None       # Magazine, created when a match starts
        self.turns = None          # TurnManager
        self.current_target_seat = None
        self.starter_seat = None   # starter of the current/last match
        self.winner_seat = None
        # stage 7: {seat: {"offer": [item ids], "picked": item id/None/__SKIP__}}
        self.shop = None

    # ------------------------------------------------------------------
    @property
    def alive_players(self):
        return [p for p in self.players.values() if p.is_alive]

    def get_player(self, seat):
        return self.players.get(int(seat))

    def seat_order(self):
        return sorted(self.players.keys())

    # ------------------------------------------------------------------
    def to_public_state(self, recent_events):
        """Client-safe snapshot. Never includes magazine composition/counts
        or the private results of a magnifier (those travel only in the
        actor's action result)."""
        return {
            "phase": self.phase.value,
            "players": [p.to_public_dict() for p in
                        (self.players[s] for s in self.seat_order())],
            "turn_seat": self.turns.current_seat if self.turns else None,
            "target_seat": self.current_target_seat,
            "starter_seat": self.starter_seat,
            "winner_seat": self.winner_seat,
            "magazine": self.magazine.to_public_dict() if self.magazine else None,
            "turn_seconds": self.settings.get("turn_time"),
            "max_inventory": self.settings.get("max_inventory"),
            "shop": self.shop,
            "events": [vars(e) for e in recent_events],
        }
