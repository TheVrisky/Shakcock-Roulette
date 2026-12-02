"""Stage 3 tests: game UI bridge — GameController + ShakcockApi game methods.

The frontend talks to the engine exclusively through these JSON-serializable
methods, so the tests verify the contract: safe public state (no magazine
leak), Persian announcements, error codes instead of raised exceptions, and
the full select-target / shoot / winner / next-match flow.
"""

import json
import os
import sys
from collections import deque

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from bridge.api import ShakcockApi
from bridge.game_controller import GameController
from core.ammunition import Magazine, ShellType
from core.game_state import GamePhase


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def fresh_api(settings=None):
    api = ShakcockApi()
    if settings is not None:
        api.game = GameController(settings=settings)
    return api


def set_shells(controller, shells):
    """Force the magazine contents (tests only — host-side inspection)."""
    controller.match.state.magazine._shells = deque(shells)


def event_texts(controller):
    return [e.text for e in controller.events.history]


def event_kinds(controller):
    return [e.kind for e in controller.events.history]


# ----------------------------------------------------------------------
# Start match / snapshot contract
# ----------------------------------------------------------------------
def test_lobby_snapshot_before_any_match():
    api = fresh_api()
    res = api.get_game_state()
    assert res["ok"] is True
    assert res["state"]["phase"] == "LOBBY"
    assert res["state"]["players"] == []
    assert res["state"]["magazine"] is None


def test_start_local_match_ok_and_phase_playing():
    api = fresh_api(settings={"initial_hearts": 3, "magazine_min": 8, "magazine_max": 8})
    res = api.start_local_match(["آرش", "نازنین", "کیان"])
    assert res["ok"] is True
    state = res["state"]
    assert state["phase"] == "PLAYING"
    assert len(state["players"]) == 3
    assert [p["name"] for p in state["players"]] == ["آرش", "نازنین", "کیان"]
    assert state["turn_seat"] in (1, 2, 3)
    assert api.game.match.state.phase == GamePhase.PLAYING


def test_start_match_rejects_bad_player_count():
    api = fresh_api()
    res = api.start_local_match(["فقط-یکی"])
    assert res["ok"] is False
    assert res["code"] == "BAD_PLAYER_COUNT"
    # controller stays in the lobby after the failure
    assert api.game.match is None


def test_responses_are_json_serializable():
    api = fresh_api(settings={"initial_hearts": 2, "magazine_min": 8, "magazine_max": 8})
    res = api.start_local_match(["الف", "ب"])
    assert json.dumps(res, ensure_ascii=False)
    shooter = res["state"]["turn_seat"]
    target = next(p["seat"] for p in res["state"]["players"] if p["seat"] != shooter)
    res_sel = api.select_target(shooter, target)
    assert json.dumps(res_sel, ensure_ascii=False)
    res_shoot = api.shoot(shooter)
    assert json.dumps(res_shoot, ensure_ascii=False)
    res_state = api.get_game_state()
    assert json.dumps(res_state, ensure_ascii=False)


def find_leaked_shell_values(node):
    """Recursively find any value equal to a shell type in a JSON-safe tree."""
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "status":
                continue  # player status ALIVE contains "LIVE" as substring
            found.extend(find_leaked_shell_values(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(find_leaked_shell_values(item))
    elif node in ("LIVE", "BLANK"):
        found.append(node)
    return found


def test_public_state_never_leaks_magazine_composition():
    api = fresh_api(settings={"initial_hearts": 2, "magazine_min": 8, "magazine_max": 15})
    res = api.start_local_match(["الف", "ب", "ج"])
    magazine = res["state"]["magazine"]
    assert magazine is not None
    assert set(magazine.keys()) == {"loaded", "info"}
    assert magazine["info"] == "unknown"
    assert find_leaked_shell_values(res) == []


# ----------------------------------------------------------------------
# Two-click action contract
# ----------------------------------------------------------------------
def test_shoot_without_target_is_rejected():
    api = fresh_api(settings={"initial_hearts": 2})
    api.start_local_match(["الف", "ب"])
    shooter = api.game.match.state.turns.current_seat
    res = api.shoot(shooter)
    assert res["ok"] is False
    assert res["code"] == "NO_TARGET"


def test_select_then_shoot_live_shell_damages_target():
    api = fresh_api(settings={"initial_hearts": 3})
    res = api.start_local_match(["الف", "ب"])
    state = res["state"]
    shooter = state["turn_seat"]
    target = next(p["seat"] for p in state["players"] if p["seat"] != shooter)

    sel = api.select_target(shooter, target)
    assert sel["ok"] is True
    assert sel["state"]["target_seat"] == target

    set_shells(api.game, [ShellType.LIVE])
    shot = api.shoot(shooter)
    assert shot["ok"] is True
    result = shot["result"]
    assert result["shell"] == "LIVE"
    assert result["target_seat"] == target
    assert result["target_died"] is False
    assert result["target_hearts"] == 2
    assert result["next_turn_seat"] == target  # 2 players: turn flips
    assert shot["state"]["target_seat"] is None  # cleared after firing
    assert "PLAYER_DAMAGED" in event_kinds(api.game)


def test_blank_shell_leaves_target_untouched():
    api = fresh_api(settings={"initial_hearts": 3})
    res = api.start_local_match(["الف", "ب"])
    shooter = res["state"]["turn_seat"]
    target = next(p["seat"] for p in res["state"]["players"] if p["seat"] != shooter)
    api.select_target(shooter, target)

    set_shells(api.game, [ShellType.BLANK])
    shot = api.shoot(shooter)
    assert shot["ok"] is True
    assert shot["result"]["shell"] == "BLANK"
    assert shot["result"]["target_died"] is False
    assert shot["result"]["target_hearts"] == 3
    assert "SHELL_BLANK" in event_kinds(api.game)


def test_second_click_on_same_seat_fires_reselect_changes_target():
    """UI contract: first click selects, clicking another seat re-targets."""
    api = fresh_api(settings={"initial_hearts": 3})
    res = api.start_local_match(["الف", "ب", "ج"])
    shooter = res["state"]["turn_seat"]
    others = [p["seat"] for p in res["state"]["players"] if p["seat"] != shooter]

    first, second = others[0], others[1]
    sel1 = api.select_target(shooter, first)
    assert sel1["state"]["target_seat"] == first
    sel2 = api.select_target(shooter, second)
    assert sel2["state"]["target_seat"] == second  # replaced, no error


def test_self_target_is_rejected():
    api = fresh_api(settings={"initial_hearts": 2})
    res = api.start_local_match(["الف", "ب"])
    shooter = res["state"]["turn_seat"]
    sel = api.select_target(shooter, shooter)
    assert sel["ok"] is False
    assert sel["code"] == "SELF_TARGET"


def test_wrong_player_cannot_select_or_shoot():
    api = fresh_api(settings={"initial_hearts": 2})
    res = api.start_local_match(["الف", "ب"])
    current = res["state"]["turn_seat"]
    other = next(p["seat"] for p in res["state"]["players"] if p["seat"] != current)
    sel = api.select_target(other, current)
    assert sel["ok"] is False
    assert sel["code"] == "NOT_YOUR_TURN"
    shot = api.shoot(other)
    assert shot["ok"] is False
    assert shot["code"] == "NOT_YOUR_TURN"


def test_duplicate_shoot_request_is_rejected():
    """A replayed shoot request must not consume a second shell."""
    api = fresh_api(settings={"initial_hearts": 3})
    res = api.start_local_match(["الف", "ب"])
    shooter = res["state"]["turn_seat"]
    target = next(p["seat"] for p in res["state"]["players"] if p["seat"] != shooter)
    api.select_target(shooter, target)
    set_shells(api.game, [ShellType.BLANK, ShellType.LIVE])
    first = api.shoot(shooter)
    assert first["ok"] is True
    second = api.shoot(shooter)
    assert second["ok"] is False
    # the turn already moved, so a replayed request cannot act again
    assert second["code"] == "NOT_YOUR_TURN"
    # exactly one shell was consumed by the two requests
    assert api.game.match.state.magazine.remaining() == 1


def test_dead_target_cannot_be_selected():
    """3 players: killing one ends neither match nor turn, but the dead
    seat can no longer be targeted."""
    api = fresh_api(settings={"initial_hearts": 1})
    res = api.start_local_match(["الف", "ب", "ج"])
    shooter = res["state"]["turn_seat"]
    target = next(p["seat"] for p in res["state"]["players"] if p["seat"] != shooter)
    api.select_target(shooter, target)
    set_shells(api.game, [ShellType.LIVE])
    api.shoot(shooter)  # target dies (1 heart), match continues with 2 players

    state = api.get_game_state()["state"]
    assert state["phase"] == "PLAYING"
    dead = next(p for p in state["players"] if p["status"] == "DEAD")
    current = state["turn_seat"]
    sel = api.select_target(current, dead["seat"])
    assert sel["ok"] is False
    assert sel["code"] == "TARGET_DEAD"


# ----------------------------------------------------------------------
# Match end, winner overlay data, next match
# ----------------------------------------------------------------------
def test_match_flow_to_winner_and_next_match():
    api = fresh_api(settings={"initial_hearts": 1, "magazine_min": 8, "magazine_max": 8})
    res = api.start_local_match(["الف", "ب"])
    state = res["state"]

    # kill players one by one until a winner remains
    for _ in range(8):
        state = api.get_game_state()["state"]
        if state["phase"] == "MATCH_ENDED":
            break
        shooter = state["turn_seat"]
        target = next(p["seat"] for p in state["players"]
                      if p["seat"] != shooter and p["status"] == "ALIVE")
        api.select_target(shooter, target)
        api.shoot(shooter)

    state = api.get_game_state()["state"]
    assert state["phase"] == "MATCH_ENDED"
    assert state["winner_seat"] is not None
    alive = [p for p in state["players"] if p["status"] == "ALIVE"]
    assert len(alive) == 1
    assert alive[0]["seat"] == state["winner_seat"]
    assert "MATCH_FINISHED" in event_kinds(api.game)

    nxt = api.prepare_next_match()
    assert nxt["ok"] is True
    state = nxt["state"]
    assert state["phase"] == "PLAYING"
    assert all(p["status"] == "ALIVE" for p in state["players"])
    assert all(p["hearts"] == 1 for p in state["players"])
    # event history survives across matches
    assert "MATCH_RESTARTED" in event_kinds(api.game)


def test_actions_rejected_after_match_ended():
    api = fresh_api(settings={"initial_hearts": 1})
    api.start_local_match(["الف", "ب"])
    # force the match to end: empty hearts, live shell
    state = api.get_game_state()["state"]
    shooter = state["turn_seat"]
    target = next(p["seat"] for p in state["players"] if p["seat"] != shooter)
    api.select_target(shooter, target)
    set_shells(api.game, [ShellType.LIVE])
    api.shoot(shooter)
    res = api.select_target(shooter, target)
    assert res["ok"] is False
    assert res["code"] in ("WRONG_PHASE", "NOT_YOUR_TURN", "TARGET_DEAD")


def test_force_end_turn_moves_turn_and_is_persian():
    api = fresh_api(settings={"initial_hearts": 2})
    res = api.start_local_match(["الف", "ب"])
    current = res["state"]["turn_seat"]
    out = api.force_end_turn()
    assert out["ok"] is True
    assert out["result"]["next_turn_seat"] != current
    kinds = event_kinds(api.game)
    assert "TURN_CHANGED" in kinds
    assert any("زمان نوبت" in t for t in event_texts(api.game))


def test_reset_game_returns_to_lobby_keeps_events():
    api = fresh_api(settings={"initial_hearts": 2})
    api.start_local_match(["الف", "ب"])
    res = api.reset_game()
    assert res["ok"] is True
    assert res["state"]["phase"] == "LOBBY"
    assert api.game.match is None
    # history is preserved for the announcement board
    assert "MATCH_STARTED" in event_kinds(api.game)


# ----------------------------------------------------------------------
# Announcements (Persian event history for the board)
# ----------------------------------------------------------------------
def test_announcements_are_persian_and_recent_is_limited():
    api = fresh_api(settings={"initial_hearts": 2})
    api.start_local_match(["الف", "ب"])
    state = api.get_game_state()["state"]
    shooter = state["turn_seat"]
    target = next(p["seat"] for p in state["players"] if p["seat"] != shooter)
    api.select_target(shooter, target)
    api.shoot(shooter)

    events = api.get_game_state()["state"]["events"]
    assert 0 < len(events) <= GameController.ANNOUNCE_COUNT
    persian = any("\u0600" <= ch <= "\u06FF" for e in events for ch in e["text"])
    assert persian, "announcement texts must be Persian"
    assert any(e["kind"] == "TARGET_SELECTED" for e in events)
    assert any(e["kind"] == "SHOT_FIRED" for e in events)


def test_full_flow_snapshot_stays_serializable_and_safe():
    """Smoke: 3-player match driven purely through the bridge API."""
    api = fresh_api(settings={"initial_hearts": 5, "magazine_min": 8, "magazine_max": 15})
    api.start_local_match(["آرش", "نازنین", "کیان"])
    for _ in range(60):
        state = api.get_game_state()["state"]
        assert json.dumps(state, ensure_ascii=False)
        assert find_leaked_shell_values(state) == []
        if state["phase"] == "MATCH_ENDED":
            break
        shooter = state["turn_seat"]
        target = next(p["seat"] for p in state["players"]
                      if p["seat"] != shooter and p["status"] == "ALIVE")
        api.select_target(shooter, target)
        api.shoot(shooter)
    else:
        pytest.fail("match did not end within 60 shots")
    state = api.get_game_state()["state"]
    assert state["phase"] == "MATCH_ENDED"
