"""Configuration and default settings for Shakcock Roulette."""

import os
import sys

APP_NAME = "Shakcock Roulette"
APP_VERSION = "0.6.0"

# ---------------------------------------------------------------------------
# Paths. They differ between a source checkout and a PyInstaller bundle:
#
#   source:   everything lives next to this file; data/ is written there.
#   frozen:   bundled read-only assets (frontend/) are unpacked into
#             sys._MEIPASS, while data/ must live NEXT TO THE EXECUTABLE
#             so settings/history/blacklist/profiles survive between runs.
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
FRONTEND_ENTRY = os.path.join(FRONTEND_DIR, "index.html")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
HISTORY_FILE = os.path.join(DATA_DIR, "match_history.json")
BLACKLIST_FILE = os.path.join(DATA_DIR, "blacklist.json")
PROFILES_FILE = os.path.join(DATA_DIR, "profiles.json")


def _is_frozen():
    """True when running inside a PyInstaller bundle (one-file or one-dir)."""
    return bool(getattr(sys, "frozen", False)) and hasattr(sys, "_MEIPASS")


def recompute_paths():
    """(Re)resolve all resource paths for the current run mode.

    Tests call this after faking sys.frozen/_MEIPASS/executable; the app
    itself resolves everything once at import time.
    """
    global BASE_DIR, DATA_DIR, FRONTEND_DIR, FRONTEND_ENTRY
    global SETTINGS_FILE, HISTORY_FILE, BLACKLIST_FILE, PROFILES_FILE

    if _is_frozen():
        BASE_DIR = sys._MEIPASS  # bundled assets (frontend/) live here
        # writable data next to the real executable, not in the temp dir
        DATA_DIR = os.path.join(os.path.dirname(sys.executable), "data")
    else:
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
        DATA_DIR = os.path.join(BASE_DIR, "data")

    FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
    FRONTEND_ENTRY = os.path.join(FRONTEND_DIR, "index.html")
    SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
    HISTORY_FILE = os.path.join(DATA_DIR, "match_history.json")
    BLACKLIST_FILE = os.path.join(DATA_DIR, "blacklist.json")
    PROFILES_FILE = os.path.join(DATA_DIR, "profiles.json")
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
    "magazine_min": 4,         # minimum magazine size
    "magazine_max": 8,         # maximum magazine size
    "turn_time": 15,           # seconds per turn
    "reconnect_time": 15,      # seconds allowed to reconnect
    "restart_countdown": 5,    # countdown before next match
    # --- items (stage 7) ---
    "starting_items": 2,       # inventory items each player gets at match start
    "max_inventory": 8,        # inventory slots per player
    "shop_choices": 3,         # offers per player in the between-match shop
    # --- lives / revive (stage 8) ---
    "starting_lives": 0,       # 0 = disabled; extra revives per player per match
    "revive_hearts": 2,        # hearts restored when a player revives
    # --- sound ---
    "sfx_enabled": True,       # master switch for sound effects
    "sfx_volume": 70,          # 0..100 percent
    "music_enabled": True,     # background music master switch (stage 11)
    "music_volume": 35,        # 0..100 percent (stage 11)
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
MAX_SPECTATORS_DEFAULT = 4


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
    _check_int("starting_items", settings.get("starting_items"), 0, 5)
    _check_int("max_inventory", settings.get("max_inventory"), 1, 12)
    _check_int("shop_choices", settings.get("shop_choices"), 2, 6)
    _check_int("starting_lives", settings.get("starting_lives"), 0, 5)
    _check_int("revive_hearts", settings.get("revive_hearts"), 1, 20)
    _check_int("sfx_volume", settings.get("sfx_volume"), 0, 100)
    _check_int("music_volume", settings.get("music_volume"), 0, 100)

    if clean["magazine_min"] > clean["magazine_max"]:
        errors.append("magazine_min must not be greater than magazine_max")
        clean["magazine_min"], clean["magazine_max"] = (
            DEFAULT_SETTINGS["magazine_min"],
            DEFAULT_SETTINGS["magazine_max"],
        )

    if clean["starting_items"] > clean["max_inventory"]:
        errors.append("starting_items must not be greater than max_inventory")
        clean["starting_items"] = DEFAULT_SETTINGS["starting_items"]
        clean["max_inventory"] = DEFAULT_SETTINGS["max_inventory"]

    clean["sfx_enabled"] = bool(settings.get("sfx_enabled", DEFAULT_SETTINGS["sfx_enabled"]))
    clean["music_enabled"] = bool(
        settings.get("music_enabled", DEFAULT_SETTINGS["music_enabled"]))
    clean["scanlines_enabled"] = bool(
        settings.get("scanlines_enabled", DEFAULT_SETTINGS["scanlines_enabled"])
    )
    clean["animations_enabled"] = bool(
        settings.get("animations_enabled", DEFAULT_SETTINGS["animations_enabled"])
    )

    return clean, errors
