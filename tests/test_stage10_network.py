"""Stage 10 tests: room passwords, spectators, leaderboard and reconnect.

Real loopback sockets are used, matching the stage 4 style. The reaper
thread is stopped right after ``start()``; tests that need timeout behavior
call ``_reap_disconnected(now=...)`` directly or move ``disconnected_at``
into the past, so the suite never waits for the grace period.
"""

import json
import os
import sys
import time
from collections import deque

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from bridge.api import ShakcockApi
from core.ammunition import ShellType
from network.client import ClientError, GameClient
from network.discovery import DiscoveryAnnouncer
from network.server import GameServer
from storage import profiles as profiles_store

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND = os.path.join(ROOT, "frontend")

DEFAULT_SETTINGS = {"initial_hearts": 3, "magazine_min": 4, "magazine_max": 8}


# ----------------------------------------------------------------------
# Fixtures / helpers
# ----------------------------------------------------------------------
@pytest.fixture
def make_server():
    """Create loopback servers with an ephemeral port; stop them at the end."""
    servers = []

    def factory(host_name="میزبان", settings=None, **kwargs):
        params = dict(
            host_name=host_name,
            host="127.0.0.1",
            port=0,
            settings=settings or dict(DEFAULT_SETTINGS),
        )
        params.update(kwargs)
        server = GameServer(**params)
        server.start()
        # Stop the background reaper so a test's synthetic timestamps are
        # the only source of expiry.
        server._reaper_stop.set()
        if server._reaper_thread is not None:
            server._reaper_thread.join(timeout=1.0)
        servers.append(server)
        return server

    yield factory

    for server in servers:
        server.stop()


@pytest.fixture
def join():
    """Connect a GameClient; every connection is closed at test teardown."""
    clients = []

    def connect(server, name, password=None, role="player",
                avatar=None, resume_token=None):
        client = GameClient(name=name, role=role, password=password,
                            avatar=avatar)
        client.connect(
            "127.0.0.1", server.port, timeout=3.0,
            password=password, role=role, avatar=avatar,
            resume_token=resume_token,
        )
        clients.append(client)
        return client

    yield connect

    for client in clients:
        client.close()


def try_join(server, name, password=None, role="player", resume_token=None):
    """Connect expecting a server rejection; return the ClientError."""
    client = GameClient(name=name, password=password, role=role)
    try:
        with pytest.raises(ClientError) as exc:
            client.connect(
                "127.0.0.1", server.port, timeout=3.0,
                password=password, role=role, resume_token=resume_token,
            )
        return exc.value
    finally:
        client.close()


def force_shells(server, shells):
    server._ctrl.match.state.magazine._shells = deque(shells)


def wait_for(predicate, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def lobby_player(server, seat):
    for player in server._lobby.players():
        if player.seat == seat:
            return player
    return None


def player_status(server, seat):
    player = lobby_player(server, seat)
    return player.status if player is not None else None


def find_shell_value(node):
    if isinstance(node, dict):
        return any(key != "status" and find_shell_value(value)
                   for key, value in node.items())
    if isinstance(node, list):
        return any(find_shell_value(value) for value in node)
    return node in ("LIVE", "BLANK")


def start_with_turn_on(server, client):
    """Start a 2-player match and pass the turn to ``client`` if needed."""
    result = server.start_match()
    assert result["ok"] is True
    state = result["state"]
    if state["turn_seat"] == client.seat:
        return state
    force_shells(server, [ShellType.BLANK] * 8)
    server.host_select_target(client.seat)
    server.host_shoot()
    state = server.current_state()
    assert state["turn_seat"] == client.seat
    return state


# ----------------------------------------------------------------------
# Room password
# ----------------------------------------------------------------------
def test_open_room_still_accepts_players(make_server, join):
    server = make_server()
    client = join(server, "الف")
    assert client.seat == 2
    assert client.role == "player"
    assert client.server_info["password_required"] is False


def test_password_room_requires_password(make_server):
    server = make_server(password="secret-room")
    error = try_join(server, "بدون-رمز")
    assert error.code == "PASSWORD_REQUIRED"


def test_password_room_rejects_bad_password(make_server):
    server = make_server(password="secret-room")
    error = try_join(server, "رمز-غلط", password="wrong")
    assert error.code == "BAD_PASSWORD"


def test_password_room_accepts_correct_password(make_server, join):
    server = make_server(password="secret-room")
    client = join(server, "رمز-درست", password="secret-room")
    assert client.seat == 2
    assert client.role == "player"


def test_network_avatars_reach_the_public_player_state(make_server, join):
    server = make_server()
    client = join(server, "بازیکن", avatar="owl")
    assert client.lobby["players"][1]["avatar"] == "owl"
    result = server.start_match()
    assert result["ok"] is True
    player = next(p for p in result["state"]["players"]
                  if p["seat"] == client.seat)
    assert player["avatar"] == "owl"


def test_info_and_lobby_never_leak_password_or_hash(make_server, join):
    server = make_server(password="secret-room")
    info_blob = json.dumps(server.info, ensure_ascii=False)
    assert "secret-room" not in info_blob
    assert server._password_digest not in info_blob
    assert "password" not in server.info
    assert server.info["password_required"] is True

    client = join(server, "الف", password="secret-room")
    lobby_blob = json.dumps(server.lobby_state(), ensure_ascii=False)
    assert "secret-room" not in lobby_blob
    assert server._password_digest not in lobby_blob
    assert client.resume_token not in lobby_blob


def test_discovery_meta_has_flags_but_no_secret(make_server):
    server = make_server(password="secret-room", max_spectators=2)
    announcer = DiscoveryAnnouncer(
        server.server_name, server.port, meta=server.info)
    payload = announcer.build_payload()
    assert payload["password_required"] is True
    assert payload["spectators_enabled"] is True
    assert payload["max_spectators"] == 2
    blob = json.dumps(payload, ensure_ascii=False)
    assert "secret-room" not in blob
    assert server._password_digest not in blob


def test_password_also_protects_spectator_join(make_server, join):
    server = make_server(password="secret-room")
    error = try_join(server, "ناظر", role="spectator")
    assert error.code == "PASSWORD_REQUIRED"
    error = try_join(server, "ناظر", password="bad", role="spectator")
    assert error.code == "BAD_PASSWORD"
    spectator = join(server, "ناظر", password="secret-room",
                     role="spectator")
    assert spectator.role == "spectator"


# ----------------------------------------------------------------------
# Spectators
# ----------------------------------------------------------------------
def test_spectator_joins_without_seat(make_server, join):
    server = make_server()
    spectator = join(server, "ناظر", role="spectator")
    assert spectator.seat is None
    assert spectator.role == "spectator"
    assert spectator.server_info["spectators_enabled"] is True
    lobby = server.lobby_state()
    assert [s["name"] for s in lobby["spectators"]] == ["ناظر"]
    assert lobby["max_spectators"] == config.MAX_SPECTATORS_DEFAULT
    assert "token" not in json.dumps(lobby)


def test_spectators_are_not_counted_for_starting_a_match(make_server, join):
    server = make_server()
    player = join(server, "بازیکن")
    join(server, "ناظر", role="spectator")
    result = server.start_match()
    assert result["ok"] is True
    names = [p["name"] for p in result["state"]["players"]]
    assert names == ["میزبان", "بازیکن"]
    assert "ناظر" not in names
    assert server._lobby.names_in_seat_order() == ["میزبان", "بازیکن"]

    lonely = make_server(host_name="تنها")
    join(lonely, "ناظر-تنها", role="spectator")
    response = lonely.start_match()
    assert response["ok"] is False
    assert response["code"] == "BAD_PLAYER_COUNT"


def test_spectator_actions_are_read_only_and_do_not_change_state(
        make_server, join):
    server = make_server()
    player = join(server, "بازیکن")
    spectator = join(server, "ناظر", role="spectator")
    server.start_match()
    before = json.dumps(server.current_state(), sort_keys=True,
                        ensure_ascii=False)

    assert spectator.select_target(1)["code"] == "SPECTATOR_READ_ONLY"
    assert spectator.shoot()["code"] == "SPECTATOR_READ_ONLY"
    assert spectator.use_item("BEER")["code"] == "SPECTATOR_READ_ONLY"
    assert spectator.shop_pick(None)["code"] == "SPECTATOR_READ_ONLY"

    after = json.dumps(server.current_state(), sort_keys=True,
                       ensure_ascii=False)
    assert before == after


def test_spectator_joining_mid_match_receives_current_state(
        make_server, join):
    server = make_server()
    player = join(server, "بازیکن")
    server.start_match()
    spectator = join(server, "ناظر", role="spectator")
    assert spectator.seat is None
    assert wait_for(lambda: spectator.latest_state is not None and
                    spectator.latest_state["phase"] == "PLAYING")
    assert not find_shell_value(spectator.latest_state)
    assert [p["name"] for p in spectator.latest_state["players"]] == \
        ["میزبان", "بازیکن"]


def test_spectator_receives_state_and_lobby_broadcasts(make_server, join):
    server = make_server()
    player = join(server, "بازیکن")
    first = join(server, "ناظر-۱", role="spectator")
    server.start_match()
    assert wait_for(lambda: first.latest_state is not None)
    initial_turn = first.latest_state["turn_seat"]

    # A host turn change is broadcast to the spectator.
    assert server.host_action("force_end_turn")["ok"] is True
    assert wait_for(lambda: first.latest_state is not None and
                    first.latest_state["turn_seat"] != initial_turn)

    # Lobby changes also reach spectators.
    join(server, "ناظر-۲", role="spectator")
    assert wait_for(lambda: first.lobby is not None and
                    len(first.lobby["spectators"]) == 2)


def test_spectators_can_be_disabled(make_server):
    server = make_server(spectators_enabled=False)
    error = try_join(server, "ناظر", role="spectator")
    assert error.code == "SPECTATOR_DISABLED"


def test_spectator_capacity_is_enforced(make_server, join):
    server = make_server(max_spectators=1)
    join(server, "ناظر-۱", role="spectator")
    error = try_join(server, "ناظر-۲", role="spectator")
    assert error.code == "SPECTATOR_FULL"


def test_duplicate_spectator_names_get_a_persian_suffix(make_server, join):
    server = make_server()
    first = join(server, "ناظر", role="spectator")
    second = join(server, "ناظر", role="spectator")
    names = [s["name"] for s in server.lobby_state()["spectators"]]
    assert names[0] == "ناظر"
    assert names[1] != first.name
    assert names[1].endswith("۲")
    assert second.role == "spectator"


def test_spectator_disconnect_is_removed_immediately(make_server, join):
    server = make_server()
    spectator = join(server, "ناظر", role="spectator")
    assert server.lobby_state()["spectators"]
    spectator.close()
    assert wait_for(lambda: server.lobby_state()["spectators"] == [])


# ----------------------------------------------------------------------
# Leaderboard
# ----------------------------------------------------------------------
def _seed_leaderboard(path):
    for name in ("الف", "ب", "ج", "د", "ه"):
        profiles_store.create(name, path=path)
    # A: 2 wins, 100% rate, best streak 2
    profiles_store.record_match([{"name": "الف", "won": True}], path=path)
    profiles_store.record_match([{"name": "الف", "won": True}], path=path)
    # B: 1 win, 100% rate, best streak 1
    profiles_store.record_match([{"name": "ب", "won": True}], path=path)
    # C: 1 win / 1 match, 50% rate
    profiles_store.record_match([{"name": "ج", "won": True}], path=path)
    profiles_store.record_match([{"name": "ج", "won": False}], path=path)
    # D: 1 loss, 0% rate
    profiles_store.record_match([{"name": "د", "won": False}], path=path)
    # E: no matches, must be excluded


def test_leaderboard_orders_by_wins_rate_and_streak(tmp_path):
    path = str(tmp_path / "profiles.json")
    _seed_leaderboard(path)
    rows = profiles_store.leaderboard(path=path)
    assert [row["name"] for row in rows] == ["الف", "ب", "ج", "د"]
    assert [row["rank"] for row in rows] == [1, 2, 3, 4]
    by_name = {row["name"]: row for row in rows}
    assert by_name["الف"]["wins"] == 2
    assert by_name["الف"]["win_rate"] == 1.0
    assert by_name["الف"]["best_streak"] == 2
    assert by_name["ج"]["win_rate"] == 0.5
    assert by_name["ج"]["losses"] == 1
    assert by_name["د"]["wins"] == 0
    assert "ه" not in by_name
    assert set(rows[0]) == {
        "rank", "id", "name", "avatar", "matches", "wins", "losses",
        "win_rate", "best_streak",
    }


def test_leaderboard_limit_keeps_ranks_one_based(tmp_path):
    path = str(tmp_path / "profiles.json")
    _seed_leaderboard(path)
    rows = profiles_store.leaderboard(limit=2, path=path)
    assert len(rows) == 2
    assert [row["rank"] for row in rows] == [1, 2]
    assert [row["name"] for row in rows] == ["الف", "ب"]
    assert profiles_store.leaderboard(limit=0, path=path) == []


def test_bridge_get_leaderboard_returns_local_rows(tmp_path, monkeypatch):
    path = str(tmp_path / "profiles.json")
    _seed_leaderboard(path)
    monkeypatch.setattr(config, "PROFILES_FILE", path)
    api = ShakcockApi()
    result = api.get_leaderboard(limit=3)
    assert result["ok"] is True
    assert [row["rank"] for row in result["rows"]] == [1, 2, 3]
    assert [row["name"] for row in result["rows"]] == ["الف", "ب", "ج"]


# ----------------------------------------------------------------------
# Reconnect
# ----------------------------------------------------------------------
def test_player_join_returns_private_resume_token(make_server, join):
    server = make_server()
    client = join(server, "الف")
    assert client.resume_token
    assert isinstance(client.resume_token, str)
    assert len(client.resume_token) >= 20
    assert client.resume_token not in json.dumps(
        server.lobby_state(), ensure_ascii=False)
    assert client.resume_token not in json.dumps(client.lobby, ensure_ascii=False)


def test_disconnect_during_match_keeps_the_seat(make_server, join):
    server = make_server()
    client = join(server, "الف")
    server.start_match()
    client.close()
    assert wait_for(lambda: player_status(server, client.seat) ==
                    "DISCONNECTED")
    lobby = server.lobby_state()
    assert [p["seat"] for p in lobby["players"]] == [1, 2]
    state = server.current_state()
    assert {p["seat"] for p in state["players"]} == {1, 2}


def test_disconnected_player_turn_is_skipped(make_server, join):
    server = make_server()
    client = join(server, "الف")
    start_with_turn_on(server, client)
    client.close()
    assert wait_for(lambda: server.current_state()["turn_seat"] !=
                    client.seat)
    assert player_status(server, client.seat) == "DISCONNECTED"


def test_reconnect_restores_the_same_seat_and_state(make_server, join):
    server = make_server()
    client = join(server, "الف")
    token = client.resume_token
    seat = client.seat
    server.start_match()
    client.close()
    assert wait_for(lambda: player_status(server, seat) == "DISCONNECTED")

    resumed = join(server, "الف", resume_token=token)
    assert resumed is not client
    assert resumed.seat == seat
    assert resumed.role == "player"
    assert resumed.resume_token == token
    assert wait_for(lambda: resumed.latest_state is not None and
                    resumed.latest_state["phase"] == "PLAYING")
    assert player_status(server, seat) == "CONNECTED"


def test_reconnect_with_invalid_token_is_rejected(make_server, join):
    server = make_server()
    join(server, "الف")
    error = try_join(server, "الف", resume_token="not-a-real-token")
    assert error.code == "RESUME_INVALID"


def test_reconnect_during_shop_can_still_pick(make_server, join):
    server = make_server(settings={"initial_hearts": 1,
                                   "magazine_min": 2,
                                   "magazine_max": 2})
    client = join(server, "الف")
    seat = client.seat
    token = client.resume_token
    server.start_match()
    state = server.current_state()
    force_shells(server, [ShellType.LIVE])
    if state["turn_seat"] == 1:
        server.host_select_target(seat)
        server.host_shoot()
    else:
        client.select_target(1)
        client.shoot()
    assert server.host_action("open_shop")["ok"] is True

    client.close()
    assert wait_for(lambda: player_status(server, seat) == "DISCONNECTED")
    resumed = join(server, "الف", resume_token=token)
    assert wait_for(lambda: resumed.latest_state is not None and
                    resumed.latest_state["phase"] == "SHOP")

    entry = server.current_state()["shop"][seat]
    item = entry["offer"][0]
    result = resumed.shop_pick(item)
    assert result["ok"] is True
    assert server.current_state()["shop"][seat]["picked"] == item


def test_reconnect_after_grace_period_is_expired(make_server, join):
    server = make_server()
    client = join(server, "الف")
    token = client.resume_token
    seat = client.seat
    server.start_match()
    client.close()
    assert wait_for(lambda: player_status(server, seat) == "DISCONNECTED")

    lobby_player(server, seat).disconnected_at = time.time() - 3600
    error = try_join(server, "الف", resume_token=token)
    assert error.code == "RESUME_EXPIRED"


def test_reconnect_token_already_connected_is_rejected(make_server, join):
    server = make_server()
    client = join(server, "الف")
    error = try_join(server, "الف", resume_token=client.resume_token)
    assert error.code == "ALREADY_CONNECTED"


def test_lobby_expiry_removes_the_player(make_server, join):
    server = make_server()
    client = join(server, "الف")
    seat = client.seat
    player = lobby_player(server, seat)
    # The normal LOBBY path removes immediately; simulate a stale entry and
    # verify the reaper's LOBBY branch still cleans it up defensively.
    player.status = "DISCONNECTED"
    player.disconnected_at = time.time() - 3600
    assert server._reap_disconnected(now=time.time()) == 1
    assert lobby_player(server, seat) is None


def test_playing_expiry_removes_player_and_declares_winner(make_server, join):
    server = make_server()
    client = join(server, "الف")
    seat = client.seat
    server.start_match()
    client.close()
    assert wait_for(lambda: player_status(server, seat) == "DISCONNECTED")
    lobby_player(server, seat).disconnected_at = time.time() - 3600

    assert server._reap_disconnected(now=time.time()) == 1
    state = server.current_state()
    assert state["phase"] == "MATCH_ENDED"
    assert state["winner_seat"] == 1
    assert seat not in {p["seat"] for p in state["players"]}
    assert lobby_player(server, seat) is None

    restarted = server.host_action("prepare_next_match")
    assert restarted["ok"] is True
    assert seat not in {p["seat"] for p in restarted["state"]["players"]}


def test_shop_expiry_auto_skips_and_finish_shop_does_not_deadlock(
        make_server, join):
    server = make_server(settings={"initial_hearts": 1,
                                   "magazine_min": 2,
                                   "magazine_max": 2})
    client = join(server, "الف")
    seat = client.seat
    server.start_match()
    state = server.current_state()
    force_shells(server, [ShellType.LIVE])
    if state["turn_seat"] == 1:
        server.host_select_target(seat)
        server.host_shoot()
    else:
        client.select_target(1)
        client.shoot()
    assert server.current_state()["phase"] == "MATCH_ENDED"

    opened = server.host_action("open_shop")
    assert opened["ok"] is True
    assert opened["state"]["phase"] == "SHOP"
    assert set(opened["state"]["shop"]) == {1, seat}

    client.close()
    assert wait_for(lambda: player_status(server, seat) == "DISCONNECTED")
    lobby_player(server, seat).disconnected_at = time.time() - 3600
    assert server._reap_disconnected(now=time.time()) == 1

    state = server.current_state()
    assert seat not in state["shop"]
    assert seat not in {p["seat"] for p in state["players"]}

    picked = server.host_shop_pick(None)
    assert picked["ok"] is True
    finished = server.host_action("finish_shop")
    assert finished["ok"] is True
    assert finished["state"]["phase"] == "PLAYING"
    assert seat not in {p["seat"] for p in finished["state"]["players"]}


def test_reconnect_time_comes_from_settings(make_server):
    server = make_server(settings={"reconnect_time": 7})
    assert server._reconnect_time == 7


def test_game_client_reconnect_rebuilds_the_recv_loop(make_server, join):
    server = make_server()
    client = join(server, "الف")
    seat = client.seat
    server.start_match()
    client.close()
    assert wait_for(lambda: player_status(server, seat) == "DISCONNECTED")

    welcome = client.reconnect()
    assert welcome["seat"] == seat
    assert welcome["role"] == "player"
    assert client.is_connected is True
    assert wait_for(lambda: client.latest_state is not None and
                    client.latest_state["phase"] == "PLAYING")
    assert player_status(server, seat) == "CONNECTED"


# ----------------------------------------------------------------------
# Frontend static contract
# ----------------------------------------------------------------------
def _read(rel):
    with open(os.path.join(FRONTEND, rel), encoding="utf-8") as handle:
        return handle.read()


def test_frontend_has_password_spectator_and_reconnect_controls():
    html = _read("index.html")
    for element_id in (
        "host-password", "host-spectators-enabled", "host-spectator-list",
        "host-spectator-count", "host-room-flags", "join-password",
        "btn-join-spectator", "client-spectator-list", "client-role-line",
        "spectator-badge", "reconnect-overlay", "reconnect-count",
    ):
        assert 'id="%s"' % element_id in html, element_id

    network = _read("js/network.js")
    for token in ("SPECTATOR", "spectator", "reconnect_server",
                  "password_required", "spectators_enabled",
                  "PASSWORD_REQUIRED", "BAD_PASSWORD"):
        assert token in network, token

    game = _read("js/game.js")
    assert "spectator-badge" in game
    assert 'role === "spectator"' in game


def test_frontend_has_leaderboard_page_and_loader():
    html = _read("index.html")
    assert 'data-page="leaderboard"' in html
    assert 'data-nav="leaderboard"' in html
    assert 'id="leaderboard-body"' in html
    assert "هنوز آماری ثبت نشده است" in html

    app = _read("js/app.js")
    assert "get_leaderboard" in app
    assert "leaderboard-body" in app
    assert "renderLeaderboard" in app
