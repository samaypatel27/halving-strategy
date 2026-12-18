"""Command line: python -m halving.dashboard [--port 8050] [--no-browser]

The page is the React app in frontend/; build it once with `npm install` and `npm run build` there.
"""
import argparse
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

from halving.dashboard.app import STATIC, create_app


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m halving.dashboard", description="Open the dashboard.")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--port", type=int, default=8050)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)

    if not (STATIC / "index.html").exists():
        sys.exit("The dashboard page is not built yet. Run, in the frontend folder (next to backend):\n"
                 "  npm install\n  npm run build")
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Dashboard at {url} (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    uvicorn.run(create_app(args.config), host="127.0.0.1", port=args.port, log_level="info")


if __name__ == "__main__":
    main()
