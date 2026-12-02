"""Stage 7 tests: multi-round games, magazine reveal, scoreboard.

Covers the three engine-side features of stage 7:
- magazine is 8..15 shells with 1..6 blanks (>= 2 live) and reveals its
  composition once per reload via state.magazine_reveal;
- a full GAME is `rounds_per_game` rounds (دست); round winners collect
  points and the top scorer becomes the شاه‌تیر when the game ends;
- every finished round updates the persistent win/loss scoreboard and
  renaming a player merges their stats.
"""

import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from core.ammunition import ShellType
from core.game_state import GamePhase
from core.match_manager import MatchError, MatchManager
from storage import scores as scores_store


# ----------------------------------------------------------------------
# Magazine reveal
# ----------------------------------------------------------------------
def _make_manager(settings=None):
    return MatchManager(settings=settings or {}, rng=random.Random(5))


def test_magazine_reveal_totals_on_start():
    mm = _make_manager()
    mm.start_match(["الف", "ب"])
    reveal = mm.state.magazine_reveal
    assert reveal is not None
    assert reveal["live"] + reveal["blank"] == reveal["total"]
    assert 8 <= reveal["total"] <= 15
    assert 1 <= reveal["blank"] <= 6
    assert reveal["live"] >= 2
    # the reveal is mirrored into the public state
    public = mm.state.to_public_state([])
    assert public["magazine_reveal"] == reveal


def test_magazine_reveal_refreshed_on_auto_reload():
    mm = _make_manager({"initial_hearts": 20})
    mm.start_match(["الف", "ب"])
    first = dict(mm.state.magazine_reveal)
    # drain the magazine to ONE shell: the next shot consumes it and
    # must trigger the auto-reload + a fresh reveal
    while mm.state.magazine.remaining() > 1:
        mm.state.magazine.take()
    shooter = mm.state.turns.current_seat
    target = next(p.seat for p in mm.state.alive_players if p.seat != shooter)
    mm.select_target(shooter, target)
    result = mm.shoot(shooter)
    assert result["magazine_rebuilt"] is True
    assert mm.state.magazine_reveal["total"] != 0
    assert 8 <= mm.state.magazine_reveal["total"] <= 15
    assert first is not mm.state.magazine_reveal  # a new dict was made


# ----------------------------------------------------------------------
# Multi-round flow
# ----------------------------------------------------------------------
def _finish_round(mm):
    """Drive the current round to completion by draining hearts."""
    for player in mm.state.players.values():
        player.hearts = 1 if player.seat != 1 else player.hearts
    guard = 0
    while mm.state.phase == GamePhase.PLAYING and guard < 500:
        guard += 1
        shooter = mm.state.turns.current_seat
        target = next(p.seat for p in mm.state.alive_players
                      if p.seat != shooter)
        mm.select_target(shooter, target)
        mm.shoot(shooter)
    assert mm.state.phase in (GamePhase.MATCH_ENDED, GamePhase.GAME_ENDED)


def test_rounds_default_to_seven():
    mm = _make_manager()
    mm.start_match(["الف", "ب"])
    assert mm.state.rounds_total == config.DEFAULT_SETTINGS["rounds_per_game"]
    assert mm.state.round_number == 1
    assert mm.state.round_wins == {}


def test_round_winner_accumulates_and_next_round_starts():
    mm = _make_manager({"rounds_per_game": 3})
    mm.start_match(["الف", "ب"])
    _finish_round(mm)
    assert mm.state.phase == GamePhase.MATCH_ENDED
    assert mm.state.round_number == 1
    assert sum(mm.state.round_wins.values()) == 1
    assert mm.state.winner_seat is not None
    assert mm.state.round_wins.get(mm.state.winner_seat) == 1

    mm.prepare_next_match()
    assert mm.state.phase == GamePhase.PLAYING
    assert mm.state.round_number == 2
    # hearts restored for the new round
    assert all(p.hearts == mm.state.settings["initial_hearts"]
               for p in mm.state.players.values())


def test_king_declared_after_last_round():
    mm = _make_manager({"rounds_per_game": 2})
    mm.start_match(["الف", "ب"])
    _finish_round(mm)
    first_winner = mm.state.winner_seat
    assert mm.state.phase == GamePhase.MATCH_ENDED
    mm.prepare_next_match()
    # force seat of first winner to win again: give others 1 heart, them 5
    for p in mm.state.players.values():
        p.hearts = 5 if p.seat == first_winner else 1
    guard = 0
    while mm.state.phase == GamePhase.PLAYING and guard < 500:
        guard += 1
        shooter = mm.state.turns.current_seat
        target = next(p.seat for p in mm.state.alive_players
                      if p.seat != shooter)
        mm.select_target(shooter, target)
        mm.shoot(shooter)
    assert mm.state.phase == GamePhase.GAME_ENDED
    assert mm.state.game_winner_seat == first_winner
    assert mm.state.round_wins[first_winner] == 2
    public = mm.state.to_public_state([])
    assert public["game_winner_seat"] == first_winner
    assert public["round_wins"][0]["wins"] == 2
    texts = [e.text for e in mm.events.history]
    assert any("شاه‌تیر" in t for t in texts)


def test_restart_after_game_ended_resets_stats():
    mm = _make_manager({"rounds_per_game": 1})
    mm.start_match(["الف", "ب"])
    _finish_round(mm)
    assert mm.state.phase == GamePhase.GAME_ENDED
    assert mm.state.game_winner_seat is not None
    mm.prepare_next_match()  # admin "بازی مجدد"
    assert mm.state.phase == GamePhase.PLAYING
    assert mm.state.round_number == 1
    assert mm.state.round_wins == {}
    assert mm.state.game_winner_seat is None


def test_prepare_next_match_rejected_mid_round():
    mm = _make_manager()
    mm.start_match(["الف", "ب"])
    try:
        mm.prepare_next_match()
        raise AssertionError("expected MATCH_NOT_ENDED")
    except MatchError as exc:
        assert exc.code == "MATCH_NOT_ENDED"


# ----------------------------------------------------------------------
# Scoreboard
# ----------------------------------------------------------------------
def test_scoreboard_records_round_results(tmp_path):
    path = str(tmp_path / "scores.json")
    scores_store.record_round_result("الف", ["ب", "ج"], path=path)
    scores_store.record_round_result("الف", ["ب"], path=path)
    scores_store.record_round_result("ب", ["الف"], path=path)
    data = scores_store.load_scores(path)
    assert data["players"]["الف"]["wins"] == 2
    assert data["players"]["الف"]["losses"] == 1
    assert data["players"]["ب"]["wins"] == 1
    assert data["players"]["ب"]["losses"] == 2
    assert data["players"]["ج"]["losses"] == 1


def test_scoreboard_rename_merges_stats(tmp_path):
    path = str(tmp_path / "scores.json")
    scores_store.record_round_result("قدیم", ["حریف"], path=path)
    scores_store.record_round_result("قدیم", ["حریف"], path=path)
    data, error = scores_store.rename_player("قدیم", "جدید", path=path)
    assert error is None
    assert "قدیم" not in data["players"]
    assert data["players"]["جدید"]["wins"] == 2
    assert data["players"]["جدید"]["losses"] == 0
    assert data["players"]["حریف"]["losses"] == 2


def test_scoreboard_player_id_management(tmp_path):
    path = str(tmp_path / "scores.json")
    data, error = scores_store.add_player("بازیکن X", path=path)
    assert error is None and "بازیکن X" in data["players"]
    data, error = scores_store.add_player("بازیکن X", path=path)
    assert error is not None  # duplicate rejected
    data, error = scores_store.remove_player("بازیکن X", path=path)
    assert error is None and "بازیکن X" not in data["players"]
    data, error = scores_store.add_player("   ", path=path)
    assert error is not None  # empty name rejected


def test_engine_updates_scoreboard_each_round(tmp_path, monkeypatch):
    path = str(tmp_path / "scores.json")
    monkeypatch.setattr(config, "SCORES_FILE", path)
    from bridge.game_controller import GameController
    ctrl = GameController(settings={"rounds_per_game": 2,
                                    "initial_hearts": 1})
    ctrl.start_local_match(["الف", "ب"])
    mm = ctrl.match

    def drain_hearts():
        for p in mm.state.players.values():
            p.hearts = 1

    def play_to_round_end():
        guard = 0
        while mm.state.phase == GamePhase.PLAYING and guard < 500:
            guard += 1
            shooter = mm.state.turns.current_seat
            target = next(p.seat for p in mm.state.alive_players
                          if p.seat != shooter)
            mm.select_target(shooter, target)
            mm.shoot(shooter)
        assert mm.state.phase in (GamePhase.MATCH_ENDED,
                                  GamePhase.GAME_ENDED)

    # round 1 ends -> scoreboard has one win and one loss
    drain_hearts()
    play_to_round_end()
    ctrl.get_game_state()
    data = scores_store.load_scores(path)
    assert sum(p["wins"] for p in data["players"].values()) == 1
    assert sum(p["losses"] for p in data["players"].values()) == 1

    # round 2 -> the totals double (one entry per finished round)
    ctrl.prepare_next_match()
    drain_hearts()
    play_to_round_end()
    ctrl.get_game_state()
    data = scores_store.load_scores(path)
    assert sum(p["wins"] for p in data["players"].values()) == 2
    assert sum(p["losses"] for p in data["players"].values()) == 2
