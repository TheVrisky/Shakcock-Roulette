"""Lobby: player and spectator list management shared by the host server.

Stage 10 adds spectators (read-only viewers without a seat) plus a private
resume token per player for reconnection. Tokens are never exposed through
``to_dict()``; only the owner receives its token in WELCOME.
"""

import secrets
import threading

import config

_FA_DIGITS = "۰۱۲۳۴۵۶۷۸۹"


def _fa_number(value):
    return str(value).translate(str.maketrans("0123456789", _FA_DIGITS))


class LobbyError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class LobbyPlayer:
    """One seat in the lobby. The host occupies seat 1 before any socket
    client joins."""

    def __init__(self, seat, name, kind, addr=None, avatar=None, token=None):
        self.seat = seat
        self.name = name
        self.kind = kind          # "host" | "client"
        self.addr = addr          # socket address or None for the host
        self.status = "CONNECTED"  # CONNECTED | DISCONNECTED
        self.avatar = avatar
        self.token = token        # stage 10: private reconnect token
        self.disconnected_at = None

    def to_dict(self):
        # The token stays private: never include it in lobby broadcasts.
        return {
            "seat": self.seat,
            "name": self.name,
            "kind": self.kind,
            "status": self.status,
            "avatar": self.avatar,
        }


class LobbySpectator:
    """A read-only viewer. Spectators never get a seat or a resume token."""

    def __init__(self, name, addr=None):
        self.name = name
        self.addr = addr
        self.status = "CONNECTED"

    def to_dict(self):
        return {"name": self.name, "status": self.status}


class Lobby:
    """Thread-safe seat assignment: host is seat 1, join order decides the
    rest. Duplicate names and overfull lobbies are rejected. Spectators
    live in a separate list and never enter the match."""

    def __init__(self, host_name, max_players=config.MAX_PLAYERS_MAX,
                 max_spectators=config.MAX_SPECTATORS_DEFAULT):
        self._lock = threading.RLock()
        self._players = [LobbyPlayer(1, str(host_name), "host")]
        self._spectators = []
        self._max = int(max_players)
        self._max_spectators = int(max_spectators)

    # ------------------------------------------------------------------
    def add_client(self, name, addr, avatar=None, token=None):
        """Assign the next free seat to a client; raises LobbyError on
        BAD_NAME / NAME_TAKEN / LOBBY_FULL."""
        name = str(name or "").strip()
        with self._lock:
            if not (1 <= len(name) <= 20):
                raise LobbyError("BAD_NAME", "player name must be 1-20 characters")
            if any(p.name == name for p in self._players):
                raise LobbyError("NAME_TAKEN", "this name is already taken")
            if len(self._players) >= self._max:
                raise LobbyError("LOBBY_FULL", "the lobby is full")
            used = {p.seat for p in self._players}
            seat = next(
                (s for s in range(2, self._max + 1) if s not in used),
                len(self._players) + 1,
            )
            player = LobbyPlayer(
                seat, name, "client", addr, avatar=avatar,
                token=token or secrets.token_urlsafe(24),
            )
            self._players.append(player)
            return player

    def remove_by_addr(self, addr):
        """Drop a client from the lobby. Returns the removed player or None."""
        with self._lock:
            for player in self._players:
                if player.kind == "client" and player.addr == addr:
                    self._players.remove(player)
                    return player
            return None

    def remove_by_seat(self, seat):
        """Drop the player seated at ``seat`` (host seat 1 is kept)."""
        seat = int(seat)
        with self._lock:
            for player in self._players:
                if player.seat == seat and player.kind != "host":
                    self._players.remove(player)
                    return player
            return None

    def player_by_token(self, token):
        token = str(token or "")
        if not token:
            return None
        with self._lock:
            for player in self._players:
                if player.kind == "client" and player.token == token:
                    return player
            return None

    # ------------------------------------------------------------------
    def add_spectator(self, name, addr):
        """Add a read-only viewer. Duplicate viewer names get a suffix."""
        name = str(name or "").strip()
        with self._lock:
            if not (1 <= len(name) <= 20):
                raise LobbyError("BAD_NAME", "spectator name must be 1-20 characters")
            if len(self._spectators) >= self._max_spectators:
                raise LobbyError("SPECTATOR_FULL", "the spectator list is full")
            name = self._unique_spectator_name(name)
            spectator = LobbySpectator(name, addr)
            self._spectators.append(spectator)
            return spectator

    def _unique_spectator_name(self, name):
        taken = {s.name for s in self._spectators}
        if name not in taken:
            return name
        base = name
        counter = 2
        while True:
            suffix = " " + _fa_number(counter)
            candidate = base[:max(1, 20 - len(suffix))] + suffix
            if candidate not in taken:
                return candidate
            counter += 1

    def remove_spectator_by_addr(self, addr):
        with self._lock:
            for spectator in self._spectators:
                if spectator.addr == addr:
                    self._spectators.remove(spectator)
                    return spectator
            return None

    # ------------------------------------------------------------------
    def players(self):
        with self._lock:
            return list(self._players)

    def spectators(self):
        with self._lock:
            return list(self._spectators)

    def spectator_count(self):
        with self._lock:
            return len(self._spectators)

    def player_by_seat(self, seat):
        with self._lock:
            for player in self._players:
                if player.seat == seat:
                    return player
            return None

    def spectator_by_addr(self, addr):
        with self._lock:
            for spectator in self._spectators:
                if spectator.addr == addr:
                    return spectator
            return None

    def is_full(self):
        with self._lock:
            return len(self._players) >= self._max

    def names_in_seat_order(self):
        """Only real players. Spectators must never enter the engine."""
        with self._lock:
            return [p.name for p in sorted(self._players,
                                           key=lambda p: p.seat)]

    def to_dict(self):
        with self._lock:
            return {
                "players": [p.to_dict() for p in self._players],
                "spectators": [s.to_dict() for s in self._spectators],
                "max_players": self._max,
                "min_players": config.MAX_PLAYERS_MIN,
                "max_spectators": self._max_spectators,
            }
