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
from storage import profiles as profiles_store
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
        """Stage 5: write exactly one history entry per finished match.

        Local, test-room and network matches all run through this
        controller, so every finished match is recorded the same way.
        History problems must never break gameplay.
        """
        if self._recorded or self.match is None:
            return
        state = self.match.state
        if state.phase is not GamePhase.MATCH_ENDED or not state.winner_seat:
            return
        self._recorded = True  # first FINISHED observation wins
        try:
            names = [state.players[s].name for s in state.seat_order()]
            winner = state.players[state.winner_seat].name
            history_store.record(names, winner=winner, mode=self.mode)
        except Exception:  # pragma: no cover - defensive
            pass
        try:
            # Local/test profile stats: only players whose names match a
            # local profile are counted. This is deliberately host-local;
            # network profile sync is a stage 10 concern.
            participants = []
            for seat in state.seat_order():
                player = state.players[seat]
                participants.append({
                    "name": player.name,
                    "won": seat == state.winner_seat,
                    "revives_used": player.revives_used,
                    "items_used": player.items_used,
                    "shots_fired": player.shots_fired,
                    "live_hits": player.live_hits,
                    "damage_dealt": player.damage_dealt,
                    "damage_taken": player.damage_taken,
                    "kills": player.kills,
                    "knife_kills": player.knife_kills,
                })
            profiles_store.record_match(participants, mode=self.mode)
        except Exception:  # pragma: no cover - defensive
            pass

    # ------------------------------------------------------------------
    # Lifecycle (mirrors the future client-side API)
    # ------------------------------------------------------------------
    def start_local_match(self, names, avatars=None):
        try:
            settings = self.settings
            if settings is None:
                settings = settings_store.load_settings()
            self.match = MatchManager(settings=settings, rng=self.rng, events=self.events)
            self.match.start_match(names, avatars=avatars)
            self._recorded = False  # new match, allow a fresh record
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

    def remove_player(self, seat, reason="disconnected"):
        """Stage 10: permanently remove a disconnected player.

        The match is recorded before/after removal so a disconnect that
        ends the match still lands in history and profile stats.
        """
        try:
            self._maybe_record_match()
            self._match().remove_player(seat, reason=reason)
            self._maybe_record_match()
            return self._ok()
        except (MatchError, ValueError) as exc:
            return self._fail(exc)
        except Exception as exc:  # pragma: no cover - defensive
            return self._fail(exc)

    # ------------------------------------------------------------------
    # Items + between-hand shop (stage 7)
    # ------------------------------------------------------------------
    def use_item(self, shooter_seat, item_id):
        try:
            result = self._match().use_item(shooter_seat, item_id)
            payload = self._ok(result)
            self._maybe_record_match()
            return payload
        except (MatchError, ValueError) as exc:
            return self._fail(exc)
        except Exception as exc:  # pragma: no cover - defensive
            return self._fail(exc)

    def open_shop(self):
        try:
            self._match().open_shop()
            return self._ok()
        except (MatchError, ValueError) as exc:
            return self._fail(exc)
        except Exception as exc:  # pragma: no cover - defensive
            return self._fail(exc)

    def shop_pick(self, seat, item_id):
        try:
            self._match().shop_pick(seat, item_id)
            return self._ok()
        except (MatchError, ValueError) as exc:
            return self._fail(exc)
        except Exception as exc:  # pragma: no cover - defensive
            return self._fail(exc)

    def finish_shop(self):
        try:
            self._match().finish_shop()
            self._recorded = False
            return self._ok()
        except (MatchError, ValueError) as exc:
            return self._fail(exc)
        except Exception as exc:  # pragma: no cover - defensive
            return self._fail(exc)
