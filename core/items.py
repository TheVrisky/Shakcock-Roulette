"""Inventory items for Shakcock Roulette (stage 7).

Items are identified by stable string IDs so they can travel through the
JSON bridge and the network protocol unchanged. Each inventory slot holds
exactly one item instance; duplicate IDs are allowed (two beers = two
slots).

The effects themselves live in :mod:`core.match_manager`; this module only
owns the catalog and the shared metadata.
"""

from enum import Enum


class ItemType(Enum):
    LOOP = "LOOP"
    MAGNIFIER = "MAGNIFIER"
    BEER = "BEER"
    CIGARETTES = "CIGARETTES"
    KNIFE = "KNIFE"
    PILLS = "PILLS"


# The Persian labels are the single source of truth for the UI and the
# announcement board. `icon` is a text glyph so the app stays asset-free.
ITEM_DEFS = {
    ItemType.LOOP.value: {
        "id": ItemType.LOOP.value,
        "name": "لوپ",
        "icon": "↻",
        "description": "نوبت را پس از شلیک بعدی به شما برمی‌گرداند.",
        "color": "cyan",
    },
    ItemType.MAGNIFIER.value: {
        "id": ItemType.MAGNIFIER.value,
        "name": "ذره‌بین",
        "icon": "🔍",
        "description": "دو پوکه بعدی خشاب را فقط به شما نشان می‌دهد.",
        "color": "blue",
    },
    ItemType.BEER.value: {
        "id": ItemType.BEER.value,
        "name": "بیر",
        "icon": "🍺",
        "description": "پوکه فعلی را بدون شلیک بیرون می‌اندازد.",
        "color": "amber",
    },
    ItemType.CIGARETTES.value: {
        "id": ItemType.CIGARETTES.value,
        "name": "سیگار سلامتی",
        "icon": "🚬",
        "description": "یک قلب سلامتی بازمی‌گرداند (تا سقف قلب‌ها).",
        "color": "green",
    },
    ItemType.KNIFE.value: {
        "id": ItemType.KNIFE.value,
        "name": "چاقو",
        "icon": "🔪",
        "description": "لوله را می‌بُرد؛ شلیک بعدی ۲ آسیب می‌زند.",
        "color": "red",
    },
    ItemType.PILLS.value: {
        "id": ItemType.PILLS.value,
        "name": "قرص",
        "icon": "💊",
        "description": "۵۰٪ دو قلب درمان، ۵۰٪ یک قلب آسیب.",
        "color": "violet",
    },
}

ITEM_IDS = tuple(ITEM_DEFS.keys())


def normalize(item_id):
    """Return a canonical item ID, or None when it is not a known item."""
    if isinstance(item_id, ItemType):
        item_id = item_id.value
    if not isinstance(item_id, str):
        return None
    item_id = item_id.strip().upper()
    return item_id if item_id in ITEM_DEFS else None


def is_valid(item_id):
    return normalize(item_id) is not None


def definition(item_id):
    """Public metadata for one item (a copy, so callers cannot mutate it)."""
    item_id = normalize(item_id)
    if item_id is None:
        return None
    return dict(ITEM_DEFS[item_id])


def name(item_id):
    item_id = normalize(item_id)
    return ITEM_DEFS[item_id]["name"] if item_id else ""


def icon(item_id):
    item_id = normalize(item_id)
    return ITEM_DEFS[item_id]["icon"] if item_id else "?"


def catalog():
    """All item definitions, in a stable order, for the frontend."""
    return [dict(ITEM_DEFS[item_id]) for item_id in ITEM_IDS]
