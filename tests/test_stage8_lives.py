"""Stage 8 tests: extra lives and the revive flow.

With ``starting_lives == 0`` the engine must behave exactly like stage 7;
the revive path is opt-in and only engages while a player still has lives.
"""

import json
import os
import random
import sys
import time
from collections import deque

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from bridge.tst_room import TestRoom
from core.ammunition import ShellType
from core.game_state import GamePhase
from core.match_manager import MatchManager
from core.player import Player, PlayerStatus
from network.client import GameClient
from network.server import GameServer


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def make_manager(seed=0, **settings):
    settings.setdefault("starting_items", 0)
    return MatchManager(settings=settings, rng=random.Random(seed))


def other_seat(mm, seat):
    return next(s for s in sorted(mm.state.players) if s != seat)


def force_live_shell(mm, count=1):
    mm.state.magazine._shells = deque([ShellType.LIVE] * count)


def lethal_shot(mm, shooter_seat, target_seat):
    """Drop the target to 1 heart, force a live shell and fire."""
    mm.state.get_player(target_seat).hearts = 1
    force_live_shell(mm)
    mm.select_target(shooter_seat, target_seat)
    return mm.shoot(shooter_seat)


# ----------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------
def test_default_settings_include_lives_and_revive_hearts():
    assert config.DEFAULT_SETTINGS["starting_lives"] == 0
    assert config.DEFAULT_SETTINGS["revive_hearts"] == 2


def test_validate_settings_accepts_and_rejects_life_values():
    clean, errors = config.validate_settings(
        {"starting_lives": 3, "revive_hearts": 4})
    assert errors == []
    assert clean["starting_lives"] == 3
    assert clean["revive_hearts"] == 4

    clean, errors = config.validate_settings(
        {"starting_lives": 0, "revive_hearts": 1})
    assert errors == []
    assert clean["starting_lives"] == 0
    assert clean["revive_hearts"] == 1

    _, errors = config.validate_settings({"starting_lives": -1})
    assert errors
    _, errors = config.validate_settings({"starting_lives": 6})
    assert errors
    _, errors = config.validate_settings({"revive_hearts": 0})
    assert errors
    _, errors = config.validate_settings({"revive_hearts": 21})
    assert errors

    # Invalid values fall back to the defaults in the clean dict.
    clean, errors = config.validate_settings({"starting_lives": 99})
    assert errors
    assert clean["starting_lives"] == config.DEFAULT_SETTINGS["starting_lives"]


# ----------------------------------------------------------------------
# Player model
# ----------------------------------------------------------------------
def test_player_holds_lives_and_revives_used():
    player = Player("a", 1, 5, lives=2)
    assert player.lives == 2
    assert player.revives_used == 0
    assert Player("b", 2, 5, lives=-3).lives == 0


def test_player_revive_consumes_one_life_and_clamps_hearts():
    player = Player("a", 1, 5, lives=2)
    player.take_damage(5)
    assert player.status == PlayerStatus.DEAD
    player.sawed_off = True
    player.loop_active = True

    assert player.revive(99) is True
    assert player.lives == 1
    assert player.revives_used == 1
    assert player.status == PlayerStatus.ALIVE
    assert player.hearts == player.max_hearts  # clamped
    assert player.sawed_off is False
    assert player.loop_active is False

    # No lives left: revive refuses and state is unchanged.
    player.lives = 0
    player.take_damage(5)
    assert player.revive(2) is False
    assert player.status == PlayerStatus.DEAD
    assert player.revives_used == 1


def test_player_reset_restores_lives_and_keeps_inventory():
    player = Player("a", 1, 5, inventory=["BEER"], lives=2)
    player.take_damage(5)
    player.revive(2)
    player.reset(5, lives=1)
    assert player.lives == 1
    assert player.revives_used == 0
    assert player.inventory == ["BEER"]


# ----------------------------------------------------------------------
# Match flow: starting_lives = 0 (stage 7 regression)
# ----------------------------------------------------------------------
def test_zero_lives_keeps_stage7_lethal_shot_behaviour():
    mm = make_manager(starting_lives=0)
    mm.start_match(["a", "b"])
    shooter = mm.state.turns.current_seat
    target = other_seat(mm, shooter)

    result = lethal_shot(mm, shooter, target)
    assert result["target_died"] is True
    assert result["target_revived"] is False
    assert result["target_hearts"] is None
    assert mm.state.phase == GamePhase.MATCH_ENDED


# ----------------------------------------------------------------------
# Match flow: revive on a lethal shot
# ----------------------------------------------------------------------
def test_lethal_shot_revives_with_configured_hearts():
    mm = make_manager(starting_lives=1, revive_hearts=3)
    mm.start_match(["a", "b"])
    shooter = mm.state.turns.current_seat
    target = other_seat(mm, shooter)
    victim = mm.state.get_player(target)

    result = lethal_shot(mm, shooter, target)
    assert result["shell"] == "LIVE"
    assert result["target_died"] is False
    assert result["target_revived"] is True
    assert result["target_hearts"] == 3
    assert result["revives_left"] == 0
    assert victim.is_alive is True
    assert victim.revives_used == 1
    assert mm.state.phase == GamePhase.PLAYING
    assert mm.state.turns.current_seat == target  # play continues

    kinds = [e.kind for e in mm.events.history]
    assert "PLAYER_REVIVED" in kinds
    assert "PLAYER_DIED" not in kinds


def test_second_lethal_shot_removes_a_player_without_lives_left():
    mm = make_manager(starting_lives=1)
    mm.start_match(["a", "b"])
    shooter = mm.state.turns.current_seat
    target = other_seat(mm, shooter)

    first = lethal_shot(mm, shooter, target)
    assert first["target_revived"] is True
    # The revived player now holds the turn.
    assert mm.state.turns.current_seat == target
    assert mm.state.get_player(target).lives == 0

    # Bring the turn back to the original shooter and hit the same player
    # again; with no lives left this death is final.
    mm.state.turns._current = shooter
    second = lethal_shot(mm, shooter, target)
    assert second["target_died"] is True
    assert second["target_revived"] is False
    assert mm.state.phase == GamePhase.MATCH_ENDED
    assert mm.state.winner_seat == shooter


def test_knife_damage_can_trigger_revive():
    mm = make_manager(starting_lives=1, revive_hearts=2)
    mm.start_match(["a", "b"])
    shooter = mm.state.turns.current_seat
    target = other_seat(mm, shooter)
    victim = mm.state.get_player(target)
    victim.hearts = 2
    mm.state.get_player(shooter).sawed_off = True

    result = lethal_shot(mm, shooter, target)
    assert result["damage"] == 2
    assert result["target_revived"] is True
    assert victim.hearts == 2
    assert victim.lives == 0


def test_revive_clears_lingering_knife_and_loop_effects():
    mm = make_manager(starting_lives=1)
    mm.start_match(["a", "b"])
    shooter = mm.state.turns.current_seat
    target = other_seat(mm, shooter)
    victim = mm.state.get_player(target)
    victim.sawed_off = True
    victim.loop_active = True

    result = lethal_shot(mm, shooter, target)
    assert result["target_revived"] is True
    assert victim.sawed_off is False
    assert victim.loop_active is False


# ----------------------------------------------------------------------
# Pills interaction
# ----------------------------------------------------------------------
def test_lethal_pills_revive_and_pass_the_turn(monkeypatch):
    mm = make_manager(starting_lives=1, revive_hearts=2)
    mm.start_match(["a", "b"])
    seat = mm.state.turns.current_seat
    player = mm.state.get_player(seat)
    player.add_item("PILLS")
    player.hearts = 1
    monkeypatch.setattr(mm.rng, "random", lambda: 0.99)

    result = mm.use_item(seat, "PILLS")
    assert result["outcome"] == "DAMAGE"
    assert result["died"] is False
    assert result["revived"] is True
    assert result["hearts"] == 2
    assert result["revives_left"] == 0
    assert player.is_alive is True
    assert result["next_turn_seat"] == other_seat(mm, seat)


def test_lethal_pills_without_lives_still_remove_the_player(monkeypatch):
    mm = make_manager(starting_lives=0)
    mm.start_match(["a", "b"])
    seat = mm.state.turns.current_seat
    player = mm.state.get_player(seat)
    player.add_item("PILLS")
    player.hearts = 1
    monkeypatch.setattr(mm.rng, "random", lambda: 0.99)

    result = mm.use_item(seat, "PILLS")
    assert result["died"] is True
    assert result["revived"] is False
    assert result["hearts"] is None
    assert result["match_ended"] is True


# ----------------------------------------------------------------------
# Match start / restart / public state
# ----------------------------------------------------------------------
def test_start_match_gives_every_player_the_configured_lives():
    mm = make_manager(starting_lives=2)
    mm.start_match(["a", "b", "c"])
    assert all(p.lives == 2 for p in mm.state.players.values())
    assert all(p.revives_used == 0 for p in mm.state.players.values())


def test_prepare_next_match_resets_lives_and_keeps_inventory():
    mm = make_manager(starting_lives=1)
    mm.start_match(["a", "b"])
    shooter = mm.state.turns.current_seat
    target = other_seat(mm, shooter)
    mm.state.get_player(shooter).add_item("BEER")
    lethal_shot(mm, shooter, target)
    assert mm.state.get_player(target).lives == 0

    # Finish the match by hitting the same (now life-less) player again.
    mm.state.turns._current = shooter
    lethal_shot(mm, shooter, target)
    assert mm.state.phase == GamePhase.MATCH_ENDED

    mm.prepare_next_match()
    for player in mm.state.players.values():
        assert player.lives == 1
        assert player.revives_used == 0
        assert player.is_alive is True
    assert mm.state.get_player(shooter).has_item("BEER")


def test_public_state_exposes_lives_and_revives_used_without_shell_leak():
    mm = make_manager(starting_lives=2, revive_hearts=3)
    mm.start_match(["a", "b"])
    public = mm.state.to_public_state([])
    for player in public["players"]:
        assert player["lives"] == 2
        assert player["revives_used"] == 0

    shooter = mm.state.turns.current_seat
    target = other_seat(mm, shooter)
    lethal_shot(mm, shooter, target)
    public = mm.state.to_public_state([])
    revived = next(p for p in public["players"] if p["seat"] == target)
    assert revived["status"] == "ALIVE"
    assert revived["hearts"] == 3
    assert revived["lives"] == 1
    assert revived["revives_used"] == 1

    serialized = json.dumps(public)
    assert '"LIVE"' not in serialized
    assert '"BLANK"' not in serialized


def test_revived_player_can_use_items_and_shoot_again():
    mm = make_manager(starting_lives=2, revive_hearts=2)
    mm.start_match(["a", "b"])
    shooter = mm.state.turns.current_seat
    target = other_seat(mm, shooter)
    lethal_shot(mm, shooter, target)

    revived = mm.state.get_player(target)
    assert mm.state.turns.current_seat == target
    revived.add_item("CIGARETTES")
    revived.hearts = 1
    healed = mm.use_item(target, "CIGARETTES")
    assert healed["effect"] == "CIGARETTES"
    assert healed["healed"] == 1

    result = lethal_shot(mm, target, shooter)
    assert result["shell"] == "LIVE"


# ----------------------------------------------------------------------
# Network: revive is public, magnifier stays private
# ----------------------------------------------------------------------
def make_network_pair(settings=None):
    settings = dict(settings or {})
    settings.setdefault("initial_hearts", 5)
    settings.setdefault("starting_items", 0)
    settings.setdefault("starting_lives", 1)
    settings.setdefault("revive_hearts", 3)
    server = GameServer(host_name="میزبان", host="127.0.0.1", port=0,
                        settings=settings)
    server.start()
    client = GameClient(name="مهمان")
    client.connect("127.0.0.1", server.port, timeout=3.0)
    return server, client


def wait_for(predicate, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_network_revive_is_visible_in_public_state():
    server, client = make_network_pair()
    try:
        server.start_match()
        current = server.current_state()["turn_seat"]
        target = 2 if current == 1 else 1
        game = server._ctrl.match.state
        game.get_player(target).hearts = 1
        game.magazine._shells = deque([ShellType.LIVE])

        if current == 1:
            server.host_select_target(target)
            result = server.host_shoot()
        else:
            client.select_target(target)
            result = client.shoot()
        assert result["ok"] is True

        def revived_state(state):
            players = {p["seat"]: p for p in state["players"]}
            return (players[target]["status"] == "ALIVE"
                    and players[target]["hearts"] == 3
                    and players[target]["lives"] == 0
                    and players[target]["revives_used"] == 1)

        assert revived_state(server.current_state())
        assert wait_for(lambda: client.latest_state
                        and revived_state(client.latest_state))
        assert '"LIVE"' not in json.dumps(server.current_state())
        assert '"BLANK"' not in json.dumps(server.current_state())
    finally:
        client.close()
        server.stop()


# ----------------------------------------------------------------------
# Test room: a revived bot keeps play moving
# ----------------------------------------------------------------------
def test_test_room_bot_revives_and_bot_step_does_not_lock():
    room = TestRoom(settings={"starting_items": 0, "starting_lives": 1,
                              "revive_hearts": 2})
    room.start("human", 1)
    state = room.controller.match.state
    state.turns._current = 1  # human shoots first
    bot = state.get_player(2)
    bot.hearts = 1
    state.magazine._shells = deque([ShellType.LIVE])

    room.select_target(2)
    shot = room.shoot()
    assert shot["ok"] is True
    assert bot.is_alive is True
    assert bot.lives == 0
    assert bot.revives_used == 1
    assert room.bot_turn_pending() is True

    step = room.bot_step()
    assert step["ok"] is True
    assert step["acted"] is True
    assert step["action"] == "shot"


# ----------------------------------------------------------------------
# Frontend wiring (static)
# ----------------------------------------------------------------------
def test_frontend_has_lives_settings_and_seat_badge():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    frontend = os.path.join(root, "frontend")

    html = open(os.path.join(frontend, "index.html"),
                encoding="utf-8").read()
    assert 'id="set-starting-lives"' in html
    assert 'name="starting_lives"' in html
    assert 'id="set-revive-hearts"' in html
    assert 'name="revive_hearts"' in html

    app_js = open(os.path.join(frontend, "js", "app.js"),
                  encoding="utf-8").read()
    assert "starting_lives" in app_js
    assert "revive_hearts" in app_js

    game_js = open(os.path.join(frontend, "js", "game.js"),
                   encoding="utf-8").read()
    assert 'PLAYER_REVIVED: "ev-good"' in game_js
    assert "seat-lives" in game_js
    assert "window.Game = Game" in game_js

    items_js = open(os.path.join(frontend, "js", "items.js"),
                    encoding="utf-8").read()
    assert "window.Items = Items" in items_js

    css = open(os.path.join(frontend, "css", "game.css"),
               encoding="utf-8").read()
    assert ".seat-lives" in css
