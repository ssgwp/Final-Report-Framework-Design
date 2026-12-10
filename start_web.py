"""
Start the hospital-testing web app: FastAPI backend + (if built) the React UI.

Usage:
    python start_web.py
"""

import argparse
import asyncio
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent
DIST = PROJECT_ROOT / "web" / "dist"


def _port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex((host, port)) != 0


def selector_loop_factory():
    """Windows ProactorEventLoop raises WinError 10054 when a browser tab
    (or the live-log EventSource) disconnects. SelectorEventLoop does not."""
    loop = asyncio.SelectorEventLoop()

    def _handler(loop, context):
        exc = context.get("exception")
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        if isinstance(exc, OSError) and getattr(exc, "winerror", None) in (10054, 10053, 10038):
            return
        loop.default_exception_handler(context)

    loop.set_exception_handler(_handler)
    return loop


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    if not _port_free(args.host, args.port):
        print(f"Port {args.port} is already in use. Open http://{args.host}:{args.port}/ "
              f"or stop the other process first.", file=sys.stderr)
        sys.exit(1)

    url = f"http://{args.host}:{args.port}/"
    if DIST.exists():
        print(f"Hospital testing UI  {url}")
    else:
        print("React build not found at web/dist.")
        print("The API will still start. In another terminal run:")
        print("    cd web && npm install && npm run dev")
        print(f"API docs             {url}docs")
        print("Production one-step:  cd web && npm install && npm run build")
        print()
        print(f"API                  {url}")

    if not args.no_browser:
        threading.Thread(target=lambda: (time.sleep(0.8), webbrowser.open(url)), daemon=True).start()

    import web_api  # noqa: F401 — patches Windows stdio logging before uvicorn starts
    import uvicorn
    # access_log=False: uvicorn's access logger flushes the Windows console
    # on every request; that flush raises OSError 22 in Cursor/Windows
    # terminals and the traceback lands in the job log during a run.
    uvicorn.run(
        "web_api:app",
        host=args.host,
        port=args.port,
        reload=False,
        access_log=False,
        log_level="warning",
        loop=selector_loop_factory if sys.platform == "win32" else "auto",
    )


if __name__ == "__main__":
    main()
