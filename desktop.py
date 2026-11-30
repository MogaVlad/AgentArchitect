"""AgentArchitect as a desktop app: the web UI in its own window.

It starts the same local server as the web version and shows it in a native
window (Edge WebView2 on Windows), so the desktop app and the web app are
always the same app.

The first launch puts an "AgentArchitect" shortcut on the desktop; after that,
open the app from the shortcut like any other app. Opening it again while it's
running brings the open window to the front.

From the project folder:
    py -3.13 desktop.py              open the app (with a console that shows the server log)
    pyw -3.13 desktop.py             open the app without a console (log: desktop.log)
    py -3.13 desktop.py --shortcut   put the desktop shortcut back (for example after deleting it)

If the web UI hasn't been built, or its source changed since the last build,
it is built first with `npm run build` (needs Node.js).
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from html import escape

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ROOT, "web")
DIST_INDEX = os.path.join(WEB, "dist", "index.html")
DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "AgentArchitect")
SHORTCUT_MARKER = os.path.join(DATA_DIR, "shortcut-created")
# A fixed port keeps the same web origin between launches, so the window keeps
# its settings (theme, side bar widths, last plan).
PREFERRED_PORT = 8765
TITLE = "AgentArchitect"
ICON = os.path.join(ROOT, "assets", "agentarchitect.ico")
APP_ID = "AgentArchitect.Desktop"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW: no console flashes


def _log_to_file_without_console() -> None:
    """Without a console (pyw, or the desktop shortcut) the server log goes to a file instead."""
    if sys.stdout is None or sys.stderr is None:
        os.makedirs(DATA_DIR, exist_ok=True)
        log = open(os.path.join(DATA_DIR, "desktop.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log


# ── Desktop shortcut ────────────────────────────────────────────────

_SHORTCUT_SCRIPT = r"""
$shell = New-Object -ComObject WScript.Shell
$path = Join-Path $shell.SpecialFolders('Desktop') 'AgentArchitect.lnk'
if ($env:AA_MODE -eq 'refresh' -and -not (Test-Path -LiteralPath $path)) { exit 0 }
$link = $shell.CreateShortcut($path)
$link.TargetPath = $env:AA_TARGET
$link.Arguments = $env:AA_ARGS
$link.WorkingDirectory = $env:AA_DIR
$link.IconLocation = $env:AA_ICON
$link.Description = 'AgentArchitect: P118 fire-safety review agents'
$link.Save()
Write-Output $path
"""


def _windowless_python() -> str:
    """pythonw.exe next to the running Python, so the shortcut opens no console."""
    candidate = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return candidate if os.path.isfile(candidate) else sys.executable


def write_shortcut(mode: str) -> str | None:
    """mode "create": make or overwrite the desktop shortcut. mode "refresh": update it only if it
    still exists, so it follows the project if the folder moves. Returns the shortcut's path."""
    if sys.platform != "win32":
        return None
    env = dict(
        os.environ,
        AA_MODE=mode,
        AA_TARGET=_windowless_python(),
        AA_ARGS=f'"{os.path.join(ROOT, "desktop.py")}"',
        AA_DIR=ROOT,
        AA_ICON=f"{ICON},0",
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _SHORTCUT_SCRIPT],
        env=env, capture_output=True, text=True, creationflags=NO_WINDOW, timeout=30,
    )
    if result.returncode != 0:
        print(f"Couldn't write the desktop shortcut: {result.stderr.strip()[:500]}", flush=True)
        return None
    return result.stdout.strip() or None


def ensure_shortcut() -> None:
    """First launch: create the desktop shortcut. Later launches: keep it pointing here,
    but never put it back if it was deleted (desktop.py --shortcut does that)."""
    try:
        if not os.path.exists(SHORTCUT_MARKER):
            path = write_shortcut("create")
            if path:
                os.makedirs(DATA_DIR, exist_ok=True)
                with open(SHORTCUT_MARKER, "w", encoding="utf-8") as f:
                    f.write(path)
                print(f"Added a desktop shortcut: {path}", flush=True)
        else:
            write_shortcut("refresh")
    except Exception as e:  # a missing shortcut must never stop the app
        print(f"Couldn't check the desktop shortcut: {e}", flush=True)


# ── One window at a time ────────────────────────────────────────────

def focus_running_window() -> bool:
    """If AgentArchitect is already open, bring its window to the front and return True."""
    if sys.platform != "win32":
        return False
    import ctypes

    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, TITLE)
    if not hwnd:
        return False
    if user32.IsIconic(hwnd):
        # Restore the way the taskbar does (WM_SYSCOMMAND, SC_RESTORE): the embedded browser only
        # redraws on that, and a plain ShowWindow(SW_RESTORE) brings the frame back empty.
        user32.SendMessageW(hwnd, 0x0112, 0xF120, 0)
    user32.SetForegroundWindow(hwnd)
    return True


# ── Web UI build and server ─────────────────────────────────────────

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


def ensure_web_build(status) -> str | None:
    """Build the web UI if it's missing or older than its source. Returns an error message, or None."""
    if os.path.isfile(DIST_INDEX) and os.path.getmtime(DIST_INDEX) >= _newest_source_time():
        return None
    npm = shutil.which("npm")
    if not npm:
        if os.path.isfile(DIST_INDEX):
            return None  # out of date, but usable; nothing to rebuild it with
        return "The web UI isn't built and Node.js isn't installed. Install Node.js, then run: cd web; npm install; npm run build"
    if not os.path.isdir(os.path.join(WEB, "node_modules")):
        status("Installing the interface's packages (first launch only)…")
        result = subprocess.run([npm, "install"], cwd=WEB, capture_output=True, text=True, creationflags=NO_WINDOW)
        if result.returncode != 0:
            print(result.stdout[-2000:], result.stderr[-2000:], flush=True)
            return "npm install failed in the web folder. See desktop.log for details."
    status("Updating the interface…")
    result = subprocess.run([npm, "run", "build"], cwd=WEB, capture_output=True, text=True, creationflags=NO_WINDOW)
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
            raise RuntimeError("The local server didn't start. See desktop.log for details.")
        time.sleep(0.05)
    return server, thread


# ── Window ──────────────────────────────────────────────────────────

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


_PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{{height:100%;margin:0;background:#112538;color:#e6edf4;font:15px 'Segoe UI',sans-serif}}
body{{display:grid;place-items:center;background-image:linear-gradient(rgba(226,234,242,.06) 1px,transparent 1px),
linear-gradient(90deg,rgba(226,234,242,.06) 1px,transparent 1px);background-size:24px 24px}}
main{{max-width:560px;padding:32px;text-align:center}}
h1{{margin:18px 0 8px;font-size:22px;font-weight:600;letter-spacing:.01em}}
p{{margin:0;color:#b9c8d6}}
</style></head><body><main>
<svg width="56" height="56" viewBox="0 0 32 32" aria-hidden="true">
<path d="M7 7h18v18H7z" fill="none" stroke="#e6edf4" stroke-width="2"/>
<path d="M16 7v8h9" fill="none" stroke="#e6edf4" stroke-width="2"/>
<path d="M7 19h5" fill="none" stroke="#e6edf4" stroke-width="3.4"/></svg>
<h1>{title}</h1><p id="status">{message}</p></main></body></html>"""


def page(title: str, message: str) -> str:
    return _PAGE.format(title=escape(title), message=escape(message))


# ── Main ────────────────────────────────────────────────────────────

def main(argv: list[str]) -> int:
    os.chdir(ROOT)  # the app reads data/, prompts/ and user_* folders relative to the project
    sys.path.insert(0, ROOT)
    _log_to_file_without_console()

    if "--shortcut" in argv:
        path = write_shortcut("create")
        if path:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(SHORTCUT_MARKER, "w", encoding="utf-8") as f:
                f.write(path)
        print(f"Desktop shortcut: {path}" if path else "Couldn't create the desktop shortcut.", flush=True)
        return 0 if path else 1

    if focus_running_window():
        return 0  # already open: the existing window was brought to the front

    try:
        import webview
    except ImportError:
        message = "The desktop window needs pywebview. Install it with: pip install -r requirements-desktop.txt"
        print(message, flush=True)
        if sys.platform == "win32":  # there may be no console to read it in
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x10)
        return 1

    os.makedirs(DATA_DIR, exist_ok=True)
    _own_taskbar_entry()

    # The window opens at once with a start-up screen; the build and server start behind it.
    bridge = Bridge()
    window = webview.create_window(
        TITLE, html=page(TITLE, "Starting…"), js_api=bridge,
        min_size=(800, 600), background_color="#112538", **_window_box(webview),
    )
    bridge.attach(window)
    running: dict = {}

    def status(message: str) -> None:
        print(message, flush=True)
        window.evaluate_js(f"document.getElementById('status').textContent = {json.dumps(message)}")

    def boot() -> None:
        if "--no-shortcut" not in argv:
            threading.Thread(target=ensure_shortcut, name="agentarchitect-shortcut", daemon=True).start()
        problem = ensure_web_build(status)
        if not problem:
            try:
                status("Starting the local server…")
                port = pick_port()
                running["server"], running["thread"] = start_server(port)
            except Exception as e:  # shown in the window: there may be no console to read
                problem = str(e)
        if problem:
            window.load_html(page("AgentArchitect couldn't start", problem))
            return
        print(f"AgentArchitect is running at http://127.0.0.1:{port}", flush=True)
        window.load_url(f"http://127.0.0.1:{port}/")

    start_options = dict(private_mode=False, storage_path=os.path.join(DATA_DIR, "webview"))
    if os.path.isfile(ICON):
        start_options["icon"] = ICON  # title bar and taskbar; made by scripts/make_icon.py
    webview.start(boot, **start_options)  # returns when the window is closed

    if "server" in running:
        running["server"].should_exit = True
        running["thread"].join(timeout=5)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
