"""Lobby: player list management shared by the host server."""

import threading

import config


class LobbyError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class LobbyPlayer:
    """One seat in the lobby. The host occupies seat 1 before any socket
    client joins."""

    def __init__(self, seat, name, kind, addr=None):
        self.seat = seat
        self.name = name
        self.kind = kind          # "host" | "client"
        self.addr = addr          # socket address or None for the host
        self.status = "CONNECTED"  # CONNECTED | DISCONNECTED

    def to_dict(self):
        return {
            "seat": self.seat,
            "name": self.name,
            "kind": self.kind,
            "status": self.status,
        }


class Lobby:
    """Thread-safe seat assignment: host is seat 1, join order decides the
    rest. Duplicate names and overfull lobbies are rejected."""

    def __init__(self, host_name, max_players=config.MAX_PLAYERS_MAX):
        self._lock = threading.RLock()
        self._players = [LobbyPlayer(1, str(host_name), "host")]
        self._max = max_players

    # ------------------------------------------------------------------
    def add_client(self, name, addr):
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
            player = LobbyPlayer(len(self._players) + 1, name, "client", addr)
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

    # ------------------------------------------------------------------
    def players(self):
        with self._lock:
            return list(self._players)

    def player_by_seat(self, seat):
        with self._lock:
            for player in self._players:
                if player.seat == seat:
                    return player
            return None

    def is_full(self):
        with self._lock:
            return len(self._players) >= self._max

    def names_in_seat_order(self):
        with self._lock:
            return [p.name for p in self._players]

    def to_dict(self):
        with self._lock:
            return {
                "players": [p.to_dict() for p in self._players],
                "max_players": self._max,
                "min_players": config.MAX_PLAYERS_MIN,
            }
