"""Local, offline settings persistence (JSON file storage)."""

import json
import os
import threading

import config


_lock = threading.Lock()


def load_settings(path=config.SETTINGS_FILE):
    """Load settings from disk. Missing or corrupt files fall back to defaults."""
    with _lock:
        return _load_unlocked(path)


def _load_unlocked(path):
    raw = {}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            if not isinstance(raw, dict):
                raw = {}
        except (OSError, json.JSONDecodeError):
            raw = {}
    clean, _errors = config.validate_settings(raw)
    return clean


def save_settings(settings, path=config.SETTINGS_FILE):
    """Validate and persist settings. Returns (clean_settings, errors)."""
    clean, errors = config.validate_settings(settings)
    if errors:
        return clean, errors
    with _lock:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(clean, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    return clean, []
