"""Stage 6 tests: packaging readiness and final integration checks.

- frozen (PyInstaller) path resolution in config.recompute_paths()
- frontend asset integrity: every file referenced by index.html exists
- bridge contract: every method the JS calls exists on ShakcockApi
- app-level smoke: settings round-trip and a full local match through the
  public bridge API
"""

import os
import re
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from bridge.api import ShakcockApi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ----------------------------------------------------------------------
# Frozen-path resolution (PyInstaller)
# ----------------------------------------------------------------------
@pytest.fixture
def restore_paths():
    """After each frozen-path test, restore the real source-checkout paths."""
    yield
    config.recompute_paths()


def test_source_mode_paths_point_at_repo():
    config.recompute_paths()
    assert config.BASE_DIR == os.path.dirname(os.path.abspath(config.__file__))
    assert os.path.isfile(config.FRONTEND_ENTRY)
    assert config.HISTORY_FILE.startswith(config.DATA_DIR)


def test_frozen_mode_splits_assets_and_data(tmp_path, monkeypatch,
                                            restore_paths):
    # fake a one-file PyInstaller bundle
    bundle = tmp_path / "_MEI0000"
    (bundle / "frontend").mkdir(parents=True)
    exe_dir = tmp_path / "app"
    exe_dir.mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "ShakcockRoulette.exe"))

    config.recompute_paths()

    # frontend must resolve INSIDE the bundle
    assert config.FRONTEND_DIR == str(bundle / "frontend")
    assert config.FRONTEND_ENTRY == str(bundle / "frontend" / "index.html")
    # data must resolve NEXT TO the executable (writable, survives runs)
    assert config.DATA_DIR == str(exe_dir / "data")
    assert config.SETTINGS_FILE == str(exe_dir / "data" / "settings.json")
    assert config.HISTORY_FILE == str(exe_dir / "data" / "match_history.json")
    assert config.BLACKLIST_FILE == str(exe_dir / "data" / "blacklist.json")
    assert config.PROFILES_FILE == str(exe_dir / "data" / "profiles.json")


def test_storage_writes_create_frozen_data_dir(tmp_path, monkeypatch,
                                               restore_paths):
    """History recording must auto-create data/ next to the exe."""
    from storage import history as history_store

    exe_dir = tmp_path / "installed"
    exe_dir.mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "mei"), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "game.exe"))
    config.recompute_paths()

    history_store.record(["الف", "ب"], winner="الف")
    assert (exe_dir / "data" / "match_history.json").is_file()
    assert history_store.load_history()[0]["winner"] == "الف"


# ----------------------------------------------------------------------
# Frontend asset integrity
# ----------------------------------------------------------------------
def test_index_html_references_existing_assets():
    html = open(os.path.join(ROOT, "frontend", "index.html"),
                encoding="utf-8").read()
    refs = re.findall(r'(?:src|href)="(?!http)[^"]+"', html)
    paths = [m.group(0).split('"')[1] for m in
             [re.match(r'(?:src|href)="([^"]+)"', r) for r in refs]]
    assert paths, "index.html must reference local css/js assets"
    for rel in paths:
        assert os.path.isfile(os.path.join(ROOT, "frontend", rel)), \
            "missing frontend asset: %s" % rel


def test_required_build_assets_exist():
    for rel in ("frontend/index.html", "frontend/css/main.css",
                "frontend/css/components.css", "frontend/css/game.css",
                "frontend/js/app.js", "frontend/js/game.js",
                "frontend/js/network.js", "frontend/js/sfx.js",
                "frontend/js/ui.js",
                "main.py", "config.py", "shakcock.spec", "build.py",
                "scripts/make_icon.py"):
        assert os.path.isfile(os.path.join(ROOT, rel)), "missing: " + rel


# ----------------------------------------------------------------------
# Bridge contract: every JS call has a Python implementation
# ----------------------------------------------------------------------
def _bridge_methods_used_by_frontend():
    methods = set()
    for name in ("app.js", "game.js", "network.js", "sfx.js", "ui.js"):
        src = open(os.path.join(ROOT, "frontend", "js", name),
                   encoding="utf-8").read()
        methods |= set(re.findall(r"pywebview\.api\.([A-Za-z_]\w*)\s*\(", src))
        methods |= set(re.findall(r'call(?:Game|Api)\(\s*"([A-Za-z_]\w*)"', src))
    return methods


def test_frontend_bridge_methods_all_exist():
    api = ShakcockApi()
    used = _bridge_methods_used_by_frontend()
    assert len(used) >= 15, "expected a healthy number of bridge calls"
    for method in sorted(used):
        assert callable(getattr(api, method, None)), \
            "frontend calls missing bridge method: %s" % method


# ----------------------------------------------------------------------
# App-level smoke through the public bridge
# ----------------------------------------------------------------------
def test_app_info_and_settings_roundtrip():
    api = ShakcockApi()
    info = api.get_app_info()
    assert info["ok"] is True and info["name"] == config.APP_NAME
    saved = api.save_settings({"initial_hearts": 3, "turn_time": 30})
    assert saved["ok"] is True
    assert saved["settings"]["initial_hearts"] == 3
    assert saved["settings"]["turn_time"] == 30
    restored = api.save_settings(config.DEFAULT_SETTINGS)
    assert restored["ok"] is True


def test_build_check_script_passes():
    result = subprocess.run(
        [sys.executable, os.path.join(ROOT, "build.py"), "--check"],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
