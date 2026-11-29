"""Tests for Player model and TurnManager."""

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.player import Player, PlayerStatus
from core.turn_manager import TurnManager


# ----------------------------------------------------------------------
# Player
# ----------------------------------------------------------------------
def test_player_starts_alive_with_full_hearts():
    p = Player("حیدر", 1, hearts=5)
    assert p.is_alive
    assert p.hearts == 5


def test_take_damage_reduces_hearts():
    p = Player("حسن", 2, hearts=5)
    p.take_damage()
    assert p.hearts == 4
    assert p.is_alive


def test_player_dies_at_zero_hearts():
    p = Player("حسن", 2, hearts=2)
    p.take_damage()
    assert p.is_alive
    p.take_damage()
    assert p.hearts == 0
    assert not p.is_alive
    assert p.status == PlayerStatus.DEAD


def test_damage_on_dead_player_is_noop():
    p = Player("حسن", 2, hearts=1)
    p.take_damage()
    assert p.take_damage() is False
    assert p.hearts == 0


def test_reset_restores_hearts_and_status():
    p = Player("حسن", 2, hearts=5)
    for _ in range(5):
        p.take_damage()
    p.reset(5)
    assert p.is_alive
    assert p.hearts == 5
    assert p.max_hearts == 5


def test_public_dict_hides_hearts_when_dead():
    p = Player("حسن", 2, hearts=1)
    p.take_damage()
    pub = p.to_public_dict()
    assert pub["status"] == "DEAD"
    assert pub["hearts"] is None


def test_empty_name_rejected():
    with pytest.raises(ValueError):
        Player("   ", 1, hearts=5)


# ----------------------------------------------------------------------
# TurnManager
# ----------------------------------------------------------------------
def _alive_map(alive_seats):
    return lambda seat: seat in alive_seats


def test_starter_is_random_valid_seat():
    for seed in range(30):
        tm = TurnManager([1, 2, 3, 4], rng=random.Random(seed))
        assert tm.starter in [1, 2, 3, 4]
        assert tm.current_seat == tm.starter


def test_starter_excludes_previous_starter():
    prev = {1: 0, 2: 0, 3: 0, 4: 0}
    for seed in range(60):
        tm = TurnManager([1, 2, 3, 4], rng=random.Random(seed), exclude_starter=1)
        prev[tm.starter] += 1
    assert prev[1] == 0
    assert sum(prev.values()) == 60


def test_starter_exclusion_with_single_seat_falls_back():
    tm = TurnManager([3], rng=random.Random(0), exclude_starter=3)
    assert tm.starter == 3


def test_advance_follows_fixed_direction():
    tm = TurnManager([1, 2, 3], rng=random.Random(0))
    start = tm.current_seat
    nxt = tm.advance(_alive_map({1, 2, 3}))
    assert nxt == tm.order[(tm.order.index(start) + 1) % 3]
    nxt2 = tm.advance(_alive_map({1, 2, 3}))
    assert nxt2 == tm.order[(tm.order.index(nxt) + 1) % 3]


def test_advance_wraps_around():
    tm = TurnManager([1, 2], rng=random.Random(0))
    a = tm.advance(_alive_map({1, 2}))
    b = tm.advance(_alive_map({1, 2}))
    assert b == tm.starter


def test_advance_skips_dead_players():
    tm = TurnManager([1, 2, 3, 4], rng=random.Random(0))
    start = tm.current_seat
    dead = tm.order[(tm.order.index(start) + 1) % 4]
    nxt = tm.advance(_alive_map({1, 2, 3, 4} - {dead}))
    assert nxt != dead
    assert nxt in {1, 2, 3, 4} - {dead, start}


def test_advance_with_one_alive_returns_none():
    tm = TurnManager([1, 2], rng=random.Random(0))
    alive = {tm.starter}
    assert tm.advance(_alive_map(alive)) is None


def test_remove_current_seat_moves_to_next_alive():
    tm = TurnManager([1, 2, 3], rng=random.Random(0))
    cur = tm.current_seat
    others = {1, 2, 3} - {cur}
    nxt = tm.remove_seat(cur, _alive_map(others))
    assert nxt in others
    assert tm.current_seat == nxt


def test_remove_non_current_seat_keeps_turn():
    tm = TurnManager([1, 2, 3], rng=random.Random(0))
    cur = tm.current_seat
    other = (set([1, 2, 3]) - {cur}).pop()
    assert tm.remove_seat(other, _alive_map({1, 2, 3} - {other})) == cur


def test_remove_unknown_seat_is_noop():
    tm = TurnManager([1, 2], rng=random.Random(0))
    assert tm.remove_seat(99, _alive_map({1, 2})) == tm.current_seat
