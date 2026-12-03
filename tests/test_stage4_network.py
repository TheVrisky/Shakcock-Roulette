"""Stage 4 tests: LAN networking — protocol, lobby, discovery, server, client.

Real sockets on loopback with ephemeral ports; no mocks, so the tests
verify the actual wire behavior including broadcasts and disconnects.
"""

import json
import os
import sys
import time
from collections import deque
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from bridge.api import ShakcockApi
from core.ammunition import ShellType
from network import protocol
from network.client import ClientError, GameClient
from network.discovery import DiscoveryAnnouncer, DiscoveryListener
from network.lobby import Lobby, LobbyError
from network.protocol import MessageBuffer, ProtocolError
from network.server import GameServer


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def make_server(host_name="میزبان", settings=None):
    server = GameServer(
        host_name=host_name, host="127.0.0.1", port=0,
        settings=settings or {"initial_hearts": 3, "magazine_min": 8,
                              "magazine_max": 15},
    )
    server.start()
    return server


def join(server, name):
    client = GameClient(name=name)
    client.connect("127.0.0.1", server.port, timeout=3.0)
    return client


def force_shells(server, shells):
    """Deterministic magazine contents (tests only)."""
    server._ctrl.match.state.magazine._shells = deque(shells)


def wait_for(predicate, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


# ----------------------------------------------------------------------
# Protocol
# ----------------------------------------------------------------------
def test_encode_decode_roundtrip():
    message = {"kind": "HELLO", "name": "بازیکن ۱"}
    raw = protocol.encode(message)
    assert raw.endswith(b"\n")
    decoded = protocol.decode(raw.strip())
    assert decoded == message


def test_decode_rejects_garbage_and_missing_kind():
    with pytest.raises(ProtocolError):
        protocol.decode(b"not json")
    with pytest.raises(ProtocolError):
        protocol.decode(json.dumps({"name": "x"}).encode("utf-8"))


def test_message_buffer_splits_framed_messages():
    buffer = MessageBuffer()
    buffer.feed(protocol.encode({"kind": "A", "n": 1}))
    buffer.feed(protocol.encode({"kind": "B", "n": 2}) +
                protocol.encode({"kind": "C", "n": 3}))
    kinds = [m["kind"] for m in buffer.pop_messages()]
    assert kinds == ["A", "B", "C"]
    assert buffer.pop_messages() == []


def test_message_buffer_rejects_oversized_payload():
    buffer = MessageBuffer(max_bytes=64)
    with pytest.raises(ProtocolError):
        buffer.feed(b"x" * 100)


# ----------------------------------------------------------------------
# Lobby
# ----------------------------------------------------------------------
def test_lobby_host_is_seat_one_and_clients_follow():
    lobby = Lobby("میزبان")
    first = lobby.add_client("الف", ("1.2.3.4", 10))
    second = lobby.add_client("ب", ("1.2.3.4", 11))
    assert first.seat == 2 and second.seat == 3
    assert lobby.names_in_seat_order() == ["میزبان", "الف", "ب"]


def test_lobby_rejects_duplicate_and_bad_names():
    lobby = Lobby("میزبان")
    lobby.add_client("الف", ("ip", 1))
    with pytest.raises(LobbyError) as exc:
        lobby.add_client("الف", ("ip", 2))
    assert exc.value.code == "NAME_TAKEN"
    with pytest.raises(LobbyError) as exc:
        lobby.add_client("   ", ("ip", 3))
    assert exc.value.code == "BAD_NAME"


def test_lobby_full_at_eight_players():
    lobby = Lobby("میزبان")
    for i in range(7):
        lobby.add_client(f"p{i}", ("ip", i))
    with pytest.raises(LobbyError) as exc:
        lobby.add_client("p7", ("ip", 99))
    assert exc.value.code == "LOBBY_FULL"


def test_lobby_remove_by_addr():
    lobby = Lobby("میزبان")
    player = lobby.add_client("الف", ("ip", 5))
    removed = lobby.remove_by_addr(("ip", 5))
    assert removed is player
    assert lobby.remove_by_addr(("ip", 5)) is None
    assert lobby.names_in_seat_order() == ["میزبان"]


# ----------------------------------------------------------------------
# Server + client over real sockets
# ----------------------------------------------------------------------
def test_server_connect_and_welcome():
    server = make_server()
    client = join(server, "الف")
    try:
        assert client.seat == 2
        assert client.server_info["port"] == server.port
        names = [p["name"] for p in client.lobby["players"]]
        assert names == ["میزبان", "الف"]
    finally:
        client.leave()
        server.stop()


def test_client_duplicate_name_rejected():
    server = make_server()
    first = join(server, "الف")
    try:
        with pytest.raises(ClientError) as exc:
            join(server, "الف")
        assert exc.value.code == "NAME_TAKEN"
    finally:
        first.leave()
        server.stop()


def test_match_requires_two_players():
    server = make_server()
    result = server.start_match()
    assert result["ok"] is False
    assert result["code"] == "BAD_PLAYER_COUNT"
    server.stop()


def test_host_start_match_broadcasts_playing_state():
    server = make_server()
    client = join(server, "الف")
    try:
        result = server.start_match()
        assert result["ok"] is True
        assert result["state"]["phase"] == "PLAYING"
        assert [p["name"] for p in result["state"]["players"]] == \
            ["میزبان", "الف"]
        assert wait_for(
            lambda: client.latest_state is not None and
            client.latest_state["phase"] == "PLAYING")
    finally:
        client.close()
        server.stop()


def test_wire_state_never_leaks_magazine():
    server = make_server(settings={"initial_hearts": 2, "magazine_min": 8,
                                   "magazine_max": 15})
    client = join(server, "الف")
    try:
        server.start_match()
        assert wait_for(lambda: client.latest_state is not None)
        raw = json.dumps(client.latest_state, ensure_ascii=False)
        # shell values never appear as standalone values over the wire
        def has_shell_value(node):
            if isinstance(node, dict):
                return any(k != "status" and has_shell_value(v)
                           for k, v in node.items())
            if isinstance(node, list):
                return any(has_shell_value(v) for v in node)
            return node in ("LIVE", "BLANK")
        assert not has_shell_value(client.latest_state)
        assert '"magazine"' in raw
    finally:
        client.close()
        server.stop()


def test_client_cannot_act_when_not_their_turn():
    server = make_server(settings={"initial_hearts": 3})
    client = join(server, "الف")
    try:
        server.start_match()
        state = server.current_state()
        if state["turn_seat"] == 1:
            force_shells(server, [ShellType.BLANK])
            server.host_select_target(2)
            server.host_shoot()
            state = server.current_state()
        assert state["turn_seat"] == 2  # client's turn now
        # client tries to fire with no target selected
        result = client.shoot()
        assert result["ok"] is False
        assert result["code"] == "NO_TARGET"
    finally:
        client.close()
        server.stop()


def test_client_select_and_shoot_updates_everyone():
    server = make_server(settings={"initial_hearts": 3})
    client = join(server, "الف")
    try:
        server.start_match()
        state = server.current_state()
        if state["turn_seat"] == 1:  # make it the client's turn
            force_shells(server, [ShellType.BLANK])
            server.host_select_target(2)
            server.host_shoot()
        force_shells(server, [ShellType.LIVE])
        target_seat = 1  # shoot the host
        result = client.select_target(target_seat)
        assert result["ok"] is True
        assert result["state"]["target_seat"] == target_seat
        result = client.shoot()
        assert result["ok"] is True
        assert result["result"]["shell"] == "LIVE"
        assert result["result"]["target_hearts"] == 2
        assert wait_for(lambda: (server.current_state()["target_seat"] is None))
    finally:
        client.close()
        server.stop()


def test_host_actions_run_on_host_seat():
    server = make_server(settings={"initial_hearts": 3})
    client = join(server, "الف")
    try:
        server.start_match()
        state = server.current_state()
        if state["turn_seat"] != 1:
            # pass the turn to the host with a blank client shot
            force_shells(server, [ShellType.BLANK, ShellType.BLANK,
                                  ShellType.BLANK, ShellType.BLANK])
            client.select_target(1)
            client.shoot()
        force_shells(server, [ShellType.LIVE])
        result = server.host_select_target(2)
        assert result["ok"] is True
        assert result["state"]["target_seat"] == 2
        result = server.host_shoot()
        assert result["ok"] is True
        assert result["result"]["shooter_seat"] == 1
        assert result["result"]["target_hearts"] == 2
    finally:
        client.close()
        server.stop()


def test_client_disconnect_in_lobby_removes_seat():
    server = make_server()
    client = join(server, "الف")
    client.close()  # abrupt close, no LEAVE
    assert wait_for(lambda: server.lobby_state()["players"]
                    and all(p["kind"] == "host"
                            for p in server.lobby_state()["players"]))
    server.stop()


def test_disconnected_player_turn_is_auto_skipped():
    server = make_server(settings={"initial_hearts": 3})
    client = join(server, "الف")
    server.start_match()
    state = server.current_state()
    if state["turn_seat"] == 2:
        force_shells(server, [ShellType.BLANK, ShellType.BLANK,
                              ShellType.BLANK, ShellType.BLANK])
        client.select_target(1)
        client.shoot()  # pass the turn to the host
    client.close()  # client leaves mid-match
    assert wait_for(lambda: server.current_state() is not None and
                    server.current_state()["turn_seat"] != client.seat)
    server.stop()


def test_match_to_winner_and_next_match_over_network():
    server = make_server(settings={"initial_hearts": 1, "magazine_min": 8,
                                   "magazine_max": 8})
    client = join(server, "الف")
    try:
        server.start_match()
        for _ in range(12):
            state = server.current_state()
            if state["phase"] == "MATCH_ENDED":
                break
            if state["turn_seat"] == 1:
                server.host_select_target(
                    next(p["seat"] for p in state["players"]
                         if p["seat"] != 1 and p["status"] == "ALIVE"))
                server.host_shoot()
            else:
                client.select_target(
                    next(p["seat"] for p in state["players"]
                         if p["seat"] != client.seat and p["status"] == "ALIVE"))
                client.shoot()
        assert wait_for(lambda: server.current_state()["phase"] == "MATCH_ENDED")
        assert server.current_state()["winner_seat"] in (1, 2)
        restart = server.host_action("prepare_next_match")
        assert restart["ok"] is True
        assert restart["state"]["phase"] == "PLAYING"
        assert all(p["hearts"] == 1 for p in restart["state"]["players"])
    finally:
        client.close()
        server.stop()


def test_server_stop_kicks_clients():
    server = make_server()
    kicked = []
    client = join(server, "الف")
    client.on_kicked = lambda reason: kicked.append(reason)
    server.stop()
    assert wait_for(lambda: kicked, timeout=2.0)


# ----------------------------------------------------------------------
# Discovery
# ----------------------------------------------------------------------
def test_discovery_listener_hears_announcer():
    import random
    port = random.randint(50000, 59000)
    announcer = DiscoveryAnnouncer("اتاق آزمایشی", 12345,
                                   interval=0.1, target="127.0.0.1")
    listener = DiscoveryListener(bind_host="127.0.0.1", port=port)
    with patch("network.discovery.config.DISCOVERY_PORT", port):
        listener.start()
        announcer.start()
        try:
            found = wait_for(lambda: listener.discovered(), timeout=3.0)
            servers = listener.discovered()
            assert found, "listener should hear the announcer"
            match = [s for s in servers if s["port"] == 12345]
            assert match and match[0]["name"] == "اتاق آزمایشی"
        finally:
            announcer.stop()
            listener.stop()


def test_discovery_listener_prunes_stale_servers():
    import random
    port = random.randint(50000, 59000)
    announcer = DiscoveryAnnouncer("پرشده", 54321, interval=0.1,
                                   target="127.0.0.1")
    listener = DiscoveryListener(bind_host="127.0.0.1", port=port)
    with patch("network.discovery.config.DISCOVERY_PORT", port):
        listener.start()
        announcer.start()
        try:
            assert wait_for(lambda: listener.discovered(), timeout=3.0)
            announcer.stop()  # announcements stop -> entry goes stale
            assert wait_for(lambda: not listener.discovered(), timeout=6.0)
        finally:
            listener.stop()


# ----------------------------------------------------------------------
# Bridge role routing
# ----------------------------------------------------------------------
def test_bridge_host_server_join_and_match_flow():
    api = ShakcockApi()
    try:
        created = api.host_create_server("مهدی", port=0)
        assert created["ok"] is True
        assert api.get_lobby()["role"] == "host"
        assert api.get_lobby()["lobby"]["players"][0]["name"] == "مهدی"

        joiner = GameClient(name="سارا")
        welcome = joiner.connect("127.0.0.1", created["server"]["port"])
        assert welcome["seat"] == 2

        started = api.host_start_match()
        assert started["ok"] is True
        assert started["state"]["phase"] == "PLAYING"

        # bridge routes host actions to seat 1
        state = api.get_game_state()["state"]
        if state["turn_seat"] == 1:
            api._server._ctrl.match.state.magazine._shells = \
                deque([ShellType.BLANK])
            res = api.select_target(1, 2)
            assert res["ok"] is True
            res = api.shoot(1)
            assert res["ok"] is True
        # bridge rejects wrong-seat host actions
        res = api.select_target(2, 1)
        assert res["ok"] is False
        assert res["code"] == "NOT_YOUR_TURN"
        joiner.close()
    finally:
        api._teardown_network()
    assert api.get_lobby()["role"] == "local"


def test_bridge_client_actions_route_to_server():
    host_api = ShakcockApi()
    client_api = ShakcockApi()
    try:
        created = host_api.host_create_server("میزبان-بریج", port=0)
        port = created["server"]["port"]
        joined = client_api.join_server("127.0.0.1", port, "کلاینت-بریج")
        assert joined["ok"] is True
        assert client_api.get_lobby()["role"] == "client"

        started = host_api.host_start_match()
        assert started["ok"] is True
        assert wait_for(
            lambda: client_api.get_game_state()["state"]["phase"] == "PLAYING")

        state = client_api.get_game_state()["state"]
        client_seat = client_api.get_lobby()["seat"]
        if state["turn_seat"] == client_seat:
            host_api._server._ctrl.match.state.magazine._shells = \
                deque([ShellType.LIVE])
            res = client_api.select_target(client_seat, 1)
            assert res["ok"] is True
            assert res["state"]["target_seat"] == 1
            res = client_api.shoot(client_seat)
            assert res["ok"] is True
            assert res["result"]["shell"] == "LIVE"
        else:
            res = client_api.select_target(client_seat, 1)
            assert res["ok"] is False  # not the client's turn
    finally:
        host_api._teardown_network()
        client_api._teardown_network()


def test_bridge_local_mode_unchanged_after_teardown():
    api = ShakcockApi()
    try:
        api.host_create_server("موقت")
    finally:
        api._teardown_network()
    res = api.start_local_match(["الف", "ب"])
    assert res["ok"] is True
    assert res["state"]["phase"] == "PLAYING"
    assert api.get_lobby()["role"] == "local"


def test_bridge_join_failure_returns_error_code():
    api = ShakcockApi()
    # nothing is listening on this port
    res = api.join_server("127.0.0.1", 1, "تستی")
    assert res["ok"] is False
    assert res["code"] == "CONNECT_FAILED"
    assert api.get_lobby()["role"] == "local"


# ----------------------------------------------------------------------
# Frontend wiring contract (static checks, no browser needed)
# ----------------------------------------------------------------------
FRONTEND_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend")

LOBBY_IDS = [
    # create-server page
    "page-create-server", "create-server-form", "host-name", "server-name",
    "create-server-errors", "host-lobby", "host-room-name", "host-port",
    "host-player-list", "create-lobby-errors", "btn-host-start",
    "btn-host-close",
    # join-server page
    "page-join-server", "join-form", "join-name", "join-ip", "join-port",
    "join-errors", "discovered-list", "btn-discovery-toggle", "join-lobby",
    "client-room-name", "client-player-list", "btn-leave-lobby",
]


def test_lobby_pages_expose_all_ids_networkjs_needs():
    with open(os.path.join(FRONTEND_DIR, "index.html"),
              encoding="utf-8") as fh:
        html = fh.read()
    missing = [el for el in LOBBY_IDS if 'id="%s"' % el not in html]
    assert missing == [], "index.html is missing lobby elements: %s" % missing


def test_networkjs_is_loaded_and_uses_bridge_methods():
    with open(os.path.join(FRONTEND_DIR, "index.html"),
              encoding="utf-8") as fh:
        html = fh.read()
    assert 'src="js/network.js"' in html
    with open(os.path.join(FRONTEND_DIR, "js", "network.js"),
              encoding="utf-8") as fh:
        js = fh.read()
    # every bridge method the UI relies on must exist in the Python bridge
    api_source_path = os.path.join(
        os.path.dirname(FRONTEND_DIR), "bridge", "api.py")
    with open(api_source_path, encoding="utf-8") as fh:
        api_source = fh.read()
    for method in ("host_create_server", "host_start_match",
                   "host_stop_server", "join_server", "leave_server",
                   "discovery_start", "discovery_stop",
                   "get_discovered_servers", "get_lobby"):
        assert ('"%s"' % method) in js, "network.js lacks %s" % method
        assert ("def %s" % method) in api_source, "api.py lacks %s" % method
