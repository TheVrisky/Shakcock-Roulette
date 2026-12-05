"""Match manager: host-authoritative match flow and validation.

All important actions (target selection, shooting, item use, damage,
death, winner detection) are validated here. The frontend only renders
state; clients cannot mutate anything directly.
"""

import random

import config
from core import items as item_catalog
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
        self.rng = rng if rng is not None else random.Random()
        # Items/shop get their own stream so adding them never shifts the
        # match RNG (starter, magazine composition, turn order). The stream
        # is copied from the supplied RNG so seeded games stay reproducible.
        self.item_rng = random.Random()
        try:
            self.item_rng.setstate(self.rng.getstate())
        except (AttributeError, TypeError):  # custom/stub RNG
            pass
        self.events = events if events is not None else EventManager()
        self.state = GameState(clean)

    # ------------------------------------------------------------------
    # Match lifecycle
    # ------------------------------------------------------------------
    def start_match(self, names, avatars=None):
        """Start a brand-new match with the given player names (2..8).

        ``avatars`` is an optional ``{name: avatar_id}`` mapping. It is
        cosmetic only and never affects validation or the hidden magazine.
        """
        names = [str(n).strip() for n in names if str(n).strip()]
        if not (2 <= len(names) <= config.MAX_PLAYERS_MAX):
            raise MatchError(
                "BAD_PLAYER_COUNT",
                f"match needs between {config.MAX_PLAYERS_MIN} and {config.MAX_PLAYERS_MAX} players",
            )
        if self.state.phase == GamePhase.PLAYING:
            raise MatchError("MATCH_RUNNING", "a match is already running")

        s = self.state.settings
        avatar_map = avatars if isinstance(avatars, dict) else {}
        self.state.players = {
            seat: Player(name, seat, s["initial_hearts"],
                         lives=s.get("starting_lives", 0),
                         avatar=avatar_map.get(name))
            for seat, name in enumerate(names, start=1)
        }
        # Stage 7: every player starts with a few random items so the item
        # system is usable from the very first hand. Inventory is kept
        # across matches (see Player.reset).
        for player in self.state.players.values():
            for _ in range(int(s.get("starting_items", 0))):
                player.add_item(self._random_item(),
                                max_slots=s.get("max_inventory"))
        self._begin_round()
        self.events.log(
            "MATCH_STARTED",
            f"مسابقه با {len(names)} بازیکن آغاز شد. شروع‌کننده: {self._player(self.state.starter_seat).name}",
        )
        self.events.log("TURN_CHANGED", f"نوبت {self._player(self.state.starter_seat).name} است.")
        return self.state

    def prepare_next_match(self):
        """Auto-restart flow: same players, everything reset, new starter
        that avoids the previous starter. Event history is preserved.

        When the between-hand shop is open, this finishes the shop first
        (so the existing bridge method keeps working as a quick restart).
        """
        if self.state.phase == GamePhase.SHOP:
            return self.finish_shop()
        if self.state.phase != GamePhase.MATCH_ENDED:
            raise MatchError("MATCH_NOT_ENDED", "previous match has not finished")
        return self._restart_after_match()

    def _restart_after_match(self):
        """Reset hearts/effects, keep inventories, start a fresh round."""
        s = self.state.settings
        for player in self.state.players.values():
            player.reset(  # inventory is kept
                s["initial_hearts"], lives=s.get("starting_lives", 0))
        self._begin_round()
        self.events.log(
            "MATCH_RESTARTED",
            f"مسابقه جدید آغاز شد. شروع‌کننده: {self._player(self.state.starter_seat).name}",
        )
        self.events.log("TURN_CHANGED", f"نوبت {self._player(self.state.starter_seat).name} است.")
        return self.state

    def _begin_round(self):
        s = self.state.settings
        for player in self.state.players.values():
            player.clear_effects()
        seats = sorted(self.state.players.keys())
        self.state.magazine = Magazine(s["magazine_min"], s["magazine_max"], rng=self.rng)
        self.state.turns = TurnManager(
            seats, rng=self.rng, exclude_starter=self.state.starter_seat,
        )
        self.state.starter_seat = self.state.turns.starter
        self.state.current_target_seat = None
        self.state.winner_seat = None
        self.state.shop = None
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

        Consumes one shell; live shells remove one heart (two when the
        barrel was sawed off with the knife). The turn normally moves to
        the next alive player afterwards; an active loop keeps it on the
        shooter. An emptied magazine is rebuilt automatically.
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
        shooter.shots_fired += 1

        damage = 2 if shooter.sawed_off else 1
        sawed_off = shooter.sawed_off
        shooter.sawed_off = False  # the knife effect is spent on this shot

        self.events.log("SHOT_FIRED", f"{shooter.name} به {target.name} شلیک کرد.")
        if shell == ShellType.BLANK:
            self.events.log("SHELL_BLANK", "فشنگ مشقی بود.")
            result_shell = "BLANK"
            died = False
            revived = False
        else:
            self.events.log("SHELL_LIVE", "فشنگ واقعی بود!")
            target.take_damage(damage)
            result_shell = "LIVE"
            shooter.live_hits += 1
            shooter.damage_dealt += damage
            target.damage_taken += damage
            died, revived = self._resolve_zero_hearts(target)
            if died:
                shooter.kills += 1
                if sawed_off:
                    shooter.knife_kills += 1
                self.events.log("PLAYER_DIED", f"{target.name} حذف شد.")
            elif not revived:
                self.events.log(
                    "PLAYER_DAMAGED",
                    f"{target.name} {damage} قلب از دست داد. اکنون {target.hearts} قلب دارد.",
                )
            # a revive already logged PLAYER_REVIVED in the helper

        next_seat = self._after_shot(target_seat if died else None, shooter.seat)
        result = {
            "shell": result_shell,
            "shooter_seat": shooter.seat,
            "target_seat": target_seat,
            "target_hearts": None if died else target.hearts,
            "target_died": died,
            "target_revived": revived,
            "revives_left": target.lives,
            "damage": damage,
            "sawed_off": sawed_off,
            "magazine_rebuilt": magazine_rebuilt,
            "next_turn_seat": next_seat,
            "winner_seat": self.state.winner_seat,
            "match_ended": self.state.phase == GamePhase.MATCH_ENDED,
        }
        return result

    # ------------------------------------------------------------------
    # Items (stage 7)
    # ------------------------------------------------------------------
    def use_item(self, seat, item_id):
        """Consume one inventory item for the current player.

        Using an item never passes the turn by itself. All effects are
        validated and announced here; the returned dict may carry a
        ``private`` payload (magnifier) that must be sent only to the
        acting player, never broadcast.
        """
        self._assert_playing()
        player = self._assert_current(seat)
        item_id = item_catalog.normalize(item_id)
        if item_id is None:
            raise MatchError("UNKNOWN_ITEM", "unknown item")
        if not player.has_item(item_id):
            raise MatchError("ITEM_NOT_OWNED", "this item is not in the inventory")

        # Reject no-op uses without consuming the item.
        if item_id == "CIGARETTES" and player.hearts >= player.max_hearts:
            raise MatchError("FULL_HEALTH", "hearts are already full")
        if item_id == "KNIFE" and player.sawed_off:
            raise MatchError("ALREADY_SAWED", "the barrel is already sawed off")
        if item_id == "LOOP" and player.loop_active:
            raise MatchError("LOOP_ACTIVE", "a loop is already active")
        if item_id == "BEER" and self.state.magazine is None:
            raise MatchError("NO_MAGAZINE", "there is no magazine")

        player.remove_item(item_id)
        player.items_used += 1
        item_name = item_catalog.name(item_id)

        if item_id == "MAGNIFIER":
            shells = self.state.magazine.peek_many(2)
            self.events.log(
                "MAGNIFIER_USED",
                f"{player.name} از ذره‌بین استفاده کرد و دو پوکه بعدی را دید.",
            )
            return {
                "item": item_id,
                "item_name": item_name,
                "effect": "MAGNIFIER",
                "revealed": len(shells),
                # private to the acting player only
                "private": {"shells": [s.value for s in shells]},
                "next_turn_seat": player.seat,
            }

        if item_id == "BEER":
            shell = self.state.magazine.take()
            if shell is None:
                self.state.magazine.ensure_loaded()
                shell = self.state.magazine.take()
            rebuilt = self.state.magazine.ensure_loaded()
            label = "واقعی" if shell == ShellType.LIVE else "مشقی"
            self.events.log(
                "BEER_USED",
                f"{player.name} با بیر یک فشنگ {label} را بیرون انداخت.",
            )
            return {
                "item": item_id,
                "item_name": item_name,
                "effect": "BEER",
                "ejected": shell.value if shell else None,
                "magazine_rebuilt": rebuilt,
                "next_turn_seat": player.seat,
            }

        if item_id == "CIGARETTES":
            healed = player.heal(1)
            self.events.log(
                "CIGARETTES_USED",
                f"{player.name} یک سیگار کشید و {healed} قلب بازگرداند.",
            )
            return {
                "item": item_id,
                "item_name": item_name,
                "effect": "CIGARETTES",
                "healed": healed,
                "hearts": player.hearts,
                "next_turn_seat": player.seat,
            }

        if item_id == "KNIFE":
            player.sawed_off = True
            self.events.log(
                "KNIFE_USED",
                f"{player.name} لوله را بُرید؛ شلیک بعدی ۲ آسیب می‌زند.",
            )
            return {
                "item": item_id,
                "item_name": item_name,
                "effect": "KNIFE",
                "sawed_off": True,
                "next_turn_seat": player.seat,
            }

        if item_id == "LOOP":
            player.loop_active = True
            self.events.log(
                "LOOP_USED",
                f"{player.name} از لوپ استفاده کرد؛ نوبت بعد از شلیک نزد او می‌ماند.",
            )
            return {
                "item": item_id,
                "item_name": item_name,
                "effect": "LOOP",
                "loop_active": True,
                "next_turn_seat": player.seat,
            }

        # PILLS: 50% heal 2, 50% lose 1 (can kill).
        outcome = "HEAL" if self.rng.random() < 0.5 else "DAMAGE"
        if outcome == "HEAL":
            healed = player.heal(2)
            self.events.log(
                "PILLS_USED",
                f"{player.name} قرص خورد و {healed} قلب بازگرداند.",
            )
            return {
                "item": item_id,
                "item_name": item_name,
                "effect": "PILLS",
                "outcome": "HEAL",
                "healed": healed,
                "hearts": player.hearts,
                "damage": 0,
                "died": False,
                "revived": False,
                "revives_left": player.lives,
                "next_turn_seat": player.seat,
                "winner_seat": self.state.winner_seat,
                "match_ended": False,
            }

        player.take_damage(1)
        player.damage_taken += 1
        died, revived = self._resolve_zero_hearts(player)
        if died:
            self.events.log("PLAYER_DIED", f"{player.name} حذف شد.")
            next_seat = self._handle_current_death(player.seat)
        elif revived:
            # A revive after a self-inflicted pill still passes the turn, so
            # the revived player does not move twice in a row.
            self.state.current_target_seat = None
            next_seat = self.state.turns.advance(
                lambda s: self._player(s).is_alive)
            if next_seat is None:
                self._declare_winner()
            else:
                self.events.log(
                    "TURN_CHANGED",
                    f"نوبت {self._player(next_seat).name} است.",
                )
        else:
            self.events.log(
                "PILLS_USED",
                f"{player.name} قرص خورد و یک قلب از دست داد. اکنون {player.hearts} قلب دارد.",
            )
            next_seat = player.seat
        return {
            "item": item_id,
            "item_name": item_name,
            "effect": "PILLS",
            "outcome": "DAMAGE",
            "healed": 0,
            "hearts": None if died else player.hearts,
            "damage": 1,
            "died": died,
            "revived": revived,
            "revives_left": player.lives,
            "next_turn_seat": next_seat,
            "winner_seat": self.state.winner_seat,
            "match_ended": self.state.phase == GamePhase.MATCH_ENDED,
        }

    # ------------------------------------------------------------------
    # Between-hand shop (stage 7)
    # ------------------------------------------------------------------
    def open_shop(self):
        """Open the between-hand item shop after a finished match."""
        if self.state.phase != GamePhase.MATCH_ENDED:
            raise MatchError("MATCH_NOT_ENDED", "previous match has not finished")
        s = self.state.settings
        count = max(1, min(int(s.get("shop_choices", 3)),
                           len(item_catalog.ITEM_IDS)))
        offers = {}
        for seat in self.state.seat_order():
            offers[seat] = {
                "offer": self.item_rng.sample(list(item_catalog.ITEM_IDS), count),
                "picked": None,
            }
        self.state.shop = offers
        self.state.phase = GamePhase.SHOP
        self.events.log(
            "SHOP_OPENED",
            "فروشگاه بین دست‌ها باز شد. هر بازیکن یک آیتم انتخاب می‌کند.",
        )
        return self.state

    def shop_pick(self, seat, item_id):
        """Pick one offered item (or pass with item_id=None)."""
        if self.state.phase != GamePhase.SHOP or not self.state.shop:
            raise MatchError("NO_SHOP", "the shop is not open")
        seat = int(seat)
        player = self._player(seat)
        entry = self.state.shop.get(seat)
        if player is None or entry is None:
            raise MatchError("UNKNOWN_PLAYER", "no player at this seat")
        if entry.get("picked") is not None:
            raise MatchError("ALREADY_PICKED", "this player already picked")

        if item_id is None or item_id == "__SKIP__":
            entry["picked"] = "__SKIP__"
            self.events.log(
                "SHOP_SKIPPED",
                f"{player.name} آیتمی از فروشگاه انتخاب نکرد.",
            )
            return self.state

        item_id = item_catalog.normalize(item_id)
        if item_id is None:
            raise MatchError("UNKNOWN_ITEM", "unknown item")
        if item_id not in entry.get("offer", []):
            raise MatchError("ITEM_NOT_OFFERED", "this item is not on offer")
        max_slots = int(self.state.settings.get("max_inventory", 8))
        if len(player.inventory) >= max_slots:
            raise MatchError("INVENTORY_FULL", "inventory is full")
        player.add_item(item_id, max_slots=max_slots)
        entry["picked"] = item_id
        self.events.log(
            "SHOP_PICKED",
            f"{player.name} آیتم «{item_catalog.name(item_id)}» را انتخاب کرد.",
        )
        return self.state

    def finish_shop(self):
        """Close the shop and start the next match."""
        if self.state.phase != GamePhase.SHOP:
            raise MatchError("NO_SHOP", "the shop is not open")
        missing = [seat for seat, entry in (self.state.shop or {}).items()
                   if entry.get("picked") is None]
        if missing:
            names = "، ".join(self._player(seat).name for seat in sorted(missing)
                              if self._player(seat) is not None)
            raise MatchError(
                "SHOP_INCOMPLETE",
                f"waiting for shop picks: {names}",
            )
        return self._restart_after_match()

    # ------------------------------------------------------------------
    # Timeout path
    # ------------------------------------------------------------------
    def force_end_turn(self):
        """Timeout path: current player loses the turn (and pending effects)."""
        self._assert_playing()
        current = self._player(self.state.turns.current_seat)
        current.clear_effects()
        # A pending target belongs to the player whose turn just expired;
        # never let the next player inherit it (a single click must not fire).
        self.state.current_target_seat = None
        next_seat = self.state.turns.advance(lambda s: self._player(s).is_alive)
        if next_seat is None:
            self._declare_winner()
            return None
        self.events.log("TURN_CHANGED", f"زمان نوبت {current.name} تمام شد. نوبت {self._player(next_seat).name} است.")
        return next_seat

    # ------------------------------------------------------------------
    # Reconnect timeout / permanent removal (stage 10)
    # ------------------------------------------------------------------
    def remove_player(self, seat, reason="disconnected"):
        """Drop a player from the running game for good.

        Unlike a death, the seat is removed from the turn cycle and from
        ``state.players`` so it cannot reappear in the next hand. In the
        shop phase the player's pick is auto-skipped first, so
        ``finish_shop`` never waits for someone who is gone.
        """
        seat = int(seat)
        player = self.state.get_player(seat)
        if player is None:
            return self.state
        phase = self.state.phase
        if phase == GamePhase.LOBBY:
            return self.state

        if self.state.current_target_seat == seat:
            self.state.current_target_seat = None
        player.clear_effects()

        if phase == GamePhase.SHOP:
            if self.state.shop:
                self.state.shop.pop(seat, None)
            self.state.players.pop(seat, None)
            self.events.log(
                "PLAYER_DISCONNECTED",
                f"{player.name} به دلیل قطع ارتباط از بازی خارج شد.",
            )
            return self.state

        if phase == GamePhase.MATCH_ENDED:
            if self.state.shop:
                self.state.shop.pop(seat, None)
            self.state.players.pop(seat, None)
            self.events.log(
                "PLAYER_DISCONNECTED",
                f"{player.name} به دلیل قطع ارتباط از بازی خارج شد.",
            )
            return self.state

        # PLAYING: remove the seat from the real turn cycle.
        next_seat = None
        if self.state.turns is not None:
            next_seat = self.state.turns.drop_seat(
                seat,
                lambda s: (self.state.get_player(s) is not None
                           and self.state.get_player(s).is_alive),
            )
        self.state.players.pop(seat, None)
        self.events.log(
            "PLAYER_DISCONNECTED",
            f"{player.name} به دلیل قطع ارتباط از بازی خارج شد.",
        )
        if len(self.state.alive_players) <= 1:
            self._declare_winner()
        elif next_seat is not None:
            self.events.log(
                "TURN_CHANGED",
                f"نوبت {self._player(next_seat).name} است.",
            )
        return self.state

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _resolve_zero_hearts(self, player):
        """After damage, either revive the player or mark the death.

        Returns ``(died, revived)``. ``take_damage`` has already set the
        status to DEAD at zero hearts (and cleared effects); a successful
        revive puts the player back ALIVE with a fresh heart count and no
        lingering knife/loop effects.
        """
        if player.is_alive:
            return False, False
        if player.lives > 0:
            hearts = int(self.state.settings.get("revive_hearts", 2))
            player.revive(hearts)
            self.events.log(
                "PLAYER_REVIVED",
                f"{player.name} با {player.hearts} قلب به بازی بازگشت. "
                f"({player.lives} جان باقی مانده)",
            )
            return False, True
        return True, False

    def _after_shot(self, dead_seat, shooter_seat=None):
        """Advance the turn, handle deaths, loop and winner detection."""
        if dead_seat is not None:
            self.state.turns.remove_seat(dead_seat, lambda s: self._player(s).is_alive)
        alive = self.state.alive_players
        if len(alive) <= 1:
            self._declare_winner()
            return None

        shooter = self._player(shooter_seat) if shooter_seat is not None else None
        if shooter is not None and shooter.is_alive and shooter.loop_active:
            shooter.loop_active = False
            self.events.log(
                "TURN_CHANGED",
                f"نوبت {shooter.name} به دلیل لوپ ادامه دارد.",
            )
            return shooter.seat

        next_seat = self.state.turns.advance(lambda s: self._player(s).is_alive)
        if next_seat is None:
            self._declare_winner()
            return None
        self.events.log("TURN_CHANGED", f"نوبت {self._player(next_seat).name} است.")
        return next_seat

    def _handle_current_death(self, seat):
        """Handle an item (pills) killing the current player."""
        self.state.current_target_seat = None
        alive = self.state.alive_players
        if len(alive) <= 1:
            self._declare_winner()
            return None
        next_seat = self.state.turns.remove_seat(
            seat, lambda s: self._player(s).is_alive)
        if next_seat is None:
            self._declare_winner()
            return None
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

    def _random_item(self):
        return self.item_rng.choice(item_catalog.ITEM_IDS)
