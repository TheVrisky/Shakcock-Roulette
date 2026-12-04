"""Authoritative LAN host server.

The host owns the MatchManager through a GameController (same object the
local hotseat mode uses), so all validation and Persian announcements are
identical. Clients send validated actions; the server executes them on
behalf of the client's seat and broadcasts the public state.

Stage 10 adds optional room passwords, read-only spectators, per-player
resume tokens and a reconnect grace period. Every connection still speaks
the same HELLO/WELCOME contract; old HELLO messages that only carry a
name keep working as a passwordless player join.
"""

import hashlib
import hmac
import secrets
import socket
import threading
import time

import config
from bridge.game_controller import GameController
from core import avatars as avatar_catalog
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

ACTIONS = ("select_target", "shoot", "use_item", "shop_pick")
MATCH_PHASES = ("PLAYING", "SHOP", "MATCH_ENDED")


class GameServer:
    """TCP server hosting one lobby and (later) one authoritative match."""

    def __init__(self, host_name, server_name=None, settings=None,
                 host="0.0.0.0", port=None, rng=None, password=None,
                 spectators_enabled=True, max_spectators=None):
        self.host = host
        self.port = config.DEFAULT_SERVER_PORT if port is None else port
        self.server_name = server_name or f"{host_name}'s room"
        self.host_name = host_name
        self.rng = rng
        self._settings = settings
        clean_settings, _errors = config.validate_settings(settings or {})
        self._reconnect_time = int(clean_settings.get(
            "reconnect_time", config.DEFAULT_SETTINGS["reconnect_time"]))
        self._lock = threading.RLock()
        self._running = False
        self._listen_sock = None
        self._accept_thread = None
        self._reaper_thread = None
        self._reaper_stop = threading.Event()

        # Stage 10: room password is stored as salt + SHA-256 digest only.
        self.password_required = bool(str(password or ""))
        self._password_salt = b""
        self._password_digest = ""
        if self.password_required:
            self._password_salt = secrets.token_bytes(16)
            self._password_digest = hashlib.sha256(
                self._password_salt + str(password).encode("utf-8")
            ).hexdigest()

        self.spectators_enabled = bool(spectators_enabled)
        self.max_spectators = (config.MAX_SPECTATORS_DEFAULT
                               if max_spectators is None
                               else max(0, int(max_spectators)))

        self._clients = {}  # addr -> {"conn", "seat", "name", "role", "token"}
        self._lobby = Lobby(host_name, max_spectators=self.max_spectators)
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
            self._reaper_stop.clear()
            self._accept_thread = threading.Thread(
                target=self._accept_loop, name="server-accept", daemon=True)
            self._accept_thread.start()
            self._reaper_thread = threading.Thread(
                target=self._reap_loop, name="server-reaper", daemon=True)
            self._reaper_thread.start()
            return
        raise last_error

    def stop(self):
        """Kick every client, then close the listener."""
        with self._lock:
            self._running = False
        self._reaper_stop.set()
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
        if self._reaper_thread is not None:
            self._reaper_thread.join(timeout=2.0)

    @property
    def info(self):
        """Public room info. The password and its hash are never exposed."""
        return {
            "name": self.server_name,
            "port": self.port,
            "host": self.host,
            "password_required": self.password_required,
            "spectators_enabled": self.spectators_enabled,
            "max_spectators": self.max_spectators,
        }

    def check_password(self, password):
        """Constant-time password check. If no password is set, accept."""
        if not self.password_required:
            return True
        provided = str(password or "")
        digest = hashlib.sha256(
            self._password_salt + provided.encode("utf-8")).hexdigest()
        return hmac.compare_digest(digest, self._password_digest)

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

    def _reap_loop(self):
        while self._running and not self._reaper_stop.wait(0.75):
            try:
                self._reap_disconnected()
            except Exception:  # pragma: no cover - keep the reaper alive
                pass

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

            resume_token = str(message.get("resume_token") or "").strip()
            if resume_token:
                return self._resume_session(conn, addr, resume_token)

            role = str(message.get("role") or "player").strip().lower()
            if role not in ("player", "spectator"):
                self._send(conn, protocol.SERVER_ERROR, {
                    "code": "BAD_ROLE", "message": "unknown connection role"})
                return None

            if role == "spectator" and not self.spectators_enabled:
                self._send(conn, protocol.SERVER_ERROR, {
                    "code": "SPECTATOR_DISABLED",
                    "message": "این اتاق تماشاگر نمی‌پذیرد"})
                return None

            # Room password protects players and spectators alike. The
            # check runs before any name/seat/slot is reserved.
            if self.password_required:
                provided = message.get("password")
                if not provided:
                    self._send(conn, protocol.SERVER_ERROR, {
                        "code": "PASSWORD_REQUIRED",
                        "message": "این اتاق رمز دارد"})
                    return None
                if not self.check_password(provided):
                    self._send(conn, protocol.SERVER_ERROR, {
                        "code": "BAD_PASSWORD",
                        "message": "رمز اتاق درست نیست"})
                    return None

            if role == "spectator":
                try:
                    spectator = self._lobby.add_spectator(name, addr)
                except LobbyError as exc:
                    self._send(conn, protocol.SERVER_ERROR,
                               {"code": exc.code, "message": exc.message})
                    return None
                session = {
                    "conn": conn, "addr": addr, "seat": None,
                    "name": spectator.name, "role": "spectator", "token": None,
                }
                with self._lock:
                    self._clients[addr] = session
                self._send(conn, SERVER_WELCOME, self._welcome_payload(
                    seat=None, role="spectator", token=None))
                self._send_running_state(conn)
                self._broadcast_lobby()
                return session

            try:
                player = self._lobby.add_client(
                    name, addr,
                    avatar=avatar_catalog.normalize(
                        message.get("avatar"), default=None))
            except LobbyError as exc:
                self._send(conn, protocol.SERVER_ERROR,
                           {"code": exc.code, "message": exc.message})
                return None
            session = {
                "conn": conn, "addr": addr, "seat": player.seat,
                "name": player.name, "role": "player", "token": player.token,
            }
            with self._lock:
                self._clients[addr] = session
            self._send(conn, SERVER_WELCOME, self._welcome_payload(
                seat=player.seat, role="player", token=player.token))
            self._send_running_state(conn)
            self._broadcast_lobby()
            return session
        return None

    def _welcome_payload(self, seat, role, token):
        return {
            "seat": seat,
            "role": role,
            "lobby": self._lobby.to_dict(),
            "server": self.info,
            "resume_token": token,
        }

    def _resume_session(self, conn, addr, token):
        """Reconnect an existing player by private resume token."""
        player = self._lobby.player_by_token(token)
        if player is None:
            self._send(conn, protocol.SERVER_ERROR, {
                "code": "RESUME_INVALID", "message": "توکن اتصال مجدد معتبر نیست"})
            return None
        if player.status == "CONNECTED" and player.disconnected_at is None:
            self._send(conn, protocol.SERVER_ERROR, {
                "code": "ALREADY_CONNECTED",
                "message": "این بازیکن از قبل متصل است"})
            return None
        if (player.disconnected_at is not None
                and time.time() - player.disconnected_at > self._reconnect_time):
            self._send(conn, protocol.SERVER_ERROR, {
                "code": "RESUME_EXPIRED",
                "message": "مهلت اتصال مجدد تمام شده است"})
            return None

        old_addr = player.addr
        if old_addr is not None:
            with self._lock:
                self._clients.pop(old_addr, None)
        player.addr = addr
        player.status = "CONNECTED"
        player.disconnected_at = None
        session = {
            "conn": conn, "addr": addr, "seat": player.seat,
            "name": player.name, "role": "player", "token": player.token,
        }
        with self._lock:
            self._clients[addr] = session
        self._send(conn, SERVER_WELCOME, self._welcome_payload(
            seat=player.seat, role="player", token=player.token))
        self._send_running_state(conn)
        self._broadcast_lobby()
        return session

    def _send_running_state(self, conn):
        """After WELCOME, send the live state when a match is in progress."""
        state = self.current_state()
        if state is None or state.get("phase") == "LOBBY":
            return
        self._send(conn, SERVER_STATE, {"state": state})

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
        if session.get("role") != "player":
            self._send(session["conn"], protocol.SERVER_ERROR, {
                "code": "SPECTATOR_READ_ONLY",
                "message": "تماشاگر فقط می‌تواند بازی را تماشا کند"})
            return
        action = message.get("action")
        if action not in ACTIONS:
            self._send(session["conn"], protocol.SERVER_ERROR, {
                "code": "BAD_ACTION", "message": "unknown action"})
            return
        # Every match mutation runs under the server lock: client threads,
        # the host thread and the disconnect/reaper paths all mutate the
        # same GameController and would otherwise interleave (a skip could
        # land between another thread's action and its broadcast).
        with self._lock:
            ctrl = self._ctrl
            if ctrl is None:
                result = None
            elif action == "select_target":
                result = ctrl.select_target(session["seat"],
                                            message.get("target_seat"))
                if result.get("ok"):
                    self._skip_locked(ctrl)
            elif action == "shoot":
                result = ctrl.shoot(session["seat"])
                if result.get("ok"):
                    self._skip_locked(ctrl)
            elif action == "use_item":
                result = ctrl.use_item(session["seat"], message.get("item_id"))
                if result.get("ok"):
                    self._skip_locked(ctrl)
            else:  # shop_pick
                result = ctrl.shop_pick(session["seat"], message.get("item_id"))
                if result.get("ok"):
                    self._skip_locked(ctrl)
        if result is None:
            self._send(session["conn"], protocol.SERVER_ERROR, {
                "code": "NO_MATCH", "message": "no match is running"})
            return
        # The actor gets the full result (including private magnifier info);
        # everyone else only receives the public state broadcast below.
        self._send(session["conn"], SERVER_RESULT, result)
        if result.get("ok"):
            self._broadcast(SERVER_STATE, {"state": result["state"]})
            self._skip_disconnected_turn()

    def _drop_client(self, session):
        """Lobby: remove the seat. During a match: keep the seat reserved
        for ``reconnect_time`` seconds and auto-skip its turns."""
        with self._lock:
            current = self._clients.get(session["addr"])
            if current is session:
                self._clients.pop(session["addr"], None)

        if session.get("role") == "spectator":
            self._lobby.remove_spectator_by_addr(session["addr"])
            self._broadcast_lobby()
            return

        player = self._lobby.player_by_seat(session["seat"])
        if player is None:
            return
        # A reconnected session uses a new addr; ignore the stale socket's
        # cleanup so it cannot mark the fresh connection as disconnected.
        if (player.addr is not None and player.addr != session["addr"]
                and self._clients.get(player.addr) is not None):
            return

        if self._phase() in MATCH_PHASES:
            player.status = "DISCONNECTED"
            player.disconnected_at = time.time()
            self._skip_disconnected_turn()
        else:
            self._lobby.remove_by_seat(player.seat)
        self._broadcast_lobby()

    # ------------------------------------------------------------------
    # Reconnect reaper
    # ------------------------------------------------------------------
    def _phase(self):
        with self._lock:
            ctrl = self._ctrl
        if ctrl is None or ctrl.match is None:
            return "LOBBY"
        return ctrl.match.state.phase.value

    def _reap_disconnected(self, now=None):
        """Expire disconnected seats whose grace period has passed.

        Exposed as a method so tests can pass ``now`` instead of sleeping.
        """
        now = time.time() if now is None else float(now)
        phase = self._phase()
        with self._lock:
            ctrl = self._ctrl

        expired = []
        for player in self._lobby.players():
            if player.kind == "host":
                continue
            if player.status != "DISCONNECTED":
                continue
            if player.disconnected_at is None:
                continue
            if now - player.disconnected_at >= self._reconnect_time:
                expired.append(player)

        state_changed = False
        for player in expired:
            self._lobby.remove_by_seat(player.seat)
            if ctrl is not None and phase in MATCH_PHASES:
                # mutate the match under the server lock so the reaper
                # cannot interleave with an acting client or the skip
                with self._lock:
                    if self._ctrl is not None:
                        self._ctrl.remove_player(player.seat,
                                                 reason="disconnected")
                        state_changed = True

        if expired:
            self._broadcast_lobby()
        if state_changed and ctrl is not None:
            state = ctrl.get_game_state().get("state")
            if state is not None:
                self._broadcast(SERVER_STATE, {"state": state})
        return len(expired)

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
            avatars = {
                player.name: player.avatar
                for player in self._lobby.players()
                if player.avatar
            }
            self._ctrl = GameController(settings=self._settings, rng=self.rng,
                                        events=self._events)
            self._ctrl.mode = "network"
            result = self._ctrl.start_local_match(names, avatars=avatars)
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

    def host_use_item(self, item_id):
        """Host plays from seat 1: consume an inventory item."""
        return self._host_call(lambda ctrl: ctrl.use_item(1, item_id))

    def host_shop_pick(self, item_id):
        """Host plays from seat 1: pick a between-hand shop item."""
        return self._host_call(lambda ctrl: ctrl.shop_pick(1, item_id))

    def host_action(self, action):
        """Run a GameController action for the host seat, then broadcast."""
        handlers = {
            "force_end_turn": lambda ctrl: ctrl.force_end_turn(),
            "prepare_next_match": lambda ctrl: ctrl.prepare_next_match(),
            "open_shop": lambda ctrl: ctrl.open_shop(),
            "finish_shop": lambda ctrl: ctrl.finish_shop(),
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
                self._skip_locked(ctrl)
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
        """While a disconnected seat holds the turn, pass it on (bounded).

        Runs concurrently from the dropped seat's cleanup, acting clients'
        threads and the reaper, so the whole skip is serialized under the
        server lock."""
        with self._lock:
            ctrl = self._ctrl
            if ctrl is None:
                return
            self._skip_locked(ctrl)
            state = ctrl.get_game_state()["state"]
        if state["phase"] == "PLAYING":
            self._broadcast(SERVER_STATE, {"state": state})

    def _skip_locked(self, ctrl):
        """Caller must hold ``self._lock``: pass the turn on while a
        disconnected seat holds it (bounded)."""
        for _ in range(config.MAX_PLAYERS_MAX):
            state = ctrl.get_game_state()["state"]
            if state["phase"] != "PLAYING":
                break
            seat = state["turn_seat"]
            if seat is None:
                break
            player = self._lobby.player_by_seat(seat)
            if player is not None and player.status != "DISCONNECTED":
                break
            ctrl.force_end_turn()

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
