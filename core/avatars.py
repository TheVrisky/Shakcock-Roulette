"""Offline avatar catalog (stage 9).

Avatars are just stable ids with an emoji glyph — no binary assets, no
downloads, no build steps. The UI renders the glyph; the engine only
stores/validates the id.
"""

AVATARS = [
    {"id": "fox",     "glyph": "🦊", "name": "روباه"},
    {"id": "owl",     "glyph": "🦉", "name": "جغد"},
    {"id": "cat",     "glyph": "🐱", "name": "گربه"},
    {"id": "robot",   "glyph": "🤖", "name": "ربات"},
    {"id": "ghost",   "glyph": "👻", "name": "روح"},
    {"id": "skull",   "glyph": "💀", "name": "جمجمه"},
    {"id": "clown",   "glyph": "🤡", "name": "دلقک"},
    {"id": "diamond", "glyph": "💎", "name": "الماس"},
]

DEFAULT_AVATAR = "fox"

_BY_ID = {entry["id"]: entry for entry in AVATARS}


def catalog():
    """Copy of the full avatar catalog (safe to serialize to the UI)."""
    return [dict(entry) for entry in AVATARS]


def ids():
    """Stable list of avatar ids in catalog order."""
    return [entry["id"] for entry in AVATARS]


def normalize(avatar_id, default=DEFAULT_AVATAR):
    """Return a known avatar id.

    Unknown or empty values fall back to ``default`` (which may itself be
    None when the caller wants strict validation).
    """
    if isinstance(avatar_id, str):
        key = avatar_id.strip().lower()
        if key in _BY_ID:
            return key
    if default is None:
        return None
    return default if default in _BY_ID else DEFAULT_AVATAR


def glyph(avatar_id):
    """Glyph for an avatar id (empty string for unknown ids)."""
    entry = _BY_ID.get(normalize(avatar_id, default=None) or "")
    return entry["glyph"] if entry else ""


def name(avatar_id):
    """Persian display name for an avatar id (None when unknown)."""
    entry = _BY_ID.get(normalize(avatar_id, default=None) or "")
    return entry["name"] if entry else None
