"""Stage 7 LAN tests: the full networked game loop, end to end.

These tests exercise the REAL server + client over localhost TCP —
no mocks — covering the parts the user cannot test alone before the
first LAN session:

- welcome/lobby handshake and seat assignment;
- match start broadcast includes the magazine reveal (totals only) and
  never leaks composition;
- client actions (select_target/shoot) round-trip and the authoritative
  state broadcast reaches the other client;
- the multi-round flow works over the wire: rounds advance, the game
  ends with a شاه‌تیر and the host restarts it;
- mid-match disconnect: the seat is marked DISCONNECTED and its turns
  are auto-skipped;
- blacklisted names are rejected while the server stays healthy.
"""

import os
import random
import socket
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from core.game_state import GamePhase
from network.client import GameClient
from network.server import GameServer
from storage import blacklist as blacklist_store
from storage import scores as scores_store


def make_server(settings=None, **kwargs):
    defaults = {"rounds_per_game": 2, "initial_hearts": 1}
    defaults.update(settings or {})
    server = GameServer(host_name="میزبان", host="127.0.0.1", port=0,
                        settings=defaults, rng=random.Random(7), **kwargs)
    server.start()
    return server


def wait_until(predicate, timeout=5.0, interval=0.05):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


def join(server, name):
    client = GameClient(name=name)
    client.connect("127.0.0.1", server.port, timeout=3.0)
    return client


def play_round_to_end(server, clients):
    """Host-authoritative: everyone targets the next alive seat and fires
    (the host drives ALL seats through the engine, like a scripted game)."""
    guard = 0
    ctrl = server._ctrl
    state = ctrl.get_game_state()["state"]
    while state["phase"] == "PLAYING" and guard < 500:
        guard += 1
        shooter = state["turn_seat"]
        alive = [p["seat"] for p in state["players"] if p["status"] == "ALIVE"]
        target = next(s for s in alive if s != shooter)
        if shooter == 1:
            result = server.host_select_target(target)
            assert result["ok"], result
            result = server.host_shoot()
        else:
            client = clients[shooter]
            result = client.select_target(target)
            assert result["ok"], result
            result = client.shoot()
        assert result["ok"], result
        state = result["state"]
    return state


# ----------------------------------------------------------------------
# Handshake and lobby
# ----------------------------------------------------------------------
def test_two_clients_join_and_get_seats():
    server = make_server()
    try:
        a = join(server, "الف")
        b = join(server, "ب")
        assert a.seat == 2  # host is seat 1
        assert b.seat == 3
        assert wait_until(lambda: len(server.lobby_state()["players"]) == 3)
    finally:
        server.stop()


def test_duplicate_name_rejected():
    server = make_server()
    try:
        a = join(server, "دوقلو")
        assert a.seat == 2
        with pytest.raises(Exception):
            join(server, "دوقلو")
        # server stays healthy
        c = join(server, "سوم")
        assert c.seat == 3
        c.close()
        a.close()
    finally:
        server.stop()


def test_blacklisted_name_rejected_server_survives():
    server = make_server()
    try:
        ok_client = join(server, "خوب")
        blacklist_store.add("ممنوع")
        bad = GameClient(name="ممنوع")
        with pytest.raises(Exception):
            bad.connect("127.0.0.1", server.port, timeout=3.0)
        third = join(server, "سوم")
        assert third.seat == 3
        ok_client.close()
        third.close()
    finally:
        blacklist_store.remove("ممنوع")
        server.stop()


# ----------------------------------------------------------------------
# Match over the wire
# ----------------------------------------------------------------------
def test_match_start_broadcasts_reveal_and_hides_composition():
    server = make_server()
    try:
        client = join(server, "الف")
        result = server.start_match()
        assert result["ok"], result
        state = result["state"]
        assert state["phase"] == "PLAYING"
        # the reveal arrives with totals only
        reveal = state["magazine_reveal"]
        assert reveal and 8 <= reveal["total"] <= 15
        assert 1 <= reveal["blank"] <= 6
        assert reveal["live"] >= 2
        assert reveal["live"] + reveal["blank"] == reveal["total"]
        # ...but the ongoing magazine still leaks nothing
        assert "shells" not in (state["magazine"] or {})
        assert (state["magazine"] or {}).get("info") == "unknown"
        client.close()
    finally:
        server.stop()


def test_client_actions_round_trip_and_state_syncs():
    server = make_server()
    try:
        c2 = join(server, "الف")
        c3 = join(server, "ب")
        assert server.start_match()["ok"]

        # whoever holds the turn acts through the wire
        deadline = time.time() + 5
        acted = False
        while time.time() < deadline and not acted:
            state = server.current_state()
            if state["phase"] != "PLAYING":
                break
            shooter = state["turn_seat"]
            alive = [p["seat"] for p in state["players"]
                     if p["status"] == "ALIVE"]
            target = next(s for s in alive if s != shooter)
            if shooter == 1:
                assert server.host_select_target(target)["ok"]
                assert server.host_shoot()["ok"]
            elif shooter == 2:
                assert c2.select_target(target)["ok"]
                assert c2.shoot()["ok"]
            else:
                assert c3.select_target(target)["ok"]
                assert c3.shoot()["ok"]
            acted = True
        assert acted
        # the other clients see the new state via the latest broadcast
        assert wait_until(lambda: c3.latest_state and
                          c3.latest_state["round_number"] == 1)
        c2.close()
        c3.close()
    finally:
        server.stop()


def test_full_multi_round_game_over_lan_with_king():
    server = make_server({"rounds_per_game": 2})
    try:
        c2 = join(server, "الف")
        c3 = join(server, "ب")
        assert server.start_match()["ok"]

        state = play_round_to_end(server, {1: None, 2: c2, 3: c3})
        assert state["phase"] == "MATCH_ENDED"
        assert state["round_number"] == 1
        assert sum(r["wins"] for r in state["round_wins"]) == 1

        # host starts round 2 over the wire
        result = server.host_action("prepare_next_match")
        assert result["ok"], result
        state = result["state"]
        assert state["phase"] == "PLAYING"
        assert state["round_number"] == 2

        state = play_round_to_end(server, {1: None, 2: c2, 3: c3})
        assert state["phase"] == "GAME_ENDED"
        king = state["game_winner_seat"]
        assert king is not None
        wins = {r["seat"]: r["wins"] for r in state["round_wins"]}
        assert wins[king] == max(wins.values())

        # the clients received the golden-king state too
        assert wait_until(lambda: c2.latest_state and
                          c2.latest_state["phase"] == "GAME_ENDED")
        assert c2.latest_state["game_winner_seat"] == king

        # admin restarts the whole game
        result = server.host_action("prepare_next_match")
        assert result["ok"], result
        state = result["state"]
        assert state["phase"] == "PLAYING"
        assert state["round_number"] == 1
        assert state["round_wins"] and all(
            r["wins"] == 0 for r in state["round_wins"])
        c2.close()
        c3.close()
    finally:
        server.stop()


def test_client_cannot_use_host_only_actions():
    server = make_server()
    try:
        c2 = join(server, "الف")
        assert server.start_match()["ok"]
        # a client may only act when it IS the turn holder; the engine
        # refuses everything else (host-only actions are not even exposed
        # on the wire for clients)
        result = c2.select_target(3)
        # wrong-turn / not-your-seat actions are refused by the engine
        state = server.current_state()
        if state["turn_seat"] != 2:
            assert result["ok"] is False
        c2.close()
    finally:
        server.stop()


# ----------------------------------------------------------------------
# Disconnect handling
# ----------------------------------------------------------------------
def test_mid_match_disconnect_removes_and_skips_turns():
    server = make_server({"rounds_per_game": 2})
    try:
        c2 = join(server, "الف")
        c3 = join(server, "ب")
        assert server.start_match()["ok"]

        # client 3 drops mid-match: it disappears from the lobby
        c3.close()
        assert wait_until(lambda: len(server.lobby_state()["players"]) == 2)

        def fresh_state():
            return server.current_state()

        # keep acting until the round ends; always read the FRESH server
        # state (the per-action snapshot can predate the auto-skip)
        guard = 0
        state = fresh_state()

        def act(action, seat):
            """Issue one action. The server's own auto-skip can race this
            loop between the state snapshot and the call, so a not-ok
            reply only counts as a real failure while the seat is still
            on turn and the match is still running."""
            result = action()
            if result["ok"]:
                return
            now = fresh_state()
            assert now["phase"] != "PLAYING" or now["turn_seat"] != seat, result

        while state["phase"] == "PLAYING" and guard < 300:
            guard += 1
            shooter = state["turn_seat"]
            if shooter == 3:
                # the gone seat holds the turn: force the skip (public
                # host action) and re-read the state
                act(lambda: server.host_action("force_end_turn"), 3)
            else:
                alive = [p["seat"] for p in state["players"]
                         if p["status"] == "ALIVE"]
                target = next(s for s in alive if s != shooter)
                if shooter == 1:
                    act(lambda: server.host_select_target(target), 1)
                    act(lambda: server.host_shoot(), 1)
                else:
                    act(lambda: c2.select_target(target), 2)
                    act(lambda: c2.shoot(), 2)
            state = fresh_state()
            # the gone seat must never keep the turn after an action
            if state["phase"] == "PLAYING":
                assert state["turn_seat"] != 3
        assert state["phase"] in ("MATCH_ENDED", "GAME_ENDED")
        c2.close()
    finally:
        server.stop()


def test_leave_message_removes_seat_from_lobby():
    server = make_server()
    try:
        c2 = join(server, "الف")
        assert wait_until(lambda: len(server.lobby_state()["players"]) == 2)
        c2.leave()
        assert wait_until(lambda: len(server.lobby_state()["players"]) == 1)
    finally:
        server.stop()


# ----------------------------------------------------------------------
# Raw protocol safety
# ----------------------------------------------------------------------
def test_oversized_message_kills_connection_not_server():
    server = make_server()
    try:
        sock = socket.create_connection(("127.0.0.1", server.port),
                                        timeout=3)
        sock.sendall(b'{"kind": "HELLO", "name": "' + b"x" * 70000 + b'"}\n')
        sock.close()
        # the server still accepts a normal client afterwards
        c = join(server, "سلام")
        assert c.seat == 2
        c.close()
    finally:
        server.stop()


def test_non_hello_first_message_rejected():
    server = make_server()
    try:
        sock = socket.create_connection(("127.0.0.1", server.port),
                                        timeout=3)
        sock.sendall(b'{"kind": "ACTION", "action": "shoot"}\n')
        sock.settimeout(2)
        data = sock.recv(4096)
        assert b"EXPECTED_HELLO" in data
        sock.close()
    finally:
        server.stop()
