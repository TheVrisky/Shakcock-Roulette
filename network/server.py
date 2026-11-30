"""Authoritative LAN host server.

The host owns the MatchManager through a GameController (same object the
local hotseat mode uses), so all validation and Persian announcements are
identical. Clients send validated actions; the server executes them on
behalf of the client's seat and broadcasts the public state.
"""

import socket
import threading

import config
from bridge.game_controller import GameController
from core.event_manager import EventManager
from network import protocol
from network.lobby import Lobby, LobbyError
from storage import blacklist as blacklist_store
from network.protocol import (
    CLIENT_ACTION,
    CLIENT_HELLO,
    CLIENT_LEAVE,
    MessageBuffer,
    ProtocolError,
    SERVER_KICK,
    SERVER_LOBBY,
    SERVER_RESULT,
    SERVER_STATE,
    SERVER_WELCOME,
)

ACTIONS = ("select_target", "shoot")


class GameServer:
    """TCP server hosting one lobby and (later) one authoritative match."""

    def __init__(self, host_name, server_name=None, settings=None,
                 host="0.0.0.0", port=None, rng=None):
        self.host = host
        self.port = config.DEFAULT_SERVER_PORT if port is None else port
        self.server_name = server_name or f"{host_name}'s room"
        self.host_name = host_name
        self.rng = rng
        self._settings = settings
        self._lock = threading.RLock()
        self._running = False
        self._listen_sock = None
        self._accept_thread = None
        self._clients = {}  # addr -> {"conn", "seat", "name"}
        self._lobby = Lobby(host_name)
        self._events = EventManager()
        self._ctrl = None  # GameController while a match runs

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def start(self):
        """Bind and listen. When the OS hands out a port that still has
        TIME_WAIT connections, retry a few times with a fresh port."""
        last_error = None
        for _ in range(5):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((self.host, self.port))
            except OSError as exc:
                sock.close()
                last_error = exc
                if self.port != 0:
                    raise  # a fixed port must be free; no retry
                continue
            sock.listen(8)
            self._listen_sock = sock
            self.port = sock.getsockname()[1]
            self._running = True
            self._accept_thread = threading.Thread(
                target=self._accept_loop, name="server-accept", daemon=True)
            self._accept_thread.start()
            return
        raise last_error

    def stop(self):
        """Kick every client, then close the listener."""
        with self._lock:
            self._running = False
        self._broadcast(SERVER_KICK, {"reason": "server closed"})
        for session in list(self._clients.values()):
            self._close_conn(session["conn"])
        self._clients.clear()
        if self._listen_sock is not None:
            try:
                self._listen_sock.close()
            except OSError:
                pass
        if self._accept_thread is not None:
            self._accept_thread.join(timeout=2.0)

    @property
    def info(self):
        return {"name": self.server_name, "port": self.port, "host": self.host}

    # ------------------------------------------------------------------
    # Accept loop
    # ------------------------------------------------------------------
    def _accept_loop(self):
        while self._running:
            try:
                conn, addr = self._listen_sock.accept()
            except OSError:
                break
            thread = threading.Thread(
                target=self._handle_client, args=(conn, addr),
                name=f"client-{addr[0]}", daemon=True)
            thread.start()

    # ------------------------------------------------------------------
    # Per-client handling
    # ------------------------------------------------------------------
    def _handle_client(self, conn, addr):
        conn.settimeout(0.5)
        session = None
        buffer = MessageBuffer()
        try:
            while True:
                if session is None:
                    hello = self._expect_hello(conn, addr, buffer)
                    if hello is None:
                        break  # closed or rejected
                    session = hello
                else:
                    try:
                        chunk = conn.recv(4096)
                    except socket.timeout:
                        self._skip_disconnected_turn()
                        continue
                    if not chunk:
                        break  # client disconnected
                    buffer.feed(chunk)
                    for message in buffer.pop_messages():
                        if not self._dispatch(message, session):
                            break
        except (ProtocolError, ConnectionError, OSError):
            pass
        finally:
            if session is not None:
                self._drop_client(session)
            self._close_conn(conn)

    def _expect_hello(self, conn, addr, buffer):
        """Block until the first HELLO; returns a session dict or None."""
        deadline_attempts = 240  # ~2 min with the 0.5s recv timeout
        for _ in range(deadline_attempts):
            try:
                chunk = conn.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                return None
            if not chunk:
                return None
            buffer.feed(chunk)
            messages = buffer.pop_messages()
            if not messages:
                continue
            message = messages[0]
            if message.get("kind") != CLIENT_HELLO:
                self._send(conn, protocol.SERVER_ERROR, {
                    "code": "EXPECTED_HELLO", "message": "say HELLO first"})
                return None
            name = str(message.get("name") or "").strip()
            if blacklist_store.is_blocked(name):
                self._send(conn, protocol.SERVER_ERROR, {
                    "code": "BLACKLISTED",
                    "message": "این نام در بلک‌لیست سرور است"})
                return None
            try:
                player = self._lobby.add_client(message.get("name"), addr)
            except LobbyError as exc:
                self._send(conn, protocol.SERVER_ERROR,
                           {"code": exc.code, "message": exc.message})
                return None
            session = {"conn": conn, "addr": addr,
                       "seat": player.seat, "name": player.name}
            with self._lock:
                self._clients[addr] = session
            self._send(conn, SERVER_WELCOME, {
                "seat": player.seat,
                "lobby": self._lobby.to_dict(),
                "server": self.info,
            })
            self._broadcast_lobby()
            return session
        return None

    def _dispatch(self, message, session):
        """Handle one post-hello message. Returns False on LEAVE."""
        kind = message.get("kind")
        if kind == CLIENT_ACTION:
            self._handle_action(message, session)
        elif kind == CLIENT_LEAVE:
            return False
        elif kind == CLIENT_HELLO:
            self._send(session["conn"], protocol.SERVER_ERROR, {
                "code": "ALREADY_JOINED", "message": "already in the lobby"})
        else:
            self._send(session["conn"], protocol.SERVER_ERROR, {
                "code": "UNKNOWN_KIND", "message": "unsupported message kind"})
        return True

    def _handle_action(self, message, session):
        action = message.get("action")
        if action not in ACTIONS:
            self._send(session["conn"], protocol.SERVER_ERROR, {
                "code": "BAD_ACTION", "message": "unknown action"})
            return
        with self._lock:
            ctrl = self._ctrl
        if ctrl is None:
            self._send(session["conn"], protocol.SERVER_ERROR, {
                "code": "NO_MATCH", "message": "no match is running"})
            return
        if action == "select_target":
            result = ctrl.select_target(session["seat"],
                                        message.get("target_seat"))
        else:
            result = ctrl.shoot(session["seat"])
        self._send(session["conn"], SERVER_RESULT, result)
        if result.get("ok"):
            self._broadcast(SERVER_STATE, {"state": result["state"]})
            self._skip_disconnected_turn()

    def _drop_client(self, session):
        """Lobby: remove the seat. During a match: mark DISCONNECTED and
        auto-skip that seat's turns."""
        with self._lock:
            self._clients.pop(session["addr"], None)
            if self._ctrl is not None:
                player = self._lobby.player_by_seat(session["seat"])
                if player is not None:
                    player.status = "DISCONNECTED"
        removed = self._lobby.remove_by_addr(session["addr"])
        if removed is None:
            player = self._lobby.player_by_seat(session["seat"])
            if player is not None:
                player.status = "DISCONNECTED"
            self._skip_disconnected_turn()
        self._broadcast_lobby()

    @staticmethod
    def _close_conn(conn):
        try:
            conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            conn.close()
        except OSError:
            pass

    # ------------------------------------------------------------------
    # Host-side controls (called from the host UI through the bridge)
    # ------------------------------------------------------------------
    def start_match(self):
        """Start a match with everyone in the lobby, host first (seat 1)."""
        with self._lock:
            if self._ctrl is not None:
                return {"ok": False, "code": "MATCH_RUNNING",
                        "error": "a match is already running"}
            names = self._lobby.names_in_seat_order()
            if len(names) < config.MAX_PLAYERS_MIN:
                return {"ok": False, "code": "BAD_PLAYER_COUNT",
                        "error": "at least 2 players are required"}
            self._ctrl = GameController(settings=self._settings, rng=self.rng,
                                        events=self._events)
            self._ctrl.mode = "network"
            result = self._ctrl.start_local_match(names)
            if not result.get("ok"):
                self._ctrl = None
                return result
            self._broadcast(SERVER_STATE, {"state": result["state"]})
            return result

    def host_select_target(self, target_seat):
        """Host plays from seat 1: first click."""
        return self._host_call(lambda ctrl: ctrl.select_target(1, target_seat))

    def host_shoot(self):
        """Host plays from seat 1: second click (fire)."""
        return self._host_call(lambda ctrl: ctrl.shoot(1))

    def host_action(self, action):
        """Run a GameController action for the host seat, then broadcast."""
        handlers = {
            "force_end_turn": lambda ctrl: ctrl.force_end_turn(),
            "prepare_next_match": lambda ctrl: ctrl.prepare_next_match(),
        }
        if action not in handlers:
            return {"ok": False, "code": "BAD_ACTION",
                    "error": "unknown host action"}
        return self._host_call(handlers[action])

    def _host_call(self, call):
        with self._lock:
            ctrl = self._ctrl
        if ctrl is None:
            return {"ok": False, "code": "NO_MATCH",
                    "error": "no match is running"}
        result = call(ctrl)
        if result.get("ok"):
            self._broadcast(SERVER_STATE, {"state": result["state"]})
            self._skip_disconnected_turn()
        return result

    def current_state(self):
        """Public snapshot for the host UI (lobby or match)."""
        with self._lock:
            ctrl = self._ctrl
        if ctrl is None:
            return None
        return ctrl.get_game_state()["state"]

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _skip_disconnected_turn(self):
        """While a disconnected seat holds the turn, pass it on (bounded)."""
        with self._lock:
            ctrl = self._ctrl
        if ctrl is None:
            return
        for _ in range(config.MAX_PLAYERS_MAX):
            state = ctrl.get_game_state()["state"]
            if state["phase"] != "PLAYING":
                break
            player = self._lobby.player_by_seat(state["turn_seat"])
            if player is not None and player.status != "DISCONNECTED":
                break
            ctrl.force_end_turn()
        with self._lock:
            if ctrl.get_game_state()["state"]["phase"] == "PLAYING":
                self._broadcast(SERVER_STATE,
                                {"state": ctrl.get_game_state()["state"]})

    def _broadcast_lobby(self):
        self._broadcast(SERVER_LOBBY, {"lobby": self._lobby.to_dict()})

    def _send(self, conn, kind, payload):
        message = dict(payload)
        message["kind"] = kind
        try:
            conn.sendall(protocol.encode(message))
        except OSError:
            pass  # the recv loop notices dead sockets and cleans up

    def _broadcast(self, kind, payload):
        message = dict(payload)
        message["kind"] = kind
        data = protocol.encode(message)
        for session in list(self._clients.values()):
            try:
                session["conn"].sendall(data)
            except OSError:
                pass

    # ------------------------------------------------------------------
    def lobby_state(self):
        return self._lobby.to_dict()
