"""Central game state container (host-side, never sent raw to clients)."""

from enum import Enum


class GamePhase(Enum):
    LOBBY = "LOBBY"
    PLAYING = "PLAYING"
    MATCH_ENDED = "MATCH_ENDED"   # one round (دست) finished, more remain
    GAME_ENDED = "GAME_ENDED"     # all rounds played, the king is decided


class GameState:
    """Holds all authoritative state for one running game session.

    Stage 7: a full GAME consists of `rounds_total` rounds (دست). Each
    round is one classic last-man-standing match; the round winner gets
    a point. After all rounds the top scorer becomes the شاه‌تیر (king).
    """

    def __init__(self, settings):
        self.settings = settings  # validated settings dict
        self.phase = GamePhase.LOBBY
        self.players = {}          # seat -> Player
        self.magazine = None       # Magazine, created when a match starts
        self.magazine_reveal = None  # counts revealed after each reload
        self.turns = None          # TurnManager
        self.current_target_seat = None
        self.starter_seat = None   # starter of the current/last match
        self.winner_seat = None    # winner of the current/last round
        # --- multi-round game tracking ---
        self.rounds_total = int(settings.get("rounds_per_game", 7))
        self.round_number = 0      # 1-based once the game starts
        self.round_wins = {}       # seat -> rounds won
        self.game_winner_seat = None  # شاه‌تیر once the game ends

    # ------------------------------------------------------------------
    @property
    def alive_players(self):
        return [p for p in self.players.values() if p.is_alive]

    def get_player(self, seat):
        return self.players.get(int(seat))

    def seat_order(self):
        return sorted(self.players.keys())

    def round_standings(self):
        """[{seat, name, wins}] sorted by wins desc, seat asc."""
        rows = []
        for seat in self.seat_order():
            rows.append({
                "seat": seat,
                "name": self.players[seat].name,
                "wins": self.round_wins.get(seat, 0),
            })
        rows.sort(key=lambda r: (-r["wins"], r["seat"]))
        return rows

    # ------------------------------------------------------------------
    def to_public_state(self, recent_events):
        """Client-safe snapshot. Never includes magazine composition,
        except the one-shot `magazine_reveal` counts sent after a reload
        (totals only — the shell ORDER stays hidden)."""
        return {
            "phase": self.phase.value,
            "players": [p.to_public_dict() for p in
                        (self.players[s] for s in self.seat_order())],
            "turn_seat": self.turns.current_seat if self.turns else None,
            "target_seat": self.current_target_seat,
            "starter_seat": self.starter_seat,
            "winner_seat": self.winner_seat,
            "magazine": self.magazine.to_public_dict() if self.magazine else None,
            "magazine_reveal": self.magazine_reveal,
            # multi-round fields
            "round_number": self.round_number,
            "rounds_total": self.rounds_total,
            "round_wins": self.round_standings(),
            "last_round_winner_seat": self.winner_seat,
            "game_winner_seat": self.game_winner_seat,
            "turn_seconds": self.settings.get("turn_time"),
            "events": [vars(e) for e in recent_events],
        }
