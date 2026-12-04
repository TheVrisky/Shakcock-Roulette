"""Offline achievement catalog and evaluation (stage 9).

Achievements are pure data + threshold checks; no assets, accounts or
network. ``unlock`` stores the ISO timestamp of the first unlock so the
UI can show when each achievement was earned.
"""

from datetime import datetime

ACHIEVEMENTS = [
    {
        "id": "FIRST_WIN",
        "name": "اولین پیروزی",
        "description": "یک مسابقه را ببرید.",
        "icon": "🏆",
        "check": lambda stats: _stat(stats, "wins") >= 1,
    },
    {
        "id": "FIVE_WINS",
        "name": "پنج‌گانه",
        "description": "پنج مسابقه را ببرید.",
        "icon": "🌟",
        "check": lambda stats: _stat(stats, "wins") >= 5,
    },
    {
        "id": "TEN_MATCHES",
        "name": "کهنه‌کار",
        "description": "در ده مسابقه شرکت کنید.",
        "icon": "🎖️",
        "check": lambda stats: _stat(stats, "matches") >= 10,
    },
    {
        "id": "COMEBACK",
        "name": "بازگشت از مرگ",
        "description": "با استفاده از جان به بازی برگردید.",
        "icon": "💫",
        "check": lambda stats: _stat(stats, "revives") >= 1,
    },
    {
        "id": "KNIFE_KILL",
        "name": "تیغه",
        "description": "با چاقو یک بازیکن را حذف کنید.",
        "icon": "🔪",
        "check": lambda stats: _stat(stats, "knife_kills") >= 1,
    },
    {
        "id": "ITEM_MASTER",
        "name": "استاد آیتم",
        "description": "ده آیتم مصرف کنید.",
        "icon": "🎒",
        "check": lambda stats: _stat(stats, "items_used") >= 10,
    },
    {
        "id": "UNTOUCHABLE",
        "name": "بی‌خراش",
        "description": "یک مسابقه را بدون از دست دادن قلب ببرید.",
        "icon": "🛡️",
        "check": lambda stats: _stat(stats, "perfect_wins") >= 1,
    },
]


def _stat(stats, key):
    try:
        return int((stats or {}).get(key, 0))
    except (TypeError, ValueError):
        return 0


def catalog():
    """Public achievement metadata (no callables)."""
    return [
        {key: entry[key] for key in ("id", "name", "description", "icon")}
        for entry in ACHIEVEMENTS
    ]


def evaluate(stats):
    """Return the ids of every achievement whose condition currently holds."""
    return [entry["id"] for entry in ACHIEVEMENTS if entry["check"](stats)]


def unlock(profile):
    """Mutate ``profile['achievements']`` with newly earned ids.

    Returns the list of newly unlocked ids. Existing unlocks keep their
    original timestamp and are never overwritten.
    """
    if not isinstance(profile, dict):
        return []
    unlocked = profile.get("achievements")
    if not isinstance(unlocked, dict):
        unlocked = {}
        profile["achievements"] = unlocked
    now = datetime.now().isoformat(timespec="seconds")
    new_ids = []
    for achievement_id in evaluate(profile.get("stats") or {}):
        if achievement_id not in unlocked:
            unlocked[achievement_id] = now
            new_ids.append(achievement_id)
    return new_ids
