"""LAN client: connects to a host, mirrors the GameController contract.

Requests are synchronous from the caller's perspective: `request()` sends
an ACTION and waits for the server's RESULT, returning the same
{"ok", "state"/"result"/"code"} shape the local GameController produces,
so the frontend needs no special handling for network matches.

Stage 10: the client keeps its role (player/spectator), optional room
password, avatar and private resume token, and can reconnect to the same
seat after a temporary network drop.
"""

import socket
import threading

from network import protocol
from network.protocol import (
    CLIENT_ACTION,
    CLIENT_HELLO,
    CLIENT_LEAVE,
    MessageBuffer,
    ProtocolError,
    SERVER_ERROR,
    SERVER_KICK,
    SERVER_LOBBY,
    SERVER_RESULT,
    SERVER_STATE,
    SERVER_WELCOME,
)

_UNSET = object()


class ClientError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class GameClient:
    """One connected player. Callbacks (optional) fire on the recv thread."""

    def __init__(self, name, on_state=None, on_lobby=None,
                 on_error=None, on_kicked=None, on_disconnected=None,
                 role="player", password=None, avatar=None):
        self.name = name
        self.on_state = on_state
        self.on_lobby = on_lobby
        self.on_error = on_error
        self.on_kicked = on_kicked
        self.on_disconnected = on_disconnected
        self.seat = None
        self.role = role or "player"
        self.latest_state = None
        self.lobby = None
        self.server_info = None
        self.password = password
        self.avatar = avatar
        self.resume_token = None
        self.host = None
        self.port = None
        self._sock = None
        self._lock = threading.Lock()
        self._result_event = threading.Event()
        self._last_result = None
        self._last_error = None
        self._running = False
        self._suppress_disconnect = False
        self._recv_thread = None

    @property
    def is_connected(self):
        return bool(self._running and self._sock is not None)

    # ------------------------------------------------------------------
    def connect(self, host, port, timeout=5.0, password=_UNSET, role=None,
                resume_token=None, avatar=_UNSET):
        """Connect + HELLO + wait for WELCOME. Raises ClientError when the
        server rejects the join or the connection fails."""
        self.host = str(host)
        self.port = int(port)
        if password is not _UNSET:
            self.password = password
        if role is not None:
            self.role = role
        if avatar is not _UNSET:
            self.avatar = avatar
        if resume_token is not None:
            self.resume_token = resume_token
        self._suppress_disconnect = False

        try:
            self._sock = socket.create_connection(
                (self.host, self.port), timeout=timeout)
        except OSError as exc:
            raise ClientError("CONNECT_FAILED", str(exc)) from exc
        self._send(CLIENT_HELLO, {
            "name": self.name,
            "password": self.password,
            "role": self.role,
            "resume_token": self.resume_token,
            "avatar": self.avatar,
        })
        self._sock.settimeout(timeout)
        buffer = MessageBuffer()
        while True:
            try:
                chunk = self._sock.recv(4096)
            except (socket.timeout, OSError) as exc:
                raise ClientError("CONNECT_FAILED",
                                  "no response from server") from exc
            if not chunk:
                raise ClientError("CONNECT_FAILED", "server closed connection")
            buffer.feed(chunk)
            messages = buffer.pop_messages()
            if not messages:
                continue
            message = messages[0]
            if message["kind"] == SERVER_ERROR:
                self._close_socket()
                raise ClientError(message.get("code", "REJECTED"),
                                  message.get("message", "rejected"))
            if message["kind"] == SERVER_WELCOME:
                self.seat = message.get("seat")
                self.role = message.get("role", self.role)
                self.lobby = message["lobby"]
                self.server_info = message["server"]
                self.resume_token = message.get("resume_token") \
                    or self.resume_token
                self._start_recv(buffer, messages[1:])
                return {"seat": self.seat, "role": self.role,
                        "lobby": self.lobby, "server": self.server_info,
                        "resume_token": self.resume_token}
            # anything else before WELCOME is a protocol violation
            raise ClientError("PROTOCOL", "unexpected first message")

    def reconnect(self, timeout=5.0):
        """Reconnect to the same seat using the stored resume token.

        Raises ClientError with RESUME_INVALID / RESUME_EXPIRED /
        ALREADY_CONNECTED when the server refuses the token.
        """
        token = self.resume_token
        if not token:
            raise ClientError("RESUME_INVALID", "no resume token available")
        if not self.host or not self.port:
            raise ClientError("CONNECT_FAILED", "no previous server address")
        self._suppress_disconnect = True
        try:
            self.close()
            return self.connect(
                self.host, self.port, timeout=timeout,
                password=self.password, role=self.role,
                resume_token=token, avatar=self.avatar,
            )
        finally:
            self._suppress_disconnect = False

    def _start_recv(self, buffer, pending):
        self._running = True
        self._recv_thread = threading.Thread(
            target=self._recv_loop, args=(buffer, pending),
            name="client-recv", daemon=True)
        self._recv_thread.start()

    # ------------------------------------------------------------------
    def _recv_loop(self, buffer, pending):
        # Capture the socket once: close() may set self._sock to None from
        # another thread while this loop is running.
        sock = self._sock
        if sock is None:
            self._running = False
            return
        try:
            sock.settimeout(0.5)
        except OSError:  # closed between thread start and this line
            self._running = False
            return
        for message in pending:
            self._handle(message)
        while self._running:
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            if not chunk:
                break
            try:
                buffer.feed(chunk)
            except ProtocolError:
                break
            try:
                for message in buffer.pop_messages():
                    self._handle(message)
            except ProtocolError:
                break
        self._running = False
        if self.on_disconnected is not None and not self._suppress_disconnect:
            self.on_disconnected()

    def _handle(self, message):
        kind = message["kind"]
        if kind == SERVER_STATE:
            self.latest_state = message["state"]
            if self.on_state is not None:
                self.on_state(message["state"])
        elif kind == SERVER_LOBBY:
            self.lobby = message["lobby"]
            if self.on_lobby is not None:
                self.on_lobby(message["lobby"])
        elif kind == SERVER_RESULT:
            self._last_result = message
            self._last_error = None if message.get("ok") else message
            self._result_event.set()
        elif kind == SERVER_ERROR:
            self._last_result = {"ok": False, "code": message.get("code"),
                                 "error": message.get("message")}
            self._last_error = self._last_result
            self._result_event.set()
            if self.on_error is not None:
                self.on_error(message.get("code"), message.get("message"))
        elif kind == SERVER_KICK:
            self._running = False
            if self.on_kicked is not None:
                self.on_kicked(message.get("reason", ""))
        # SERVER_WELCOME after connect: ignore (already handled)

    # ------------------------------------------------------------------
    def request(self, action, target_seat=None, item_id=_UNSET, timeout=5.0):
        """Send an ACTION and wait for the server's RESULT."""
        if self.role == "spectator":
            return {"ok": False, "code": "SPECTATOR_READ_ONLY",
                    "error": "spectators can only watch"}
        payload = {"action": action}
        if target_seat is not None:
            payload["target_seat"] = target_seat
        if item_id is not _UNSET:
            payload["item_id"] = item_id
        with self._lock:
            self._last_result = None
            self._last_error = None
            self._result_event.clear()
            if not self._running:
                return {"ok": False, "code": "DISCONNECTED",
                        "error": "not connected to a server"}
            self._send(CLIENT_ACTION, payload)
        if not self._result_event.wait(timeout):
            return {"ok": False, "code": "TIMEOUT",
                    "error": "no response from server"}
        return self._last_result or {"ok": False, "code": "UNKNOWN",
                                     "error": "no result"}

    def select_target(self, target_seat):
        return self.request("select_target", target_seat=target_seat)

    def shoot(self):
        return self.request("shoot")

    def use_item(self, item_id):
        return self.request("use_item", item_id=item_id)

    def shop_pick(self, item_id):
        # None means "pass" in the between-hand shop.
        return self.request("shop_pick", item_id=item_id)

    def leave(self):
        """Politely leave the lobby (server drops the seat)."""
        if self._sock is not None and self._running:
            self._send(CLIENT_LEAVE, {})
        self.close()

    def close(self):
        self._running = False
        self._close_socket()
        if self._recv_thread is not None:
            self._recv_thread.join(timeout=2.0)
            self._recv_thread = None

    def _close_socket(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    # ------------------------------------------------------------------
    def _send(self, kind, payload):
        message = dict(payload)
        message["kind"] = kind
        if self._sock is None:
            return
        try:
            self._sock.sendall(protocol.encode(message))
        except OSError:
            pass
