"""Configuration and default settings for Shakcock Roulette."""

import os
import sys

APP_NAME = "Shakcock Roulette"
APP_VERSION = "0.1.0"

# ---------------------------------------------------------------------------
# Paths. They differ between a source checkout and a PyInstaller bundle:
#
#   source:   everything lives next to this file; data/ is written there.
#   frozen:   bundled read-only assets (frontend/) are unpacked into
#             sys._MEIPASS, while data/ must live NEXT TO THE EXECUTABLE
#             so settings/history/blacklist survive between runs.
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
FRONTEND_ENTRY = os.path.join(FRONTEND_DIR, "index.html")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
HISTORY_FILE = os.path.join(DATA_DIR, "match_history.json")
BLACKLIST_FILE = os.path.join(DATA_DIR, "blacklist.json")
SCORES_FILE = os.path.join(DATA_DIR, "scores.json")


def _is_frozen():
    """True when running inside a PyInstaller bundle (one-file or one-dir)."""
    return bool(getattr(sys, "frozen", False)) and hasattr(sys, "_MEIPASS")


def recompute_paths():
    """(Re)resolve all resource paths for the current run mode.

    Tests call this after faking sys.frozen/_MEIPASS/executable; the app
    itself resolves everything once at import time.
    """
    global BASE_DIR, DATA_DIR, FRONTEND_DIR, FRONTEND_ENTRY
    global SETTINGS_FILE, HISTORY_FILE, BLACKLIST_FILE

    if _is_frozen():
        BASE_DIR = sys._MEIPASS  # bundled assets (frontend/) live here
        # writable data next to the real executable, not in the temp dir
        DATA_DIR = os.path.join(os.path.dirname(sys.executable), "data")
    else:
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
        DATA_DIR = os.path.join(BASE_DIR, "data")

    FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
    FRONTEND_ENTRY = os.path.join(BASE_DIR, "frontend", "index.html")
    SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
    HISTORY_FILE = os.path.join(DATA_DIR, "match_history.json")
    BLACKLIST_FILE = os.path.join(DATA_DIR, "blacklist.json")
    SCORES_FILE = os.path.join(DATA_DIR, "scores.json")
    return BASE_DIR


recompute_paths()

# Window defaults
WINDOW_WIDTH = 1100
WINDOW_HEIGHT = 720
WINDOW_MIN_WIDTH = 800
WINDOW_MIN_HEIGHT = 600
WINDOW_TITLE = APP_NAME

# Default match rules (per the game design document)
DEFAULT_SETTINGS = {
    "initial_hearts": 5,       # hearts each player starts with
    # stage 7: the magazine is always 8..15 shells, composition random.
    # The bounds are fixed game rules (not user-tunable any more) but
    # stay in settings so tests and hosts can pin them.
    "magazine_min": 8,         # minimum magazine size
    "magazine_max": 15,        # maximum magazine size
    "rounds_per_game": 7,      # rounds (دست) per full game; 1..999
    "turn_time": 15,           # seconds per turn
    "reconnect_time": 15,      # seconds allowed to reconnect
    "restart_countdown": 5,    # countdown before next match
    # --- sound ---
    "sfx_enabled": True,       # master switch for sound effects
    "sfx_volume": 70,          # 0..100 percent
    # --- graphics ---
    "scanlines_enabled": True,     # retro CRT scanline overlay
    "animations_enabled": True,    # UI animations and transitions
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
    # stage 7: magazine bounds are fixed rules (8..15)
    _check_int("magazine_min", settings.get("magazine_min"), 8, 15)
    _check_int("magazine_max", settings.get("magazine_max"), 8, 15)
    _check_int("rounds_per_game", settings.get("rounds_per_game"), 1, 999)
    _check_int("turn_time", settings.get("turn_time"), 5, 120)
    _check_int("reconnect_time", settings.get("reconnect_time"), 5, 120)
    _check_int("restart_countdown", settings.get("restart_countdown"), 3, 30)
    _check_int("sfx_volume", settings.get("sfx_volume"), 0, 100)

    if clean["magazine_min"] > clean["magazine_max"]:
        errors.append("magazine_min must not be greater than magazine_max")
        clean["magazine_min"], clean["magazine_max"] = (
            DEFAULT_SETTINGS["magazine_min"],
            DEFAULT_SETTINGS["magazine_max"],
        )

    clean["sfx_enabled"] = bool(settings.get("sfx_enabled", DEFAULT_SETTINGS["sfx_enabled"]))
    clean["scanlines_enabled"] = bool(
        settings.get("scanlines_enabled", DEFAULT_SETTINGS["scanlines_enabled"])
    )
    clean["animations_enabled"] = bool(
        settings.get("animations_enabled", DEFAULT_SETTINGS["animations_enabled"])
    )

    return clean, errors
