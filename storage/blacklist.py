"""Local, offline blacklist persistence (JSON file storage).

Blocked names are matched case-insensitively (trimmed). The LAN server
checks this list when a client says HELLO, before assigning a seat.
"""

import json
import os
import threading

import config

MAX_ENTRIES = 200
MAX_NAME_LENGTH = 20

_lock = threading.Lock()


def _normalize(name):
    return str(name or "").strip()


def load_blacklist(path=None):
    path = path or config.BLACKLIST_FILE
    with _lock:
        return _load_unlocked(path)


def add(name, path=None):
    """Add a name. Returns (blacklist, error_message_or_None)."""
    path = path or config.BLACKLIST_FILE
    clean = _normalize(name)
    if not clean:
        return load_blacklist(path), "نام خالی است"
    if len(clean) > MAX_NAME_LENGTH:
        return load_blacklist(path), "نام بیش از حد طولانی است"
    with _lock:
        entries = _load_unlocked(path)
        if any(_normalize(e).lower() == clean.lower() for e in entries):
            return entries, "این نام قبلاً در بلک‌لیست است"
        entries.append(clean)
        if len(entries) > MAX_ENTRIES:
            entries = entries[-MAX_ENTRIES:]
        _save_unlocked(entries, path)
        return entries, None


def remove(name, path=None):
    """Remove a name (case-insensitive). Returns the updated blacklist."""
    path = path or config.BLACKLIST_FILE
    clean = _normalize(name).lower()
    with _lock:
        entries = _load_unlocked(path)
        entries = [e for e in entries if _normalize(e).lower() != clean]
        _save_unlocked(entries, path)
    return entries


def is_blocked(name, path=None):
    path = path or config.BLACKLIST_FILE
    clean = _normalize(name).lower()
    if not clean:
        return False
    with _lock:
        entries = _load_unlocked(path)
    return any(_normalize(e).lower() == clean for e in entries)


def _load_unlocked(path):
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    return [str(e) for e in data if str(e).strip()]


def _save_unlocked(entries, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(entries, fh, ensure_ascii=False, indent=1)
