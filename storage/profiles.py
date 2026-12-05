"""Local, offline player profiles, stats and achievements (stage 9).

Everything lives in ``data/profiles.json`` next to the other local stores
(settings/history/blacklist). Reads tolerate missing/corrupt files by
recreating a default profile; writes are atomic (temp file + os.replace).
No network, accounts or cloud services are involved.
"""

import json
import os
import threading
import uuid
from datetime import datetime

import config
from core import achievements
from core import avatars

MAX_PROFILES = 20
NAME_MAX = 20
DATA_VERSION = 1

_lock = threading.Lock()

STAT_KEYS = (
    "matches", "wins", "losses", "current_streak", "best_streak",
    "revives", "items_used", "shots_fired", "live_hits",
    "damage_dealt", "damage_taken", "kills", "knife_kills",
    "perfect_wins",
)

# participant key -> profile stat key
_PARTICIPANT_STATS = {
    "revives_used": "revives",
    "items_used": "items_used",
    "shots_fired": "shots_fired",
    "live_hits": "live_hits",
    "damage_dealt": "damage_dealt",
    "damage_taken": "damage_taken",
    "kills": "kills",
    "knife_kills": "knife_kills",
}


# ----------------------------------------------------------------------
# Internal helpers
# ----------------------------------------------------------------------
def _now():
    return datetime.now().isoformat(timespec="seconds")


def _blank_stats():
    return {key: 0 for key in STAT_KEYS}


def _coerce_int(value, default=0):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _clean_name(raw):
    """Return (name, error_code) for a profile name."""
    name = str(raw or "").strip()
    if not (1 <= len(name) <= NAME_MAX):
        return None, "BAD_NAME"
    return name, None


def _new_profile(name, avatar=avatars.DEFAULT_AVATAR):
    now = _now()
    return {
        "id": "p_" + uuid.uuid4().hex,
        "name": name,
        "avatar": avatars.normalize(avatar),
        "created_at": now,
        "last_played": None,
        "stats": _blank_stats(),
        "achievements": {},
    }


def _normalize_profile(raw, used_names):
    if not isinstance(raw, dict):
        return None
    name, error = _clean_name(raw.get("name"))
    if error:
        return None
    folded = name.casefold()
    if folded in used_names:
        return None
    profile_id = str(raw.get("id") or "").strip() or ("p_" + uuid.uuid4().hex)

    stats = _blank_stats()
    raw_stats = raw.get("stats") if isinstance(raw.get("stats"), dict) else {}
    for key in STAT_KEYS:
        stats[key] = _coerce_int(raw_stats.get(key))

    known_ids = {achievement["id"] for achievement in achievements.catalog()}
    raw_unlocked = raw.get("achievements")
    unlocked = {}
    if isinstance(raw_unlocked, dict):
        for achievement_id, stamp in raw_unlocked.items():
            if achievement_id in known_ids:
                unlocked[achievement_id] = str(stamp or "")

    used_names.add(folded)
    return {
        "id": profile_id,
        "name": name,
        "avatar": avatars.normalize(raw.get("avatar")),
        "created_at": str(raw.get("created_at") or _now()),
        "last_played": (str(raw["last_played"])
                        if raw.get("last_played") else None),
        "stats": stats,
        "achievements": unlocked,
    }


def _normalize_data(raw):
    """Build a safe, complete profile document from arbitrary input."""
    if not isinstance(raw, dict):
        raw = {}
    profiles = []
    used_names = set()
    used_ids = set()
    for entry in raw.get("profiles") or []:
        profile = _normalize_profile(entry, used_names)
        if profile is None or profile["id"] in used_ids:
            continue
        used_ids.add(profile["id"])
        profiles.append(profile)
        if len(profiles) >= MAX_PROFILES:
            break

    if not profiles:
        default = _new_profile("بازیکن")
        profiles = [default]

    active_id = str(raw.get("active_id") or "")
    if active_id not in used_ids:
        active_id = profiles[0]["id"]
    return {
        "version": DATA_VERSION,
        "active_id": active_id,
        "profiles": profiles,
    }


def _read_unlocked(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError, UnicodeError):
        return None


def _load_unlocked(path):
    raw = _read_unlocked(path)
    if raw is None:
        data = _normalize_data({})
        _save_unlocked(data, path)
        return data
    return _normalize_data(raw)


def _save_unlocked(data, path):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _find_by_name(data, name):
    folded = name.casefold()
    for profile in data["profiles"]:
        if profile["name"].casefold() == folded:
            return profile
    return None


def _find_by_id(data, profile_id):
    for profile in data["profiles"]:
        if profile["id"] == profile_id:
            return profile
    return None


# ----------------------------------------------------------------------
# Public storage API
# ----------------------------------------------------------------------
def load(path=None):
    path = path or config.PROFILES_FILE
    with _lock:
        return _load_unlocked(path)


def save(data, path=None):
    path = path or config.PROFILES_FILE
    clean = _normalize_data(data)
    with _lock:
        _save_unlocked(clean, path)
    return clean


def ensure_default(path=None):
    return load(path)


def list_profiles(path=None):
    return load(path)["profiles"]


def get_active(path=None):
    data = load(path)
    return _find_by_id(data, data["active_id"])


def get_profile(profile_id, path=None):
    return _find_by_id(load(path), profile_id)


def create(name, avatar=avatars.DEFAULT_AVATAR, path=None):
    """Create a profile and make it active. Returns (profile, error_code)."""
    path = path or config.PROFILES_FILE
    with _lock:
        data = _load_unlocked(path)
        clean_name, error = _clean_name(name)
        if error:
            return None, error
        if len(data["profiles"]) >= MAX_PROFILES:
            return None, "PROFILE_LIMIT"
        if _find_by_name(data, clean_name) is not None:
            return None, "NAME_TAKEN"
        clean_avatar = avatars.normalize(avatar, default=None)
        if clean_avatar is None:
            return None, "BAD_AVATAR"
        profile = _new_profile(clean_name, clean_avatar)
        data["profiles"].append(profile)
        data["active_id"] = profile["id"]
        _save_unlocked(data, path)
        return profile, None


def update(profile_id, name=None, avatar=None, path=None):
    """Update a profile's name/avatar. Returns (profile, error_code)."""
    path = path or config.PROFILES_FILE
    with _lock:
        data = _load_unlocked(path)
        profile = _find_by_id(data, profile_id)
        if profile is None:
            return None, "UNKNOWN_PROFILE"

        if name is not None:
            clean_name, error = _clean_name(name)
            if error:
                return None, error
            existing = _find_by_name(data, clean_name)
            if existing is not None and existing["id"] != profile["id"]:
                return None, "NAME_TAKEN"
            profile["name"] = clean_name

        if avatar is not None:
            clean_avatar = avatars.normalize(avatar, default=None)
            if clean_avatar is None:
                return None, "BAD_AVATAR"
            profile["avatar"] = clean_avatar

        _save_unlocked(data, path)
        return profile, None


def set_active(profile_id, path=None):
    path = path or config.PROFILES_FILE
    with _lock:
        data = _load_unlocked(path)
        profile = _find_by_id(data, profile_id)
        if profile is None:
            return None, "UNKNOWN_PROFILE"
        data["active_id"] = profile["id"]
        _save_unlocked(data, path)
        return profile, None


def delete(profile_id, path=None):
    """Delete a profile. The last remaining profile cannot be removed."""
    path = path or config.PROFILES_FILE
    with _lock:
        data = _load_unlocked(path)
        profile = _find_by_id(data, profile_id)
        if profile is None:
            return None, "UNKNOWN_PROFILE"
        if len(data["profiles"]) <= 1:
            return None, "LAST_PROFILE"
        data["profiles"] = [p for p in data["profiles"]
                            if p["id"] != profile_id]
        if data["active_id"] == profile_id:
            data["active_id"] = data["profiles"][0]["id"]
        _save_unlocked(data, path)
        return data, None


def record_match(participants, mode="local", path=None):
    """Apply one finished match to every matching local profile.

    Participants are safe dicts (name + counters). Players without a
    matching profile are ignored; the profile is never auto-created.
    """
    path = path or config.PROFILES_FILE
    with _lock:
        data = _load_unlocked(path)
        touched = set()
        now = _now()
        for participant in participants or []:
            if not isinstance(participant, dict):
                continue
            name, _error = _clean_name(participant.get("name"))
            if name is None:
                continue
            profile = _find_by_name(data, name)
            if profile is None or profile["id"] in touched:
                continue
            touched.add(profile["id"])
            _apply_participant(profile, participant)
            profile["last_played"] = now
            achievements.unlock(profile)

        if touched:
            _save_unlocked(data, path)
        return data


def _apply_participant(profile, participant):
    stats = profile.setdefault("stats", _blank_stats())
    for key in STAT_KEYS:
        stats.setdefault(key, 0)

    stats["matches"] += 1
    if participant.get("won"):
        stats["wins"] += 1
        stats["current_streak"] += 1
        stats["best_streak"] = max(stats["best_streak"],
                                   stats["current_streak"])
        if _coerce_int(participant.get("damage_taken")) == 0:
            stats["perfect_wins"] += 1
    else:
        stats["losses"] += 1
        stats["current_streak"] = 0

    for source_key, stat_key in _PARTICIPANT_STATS.items():
        stats[stat_key] += _coerce_int(participant.get(source_key))


def leaderboard(limit=20, path=None):
    """Stage 10 local leaderboard.

    Only profiles with at least one recorded match are ranked. Ordering is
    wins (desc), win rate (desc), best streak (desc), then name. The table
    is local to this installation and never synced over the network.
    """
    entries = []
    for profile in load(path)["profiles"]:
        stats = profile.get("stats") or {}
        matches = _coerce_int(stats.get("matches"))
        if matches <= 0:
            continue
        wins = _coerce_int(stats.get("wins"))
        entries.append({
            "id": profile["id"],
            "name": profile["name"],
            "avatar": profile["avatar"],
            "matches": matches,
            "wins": wins,
            "losses": _coerce_int(stats.get("losses")),
            "win_rate": wins / matches,
            "best_streak": _coerce_int(stats.get("best_streak")),
        })

    entries.sort(key=lambda row: (
        -row["wins"],
        -row["win_rate"],
        -row["best_streak"],
        row["name"].casefold(),
    ))
    limit = max(0, int(limit))
    rows = []
    for rank, entry in enumerate(entries[:limit], start=1):
        entry["rank"] = rank
        entry["win_rate"] = round(entry["win_rate"], 3)
        rows.append(entry)
    return rows
