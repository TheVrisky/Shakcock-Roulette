"""Stage 7 tests: items, inventory, bots using items, between-hand shop."""

import json
import os
import random
import sys
import time
from collections import deque

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bridge.api import ShakcockApi
from bridge.tst_room import TestRoom
from core import items as item_catalog
from core.ammunition import ShellType
from core.game_state import GamePhase
from core.match_manager import MatchError, MatchManager
from core.player import Player
from network.client import GameClient
from network.server import GameServer


def make_manager(seed=0, **settings):
    return MatchManager(settings=settings, rng=random.Random(seed))


def other_seat(mm, seat):
    return next(s for s in sorted(mm.state.players) if s != seat)


def end_match_with_live_shell(mm):
    """Drop both players to 1 heart, then force a live shell and fire."""
    for player in mm.state.players.values():
        player.hearts = 1
    mm.state.magazine._shells = deque([ShellType.LIVE])
    current = mm.state.turns.current_seat
    target = other_seat(mm, current)
    mm.select_target(current, target)
    result = mm.shoot(current)
    assert result["target_died"] is True
    assert mm.state.phase == GamePhase.MATCH_ENDED
    return current, target


# ----------------------------------------------------------------------
# Catalog / config / inventory
# ----------------------------------------------------------------------
def test_item_catalog_has_all_six_items():
    catalog = item_catalog.catalog()
    assert [entry["id"] for entry in catalog] == [
        "LOOP", "MAGNIFIER", "BEER", "CIGARETTES", "KNIFE", "PILLS",
    ]
    for entry in catalog:
        assert entry["name"]
        assert entry["icon"]
        assert entry["description"]
        assert entry["color"]


def test_item_catalog_normalize_and_copy():
    assert item_catalog.normalize(" magnifier ") == "MAGNIFIER"
    assert item_catalog.normalize("nope") is None
    assert item_catalog.normalize(123) is None
    definition = item_catalog.definition("LOOP")
    definition["name"] = "changed"
    assert item_catalog.name("LOOP") == "لوپ"


def test_inventory_slots_allow_duplicates_and_respect_capacity():
    player = Player("a", 1, 5)
    assert player.add_item("BEER") is True
    assert player.add_item("BEER") is True
    assert player.add_item("BEER", max_slots=2) is False
    assert player.inventory == ["BEER", "BEER"]
    assert player.has_item("beer") is True
    assert player.remove_item("BEER") is True
    assert player.inventory == ["BEER"]
    assert player.remove_item("KNIFE") is False
    public = player.to_public_dict()
    assert public["inventory"] == ["BEER"]


def test_starting_items_are_dealt_and_do_not_shift_match_rng():
    no_items = make_manager(seed=42, starting_items=0)
    no_items.start_match(["a", "b"])
    with_items = make_manager(seed=42, starting_items=3)
    with_items.start_match(["a", "b"])

    assert all(len(p.inventory) == 3 for p in with_items.state.players.values())
    assert all(item_catalog.is_valid(i)
               for p in with_items.state.players.values()
               for i in p.inventory)
    # Item dealing uses its own RNG stream: starter and shells stay identical.
    assert no_items.state.starter_seat == with_items.state.starter_seat
    assert list(no_items.state.magazine._shells) == \
        list(with_items.state.magazine._shells)


# ----------------------------------------------------------------------
# Item effects
# ----------------------------------------------------------------------
def test_magnifier_returns_private_shells_and_removes_item():
    mm = make_manager(starting_items=0)
    mm.start_match(["a", "b"])
    seat = mm.state.turns.current_seat
    player = mm.state.get_player(seat)
    player.add_item("MAGNIFIER")
    assert mm.state.magazine.remaining() >= 2
    expected = [s.value for s in mm.state.magazine.peek_many(2)]

    result = mm.use_item(seat, "MAGNIFIER")
    assert result["effect"] == "MAGNIFIER"
    assert result["private"]["shells"] == expected
    assert player.has_item("MAGNIFIER") is False
    assert mm.state.turns.current_seat == seat

    # Private shells must never appear in the public snapshot.
    public_json = json.dumps(mm.state.to_public_state([]))
    assert '"LIVE"' not in public_json
    assert '"BLANK"' not in public_json


def test_beer_ejects_the_next_shell_without_shooting():
    mm = make_manager(starting_items=0)
    mm.start_match(["a", "b"])
    seat = mm.state.turns.current_seat
    player = mm.state.get_player(seat)
    player.add_item("BEER")
    mm.state.magazine._shells = deque([
        ShellType.LIVE, ShellType.BLANK, ShellType.LIVE,
    ])

    result = mm.use_item(seat, "BEER")
    assert result["effect"] == "BEER"
    assert result["ejected"] == "LIVE"
    assert result["magazine_rebuilt"] is False
    assert mm.state.magazine.remaining() == 2
    assert mm.state.turns.current_seat == seat
    assert player.has_item("BEER") is False


def test_cigarettes_heal_one_and_reject_at_full_health():
    mm = make_manager(starting_items=0)
    mm.start_match(["a", "b"])
    seat = mm.state.turns.current_seat
    player = mm.state.get_player(seat)
    player.add_item("CIGARETTES")
    player.take_damage(2)
    before = player.hearts

    result = mm.use_item(seat, "CIGARETTES")
    assert result["effect"] == "CIGARETTES"
    assert result["healed"] == 1
    assert player.hearts == before + 1

    player.add_item("CIGARETTES")
    player.heal(99)
    with pytest.raises(MatchError) as excinfo:
        mm.use_item(seat, "CIGARETTES")
    assert excinfo.value.code == "FULL_HEALTH"
    assert player.has_item("CIGARETTES") is True


def test_knife_doubles_the_next_shot_and_is_consumed():
    mm = make_manager(starting_items=0)
    mm.start_match(["a", "b"])
    seat = mm.state.turns.current_seat
    target = other_seat(mm, seat)
    player = mm.state.get_player(seat)
    victim = mm.state.get_player(target)
    player.add_item("KNIFE")
    mm.state.magazine._shells = deque([ShellType.LIVE, ShellType.BLANK])

    used = mm.use_item(seat, "KNIFE")
    assert used["effect"] == "KNIFE"
    assert player.sawed_off is True

    before = victim.hearts
    mm.select_target(seat, target)
    result = mm.shoot(seat)
    assert result["shell"] == "LIVE"
    assert result["damage"] == 2
    assert victim.hearts == before - 2
    assert player.sawed_off is False


def test_loop_keeps_the_turn_for_exactly_one_shot():
    mm = make_manager(starting_items=0)
    mm.start_match(["a", "b"])
    seat = mm.state.turns.current_seat
    target = other_seat(mm, seat)
    player = mm.state.get_player(seat)
    player.add_item("LOOP")
    mm.state.magazine._shells = deque([ShellType.BLANK, ShellType.BLANK])

    mm.use_item(seat, "LOOP")
    mm.select_target(seat, target)
    first = mm.shoot(seat)
    assert first["next_turn_seat"] == seat
    assert mm.state.turns.current_seat == seat
    assert player.loop_active is False  # spent on the shot

    mm.select_target(seat, target)
    second = mm.shoot(seat)
    assert second["next_turn_seat"] == target


def test_pills_heal_two(monkeypatch):
    mm = make_manager(starting_items=0)
    mm.start_match(["a", "b"])
    seat = mm.state.turns.current_seat
    player = mm.state.get_player(seat)
    player.add_item("PILLS")
    player.take_damage(3)
    monkeypatch.setattr(mm.rng, "random", lambda: 0.0)

    result = mm.use_item(seat, "PILLS")
    assert result["outcome"] == "HEAL"
    assert result["healed"] == 2
    assert player.hearts == player.max_hearts - 1


def test_pills_can_kill_the_current_player_and_end_the_match(monkeypatch):
    mm = make_manager(starting_items=0)
    mm.start_match(["a", "b"])
    seat = mm.state.turns.current_seat
    player = mm.state.get_player(seat)
    player.add_item("PILLS")
    player.hearts = 1
    monkeypatch.setattr(mm.rng, "random", lambda: 0.99)

    result = mm.use_item(seat, "PILLS")
    assert result["outcome"] == "DAMAGE"
    assert result["died"] is True
    assert result["match_ended"] is True
    assert mm.state.phase == GamePhase.MATCH_ENDED
    assert mm.state.winner_seat == other_seat(mm, seat)


def test_timeout_clears_pending_item_effects():
    mm = make_manager(starting_items=0)
    mm.start_match(["a", "b"])
    seat = mm.state.turns.current_seat
    player = mm.state.get_player(seat)
    player.add_item("KNIFE")
    player.add_item("LOOP")
    mm.use_item(seat, "KNIFE")
    mm.use_item(seat, "LOOP")
    assert player.sawed_off and player.loop_active

    mm.force_end_turn()
    assert player.sawed_off is False
    assert player.loop_active is False


# ----------------------------------------------------------------------
# Between-hand shop
# ----------------------------------------------------------------------
def test_shop_offers_one_pick_per_player_and_restarts_the_match():
    mm = make_manager(starting_items=0, shop_choices=3)
    mm.start_match(["a", "b"])
    end_match_with_live_shell(mm)

    state = mm.open_shop()
    assert state.phase == GamePhase.SHOP
    assert state.shop is not None
    assert sorted(state.shop.keys()) == [1, 2]
    for entry in state.shop.values():
        assert len(entry["offer"]) == 3
        assert entry["picked"] is None

    seat = 1
    offer = state.shop[seat]["offer"]
    chosen = offer[0]
    before = list(mm.state.get_player(seat).inventory)
    mm.shop_pick(seat, chosen)
    assert state.shop[seat]["picked"] == chosen
    assert mm.state.get_player(seat).inventory == before + [chosen]

    with pytest.raises(MatchError) as excinfo:
        mm.shop_pick(seat, offer[1])
    assert excinfo.value.code == "ALREADY_PICKED"

    with pytest.raises(MatchError) as excinfo:
        mm.finish_shop()
    assert excinfo.value.code == "SHOP_INCOMPLETE"

    mm.shop_pick(2, None)
    assert state.shop[2]["picked"] == "__SKIP__"
    mm.finish_shop()
    assert mm.state.phase == GamePhase.PLAYING
    assert mm.state.shop is None
    assert mm.state.get_player(seat).has_item(chosen)


def test_shop_rejects_items_that_are_not_offered():
    mm = make_manager(starting_items=0, shop_choices=2)
    mm.start_match(["a", "b"])
    end_match_with_live_shell(mm)
    mm.open_shop()
    offer = mm.state.shop[1]["offer"]
    not_offered = next(i for i in item_catalog.ITEM_IDS if i not in offer)
    with pytest.raises(MatchError) as excinfo:
        mm.shop_pick(1, not_offered)
    assert excinfo.value.code == "ITEM_NOT_OFFERED"
    assert mm.state.shop[1]["picked"] is None


def test_shop_rejects_full_inventory_without_spending_the_pick():
    mm = make_manager(starting_items=0, max_inventory=2, shop_choices=2)
    mm.start_match(["a", "b"])
    end_match_with_live_shell(mm)
    mm.open_shop()
    player = mm.state.get_player(1)
    player.inventory = ["BEER", "BEER"]
    offer = mm.state.shop[1]["offer"]
    with pytest.raises(MatchError) as excinfo:
        mm.shop_pick(1, offer[0])
    assert excinfo.value.code == "INVENTORY_FULL"
    assert mm.state.shop[1]["picked"] is None
    mm.shop_pick(1, None)
    assert mm.state.shop[1]["picked"] == "__SKIP__"


def test_prepare_next_match_finishes_an_open_shop():
    mm = make_manager(starting_items=0)
    mm.start_match(["a", "b"])
    end_match_with_live_shell(mm)
    mm.open_shop()
    mm.shop_pick(1, None)
    mm.shop_pick(2, None)
    state = mm.prepare_next_match()
    assert state.phase == GamePhase.PLAYING
    assert state.shop is None


# ----------------------------------------------------------------------
# Bots (test room) use items and pick in the shop
# ----------------------------------------------------------------------
def test_test_room_bot_uses_knife_then_shoots_same_turn():
    room = TestRoom(settings={"starting_items": 0})
    room.start("human", 1)
    state = room.controller.match.state
    state.turns._current = 2  # make sure the bot holds the turn
    bot = state.get_player(2)
    bot.inventory = ["KNIFE"]
    bot.hearts = 3
    state.magazine._shells = deque([ShellType.LIVE, ShellType.LIVE])

    step = room.bot_step()
    assert step["ok"] is True and step["acted"] is True
    assert step["item"] == "KNIFE"
    assert step["shell"] == "LIVE"
    assert step["damage"] == 2
    assert bot.sawed_off is False  # spent on the shot


def test_test_room_bot_heals_before_shooting():
    room = TestRoom(settings={"starting_items": 0})
    room.start("human", 1)
    state = room.controller.match.state
    state.turns._current = 2
    bot = state.get_player(2)
    bot.inventory = ["CIGARETTES"]
    bot.take_damage(2)
    hearts = bot.hearts

    step = room.bot_step()
    assert step["item"] == "CIGARETTES"
    assert bot.hearts == hearts + 1
    assert step["shell"] in ("LIVE", "BLANK")
    assert step["acted"] is True


def test_test_room_bot_magnifier_records_memory_then_shoots():
    room = TestRoom(settings={"starting_items": 0})
    room.start("human", 1)
    state = room.controller.match.state
    state.turns._current = 2
    bot = state.get_player(2)
    bot.inventory = ["MAGNIFIER"]
    expected = [s.value for s in state.magazine.peek_many(2)]

    step = room.bot_step()
    assert step["item"] == "MAGNIFIER"
    assert step["item_private"]["shells"] == expected
    assert step["shell"] in ("LIVE", "BLANK")
    # one revealed shell was consumed by the shot; the next remains known
    assert room.bot_memory.get(2) == expected[1:]


def test_test_room_shop_auto_picks_for_bots_only():
    room = TestRoom(settings={"starting_items": 0, "shop_choices": 3})
    room.start("human", 1)
    state = room.controller.match.state
    state.phase = GamePhase.MATCH_ENDED
    state.winner_seat = 1

    result = room.open_shop()
    assert result["ok"] is True
    assert state.phase == GamePhase.SHOP
    assert state.shop[2]["picked"] is not None  # bot picked or skipped
    assert state.shop[1]["picked"] is None       # human still choosing

    choice = state.shop[1]["offer"][0]
    assert room.shop_pick(choice)["ok"] is True
    assert room.finish_shop()["ok"] is True
    assert state.phase == GamePhase.PLAYING


# ----------------------------------------------------------------------
# Network: magnifier privacy + shop routing
# ----------------------------------------------------------------------
def make_network_pair(settings=None):
    settings = dict(settings or {})
    settings.setdefault("initial_hearts", 3)
    settings.setdefault("starting_items", 0)
    server = GameServer(host_name="میزبان", host="127.0.0.1", port=0,
                        settings=settings)
    server.start()
    client = GameClient(name="مهمان")
    client.connect("127.0.0.1", server.port, timeout=3.0)
    return server, client


def wait_for(predicate, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_network_magnifier_is_private_to_the_actor():
    server, client = make_network_pair()
    try:
        server.start_match()
        state = server.current_state()
        current = state["turn_seat"]
        player = server._ctrl.match.state.get_player(current)
        player.add_item("MAGNIFIER")
        if current == 1:
            result = server.host_use_item("MAGNIFIER")
        else:
            result = client.use_item("MAGNIFIER")
        assert result["ok"] is True
        assert result["result"]["private"]["shells"]
        # The public state (seen by the host and every client) never carries
        # the revealed shells.
        assert wait_for(lambda: '"LIVE"' not in json.dumps(
            server.current_state()))
        assert '"LIVE"' not in json.dumps(server.current_state())
        assert '"BLANK"' not in json.dumps(server.current_state())
        assert '"LIVE"' not in json.dumps(client.latest_state or {})
    finally:
        client.close()
        server.stop()


def test_network_shop_routes_each_player_to_their_own_offer():
    server, client = make_network_pair()
    try:
        server.start_match()
        # Finish the match quickly with one live shell.
        for seat in (1, 2):
            server._ctrl.match.state.get_player(seat).hearts = 1
        server._ctrl.match.state.magazine._shells = deque([ShellType.LIVE])
        current = server.current_state()["turn_seat"]
        if current == 1:
            server.host_select_target(2)
            server.host_shoot()
        else:
            client.select_target(1)
            client.shoot()
        assert server.current_state()["phase"] == "MATCH_ENDED"

        opened = server.host_action("open_shop")
        assert opened["ok"] is True
        assert server.current_state()["phase"] == "SHOP"
        shop = server.current_state()["shop"]
        host_offer = shop[1]["offer"][0]
        client_offer = shop[2]["offer"][0]

        assert server.host_shop_pick(host_offer)["ok"] is True
        assert client.shop_pick(client_offer)["ok"] is True
        finished = server.host_action("finish_shop")
        assert finished["ok"] is True
        assert server.current_state()["phase"] == "PLAYING"
        assert server._ctrl.match.state.get_player(1).has_item(host_offer)
        assert server._ctrl.match.state.get_player(2).has_item(client_offer)
    finally:
        client.close()
        server.stop()


# ----------------------------------------------------------------------
# Bridge contract + frontend wiring
# ----------------------------------------------------------------------
def test_api_catalog_and_private_magnifier_routing():
    api = ShakcockApi()
    catalog = api.get_item_catalog()
    assert catalog["ok"] is True
    assert len(catalog["items"]) == 6

    api.start_local_match(["a", "b"])
    seat = api.game.match.state.turns.current_seat
    api.game.match.state.get_player(seat).add_item("MAGNIFIER")
    result = api.use_item(seat, "MAGNIFIER")
    assert result["ok"] is True
    assert result["result"]["private"]["shells"]

    public_json = json.dumps(api.get_game_state()["state"])
    assert '"LIVE"' not in public_json
    assert '"BLANK"' not in public_json


def test_frontend_has_inventory_and_shop_wiring():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    frontend = os.path.join(root, "frontend")

    html = open(os.path.join(frontend, "index.html"),
                encoding="utf-8").read()
    assert "css/items.css" in html
    assert "js/items.js" in html
    for element_id in (
        "inventory-panel", "inventory-slots", "private-info",
        "shop-overlay", "shop-players", "btn-open-shop", "btn-shop-finish",
    ):
        assert 'id="' + element_id + '"' in html

    items_js = open(os.path.join(frontend, "js", "items.js"),
                    encoding="utf-8").read()
    assert "get_item_catalog" in items_js
    assert "renderInventory" in items_js
    assert "renderShop" in items_js
    assert "showPrivate" in items_js

    game_js = open(os.path.join(frontend, "js", "game.js"),
                   encoding="utf-8").read()
    assert "Items.renderInventory" in game_js
    assert "Items.renderShop" in game_js
    assert "setViewerSeat" in game_js
    assert "shop_pick" in game_js
