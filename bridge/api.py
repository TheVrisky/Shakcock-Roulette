"""PyWebView JavaScript bridge API.

The frontend calls these methods via `window.pywebview.api.<method>()`.
Every method returns a JSON-serializable dict so the JS side can handle
results uniformly. Game logic never lives here: this layer only exposes
local app services (settings, app info, window control) to the UI.
"""

import platform
import sys

import config
from bridge.game_controller import GameController
from storage import settings as settings_store


class ShakcockApi:
    """Exposed to JavaScript as window.pywebview.api."""

    def __init__(self):
        self.window = None  # assigned by main.py after window creation
        self.game = GameController()  # local match session (stage 3)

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
        if self.window is not None:
            self.window.destroy()
        return {"ok": True}

    # ------------------------------------------------------------------
    # Game (stage 3: local session; stage 4 swaps this for network calls)
    # ------------------------------------------------------------------
    def start_local_match(self, names):
        """Start a local match with the given player names (2..8)."""
        return self.game.start_local_match(names)

    def get_game_state(self):
        return self.game.get_game_state()

    def select_target(self, shooter_seat, target_seat):
        return self.game.select_target(shooter_seat, target_seat)

    def shoot(self, shooter_seat):
        return self.game.shoot(shooter_seat)

    def force_end_turn(self):
        return self.game.force_end_turn()

    def prepare_next_match(self):
        return self.game.prepare_next_match()

    def reset_game(self):
        return self.game.reset_game()
