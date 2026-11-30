"""AgentArchitect as a desktop app: the web UI in its own window.

It starts the same local server as the web version and shows it in a native
window (Edge WebView2 on Windows), so the desktop app and the web app are
always the same app.

Run from the project folder:
    py -3.13 desktop.py      (with a console that shows the server log)
    pyw -3.13 desktop.py     (window only; the log goes to desktop.log)

If the web UI hasn't been built, or its source changed since the last build,
it is built first with `npm run build` (needs Node.js).
"""
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ROOT, "web")
DIST_INDEX = os.path.join(WEB, "dist", "index.html")
DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "AgentArchitect")
# A fixed port keeps the same web origin between launches, so the window keeps
# its settings (theme, side bar widths, last plan).
PREFERRED_PORT = 8765
TITLE = "AgentArchitect"
ICON = os.path.join(ROOT, "assets", "agentarchitect.ico")
APP_ID = "AgentArchitect.Desktop"


def _log_to_file_without_console() -> None:
    """Under pyw there is no console; keep the server log in a file instead."""
    if sys.stdout is None or sys.stderr is None:
        os.makedirs(DATA_DIR, exist_ok=True)
        log = open(os.path.join(DATA_DIR, "desktop.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log


def _newest_source_time() -> float:
    newest = 0.0
    for folder in (os.path.join(WEB, "src"), os.path.join(WEB, "public")):
        for dirpath, _, files in os.walk(folder):
            for name in files:
                newest = max(newest, os.path.getmtime(os.path.join(dirpath, name)))
    for name in ("index.html", "package.json", "vite.config.ts"):
        path = os.path.join(WEB, name)
        if os.path.isfile(path):
            newest = max(newest, os.path.getmtime(path))
    return newest


def ensure_web_build() -> str | None:
    """Build the web UI if it's missing or older than its source. Returns an error message, or None."""
    if os.path.isfile(DIST_INDEX) and os.path.getmtime(DIST_INDEX) >= _newest_source_time():
        return None
    npm = shutil.which("npm")
    if not npm:
        if os.path.isfile(DIST_INDEX):
            return None  # out of date, but usable; nothing to rebuild it with
        return "The web UI isn't built and Node.js isn't installed. Install Node.js, then run: cd web; npm install; npm run build"
    if not os.path.isdir(os.path.join(WEB, "node_modules")):
        print("Installing the web UI's packages (first launch only)...", flush=True)
        result = subprocess.run([npm, "install"], cwd=WEB, capture_output=True, text=True)
        if result.returncode != 0:
            print(result.stdout[-2000:], result.stderr[-2000:], flush=True)
            return "npm install failed in the web folder. See desktop.log or the console for details."
    print("Building the web UI...", flush=True)
    result = subprocess.run([npm, "run", "build"], cwd=WEB, capture_output=True, text=True)
    if result.returncode != 0:
        print(result.stdout[-4000:], result.stderr[-2000:], flush=True)
        if os.path.isfile(DIST_INDEX):
            return None  # keep using the last good build
        return "The web UI didn't build. Run npm run build in the web folder to see why."
    return None


def pick_port() -> int:
    for port in (PREFERRED_PORT, 0):  # 0: any free port
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("No free port for the local server.")


def start_server(port: int):
    import uvicorn

    from api.app import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, name="agentarchitect-server", daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise RuntimeError("The local server didn't start. See desktop.log or the console for details.")
        time.sleep(0.05)
    return server, thread


def _own_taskbar_entry() -> None:
    """Give the window its own taskbar entry (and so its own icon) instead of grouping it under Python."""
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass


def _window_box(webview) -> dict:
    """1440 x 900 at most, never bigger than the screen (leaving room for the taskbar), centred."""
    try:
        screen = webview.screens[0]
        sw, sh = screen.width, screen.height
    except Exception:
        return {"width": 1280, "height": 800}
    width = int(min(1440, sw * 0.92))
    height = int(min(900, (sh - 48) * 0.92))  # 48: the Windows taskbar
    return {"width": width, "height": height, "x": (sw - width) // 2, "y": max(0, (sh - 48 - height) // 2)}


class Bridge:
    """Called from the page (window.pywebview.api) so the window frame follows the app's theme."""

    def __init__(self):
        self._window = None

    def attach(self, window) -> None:
        self._window = window

    def set_dark_title_bar(self, dark: bool) -> None:
        if sys.platform != "win32" or self._window is None:
            return
        try:
            import ctypes

            hwnd = self._window.native.Handle.ToInt64()
            value = ctypes.c_int(1 if dark else 0)
            # DWMWA_USE_IMMERSIVE_DARK_MODE (Windows 10 20H1 and later).
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
            # Windows only repaints the frame when told to: SWP_FRAMECHANGED, then redraw the frame.
            user32 = ctypes.windll.user32
            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
            user32.RedrawWindow(hwnd, None, None, 0x0400 | 0x0001 | 0x0100)
        except Exception:
            pass  # a light title bar is only cosmetic


def error_page(message: str) -> str:
    from html import escape

    return (
        "<body style='font:16px Segoe UI,sans-serif;background:#112538;color:#e6edf4;padding:48px'>"
        f"<h2>AgentArchitect couldn't start</h2><p>{escape(message)}</p></body>"
    )


def main() -> int:
    os.chdir(ROOT)  # the app reads data/, prompts/ and user_* folders relative to the project
    sys.path.insert(0, ROOT)
    _log_to_file_without_console()

    import webview

    os.makedirs(DATA_DIR, exist_ok=True)
    _own_taskbar_entry()
    window_options = dict(min_size=(800, 600), background_color="#112538", **_window_box(webview))
    start_options = dict(private_mode=False, storage_path=os.path.join(DATA_DIR, "webview"))
    if os.path.isfile(ICON):
        start_options["icon"] = ICON  # title bar and taskbar; made by scripts/make_icon.py

    problem = ensure_web_build()
    server = None
    if not problem:
        try:
            port = pick_port()
            server, thread = start_server(port)
        except Exception as e:  # shown in the window, not just a console that may not exist
            problem = str(e)

    if problem:
        webview.create_window(TITLE, html=error_page(problem), **window_options)
        webview.start(**start_options)
        return 1

    print(f"AgentArchitect is running at http://127.0.0.1:{port}", flush=True)
    bridge = Bridge()
    window = webview.create_window(TITLE, f"http://127.0.0.1:{port}/", js_api=bridge, **window_options)
    bridge.attach(window)
    webview.start(**start_options)  # returns when the window is closed

    server.should_exit = True
    thread.join(timeout=5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
