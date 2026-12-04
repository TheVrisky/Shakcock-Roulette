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
from core import achievements as achievement_catalog
from core import avatars as avatar_catalog
from core import items as item_catalog
from bridge.game_controller import GameController
from bridge.tst_room import TestRoom, RoomError
from network.client import ClientError, GameClient
from network.discovery import DiscoveryAnnouncer, DiscoveryListener
from network.server import GameServer
from storage import blacklist as blacklist_store
from storage import history as history_store
from storage import profiles as profiles_store
from storage import settings as settings_store


_PROFILE_ERROR_MESSAGES = {
    "BAD_NAME": "نام پروفایل باید بین ۱ تا ۲۰ کاراکتر باشد",
    "NAME_TAKEN": "پروفایلی با این نام از قبل وجود دارد",
    "PROFILE_LIMIT": "حداکثر ۲۰ پروفایل روی این دستگاه مجاز است",
    "BAD_AVATAR": "آواتار انتخاب‌شده معتبر نیست",
    "UNKNOWN_PROFILE": "پروفایل مورد نظر پیدا نشد",
    "LAST_PROFILE": "آخرین پروفایل را نمی‌توان حذف کرد",
}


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
    # Item catalog (stage 7)
    # ------------------------------------------------------------------
    def get_item_catalog(self):
        """Public metadata for every item the UI can render."""
        return {"ok": True, "items": item_catalog.catalog()}

    # ------------------------------------------------------------------
    # Profiles, avatars and achievements (stage 9, fully local)
    # ------------------------------------------------------------------
    def get_profiles(self):
        try:
            data = profiles_store.load()
        except Exception as exc:  # pragma: no cover - defensive
            return {"ok": False, "code": "INTERNAL", "error": str(exc),
                    "profiles": [], "active_id": None}
        return {"ok": True, "profiles": data["profiles"],
                "active_id": data["active_id"]}

    def get_profile(self, profile_id=None):
        try:
            data = profiles_store.load()
        except Exception as exc:  # pragma: no cover - defensive
            return _profile_fail("INTERNAL", str(exc))
        profile = _find_profile(data, profile_id) if profile_id else \
            _find_profile(data, data.get("active_id"))
        if profile is None:
            return _profile_fail("UNKNOWN_PROFILE")
        return {"ok": True, "profile": profile}

    def create_profile(self, name, avatar="fox"):
        profile, error = profiles_store.create(name, avatar)
        if error:
            return _profile_fail(error)
        return self._profiles_payload(profile=profile)

    def update_profile(self, profile_id, name=None, avatar=None):
        profile, error = profiles_store.update(profile_id, name=name,
                                               avatar=avatar)
        if error:
            return _profile_fail(error)
        return self._profiles_payload(profile=profile)

    def set_active_profile(self, profile_id):
        profile, error = profiles_store.set_active(profile_id)
        if error:
            return _profile_fail(error)
        return self._profiles_payload(profile=profile)

    def delete_profile(self, profile_id):
        data, error = profiles_store.delete(profile_id)
        if error:
            return _profile_fail(error)
        return self._profiles_payload(data=data)

    def get_avatar_catalog(self):
        return {"ok": True, "avatars": avatar_catalog.catalog()}

    def get_achievements(self, profile_id=None):
        try:
            data = profiles_store.load()
        except Exception as exc:  # pragma: no cover - defensive
            return _profile_fail("INTERNAL", str(exc))
        profile = _find_profile(data, profile_id) if profile_id else \
            _find_profile(data, data.get("active_id"))
        if profile is None:
            return _profile_fail("UNKNOWN_PROFILE")
        unlocked = profile.get("achievements") or {}
        catalog = []
        for entry in achievement_catalog.catalog():
            item = dict(entry)
            stamp = unlocked.get(entry["id"])
            item["unlocked"] = bool(stamp)
            item["unlocked_at"] = stamp
            catalog.append(item)
        return {"ok": True, "profile_id": profile["id"],
                "catalog": catalog, "unlocked": unlocked}

    def _profiles_payload(self, profile=None, data=None):
        if data is None:
            data = profiles_store.load()
        payload = {"ok": True, "profiles": data["profiles"],
                   "active_id": data["active_id"]}
        if profile is not None:
            payload["profile"] = profile
        return payload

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
        avatars = self._avatars_for_names(names)
        return self.game.start_local_match(names, avatars=avatars)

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
            avatars = self._avatars_for_names([player_name])
            result = room.start(player_name, bot_count, avatars=avatars)
        except RoomError as exc:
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
    def host_create_server(self, host_name, server_name=None, port=None,
                           password=None, spectators_enabled=True):
        """Start a LAN server + UDP announcer. The host is seat 1.

        port=None uses the default port; port=0 lets the OS pick a free one.
        password=None/"" means open room; only its hash stays on the server.
        """
        self._teardown_network()
        host_name = str(host_name or "").strip() or "میزبان"
        clean, _errors = settings_store.load_settings(), None
        server = GameServer(
            host_name=host_name,
            server_name=(server_name or "").strip() or f"اتاق {host_name}",
            settings=clean,
            port=port,
            password=password,
            spectators_enabled=spectators_enabled,
        )
        try:
            server.start()
        except OSError as exc:
            return {"ok": False, "code": "SERVER_START_FAILED",
                    "error": str(exc)}
        self._server = server
        self._role = "host"
        meta = {
            "password_required": server.info["password_required"],
            "spectators_enabled": server.info["spectators_enabled"],
            "max_players": config.MAX_PLAYERS_MAX,
            "max_spectators": server.info["max_spectators"],
        }
        self._announcer = DiscoveryAnnouncer(
            server.server_name, server.port, meta=meta)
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

    def join_server(self, address, port, player_name, password=None,
                    as_spectator=False, avatar=None):
        """Connect to a LAN server as a client player or read-only spectator."""
        self._teardown_network()
        role = "spectator" if as_spectator else "player"
        client = GameClient(name=str(player_name or "").strip(), role=role,
                            password=password, avatar=avatar)
        try:
            welcome = client.connect(
                str(address).strip(), int(port),
                password=password, role=role, avatar=avatar)
        except (ClientError, ValueError) as exc:
            client.close()
            code = getattr(exc, "code", "CONNECT_FAILED")
            message = getattr(exc, "message", str(exc))
            return {"ok": False, "code": code, "error": message}
        self._client = client
        self._role = "client"
        return {"ok": True, "welcome": welcome}

    def reconnect_server(self):
        """Retry the current client connection with its resume token."""
        if self._client is None:
            return {"ok": False, "code": "NO_CLIENT",
                    "error": "no client session to reconnect"}
        try:
            welcome = self._client.reconnect()
        except (ClientError, ValueError) as exc:
            code = getattr(exc, "code", "CONNECT_FAILED")
            message = getattr(exc, "message", str(exc))
            return {"ok": False, "code": code, "error": message}
        return {"ok": True, "welcome": welcome,
                "lobby": self._client.lobby,
                "state": self._client.latest_state}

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
    # Local leaderboard (stage 10)
    # ------------------------------------------------------------------
    def get_leaderboard(self, limit=20):
        """Ranked local profiles. Never talks to the network."""
        try:
            rows = profiles_store.leaderboard(limit=limit)
        except Exception as exc:  # pragma: no cover - defensive
            return {"ok": False, "code": "INTERNAL", "error": str(exc),
                    "rows": []}
        return {"ok": True, "rows": rows}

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
            client = self._client
            role = "spectator" if client.role == "spectator" else "client"
            return {
                "ok": True,
                "role": role,
                "seat": client.seat,
                "server": client.server_info,
                "lobby": client.lobby,
                "state": client.latest_state,
                "disconnected": not client.is_connected,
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

    # ------------------------------------------------------------------
    # Items + between-hand shop (stage 7)
    # ------------------------------------------------------------------
    def use_item(self, shooter_seat, item_id):
        if self._role == "client":
            if self._client is None:
                return {"ok": False, "code": "NO_CLIENT",
                        "error": "not connected to a server"}
            if self._client.role == "spectator":
                return _spectator_read_only()
            if self._client.seat is None or \
                    int(shooter_seat) != int(self._client.seat):
                return {"ok": False, "code": "NOT_YOUR_TURN",
                        "error": "this is not your seat"}
            return self._client.use_item(item_id)
        if self._role == "host":
            if int(shooter_seat) != 1:
                return {"ok": False, "code": "NOT_YOUR_TURN",
                        "error": "the host acts from seat 1"}
            return self._server.host_use_item(item_id)
        if self._test_room is not None:
            return self._test_room.use_item(item_id)
        return self.game.use_item(shooter_seat, item_id)

    def open_shop(self):
        if self._role == "client":
            return {"ok": False, "code": "NOT_ALLOWED",
                    "error": "only the host opens the shop"}
        if self._role == "host":
            return self._server.host_action("open_shop")
        if self._test_room is not None:
            return self._test_room.open_shop()
        return self.game.open_shop()

    def shop_pick(self, seat, item_id):
        if self._role == "client":
            if self._client is None:
                return {"ok": False, "code": "NO_CLIENT",
                        "error": "not connected to a server"}
            if self._client.role == "spectator":
                return _spectator_read_only()
            if self._client.seat is None or int(seat) != int(self._client.seat):
                return {"ok": False, "code": "NOT_YOUR_TURN",
                        "error": "this is not your seat"}
            return self._client.shop_pick(item_id)
        if self._role == "host":
            if int(seat) != 1:
                return {"ok": False, "code": "NOT_YOUR_TURN",
                        "error": "the host acts from seat 1"}
            return self._server.host_shop_pick(item_id)
        if self._test_room is not None:
            return self._test_room.shop_pick(item_id)
        return self.game.shop_pick(seat, item_id)

    def finish_shop(self):
        if self._role == "client":
            return {"ok": False, "code": "NOT_ALLOWED",
                    "error": "only the host starts the next match"}
        if self._role == "host":
            return self._server.host_action("finish_shop")
        if self._test_room is not None:
            return self._test_room.finish_shop()
        return self.game.finish_shop()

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
    def _avatars_for_names(self, names):
        """Map matching local profile names to their avatar ids.

        Unknown/guest names are simply omitted; this is cosmetic and must
        never block starting a match. Network avatars stay a stage 10 item.
        """
        try:
            data = profiles_store.load()
        except Exception:  # pragma: no cover - defensive
            return {}
        by_name = {p["name"].casefold(): p["avatar"]
                   for p in data.get("profiles", [])}
        mapping = {}
        for raw in names or []:
            name = str(raw or "").strip()
            avatar = by_name.get(name.casefold())
            if name and avatar:
                mapping[name] = avatar
        return mapping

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


def _find_profile(data, profile_id):
    for profile in data.get("profiles", []):
        if profile.get("id") == profile_id:
            return profile
    return None


def _spectator_read_only():
    return {"ok": False, "code": "SPECTATOR_READ_ONLY",
            "error": "تماشاگر فقط می‌تواند بازی را تماشا کند"}


def _profile_fail(code, message=None):
    return {
        "ok": False,
        "code": code,
        "error": message or _PROFILE_ERROR_MESSAGES.get(code, "خطای پروفایل"),
    }


def _lobby_like_state():
    """Lobby-phase placeholder shaped like a public game state."""
    return {
        "phase": "LOBBY", "players": [], "turn_seat": None,
        "target_seat": None, "starter_seat": None, "winner_seat": None,
        "magazine": None, "turn_seconds": config.DEFAULT_SETTINGS["turn_time"],
        "max_inventory": config.DEFAULT_SETTINGS["max_inventory"],
        "shop": None, "events": [],
    }
