"""Entry point for IndexTTS-2 Emotion Studio.

Starts the local mastering server and opens a native desktop window via
`pywebview` (if installed), falling back cleanly to the default web browser.

Usage:
    python studio.py              # Native desktop window (or browser fallback)
    python studio.py --browser    # Force opening in system browser
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from server import run_app  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="IndexTTS-2 Emotion Studio")
    parser.add_argument("--browser", action="store_true", help="Open in system browser instead of native desktop window")
    parser.add_argument("--port", type=int, default=None, help="Bind a specific local port (default: auto)")
    args = parser.parse_args()
    run_app(browser_only=args.browser, port=args.port)


if __name__ == "__main__":
    main()
