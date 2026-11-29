"""PyWebView JavaScript bridge API.

The frontend calls these methods via `window.pywebview.api.<method>()`.
Every method returns a JSON-serializable dict so the JS side can handle
results uniformly. Game logic never lives here: this layer only exposes
local app services (settings, app info, window control) to the UI.
"""

import platform
import sys

import config
from storage import settings as settings_store


class ShakcockApi:
    """Exposed to JavaScript as window.pywebview.api."""

    def __init__(self):
        self.window = None  # assigned by main.py after window creation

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
