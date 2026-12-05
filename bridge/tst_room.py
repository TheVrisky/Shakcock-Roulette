"""Test room: one human player + engine-driven bots (development aid).

The bots are NOT a separate simplified game: they sit on the remaining
seats of an ordinary MatchManager run through the same GameController the
local hotseat mode uses. Every bot action goes through the exact engine
validation (turn order, target rules, magazine, damage, item use, winner
detection) and every bot event lands on the same announcement board.

Bot policy is intentionally simple:
- when it is a bot's turn it may use one useful inventory item (heal,
  knife, loop, magnifier, or beer when it knows the next shell is blank);
- then it picks a uniformly random living target and fires.

Bots act ONE STEP AT A TIME: ``bot_step()`` resolves one bot turn (at most
one item plus the shot) so the frontend can show each turn slowly instead
of resolving every bot turn instantly.
"""

import random

from bridge.game_controller import GameController
from core import items as item_catalog


class RoomError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class TestRoom:
    """Wraps one GameController; the human is seat 1, bots fill seats 2..N."""

    __test__ = False  # not a pytest test class despite the name

    MIN_BOTS = 1
    MAX_BOTS = 7  # 1 human + 7 bots = 8 players (engine limit)

    def __init__(self, settings=None, rng=None):
        self.rng = rng if rng is not None else random.Random()
        self.controller = GameController(settings=settings, rng=self.rng)
        self.controller.mode = "test"
        self.bot_seats = set()
        self.human_seat = 1
        # Stage 7 bot memory: shells revealed by a magnifier, per seat.
        self.bot_memory = {}
        self._bot_item_seat = None
        self._bot_item_used = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def start(self, player_name, bot_count, avatars=None):
        """Start a test match: the human plus `bot_count` bots (2..8 total).

        Bots do NOT act here; the UI drives them one step at a time via
        :meth:`bot_step` so every turn is visible to the player. ``avatars``
        is an optional ``{name: avatar_id}`` mapping (cosmetic only).
        """
        try:
            bot_count = int(bot_count)
        except (TypeError, ValueError):
            raise RoomError("BAD_BOT_COUNT", "تعداد ربات‌ها نامعتبر است")
        if not (self.MIN_BOTS <= bot_count <= self.MAX_BOTS):
            raise RoomError(
                "BAD_BOT_COUNT",
                f"تعداد ربات‌ها باید بین {self.MIN_BOTS} تا {self.MAX_BOTS} باشد",
            )
        name = str(player_name or "").strip()
        if not name:
            raise RoomError("EMPTY_NAME", "نام بازیکن خالی است")

        names = [name]
        for seat in range(2, bot_count + 2):
            names.append(self._unique_bot_name(name, seat))

        result = self.controller.start_local_match(names, avatars=avatars)
        if not result.get("ok"):
            return result
        self.bot_seats = set(range(2, bot_count + 2))
        self.human_seat = 1
        self.bot_memory = {}
        self._bot_item_seat = None
        self._bot_item_used = False
        result["test_room"] = {
            "human_seat": self.human_seat,
            "bot_count": bot_count,
        }
        return self._refresh(result)

    def prepare_next_match(self):
        result = self.controller.prepare_next_match()
        self.bot_memory = {}
        self._bot_item_seat = None
        self._bot_item_used = False
        return self._refresh(result)

    def reset(self):
        """Leave the test room; the controller returns to an idle lobby."""
        self.bot_seats = set()
        self.bot_memory = {}
        self._bot_item_seat = None
        self._bot_item_used = False
        return self.controller.reset_game()

    # ------------------------------------------------------------------
    # Human actions (bots are stepped by the UI, one action per call)
    # ------------------------------------------------------------------
    def get_game_state(self):
        return self.controller.get_game_state()

    def select_target(self, target_seat):
        result = self.controller.select_target(self.human_seat, target_seat)
        # no bot can act on a bare selection; state returned as-is
        return result

    def shoot(self):
        result = self.controller.shoot(self.human_seat)
        if result.get("ok"):
            result["bots_pending"] = self.bot_turn_pending()
        return self._refresh(result)

    def force_end_turn(self):
        result = self.controller.force_end_turn()
        if result.get("ok"):
            result["bots_pending"] = self.bot_turn_pending()
        return self._refresh(result)

    def use_item(self, item_id):
        """The human (seat 1) uses an inventory item."""
        result = self.controller.use_item(self.human_seat, item_id)
        if result.get("ok"):
            result["bots_pending"] = self.bot_turn_pending()
        return self._refresh(result)

    # ------------------------------------------------------------------
    # Between-hand shop (stage 7)
    # ------------------------------------------------------------------
    def open_shop(self):
        result = self.controller.open_shop()
        if not result.get("ok"):
            return result
        state = self.controller.match.state
        for seat in sorted(self.bot_seats):
            entry = (state.shop or {}).get(seat)
            if entry is None:
                continue
            player = state.get_player(seat)
            choice = self._bot_shop_choice(entry.get("offer", []), player)
            picked = self.controller.shop_pick(seat, choice)
            if not picked.get("ok"):
                # Retry other offers, then pass (e.g. full inventory).
                for item_id in entry.get("offer", []):
                    if self.controller.shop_pick(seat, item_id).get("ok"):
                        break
                else:
                    self.controller.shop_pick(seat, None)
        return self._refresh(result)

    def shop_pick(self, item_id):
        """The human (seat 1) picks a shop offer; None passes."""
        result = self.controller.shop_pick(self.human_seat, item_id)
        return self._refresh(result)

    def finish_shop(self):
        result = self.controller.finish_shop()
        self.bot_memory = {}
        self._bot_item_seat = None
        self._bot_item_used = False
        return self._refresh(result)

    # ------------------------------------------------------------------
    # Bot brain: one turn per step, through the real engine
    # ------------------------------------------------------------------
    def bot_turn_pending(self):
        """True when the match is running and a bot holds the turn."""
        return self._current_bot_seat() is not None

    def _current_bot_seat(self):
        state = self.controller.match.state if self.controller.match else None
        if state is None or state.phase.value != "PLAYING":
            return None
        current = state.turns.current_seat
        if current is None or current not in self.bot_seats:
            return None  # human's turn (or nobody's)
        return current

    def bot_step(self):
        """Resolve one bot turn: optionally one item, then one shot.

        Returns a dict: ok, acted (False when no bot owed an action), plus
        shooter/target names, shell type, optional item details and the
        refreshed state so the UI can animate each bot turn separately.
        """
        empty_state = self.controller.get_game_state()["state"]
        seat = self._current_bot_seat()
        if seat is None:
            return {"ok": True, "acted": False, "state": empty_state,
                    "bots_pending": False}
        state = self.controller.match.state
        player = state.get_player(seat)
        alive_targets = [
            p.seat for p in state.alive_players if p.seat != seat
        ]
        if not alive_targets:
            return {"ok": True, "acted": False, "state": empty_state,
                    "bots_pending": False}

        # Reset the "one item per turn" flag when another bot's turn begins.
        if self._bot_item_seat != seat:
            self._bot_item_seat = seat
            self._bot_item_used = False

        item_payload = None
        item_id = self._choose_bot_item(seat, player)
        if item_id is not None:
            used = self.controller.use_item(seat, item_id)
            if used.get("ok"):
                self._bot_item_used = True
                item_result = used.get("result") or {}
                self._after_bot_item(seat, item_id, item_result)
                item_payload = {
                    "item": item_id,
                    "item_name": item_result.get("item_name")
                                 or item_catalog.name(item_id),
                    "item_effect": item_result.get("effect"),
                    "item_outcome": item_result.get("outcome"),
                    "item_private": item_result.get("private"),
                }
                # A heal/loop/etc. never ends the turn, but a pill can kill
                # the bot or even end the match; stop here in those cases.
                if state.phase.value != "PLAYING" or not player.is_alive:
                    payload = {
                        "ok": True,
                        "acted": True,
                        "action": "item",
                        "shooter_seat": seat,
                        "shooter": player.name,
                        "shell": None,
                        "target_seat": None,
                        "target": None,
                        "target_died": False,
                        "bots_pending": self.bot_turn_pending(),
                        "state": self.controller.get_game_state()["state"],
                    }
                    payload.update(item_payload)
                    return payload
                if state.turns.current_seat != seat:
                    # e.g. a future item that passes the turn
                    payload = {
                        "ok": True,
                        "acted": True,
                        "action": "item",
                        "shooter_seat": seat,
                        "shooter": player.name,
                        "shell": None,
                        "target_seat": None,
                        "target": None,
                        "target_died": False,
                        "bots_pending": self.bot_turn_pending(),
                        "state": self.controller.get_game_state()["state"],
                    }
                    payload.update(item_payload)
                    return payload
            # a rejected item simply falls through to the shot

        target = self.rng.choice(alive_targets)
        self.controller.select_target(seat, target)
        result = self.controller.shoot(seat)
        if not result.get("ok"):
            # engine refused (should not happen); stop to avoid spinning
            return {"ok": False, "acted": False, "state": empty_state,
                    "code": result.get("code"),
                    "error": result.get("error"),
                    "bots_pending": False}

        payload = result.get("result") or {}
        self._after_bot_shot(seat, payload)
        # A shot always ends the bot's "item allowance", even when a loop
        # keeps the turn on the same seat.
        self._bot_item_seat = None
        self._bot_item_used = False

        out = {
            "ok": True,
            "acted": True,
            "action": "shot",
            "shooter_seat": seat,
            "target_seat": target,
            "shooter": player.name,
            "target": getattr(state.get_player(target), "name", str(target)),
            "shell": payload.get("shell"),
            "damage": payload.get("damage", 1),
            "sawed_off": bool(payload.get("sawed_off")),
            "target_died": bool(payload.get("target_died")),
            "turn_kept": bool(payload.get("next_turn_seat") == seat
                              and state.phase.value == "PLAYING"),
            "bots_pending": self.bot_turn_pending(),
            "state": self.controller.get_game_state()["state"],
        }
        if item_payload:
            out.update(item_payload)
        return out

    # ------------------------------------------------------------------
    # Bot item helpers
    # ------------------------------------------------------------------
    def _choose_bot_item(self, seat, player):
        """Pick one useful item, or None. Never risks a lethal pill."""
        if self._bot_item_used:
            return None
        ids = list(player.inventory)
        if not ids:
            return None
        state = self.controller.match.state

        # Healing first. Pills are only used when a 1-heart loss cannot
        # kill the bot (hearts >= 2), so bots never suicide on pills.
        if (player.hearts < player.max_hearts and player.hearts >= 2
                and "PILLS" in ids):
            return "PILLS"
        if player.hearts < player.max_hearts and "CIGARETTES" in ids:
            return "CIGARETTES"
        # Offensive/preparation items.
        if not player.sawed_off and "KNIFE" in ids:
            return "KNIFE"
        if not player.loop_active and "LOOP" in ids:
            return "LOOP"

        memory = self.bot_memory.get(seat) or []
        if not memory and "MAGNIFIER" in ids:
            return "MAGNIFIER"
        if memory and memory[0] == "BLANK" and "BEER" in ids:
            return "BEER"
        # Beer without knowledge is a blind gamble; skip it.
        return None

    def _after_bot_item(self, seat, item_id, result):
        state = self.controller.match.state
        if item_id == "MAGNIFIER":
            shells = ((result.get("private") or {}).get("shells") or [])
            self.bot_memory[seat] = list(shells)
        elif item_id == "BEER":
            if result.get("magazine_rebuilt"):
                self.bot_memory[seat] = []
            elif self.bot_memory.get(seat):
                self.bot_memory[seat] = self.bot_memory[seat][1:]
        # If the magazine is gone (defensive), forget stale knowledge.
        if state.magazine is None:
            self.bot_memory[seat] = []

    def _after_bot_shot(self, seat, result):
        if result.get("magazine_rebuilt"):
            self.bot_memory[seat] = []
        elif self.bot_memory.get(seat):
            self.bot_memory[seat] = self.bot_memory[seat][1:]

    def _bot_shop_choice(self, offer, player):
        """Prefer broadly useful items; fall back to the first offer."""
        if not offer:
            return None
        state = self.controller.match.state
        max_slots = int(state.settings.get("max_inventory", 8))
        if player is not None and len(player.inventory) >= max_slots:
            return None  # pass; the caller will also handle INVENTORY_FULL
        preference = ("KNIFE", "LOOP", "CIGARETTES", "PILLS",
                      "MAGNIFIER", "BEER")
        for item_id in preference:
            if item_id in offer:
                return item_id
        return offer[0]

    def _refresh(self, result):
        """Refresh the snapshot and append the bot-pending flag."""
        if result.get("ok"):
            result["state"] = self.controller.get_game_state()["state"]
            result["bots_pending"] = self.bot_turn_pending()
        return result

    @staticmethod
    def _unique_bot_name(human_name, seat):
        """Bot names look like ordinary player names and never collide
        with the human's name."""
        base = f"ربات {seat}"
        if base.strip().lower() != human_name.strip().lower():
            return base
        return f"{base} #{seat}"
