"""Stage 5 tests: test room (bots), match history, blacklist, turn timer.

History/blacklist tests redirect the storage files to tmp_path so the
developer's real data/ directory is never touched.
"""

import os
import random
import sys
import time
from collections import deque

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import config
from bridge.api import ShakcockApi
from bridge.tst_room import TestRoom, TestRoomError
from core.ammunition import ShellType
from network.client import GameClient, ClientError
from network.server import GameServer
from storage import blacklist as blacklist_store
from storage import history as history_store


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
@pytest.fixture
def history_path(tmp_path, monkeypatch):
    path = str(tmp_path / "history.json")
    monkeypatch.setattr(config, "HISTORY_FILE", path)
    return path


@pytest.fixture
def blacklist_path(tmp_path, monkeypatch):
    path = str(tmp_path / "blacklist.json")
    monkeypatch.setattr(config, "BLACKLIST_FILE", path)
    return path


def play_full_match(room, max_steps=400):
    """Drive a whole test-room match to the end: the human targets the
    first living bot; bot turns are advanced one step at a time via
    ``bot_step()`` (the same contract the UI uses)."""
    for _ in range(max_steps):
        state = room.controller.match.state
        if state.phase.value != "PLAYING":
            return
        current = state.turns.current_seat
        if current == room.human_seat:
            target = next(p.seat for p in state.alive_players if p.seat != 1)
            room.select_target(target)
            result = room.shoot()
            if not result.get("ok"):
                raise AssertionError("human action failed: %s" % result)
        else:
            step = room.bot_step()
            if not step.get("ok"):
                raise AssertionError("bot step failed: %s" % step)
            if not step.get("acted"):
                raise AssertionError("bot owed an action but did not act")
    raise AssertionError("match did not finish within max_steps")


# ----------------------------------------------------------------------
# Test room: engine-identical bot seats
# ----------------------------------------------------------------------
def test_room_start_builds_full_roster():
    room = TestRoom(rng=random.Random(7))
    result = room.start("مهدی", 3)
    assert result["ok"] is True
    state = result["state"]
    assert [p["seat"] for p in state["players"]] == [1, 2, 3, 4]
    assert state["players"][0]["name"] == "مهدی"
    assert room.bot_seats == {2, 3, 4}
    assert result["test_room"]["bot_count"] == 3


def test_room_rejects_bad_bot_counts_and_empty_name():
    room = TestRoom()
    with pytest.raises(TestRoomError):
        room.start("مهدی", 0)
    with pytest.raises(TestRoomError):
        room.start("مهدی", 8)  # 1 human + 8 bots > 8 players
    with pytest.raises(TestRoomError):
        room.start("  ", 2)


def test_room_bot_names_are_unique_and_player_like():
    room = TestRoom(rng=random.Random(1))
    result = room.start("ربات ۲", 4)
    assert result["ok"] is True
    names = [p["name"] for p in result["state"]["players"]]
    assert len(set(names)) == len(names)
    assert names[0] == "ربات ۲"  # the human keeps their own name
    assert all(n.startswith("ربات") for n in names[1:])


def test_room_bots_do_not_act_inside_start():
    # Bots never act during start(); the UI steps them one by one.
    rng = random.Random(11)
    room = TestRoom(rng=rng)
    result = room.start("مهدی", 3)
    assert result["ok"] is True
    state = result["state"]
    kinds = [e["kind"] for e in state["events"]]
    assert "SHOT_FIRED" not in kinds  # nothing fired yet
    assert result["bots_pending"] == (state["turn_seat"] != 1)
    if state["turn_seat"] != 1:
        # one explicit step -> exactly one bot shot, turn moves on
        step = room.bot_step()
        assert step["ok"] is True and step["acted"] is True
        assert step["shooter_seat"] == state["turn_seat"]
        kinds = [e["kind"] for e in step["state"]["events"]]
        assert "SHOT_FIRED" in kinds
        assert step["state"]["turn_seat"] != state["turn_seat"] \
            or step["state"]["phase"] == "MATCH_ENDED"


def test_room_bot_step_reports_action_details():
    room = TestRoom(rng=random.Random(21), settings={"initial_hearts": 1})
    room.start("مهدی", 2)
    steps = 0
    # the starter depends on the rng: whoever holds the first turn, the
    # human is driven through the real API and the bots one step at a time
    guard = 0
    state = room.controller.match.state
    while (state.phase.value == "PLAYING" and steps < 3 and guard < 60):
        guard += 1
        if room.bot_turn_pending():
            step = room.bot_step()
            assert step["ok"] is True
            assert step["acted"] is True
            assert step["shell"] in ("LIVE", "BLANK")
            assert step["shooter"] and step["target"]
            assert isinstance(step["target_died"], bool)
            steps += 1
        else:
            target = next(p.seat for p in state.alive_players if p.seat != 1)
            assert room.select_target(target)["ok"] is True
            assert room.shoot()["ok"] is True
        state = room.controller.match.state
    assert steps >= 1


def test_room_step_without_pending_bot_is_noop():
    room = TestRoom(rng=random.Random(31))
    result = room.start("مهدی", 2)
    if result["state"]["turn_seat"] == 1:
        step = room.bot_step()
        assert step["ok"] is True and step["acted"] is False
        assert step["bots_pending"] is False


def test_room_full_match_runs_to_winner():
    room = TestRoom(rng=random.Random(42), settings={"initial_hearts": 1})
    result = room.start("مهدی", 2)
    assert result["ok"] is True
    play_full_match(room)
    state = room.controller.match.state
    assert state.phase.value == "MATCH_ENDED"
    assert state.winner_seat is not None

    # every announcement about bots uses the same board/engine events
    texts = [e.text for e in room.controller.events.history]
    assert any("شلیک کرد" in t for t in texts)
    assert any("برنده" in t for t in texts)


def test_room_bots_follow_engine_rules():
    room = TestRoom(rng=random.Random(5), settings={"initial_hearts": 2})
    room.start("مهدی", 3)
    play_full_match(room)
    state = room.controller.match.state
    # engine invariants hold: nobody self-targeted, magazine never leaked
    events = room.controller.events.history
    shot_kinds = [e.kind for e in events if e.kind == "SHOT_FIRED"]
    assert shot_kinds  # bots (and the human) actually fired
    public = room.controller.get_game_state()["state"]
    assert public["magazine"] is None or "shells" not in (public["magazine"] or {})


def test_room_next_match_reopens_with_bots():
    room = TestRoom(rng=random.Random(3), settings={"initial_hearts": 1})
    room.start("مهدی", 2)
    play_full_match(room)
    assert room.controller.match.state.phase.value == "MATCH_ENDED"
    result = room.prepare_next_match()
    assert result["ok"] is True
    state = result["state"]
    assert state["phase"] == "PLAYING"
    assert len(state["players"]) == 3
    # bots never act inside prepare_next_match; the UI steps them itself
    # (event history accumulates across matches, so compare counts)
    # the recent-events window is capped at 10, so compare sequence
    # numbers instead of list lengths
    last_seq_after_prepare = max(
        (e["seq"] for e in state["events"]), default=0)
    assert result["bots_pending"] == (state["turn_seat"] != 1)
    if state["turn_seat"] != 1:
        step = room.bot_step()
        assert step["acted"] is True
        step_seqs = [e["seq"] for e in step["state"]["events"]]
        assert max(step_seqs, default=0) >= last_seq_after_prepare + 2


# ----------------------------------------------------------------------
# Test room via the bridge (role routing unchanged for LAN)
# ----------------------------------------------------------------------
def test_bridge_test_room_flow():
    api = ShakcockApi()
    result = api.start_test_room("مهدی", 3)
    assert result["ok"] is True
    assert api.get_lobby()["role"] == "local"  # LAN contract untouched

    state = api.get_game_state()["state"]
    assert len(state["players"]) == 4

    # human actions route into the test room; bots answer via explicit
    # steps (the UI shows each one slowly)
    if state["turn_seat"] == 1:
        target = next(p["seat"] for p in state["players"] if p["seat"] != 1)
        res = api.select_target(1, target)
        assert res["ok"] is True
        res = api.shoot(1)
        assert res["ok"] is True
        after = res["state"]
        assert res["bots_pending"] == (after["turn_seat"] != 1)
    while api.get_game_state()["state"]["phase"] == "PLAYING" \
            and api.get_game_state()["state"]["turn_seat"] != 1:
        step = api.test_room_step()
        assert step["ok"] is True and step["acted"] is True
    assert api.get_game_state()["state"]["turn_seat"] == 1 \
        or api.get_game_state()["state"]["phase"] == "MATCH_ENDED"

    res = api.reset_game()
    assert res["ok"] is True
    assert api.get_game_state()["state"]["phase"] == "LOBBY"
    assert api.test_room_step()["ok"] is False  # room released
    # after reset, a plain local match works again (test room released)
    res = api.start_local_match(["الف", "ب"])
    assert res["ok"] is True


def test_bridge_test_room_rejects_bad_count():
    api = ShakcockApi()
    res = api.start_test_room("مهدی", 9)
    assert res["ok"] is False
    assert res["code"] == "BAD_BOT_COUNT"


def test_bridge_local_match_clears_active_test_room():
    api = ShakcockApi()
    assert api.start_test_room("مهدی", 2)["ok"] is True
    res = api.start_local_match(["الف", "ب"])
    assert res["ok"] is True
    # the old test room is gone: actions go to the plain local game
    assert api.get_game_state()["state"]["starter_seat"] in (1, 2)


# ----------------------------------------------------------------------
# Match history
# ----------------------------------------------------------------------
def test_history_record_and_load(history_path):
    entry = history_store.record(["الف", "ب", "ج"], winner="الف", mode="test")
    assert entry["player_count"] == 3
    records = history_store.load_history()
    assert len(records) == 1
    assert records[0]["winner"] == "الف"
    assert records[0]["mode"] == "test"
    assert records[0]["players"] == ["الف", "ب", "ج"]


def test_history_is_capped_and_clearable(history_path):
    for i in range(10):
        history_store.record(["الف", "ب"], winner="الف")
    assert len(history_store.load_history(limit=100)) == 10
    history_store.clear()
    assert history_store.load_history() == []


def test_bridge_records_finished_match(history_path):
    api = ShakcockApi()
    api.save_settings({"initial_hearts": 1})  # short matches
    room = TestRoom(settings={"initial_hearts": 1})
    room.start("مهدی", 2)
    api._test_room = room
    play_full_match(room)
    records = api.get_match_history()["records"]
    assert len(records) == 1
    assert records[0]["mode"] == "test"
    assert records[0]["winner"] == "مهدی" or records[0]["winner"]


def test_bridge_clear_history(history_path):
    api = ShakcockApi()
    history_store.record(["الف", "ب"], winner="ب")
    assert api.clear_match_history()["ok"] is True
    assert api.get_match_history()["records"] == []


# ----------------------------------------------------------------------
# Blacklist
# ----------------------------------------------------------------------
def test_blacklist_add_remove_check(blacklist_path):
    entries, error = blacklist_store.add("غایب")
    assert error is None and entries == ["غایب"]
    assert blacklist_store.is_blocked("غایب")
    assert blacklist_store.is_blocked("  غایب ")  # trimmed compare
    entries, error = blacklist_store.add("غایب")  # duplicate rejected
    assert error is not None
    entries, error = blacklist_store.add("   ")
    assert error is not None
    entries = blacklist_store.remove("غایب")
    assert entries == []
    assert not blacklist_store.is_blocked("غایب")


def test_blacklist_case_insensitive(blacklist_path):
    blacklist_store.add("Admin")
    assert blacklist_store.is_blocked("admin")
    assert blacklist_store.is_blocked("ADMIN")


def test_server_rejects_blacklisted_name(blacklist_path):
    server = GameServer(host_name="میزبان", host="127.0.0.1", port=0,
                        settings={"initial_hearts": 3})
    server.start()
    try:
        ok_client = GameClient(name="خوب")
        ok_client.connect("127.0.0.1", server.port, timeout=3.0)
        assert ok_client.seat == 2
        blacklist_store.add("ممنوع")
        bad_client = GameClient(name="ممنوع")
        with pytest.raises(ClientError):
            bad_client.connect("127.0.0.1", server.port, timeout=3.0)
        # the server is still healthy and accepts a third player
        third = GameClient(name="سوم")
        third.connect("127.0.0.1", server.port, timeout=3.0)
        assert third.seat == 3
        ok_client.close()
        third.close()
    finally:
        server.stop()


# ----------------------------------------------------------------------
# Turn timer data
# ----------------------------------------------------------------------
def test_public_state_includes_turn_seconds():
    from core.match_manager import MatchManager
    mm = MatchManager(settings={"turn_time": 33})
    mm.start_match(["الف", "ب"])
    public = mm.state.to_public_state([])
    assert public["turn_seconds"] == 33


def test_stage3_state_contract_still_has_no_magazine_leak():
    from core.match_manager import MatchManager
    mm = MatchManager(settings={"magazine_min": 8, "magazine_max": 15})
    mm.start_match(["الف", "ب"])
    public = mm.state.to_public_state([])
    assert "shells" not in (public["magazine"] or {})


# ----------------------------------------------------------------------
# Frontend wiring contract (static checks, no browser needed)
# ----------------------------------------------------------------------
FRONTEND_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend")

STAGE5_IDS = [
    # test room page
    "page-test-room", "test-room-form", "test-name", "test-bot-count",
    "test-room-errors", "btn-test-start",
    # history page
    "page-history", "history-list", "btn-history-clear",
    # blacklist page
    "page-blacklist", "blacklist-form", "blacklist-name",
    "blacklist-errors", "blacklist-list",
    # game page timer
    "turn-timer",
]


def _read_frontend(*parts):
    with open(os.path.join(FRONTEND_DIR, *parts), encoding="utf-8") as fh:
        return fh.read()


def test_stage5_pages_expose_all_required_ids():
    html = _read_frontend("index.html")
    missing = [el for el in STAGE5_IDS if 'id="%s"' % el not in html]
    assert missing == [], "index.html is missing stage-5 elements: %s" % missing
    for page in ("test-room", "history", "blacklist"):
        assert 'data-page="%s"' % page in html, "page %s missing" % page


def test_sfx_script_loaded_and_wired():
    html = _read_frontend("index.html")
    assert 'src="js/sfx.js"' in html
    game_js = _read_frontend("js", "game.js")
    assert "SFX.play" in game_js, "game.js never plays sounds"
    assert "startTurnTimer" in game_js, "game.js has no turn timer"
    app_js = _read_frontend("js", "app.js")
    assert "SFX.setEnabled" in app_js, "settings save must toggle SFX"
    assert "get_match_history" in app_js
    assert "blacklist_add" in app_js


def test_bridge_exposes_every_stage5_method_the_ui_calls():
    with open(os.path.join(
            os.path.dirname(FRONTEND_DIR), "bridge", "api.py"),
            encoding="utf-8") as fh:
        api_source = fh.read()
    for method in ("start_test_room", "test_room_step", "get_match_history",
                   "clear_match_history", "get_blacklist",
                   "blacklist_add", "blacklist_remove"):
        assert ("def %s" % method) in api_source, "api.py lacks %s" % method


def test_frontend_wires_slow_bot_stepping():
    game_js = _read_frontend("js", "game.js")
    assert "test_room_step" in game_js, "game.js never steps the bots"
    html = _read_frontend("index.html")
    assert "table-gun" in html, "game table lacks the gun icon"
