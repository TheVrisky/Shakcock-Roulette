"""Stage 1 tests: project base, config validation, settings storage, bridge API."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from bridge.api import ShakcockApi
from storage import settings as settings_store


# ----------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------
def test_default_settings_match_design_doc():
    s = config.DEFAULT_SETTINGS
    assert s["initial_hearts"] == 5
    assert s["magazine_min"] == 8
    assert s["magazine_max"] == 15
    assert s["turn_time"] == 15
    assert s["reconnect_time"] == 15
    assert s["restart_countdown"] == 5


def test_validate_settings_accepts_valid_values():
    clean, errors = config.validate_settings({
        "initial_hearts": 3,
        "magazine_min": 8,
        "magazine_max": 15,
        "turn_time": 30,
        "reconnect_time": 20,
        "restart_countdown": 10,
        "sfx_enabled": False,
    })
    assert errors == []
    assert clean["initial_hearts"] == 3
    assert clean["magazine_min"] == 8
    assert clean["magazine_max"] == 15
    assert clean["turn_time"] == 30
    assert clean["sfx_enabled"] is False


def test_validate_settings_rejects_invalid_values():
    clean, errors = config.validate_settings({
        "initial_hearts": 0,
        "magazine_min": 99,
        "magazine_max": "abc",
        "turn_time": 4,
    })
    assert len(errors) >= 4
    # invalid values fall back to defaults
    assert clean["initial_hearts"] == config.DEFAULT_SETTINGS["initial_hearts"]
    assert clean["magazine_min"] == config.DEFAULT_SETTINGS["magazine_min"]


def test_validate_settings_partial_update_missing_keys_ok():
    clean, errors = config.validate_settings({"turn_time": 45})
    assert errors == []
    assert clean["turn_time"] == 45
    assert clean["initial_hearts"] == 5  # default kept


def test_validate_settings_magazine_bounds_are_fixed_rules():
    # stage 7: magazine bounds are engine rules (8..15), not user-tunable
    clean, errors = config.validate_settings({"magazine_min": 4, "magazine_max": 20})
    assert any("magazine_min" in e for e in errors)
    assert clean["magazine_min"] == config.DEFAULT_SETTINGS["magazine_min"]
    assert 8 <= clean["magazine_max"] <= 15
    assert clean["magazine_min"] <= clean["magazine_max"]
    clean2, errors2 = config.validate_settings({"rounds_per_game": 0})
    assert any("rounds_per_game" in e for e in errors2)
    clean3, errors3 = config.validate_settings({"rounds_per_game": 12})
    assert errors3 == []
    assert clean3["rounds_per_game"] == 12


def test_validate_settings_sound_and_graphics_keys():
    clean, errors = config.validate_settings({
        "sfx_enabled": True,
        "sfx_volume": 85,
        "scanlines_enabled": False,
        "animations_enabled": False,
    })
    assert errors == []
    assert clean["sfx_enabled"] is True
    assert clean["sfx_volume"] == 85
    assert clean["scanlines_enabled"] is False
    assert clean["animations_enabled"] is False
    # out-of-range volume falls back to the default
    clean2, errors2 = config.validate_settings({"sfx_volume": 300})
    assert errors2
    assert clean2["sfx_volume"] == config.DEFAULT_SETTINGS["sfx_volume"]


# ----------------------------------------------------------------------
# Settings storage
# ----------------------------------------------------------------------
def test_settings_roundtrip(tmp_path):
    path = str(tmp_path / "settings.json")
    clean, errors = settings_store.save_settings({"turn_time": 45}, path=path)
    assert errors == []
    assert clean["turn_time"] == 45
    loaded = settings_store.load_settings(path=path)
    assert loaded["turn_time"] == 45
    # untouched values keep defaults
    assert loaded["initial_hearts"] == 5


def test_settings_missing_file_returns_defaults(tmp_path):
    path = str(tmp_path / "does_not_exist.json")
    loaded = settings_store.load_settings(path=path)
    assert loaded == config.DEFAULT_SETTINGS


def test_settings_corrupt_file_returns_defaults(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text("{not valid json!!", encoding="utf-8")
    loaded = settings_store.load_settings(path=str(path))
    assert loaded == config.DEFAULT_SETTINGS


def test_settings_invalid_input_not_saved(tmp_path):
    path = str(tmp_path / "settings.json")
    clean, errors = settings_store.save_settings({"turn_time": 9999}, path=path)
    assert errors
    assert not os.path.exists(path)


def test_settings_file_is_valid_json(tmp_path):
    path = str(tmp_path / "settings.json")
    settings_store.save_settings({}, path=path)
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    assert data["initial_hearts"] == 5


# ----------------------------------------------------------------------
# Bridge API
# ----------------------------------------------------------------------
def test_api_get_app_info():
    api = ShakcockApi()
    info = api.get_app_info()
    assert info["ok"] is True
    assert info["name"] == config.APP_NAME
    assert info["version"] == config.APP_VERSION
    assert info["platform"]


def test_api_save_settings_reports_errors():
    api = ShakcockApi()
    res = api.save_settings({"turn_time": 1})
    assert res["ok"] is False
    assert res["errors"]
    assert res["settings"]["turn_time"] == 15  # reset to default


def test_api_save_settings_valid_update():
    api = ShakcockApi()
    res = api.save_settings({"turn_time": 60})
    assert res["ok"] is True
    assert res["errors"] == []
    assert res["settings"]["turn_time"] == 60


# ----------------------------------------------------------------------
# Frontend files exist
# ----------------------------------------------------------------------
def test_frontend_files_exist():
    base = config.FRONTEND_DIR
    for rel in ("index.html", "css/main.css", "css/components.css", "js/app.js", "js/ui.js"):
        assert os.path.exists(os.path.join(base, rel)), f"missing frontend file: {rel}"


def test_index_html_has_menu_items():
    with open(config.FRONTEND_ENTRY, encoding="utf-8") as fh:
        html = fh.read()
    for item in ("ساخت سرور", "پیوستن به سرور", "تنظیمات", "راهنمای بازی", "درباره برنامه", "خروج"):
        assert item in html, f"menu item missing: {item}"
