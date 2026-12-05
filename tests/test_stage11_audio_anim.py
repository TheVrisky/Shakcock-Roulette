"""Stage 11 tests: music settings, synthesised audio contract and the
advanced UI animations.

Real audio playback cannot be asserted in pytest, so these tests focus on
the static contract: the new settings round-trip through config, the JS
modules expose the expected API, no external audio assets are referenced,
and the animation classes/media queries exist.  Existing behaviour from
stages 1-10 is covered by the other test modules.
"""

import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from bridge.api import ShakcockApi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND = os.path.join(ROOT, "frontend")
JS_DIR = os.path.join(FRONTEND, "js")
CSS_DIR = os.path.join(FRONTEND, "css")


def _read(rel_path):
    with open(os.path.join(ROOT, rel_path), encoding="utf-8") as handle:
        return handle.read()


# ----------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------
def test_default_settings_have_music():
    assert config.DEFAULT_SETTINGS["music_enabled"] is True
    assert config.DEFAULT_SETTINGS["music_volume"] == 35


def test_validate_settings_accepts_music_volume():
    clean, errors = config.validate_settings({"music_volume": 60})
    assert errors == []
    assert clean["music_volume"] == 60


def test_validate_settings_rejects_bad_music_volume():
    clean, errors = config.validate_settings({"music_volume": 140})
    assert clean["music_volume"] == config.DEFAULT_SETTINGS["music_volume"]
    assert any("music_volume" in message for message in errors)


def test_validate_settings_rejects_non_numeric_music_volume():
    clean, errors = config.validate_settings({"music_volume": "loud"})
    assert clean["music_volume"] == config.DEFAULT_SETTINGS["music_volume"]
    assert errors


def test_old_settings_without_music_get_defaults():
    clean, errors = config.validate_settings({"initial_hearts": 4})
    assert errors == []
    assert clean["music_enabled"] is True
    assert clean["music_volume"] == 35


def test_music_enabled_is_coerced_to_bool():
    clean, _ = config.validate_settings({"music_enabled": 0})
    assert clean["music_enabled"] is False
    clean, _ = config.validate_settings({"music_enabled": 1})
    assert clean["music_enabled"] is True


def test_app_version_is_stage_11():
    assert config.APP_VERSION == "0.6.0"


# ----------------------------------------------------------------------
# Frontend: markup and settings wiring
# ----------------------------------------------------------------------
def test_index_html_has_music_controls_and_script():
    html = _read("frontend/index.html")
    assert 'id="set-music"' in html
    assert 'name="music_enabled"' in html
    assert 'id="set-music-volume"' in html
    assert 'name="music_volume"' in html
    assert 'id="music-volume-hint"' in html
    assert 'src="js/music.js"' in html
    # music.js must load before app.js reads window.Music
    assert html.index('src="js/music.js"') < html.index('src="js/app.js"')


def test_app_js_wires_music_settings():
    src = _read("frontend/js/app.js")
    assert "music_enabled" in src
    assert "music_volume" in src
    assert "Music.setEnabled" in src
    assert "Music.setVolume" in src
    assert "Music.init" in src


# ----------------------------------------------------------------------
# music.js contract
# ----------------------------------------------------------------------
def test_music_module_exists_and_exposes_api():
    src = _read("frontend/js/music.js")
    assert "window.Music = Music" in src
    for member in ("setEnabled", "setVolume", "play", "stop",
                   "currentScene", "unlock", "init"):
        assert member in src, "music.js missing API member: " + member


def test_music_module_is_pure_webaudio():
    src = _read("frontend/js/music.js").lower()
    for forbidden in (".mp3", ".ogg", ".wav", "http://", "https://"):
        assert forbidden not in src, "music.js must not reference " + forbidden


def test_music_scenes_are_referenced_by_game_and_network():
    combined = (_read("frontend/js/app.js") +
                _read("frontend/js/game.js") +
                _read("frontend/js/network.js"))
    for scene in ("menu", "lobby", "game", "shop", "victory"):
        assert ('"' + scene + '"') in combined, "scene not used: " + scene


# ----------------------------------------------------------------------
# sfx.js contract
# ----------------------------------------------------------------------
def test_sfx_keeps_existing_api_and_gains_new_sounds():
    src = _read("frontend/js/sfx.js")
    assert "window.SFX = SFX" in src
    for member in ("play", "setEnabled", "setVolume", "getVolume",
                   "init", "unlock"):
        assert member in src, "sfx.js lost API member: " + member
    for sound in ("revive", "heal", "shop", "pick", "achievement",
                  "reconnect", "spectator", "warning"):
        assert '"' + sound + '"' in src, "sfx.js missing sound: " + sound


def test_sfx_stays_synthesised_only():
    src = _read("frontend/js/sfx.js").lower()
    for forbidden in (".mp3", ".ogg", ".wav", "http://", "https://"):
        assert forbidden not in src


# ----------------------------------------------------------------------
# Animations
# ----------------------------------------------------------------------
def test_css_has_new_animation_classes():
    css = "".join(_read("frontend/css/" + name) for name in (
        "main.css", "components.css", "game.css", "items.css"))
    for cls in ("seat-heal", "seat-hit", "seat-death", "item-used",
                "shop-card-in", "shop-card-picked", "winner-pop",
                "achievement-in", "reconnect-in"):
        assert "." + cls in css, "missing animation class: " + cls


def test_no_animations_class_still_disables_everything():
    css = _read("frontend/css/main.css")
    assert "body.no-animations" in css
    assert "animation: none !important" in css


def test_prefers_reduced_motion_is_respected():
    css = _read("frontend/css/main.css")
    assert "prefers-reduced-motion" in css


def test_frontend_has_no_external_media_urls():
    html = _read("frontend/index.html")
    css = "".join(_read("frontend/css/" + name) for name in (
        "main.css", "components.css", "game.css", "items.css"))
    combined = html + css
    assert not re.search(r'(?:src|href)="https?://', combined)
    assert ".mp3" not in combined.lower()
    assert ".wav" not in combined.lower()
    assert ".ogg" not in combined.lower()


# ----------------------------------------------------------------------
# Bridge / packaging regression
# ----------------------------------------------------------------------
def test_music_bridge_method_exists():
    api = ShakcockApi()
    # music.js calls get_settings() during init
    assert callable(getattr(api, "get_settings", None))


def test_index_html_assets_all_exist():
    html = _read("frontend/index.html")
    refs = re.findall(r'(?:src|href)="(?!http)([^"]+)"', html)
    assert refs
    for rel in refs:
        assert os.path.isfile(os.path.join(FRONTEND, rel)), \
            "missing frontend asset: " + rel
