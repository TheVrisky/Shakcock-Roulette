"""Local, offline match history persistence (JSON file storage).

One record per finished match: winner, participants, mode and timestamp.
The list is capped so the file never grows unbounded.
"""

import json
import os
import threading
from datetime import datetime

import config

MAX_RECORDS = 200

_lock = threading.Lock()


def record(players, winner, mode="local", path=None):
    """Append one finished-match record. `players` is a list of names in
    seat order; `winner` is the winning name. Returns the record."""
    path = path or config.HISTORY_FILE
    names = [str(n) for n in (players or []) if str(n)]
    entry = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "mode": mode,
        "winner": str(winner) if winner else None,
        "players": names,
        "player_count": len(names),
    }
    with _lock:
        history = _load_unlocked(path)
        history.append(entry)
        if len(history) > MAX_RECORDS:
            history = history[-MAX_RECORDS:]
        _save_unlocked(history, path)
    return entry


def load_history(path=None, limit=50):
    """Stored records, newest first."""
    path = path or config.HISTORY_FILE
    with _lock:
        history = _load_unlocked(path)
    if limit and limit > 0:
        history = history[-limit:]
    return list(reversed(history))


def clear(path=None):
    path = path or config.HISTORY_FILE
    with _lock:
        _save_unlocked([], path)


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
    return [row for row in data if isinstance(row, dict)]


def _save_unlocked(history, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(history, fh, ensure_ascii=False, indent=1)
