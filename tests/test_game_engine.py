"""Tests for the match manager: full match flow, validation rules, winner."""

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.ammunition import ShellType
from core.event_manager import EventManager
from core.game_state import GamePhase
from core.match_manager import MatchError, MatchManager


def make_manager(seed=0, **settings):
    return MatchManager(settings=settings, rng=random.Random(seed))


def play_until_shell_is(mm, wanted, max_shots=20):
    """Shoot repeatedly (target = next alive player after current) until the
    next shell type matches `wanted`; returns the shoot() result."""
    for _ in range(max_shots):
        current = mm.state.turns.current_seat
        target = next(s for s in sorted(mm.state.players) if s != current and mm.state.get_player(s).is_alive)
        mm.select_target(current, target)
        if mm.state.magazine.peek() == wanted:
            return mm.shoot(current)
        # consume the wrong shell through a normal shot
        mm.shoot(current)
    raise AssertionError(f"never hit shell {wanted}")


def finish_match(mm, seats=(1, 2), max_rounds=30):
    """Drive shots until the match ends (used for restart tests)."""
    for _ in range(max_rounds):
        if mm.state.phase == GamePhase.MATCH_ENDED:
            return
        current = mm.state.turns.current_seat
        target = next(s for s in seats if s != current and mm.state.get_player(s).is_alive)
        try:
            mm.select_target(current, target)
        except MatchError:
            return
        mm.shoot(current)


# ----------------------------------------------------------------------
# Match lifecycle
# ----------------------------------------------------------------------
def test_start_match_with_2_players():
    mm = make_manager()
    mm.start_match(["حیدر", "حسن"])
    assert len(mm.state.players) == 2
    assert mm.state.phase == GamePhase.PLAYING
    assert all(p.hearts == 5 for p in mm.state.players.values())
    assert mm.state.starter_seat in (1, 2)


def test_start_match_with_8_players():
    mm = make_manager()
    mm.start_match([f"p{i}" for i in range(1, 9)])
    assert sorted(mm.state.players.keys()) == list(range(1, 9))
    assert mm.state.starter_seat in range(1, 9)


@pytest.mark.parametrize("count", [1, 9])
def test_start_match_rejects_invalid_player_count(count):
    mm = make_manager()
    with pytest.raises(MatchError):
        mm.start_match([f"p{i}" for i in range(1, count + 1)])


def test_start_match_rejects_when_running():
    mm = make_manager()
    mm.start_match(["a", "b"])
    with pytest.raises(MatchError):
        mm.start_match(["c", "d"])


def test_match_started_events_logged():
    mm = make_manager()
    mm.start_match(["حیدر", "حسن"])
    texts = [e.text for e in mm.events.history]
    assert any("آغاز شد" in t for t in texts)
    assert any("نوبت" in t for t in texts)


# ----------------------------------------------------------------------
# Target selection
# ----------------------------------------------------------------------
def test_select_target_marks_target():
    mm = make_manager()
    mm.start_match(["حیدر", "حسن"])
    starter = mm.state.turns.current_seat
    other = 2 if starter == 1 else 1
    mm.select_target(starter, other)
    assert mm.state.current_target_seat == other


def test_select_target_replaces_previous():
    mm = make_manager()
    mm.start_match(["a", "b", "c"])
    starter = mm.state.turns.current_seat
    others = [s for s in (1, 2, 3) if s != starter]
    mm.select_target(starter, others[0])
    mm.select_target(starter, others[1])
    assert mm.state.current_target_seat == others[1]


def test_cannot_target_self():
    mm = make_manager()
    mm.start_match(["a", "b"])
    starter = mm.state.turns.current_seat
    with pytest.raises(MatchError) as exc:
        mm.select_target(starter, starter)
    assert exc.value.code == "SELF_TARGET"


def test_cannot_target_dead_player():
    mm = make_manager()
    mm.start_match(["a", "b", "c"])
    victim = 3
    mm.state.get_player(victim).hearts = 1
    # everyone shoots victim until dead
    for _ in range(40):
        if mm.state.get_player(victim).status.value == "DEAD":
            break
        current = mm.state.turns.current_seat
        if current == victim:
            target = next(s for s in (1, 2) if mm.state.get_player(s).is_alive)
        else:
            target = victim
        mm.select_target(current, target)
        mm.shoot(current)
    assert mm.state.get_player(victim).status.value == "DEAD"
    current = mm.state.turns.current_seat
    with pytest.raises(MatchError) as exc:
        mm.select_target(current, victim)
    assert exc.value.code == "TARGET_DEAD"


def test_select_target_out_of_turn_rejected():
    mm = make_manager()
    mm.start_match(["a", "b"])
    starter = mm.state.turns.current_seat
    other = 2 if starter == 1 else 1
    with pytest.raises(MatchError) as exc:
        mm.select_target(other, starter)
    assert exc.value.code == "NOT_YOUR_TURN"


# ----------------------------------------------------------------------
# Shooting
# ----------------------------------------------------------------------
def test_shoot_without_target_rejected():
    mm = make_manager()
    mm.start_match(["a", "b"])
    starter = mm.state.turns.current_seat
    with pytest.raises(MatchError) as exc:
        mm.shoot(starter)
    assert exc.value.code == "NO_TARGET"


def test_shoot_out_of_turn_rejected():
    mm = make_manager()
    mm.start_match(["a", "b"])
    starter = mm.state.turns.current_seat
    other = 2 if starter == 1 else 1
    mm.select_target(starter, other)
    with pytest.raises(MatchError) as exc:
        mm.shoot(other)
    assert exc.value.code == "NOT_YOUR_TURN"


def test_live_shot_removes_one_heart_and_passes_turn():
    mm = make_manager()
    mm.start_match(["a", "b"])
    result = play_until_shell_is(mm, ShellType.LIVE)
    target = mm.state.get_player(result["target_seat"])
    assert result["shell"] == "LIVE"
    assert target.hearts == 4
    assert result["target_died"] is False
    assert result["next_turn_seat"] != result["shooter_seat"]
    assert mm.state.turns.current_seat == result["next_turn_seat"]
    assert mm.state.current_target_seat is None


def test_blank_shot_no_damage_and_passes_turn():
    mm = make_manager()
    mm.start_match(["a", "b"])
    result = play_until_shell_is(mm, ShellType.BLANK)
    target = mm.state.get_player(result["target_seat"])
    assert result["shell"] == "BLANK"
    assert target.hearts == 5
    assert result["target_died"] is False
    assert mm.state.turns.current_seat == result["next_turn_seat"]


def test_shoot_events_logged():
    mm = make_manager()
    mm.start_match(["a", "b"])
    result = play_until_shell_is(mm, ShellType.BLANK)
    texts = [e.text for e in mm.events.history]
    target = mm.state.get_player(result["target_seat"]).name
    assert any(f"به {target} شلیک کرد" in t for t in texts)
    assert any("فشنگ مشقی بود" in t for t in texts)


def test_duplicate_shoot_request_rejected():
    """A replayed shoot request must not consume a second shell."""
    mm = make_manager()
    mm.start_match(["a", "b"])
    starter = mm.state.turns.current_seat
    other = 2 if starter == 1 else 1
    mm.select_target(starter, other)
    mm.shoot(starter)
    with pytest.raises(MatchError):
        mm.shoot(starter)  # same request replayed
    assert mm.state.turns.current_seat != starter


def test_target_dies_at_zero_hearts_and_event_logged():
    mm = make_manager()
    mm.start_match(["a", "b"])
    mm.state.get_player(2).hearts = 1
    starter = mm.state.turns.current_seat
    victim = 2 if starter != 2 else 1
    dead = False
    for _ in range(30):
        if mm.state.phase == GamePhase.MATCH_ENDED:
            break
        current = mm.state.turns.current_seat
        target = victim if current != victim else next(
            s for s in (1, 2) if s != victim)
        if target is None:
            break
        try:
            mm.select_target(current, target)
        except MatchError:
            break
        result = mm.shoot(current)
        if result["target_died"]:
            dead = True
            break
    assert dead
    assert mm.state.get_player(victim).status.value == "DEAD"
    texts = [e.text for e in mm.events.history]
    assert any("حذف شد" in t for t in texts)


def test_winner_declared_when_one_alive():
    mm = make_manager()
    mm.start_match(["a", "b"])
    mm.state.get_player(2).hearts = 1
    finish_match(mm)
    assert mm.state.phase == GamePhase.MATCH_ENDED
    assert mm.state.winner_seat in (1, 2)
    assert mm.state.get_player(mm.state.winner_seat).is_alive
    texts = [e.text for e in mm.events.history]
    assert any("برنده مسابقه شد" in t for t in texts)


def test_public_state_never_leaks_magazine_contents():
    mm = make_manager()
    mm.start_match(["a", "b"])
    pub = mm.state.to_public_state(mm.events.recent(5))
    mag = pub["magazine"]
    assert mag["loaded"] is True
    assert mag["info"] == "unknown"


# ----------------------------------------------------------------------
# Timeout / force end turn
# ----------------------------------------------------------------------
def test_force_end_turn_passes_turn():
    mm = make_manager()
    mm.start_match(["a", "b"])
    starter = mm.state.turns.current_seat
    nxt = mm.force_end_turn()
    assert nxt != starter
    assert mm.state.turns.current_seat == nxt
    texts = [e.text for e in mm.events.history]
    assert any("تمام شد" in t for t in texts)


def test_force_end_turn_clears_pending_target():
    mm = make_manager()
    mm.start_match(["a", "b"])
    starter = mm.state.turns.current_seat
    target = next(seat for seat in sorted(mm.state.players) if seat != starter)
    mm.select_target(starter, target)
    assert mm.state.current_target_seat == target

    mm.force_end_turn()

    assert mm.state.current_target_seat is None


# ----------------------------------------------------------------------
# Next match / restart
# ----------------------------------------------------------------------
def test_prepare_next_match_requires_ended_match():
    mm = make_manager()
    mm.start_match(["a", "b"])
    with pytest.raises(MatchError):
        mm.prepare_next_match()


def test_prepare_next_match_resets_everything():
    mm = make_manager()
    mm.start_match(["a", "b"])
    mm.state.get_player(2).hearts = 1
    finish_match(mm)
    assert mm.state.phase == GamePhase.MATCH_ENDED
    prev_starter = mm.state.starter_seat
    history_before = mm.events.total()

    mm.prepare_next_match()

    assert mm.state.phase == GamePhase.PLAYING
    assert all(p.hearts == 5 for p in mm.state.players.values())
    assert all(p.is_alive for p in mm.state.players.values())
    assert mm.state.starter_seat != prev_starter
    assert mm.state.magazine is not None and not mm.state.magazine.is_empty
    assert mm.events.total() > history_before  # history preserved


def test_new_starter_never_repeats_across_restarts():
    mm = make_manager(seed=11)
    mm.start_match(["a", "b"])
    starters = [mm.state.starter_seat]
    for _ in range(5):
        mm.state.phase = GamePhase.MATCH_ENDED
        mm.state.winner_seat = 1
        mm.prepare_next_match()
        starters.append(mm.state.starter_seat)
    for prev, cur in zip(starters, starters[1:]):
        assert prev != cur


# ----------------------------------------------------------------------
# Settings validation
# ----------------------------------------------------------------------
def test_invalid_settings_rejected_on_construction():
    with pytest.raises(ValueError):
        MatchManager(settings={"turn_time": 999}, rng=random.Random(0))
