"""Build a distributable bundle of Shakcock Roulette (stage 6).

Usage:
    python build.py            # build via shakcock.spec into dist/
    python build.py --check    # only verify the toolchain and assets

Requirements:
    pip install pyinstaller   (plus the normal requirements.txt)

Output:
    dist/ShakcockRoulette/    run ShakcockRoulette(.exe) from there

Notes:
    - data/ (settings, history, blacklist, profiles) is created next to
      the executable on first run, so users keep their data across runs.
    - The frontend is bundled read-only; editing it requires a rebuild.
"""

import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SPEC = os.path.join(ROOT, "shakcock.spec")
DIST_DIR = os.path.join(ROOT, "dist", "ShakcockRoulette")

REQUIRED_ASSETS = [
    "frontend/index.html",
    "frontend/css/main.css",
    "frontend/css/components.css",
    "frontend/css/game.css",
    "frontend/js/app.js",
    "frontend/js/game.js",
    "frontend/js/network.js",
    "frontend/js/sfx.js",
    "frontend/js/ui.js",
    "main.py",
    "config.py",
]


def ensure_icon():
    """Generate assets/icon.ico when missing (needs Pillow).

    The .ico is a build artifact, not a source file — it is regenerated
    from scripts/make_icon.py's recipe so fresh checkouts can build.
    """
    icon = os.path.join(ROOT, "assets", "icon.ico")
    if os.path.exists(icon):
        return True
    script = os.path.join(ROOT, "scripts", "make_icon.py")
    if os.path.exists(script):
        try:
            result = subprocess.run([sys.executable, script],
                                    capture_output=True, text=True)
            if result.returncode == 0 and os.path.exists(icon):
                print("==> icon generated (assets/icon.ico)")
                return True
        except OSError:
            pass
    print("NOTE: no icon (install Pillow or run scripts/make_icon.py); "
          "building without one")
    return True


def check_prerequisites():
    missing = [p for p in REQUIRED_ASSETS
               if not os.path.exists(os.path.join(ROOT, p))]
    if missing:
        print("MISSING assets (cannot build):")
        for p in missing:
            print("  -", p)
        return False
    if shutil.which("pyinstaller") is None:
        try:
            import PyInstaller  # noqa: F401
        except ImportError:
            print("PyInstaller is not installed. Run:  pip install pyinstaller")
            return False
    return True


def build():
    if not check_prerequisites():
        return 1
    ensure_icon()
    print("==> running pyinstaller ...")
    result = subprocess.run(
        [sys.executable, "-m", "PyInstaller", SPEC, "--noconfirm"],
        cwd=ROOT,
    )
    if result.returncode != 0:
        print("build FAILED (exit %d)" % result.returncode)
        return result.returncode

    # verify the bundle really contains the frontend + entry binary.
    # PyInstaller >= 6 puts datas under _internal/ (= sys._MEIPASS at
    # runtime), older versions put them at the top level.
    problems = []
    exe_name = "ShakcockRoulette.exe" if os.name == "nt" else "ShakcockRoulette"
    if not os.path.exists(os.path.join(DIST_DIR, exe_name)):
        problems.append("entry executable missing: " + exe_name)
    for rel in ("frontend/index.html", "frontend/css/game.css",
                "frontend/js/game.js"):
        candidates = (os.path.join(DIST_DIR, "_internal", rel),
                      os.path.join(DIST_DIR, rel))
        if not any(os.path.exists(p) for p in candidates):
            problems.append("bundled asset missing: " + rel)
    if problems:
        print("bundle verification FAILED:")
        for p in problems:
            print("  -", p)
        return 1

    print("")
    print("OK: dist/ShakcockRoulette/")
    print("Run it with:  dist/ShakcockRoulette/%s" % exe_name)
    return 0


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(0 if check_prerequisites() else 1)
    sys.exit(build())
