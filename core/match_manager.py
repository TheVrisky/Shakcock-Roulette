"""Match manager: host-authoritative match flow and validation.

All important actions (target selection, shooting, damage, death, winner
detection) are validated here. The frontend only renders state; clients
cannot mutate anything directly.
"""

import config
from core.ammunition import Magazine, ShellType
from core.event_manager import EventManager
from core.game_state import GamePhase, GameState
from core.player import Player
from core.turn_manager import TurnManager


class MatchError(Exception):
    """Validation failure for a requested action (never crashes the game)."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class MatchManager:
    """Runs matches on top of a GameState. Network-free: tested in isolation."""

    def __init__(self, settings=None, rng=None, events=None):
        clean, errors = config.validate_settings(settings or {})
        if errors:
            raise ValueError("invalid settings: " + "; ".join(errors))
        self.rng = rng
        self.events = events if events is not None else EventManager()
        self.state = GameState(clean)

    # ------------------------------------------------------------------
    # Match lifecycle
    # ------------------------------------------------------------------
    def start_match(self, names):
        """Start a brand-new match with the given player names (2..8)."""
        names = [str(n).strip() for n in names if str(n).strip()]
        if not (2 <= len(names) <= config.MAX_PLAYERS_MAX):
            raise MatchError(
                "BAD_PLAYER_COUNT",
                f"match needs between {config.MAX_PLAYERS_MIN} and {config.MAX_PLAYERS_MAX} players",
            )
        if self.state.phase == GamePhase.PLAYING:
            raise MatchError("MATCH_RUNNING", "a match is already running")

        s = self.state.settings
        self.state.players = {
            seat: Player(name, seat, s["initial_hearts"])
            for seat, name in enumerate(names, start=1)
        }
        self._begin_round()
        self.events.log(
            "MATCH_STARTED",
            f"مسابقه با {len(names)} بازیکن آغاز شد. شروع‌کننده: {self._player(self.state.starter_seat).name}",
        )
        self.events.log("TURN_CHANGED", f"نوبت {self._player(self.state.starter_seat).name} است.")
        return self.state

    def prepare_next_match(self):
        """Auto-restart flow: same players, everything reset, new starter
        that avoids the previous starter. Event history is preserved."""
        if self.state.phase != GamePhase.MATCH_ENDED:
            raise MatchError("MATCH_NOT_ENDED", "previous match has not finished")
        for player in self.state.players.values():
            player.reset(self.state.settings["initial_hearts"])
        self._begin_round()
        self.events.log(
            "MATCH_RESTARTED",
            f"مسابقه جدید آغاز شد. شروع‌کننده: {self._player(self.state.starter_seat).name}",
        )
        self.events.log("TURN_CHANGED", f"نوبت {self._player(self.state.starter_seat).name} است.")
        return self.state

    def _begin_round(self):
        s = self.state.settings
        seats = sorted(self.state.players.keys())
        self.state.magazine = Magazine(s["magazine_min"], s["magazine_max"], rng=self.rng)
        self.state.turns = TurnManager(
            seats, rng=self.rng, exclude_starter=self.state.starter_seat,
        )
        self.state.starter_seat = self.state.turns.starter
        self.state.current_target_seat = None
        self.state.winner_seat = None
        self.state.phase = GamePhase.PLAYING

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def select_target(self, shooter_seat, target_seat):
        """First click: mark a target. Re-selecting another seat replaces it."""
        self._assert_playing()
        shooter = self._assert_current(shooter_seat)
        target_seat = int(target_seat)
        target = self.state.get_player(target_seat)
        if target is None:
            raise MatchError("UNKNOWN_TARGET", "no player at this seat")
        if not target.is_alive:
            raise MatchError("TARGET_DEAD", "dead players cannot be targeted")
        if target_seat == shooter.seat:
            raise MatchError("SELF_TARGET", "you cannot target yourself")

        self.state.current_target_seat = target_seat
        self.events.log(
            "TARGET_SELECTED",
            f"{shooter.name}، {target.name} را به‌عنوان هدف انتخاب کرد.",
        )
        return target_seat

    def shoot(self, shooter_seat):
        """Second click: fire at the selected target.

        Consumes one shell; live shells remove one heart. The turn always
        moves to the next alive player afterwards. An emptied magazine is
        rebuilt automatically.
        """
        self._assert_playing()
        shooter = self._assert_current(shooter_seat)
        target_seat = self.state.current_target_seat
        if target_seat is None:
            raise MatchError("NO_TARGET", "select a target before shooting")
        target = self.state.get_player(target_seat)
        if target is None or not target.is_alive:
            self.state.current_target_seat = None
            raise MatchError("TARGET_DEAD", "target is no longer valid")

        # Guard against duplicate shoot requests racing in: consuming the
        # target before validating the shell means a replayed request hits
        # NO_TARGET on the second call.
        shell = self.state.magazine.take()
        if shell is None:
            raise MatchError("EMPTY_MAGAZINE", "magazine is unexpectedly empty")
        self.state.current_target_seat = None
        magazine_rebuilt = self.state.magazine.ensure_loaded()

        self.events.log("SHOT_FIRED", f"{shooter.name} به {target.name} شلیک کرد.")
        if shell == ShellType.BLANK:
            self.events.log("SHELL_BLANK", "فشنگ مشقی بود.")
            result_shell = "BLANK"
            died = False
        else:
            self.events.log("SHELL_LIVE", "فشنگ واقعی بود!")
            target.take_damage()
            result_shell = "LIVE"
            died = not target.is_alive
            if died:
                self.events.log("PLAYER_DIED", f"{target.name} حذف شد.")
            else:
                self.events.log(
                    "PLAYER_DAMAGED",
                    f"{target.name} یک قلب از دست داد. اکنون {target.hearts} قلب دارد.",
                )

        next_seat = self._after_shot(target_seat if died else None)
        result = {
            "shell": result_shell,
            "shooter_seat": shooter.seat,
            "target_seat": target_seat,
            "target_hearts": None if died else target.hearts,
            "target_died": died,
            "magazine_rebuilt": magazine_rebuilt,
            "next_turn_seat": next_seat,
            "winner_seat": self.state.winner_seat,
            "match_ended": self.state.phase == GamePhase.MATCH_ENDED,
        }
        return result

    def force_end_turn(self):
        """Timeout path: current player loses the turn."""
        self._assert_playing()
        current = self._player(self.state.turns.current_seat)
        next_seat = self.state.turns.advance(lambda s: self._player(s).is_alive)
        if next_seat is None:
            self._declare_winner()
            return None
        self.events.log("TURN_CHANGED", f"زمان نوبت {current.name} تمام شد. نوبت {self._player(next_seat).name} است.")
        return next_seat

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _after_shot(self, dead_seat):
        """Advance the turn, handle deaths and winner detection."""
        if dead_seat is not None:
            self.state.turns.remove_seat(dead_seat, lambda s: self._player(s).is_alive)
        alive = self.state.alive_players
        if len(alive) <= 1:
            self._declare_winner()
            return None
        next_seat = self.state.turns.advance(lambda s: self._player(s).is_alive)
        self.events.log("TURN_CHANGED", f"نوبت {self._player(next_seat).name} است.")
        return next_seat

    def _declare_winner(self):
        alive = self.state.alive_players
        if len(alive) != 1:
            return None
        winner = alive[0]
        self.state.winner_seat = winner.seat
        self.state.phase = GamePhase.MATCH_ENDED
        self.state.current_target_seat = None
        self.events.log("MATCH_FINISHED", f"{winner.name} برنده مسابقه شد.")
        return winner.seat

    def _assert_playing(self):
        if self.state.phase != GamePhase.PLAYING:
            raise MatchError("WRONG_PHASE", f"action not allowed in phase {self.state.phase.value}")

    def _assert_current(self, seat):
        seat = int(seat)
        player = self.state.get_player(seat)
        if player is None:
            raise MatchError("UNKNOWN_PLAYER", "no player at this seat")
        if not player.is_alive:
            raise MatchError("PLAYER_DEAD", "dead players cannot act")
        if self.state.turns is None or seat != self.state.turns.current_seat:
            raise MatchError("NOT_YOUR_TURN", "it is not this player's turn")
        return player

    def _player(self, seat):
        return self.state.get_player(seat)
