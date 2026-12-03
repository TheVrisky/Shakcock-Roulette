"""PyWebView JavaScript bridge API.

The frontend calls these methods via `window.pywebview.api.<method>()`.
Every method returns a JSON-serializable dict so the JS side can handle
results uniformly. Game logic never lives here: this layer only exposes
local app services (settings, app info, window control) to the UI.

Stage 4: the bridge now has a role — "local" (hotseat GameController),
"host" (LAN server) or "client" (LAN client). Game actions are routed to
the active role; all roles speak the same {"ok", "state"/"code"} contract.
"""

import platform
import sys

import config
from bridge.game_controller import GameController
from bridge.tst_room import TestRoom, TestRoomError
from network.client import ClientError, GameClient
from network.discovery import DiscoveryAnnouncer, DiscoveryListener
from network.server import GameServer
from storage import blacklist as blacklist_store
from storage import history as history_store
from storage import scores as scores_store
from storage import settings as settings_store


class ShakcockApi:
    """Exposed to JavaScript as window.pywebview.api."""

    def __init__(self):
        # Private on purpose: pywebview walks every public attribute of the
        # js_api object, and a public "window" attribute makes it recurse
        # into the WinForms native handle forever on Windows
        # ("AccessibilityObject.Bounds.Empty.Empty... recursion"). See
        # https://github.com/r0x0r/pywebview/issues/1815 — underscore-prefixed
        # attributes are ignored by the bridge.
        self._window = None  # assigned by main.py after window creation
        self.game = GameController()  # local match session (stage 3)
        self._role = "local"          # "local" | "host" | "client"
        self._server = None
        self._announcer = None
        self._listener = None
        self._client = None
        self._test_room = None  # active test room (bots), stage 5

    # ------------------------------------------------------------------
    # App info
    # ------------------------------------------------------------------
    def get_app_info(self):
        return {
            "ok": True,
            "name": config.APP_NAME,
            "version": config.APP_VERSION,
            "python": sys.version.split()[0],
            "platform": platform.system(),
        }

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------
    def get_settings(self):
        try:
            return {"ok": True, "settings": settings_store.load_settings()}
        except Exception as exc:  # pragma: no cover - defensive
            return {"ok": False, "error": str(exc), "settings": dict(config.DEFAULT_SETTINGS)}

    def save_settings(self, settings):
        clean, errors = settings_store.save_settings(settings or {})
        return {"ok": not errors, "errors": errors, "settings": clean}

    # ------------------------------------------------------------------
    # Window control
    # ------------------------------------------------------------------
    def quit_app(self):
        self._teardown_network()
        if self._window is not None:
            self._window.destroy()
        return {"ok": True}

    # ------------------------------------------------------------------
    # Local game (stage 3, hotseat)
    # ------------------------------------------------------------------
    def start_local_match(self, names):
        """Start a local match with the given player names (2..8)."""
        if self._role != "local":
            return {"ok": False, "code": "WRONG_ROLE",
                    "error": "a network session is active"}
        self._test_room = None  # leaving the test room if one was active
        return self.game.start_local_match(names)

    # ------------------------------------------------------------------
    # Test room (stage 5): 1 human + bots on the remaining seats
    # ------------------------------------------------------------------
    def start_test_room(self, player_name, bot_count):
        """Start a test match: the human plus bots that play automatically.

        Uses the very same engine, rules, announcements and UI contract as
        normal matches; only the other seats are played by bots.
        """
        if self._role != "local":
            return {"ok": False, "code": "WRONG_ROLE",
                    "error": "a network session is active"}
        try:
            room = TestRoom()
            result = room.start(player_name, bot_count)
        except TestRoomError as exc:
            return {"ok": False, "code": exc.code, "error": exc.message}
        except Exception as exc:  # pragma: no cover - defensive
            return {"ok": False, "code": "INTERNAL", "error": str(exc)}
        if result.get("ok"):
            self._test_room = room
        return result

    def test_room_step(self):
        """Perform exactly ONE bot action in the active test room.

        The UI calls this repeatedly (with a visible pause between calls)
        so every bot turn is shown slowly instead of resolving instantly.
        """
        if self._test_room is None:
            return {"ok": False, "code": "NO_TEST_ROOM",
                    "error": "no active test room", "acted": False}
        try:
            return self._test_room.bot_step()
        except Exception as exc:  # pragma: no cover - defensive
            return {"ok": False, "code": "INTERNAL", "acted": False,
                    "error": str(exc)}

    # ------------------------------------------------------------------
    # Host: LAN server (stage 4)
    # ------------------------------------------------------------------
    def host_create_server(self, host_name, server_name=None, port=None):
        """Start a LAN server + UDP announcer. The host is seat 1.

        port=None uses the default port; port=0 lets the OS pick a free one.
        """
        self._teardown_network()
        host_name = str(host_name or "").strip() or "میزبان"
        clean, _errors = settings_store.load_settings(), None
        server = GameServer(
            host_name=host_name,
            server_name=(server_name or "").strip() or f"اتاق {host_name}",
            settings=clean,
            port=port,
        )
        try:
            server.start()
        except OSError as exc:
            return {"ok": False, "code": "SERVER_START_FAILED",
                    "error": str(exc)}
        self._server = server
        self._role = "host"
        self._announcer = DiscoveryAnnouncer(server.server_name, server.port)
        self._announcer.start()
        return {"ok": True, "server": server.info,
                "lobby": server.lobby_state()}

    def host_start_match(self):
        if self._server is None:
            return {"ok": False, "code": "NO_SERVER", "error": "no server"}
        return self._server.start_match()

    def host_force_end_turn(self):
        if self._server is None:
            return {"ok": False, "code": "NO_SERVER", "error": "no server"}
        return self._server.host_action("force_end_turn")

    def host_prepare_next_match(self):
        if self._server is None:
            return {"ok": False, "code": "NO_SERVER", "error": "no server"}
        return self._server.host_action("prepare_next_match")

    def host_stop_server(self):
        self._teardown_network()
        return {"ok": True}

    # ------------------------------------------------------------------
    # Discovery + joining (stage 4)
    # ------------------------------------------------------------------
    def discovery_start(self):
        """Begin listening for LAN server announcements."""
        if self._listener is not None:
            return {"ok": True, "servers": self._listener.discovered()}
        self._listener = DiscoveryListener()
        try:
            self._listener.start()
        except OSError as exc:
            self._listener = None
            return {"ok": False, "code": "DISCOVERY_FAILED", "error": str(exc)}
        return {"ok": True, "servers": []}

    def discovery_stop(self):
        if self._listener is not None:
            self._listener.stop()
            self._listener = None
        return {"ok": True}

    def get_discovered_servers(self):
        if self._listener is None:
            return {"ok": True, "servers": [], "listening": False}
        return {"ok": True, "servers": self._listener.discovered(),
                "listening": True}

    def join_server(self, address, port, player_name):
        """Connect to a LAN server as a client player."""
        self._teardown_network()
        client = GameClient(name=str(player_name or "").strip())
        try:
            welcome = client.connect(str(address).strip(), int(port))
        except (ClientError, ValueError) as exc:
            client.close()
            code = getattr(exc, "code", "CONNECT_FAILED")
            message = getattr(exc, "message", str(exc))
            return {"ok": False, "code": code, "error": message}
        self._client = client
        self._role = "client"
        return {"ok": True, "welcome": welcome}

    def leave_server(self):
        """Disconnect from / shut down the current network session."""
        self._teardown_network()
        return {"ok": True}

    # ------------------------------------------------------------------
    # Match history (stage 5)
    # ------------------------------------------------------------------
    def get_match_history(self, limit=50):
        try:
            records = history_store.load_history(limit=limit)
        except Exception as exc:  # pragma: no cover - defensive
            return {"ok": False, "error": str(exc), "records": []}
        return {"ok": True, "records": records}

    def clear_match_history(self):
        try:
            history_store.clear()
        except Exception as exc:  # pragma: no cover - defensive
            return {"ok": False, "error": str(exc)}
        return {"ok": True}

    # ------------------------------------------------------------------
    # Blacklist (stage 5)
    # ------------------------------------------------------------------
    def get_blacklist(self):
        try:
            return {"ok": True, "blacklist": blacklist_store.load_blacklist()}
        except Exception as exc:  # pragma: no cover - defensive
            return {"ok": False, "error": str(exc), "blacklist": []}

    def blacklist_add(self, name):
        entries, error = blacklist_store.add(name)
        return {"ok": error is None, "error": error, "blacklist": entries}

    def blacklist_remove(self, name):
        try:
            entries = blacklist_store.remove(name)
        except Exception as exc:  # pragma: no cover - defensive
            return {"ok": False, "error": str(exc), "blacklist": []}
        return {"ok": True, "blacklist": entries}

    # ------------------------------------------------------------------
    # Scoreboard + player-ID management (stage 7)
    # ------------------------------------------------------------------
    def get_scoreboard(self):
        try:
            return {"ok": True, "scores": scores_store.load_scores()}
        except Exception as exc:  # pragma: no cover - defensive
            return {"ok": False, "error": str(exc), "scores": {"players": {}}}

    def player_id_add(self, name):
        scores, error = scores_store.add_player(name)
        return {"ok": error is None, "error": error, "scores": scores}

    def player_id_rename(self, old_name, new_name):
        scores, error = scores_store.rename_player(old_name, new_name)
        return {"ok": error is None, "error": error, "scores": scores}

    def player_id_remove(self, name):
        scores, error = scores_store.remove_player(name)
        return {"ok": error is None, "error": error, "scores": scores}

    def reset_scores(self):
        """Zero all win/loss stats (IDs are kept)."""
        try:
            data = scores_store.reset_scores()
            return {"ok": True, "players": data["players"]}
        except Exception as exc:  # pragma: no cover - defensive
            return {"ok": False, "error": str(exc)}

    def list_player_ids(self):
        """IDs for the join/create-server/test-room dropdowns."""
        try:
            return {"ok": True, "names": scores_store.player_names()}
        except Exception as exc:  # pragma: no cover - defensive
            return {"ok": False, "error": str(exc), "names": []}

    # ------------------------------------------------------------------
    # Lobby + status (works for every role)
    # ------------------------------------------------------------------
    def get_lobby(self):
        if self._role == "host" and self._server is not None:
            return {
                "ok": True,
                "role": "host",
                "server": self._server.info,
                "lobby": self._server.lobby_state(),
                "state": self._server.current_state(),
            }
        if self._role == "client" and self._client is not None:
            return {
                "ok": True,
                "role": "client",
                "seat": self._client.seat,
                "server": self._client.server_info,
                "lobby": self._client.lobby,
                "state": self._client.latest_state,
            }
        return {"ok": True, "role": "local",
                "server": None, "lobby": {"players": []}, "state": None}

    # ------------------------------------------------------------------
    # Game actions — routed to the active role
    # ------------------------------------------------------------------
    def get_game_state(self):
        if self._role == "host" and self._server is not None:
            state = self._server.current_state()
            if state is None:
                return {"ok": True, "state": _lobby_like_state()}
            return {"ok": True, "state": state}
        if self._role == "client" and self._client is not None:
            state = self._client.latest_state or _lobby_like_state()
            return {"ok": True, "state": state}
        if self._test_room is not None:
            return self._test_room.get_game_state()
        return self.game.get_game_state()

    def select_target(self, shooter_seat, target_seat):
        if self._role == "client":
            return self._client.select_target(target_seat)
        if self._role == "host":
            # the host plays from seat 1; validate the request seat first
            if int(shooter_seat) != 1:
                return {"ok": False, "code": "NOT_YOUR_TURN",
                        "error": "the host acts from seat 1"}
            return self._server.host_select_target(target_seat)
        if self._test_room is not None:
            return self._test_room.select_target(target_seat)
        return self.game.select_target(shooter_seat, target_seat)

    def shoot(self, shooter_seat):
        if self._role == "client":
            return self._client.shoot()
        if self._role == "host":
            if int(shooter_seat) != 1:
                return {"ok": False, "code": "NOT_YOUR_TURN",
                        "error": "the host acts from seat 1"}
            return self._server.host_shoot()
        if self._test_room is not None:
            return self._test_room.shoot()
        return self.game.shoot(shooter_seat)

    def force_end_turn(self):
        if self._role == "host":
            return self._server.host_action("force_end_turn")
        if self._role == "client":
            return {"ok": False, "code": "NOT_ALLOWED",
                    "error": "only the host can end turns"}
        if self._test_room is not None:
            return self._test_room.force_end_turn()
        return self.game.force_end_turn()

    def prepare_next_match(self):
        if self._role == "host":
            return self._server.host_action("prepare_next_match")
        if self._role == "client":
            return {"ok": False, "code": "NOT_ALLOWED",
                    "error": "only the host starts the next match"}
        if self._test_room is not None:
            return self._test_room.prepare_next_match()
        return self.game.prepare_next_match()

    def reset_game(self):
        """Leave the current game page. Network sessions end entirely."""
        if self._role in ("host", "client"):
            self._teardown_network()
            return {"ok": True, "state": _lobby_like_state()}
        if self._test_room is not None:
            result = self._test_room.reset()
            self._test_room = None
            return result
        return self.game.reset_game()

    # ------------------------------------------------------------------
    def _teardown_network(self):
        """Stop every network component and return to local mode."""
        if self._client is not None:
            self._client.leave()
            self._client = None
        if self._announcer is not None:
            self._announcer.stop()
            self._announcer = None
        if self._server is not None:
            self._server.stop()
            self._server = None
        if self._listener is not None:
            self._listener.stop()
            self._listener = None
        self._role = "local"


def _lobby_like_state():
    """Lobby-phase placeholder shaped like a public game state."""
    return {
        "phase": "LOBBY", "players": [], "turn_seat": None,
        "target_seat": None, "starter_seat": None, "winner_seat": None,
        "magazine": None, "events": [],
    }
