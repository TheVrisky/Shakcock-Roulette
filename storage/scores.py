"""Persistent scoreboard + player-ID management (JSON file storage).

One file (data/scores.json) holds both the win/loss table and the list
of known player IDs:

    {"players": {"<name>": {"wins": int, "losses": int}}}

Design decisions:
- Every finished ROUND (دست) adds one win to the winner and one loss to
  every other participant — the table therefore moves with each game.
- Renaming a player MERGES the old record into the new name, so the
  scoreboard follows the person, not the string (design request).
- Creating / deleting IDs happens through the settings page; the menus
  (join / create-server / test-room) only pick an existing ID.
"""

import json
import os
import threading

import config

MAX_NAME_LEN = 20

_lock = threading.Lock()


def _valid_name(name):
    name = str(name or "").strip()
    if not name:
        return None, "نام نمی‌تواند خالی باشد"
    if len(name) > MAX_NAME_LEN:
        return None, f"نام حداکثر {MAX_NAME_LEN} کاراکتر است"
    return name, None


def _resolve(path):
    """None -> current config path (resolved at call time so tests and
    frozen-mode recompute_paths() always take effect)."""
    return config.SCORES_FILE if path is None else path


def load_scores(path=None):
    """Load the scoreboard. Missing/corrupt files fall back to empty."""
    path = _resolve(path)
    with _lock:
        return _load_unlocked(path)


def _load_unlocked(path):
    if not os.path.exists(path):
        return {"players": {}}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {"players": {}}
    if not isinstance(raw, dict):
        raw = {}
    players = raw.get("players")
    if not isinstance(players, dict):
        players = {}
    clean = {}
    for name, stats in players.items():
        if not isinstance(stats, dict):
            stats = {}
        try:
            wins = int(stats.get("wins", 0))
            losses = int(stats.get("losses", 0))
        except (TypeError, ValueError):
            wins = losses = 0
        clean[str(name)] = {
            "wins": max(0, wins),
            "losses": max(0, losses),
        }
    return {"players": clean}


def _save_unlocked(data, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


# ----------------------------------------------------------------------
# Recording results (called by the game controller after each round)
# ----------------------------------------------------------------------
def record_round_result(winner_name, loser_names, path=None):
    """+1 win for the winner, +1 loss for every other participant."""
    path = _resolve(path)
    winner, error = _valid_name(winner_name)
    if error:
        return load_scores(path), error
    with _lock:
        data = _load_unlocked(path)
        players = data["players"]
        record = players.setdefault(winner, {"wins": 0, "losses": 0})
        record["wins"] += 1
        for loser in loser_names:
            loser, error = _valid_name(loser)
            if error or loser == winner:
                continue
            entry = players.setdefault(loser, {"wins": 0, "losses": 0})
            entry["losses"] += 1
        _save_unlocked(data, path)
    return data, None


# ----------------------------------------------------------------------
# Player-ID management (settings page)
# ----------------------------------------------------------------------
def ensure_default_player(path=None):
    """First run convenience: seed one ID so the menus are usable."""
    path = _resolve(path)
    with _lock:
        data = _load_unlocked(path)
        if not data["players"]:
            data["players"]["بازیکن ۱"] = {"wins": 0, "losses": 0}
            _save_unlocked(data, path)
    return data


def player_names(path=None):
    """Sorted list of known player IDs (for the menu dropdowns)."""
    return sorted(load_scores(_resolve(path))["players"].keys())


def add_player(name, path=None):
    path = _resolve(path)
    name, error = _valid_name(name)
    if error:
        return load_scores(path), error
    with _lock:
        data = _load_unlocked(path)
        if name in data["players"]:
            return data, "این آیدی از قبل وجود دارد"
        data["players"][name] = {"wins": 0, "losses": 0}
        _save_unlocked(data, path)
    return data, None


def rename_player(old_name, new_name, path=None):
    """Merge the old ID's stats into the new ID (design request: the
    scoreboard must follow the player across renames)."""
    path = _resolve(path)
    new_name, error = _valid_name(new_name)
    if error:
        return load_scores(path), error
    with _lock:
        data = _load_unlocked(path)
        old_name = str(old_name or "").strip()
        if old_name not in data["players"]:
            return data, "آیدی قبلی پیدا نشد"
        record = data["players"].pop(old_name)
        existing = data["players"].setdefault(
            new_name, {"wins": 0, "losses": 0})
        existing["wins"] += record["wins"]
        existing["losses"] += record["losses"]
        _save_unlocked(data, path)
    return data, None


def remove_player(name, path=None):
    path = _resolve(path)
    with _lock:
        data = _load_unlocked(path)
        name = str(name or "").strip()
        if name not in data["players"]:
            return data, "آیدی پیدا نشد"
        del data["players"][name]
        _save_unlocked(data, path)
    return data, None


def reset_scores(path=None):
    """Zero the stats but keep the IDs."""
    path = _resolve(path)
    with _lock:
        data = _load_unlocked(path)
        for record in data["players"].values():
            record["wins"] = 0
            record["losses"] = 0
        _save_unlocked(data, path)
    return data
