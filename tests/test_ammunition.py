"""Tests for the ammunition system (magazine composition and consumption)."""

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.ammunition import Magazine, ShellType


def test_magazine_size_within_bounds():
    rng = random.Random(42)
    for _ in range(200):
        mag = Magazine(rng=rng)
        size = mag.remaining()
        assert 4 <= size <= 8


def test_magazine_size_honors_custom_bounds():
    rng = random.Random(7)
    for _ in range(100):
        mag = Magazine(min_size=2, max_size=12, rng=rng)
        assert 2 <= mag.remaining() <= 12


def test_magazine_has_at_least_one_live_and_one_blank():
    """Guarantee: no degenerate all-blank / all-live magazine."""
    rng = random.Random(99)
    for _ in range(200):
        mag = Magazine(rng=rng)
        shells = [mag.take() for _ in range(mag.remaining())]
        assert ShellType.LIVE in shells
        assert ShellType.BLANK in shells


def test_take_consumes_shells_in_order():
    mag = Magazine(rng=random.Random(1))
    total = mag.remaining()
    first = mag.peek()
    taken = mag.take()
    assert taken == first
    assert mag.remaining() == total - 1


def test_take_on_empty_returns_none():
    mag = Magazine(rng=random.Random(2))
    while not mag.is_empty:
        mag.take()
    assert mag.take() is None


def test_auto_rebuild_when_empty():
    rng = random.Random(3)
    mag = Magazine(rng=rng)
    seen_sizes = set()
    for _ in range(3):
        while not mag.is_empty:
            mag.take()
        assert mag.ensure_loaded() is True
        assert not mag.is_empty
        assert 4 <= mag.remaining() <= 8
        seen_sizes.add(mag.remaining())
    assert len(seen_sizes) >= 1


def test_ensure_loaded_noop_when_loaded():
    mag = Magazine(rng=random.Random(4))
    before = mag.remaining()
    assert mag.ensure_loaded() is False
    assert mag.remaining() == before


def test_seeded_rng_is_deterministic():
    mag_a = Magazine(rng=random.Random(123))
    mag_b = Magazine(rng=random.Random(123))
    shells_a = [mag_a.take() for _ in range(mag_a.remaining())]
    shells_b = [mag_b.take() for _ in range(mag_b.remaining())]
    assert shells_a == shells_b


def test_invalid_bounds_rejected():
    with pytest.raises(ValueError):
        Magazine(min_size=8, max_size=4)
    with pytest.raises(ValueError):
        Magazine(min_size=0, max_size=3)


def test_public_dict_never_leaks_counts_or_composition():
    mag = Magazine(rng=random.Random(5))
    pub = mag.to_public_dict()
    assert "loaded" in pub
    assert pub["info"] == "unknown"
    for key in ("shells", "remaining", "live", "blank", "count", "total"):
        assert key not in pub
