"""Application entry point.

Launches the PyWebView window that hosts the retro-terminal frontend.
Run with:  python main.py
"""

import sys

try:
    import webview
except ImportError:
    print("PyWebView is not installed. Run:  pip install -r requirements.txt")
    sys.exit(1)

import config
from bridge.api import ShakcockApi


def main():
    api = ShakcockApi()

    window = webview.create_window(
        config.WINDOW_TITLE,
        config.FRONTEND_ENTRY,
        js_api=api,
        width=config.WINDOW_WIDTH,
        height=config.WINDOW_HEIGHT,
        min_size=(config.WINDOW_MIN_WIDTH, config.WINDOW_MIN_HEIGHT),
        resizable=True,
    )
    # Private attribute: pywebview must never walk the public "window"
    # attribute (WinForms accessibility recursion on Windows).
    api._window = window

    # Fullscreen toggle is exposed to the frontend through the bridge.
    webview.start()


if __name__ == "__main__":
    main()
