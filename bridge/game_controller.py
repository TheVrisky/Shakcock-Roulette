"""Game controller: connects the frontend to the match engine.

Stage 3: runs a local (hotseat) match inside the same process so the game
UI can be built and tested before the LAN stage. The public method set
mirrors exactly what a network client will call in stage 4, so the
frontend never needs to change when networking lands.

Every method returns a JSON-serializable dict:
    {"ok": True,  "state": <public state>, ["result": <action result>]}
    {"ok": False, "code": <error code>, "error": <message>}

Engine exceptions never leak to JavaScript.
"""

import config
from core.event_manager import EventManager
from core.game_state import GamePhase
from core.match_manager import MatchError, MatchManager
from storage import history as history_store
from storage import scores as scores_store
from storage import settings as settings_store


class GameController:
    """Owns one MatchManager (or none while in the lobby)."""

    ANNOUNCE_COUNT = 10  # events shown on the announcement board

    def __init__(self, settings=None, rng=None, events=None):
        self.settings = settings  # None -> engine loads stored/default settings
        self.rng = rng
        self.events = events if events is not None else EventManager()
        self.match = None  # MatchManager once a match starts
        self.mode = "local"  # "local" | "test" | "network" (set by the owner)
        self._recorded = False  # stage 5: one history entry per finished match
        self._scored_round = 0  # stage 7: last round already added to the scoreboard

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _snapshot(self):
        """Public, client-safe snapshot of the whole game."""
        recent = self.events.recent(self.ANNOUNCE_COUNT)
        if self.match is None:
            return {
                "phase": GamePhase.LOBBY.value,
                "players": [],
                "turn_seat": None,
                "target_seat": None,
                "starter_seat": None,
                "winner_seat": None,
                "magazine": None,
                "events": [vars(e) for e in recent],
            }
        return self.match.state.to_public_state(recent)

    def _ok(self, result=None):
        payload = {"ok": True, "state": self._snapshot()}
        if result is not None:
            payload["result"] = result
        return payload

    @staticmethod
    def _fail(exc):
        if isinstance(exc, MatchError):
            return {"ok": False, "code": exc.code, "error": exc.message}
        return {"ok": False, "code": "INTERNAL", "error": str(exc)}

    def _match(self):
        if self.match is None:
            raise MatchError("NO_MATCH", "no match is running")
        return self.match

    def _maybe_record_match(self):
        """Stage 5: write exactly one history entry per finished round.
        Stage 7: also move the persistent win/loss scoreboard.

        Local, test-room and network matches all run through this
        controller, so every finished round is recorded the same way.
        Storage problems must never break gameplay.
        """
        if self.match is None:
            return
        state = self.match.state
        ended = state.phase in (GamePhase.MATCH_ENDED, GamePhase.GAME_ENDED)
        if not ended or not state.winner_seat:
            return
        if not self._recorded:
            self._recorded = True  # first FINISHED observation wins
            try:
                names = [state.players[s].name for s in state.seat_order()]
                winner = state.players[state.winner_seat].name
                history_store.record(names, winner=winner, mode=self.mode)
            except Exception:  # pragma: no cover - defensive
                pass
        if state.round_number > self._scored_round:
            self._scored_round = state.round_number
            try:
                winner = state.players[state.winner_seat].name
                losers = [
                    state.players[s].name for s in state.seat_order()
                    if s != state.winner_seat
                ]
                scores_store.record_round_result(winner, losers)
            except Exception:  # pragma: no cover - defensive
                pass

    # ------------------------------------------------------------------
    # Lifecycle (mirrors the future client-side API)
    # ------------------------------------------------------------------
    def start_local_match(self, names):
        try:
            settings = self.settings
            if settings is None:
                settings = settings_store.load_settings()
            self.match = MatchManager(settings=settings, rng=self.rng, events=self.events)
            self.match.start_match(names)
            self._recorded = False  # new game, allow a fresh record
            self._scored_round = 0  # new game: round 1 is scoreable again
            return self._ok()
        except (MatchError, ValueError) as exc:
            self.match = None
            return self._fail(exc)
        except Exception as exc:  # pragma: no cover - defensive
            self.match = None
            return self._fail(exc)

    def prepare_next_match(self):
        try:
            self._match().prepare_next_match()
            self._recorded = False  # new round, allow a fresh record
            return self._ok()
        except (MatchError, ValueError) as exc:
            return self._fail(exc)
        except Exception as exc:  # pragma: no cover - defensive
            return self._fail(exc)

    def reset_game(self):
        """Return to the lobby. Match state is dropped, event history stays."""
        self.match = None
        return self._ok()

    # ------------------------------------------------------------------
    # In-match actions
    # ------------------------------------------------------------------
    def get_game_state(self):
        self._maybe_record_match()
        return self._ok()

    def select_target(self, shooter_seat, target_seat):
        try:
            target_seat = self._match().select_target(shooter_seat, target_seat)
            return self._ok({"target_seat": target_seat})
        except (MatchError, ValueError) as exc:
            return self._fail(exc)
        except Exception as exc:  # pragma: no cover - defensive
            return self._fail(exc)

    def shoot(self, shooter_seat):
        try:
            result = self._match().shoot(shooter_seat)
            payload = self._ok(result)
            self._maybe_record_match()
            return payload
        except (MatchError, ValueError) as exc:
            return self._fail(exc)
        except Exception as exc:  # pragma: no cover - defensive
            return self._fail(exc)

    def force_end_turn(self):
        try:
            next_seat = self._match().force_end_turn()
            payload = self._ok({"next_turn_seat": next_seat})
            self._maybe_record_match()
            return payload
        except (MatchError, ValueError) as exc:
            return self._fail(exc)
        except Exception as exc:  # pragma: no cover - defensive
            return self._fail(exc)
