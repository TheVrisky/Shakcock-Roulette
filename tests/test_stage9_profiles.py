"""Stage 9 tests: local profiles, avatars, stats and achievements."""

import json
import os
import random
import sys
from collections import deque

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from bridge.api import ShakcockApi
from bridge.game_controller import GameController
from core import achievements
from core import avatars
from core.ammunition import ShellType
from core.match_manager import MatchManager
from core.player import Player
from storage import profiles as profiles_store


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def profile_path(tmp_path):
    return str(tmp_path / "profiles.json")


def make_manager(seed=0, **settings):
    settings.setdefault("starting_items", 0)
    return MatchManager(settings=settings, rng=random.Random(seed))


def other_seat(mm, seat):
    return next(s for s in sorted(mm.state.players) if s != seat)


def only_default(path):
    data = profiles_store.load(path)
    return data["profiles"][0]


# ----------------------------------------------------------------------
# Config paths
# ----------------------------------------------------------------------
def test_profiles_file_exists_in_config():
    assert config.PROFILES_FILE.startswith(config.DATA_DIR)
    assert config.PROFILES_FILE.endswith("profiles.json")


def test_profiles_file_resolves_next_to_frozen_executable(tmp_path, monkeypatch):
    bundle = tmp_path / "_MEI0000"
    (bundle / "frontend").mkdir(parents=True)
    exe_dir = tmp_path / "app"
    exe_dir.mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "ShakcockRoulette.exe"))
    try:
        config.recompute_paths()
        assert config.PROFILES_FILE == str(exe_dir / "data" / "profiles.json")
    finally:
        config.recompute_paths()


# ----------------------------------------------------------------------
# Avatar catalog
# ----------------------------------------------------------------------
def test_avatar_catalog_and_normalize():
    catalog = avatars.catalog()
    assert len(catalog) == 8
    assert [entry["id"] for entry in catalog] == [
        "fox", "owl", "cat", "robot", "ghost", "skull", "clown", "diamond",
    ]
    for entry in catalog:
        assert entry["glyph"] and entry["name"]
    assert avatars.normalize(" OWL ") == "owl"
    assert avatars.normalize("nope") == "fox"
    assert avatars.normalize("nope", default=None) is None
    assert avatars.glyph("owl") == "🦉"
    assert avatars.glyph("nope") == ""


# ----------------------------------------------------------------------
# Storage CRUD
# ----------------------------------------------------------------------
def test_profile_storage_crud_and_active(tmp_path):
    path = profile_path(tmp_path)
    data = profiles_store.load(path)
    assert data["version"] == 1
    assert len(data["profiles"]) == 1
    assert data["active_id"] == data["profiles"][0]["id"]

    first = data["profiles"][0]
    assert first["name"] == "بازیکن"
    assert first["avatar"] == "fox"
    assert first["stats"]["matches"] == 0

    created, error = profiles_store.create("مهدی", "owl", path=path)
    assert error is None
    assert created["name"] == "مهدی"
    assert profiles_store.get_active(path)["id"] == created["id"]

    updated, error = profiles_store.update(
        created["id"], name="مهدی‌جان", avatar="robot", path=path)
    assert error is None
    assert updated["name"] == "مهدی‌جان"
    assert updated["avatar"] == "robot"

    activated, error = profiles_store.set_active(first["id"], path=path)
    assert error is None
    assert profiles_store.get_active(path)["id"] == first["id"]

    listed = profiles_store.list_profiles(path)
    assert {p["name"] for p in listed} == {"بازیکن", "مهدی‌جان"}
    assert profiles_store.get_profile(created["id"], path)["avatar"] == "robot"


def test_profile_name_validation_and_case_insensitive_uniqueness(tmp_path):
    path = profile_path(tmp_path)
    assert profiles_store.create("", path=path)[1] == "BAD_NAME"
    assert profiles_store.create("   ", path=path)[1] == "BAD_NAME"
    assert profiles_store.create("x" * 21, path=path)[1] == "BAD_NAME"
    assert profiles_store.create("Mehdi", path=path)[1] is None
    assert profiles_store.create(" mehdi ", path=path)[1] == "NAME_TAKEN"
    assert profiles_store.create("MEHDI", path=path)[1] == "NAME_TAKEN"
    assert profiles_store.create("مهدی", path=path)[1] is None
    assert profiles_store.create("مهدی", path=path)[1] == "NAME_TAKEN"


def test_profile_limit_is_twenty(tmp_path):
    path = profile_path(tmp_path)
    # the default profile already occupies one slot
    for index in range(19):
        _profile, error = profiles_store.create(f"بازیکن {index}", path=path)
        assert error is None
    assert len(profiles_store.list_profiles(path)) == 20
    _profile, error = profiles_store.create("یکی بیشتر", path=path)
    assert error == "PROFILE_LIMIT"


def test_delete_requires_another_profile_and_moves_active(tmp_path):
    path = profile_path(tmp_path)
    first = only_default(path)
    second, _ = profiles_store.create("دوم", path=path)

    data, error = profiles_store.delete(second["id"], path=path)
    assert error is None
    assert data["active_id"] == first["id"]

    data, error = profiles_store.delete(first["id"], path=path)
    assert data is None
    assert error == "LAST_PROFILE"


def test_corrupt_profile_file_falls_back_to_default(tmp_path):
    path = tmp_path / "profiles.json"
    path.write_text("{not valid json", encoding="utf-8")
    data = profiles_store.load(str(path))
    assert len(data["profiles"]) == 1
    assert data["profiles"][0]["name"] == "بازیکن"
    # The repaired document is readable again and was persisted.
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 1


def test_atomic_save_roundtrip_leaves_no_temp_file(tmp_path):
    path = profile_path(tmp_path)
    profile, error = profiles_store.create("الف", "cat", path=path)
    assert error is None
    assert any(p["name"] == "الف"
               for p in profiles_store.load(path)["profiles"])
    profiles_store.update(profile["id"], name="ب", path=path)
    reloaded = profiles_store.load(path)
    assert any(p["name"] == "ب" for p in reloaded["profiles"])
    assert not os.path.exists(path + ".tmp")


# ----------------------------------------------------------------------
# Engine counters + avatar plumbing
# ----------------------------------------------------------------------
def test_player_avatar_is_public_and_reset_clears_counters():
    player = Player("a", 1, 5, inventory=["BEER"], avatar="fox")
    assert player.to_public_dict()["avatar"] == "fox"
    player.shots_fired = 3
    player.live_hits = 2
    player.damage_dealt = 2
    player.damage_taken = 1
    player.items_used = 1
    player.kills = 1
    player.knife_kills = 1
    player.revives_used = 1

    player.reset(5, lives=1)
    assert player.avatar == "fox"
    assert player.inventory == ["BEER"]
    for key in ("shots_fired", "live_hits", "damage_dealt", "damage_taken",
                "items_used", "kills", "knife_kills", "revives_used"):
        assert getattr(player, key) == 0


def test_start_match_maps_avatars_by_name():
    mm = make_manager()
    mm.start_match(["a", "b", "c"], avatars={"a": "fox", "c": "owl"})
    players = mm.state.players
    assert players[1].avatar == "fox"
    assert players[2].avatar is None
    assert players[3].avatar == "owl"
    assert players[1].to_public_dict()["avatar"] == "fox"


def test_shot_and_item_counters_are_updated():
    mm = make_manager()
    mm.start_match(["a", "b"])
    shooter_seat = mm.state.turns.current_seat
    target_seat = other_seat(mm, shooter_seat)
    shooter = mm.state.get_player(shooter_seat)
    target = mm.state.get_player(target_seat)

    mm.state.magazine._shells = deque([ShellType.LIVE])
    mm.select_target(shooter_seat, target_seat)
    mm.shoot(shooter_seat)
    assert shooter.shots_fired == 1
    assert shooter.live_hits == 1
    assert shooter.damage_dealt == 1
    assert target.damage_taken == 1
    assert shooter.kills == 0

    # Blank shot: counts as fired, not as a live hit.
    blank_shooter_seat = mm.state.turns.current_seat
    blank_shooter = mm.state.get_player(blank_shooter_seat)
    blank_target = other_seat(mm, blank_shooter_seat)
    mm.state.magazine._shells = deque([ShellType.BLANK])
    mm.select_target(blank_shooter_seat, blank_target)
    mm.shoot(blank_shooter_seat)
    assert blank_shooter.shots_fired == 1
    assert blank_shooter.live_hits == 0
    assert blank_shooter.damage_dealt == 0

    # Item use is counted once per consumed item (by the current player).
    item_seat = mm.state.turns.current_seat
    item_player = mm.state.get_player(item_seat)
    item_player.add_item("BEER")
    mm.use_item(item_seat, "BEER")
    assert item_player.items_used == 1

    # A damaging pill counts as damage taken.
    item_player.add_item("PILLS")
    mm.rng.random = lambda: 0.99
    mm.use_item(item_seat, "PILLS")
    assert item_player.damage_taken == 1


def test_knife_kill_is_counted_separately():
    mm = make_manager()
    mm.start_match(["a", "b"])
    shooter_seat = mm.state.turns.current_seat
    target_seat = other_seat(mm, shooter_seat)
    shooter = mm.state.get_player(shooter_seat)
    target = mm.state.get_player(target_seat)
    target.hearts = 2
    shooter.sawed_off = True
    mm.state.magazine._shells = deque([ShellType.LIVE])

    mm.select_target(shooter_seat, target_seat)
    result = mm.shoot(shooter_seat)
    assert result["target_died"] is True
    assert shooter.kills == 1
    assert shooter.knife_kills == 1
    assert shooter.damage_dealt == 2


# ----------------------------------------------------------------------
# Storage stats + achievements
# ----------------------------------------------------------------------
def test_record_match_tracks_wins_losses_streaks_and_perfect_wins(tmp_path):
    path = profile_path(tmp_path)
    profile, _ = profiles_store.create("a", path=path)

    for _ in range(2):
        profiles_store.record_match(
            [{"name": "a", "won": True, "damage_taken": 0}], path=path)
    stats = profiles_store.get_profile(profile["id"], path)["stats"]
    assert stats["matches"] == 2
    assert stats["wins"] == 2
    assert stats["losses"] == 0
    assert stats["current_streak"] == 2
    assert stats["best_streak"] == 2
    assert stats["perfect_wins"] == 2

    profiles_store.record_match(
        [{"name": "a", "won": False, "damage_taken": 1}], path=path)
    stats = profiles_store.get_profile(profile["id"], path)["stats"]
    assert stats["matches"] == 3
    assert stats["losses"] == 1
    assert stats["current_streak"] == 0
    assert stats["best_streak"] == 2


def test_record_match_copies_revives_items_and_ignores_guests(tmp_path):
    path = profile_path(tmp_path)
    profile, _ = profiles_store.create("a", path=path)
    profiles_store.record_match([
        {
            "name": "a", "won": False,
            "revives_used": 2, "items_used": 3, "shots_fired": 4,
            "live_hits": 2, "damage_dealt": 3, "damage_taken": 1,
            "kills": 1, "knife_kills": 1,
        },
        {"name": "مهمان بدون پروفایل", "won": True},
    ], path=path)
    stats = profiles_store.get_profile(profile["id"], path)["stats"]
    assert stats["revives"] == 2
    assert stats["items_used"] == 3
    assert stats["shots_fired"] == 4
    assert stats["live_hits"] == 2
    assert stats["damage_dealt"] == 3
    assert stats["damage_taken"] == 1
    assert stats["kills"] == 1
    assert stats["knife_kills"] == 1
    # The guest did not create a profile.
    assert len(profiles_store.list_profiles(path)) == 2


def test_achievements_unlock_once_and_keep_timestamps(tmp_path):
    path = profile_path(tmp_path)
    profile, _ = profiles_store.create("a", path=path)
    profiles_store.record_match(
        [{"name": "a", "won": True, "damage_taken": 1}], path=path)
    unlocked = profiles_store.get_profile(profile["id"], path)["achievements"]
    assert "FIRST_WIN" in unlocked
    first_stamp = unlocked["FIRST_WIN"]

    profiles_store.record_match(
        [{"name": "a", "won": True, "damage_taken": 1}], path=path)
    unlocked = profiles_store.get_profile(profile["id"], path)["achievements"]
    assert unlocked["FIRST_WIN"] == first_stamp


def test_all_seven_achievements_can_unlock(tmp_path):
    path = profile_path(tmp_path)
    profile, _ = profiles_store.create("a", path=path)

    profiles_store.record_match([{
        "name": "a", "won": True, "damage_taken": 0,
        "revives_used": 1, "items_used": 10, "knife_kills": 1,
    }], path=path)
    for _ in range(4):
        profiles_store.record_match(
            [{"name": "a", "won": True, "damage_taken": 1}], path=path)
    for _ in range(5):
        profiles_store.record_match(
            [{"name": "a", "won": False, "damage_taken": 1}], path=path)

    unlocked = profiles_store.get_profile(profile["id"], path)["achievements"]
    expected = {"FIRST_WIN", "FIVE_WINS", "TEN_MATCHES", "COMEBACK",
                "KNIFE_KILL", "ITEM_MASTER", "UNTOUCHABLE"}
    assert expected.issubset(set(unlocked))

    # Re-evaluating does not create duplicate timestamps.
    before = dict(unlocked)
    achievements.unlock(profiles_store.get_profile(profile["id"], path))
    after = profiles_store.get_profile(profile["id"], path)["achievements"]
    assert before == after


def test_leaderboard_sorts_by_wins(tmp_path):
    path = profile_path(tmp_path)
    low, _ = profiles_store.create("کم", path=path)
    high, _ = profiles_store.create("زیاد", path=path)
    for _ in range(2):
        profiles_store.record_match(
            [{"name": "زیاد", "won": True}], path=path)
    profiles_store.record_match([{"name": "کم", "won": False}], path=path)
    rows = {row["name"]: row for row in profiles_store.leaderboard(path=path)}
    assert rows["زیاد"]["wins"] == 2
    assert rows["کم"]["matches"] == 1
    assert rows["کم"]["wins"] == 0


# ----------------------------------------------------------------------
# GameController: exactly one stats record per finished match
# ----------------------------------------------------------------------
def test_controller_records_profile_stats_exactly_once(tmp_path, monkeypatch):
    path = profile_path(tmp_path)
    monkeypatch.setattr(config, "PROFILES_FILE", path)
    first, _ = profiles_store.create("a", path=path)
    second, _ = profiles_store.create("b", path=path)

    controller = GameController(settings={"starting_items": 0})
    assert controller.start_local_match(["a", "b"])["ok"] is True
    state = controller.match.state
    shooter = state.turns.current_seat
    target = next(s for s in sorted(state.players) if s != shooter)
    state.get_player(target).hearts = 1
    state.magazine._shells = deque([ShellType.LIVE])

    controller.select_target(shooter, target)
    controller.shoot(shooter)
    # Multiple snapshots must not duplicate the stats record.
    controller.get_game_state()
    controller.get_game_state()

    stats_a = profiles_store.get_profile(first["id"], path)["stats"]
    stats_b = profiles_store.get_profile(second["id"], path)["stats"]
    assert stats_a["matches"] + stats_b["matches"] == 2
    winner_stats = stats_a if stats_a["wins"] else stats_b
    loser_stats = stats_b if stats_a["wins"] else stats_a
    assert winner_stats["wins"] == 1
    assert winner_stats["shots_fired"] == 1
    assert winner_stats["live_hits"] == 1
    assert winner_stats["kills"] == 1
    assert loser_stats["losses"] == 1
    assert loser_stats["damage_taken"] == 1


# ----------------------------------------------------------------------
# Bridge API
# ----------------------------------------------------------------------
def test_profile_api_crud_and_achievements(tmp_path, monkeypatch):
    path = profile_path(tmp_path)
    monkeypatch.setattr(config, "PROFILES_FILE", path)
    api = ShakcockApi()

    listed = api.get_profiles()
    assert listed["ok"] is True
    assert len(listed["profiles"]) == 1
    assert listed["active_id"]

    catalog = api.get_avatar_catalog()
    assert catalog["ok"] is True and len(catalog["avatars"]) == 8

    created = api.create_profile("مهدی", "owl")
    assert created["ok"] is True
    assert created["profile"]["name"] == "مهدی"
    assert created["active_id"] == created["profile"]["id"]
    profile_id = created["profile"]["id"]

    updated = api.update_profile(profile_id, "مهدی‌جان", "robot")
    assert updated["ok"] is True
    assert updated["profile"]["avatar"] == "robot"

    active = api.get_profile()
    assert active["ok"] is True and active["profile"]["name"] == "مهدی‌جان"

    achievements_payload = api.get_achievements(profile_id)
    assert achievements_payload["ok"] is True
    assert len(achievements_payload["catalog"]) == 7
    assert all(item["unlocked"] is False
               for item in achievements_payload["catalog"])

    set_active = api.set_active_profile(listed["active_id"])
    assert set_active["ok"] is True
    assert set_active["active_id"] == listed["active_id"]

    deleted = api.delete_profile(profile_id)
    assert deleted["ok"] is True
    assert all(p["id"] != profile_id for p in deleted["profiles"])


def test_profile_api_error_codes(tmp_path, monkeypatch):
    path = profile_path(tmp_path)
    monkeypatch.setattr(config, "PROFILES_FILE", path)
    api = ShakcockApi()

    assert api.create_profile("", "fox")["code"] == "BAD_NAME"
    assert api.create_profile("x" * 21, "fox")["code"] == "BAD_NAME"
    assert api.create_profile("a", "nope")["code"] == "BAD_AVATAR"
    assert api.create_profile("a", "fox")["ok"] is True
    assert api.create_profile("A", "fox")["code"] == "NAME_TAKEN"
    assert api.update_profile("missing", name="b")["code"] == "UNKNOWN_PROFILE"
    assert api.set_active_profile("missing")["code"] == "UNKNOWN_PROFILE"
    assert api.delete_profile("missing")["code"] == "UNKNOWN_PROFILE"

    only_id = api.get_profiles()["active_id"]
    # Keep only one profile, then deleting it must fail.
    for profile in list(api.get_profiles()["profiles"]):
        if profile["id"] != only_id:
            api.delete_profile(profile["id"])
    assert api.delete_profile(only_id)["code"] == "LAST_PROFILE"


def test_start_local_match_uses_local_profile_avatars(tmp_path, monkeypatch):
    path = profile_path(tmp_path)
    monkeypatch.setattr(config, "PROFILES_FILE", path)
    profiles_store.create("مهدی", "owl", path=path)
    api = ShakcockApi()
    result = api.start_local_match(["مهدی", "مهمان"])
    assert result["ok"] is True
    players = result["state"]["players"]
    assert players[0]["avatar"] == "owl"
    assert players[1]["avatar"] is None


# ----------------------------------------------------------------------
# Frontend wiring (static)
# ----------------------------------------------------------------------
def test_frontend_has_profiles_page_and_avatar_wiring():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    frontend = os.path.join(root, "frontend")

    html = open(os.path.join(frontend, "index.html"),
                encoding="utf-8").read()
    assert 'data-nav="profiles"' in html
    assert 'id="page-profiles"' in html
    for element_id in (
        "profile-select", "profile-name", "profile-avatar-grid",
        "btn-profile-save", "btn-profile-new", "btn-profile-delete",
        "profile-errors", "profile-stats", "profile-achievements",
    ):
        assert 'id="' + element_id + '"' in html

    app_js = open(os.path.join(frontend, "js", "app.js"),
                  encoding="utf-8").read()
    for method in ("get_profiles", "create_profile", "update_profile",
                   "set_active_profile", "delete_profile",
                   "get_avatar_catalog", "get_achievements"):
        assert method in app_js

    game_js = open(os.path.join(frontend, "js", "game.js"),
                   encoding="utf-8").read()
    assert "seat-avatar" in game_js
    assert "AVATAR_GLYPHS" in game_js

    css = open(os.path.join(frontend, "css", "game.css"),
               encoding="utf-8").read()
    assert ".seat-avatar" in css
    components = open(os.path.join(frontend, "css", "components.css"),
                      encoding="utf-8").read()
    assert ".profile-avatar" in components
    assert ".achievement.unlocked" in components
