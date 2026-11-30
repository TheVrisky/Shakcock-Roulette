"""Configuration and default settings for Shakcock Roulette."""

import os

APP_NAME = "Shakcock Roulette"
APP_VERSION = "0.1.0"

# Base directory of the project (parent of this file's directory)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Directory for local, offline data (settings, history, blacklists)
DATA_DIR = os.path.join(BASE_DIR, "data")

# Frontend entry point served inside the PyWebView window
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
FRONTEND_ENTRY = os.path.join(FRONTEND_DIR, "index.html")

SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
HISTORY_FILE = os.path.join(DATA_DIR, "match_history.json")
BLACKLIST_FILE = os.path.join(DATA_DIR, "blacklist.json")

# Window defaults
WINDOW_WIDTH = 1100
WINDOW_HEIGHT = 720
WINDOW_MIN_WIDTH = 800
WINDOW_MIN_HEIGHT = 600
WINDOW_TITLE = APP_NAME

# Default match rules (per the game design document)
DEFAULT_SETTINGS = {
    "initial_hearts": 5,       # hearts each player starts with
    "magazine_min": 4,         # minimum magazine size
    "magazine_max": 8,         # maximum magazine size
    "turn_time": 15,           # seconds per turn
    "reconnect_time": 15,      # seconds allowed to reconnect
    "restart_countdown": 5,    # countdown before next match
    "sfx_enabled": True,
}

# Server / network defaults
DEFAULT_SERVER_PORT = 55440
DISCOVERY_PORT = 55441
DISCOVERY_BROADCAST_INTERVAL = 1.0
MAX_PLAYERS_MIN = 2
MAX_PLAYERS_MAX = 8


def validate_settings(settings):
    """Validate a settings dict against the game rules.

    Returns (clean_settings, errors) where clean_settings is the input
    merged over defaults with invalid values replaced by defaults, and
    errors is a list of human-readable messages for rejected values.
    Missing keys are treated as "keep default" (partial updates allowed).
    """
    errors = []
    clean = dict(DEFAULT_SETTINGS)

    def _int_value(raw):
        """Returns int for the value, None when missing, "invalid" when bad."""
        if raw is None:
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return "invalid"

    def _check_int(field, raw, lo, hi):
        value = _int_value(raw)
        if value is None:
            return  # missing key: keep default, no error (partial update)
        if value == "invalid" or not (lo <= value <= hi):
            errors.append(f"{field} must be an integer between {lo} and {hi}")
        else:
            clean[field] = value

    _check_int("initial_hearts", settings.get("initial_hearts"), 1, 20)
    _check_int("magazine_min", settings.get("magazine_min"), 2, 12)
    _check_int("magazine_max", settings.get("magazine_max"), 2, 20)
    _check_int("turn_time", settings.get("turn_time"), 5, 120)
    _check_int("reconnect_time", settings.get("reconnect_time"), 5, 120)
    _check_int("restart_countdown", settings.get("restart_countdown"), 3, 30)

    if clean["magazine_min"] > clean["magazine_max"]:
        errors.append("magazine_min must not be greater than magazine_max")
        clean["magazine_min"], clean["magazine_max"] = (
            DEFAULT_SETTINGS["magazine_min"],
            DEFAULT_SETTINGS["magazine_max"],
        )

    clean["sfx_enabled"] = bool(settings.get("sfx_enabled", DEFAULT_SETTINGS["sfx_enabled"]))

    return clean, errors
