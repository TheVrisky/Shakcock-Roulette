"""Test room: one human player + engine-driven bots (development aid).

The bots are NOT a separate simplified game: they sit on the remaining
seats of an ordinary MatchManager run through the same GameController the
local hotseat mode uses. Every bot action goes through the exact engine
validation (turn order, target rules, magazine, damage, winner detection)
and every bot event lands on the same announcement board.

Bot policy is intentionally trivial (rule: simple random behaviour):
when it is a bot's turn it picks a uniformly random living target and
fires. Bots act synchronously right after the human's action resolves,
so no threads are involved and tests stay deterministic.
"""

import random

from bridge.game_controller import GameController


class TestRoomError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class TestRoom:
    """Wraps one GameController; the human is seat 1, bots fill seats 2..N."""

    __test__ = False  # not a pytest test class despite the name

    MIN_BOTS = 1
    MAX_BOTS = 7  # 1 human + 7 bots = 8 players (engine limit)
    MAX_BOT_STEPS = 200  # safety net against pathological loops

    def __init__(self, settings=None, rng=None):
        self.rng = rng if rng is not None else random.Random()
        self.controller = GameController(settings=settings, rng=self.rng)
        self.controller.mode = "test"
        self.bot_seats = set()
        self.human_seat = 1

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def start(self, player_name, bot_count):
        """Start a test match: the human plus `bot_count` bots (2..8 total)."""
        try:
            bot_count = int(bot_count)
        except (TypeError, ValueError):
            raise TestRoomError("BAD_BOT_COUNT", "تعداد ربات‌ها نامعتبر است")
        if not (self.MIN_BOTS <= bot_count <= self.MAX_BOTS):
            raise TestRoomError(
                "BAD_BOT_COUNT",
                f"تعداد ربات‌ها باید بین {self.MIN_BOTS} تا {self.MAX_BOTS} باشد",
            )
        name = str(player_name or "").strip()
        if not name:
            raise TestRoomError("EMPTY_NAME", "نام بازیکن خالی است")

        names = [name]
        for seat in range(2, bot_count + 2):
            names.append(self._unique_bot_name(name, seat))

        result = self.controller.start_local_match(names)
        if not result.get("ok"):
            return result
        self.bot_seats = set(range(2, bot_count + 2))
        self.human_seat = 1
        self._run_bots()
        result["test_room"] = {
            "human_seat": self.human_seat,
            "bot_count": bot_count,
        }
        return self._refresh(result)

    def prepare_next_match(self):
        result = self.controller.prepare_next_match()
        if result.get("ok"):
            self._run_bots()
        return self._refresh(result)

    def reset(self):
        """Leave the test room; the controller returns to an idle lobby."""
        self.bot_seats = set()
        return self.controller.reset_game()

    # ------------------------------------------------------------------
    # Human actions (bots run automatically afterwards)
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
            self._run_bots()
        return self._refresh(result)

    def force_end_turn(self):
        result = self.controller.force_end_turn()
        if result.get("ok"):
            self._run_bots()
        return self._refresh(result)

    # ------------------------------------------------------------------
    # Bot brain: simple random target + shoot, via the real engine
    # ------------------------------------------------------------------
    def _refresh(self, result):
        """The controller's snapshot predates the bot turns; replace it so
        the caller always sees the state AFTER the bots have answered."""
        if result.get("ok"):
            result["state"] = self.controller.get_game_state()["state"]
        return result

    def _run_bots(self):
        """Run bot turns until it is the human's turn or the match ends."""
        state = self.controller.match.state if self.controller.match else None
        if state is None:
            return
        for _ in range(self.MAX_BOT_STEPS):
            if state.phase.value != "PLAYING":
                return
            current = state.turns.current_seat
            if current is None or current not in self.bot_seats:
                return  # human's turn
            alive_targets = [
                p.seat for p in state.alive_players if p.seat != current
            ]
            if not alive_targets:
                return
            target = self.rng.choice(alive_targets)
            self.controller.select_target(current, target)
            result = self.controller.shoot(current)
            if not result.get("ok"):
                # engine refused (should not happen); stop to avoid spinning
                return
            # `state` is the same live object the engine mutates; re-read it
            # in case a failed action replaced nothing (defensive)
            state = self.controller.match.state

    @staticmethod
    def _unique_bot_name(human_name, seat):
        """Bot names look like ordinary player names and never collide
        with the human's name."""
        base = f"ربات {seat}"
        if base.strip().lower() != human_name.strip().lower():
            return base
        return f"{base} #{seat}"
