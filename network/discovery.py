"""UDP auto-discovery for the LAN stage.

The host announces its server by broadcasting a small JSON packet every
second; clients listen and keep a pruned list of live servers. The
address/port targets are injectable so tests can run on loopback.
"""

import json
import socket
import threading
import time

import config

DISCOVERY_MAGIC = "shakcock-roulette"


class DiscoveryAnnouncer:
    """Broadcasts the host server's presence until stopped."""

    SAFE_META_KEYS = ("password_required", "spectators_enabled",
                      "max_players", "max_spectators")

    def __init__(self, server_name, server_port, interval=None,
                 target=None, bind_host="0.0.0.0", meta=None):
        self.server_name = server_name
        self.server_port = server_port
        self.interval = interval or config.DISCOVERY_BROADCAST_INTERVAL
        self.target = target or "<broadcast>"
        self.bind_host = bind_host
        self.meta = dict(meta or {})
        self._sock = None
        self._thread = None
        self._running = False

    def build_payload(self):
        """Public announcement payload. Never includes the room password."""
        payload = {
            "magic": DISCOVERY_MAGIC,
            "name": self.server_name,
            "port": self.server_port,
        }
        for key in self.SAFE_META_KEYS:
            if key in self.meta:
                payload[key] = self.meta[key]
        return payload

    def start(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:
            self._sock.bind((self.bind_host, 0))
        except OSError:
            pass  # binding is best-effort; sending works without it
        self._running = True
        self._thread = threading.Thread(
            target=self._run, name="discovery-announcer", daemon=True)
        self._thread.start()

    def _run(self):
        payload = json.dumps(self.build_payload()).encode("utf-8")
        while self._running:
            try:
                self._sock.sendto(payload, (self.target, config.DISCOVERY_PORT))
            except OSError:
                pass  # network down / no route: keep announcing
            time.sleep(self.interval)

    def stop(self):
        self._running = False
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)


class DiscoveryListener:
    """Listens for announcements and keeps a pruned list of live servers."""

    STALE_AFTER = 3.5  # seconds without an announcement before pruning

    def __init__(self, bind_host="0.0.0.0", port=None):
        self.bind_host = bind_host
        self.port = port or config.DISCOVERY_PORT
        self._sock = None
        self._thread = None
        self._running = False
        self._lock = threading.Lock()
        self._servers = {}  # (ip, port) -> {"name","port","ip","last_seen"}

    def start(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self._sock.bind((self.bind_host, self.port))
        except OSError as exc:
            self._sock.close()
            raise OSError(
                f"cannot bind discovery port {self.port}: {exc}") from exc
        self._sock.settimeout(0.3)
        self._running = True
        self._thread = threading.Thread(
            target=self._run, name="discovery-listener", daemon=True)
        self._thread.start()

    def _run(self):
        while self._running:
            try:
                data, addr = self._sock.recvfrom(2048)
            except socket.timeout:
                self._prune()
                continue
            except OSError:
                break
            try:
                info = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if not isinstance(info, dict) or info.get("magic") != DISCOVERY_MAGIC:
                continue
            key = (addr[0], int(info.get("port", 0)))
            entry = {
                "name": str(info.get("name", "?")),
                "port": key[1],
                "ip": key[0],
                "last_seen": time.time(),
            }
            # Stage 10: safe room flags for lock/spectator badges.
            if "password_required" in info:
                entry["password_required"] = bool(info.get("password_required"))
            if "spectators_enabled" in info:
                entry["spectators_enabled"] = bool(info.get("spectators_enabled"))
            if "max_players" in info:
                try:
                    entry["max_players"] = int(info.get("max_players"))
                except (TypeError, ValueError):
                    pass
            if "max_spectators" in info:
                try:
                    entry["max_spectators"] = int(info.get("max_spectators"))
                except (TypeError, ValueError):
                    pass
            with self._lock:
                self._servers[key] = entry
            self._prune()

    def _prune(self):
        cutoff = time.time() - self.STALE_AFTER
        with self._lock:
            stale = [k for k, v in self._servers.items()
                     if v["last_seen"] < cutoff]
            for key in stale:
                del self._servers[key]

    def discovered(self):
        """Current live servers, newest announcement first."""
        self._prune()
        with self._lock:
            servers = list(self._servers.values())
        servers.sort(key=lambda s: s["last_seen"], reverse=True)
        for server in servers:
            server["last_seen"] = round(server["last_seen"], 1)
        return servers

    def stop(self):
        self._running = False
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
