"""Start the dashboard:  python -m ui  [--port 8000] [--no-browser]

Serves http://127.0.0.1:<port>/ (localhost only: the page can start processes).
Jobs started from the page are stopped when the dashboard exits.
"""

from __future__ import annotations

import argparse
import threading
import webbrowser


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Isaac Agent dashboard")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    args = p.parse_args(argv)

    import uvicorn

    from ui.server import create_app

    url = f"http://127.0.0.1:{args.port}/"
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    print(f"dashboard on {url}  (Ctrl+C to stop; running jobs are stopped too)")
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
