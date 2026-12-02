"""Tests for the ammunition system (magazine composition and consumption).

Stage 7 rules: the magazine is 8..15 shells; composition is random but
1 <= blanks <= 6, which guarantees >= 2 live shells at any size.
"""

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from core.ammunition import Magazine, ShellType


def test_magazine_size_within_bounds():
    rng = random.Random(42)
    for _ in range(200):
        mag = Magazine(rng=rng)
        size = mag.remaining()
        assert 8 <= size <= 15


def test_magazine_size_honors_custom_bounds():
    rng = random.Random(7)
    for _ in range(100):
        mag = Magazine(min_size=8, max_size=10, rng=rng)
        assert 8 <= mag.remaining() <= 10


def test_composition_limits_live_and_blank():
    """The stage-7 guarantee: 1 <= blanks <= 6 and live >= 2 always."""
    rng = random.Random(99)
    for _ in range(500):
        mag = Magazine(rng=rng)
        shells = [mag.take() for _ in range(mag.remaining())]
        blanks = sum(1 for s in shells if s == ShellType.BLANK)
        live = len(shells) - blanks
        assert 1 <= blanks <= 6
        assert live >= 2
        assert 8 <= len(shells) <= 15


def test_composition_varies_between_magazines():
    """Randomness is preserved: sizes and ratios differ across reloads."""
    rng = random.Random(31)
    sizes = set()
    blank_counts = set()
    for _ in range(50):
        mag = Magazine(rng=rng)
        sizes.add(mag.remaining())
        shells = [mag.take() for _ in range(mag.remaining())]
        blank_counts.add(sum(1 for s in shells if s == ShellType.BLANK))
    assert len(sizes) >= 3
    assert len(blank_counts) >= 3


def test_default_bounds_match_config():
    mag = Magazine(rng=random.Random(5))
    assert mag.min_size == config.DEFAULT_SETTINGS["magazine_min"]
    assert mag.max_size == config.DEFAULT_SETTINGS["magazine_max"]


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
        assert 8 <= mag.remaining() <= 15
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


def test_reveal_dict_exposes_totals_only_for_animation():
    """`to_reveal_dict` is the ONLY place composition counts appear, used
    once per reload for the 3-second table animation."""
    mag = Magazine(rng=random.Random(77))
    reveal = mag.to_reveal_dict()
    assert reveal["total"] == mag.remaining()
    assert reveal["live"] + reveal["blank"] == reveal["total"]
    assert 1 <= reveal["blank"] <= 6
    assert reveal["live"] >= 2
